"""固定收盘样本核对自定义规则、前瞻隔离、交易日定位、超额及可复查报告。"""

import csv
import json
import tempfile
import threading
import unittest
from copy import deepcopy
from datetime import datetime
from unittest.mock import patch

from radar.app import core
from radar.backtest import event_study
from radar.market import demo
from radar.strategy import rules

CODES = ["000001", "000063", "600036", "600519", "601899"]
INDEX = "sh000300"
DATES = [b["date"] for b in demo.history("000001")]
DAYS = DATES[DATES.index("2025-09-26") :]
RULE = dict(name="收盘涨幅", logic="all", conditions=[dict(metric="change", days=1, op=">=", value=2)])


class Study(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.c = core.Core(folder.name)
        self.addCleanup(lambda: self.c.db.close())
        self.path = self.c.home / "demo.sqlite3"
        self.db = self.c.db.connection
        self.cancel = threading.Event()
        self.messages = []

    def params(self, **options):
        args = dict(pool="custom", codes=CODES[0], start=DAYS[1], end=DAYS[1], rule=RULE, dedupe=False)
        return event_study.prepare(self.c, {**args, **options})

    def compute(self, p):
        return event_study.compute(self.path, p, self.cancel, self.messages.append)

    def prices(self, code, values, days=DAYS):
        self.c.db.save_bars(
            code,
            [
                dict(date=d, open=v, high=v, low=v, close=v, volume=1000000, amount=v * 1000000)
                for d, v in zip(days, values)
            ],
        )

    def test_demo_defaults_and_current_screen_share_rule(self):
        menu = event_study.options(self.c)
        self.assertTrue(menu["templates"])
        self.assertTrue(menu["metrics"])
        self.assertEqual(menu["runs"], [])
        p = event_study.prepare(self.c, menu["defaults"])
        result = self.compute(p)
        self.assertTrue(result["rows"])
        self.assertEqual(result["metrics"], menu["metrics"])
        for row in result["rows"][:10]:
            match = rules.evaluate(p["rule"], demo.history(row["code"]), row["date"])
            self.assertTrue(match["matched"])
            self.assertEqual(row["close"], match["close"])
            for check in match["checks"]:
                self.assertIn(check["label"], row["reason"])
                self.assertIn(str(check["actual"]), row["reason"])
        self.assertTrue(any(item["available"] for item in result["summary"]))
        self.assertIn("幸存者偏差", "".join(result["info"]["warnings"]))

    def test_exact_offsets_after_end_distribution_paired_excess(self):
        for code, change in zip(CODES, [-6, -5, 0, 5, 7]):
            self.prices(code, [97, 100, 100 + change] + [100] * 19)
        self.prices(INDEX, [4000, 4000, 4040] + [4000] * 19)
        result = self.compute(self.params(codes=CODES))
        self.assertEqual([s["days"] for s in result["summary"]], [1, 3, 5, 10, 20])
        first = result["summary"][0]
        self.assertEqual(first["bins"], [1, 1, 1, 1, 1])
        self.assertEqual((first["winRate"], first["median"], first["mean"]), (40, 0, 0.2))
        self.assertEqual((first["paired"], first["excess"]), (5, -0.8))
        self.assertEqual(result["months"], [dict(month="2025-09", count=5, summary=result["summary"])])
        row = result["rows"][0]
        self.assertEqual(row["date"], "2025-09-29")
        self.assertEqual(row["forward"][1]["date"], "2025-10-10")
        self.assertEqual(row["forward"][-1]["change"], 0)
        self.assertEqual(row["forward"][0]["excess"], -7)

    def test_future_revisions_change_measurement_only_and_gaps_do_not_move_dates(self):
        self.prices(CODES[0], [97, 100, 110, 109, 101])
        p = self.params()
        with patch.object(rules, "evaluate_window", wraps=rules.evaluate_window) as evaluate:
            original = self.compute(p)["rows"][0]
        self.assertEqual(evaluate.call_count, 1)
        self.assertEqual([b["date"] for b in evaluate.call_args.args[1]], DAYS[:2])
        self.prices(CODES[0], [90], DAYS[2:])
        changed = self.compute(p)["rows"][0]
        self.assertEqual(original.pop("forward")[0]["change"], 10)
        self.assertEqual(changed.pop("forward")[0]["change"], -10)
        self.assertEqual(original, changed)
        with self.db:
            self.db.execute("UPDATE bars SET finalized=0 WHERE code=? AND date=?", (CODES[0], DAYS[2]))
            self.db.execute("DELETE FROM bars WHERE code=? AND date=?", (INDEX, DAYS[4]))
        r = self.compute(p)
        one, three = r["summary"][:2]
        self.assertEqual((one["available"], one["missing"], one["pending"]), (0, 1, 0))
        self.assertIsNone(one["winRate"])
        self.assertEqual((three["available"], three["mean"], three["paired"]), (1, 1, 0))
        self.assertIsNone(three["excess"])
        self.assertEqual(r["rows"][0]["forward"][0]["date"], DAYS[2])

    def test_no_gaps_in_rule_window_and_no_carry_into_pending(self):
        self.prices(CODES[0], [97, 100, 105])
        with self.db:
            self.db.execute("DELETE FROM bars WHERE code=? AND date=?", (CODES[0], DAYS[1]))
        r = self.compute(self.params(end=DAYS[2]))
        self.assertEqual((r["info"]["missing"], r["info"]["available"]), (2, 0))
        self.assertEqual(r["rows"], [])
        self.assertIsNone(r["summary"][0]["mean"])
        self.prices(CODES[0], [97, 100], DAYS[-2:])
        p = self.params(start=DAYS[-1], end=DAYS[-1])
        r = self.compute(p)
        for period in r["summary"]:
            self.assertEqual((period["pending"], period["missing"]), (1, 0))
        self.assertTrue(all(item["change"] is None for item in r["rows"][0]["forward"]))

    def test_partial_any_matches_single_day_screen_and_rejects_broken_history(self):
        self.prices(CODES[0], [97, 100, 107, 112])
        bars = self.c.db.bars(CODES[0])
        by_day = {b["date"]: b for b in bars}
        self.c.db.save_bars(
            CODES[0],
            [
                dict(by_day[DAYS[1]], prev=101),
                dict(by_day[DAYS[2]], adjusted=True),
            ],
        )
        rule = dict(
            name="缺项核对",
            logic="any",
            conditions=[
                dict(metric="change", days=1, op=">", value=1),
                dict(metric="close", op=">=", value=100),
            ],
        )
        p = self.params(rule=rule, end=DAYS[3])
        r = self.compute(p)
        self.assertEqual([row["date"] for row in r["rows"]], [DAYS[3], DAYS[1]])
        self.assertTrue(all("缺失" in row["reason"] for row in r["rows"]))
        self.assertEqual(r["info"]["missing"], 1)
        for day in DAYS[1:4]:
            screen = rules.request(
                self.c, "screen21", dict(rule=rule, pool=p["pool"], codes=p["codes"], day=day)
            )
            self.assertEqual(screen["matched"], sum(row["date"] == day for row in r["rows"]))
        strict = self.compute(self.params(rule=dict(rule, logic="all"), end=DAYS[3]))
        self.assertEqual((strict["info"]["missing"], strict["rows"]), (3, []))

    def test_dedupe_uses_first_signal_plus_twenty_sessions_per_stock(self):
        for code in CODES[:2]:
            self.prices(code, [round(10 * 1.03**i, 2) for i in range(24)])
        p = self.params(codes=CODES[:2], end=DAYS[23], dedupe=True)
        r = self.compute(p)
        info = r["info"]
        self.assertEqual((info["rawCount"], info["skipped"], info["signalCount"]), (46, 42, 4))
        self.assertEqual([row["date"] for row in r["rows"]], [DAYS[22]] * 2 + [DAYS[1]] * 2)
        self.assertEqual(sum(m["count"] for m in r["months"]), 4)
        full = self.compute(dict(p, dedupe=False))
        self.assertEqual(len(full["rows"]), 46)
        with patch.object(event_study, "_MAX_ROWS", 3), self.assertRaisesRegex(ValueError, "超过"):
            self.compute(p)
        self.assertEqual(event_study.recent(self.db), [])

    def test_bounds_invalid_options_and_intraday(self):
        for kw in (
            dict(start="2025-10-01", end="2025-10-09"),
            dict(start=DAYS[2]),
            dict(end="2026-01-06"),
            dict(pool="archive"),
            dict(codes=""),
            dict(dedupe=1),
            dict(rule={}),
        ):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.params(**kw)
        p = self.params()
        before = datetime(2025, 9, 29, 14, 59, 59)
        with (
            patch("radar.base.timing.now", return_value=before),
            self.assertRaisesRegex(ValueError, "尚未收盘"),
        ):
            self.compute(p)
        with patch("radar.backtest.daily.now", return_value=before), self.assertRaises(ValueError):
            self.params()

    def test_cancellation_and_partial_runs_do_not_save(self):
        self.prices(CODES[0], [97, 100])
        p = self.params()
        for phase in ("核对收盘", "逐日检验", "统计收盘"):
            self.cancel.clear()
            with self.assertRaises(InterruptedError):
                event_study.compute(
                    self.path, p, self.cancel, lambda msg: self.cancel.set() if phase in msg else None
                )
        self.cancel.clear()
        r = self.compute(p)
        bad = deepcopy(r)
        bad["rows"][0]["forward"].pop()
        missing_month = deepcopy(r)
        missing_month["months"][0]["summary"].pop()
        for partial in [
            {},
            bad,
            missing_month,
            dict(r, rows=[]),
            dict(r, summary=[]),
            dict(r, months=[]),
        ]:
            with self.assertRaises(ValueError):
                event_study.save(self.db, p, partial)
        self.assertEqual(event_study.recent(self.db), [])

    def test_report_snapshot_export_atomicity_and_mode_isolation(self):
        self.prices(CODES[0], [97, 100, 110])
        rule_id = rules.request(self.c, "saveRule21", dict(rule=RULE))["saved"]
        rule = event_study.options(self.c)["rules"][0]
        p = self.params(rule=rule)
        quote = dict(self.c.q[CODES[0]], name="=3+4")
        with self.db:
            self.db.execute("UPDATE quotes SET data=? WHERE code=?", (json.dumps(quote), CODES[0]))
        key = event_study.save(self.db, p, self.compute(p))
        saved = event_study.report(self.db, str(key))
        rules.request(self.c, "deleteRule21", dict(id=rule_id))
        self.assertEqual(event_study.options(self.c)["rules"], [])
        self.assertEqual(saved["params"]["rule"], rule)
        self.prices(CODES[0], [97, 99, 90])
        self.assertEqual(event_study.report(self.db, key), saved)
        self.assertEqual(event_study.recent(self.db)[0]["signalCount"], 1)
        for missing in (None, True, 0, -1, "1a", 2**63, 111):
            with self.assertRaises(ValueError):
                event_study.report(self.db, missing)
        path = self.path.with_name("信号明细.csv")
        event_study.export_csv(self.db, key, path)
        with path.open(encoding="utf-8-sig", newline="") as f:
            (row,) = list(csv.DictReader(f))
        self.assertEqual(row["代码"], CODES[0])
        self.assertEqual(row["简称"], "'=3+4")
        self.assertEqual(row["1日状态"], "可用")
        self.assertEqual(float(row["1日涨跌幅（%）"]), 10)
        self.assertEqual(row["入选依据"], saved["rows"][0]["reason"])
        old = path.read_bytes()
        with (
            patch("radar.backtest.event_study.os.replace", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            event_study.export_csv(self.db, key, path)
        self.assertEqual(path.read_bytes(), old)
        with self.assertRaises(ValueError):
            event_study.export_csv(self.db, key, self.path)
        self.c.switch("live")
        self.assertEqual(event_study.recent(self.c.db.connection), [])
        with self.assertRaises(ValueError):
            event_study.report(self.c.db.connection, key)


if __name__ == "__main__":
    unittest.main()
