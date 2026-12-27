"""Offline tests of the original close-day evidence, independent of today's quote table."""

import json
import sqlite3
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch

from radar.app.core import Core
from radar.base.data_access import ReadAccess
from radar.market import demo
from radar.strategy import classic as strategy
from radar.strategy import classic_archive
from radar.strategy.classic import candidates

DAY = demo.AS_OF[:10]
CFG = dict(minScore=75, growth=True, tech=True)


class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = {q["code"]: q for q in demo.quotes() if q["code"].isdigit()}
        cls.signals = [
            dict(signal, code=c)
            for c, q in sorted(cls.samples.items())
            for signal in strategy.analyze(q, demo.history(c))
        ]

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA foreign_keys=ON")
        classic_archive.setup(self.db)
        self.quotes = deepcopy(self.samples)
        self.universe = dict.fromkeys(self.quotes, "scored")
        self.universe.update(
            {"600991": "short", "600992": "suspended", "600993": "filtered", "600994": "excluded"}
        )
        self.blocked = {"600994"}
        self.summary = dict(
            date=DAY,
            listed=True,
            status="complete",
            total=len(self.universe),
            done=len(self.universe),
            scored=len(self.quotes),
            failed=0,
            config=CFG.copy(),
        )
        self.report = dict(
            date=DAY,
            total=len(self.universe),
            scored=len(self.quotes),
            minScore=CFG["minScore"],
            picks=[
                dict(s, name=self.quotes[s["code"]]["name"], price=self.quotes[s["code"]]["price"])
                for s in candidates(self.signals, CFG)
            ],
        )

    def freeze(self):
        return classic_archive.freeze(
            self.db,
            self.report,
            self.summary,
            self.signals,
            self.quotes,
            universe=self.universe,
            blocked=self.blocked,
        )

    def query(self, **options):
        return ReadAccess(self.db).read(classic_archive.query, options)

    def test_freezes_every_signal_rule_and_universe_member(self):
        self.assertFalse(self.query()["dates"])
        self.assertTrue(self.freeze())
        page = self.query()
        day = page["day"]
        self.assertEqual(day["version"], "sr-1.2")
        self.assertFalse(day["legacy"])
        self.assertEqual(day["config"]["blocked"], sorted(self.blocked))
        self.assertEqual(day["config"]["weights"], strategy._WEIGHTS)
        self.assertEqual(day["config"]["perStyle"], 5)
        self.assertEqual(day["config"]["minScore"], 75)
        self.assertTrue(day["config"]["tech"])
        self.assertEqual(day["signals"], len(self.quotes) * 2)
        self.assertEqual(sum(day["states"].values()), day["signals"])
        self.assertTrue(day["scopeComplete"])
        self.assertEqual(day["total"], sum(day["scope"].values()))
        stored = dict(self.db.execute("SELECT code, state FROM archive_members"))
        self.assertEqual(stored, self.universe)
        self.assertEqual(self.query(code="600992")["member"], "suspended")
        self.assertFalse(self.query(code="600992")["rows"])
        self.assertIsNone(self.query(code="599999")["member"])
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

        selected = {(s["code"], s["style"]) for s in self.report["picks"]}
        self.assertEqual(
            [(s["code"], s["style"]) for s in self.query(picked=True)["rows"]],
            [(s["code"], s["style"]) for s in self.report["picks"]],
        )
        actual = {}
        for i in range(1, page["pages"] + 1):
            for item in self.query(page=i)["rows"]:
                code = item["code"]
                key = (code, item["style"])
                self.assertNotIn(key, actual)
                self.assertEqual(item.pop("picked"), key in selected)
                for field in ("price", "name", "source", "time"):
                    self.assertEqual(item.pop(field), self.quotes[code][field])
                actual[key] = item
        self.assertEqual(actual, {(s["code"], s["style"]): s for s in self.signals})

    def test_repeated_day_cannot_extend_or_rewrite_snapshot(self):
        self.freeze()
        original = self.query()
        self.blocked.clear()
        self.report.update(picks=[], minScore=100)
        self.summary["config"].update(minScore=100, growth=False)
        for q in self.quotes.values():
            q.update(name="新名称", price=101.55, source="修订行情", time=DAY + " 15:30:00")
        self.assertFalse(self.freeze())
        self.assertEqual(self.query(), original)
        first = json.loads(self.db.execute("SELECT result FROM reports").fetchone()[0])
        self.assertEqual(first["minScore"], 75)
        self.assertEqual(len(first["picks"]), original["day"]["picked"])

    def test_rollback_mid_write_including_report_then_retry(self):
        # The first style is inserted before the second insert deliberately fails.
        self.db.execute("""CREATE TRIGGER break_write BEFORE INSERT ON archive_signals
            WHEN NEW.style='波段' BEGIN SELECT RAISE(ABORT,'disk error'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "disk error"):
            self.freeze()
        for table in ("reports", "archive_days", "archive_members", "archive_signals"):
            self.assertFalse(self.db.execute(f"SELECT 1 FROM {table}").fetchone())
        self.db.execute("DROP TRIGGER break_write")
        self.assertTrue(self.freeze())

    def test_reject_partial_mismatched_or_invalid_inputs(self):
        for key, value in (("status", "partial"), ("failed", 1), ("done", 1), ("listed", False)):
            with (
                self.subTest(key=key),
                patch.dict(self.summary, {key: value}),
                self.assertRaises(ValueError),
            ):
                self.freeze()
        for state in ("pending", "failed", "scored"):
            with patch.dict(self.universe, {"600994": state}), self.assertRaises(ValueError):
                self.freeze()
        quote = self.quotes[next(iter(self.quotes))]
        for time in (DAY + " 14:59:59", "2025-12-18 15:00:00"):
            with patch.dict(quote, time=time), self.assertRaises(ValueError):
                self.freeze()
        self.signals = self.signals[:-1]
        with self.assertRaises(ValueError):
            self.freeze()
        self.assertEqual(self.query()["dates"], [])

    def test_legacy_report_is_picks_only_even_after_rescan(self):
        with self.db:
            self.db.execute("INSERT INTO reports VALUES (?,?)", (DAY, json.dumps(self.report)))
        classic_archive.setup(self.db)
        self.assertFalse(self.freeze())
        result = self.query()
        self.assertTrue(result["day"]["legacy"])
        self.assertIsNone(result["day"]["version"])
        self.assertEqual(result["total"], len(self.report["picks"]))
        self.assertFalse(self.query(picked="0")["rows"])
        self.assertFalse(self.db.execute("SELECT 1 FROM archive_days").fetchone())
        item = self.report["picks"][0]
        selected = self.query(code=item["code"], style=item["style"], status=item["status"])
        self.assertEqual(selected["rows"], [dict(item, picked=True)])

    def test_newest_default_explicit_day_and_zero_scored_no_fake_history(self):
        self.freeze()
        tomorrow = "2025-12-18"
        self.report.update(date=tomorrow, total=1, scored=0, picks=[])
        self.summary.update(date=tomorrow, total=1, done=1, scored=0)
        self.universe = {"600992": "suspended"}
        self.signals = []
        self.assertTrue(self.freeze())
        newest = self.query()
        self.assertEqual(newest["dates"], [tomorrow, DAY])
        self.assertEqual(newest["day"]["date"], tomorrow)
        self.assertEqual(newest["total"], 0)
        self.assertEqual(self.query(date=DAY)["total"], 2 * len(self.quotes))
        self.assertIsNone(self.query(date="2024-01-01")["day"])

    def test_filter_combinations_and_bounded_page_reads(self):
        self.freeze()
        signal = self.report["picks"][0]
        rows = self.query(
            style=signal["style"], status=signal["status"], picked="1", code=signal["code"]
        )
        self.assertEqual(rows["total"], 1)
        self.assertEqual(rows["rows"][0]["reasons"], signal["reasons"])
        self.assertEqual(
            self.query(picked=False)["total"], len(self.signals) - len(self.report["picks"])
        )
        expected = sum(s["code"].startswith("00") for s in self.signals)
        self.assertGreater(expected, 0)
        self.assertEqual(self.query(code="00")["total"], expected)
        self.assertEqual(self.query(pageSize=9999)["filters"]["pageSize"], 50)
        with patch("radar.strategy.classic_archive.json.loads", wraps=json.loads) as loads:
            result = self.query(pageSize=7, page=2)
        self.assertEqual(len(result["rows"]), 7)
        self.assertEqual(loads.call_count, 8)  # one small metadata row plus this page
        last = self.query(page=99999)
        self.assertEqual(last["pages"], last["filters"]["page"])
        self.assertFalse(self.query(status="x' OR 1=1--")["rows"])
        with self.assertRaises(ValueError):
            self.query(code="60%")

    def test_large_day_only_decodes_last_page_and_metadata(self):
        codes = [
            f"{prefix}{i:03d}"
            for prefix in ("000", "001", "002", "003", "600", "601", "603", "605")
            for i in range(1, 651)
        ]
        template = self.quotes[self.signals[0]["code"]]
        self.quotes = {c: dict(template, code=c) for c in codes}
        self.signals = [dict(s, code=c) for c in codes for s in self.signals[:2]]
        self.universe = dict.fromkeys(codes, "scored")
        self.blocked.clear()
        self.summary.update(total=len(codes), scored=len(codes), done=len(codes))
        self.report.update(
            total=len(codes),
            scored=len(codes),
            picks=[
                dict(s, price=template["price"], name=template["name"])
                for s in candidates(self.signals, CFG)
            ],
        )
        self.assertTrue(self.freeze())
        with patch("radar.strategy.classic_archive.json.loads", wraps=json.loads) as loads:
            page = self.query(page=416)
        self.assertEqual(page["total"], 10400)
        self.assertEqual(page["pages"], 416)
        self.assertEqual(len(page["rows"]), 25)
        self.assertEqual(loads.call_count, 26)
        self.assertEqual(page, classic_archive.query(self.db, {"page": 416}))
        self.assertEqual(self.query(code="600")["total"], 1300)

    def test_publication_survives_reopen_and_mode_switch(self):
        with tempfile.TemporaryDirectory() as folder:
            core = Core(folder)
            try:
                self.assertTrue(
                    core.publish(
                        self.summary, set(self.quotes), universe=self.universe, blocked=self.blocked
                    )
                )
                self.assertEqual(core.last_report(), self.report)
                result = classic_archive.query(core.db.connection)
                self.assertEqual(result["total"], len(self.signals))
                core.switch("live")
                self.assertFalse(classic_archive.query(core.db.connection)["dates"])
                core.switch("demo")
                self.assertEqual(classic_archive.query(core.db.connection), result)
            finally:
                core.db.close()


if __name__ == "__main__":
    unittest.main()
