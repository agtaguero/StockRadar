"""策略工坊的数值、时序、表达式、存储和后台筛选离线回归。"""

import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from radar.app import core
from radar.base import sessions as trading
from radar.market import demo
from radar.strategy import formulas as formula26
from radar.strategy import indicators as indicators26
from radar.strategy import rules as rules21


def term(key="close", n=0, op=">", value=0, period="D", streak=1):
    return dict(metric=key, days=n, op=op, value=value, period=period, streak=streak)


def group(*items, logic="all"):
    return dict(logic=logic, conditions=list(items))


def rule(*items, sell=None):
    return dict(name="策略甲", buy=group(*items), sell=sell, takeProfit=10, stopLoss=5)


def bars(prices, start="2025-01-02"):
    day = date.fromisoformat(start)
    result = []
    for i, close in enumerate(prices, 1):
        result.append(
            dict(
                date=day.isoformat(),
                open=close,
                high=close + 1,
                low=close - 1,
                close=close,
                volume=i * 10000,
                amount=close * i * 10000,
            )
        )
        day = trading.next_session(day)
    return result


class Indicators(unittest.TestCase):
    def test_numeric_reference_and_metadata(self):
        history = bars([10, 11, 12, 13])
        expected = [
            ("rsi", 2, 100),
            ("wr", 3, 25),
            ("cci", 3, 100),
            ("bollUpper", 3, 13.63299316),
            ("bollMiddle", 3, 12),
            ("bollLower", 3, 10.36700684),
            ("bollPercent", 3, 80.61862178),
            ("atr", 2, 2),
            ("plusDI", 2, 50),
            ("minusDI", 2, 0),
            ("adx", 2, 100),
            ("obv", 0, 9),
            ("chipCost", 2, 12.57142857),
            ("chipProfit", 2, 100),
            ("ma", 2, 12.5),
            ("change", 2, 18.18181818),
        ]
        hit = formula26.evaluate(rule(*(term(k, n, "=", v) for k, n, v in expected)), history)
        self.assertEqual([c["actual"] for c in hit["checks"]], [x[2] for x in expected])
        self.assertTrue(hit["matched"])
        self.assertEqual(hit["passed"], len(expected))
        kdj = rule(*(term("kdj" + key, 2) for key in "KDJ"))
        self.assertEqual(
            [x["actual"] for x in formula26.evaluate(kdj, history[:2])["checks"]],
            [55.55555556, 51.85185185, 62.96296296],
        )
        self.assertEqual(len(formula26.METRICS), len(indicators26.BY_KEY))
        self.assertIn("非真实", indicators26.BY_KEY["chipCost"]["description"])
        self.assertIn("估算", indicators26.BY_KEY["chipProfit"]["label"])

    def test_events_and_zero_ranges(self):
        def actual(item, history):
            return formula26.evaluate(rule(item), history)["checks"][0]["actual"]

        self.assertIsNone(actual(term("macdGold"), bars([10] * 33 + [11])))
        self.assertEqual(actual(term("macdGold"), bars([10] * 34 + [11])), 1)
        self.assertEqual(actual(term("macdDeath"), bars([10] * 34 + [9])), 1)
        self.assertEqual(actual(term("macdGold"), bars([10] * 34 + [11, 12])), 0)
        self.assertEqual(actual(term("maBull"), bars(range(10, 70))), 1)
        self.assertEqual(actual(term("maBull"), bars([10] * 60)), 0)
        self.assertEqual(actual(term("divergence", 2), bars([13, 12, 11])), 1)
        declining_volume = bars([10, 11, 12])
        declining_volume[-1]["volume"] = 5000
        self.assertEqual(actual(term("divergence", 2), declining_volume), -1)
        flat = [dict(b, high=10, low=10) for b in bars([10] * 4)]
        for key in ("cci", "wr", "bollPercent"):
            self.assertIsNone(actual(term(key, 2), flat))
        self.assertEqual(actual(term("rsi", 2), flat), 50)
        self.assertEqual(actual(term("kdjJ", 2), flat), 50)
        self.assertEqual(actual(term("atr", 2), flat), 0)

    def test_every_metric_complete_history_equals_cutoff(self):
        history = bars([10 + i % 6 for i in range(90)])
        cutoff = history[67]["date"]
        shock = [*history[:68], *(dict(b, close=800, high=810) for b in history[68:])]
        series = formula26.prepare_series(shock)
        for meta in formula26.METRICS:
            with self.subTest(key=meta["key"]):
                r = rule(term(meta["key"], meta["days"], streak=3))
                flags = series.signals(r)
                hit = series.evaluate(r, cutoff)
                self.assertEqual(hit, formula26.evaluate(r, history[:68]))
                self.assertEqual(flags[cutoff], (hit["matched"] if hit["available"] else None, False))
                self.assertEqual(series.signals(r, cutoff, cutoff), {cutoff: flags[cutoff]})
                json.dumps(hit, allow_nan=False)


