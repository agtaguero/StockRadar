"""Upgrade real 1.0 table layouts without touching the user's databases."""

import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.base import database as sql41
from radar.market.store import Store

LEGACY_SCHEMA = """
CREATE TABLE bars (
    code TEXT, date TEXT, close REAL NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY (code, date)
);
CREATE TABLE quotes (code TEXT PRIMARY KEY, time TEXT, data TEXT NOT NULL);
CREATE TABLE rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL, kind TEXT NOT NULL, value REAL NOT NULL,
    cooldown INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
    peak REAL, last_seen TEXT, last_alert TEXT,
    UNIQUE (code, kind)
);
CREATE TABLE records (
    code TEXT, date TEXT, style TEXT, name TEXT NOT NULL,
    price REAL NOT NULL, signal TEXT NOT NULL,
    PRIMARY KEY (code, date, style)
);
CREATE TABLE alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL,
    time TEXT NOT NULL, message TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0
);
INSERT INTO rules(code, kind, value, cooldown, peak, last_seen) VALUES
    ('000001', 'drawdown', 5, 30, 10, NULL),
    ('600519', 'drawdown', 5, 30, 10, '2025-03-07 10:00:00');
INSERT INTO alerts(code, time, message, read) VALUES
    ('600519', '2025-03-07 10:00:00', '旧提醒', 1);
INSERT INTO records VALUES
    ('000001', '2025-03-07', '短线', '示例', 10, '{"strategy":"突破","score":81}');
"""


def quote(code, price=9.4, **changes):
    return dict(code=code, price=price, prev=10, volume=100, time="2025-03-10 15:00:00") | changes


class MigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "live.sqlite3")
        old = sqlite3.connect(self.path)
        try:
            with old:
                old.executescript(LEGACY_SCHEMA)
                for code in ("000001", "600519", "600000", "600001", "600002"):
                    for day, close in (("2025-03-07", 10), ("2025-03-10", 9.4)):
                        candle = dict(date=day, close=close, volume=100)
                        old.execute(
                            "INSERT INTO bars VALUES (?, ?, ?, ?)",
                            (code, day, close, json.dumps(candle)),
                        )
                for q in (
                    quote("000001", time="2025-03-10 14:59:59"),  # Intraday quote
                    quote("600519"),  # Matching closing quote
                    quote("600000", price=10),  # Different close
                    quote("600001", volume=0),  # Suspended
                ):
                    old.execute(
                        "INSERT INTO quotes VALUES (?, ?, ?)", (q["code"], q["time"], json.dumps(q))
                    )
        finally:
            old.close()

    def open_store(self):
        db = Store(self.path)
        self.addCleanup(db.close)
        return db

    def test_only_uncorroborated_final_candles_are_provisional(self):
        db = self.open_store()
        expected = (1, "2025-03-07")
        for code in ("000001", "600000", "600001", "600002"):
            self.assertEqual(db.history_info()[code], expected)
            first, last = db.bars(code)
            self.assertEqual(first, dict(date="2025-03-07", close=10, volume=100))
            self.assertEqual(last, dict(date="2025-03-10", close=9.4, volume=100, finalized=False))
        self.assertEqual(db.history_info()["600519"], (2, "2025-03-10"))
        self.assertEqual(db.snapshot()["records"][0]["pending"], ["1"])
        self.assertEqual(db.snapshot()["alerts"][0]["message"], "旧提醒")
        self.assertTrue(db.snapshot()["alerts"][0]["read"])
        self.assertEqual(len(db.quotes()), 4)
        db.save_bars("000001", [dict(date="2025-03-10", close=11, volume=125)])
        db.close()
        db = self.open_store()
        self.assertEqual(db.snapshot()["records"][0]["returns"]["1"], 10)
        self.assertEqual(db.history_info()["000001"], (2, "2025-03-10"))
        self.assertEqual(db.history_info()["600002"], expected)
        self.assertEqual(db.connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_observed_peak_survives_and_new_explicit_seed_is_not_cleared_on_reopen(self):
        db = self.open_store()
        db.rule("600000", "drawdown", 5, initial_price=10)
        db.close()
        db = self.open_store()
        alerts = db.evaluate([quote(code) for code in ("000001", "600519", "600000")])
        self.assertEqual([a["code"] for a in alerts], ["600519", "600000"])
        self.assertEqual([a["id"] for a in alerts], [2, 3])
        self.assertEqual(len(db.snapshot()["alerts"]), 3)

    def test_failed_migration_leaves_legacy_schema_and_rows_intact_for_retry(self):
        before = sqlite3.connect(self.path)
        self.addCleanup(before.close)
        connect = sql41.connect

        def interrupt(path, *args, **kwargs):
            # A persistent trigger would make the safety copy ineligible for restore.
            db = connect(path, *args, **kwargs)
            if path == self.path:
                db.execute(
                    """CREATE TEMP TRIGGER block_repair BEFORE UPDATE ON rules
                       BEGIN SELECT RAISE(ABORT, 'test migration failure'); END"""
                )
            return db

        original = list(before.iterdump())
        with (
            patch.object(sql41, "connect", interrupt),
            self.assertRaisesRegex(sqlite3.IntegrityError, "test migration failure"),
        ):
            Store(self.path)
        self.assertEqual(list(before.iterdump()), original)
        self.assertEqual(before.execute("PRAGMA user_version").fetchone()[0], 0)
        db = self.open_store()
        self.assertEqual(db.history_info()["000001"], (1, "2025-03-07"))
        self.assertEqual(len(db.snapshot()["rules"]), 2)
