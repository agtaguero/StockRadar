"""联合回测。临时联网库只写固定数据，不访问网络，也不读取用户的行情库。"""

import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import core
from radar.app import dispatch as service27
from radar.backtest import joint as joint30
from radar.backtest import joint_engine as sim30
from radar.backtest import strategy_grid as tester26
from radar.market import capital_flows as funds28
from radar.market import demo
from radar.market import execution as execution16
from radar.market import flow_reports as flowfeeds28
from radar.market import fundamentals as finance28
from radar.market import statements as statements28
from radar.strategy import formulas as formula26

A, B = "000001", "000063"
DAYS = [f"2025-04-{d:02d}" for d in (8, 9, 10, 11, 14, 15, 16, 17, 18, 21)]
ZERO = dict.fromkeys(execution16.DEFAULT_COSTS, 0)


def term(key, op=">", value=0):
    return dict(metric=key, op=op, value=value)


RULE = dict(
    name="收盘条件",
    buy=dict(logic="all", conditions=[term("close")]),
    sell=dict(logic="any", conditions=[term("close", ">=", 10.5)]),
)


class Joint(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        Path(temp.name, "mode").write_text("live")
        self.c = core.Core(temp.name)
        self.addCleanup(lambda: self.c.db.close())
        self.db = self.c.db.connection
        self.path = self.c.home / "live.sqlite3"

    def bars(self, prices, code=A, start=0, **flags):
        bars = []
        for day, pair in zip(DAYS[start:], prices):
            op, close = pair if isinstance(pair, tuple) else (pair, pair)
            bars.append(
                dict(
                    date=day,
                    open=op,
                    high=max(op, close),
                    low=min(op, close),
                    close=close,
                    volume=100000,
                    amount=1000000,
                    **flags,
                )
            )
        self.c.db.save_bars(code, bars)

    def flow(self, n, main=10, code=A, seen=None):
        day = DAYS[n] if isinstance(n, int) else n
        row = flowfeeds28.record("stock", code, "示例", day, [main, main, 0], "测试资金")
        stamp = seen or day + " 17:00:00"
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat(stamp)):
            self.assertEqual(funds28._save(self.db, [row], False), 1)

    def finance(self, seen, notice, code=A, period="2025-03-31", kind="report", **fields):
        row = statements28._record(kind, code, "示例", period, notice, "测试数据", seen, fields)
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat(seen)):
            self.assertEqual(finance28._save(self.db, [row]), 1)

    def params(self, **kwargs):
        values = dict(
            pool="custom",
            codes=A,
            start=DAYS[0],
            end=DAYS[2],
            capital=10000,
            maxPositions=1,
            costs=ZERO,
            strategy=RULE,
            extra=[term("main")],
        )
        return joint30.prepare(self.c, {**values, **kwargs})

    def simulate(self, **kwargs):
        p = self.params(**kwargs)
        result = sim30.compute(self.path, p)
        key = joint30.save(self.db, p, result)
        rows = joint30.page(self.db, dict(id=key, filter="all"))["rows"]
        return result, {(r["code"], r["day"]): r for r in rows}

    def test_demo_run_complete_report_and_pages(self):
        self.c.switch("demo")
        db = self.c.db.connection
        x = joint30.options(self.c)
        p = joint30.prepare(self.c, x["defaults"])
        self.assertEqual(p["dayCount"], 120)
        r = sim30.compute(self.c.home / "demo.sqlite3", p)
        self.assertEqual(r["coverage"]["total"], len(p["codes"]) * 120)
        self.assertEqual(r["coverage"]["coveragePct"], 100)
        for factor in r["coverage"]["factors"]:
            self.assertTrue(0 < factor["passed"] < factor["available"])
        self.assertGreater(r["run"]["metrics"]["trades"], 0)
        self.assertGreater(r["run"]["metrics"]["fees"], 0)
        self.assertGreater(r["run"]["metrics"]["slippage"], 0)
        key = joint30.save(db, p, r)
        self.assertEqual(joint30.recent(db)[0]["filled"], r["run"]["metrics"]["filled"])
        self.assertEqual(joint30.report(db, key)["run"], r["run"])
        self.assertEqual(tester26.recent(db), [])
        for kind, n in (("all", "total"), ("matched", "matched"), ("missing", "missing")):
            result = joint30.page(db, dict(id=key, filter=kind, code="", day=""))
            self.assertEqual(result["total"], r["coverage"][n])
            self.assertEqual(len(result["rows"]), min(20, result["total"]))
        code = p["codes"][0]
        page = joint30.page(db, dict(id=key, filter="all", code=code, page=2))
        self.assertEqual((page["page"], page["pages"]), (2, 6))
        self.assertEqual(
            [it["day"] for it in page["rows"]], [b["date"] for b in demo.history(code)][-21:-41:-1]
        )
        last = joint30.page(db, dict(id=key, filter="all", code=code, day=p["end"]))
        self.assertEqual(last["rows"][0]["day"], p["end"])
        self.assertEqual(last["total"], 1)
        self.c.switch("live")
        self.assertEqual(joint30.recent(self.c.db.connection), [])
        with self.assertRaises(ValueError):
            joint30.report(self.c.db.connection, key)

    def test_future_events_new_bars_and_quote_cannot_rewrite_past_signals(self):
        self.bars([10, (10, 10.5), (10.4, 10.1), 10.2])
        notice = DAYS[0] + " 18:35:00"
        self.finance(DAYS[0] + " 18:55:00", notice, roe=12)
        for i, day in enumerate(DAYS[:4]):
            self.flow(i)
            self.finance(day + " 16:00:00", None, kind="value", period=day, pe=15, industry="银行")
        extra = [term("main"), term("roe"), term("pe", "<", 20), term("industry", "=", "银行")]
        before, original = self.simulate(end=DAYS[3], extra=extra)
        self.assertEqual(before["run"]["signals"], 4)
        old = joint30.report(self.db, 1)
        # 修订和补采均发生在信号之后，含原披露时刻不变的财报更正。
        seen = DAYS[4] + " 09:00:00"
        self.flow(0, -200, seen=seen)
        self.finance(seen, notice, roe=-5)
        self.finance(seen, None, kind="value", period=DAYS[0], pe=98, industry="软件")
        self.bars([10.3, 10.6], start=4)
        for i in (4, 5):
            self.flow(i)
            self.finance(
                DAYS[i] + " 18:00:00", None, kind="value", period=DAYS[i], pe=16, industry="银行"
            )
        self.c.q[A] = dict(code=A, name="*ST示例", sector="软件", price=999, time=DAYS[5] + " 15:00:00")
        self.c.db.save_quotes([self.c.q[A]])
        after, rerun = self.simulate(end=DAYS[3], extra=extra)
        self.assertEqual(before, after)
        self.assertEqual(original, rerun)
        extended, rows = self.simulate(end=DAYS[5], extra=extra)
        self.assertEqual({k: rows[k] for k in original}, original)
        self.assertEqual(extended["run"]["curve"][:4], before["run"]["curve"])
        self.assertEqual(extended["run"]["orders"][:2], before["run"]["orders"][:2])
        self.assertEqual(rows[A, DAYS[4]]["checks"][2]["version"], 2)
        self.assertFalse(rows[A, DAYS[4]]["matched"])
        self.assertEqual(joint30.report(self.db, 1), old)

    def test_date_precision_late_record_missing_and_zero(self):
        for code in (A, B):
            self.bars([10] * 4, code)
            self.flow(0, 0, code)
            self.flow(1, -2, code)
            self.flow(2, 0, code, seen=DAYS[3] + " 08:10:00")
        seen = DAYS[0] + " 21:30:00"
        self.finance(seen, DAYS[0], A, roe=12)
        self.finance(seen, DAYS[0] + " 20:00:00", B, roe=12)
        result, rows = self.simulate(
            codes=[B, A, B], maxPositions=2, extra=[term("main", "<=", 0), term("roe")]
        )
        self.assertEqual(result["params"]["codes"], [A, B])
        self.assertEqual(result["coverage"]["available"], 3)
        self.assertEqual(result["coverage"]["coveragePct"], 50)
        self.assertIsNone(rows[A, DAYS[0]]["checks"][-1]["passed"])
        self.assertTrue(rows[B, DAYS[0]]["matched"])
        self.assertEqual(rows[B, DAYS[0]]["checks"][-1]["available"], seen)
        self.assertEqual(rows[A, DAYS[1]]["checks"][-1]["available"], DAYS[1] + " 00:00:00")
        self.assertIsNone(rows[A, DAYS[2]]["checks"][1]["actual"])
        self.assertIn("资金", rows[A, DAYS[2]]["reason"])
        self.assertEqual(
            [(o["code"], o["date"]) for o in result["run"]["orders"]], [(B, DAYS[1]), (A, DAYS[2])]
        )
        self.assertEqual(joint30.page(self.db, dict(id=1, filter="missing"))["total"], 3)

    def test_unknown_disclosure_and_later_partial_report_do_not_fill_gaps(self):
        self.bars([10] * 3)
        self.finance(DAYS[0] + " 19:00:00", None, roe=20)
        no_data, _ = self.simulate(extra=[term("roe")])
        self.assertEqual(no_data["coverage"]["available"], 0)
        self.assertEqual(no_data["run"]["orders"], [])
        self.finance(DAYS[1] + " 19:00:00", DAYS[0] + " 18:00:00", roe=20)
        self.finance(DAYS[2] + " 19:00:00", DAYS[2] + " 17:00:00", roe=None, debt=12)
        result, rows = self.simulate(extra=[term("roe")])
        self.assertEqual(result["coverage"]["matched"], 1)
        self.assertFalse(rows[A, DAYS[0]]["available"])
        self.assertEqual(rows[A, DAYS[1]]["checks"][-1]["seen"], DAYS[1] + " 19:00:00")
        self.assertIn("ROE", rows[A, DAYS[2]]["reason"])
        self.assertIsNone(rows[A, DAYS[2]]["checks"][-1]["actual"])

    def test_consecutive_aggregate_requires_proof_for_each_day(self):
        self.bars([10] * 7)
        for i in (0, 1, 2, 3, 4, 6):
            self.flow(i)
        params = dict(end=DAYS[6], extra=[term("net5", ">=", 50), term("streak", ">=", 5)])
        result, rows = self.simulate(**params)
        self.assertEqual(result["coverage"]["available"], 1)
        group = rows[A, DAYS[4]]["checks"]
        self.assertEqual([r["day"] for r in group[1]["window"]], DAYS[4::-1])
        self.assertEqual(group[1]["actual"], 50)
        self.assertTrue(group[2]["floor"])
        self.assertTrue(group[2]["passed"])
        self.assertIsNone(rows[A, DAYS[6]]["checks"][1]["actual"])
        self.assertEqual(rows[A, DAYS[6]]["checks"][2]["actual"], 1)
        for op, expected in (("=", None), ("<=", None), ("<", False), (">", None), (">=", True)):
            _, rows = self.simulate(end=DAYS[4], extra=[term("streak", op, 5)])
            self.assertIs(rows[A, DAYS[4]]["checks"][1]["passed"], expected)

    def test_decision_cutoff_and_revised_multiday_flow(self):
        self.bars([10] * 6)
        for i in range(5):
            self.flow(i)
        self.flow(1, 30, seen=DAYS[4] + " 23:59:59")
        self.flow(2, -50, seen=DAYS[5] + " 00:00:00")
        _, rows = self.simulate(end=DAYS[5], extra=[term("net5"), term("main")])
        aggregate = rows[A, DAYS[4]]["checks"][1]
        self.assertEqual(aggregate["actual"], 70)
        self.assertEqual(aggregate["available"], DAYS[4] + " 23:59:59")
        self.assertEqual(aggregate["window"][3]["version"], 2)
        self.assertEqual(rows[A, DAYS[1]]["checks"][2]["actual"], 10)
        self.assertEqual(rows[A, DAYS[2]]["checks"][2]["actual"], 10)

    def test_next_open_costs_and_sale_while_factors_are_missing(self):
        self.bars([10, (10, 10.5), (10.4, 10.1)])
        self.flow(0)
        result, rows = self.simulate()
        self.assertEqual(result["run"]["metrics"]["totalReturn"], 4)
        (trade,) = result["run"]["trades"]
        self.assertEqual((trade["entryDate"], trade["exitDate"], trade["pnl"]), (DAYS[1], DAYS[2], 400))
        self.assertEqual(trade["reason"], "卖出条件")
        self.assertFalse(rows[A, DAYS[1]]["available"])
        self.assertTrue(rows[A, DAYS[1]]["sellChecks"][0]["passed"])
        result, _ = self.simulate(costs=dict(slippageBps=50))
        (trade,) = result["run"]["trades"]
        self.assertEqual(trade["entryPrice"], 10.05)
        self.assertGreater(trade["fees"], 0)
        self.assertLess(trade["pnl"], 400)
        for close, reason in ((9.5, "止损"), (10.5, "止盈")):
            self.bars([10, (10, close), round(close * 0.9, 2), round(close * 0.96, 2)])
            result, _ = self.simulate(end=DAYS[3], strategy=dict(RULE, stopLoss=5, takeProfit=5))
            self.assertIn("跌停", result["run"]["orders"][1]["reason"])
            (trade,) = result["run"]["trades"]
            self.assertEqual(
                (trade["reason"], trade["exitSignalDate"], trade["exitDate"]), (reason, DAYS[1], DAYS[3])
            )

    def test_unconfirmed_suspended_and_missing_sessions(self):
        self.bars([10], start=0)
        self.bars([11], start=1, finalized=False)
        self.bars([10], start=2, suspended=True)
        self.bars([10], start=4)
        for i in range(5):
            self.flow(i)
        result, rows = self.simulate(end=DAYS[4])
        self.assertEqual(result["info"]["missingBars"], 3)
        self.assertEqual(result["coverage"]["technical"], 2)
        self.assertFalse(result["run"]["orders"][0]["ok"])
        self.assertIsNone(rows[A, DAYS[2]]["close"])
        rule = dict(RULE, buy=dict(logic="all", conditions=[dict(term("change"), days=1)]))
        result, rows = self.simulate(end=DAYS[4], strategy=rule)
        self.assertEqual(result["run"]["signals"], 0)
        self.assertIsNone(rows[A, DAYS[4]]["technical"])

    def test_mixed_timeframes_use_only_closed_periods_and_warmup(self):
        bars = demo.history(A)
        self.c.db.save_bars(A, bars)
        days = [b["date"] for b in bars[-15:]]
        for day in days:
            self.flow(day)
        rule = formula26.TEMPLATES[1]
        _, rows = self.simulate(start=days[0], end=days[-1], strategy=rule)
        for day in days:
            row = rows[A, day]
            expected = formula26.evaluate(rule, [b for b in bars if b["date"] <= day], day)
            self.assertEqual(row["matched"], expected["matched"])
            self.assertEqual(row["checks"][:-1], [dict(c, kind="technical") for c in expected["checks"]])
            self.assertTrue(all(c["asOf"] <= day for c in row["checks"]))

    def test_parameters_blacklist_and_unsupported_extras(self):
        with self.assertRaises(ValueError):
            self.params()
        self.bars([10] * 3)
        with self.db:
            self.db.execute("INSERT INTO watch VALUES(?,?,?)", (B, "黑名单", ""))
        self.assertEqual(self.params(codes=[B, A, "300308"])["codes"], [A])
        for params in (
            dict(start=DAYS[2]),
            dict(capital=True),
            dict(maxPositions=0),
            dict(pool="other"),
            dict(codes=B),
            dict(codes="XX"),
            dict(strategy=None),
            dict(costs={"stampBps": -1}),
            dict(extra=[]),
            dict(extra=[term("main")] * 11),
            dict(extra=[term("holders")]),
            dict(extra=[term("industry", ">", "银行")]),
            dict(extra=[term("roe", ">", float("nan"))]),
            dict(extra=[term("main", "=", False)]),
            dict(extra=[dict(term("pe"), asOf=DAYS[2])]),
        ):
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.params(**params)

    def test_cancellation_stale_token_and_library_switch(self):
        self.bars([10] * 3)
        p = self.params()
        for phase in ("核对收盘", "核对披露", "逐日核对", "模拟成交"):
            token = threading.Event()
            with self.assertRaises(InterruptedError):
                sim30.compute(self.path, p, token, lambda msg: token.set() if phase in msg else None)
        b = SimpleNamespace(core=self.c, jobs={}, hub=Mock(), send=Mock(), services=Mock())
        b.services.scanner_active.return_value = False
        desk = service27.Desk(b)
        b.jobs["refresh30"] = threading.Event()
        with self.assertRaises(ValueError):
            desk.request("runJoint30", p)
        b.jobs.clear()
        for stop in (True, False):
            desk.request("runJoint30", p)
            name, work = b.hub.run.call_args.args
            token = b.jobs[name] = threading.Event()
            result = work(token, Mock())
            desk.receive(name, "done", result, threading.Event())
            self.assertTrue(desk.request("joint30", {})["busy"])
            if stop:
                desk.request("stopJoint30", {})
            else:
                self.c.switch("demo")
            desk.receive(name, "done", result, token)
            self.assertFalse(b.jobs)
            self.assertEqual(joint30.recent(self.c.db.connection), [])

    def test_incomplete_or_failed_archive_is_atomic(self):
        self.bars([10] * 3)
        p = self.params()
        result = sim30.compute(self.path, p)
        for incomplete in (dict(result, evidence={}), dict(result, run={}), dict(result, coverage={})):
            with self.assertRaises(ValueError):
                joint30.save(self.db, p, incomplete)
        self.db.execute("""CREATE TRIGGER abort_evidence BEFORE INSERT ON joint30_evidence
                          BEGIN SELECT RAISE(ABORT,'模拟写入失败'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            joint30.save(self.db, p, result)
        self.assertEqual(joint30.recent(self.db), [])


if __name__ == "__main__":
    unittest.main()