class Expressions(unittest.TestCase):
    def test_calendar_only_publishes_complete_weeks_and_months(self):
        # 9 月 30 日（周二）为国庆长假前最后交易日，也是当周最后交易日。
        history = bars(range(10, 38), "2025-09-01")
        days = {b["date"]: b for b in history}
        r = rule(term(), term(period="W", streak=2), term(period="M"))
        series = formula26.prepare_series(history)
        early = series.evaluate(r, "2025-09-29")
        self.assertEqual([c["asOf"] for c in early["checks"]], ["2025-09-29", "2025-09-26", ""])
        self.assertFalse(early["available"])
        last = series.evaluate(r, "2025-09-30")
        self.assertTrue(last["matched"])
        self.assertEqual(
            last["checks"][1]["values"], [days[d]["close"] for d in ("2025-09-26", "2025-09-30")]
        )
        later = series.evaluate(r, "2025-10-09")
        self.assertEqual(later["checks"][1:], last["checks"][1:])
        signals = series.signals(r, "2025-09-29", "2025-10-09")
        self.assertEqual([x[0] for x in signals.values()], [None, True, True])
        self.assertEqual(series.signals(r, "2025-10-09", "2025-10-09"), {"2025-10-09": (True, False)})
        self.assertFalse(formula26.evaluate(r, history[1:], "2025-09-30")["available"])
        broken = history[:16] + history[17:]
        self.assertFalse(formula26.evaluate(r, broken, "2025-09-30")["available"])
        incomplete = bars([10, 11, 12], "2025-12-03")
        self.assertFalse(formula26.evaluate(rule(term(period="W")), incomplete)["available"])

    def test_nested_streak_partial_and_sell(self):
        history = bars([10, 11, 12, 13, 14], "2025-12-01")
        history[2]["amount"] = 0
        r = rule(
            term("change", 1, streak=3),
            group(term("amount", period="W"), term(), logic="any"),
            sell=group(term("change", 1, "<", 0)),
        )
        hit = formula26.evaluate(r, history)
        self.assertTrue(hit["matched"])
        self.assertEqual(hit["missing"], 1)
        self.assertEqual(hit["checks"][0]["values"], [9.09090909, 8.33333333, 7.69230769])
        self.assertIn("任一", hit["checks"][1]["path"])
        self.assertIn("成交额", hit["checks"][1]["reason"])
        self.assertFalse(formula26.evaluate(r, history, side="sell")["matched"])
        self.assertEqual(
            list(formula26.prepare_series(history).signals(r).values()),
            [(None, None), (None, False), (None, False), (True, False), (True, False)],
        )
        r["buy"]["conditions"][1]["logic"] = "all"
        self.assertFalse(formula26.evaluate(r, history)["available"])
        with self.assertRaises(ValueError):
            formula26.evaluate(rule(term()), history, side="sell")

    def test_invalid_rows_gaps_and_unconfirmed_close(self):
        history = bars([10, 11, 12])
        r = rule(term("change", 1))
        with self.assertRaises(ValueError):
            formula26.evaluate(r, history + history)
        with self.assertRaises(ValueError):
            formula26.evaluate(r, [dict(history[0], code="000001"), dict(history[1], code="000002")])
        for changes in (
            dict(prev=9),
            dict(suspended=True),
            dict(adjusted=True),
            dict(exRight=True),
            dict(volume=0),
            dict(close=12.001),
            dict(high=5),
            dict(finalized=False),
        ):
            with self.subTest(changes=changes):
                changed = [*history[:-1], dict(history[-1], **changes)]
                result = formula26.evaluate(r, changed, history[-1]["date"])
                self.assertFalse(result["available"])
        self.assertFalse(formula26.evaluate(r, history[::2])["available"])
        with patch.object(rules21.timing, "now", return_value=datetime(2025, 1, 6, 14, 59)):
            self.assertEqual(formula26.evaluate(r, history)["day"], "2025-01-03")
            with self.assertRaises(ValueError):
                formula26.evaluate(r, history, "2025-01-06")

    def test_json_round_trip_and_validation(self):
        r = rule(term())
        raw = formula26.export_json(dict(r, id=9))
        self.assertEqual(formula26.import_json(raw.encode("utf-8-sig")), r)
        self.assertNotIn("id", json.loads(raw)["rule"])
        for invalid in (
            "[]",
            "{}",
            "[" * 1200 + "]" * 1200,
            b"\xff",
            " " * 65537,
            raw.replace('"version": 1', '"version": true'),
            raw.replace('"version": 1', '"version": 1, "version": 1'),
            raw.replace('"stopLoss": 5', '"stopLoss": NaN'),
            raw.replace('"close"', '"__import__(1)"'),
            raw.replace('"stopLoss": 5', '"stopLoss": 5, "script": "x"'),
        ):
            with self.assertRaises(ValueError):
                formula26.import_json(invalid)
        for bad in (
            None,
            [],
            dict(r, id=False),
            dict(r, name=" "),
            dict(r, sell={}),
            dict(r, buy=group()),
            dict(r, takeProfit=1001),
            dict(r, stopLoss=-1),
            rule(group(group(group(group(term()))))),
            rule(*([term()] * 21)),
            rule(dict(term(), expression="close > 10")),
        ):
            with self.assertRaises(ValueError):
                formula26.normalize(bad)
        for invalid in (
            dict(metric=[]),
            dict(days=True),
            dict(days=1),
            dict(streak=False),
            dict(streak=21),
            dict(value=True),
            dict(value=float("inf")),
            dict(value="1"),
            dict(period="Q"),
            dict(op="=="),
            dict(op=[]),
        ):
            with self.assertRaises(ValueError):
                formula26.normalize(rule(dict(term(), **invalid)))


