"""条件引擎、行情快照、规则持久化和工作线程的离线回归测试。"""

import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from radar.app import core
from radar.market import demo
from radar.strategy import rules as rules21

BARS = [
    dict(date="2025-12-15", open=9, high=11, low=8, close=10, volume=100, amount=1000),
    dict(date="2025-12-16", open=11, high=13, low=10, close=12, volume=300, amount=3400),
    dict(date="2025-12-17", open=13, high=16, low=11, close=15, volume=400, amount=2e8),
]


def condition(key, n=0, op=">", value=0):
    return dict(metric=key, days=n, op=op, value=value)


def rule(*items, logic="all"):
    return dict(name="我的条件", logic=logic, conditions=list(items))


PRICE = rule(condition("close"))


class Indicators(unittest.TestCase):
    def test_values_units_and_inclusive_thresholds(self):
        expected = [
            ("change", 2, 50),
            ("bias", 2, 11.11111111),
            ("volumeRatio", 2, 2),
            ("breakout", 2, 15.38461538),
            ("ma", 2, 13.5),
            ("drawdown", 3, 0),
            ("close", 0, 15),
            ("amplitude", 0, 41.66666667),
            ("amount", 0, 2),
            ("gap", 0, 8.33333333),
        ]
        r = rule(*(condition(k, n, "=", v) for k, n, v in expected))
        self.assertEqual(rules21.lookback(r), 3)
        hit = rules21.evaluate(r, BARS)
        self.assertTrue(hit["matched"])
        self.assertEqual(hit["passed"], 10)
        self.assertEqual(hit["change"], 25)
        self.assertEqual([c["actual"] for c in hit["checks"]], [v for k, n, v in expected])
        for op, match in ((">=", True), ("<=", True), (">", False), ("<", False)):
            r = rule(condition("change", 1, op, 25))
            self.assertEqual(rules21.evaluate(r, BARS)["matched"], match)

    def test_cutoff_gaps_and_malformed_bars(self):
        r = rule(condition("change", 1))
        day = BARS[1]["date"]
        hit = rules21.evaluate(r, BARS, day)
        self.assertEqual(hit, rules21.evaluate(r, BARS[:2], day))
        self.assertEqual(hit["change"], 20)
        provisional = [*BARS[:2], dict(BARS[2], finalized=False)]
        self.assertEqual(rules21.evaluate(r, provisional), hit)
        self.assertFalse(rules21.evaluate(r, provisional, BARS[-1]["date"])["available"])
        self.assertFalse(rules21.evaluate(r, BARS[::2])["available"])
        for changes in (
            dict(prev=11),
            dict(suspended=True),
            dict(exRight=True),
            dict(adjusted=True),
            dict(high=2),
            dict(volume=0),
            dict(close=float("nan")),
            dict(close=15.001),
        ):
            with self.subTest(changes=changes):
                result = rules21.evaluate(r, [*BARS[:2], dict(BARS[-1], **changes)])
                self.assertFalse(result["available"])
                self.assertIsNone(result["checks"][0]["passed"])
                json.dumps(result, allow_nan=False)
        with self.assertRaises(ValueError):
            rules21.evaluate(r, [*BARS, BARS[-1]])
        with self.assertRaises(ValueError):
            rules21.evaluate(r, BARS, "2025-12-14")

    def test_partial_any_and_all(self):
        bars = [dict(BARS[-1], amount=0)]
        a = condition("amount", op="<=", value=10)
        b = condition("change", 5)
        c = condition("close")
        for logic, items, available, matched in [
            ("all", [a, c], False, False),
            ("any", [a, c], True, True),
            ("any", [a, b], False, False),
            ("any", [a, condition("close", op="<")], True, False),
        ]:
            hit = rules21.evaluate(rule(*items, logic=logic), bars)
            self.assertEqual((hit["available"], hit["matched"]), (available, matched))
            self.assertIsNone(hit["amount"])
            self.assertIn("成交额", hit["checks"][0]["reason"])
        self.assertEqual(rules21.lookback(rule(condition("ma", 60))), 60)

    def test_reject_untrusted_input(self):
        valid = condition("change", 1)
        for invalid in (
            None,
            [],
            dict(PRICE, id=False),
            dict(PRICE, name=" "),
            dict(PRICE, name="x" * 33),
            dict(PRICE, name="a\nb"),
            dict(PRICE, logic="or"),
            dict(PRICE, expression="close > 0"),
            rule(),
            rule(*([valid] * 11)),
            rule("close"),
            rule(dict(valid, code="print(1)")),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                rules21.normalize(invalid)
        for change in (
            dict(days=0),
            dict(days=60),
            dict(days=True),
            dict(days=5.5),
            dict(metric="close"),
            dict(metric=[]),
            dict(metric="__import__('os')"),
            dict(op="=="),
            dict(op=[]),
            dict(value=float("inf")),
            dict(value=float("nan")),
            dict(value=True),
            dict(value="0"),
            dict(value=1e9),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                rules21.normalize(rule(dict(valid, **change)))


class Screen(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        Path(folder.name, "mode").write_text("live")
        self.c = c = core.Core(folder.name)
        self.addCleanup(lambda: self.c.db.close())
        self.db = c.db.connection
        self.path = c.home / "live.sqlite3"
        rules21.setup(self.db)
        c.db.save_bars("000001", BARS)
        c.db.save_bars("600519", BARS[:2])

    def ask(self, op="screen21", **x):
        return rules21.request(self.c, op, x)

    def test_rule_storage_and_mode(self):
        saved = self.ask("saveRule21", rule=PRICE)
        key = saved["saved"]
        self.assertEqual(saved["rules"], [dict(PRICE, id=key)])
        with self.assertRaisesRegex(ValueError, "同名"):
            self.ask("saveRule21", rule=PRICE)
        edit = dict(PRICE, id=key, name="  '研究'  ", logic="any")
        self.ask("saveRule21", rule=edit)
        self.c.switch("demo")
        menu = self.ask("rules21")
        self.assertFalse(menu["rules"])
        self.assertEqual(menu["last"], demo.AS_OF[:10])
        for template in menu["templates"]:
            result = self.ask(rule=template)
            self.assertGreater(result["matched"], 0)
            self.assertEqual(result["universe"], menu["poolCounts"]["local"])
            self.assertEqual(result["missing"], 0)
            self.assertEqual(result["total"], result["matched"])
        self.c.switch("live")
        self.assertEqual(self.ask("rules21")["rules"], [dict(edit, name="'研究'")])
        self.assertFalse(self.ask("deleteRule21", id=key)["rules"])
        for op, x in [
            ("saveRule21", dict(rule=edit)),
            ("deleteRule21", dict(id=key)),
            ("deleteRule21", dict(id=True)),
        ]:
            with self.assertRaises(ValueError):
                self.ask(op, **x)

    def test_consistent_date_and_no_live_price_or_future(self):
        self.c.q["000001"] = dict(name="测试", price=900, time="2025-12-17 10:00:00")
        self.c.db.save_bars("600519", [dict(BARS[-1], finalized=False)])
        self.c.db.save_bars("000001", [dict(BARS[-1], date="2099-12-31")])
        with patch.object(rules21.timing, "now", return_value=datetime(2025, 12, 17, 14, 59)):
            early = self.ask(rule=PRICE)
            self.assertEqual(early["day"], "2025-12-16")
            self.assertEqual([r["close"] for r in early["rows"]], [12, 12])
            with self.assertRaises(ValueError):
                self.ask(rule=PRICE, day="2025-12-17")
        result = self.ask(rule=PRICE, filter="all")
        self.assertEqual(result["day"], "2025-12-17")
        self.assertEqual(result["missing"], 1)
        self.assertEqual([r["close"] for r in result["rows"]], [15, None])
        self.assertEqual(self.ask(rule=PRICE, day="2025-12-16"), early)
        self.assertEqual(self.ask(rule=PRICE, filter="missing")["rows"][0]["code"], "600519")
        with self.db:
            self.db.execute("UPDATE bars SET data='{' WHERE code='000001' AND date='2025-12-17'")
        self.assertEqual(self.ask(rule=PRICE)["available"], 0)

    def test_pools_and_blacklist(self):
        self.c.db.watch("000001", "黑名单")
        self.c.db.watch("600519", "重点关注")
        self.c.db.position("600519", 10, 100)
        self.c.q["600000"] = dict(name="*ST测试")
        for pool in ("watch", "local", "positions"):
            self.assertEqual(rules21.universe(self.c, pool), ["600519"])
        codes = "000001；600519, 600000，688981 300308 600519"
        result = self.ask(rule=PRICE, pool="custom", codes=codes)
        self.assertEqual((result["universe"], result["blocked"], result["excluded"]), (1, 1, 3))
        self.c.config.update(tech=True, growth=True)
        self.assertEqual(rules21.universe(self.c, "custom", codes), ["300308", "600519", "688981"])
        for args in (
            dict(pool="fake"),
            dict(pool="custom", codes="100000"),
            dict(desc=1),
            dict(sort="DROP"),
            dict(page=False),
            dict(filter="all!"),
            dict(day="20250101"),
            dict(pool="custom", codes=[f"{i:06}" for i in range(501)]),
        ):
            with self.assertRaises(ValueError):
                self.ask(rule=PRICE, **args)

    def test_status_sort_and_cache(self):
        self.c.db.save_bars("600519", [dict(BARS[-1], amount=0)])
        r = rule(condition("amount"), condition("close", op=">", value=20), logic="any")
        params = dict(rule=r, filter="all", sort="first")
        result = self.ask(**params)
        self.assertEqual((result["partial"], result["available"], result["matched"]), (1, 2, 1))
        result["rows"][0]["checks"].clear()
        with patch.object(rules21, "_run", side_effect=AssertionError("不应重复计算")):
            for desc in (True, False):
                rows = self.ask(**params, desc=desc)["rows"]
                self.assertEqual([r["code"] for r in rows], ["000001", "600519"])
                self.assertEqual(len(rows[0]["checks"]), 2)
            self.assertEqual(self.ask(rule=r, filter="unmatched")["total"], 1)
        self.c.db.save_bars("600519", [dict(BARS[-1], amount=4e8)])
        self.assertEqual(self.ask(**params)["rows"][0]["code"], "600519")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE bars SET finalized=0 WHERE code='600519'")
        self.assertEqual(self.ask(**params)["available"], 1)

    def test_background_snapshot_cancel_paging_and_stale_result(self):
        params = dict(
            rule=PRICE,
            pool="custom",
            codes=[f"{i:06}" for i in range(1, 301)],
            filter="all",
            sort="code",
            desc=False,
        )
        first, task = rules21.prepare(self.c, params)
        self.assertIsNone(first)
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            rules21.compute(self.path, task, cancel, lambda s: None)
        cancel.clear()
        progress = []
        with ThreadPoolExecutor(max_workers=1) as thread:
            rows = thread.submit(rules21.compute, self.path, task, cancel, progress.append).result()
        self.assertTrue(progress)
        result = rules21.finish(self.c, task, rows)
        self.assertEqual(result["pages"], 13)
        self.assertEqual(len(result["rows"]), 24)
        page, cached = rules21.prepare(self.c, dict(params, page=200))
        self.assertIsNone(cached)
        self.assertEqual(page["page"], 13)
        self.assertEqual(page["rows"][-1]["code"], "000300")
        self.c.db.watch("000001", "黑名单")
        with self.assertRaisesRegex(ValueError, "已更新"):
            rules21.finish(self.c, task, rows)
        self.assertEqual(self.ask(**params)["universe"], 299)


if __name__ == "__main__":
    unittest.main()
