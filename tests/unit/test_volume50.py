"""Exercise repair of live, dated Tencent legacy records, never a personal library."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from radar.base import timing
from radar.market import store
from radar.market import volume_units as volume50

TODAY = datetime(2026, 12, 15, 16, 10)
DAY = "2026-12-14"
CODE = "688123"


def quote(code=CODE, **changes):
    raw = dict(
        code=code,
        source="腾讯证券",
        name="样本",
        time=DAY + " 15:01:07",
        price=10,
        prev=9.9,
        open=10,
        high=10.01,
        low=9.99,
        amount=201350,
        volume=2013500,
    )
    return dict(raw, **changes)


def daily(day=DAY, **changes):
    row = dict(source="腾讯证券", date=day, open=10, close=10, high=10.01, low=9.99, volume=2013500)
    return dict(row, **changes)


class UpgradeTapes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "live.sqlite3"
        stub = patch.object(timing, "now", return_value=TODAY)
        self.clock = stub.start()
        self.addCleanup(stub.stop)

    def before(self):
        with patch.object(volume50, "migrate"):
            return store.Store(self.path)

    def test_revise_only_current_known_units_once_and_leave_original_snapshot(self):
        with closing(self.before()) as old:
            old.save_quotes(
                [quote(), quote("689001"), quote("600000"), quote("688124", source="本地 CSV")]
            )
            old.save_bars(CODE, [daily(), daily("2026-12-15", amount=201350, finalized=False)])
            old.save_bars("689001", [daily(amount=201350)])
            old.save_bars("600000", [daily()])
            old.save_bars("688125", [daily(source="新浪财经")])
            imported = daily()
            imported.pop("source")
            old.save_bars("688124", [imported], source="本地 CSV")
            old.save_bars("688126", [imported])
            db = old.connection
            before = [tuple(r) for r in db.execute("SELECT * FROM bars32 ORDER BY code,day")]
            with db:
                db.execute("INSERT INTO positions VALUES('688123',8.3,200)")
                db.execute("INSERT INTO watch VALUES('688123','样本','仅本地')")
        self.clock.return_value += timedelta(seconds=4)
        for _ in range(2):
            with closing(store.Store(self.path)) as new:
                db = new.connection
                actual = volume50.status(db)
                self.assertEqual(
                    [actual[k] for k in ("quotes", "bars", "provisional", "skipped")], [2, 2, 1, 0]
                )
                self.assertEqual(
                    new.bars(CODE),
                    [
                        daily(volume=20135),
                        daily("2026-12-15", volume=20135, amount=201350, finalized=False),
                    ],
                )
                self.assertEqual(new.bars("689001")[0]["volume"], 20135)
                for c in ("600000", "688124", "688125", "688126"):
                    self.assertEqual(new.bars(c)[0]["volume"], 2013500)
                self.assertEqual(
                    {r["code"]: r["volume"] for r in new.quotes()},
                    {CODE: 20135, "689001": 20135, "600000": 2013500, "688124": 2013500},
                )
                self.assertEqual(
                    before,
                    [
                        tuple(r)
                        for r in db.execute("SELECT * FROM bars32 WHERE version=1 ORDER BY code,day")
                    ],
                )
                revisions = [
                    tuple(r)
                    for r in db.execute("SELECT version,kind,source FROM bars32 WHERE version>1")
                ]
                self.assertEqual(revisions, [(2, "revision", "腾讯证券")] * 2)
                for key in ("quote:" + CODE, "bar:" + CODE + ":2026-12-15"):
                    raw = db.execute("SELECT data FROM volume50 WHERE key=?", (key,)).fetchone()[0]
                    self.assertEqual(json.loads(raw)["volume"], 2013500)
                self.assertEqual(
                    tuple(db.execute("SELECT * FROM positions").fetchone()), (CODE, 8.3, 200)
                )
                self.assertEqual(db.execute("SELECT note FROM watch").fetchone()[0], "仅本地")

    def test_leave_conflicts_imports_malformed_bars_and_other_units_intact(self):
        with closing(self.before()) as old:
            old.save_quotes(
                [
                    quote("688002", amount=20135000),
                    quote("688003", amount=None),
                    quote("688004", amount=0),
                    quote("688005", amount=999),
                    quote("688006", suspended=True),
                    quote("688007", volume=2013511),
                    quote("688008", adjusted=True),
                    quote(),
                ]
            )
            old.save_bars(CODE, [daily()])
            old.save_bars("688002", [daily(amount=20135000)])
            old.save_bars("688003", [daily(adjusted=True)])
            old.save_bars("688004", [daily(low=11)])
            old.save_bars("688005", [daily(volume=0)])
            old.save_bars("688006", [daily(volume=2013511)])
            old.save_bars("688007", [daily("2026-12-16")])
            old.save_quotes([quote(price=10.01)])
            self.assertEqual(old.connection.execute("SELECT count(*) FROM conflicts42").fetchone()[0], 1)
            original = [tuple(r) for r in old.connection.execute("SELECT * FROM bars ORDER BY code")]
            quotes = old.quotes()
        with closing(store.Store(self.path)) as new:
            self.assertEqual(new.quotes(), quotes)
            self.assertEqual(
                [tuple(r) for r in new.connection.execute("SELECT * FROM bars ORDER BY code")], original
            )
            info = volume50.status(new.connection)
            self.assertEqual(info["skipped"], 15)
            self.assertEqual(len(info["examples"]), 10)

    def test_demo_new_databases_and_clock_regression_do_not_rescale(self):
        with closing(self.before()) as old:
            old.save_bars(CODE, [daily()])
        with closing(store.Store(self.path, demo=True)) as demo:
            self.assertFalse(volume50.status(demo.connection))
            self.assertEqual(demo.bars(CODE)[0]["volume"], 2013500)
        self.clock.return_value -= timedelta(minutes=1)
        with closing(store.Store(self.path)) as new:
            self.assertEqual(volume50.status(new.connection)["skipped"], 1)
            self.assertEqual(new.bars(CODE)[0]["volume"], 2013500)
        fresh = self.path.with_name("new.sqlite3")
        with closing(store.Store(fresh)) as db:
            db.save_bars(CODE, [daily(volume=28500000)])
        with closing(store.Store(fresh)) as db:
            self.assertEqual(db.bars(CODE)[0]["volume"], 28500000)

    def test_failure_rolls_back_quote_bar_revision_and_marker_together(self):
        with closing(self.before()) as old:
            old.save_quotes([quote()])
            old.save_bars(CODE, [daily()])
        with closing(sqlite3.connect(self.path)) as outside:
            expected = list(outside.iterdump())
        with (
            patch.object(
                volume50,
                "_encode",
                side_effect=(
                    json.dumps(quote(volume=20135)),
                    json.dumps(daily(volume=20135)),
                    ValueError("模拟写入失败"),
                ),
            ),
            self.assertRaisesRegex(ValueError, "写入失败"),
        ):
            store.Store(self.path)
        with closing(sqlite3.connect(self.path)) as outside:
            self.assertEqual(expected, list(outside.iterdump()))
        with closing(store.Store(self.path)) as db:
            self.assertEqual(db.bars(CODE)[0]["volume"], 20135)
            self.assertEqual(volume50.status(db.connection)["quotes"], 1)
