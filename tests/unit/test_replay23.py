import json
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from radar.app import core
from radar.market import demo
from radar.market import execution as execution16
from radar.portfolio import blind_replay as replay23

CODE = "600000"
DAYS = [b["date"] for b in demo.history(CODE)[-65:]]


def series():
    return [
        dict(
            date=day,
            open=10,
            high=10.5,
            low=9.5,
            close=10,
            volume=100000 + i,
            name="测试股票",
            private="内部标记",
            code=CODE,
        )
        for i, day in enumerate(DAYS)
    ]


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.core = core.Core(tmp.name)
        self.addCleanup(lambda: self.core.db.close())
        self.switch("live")
        self.bars = series()
        self.core.q[CODE] = dict(code=CODE, name="测试股票")
        clock = patch.object(replay23.timing, "now", return_value=datetime(2026, 1, 5, 12))
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        # 首版与后续更正都使用同一模拟时钟，避免首版落在更正之后。
        self.core.save_bars(CODE, self.bars)

    def switch(self, mode):
        self.core.switch(mode)
        self.db = self.core.db.connection
        replay23.setup(self.db)

    def call(self, op, **params):
        result = replay23.request(self.core, op, params)
        json.dumps(result, allow_nan=False)
        return result

    def start(self, **params):
        return self.call("replayStart", **dict({"code": CODE, "days": 5}, **params))

    def step(self, run, action="hold", **params):
        return self.call("replayStep", id=run["id"], step=run["step"], action=action, **params)

    def test_blind_boundary_next_open_fees_curve_and_reveal(self):
        self.core.save_bars(CODE, [dict(self.bars[60], close=10.5), dict(self.bars[64], close=9.5)])
        run = self.start(start=DAYS[60], end=DAYS[64])
        self.assertEqual(run["bars"][0]["day"], -59)
        for i, action in enumerate(("buy", "sell", "hold", "hold", "hold")):
            self.assertEqual(len(run["bars"]), 60 + i)
            self.assertEqual(run["bars"][-1]["day"], i)
            self.assertEqual(len(run["curve"]), i + 1)
            self.assertEqual(len(run["decisions"]), i)
            self.assertFalse(run["finished"])
            self.assertTrue(all(not b["date"] for b in run["bars"]))
            self.assertEqual(
                set(run["bars"][0]), {"open", "high", "low", "close", "volume", "day", "date"}
            )
            history = self.call("replayHome")["history"]
            for record in (run, history[0], self.call("replayGet", id=run["id"])):
                for key in ("code", "name", "start", "end"):
                    self.assertEqual(record[key], "")
                raw = json.dumps(record, ensure_ascii=False)
                for hidden in (
                    DAYS[0],
                    DAYS[60],
                    DAYS[64],
                    '"600000"',
                    "测试股票",
                    "内部标记",
                    "100064",
                ):
                    self.assertNotIn(hidden, raw)
            run = self.step(run, action, qty=100 if i < 2 else 0, reason=" 交易\n理由 ")
            trade = run["decisions"][-1]
            self.assertEqual(trade["reason"], "交易\n理由")
            self.assertEqual(trade["step"], i + 1)
            if i == 0:
                self.assertEqual(trade["fill"]["price"], 10.01)
                self.assertEqual((run["shares"], run["cash"], run["pnl"]), (100, 98993.99, 43.99))
                self.assertEqual((run["benchmarkPct"], run["returnPct"]), (5, 0.04399))
            elif i == 1:
                self.assertEqual(trade["fill"]["stamp"], 0.5)
                self.assertEqual((run["shares"], run["cash"], run["pnl"]), (0, 99987.48, -12.52))
                self.assertEqual((run["fees"], run["slippage"]), (10.52, 2))
            else:
                self.assertIsNone(trade["fill"])
        self.assertTrue(run["finished"])
        self.assertEqual(
            (run["code"], run["name"], run["start"], run["end"]), (CODE, "测试股票", DAYS[60], DAYS[64])
        )
        self.assertEqual([b["date"] for b in run["bars"]], DAYS)
        self.assertEqual(run["benchmarkPct"], -5)
        self.assertEqual(run["excessPct"], 4.98748)
        self.assertEqual(self.call("replayGet", id=run["id"]), run)
        self.assertEqual(self.call("replayHome")["history"][0]["code"], CODE)
        with self.assertRaisesRegex(ValueError, "已结束"):
            self.step(run)

    def test_rejections_still_consume_one_day(self):
        self.core.save_bars(
            CODE, [dict(self.bars[60], open=11, high=11), dict(self.bars[64], open=9, low=9)]
        )
        run = self.start()
        for action, qty, text in [
            ("buy", 100, "涨停"),
            ("sell", 100, "T+1"),
            ("buy", 1, "100 股"),
            ("buy", 10000, "预算"),
            ("sell", 100, "跌停"),
        ]:
            run = self.step(run, action, qty=qty)
            self.assertIn(text, run["decisions"][-1]["fill"]["reason"])
            self.assertEqual((run["shares"], run["cash"], run["fees"]), (0, 100000, 0))
        self.assertTrue(run["finished"])

    def test_range_takes_only_execution_days_and_marks_remaining_position(self):
        self.switch("demo")
        bars = demo.history(CODE)
        start, end = bars[85]["date"], bars[89]["date"]
        with self.assertRaises(ValueError):
            self.start(start=bars[86]["date"], end=end)
        run = self.start(start=start, end=end, cash=10000.65)
        self.assertEqual(run["bars"][0]["close"], bars[25]["close"])
        run = self.step(run, "buy", qty=100)
        for _ in range(4):
            run = self.step(run)
        self.assertEqual((run["start"], run["end"]), (start, end))
        self.assertEqual(run["shares"], 100)
        self.assertEqual(run["equity"], round(run["cash"] + 100 * bars[89]["close"], 2))
        self.assertEqual(run["fees"], run["decisions"][0]["fill"]["fees"])

    def test_two_blind_windows_with_different_futures_match_until_reached(self):
        a = self.start()
        self.core.save_bars(CODE, [dict(self.bars[-1], volume=54321, close=10.25)])
        b = self.start()
        for _ in range(4):
            a, b = self.step(a), self.step(b)
            self.assertEqual(dict(a, id=b["id"]), b)
        self.assertNotEqual(self.step(a)["benchmarkPct"], self.step(b)["benchmarkPct"])

    def test_resume_after_changes_and_early_finish_only_seen_days(self):
        run = self.start()
        with self.assertRaisesRegex(ValueError, "至少"):
            self.call("replayFinish", id=run["id"], step=0)
        run = self.step(run, "buy", qty=100)
        with self.db:
            self.db.execute("DELETE FROM bars")
        self.switch("demo")
        with self.assertRaises(ValueError):
            self.call("replayGet", id=run["id"])
        self.switch("live")
        self.assertEqual(self.call("replayGet", id=run["id"]), run)
        with patch.dict(execution16.DEFAULT_COSTS, minCommission=1000):
            run = self.step(run, "sell", qty=100)
        self.assertEqual(run["pnl"], -12.52)
        run = self.call("replayFinish", id=run["id"], step=2)
        self.assertTrue(run["finished"])
        self.assertEqual(
            (run["step"], run["days"], run["end"], run["name"]), (2, 5, DAYS[61], "测试股票")
        )
        self.assertEqual(len(run["bars"]), 62)
        self.assertNotIn(DAYS[62], json.dumps(run))
        with self.assertRaises(ValueError):
            self.step(run)

    def test_pinned_first_session_and_friction_reconcile(self):
        self.switch("demo")
        dates = [b["date"] for b in demo.history(CODE)]
        run = self.start(start=dates[101], fixed=True)
        for _ in range(5):
            run = self.step(run)
        self.assertEqual((run["start"], run["end"]), (dates[101], dates[105]))
        self.assertEqual(run["lesson"]["invested"], 0)
        self.assertEqual(run["lesson"]["documented"], 0)
        self.assertTrue(run["lesson"]["passive"]["ok"])
        for values in (
            dict(start=""),
            dict(start="2025-12-14"),
            dict(start=dates[-3]),
            dict(start=dates[-6], end=dates[-3]),
            dict(start=dates[-6], fixed=1),
        ):
            with self.assertRaises(ValueError):
                self.start(**dict(dict(fixed=True), **values))
        self.switch("live")
        self.core.save_bars(
            CODE, [dict(self.bars[60], close=10.2), dict(self.bars[61], open=10.1, close=10.3)]
        )
        run = self.step(self.start(), "buy", qty=200, reason="记录观察")
        run = self.step(run, "sell", qty=100)
        run = self.call("replayFinish", id=run["id"], step=2)
        lesson = run["lesson"]
        self.assertEqual((lesson["invested"], lesson["documented"]), (2, 1))
        self.assertEqual((lesson["overnight"], lesson["intraday"]), (-20, 60))
        self.assertAlmostEqual(40 - lesson["friction"], run["pnl"])
        self.assertAlmostEqual(lesson["friction"], run["fees"] + run["slippage"])
        self.assertAlmostEqual(sum(d["change"] for d in lesson["daily"]), run["pnl"])

    def test_repeat_a_decision_from_frozen_prefix_never_looks_ahead(self):
        r = self.step(self.start(), "buy", qty=100, reason="成交后核对")

        def request(day):
            return self.call("replayBranch50", id=r["id"], day=day)

        with self.assertRaisesRegex(ValueError, "先结算"):
            request(1)
        self.core.save_bars(CODE, [dict(self.bars[61], close=9.6)])
        r = self.step(r, "sell", qty=100, reason="不可见的旧判断")
        r = self.step(r)
        r = self.call("replayFinish", id=r["id"], step=3)
        for n in (0, 4, True, "1"):
            with self.assertRaises(ValueError):
                request(n)
        with self.db:
            self.db.execute("DELETE FROM bars")
        retry = request(2)
        self.assertEqual(retry["days"], 3)
        self.assertEqual(retry["step"], 1)
        self.assertEqual(retry["cash"], r["decisions"][0]["cash"])
        self.assertEqual(retry["shares"], 100)
        self.assertEqual(retry["fees"], r["decisions"][0]["fill"]["fees"])
        self.assertNotIn("lesson", retry)
        for private in (DAYS[60], DAYS[61], "不可见的旧判断", "测试股票", "100061"):
            self.assertNotIn(private, json.dumps(retry, ensure_ascii=False))
        with self.assertRaisesRegex(ValueError, "至少"):
            self.call("replayFinish", id=retry["id"], step=1)
        retry = self.step(retry)
        self.assertEqual(retry["bars"][-1]["close"], 10)
        retry = self.step(retry)
        self.assertEqual(retry["end"], r["end"])
        comp = retry["lesson"]["comparison"]
        self.assertEqual((comp["id"], comp["changes"], comp["day"]), (r["id"], 1, 2))
        self.assertAlmostEqual(comp["difference"], retry["equity"] - r["equity"])
        self.assertEqual(self.call("replayGet", id=r["id"]), r)
        other = request(1)
        self.assertEqual((other["shares"], other["step"]), (0, 0))
        other = self.step(other)
        other = self.call("replayFinish", id=other["id"], step=1)
        self.assertEqual(len(other["lesson"]["comparison"]["steps"]), 1)
        self.assertEqual(other["lesson"]["comparison"]["equity"], r["decisions"][0]["equity"])
        repeat = self.call("replayBranch50", id=other["id"], day=1)
        self.assertEqual(repeat["original"], other["id"])
        self.assertEqual(repeat["days"], 1)

    def test_reject_invalid_input_and_stale_step_atomically(self):
        for bad in (
            dict(code="60000０"),
            dict(code="sh000001"),
            dict(watch=1),
            dict(code=None),
            dict(cash=True),
            dict(cash=999),
            dict(cash=10000.005),
            dict(cash=1e9),
            dict(cash=float("nan")),
            dict(days=1),
            dict(days=121),
            dict(days=True),
            dict(start="2025-02-30"),
            dict(start=[]),
            dict(start=DAYS[1], end=DAYS[0]),
            dict(mode="demo"),
            dict(seed=42),
            dict(bars=self.bars),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.start(**bad)
        self.assertFalse(self.call("replayHome")["history"])
        run = self.start()
        for bad in (
            dict(id=True),
            dict(step=False),
            dict(step=1),
            dict(step=-1),
            dict(qty=1),
            dict(action="skip"),
            dict(action="buy"),
            dict(action="buy", qty=True),
            dict(action="buy", qty=100.0),
            dict(action="sell", qty=-1),
            dict(reason="\x00"),
            dict(reason="文" * 501),
            dict(reason=[]),
            dict(reason="\udfff"),
            dict(date=DAYS[-1]),
            dict(reveal=True),
            dict(price=10),
            dict(mode="demo"),
        ):
            args = dict({"id": run["id"], "step": 0, "action": "hold"}, **bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.call("replayStep", **args)
        self.assertEqual(self.call("replayGet", id=run["id"]), run)
        advanced = self.step(run)
        with self.assertRaisesRegex(ValueError, "已更新"):
            self.step(run, "buy", qty=100)
        self.assertEqual(self.call("replayGet", id=run["id"]), advanced)

    def test_exclude_invalid_missing_unclosed_or_discontinuous_bars(self):
        for change in (
            dict(adjusted=True),
            dict(exRight=True),
            dict(suspended=True),
            dict(finalized=False),
            dict(name="*ST风险"),
            dict(prev=10.01),
            dict(code="000001"),
            dict(volume=True),
            dict(open=9),
            dict(close=10.001),
            dict(high=11.01),
            dict(low=8.99),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.db.execute("BEGIN")
                bar = dict(self.bars[62], **change)
                self.db.execute(
                    "UPDATE bars SET data=?,close=? WHERE code=? AND date=?",
                    (json.dumps(bar), bar["close"], CODE, DAYS[62]),
                )
                try:
                    self.start()
                finally:
                    self.db.rollback()
        write_time = self.clock.return_value
        self.clock.return_value = datetime.fromisoformat(DAYS[-1] + " 14:59:59")
        with self.assertRaises(ValueError):
            self.start()
        self.clock.return_value = datetime.fromisoformat(DAYS[-1] + " 15:00:00")
        self.assertTrue(self.start()["id"])
        self.clock.return_value = write_time
        with self.db:
            self.db.execute("UPDATE bars SET finalized=0 WHERE date=?", (DAYS[61],))
        earlier = demo.history(CODE)[-66]["date"]
        self.core.save_bars(CODE, [dict(self.bars[0], date=earlier)])
        with self.assertRaises(ValueError):
            self.start()

    def test_demo_pool_watch_blacklist_and_isolation(self):
        self.switch("demo")

        def unrelated():
            return [line for line in self.db.iterdump() if "replay23_runs" not in line]

        before = unrelated()
        home = self.call("replayHome")
        self.assertTrue(home["demo"])
        self.assertEqual((len(home["stocks"]), len(home["watch"])), (48, 8))
        run = self.call("replayStart", watch=True, days=100)
        run = self.step(run, "buy", qty=100)
        run = self.call("replayFinish", id=run["id"], step=1)
        self.assertIn(run["code"], [s["code"] for s in home["watch"]])
        self.assertEqual(before, unrelated())
        self.core.db.watch(run["code"], "黑名单")
        with self.assertRaises(ValueError):
            self.start(code=run["code"])
        with self.assertRaises(ValueError):
            self.start(watch=True)
        with self.assertRaises(ValueError):
            self.start(days=101)

    def test_paging_and_outer_transaction(self):
        self.db.execute("BEGIN")
        for _ in range(31):
            self.start()
        results = self.call("replayHome")
        self.assertTrue(results["hasMore"])
        self.assertEqual(len(results["history"]), 30)
        page = self.call("replayHome", before=results["history"][-1]["id"])
        self.assertEqual(len(page["history"]), 1)
        self.assertFalse(page["hasMore"])
        self.db.rollback()
        self.assertFalse(self.call("replayHome")["history"])


if __name__ == "__main__":
    unittest.main()
