"""Synthetic minute paths, right-boundary rules and coverage."""

import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace

from radar.app import core
from radar.backtest import minute as lab
from radar.backtest import minute_engine as eng
from radar.market import execution as execution16
from radar.market import minute_bars as metric18

A = "2026-12-07"
B = "2026-12-08"
C = "600036"
PARAMS = dict(lab.DEFAULTS, code=C, period=1, costs=execution16.validate_costs(), mode="live")


def minute(slot, price=10.0, size=100000, day=A):
    return dict(
        time=day + " " + eng.clock(slot) + ":00",
        open=price,
        high=price,
        low=price,
        close=price,
        volume=size,
        amount=size * price,
    )


def early():
    return [minute(i) for i in range(1, 16)] + [
        minute(16, 10.20),
        minute(17, 10.30),
        minute(18, 9.5),
        minute(240, 9.5),
    ]


class Engine(unittest.TestCase):
    def test_future_cannot_change_past(self):
        runs = []
        for later in [9.4, 10.2, 10.8]:
            engine = eng.Engine(PARAMS)
            rows = early()[:17] + [minute(k, later) for k in range(18, 241)]
            engine.day(0, A, rows, 10)
            runs.append(engine.report())
        for r in runs:
            self.assertEqual(r["signals"][0], runs[0]["signals"][0])
            self.assertEqual(r["orders"][0], runs[0]["orders"][0])
            self.assertEqual(r["orders"][0]["created"], A + " 09:46:00")
            self.assertEqual(r["orders"][0]["time"], A + " 09:47:00")
            self.assertGreater(r["orders"][0]["price"], 10.30)
            self.assertFalse(r["trades"])
        self.assertTrue(runs[0]["pending"])
        self.assertFalse(runs[1]["pending"])

    def test_t1_and_partial_exits(self):
        engine = eng.Engine(PARAMS)
        engine.day(0, A, early(), 10)
        self.assertTrue(engine.signals[1]["deferred"])
        self.assertEqual(len(engine.orders), 1)
        engine.day(1, B, [minute(1, 9.5, 5000, B), minute(2, 9.51, 100000, B)], 9.5)
        self.assertTrue(engine.orders[1]["partial"])
        self.assertEqual(engine.orders[1]["qty"], 200)
        self.assertFalse(engine.orders[2]["partial"])
        self.assertEqual(engine.qty, 0)
        self.assertLess(engine.cash, engine.start)
        self.assertAlmostEqual(engine.trades[0]["pnl"], (engine.cash - engine.start) / 100)

    def test_down_queue_held_for_next(self):
        engine = eng.Engine(PARAMS)
        engine.day(0, A, early(), 10)
        engine.day(1, B, [minute(1, 8.55, day=B), minute(2, 9.30, day=B)], 9.5)
        self.assertIn("跌停", engine.orders[1]["reason"])
        self.assertTrue(engine.orders[2]["ok"])
        self.assertEqual(engine.orders[2]["time"], B + " 09:32:00")

    def test_ioc_cannot_jump_gaps(self):
        engine = eng.Engine(PARAMS)
        engine.day(0, A, early()[:16] + [minute(18, 10.2)], 10)
        self.assertFalse(engine.orders[0]["ok"])
        self.assertIn("缺失", engine.orders[0]["reason"])
        self.assertFalse(engine.qty)

    def test_15min_complete_never_crosses_lunch(self):
        rows = [minute(i) for i in range(1, 241)]
        for size in [1, 5, 15]:
            candles = metric18.chart(rows, size)
            self.assertEqual(candles[120 // size - 1]["time"], A + " 11:30:00")
            self.assertEqual(candles[120 // size]["time"], minute(120 + size)["time"])
            self.assertTrue(all(c["complete"] for c in candles))
        r = eng.grade(A, rows[:237] + rows[239:], 15, 10)
        self.assertEqual(r["missing"], 0)
        self.assertTrue(r["auction"])
        self.assertEqual(eng.grade(A, rows[1:], 15, 10)["missing"], 1)
        self.assertEqual(eng.grade(A, rows[1:], 15, 10)["complete"], 15)
        engine = eng.Engine(PARAMS)
        engine.signal(minute(120), "buy", "午休测试")
        engine.order(minute(121), 0, 10)
        self.assertTrue(engine.orders[0]["ok"])

    def test_rejection_and_lot(self):
        for slot, price, vol, reason in [
            (1, 11, 10000, "涨停"),
            (2, 10, 100, "量能"),
            (3, 10, 0, "无成交"),
            (240, 10, 1000, "集合竞价"),
        ]:
            self.assertIn(
                reason, eng.match(PARAMS, "buy", minute(slot, price, vol), 10, 10000000, 0)["reason"]
            )
        result = eng.match(PARAMS, "buy", minute(10, 10, 6000), 10, 10000000, 0)
        self.assertTrue(result["partial"])
        self.assertEqual(result["qty"], 300)
        self.assertGreater(result["fees"], 0)
        self.assertFalse(eng.match(PARAMS, "buy", minute(10), None, 10000000, 0)["ok"])

    def test_no_amount_no_vwap(self):
        rows = [dict(minute(i), amount=None) for i in range(1, 121)]
        engine = eng.Engine(dict(PARAMS, rule="cross"))
        g = engine.day(0, A, rows, 10)
        self.assertFalse(engine.signals)
        self.assertEqual(g["noAmount"], 120)


class Use(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.c = core.Core(self.root)
        self.addCleanup(lambda: self.c.db.close())

    def test_six_rules_on_three_periods(self):
        opts = lab.options(self.c, {})["defaults"]
        for rule in eng.RULES:
            attempts = 0
            for k in (1, 5, 15):
                p = lab.parameters(self.c, dict(opts, rule=rule, period=k))
                result = lab.compute(self.root / "demo.sqlite3", p)
                self.assertEqual(result["count"], 4800)
                self.assertEqual(result["missing"], 0)
                self.assertEqual(result["coverage"][0]["complete"], 240 // k)
                attempts += len(result["signals"])
                for o in result["orders"]:
                    if o["ok"]:
                        self.assertGreater(o["time"], o["created"])
            self.assertGreater(attempts, 0)

    def test_persistent_report_and_integrity(self):
        p = lab.parameters(self.c, lab.options(self.c, {})["defaults"])
        result = lab.compute(self.root / "demo.sqlite3", p)
        idx = lab.save(self.c.db.connection, result)
        self.c.switch("live")
        with self.assertRaises(ValueError):
            lab.report(self.c.db.connection, idx)
        self.c.switch("demo")
        self.assertEqual(lab.report(self.c.db.connection, idx)["totals"], result["totals"])
        with self.c.db.connection as db:
            db.execute("UPDATE runs39 SET detail='{}'")
        with self.assertRaises(ValueError):
            lab.report(self.c.db.connection, idx)
        cancel = Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            lab.compute(self.root / "demo.sqlite3", p, cancel)

    def test_csv_preview_and_no_overwrite(self):
        self.c.switch("live")
        desk = lab.Desk(SimpleNamespace(core=self.c, jobs={}))
        path = self.root / "sample.csv"
        text = "代码,时间,开盘,最高,最低,收盘,成交量,成交额\n600036,2026-12-07 09:31,10,11,9,10,3000,30000\n"
        path.write_text(text)
        preview = desk.stage_csv(path)
        self.assertEqual(preview["count"], 1)
        self.assertFalse(lab.available(self.c, C))
        desk.request("applyMinutes39", dict(token=preview["token"], confirm=True))
        self.assertEqual(desk.stage_csv(path)["ignored"], 1)
        o = lab.options(self.c, {"code": C})["defaults"]
        data = lab.compute(self.root / "live.sqlite3", lab.parameters(self.c, o))
        self.assertEqual(data["missing"], 239)
        self.assertTrue(data["warnings"])
        path.write_text(text.replace("09:31", "12:00"))
        with self.assertRaisesRegex(ValueError, "第 2 行"):
            desk.stage_csv(path)

    def test_out_of_scope(self):
        opts = lab.options(self.c, {})["defaults"]
        for key, val in [
            ("period", 30),
            ("participation", 35),
            ("rule", "bad"),
            ("capital", "inf"),
            ("end", "2030-01-01"),
        ]:
            with self.assertRaises(ValueError):
                lab.parameters(self.c, dict(opts, **{key: val}))