class Workshop(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "live.sqlite3")
        Path(folder.name, "mode").write_text("live")
        self.c = core.Core(folder.name)
        self.addCleanup(lambda: self.c.db.close())
        self.history = bars([10, 11, 12, 13, 14], "2025-12-01")
        self.c.db.save_bars("000001", self.history)
        self.c.db.save_bars("600519", self.history[:-1])

    def ask(self, op="screen26", **x):
        return formula26.request(self.c, op, x)

    def test_storage_legacy_and_demo_templates(self):
        legacy = dict(name="策略甲", logic="all", conditions=[dict(metric="close", op=">", value=0)])
        rules21.request(self.c, "saveRule21", dict(rule=legacy))
        r = rule(term())
        saved = self.ask("saveFormula26", rule=r)
        self.assertEqual(saved["rules"], [dict(r, id=saved["saved"])])
        self.assertIsNone(saved["legacy"][0]["sell"])
        self.assertNotIn("id", saved["legacy"][0])
        with self.assertRaisesRegex(ValueError, "同名"):
            self.ask("saveFormula26", rule=r)
        edited = dict(saved["rules"][0], name="策略乙")
        self.ask("saveFormula26", rule=edited)
        self.c.switch("demo")
        menu = self.ask("formula26")
        self.assertEqual(menu["rules"], [])
        self.assertEqual(menu["last"], demo.AS_OF[:10])
        for template in menu["templates"]:
            for side in ("buy", "sell"):
                page = self.ask(rule=template, side=side)
                self.assertGreater(page["matched"], 0)
                self.assertEqual(page["missing"], 0)
                row = page["rows"][0]
                bars = self.c.db.bars(row["code"])
                self.assertEqual(row["checks"], formula26.evaluate(template, bars, side=side)["checks"])
        self.c.switch("live")
        self.assertEqual(self.ask("formula26")["rules"], [edited])
        self.assertEqual(self.ask("deleteFormula26", id=edited["id"])["rules"], [])
        self.assertEqual(len(rules21.request(self.c, "rules21", {})["rules"]), 1)

    def test_calendar_screen_blacklist_and_changed_data(self):
        r = rule(term("change", 1), sell=group(term("change", 1, "<", 0)))
        page = self.ask(rule=r, filter="all")
        self.assertEqual((page["day"], page["matched"], page["missing"]), ("2025-12-05", 1, 1))
        self.assertEqual(self.ask(rule=r, day="2025-12-04")["matched"], 2)
        self.assertEqual(self.ask(rule=r, side="sell")["matched"], 0)
        self.assertEqual(len(formula26.screen(self.c, r)), 2)
        self.c.db.watch("000001", "黑名单")
        page = self.ask(rule=r, pool="custom", codes="000001,600519")
        self.assertEqual((page["blocked"], page["universe"], page["matched"]), (1, 1, 0))
        self.c.db.save_bars("600519", self.history[-1:])
        self.assertEqual(self.ask(rule=r)["matched"], 1)
        for params in (
            dict(page=True),
            dict(side="x"),
            dict(filter="x"),
            dict(day="2025-12-06"),
            dict(pool="x"),
            dict(sort="x"),
            dict(desc=1),
        ):
            with self.assertRaises(ValueError):
                self.ask(rule=r, **params)

    def test_background_cancel_cached_pagination_and_staleness(self):
        args = dict(
            rule=rule(term()), filter="all", pool="custom", codes=[f"{i:06}" for i in range(1, 151)]
        )
        page, task = formula26.prepare(self.c, args)
        self.assertIsNone(page)
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            formula26.compute(self.path, task, cancel, lambda message: None)
        progress = []
        cancel.clear()
        with ThreadPoolExecutor(max_workers=1) as thread:
            rows = thread.submit(formula26.compute, self.path, task, cancel, progress.append).result()
        self.assertTrue(progress)
        self.assertEqual(formula26.finish(self.c, task, rows)["pages"], 7)
        second, next_task = formula26.prepare(self.c, dict(deepcopy(args), page=2))
        self.assertIsNone(next_task)
        self.assertEqual(second["page"], 2)
        self.c.db.watch("000001", "黑名单")
        with self.assertRaisesRegex(ValueError, "已更新"):
            formula26.finish(self.c, task, rows)


if __name__ == "__main__":
    unittest.main()
