"""用临时库比较区间提示、实际报告统计和逐日信号，禁止读取用户数据。"""

import tempfile
import threading
import unittest
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import core
from radar.app import dispatch as service27
from radar.backtest import joint as joint30
from radar.backtest import joint_engine as sim30
from radar.market import capital_flows as funds28
from radar.market import flow_reports as flowfeeds28
from radar.market import fundamentals as finance28
from radar.market import statements as statements28

A, B = "000001", "000063"
DAYS = [f"2025-04-{d}" for d in (25, 28, 29, 30)] + [f"2025-05-{d:02d}" for d in (6, 7, 8, 9, 12, 13)]


def term(metric, op=">", value=0, **kwargs):
    return dict(metric=metric, op=op, value=value, **kwargs)


def rule(*conditions, logic="all"):
    return dict(name="区间试验", buy=dict(logic=logic, conditions=list(conditions)))


class Range(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        Path(temp.name, "mode").write_text("live")
        self.core = core.Core(temp.name)
        self.addCleanup(lambda: self.core.db.close())
        self.db = self.core.db.connection
        self.path = self.core.home / "live.sqlite3"
        self.draft = dict(
            pool="custom",
            codes=A,
            start=DAYS[0],
            end=DAYS[-1],
            strategy=rule(term("close")),
            extra=[term("main")],
        )
        self.bars(A)

    def bars(self, code, pending=None):
        self.core.db.save_bars(
            code,
            [
                dict(
                    date=day,
                    open=10,
                    high=10,
                    low=10,
                    close=10,
                    volume=100000,
                    amount=1000000,
                    finalized=i != pending,
                )
                for i, day in enumerate(DAYS)
            ],
        )

    def flow(self, i, code=A, amount=10, seen=None):
        day = DAYS[i]
        row = flowfeeds28.record("stock", code, "示例", day, [amount, 0, 0], "测试")
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat((seen or day) + " 17:00")):
            self.assertEqual(funds28._save(self.db, [row], False), 1)

    def finance(self, seen, kind="report", period="2025-03-31", notice=None, **fields):
        stamp = seen + " 20:00:00"
        row = statements28._record(kind, A, "示例", period, notice, "测试", stamp, fields)
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat(stamp)):
            self.assertEqual(finance28._save(self.db, [row]), 1)

    def compare(self, **kwargs):
        params = joint30.prepare(self.core, dict(self.draft, **kwargs))
        with (
            patch("radar.backtest.joint_engine.portfolio16.run", side_effect=AssertionError("不应撮合")),
            patch("radar.backtest.joint_engine.zlib.compress", side_effect=AssertionError("不应压缩证据")),
        ):
            result = sim30.compute(self.path, params, check_range=True)
        actual = sim30.compute(self.path, params)
        self.assertEqual(result["coverage"], actual["coverage"])
        self.assertNotIn("run", result)
        self.assertNotIn("evidence", result)
        for i, point in enumerate(actual["run"]["curve"]):
            count = sum(state[i] != "X" for state, _ in actual["evidence"].values())
            row = dict(date=point["date"], available=count, total=len(params["codes"]))
            self.assertEqual(result["daily"][i], row)
        self.assertEqual(sum(gap["missing"] for gap in result["gaps"]), result["coverage"]["missing"])
        return result

    def test_two_stocks_gaps_holidays_and_tie_break(self):
        self.bars(B)
        counts = [0, 2, 2, 1, 2, 2, 0, 1, 0, 0]
        for i, n in enumerate(counts):
            for code in (A, B)[:n]:
                self.flow(i, code, amount=0)
        result = self.compare(codes=[B, A, A])
        self.assertEqual(result["coverage"]["available"], 10)
        self.assertEqual(result["coverage"]["matched"], 0)
        self.assertEqual((result["first"], result["last"]), (DAYS[1], DAYS[7]))
        self.assertEqual((result["fullDays"], result["partialDays"], result["emptyDays"]), (4, 2, 4))
        self.assertEqual(result["longestFull"], dict(start=DAYS[4], end=DAYS[5], days=2))
        self.assertEqual(result["longestAny"], dict(start=DAYS[1], end=DAYS[5], days=5))
        self.assertEqual(result["suggested"], result["longestFull"])
        self.assertEqual(
            result["gaps"],
            [
                dict(start=DAYS[0], end=DAYS[0], days=1, missing=2, code=A),
                dict(start=DAYS[3], end=DAYS[3], days=1, missing=1, code=B),
                dict(start=DAYS[6], end=DAYS[9], days=4, missing=7, code=A),
            ],
        )
        span = result["suggested"]
        rerun = self.compare(codes=[A, B], start=span["start"], end=span["end"])
        self.assertEqual(rerun["coverage"]["coveragePct"], 100)

    def test_empty_partial_and_isolated_day_give_no_suggestion(self):
        result = self.compare()
        self.assertEqual((result["first"], result["last"]), ("", ""))
        self.assertIsNone(result["longestAny"])
        self.assertIsNone(result["suggested"])
        self.assertIn("没有可判定", result["message"])
        for i in (0, 1, 2):
            self.flow(i)
        result = self.compare(codes=[A, B])
        self.assertEqual(result["partialDays"], 3)
        self.assertIsNone(result["longestFull"])
        self.assertIsNone(result["suggested"])
        self.bars(B)
        self.flow(1, B)
        result = self.compare(codes=[A, B])
        self.assertEqual(result["longestFull"]["days"], 1)
        self.assertIsNone(result["suggested"])

    def test_late_reports_valuations_and_future_revisions(self):
        self.finance(DAYS[0], notice=DAYS[0], roe=5)
        for i, day in enumerate(DAYS[:6]):
            self.flow(i, seen=DAYS[3] if i == 2 else day)
            self.finance(DAYS[4] if i == 3 else day, "value", day, pe=18)
        args = dict(end=DAYS[5], extra=[term("main"), term("roe"), term("pe")])
        result = self.compare(**args)
        self.assertEqual([r["available"] for r in result["daily"]], [0, 1, 0, 0, 1, 1])
        self.assertEqual([f["available"] for f in result["coverage"]["factors"]], [5, 5, 5])
        self.flow(1, amount=-5, seen=DAYS[6])
        self.finance(DAYS[6], notice=DAYS[0], roe=None, debt=20)
        self.finance(DAYS[6], "value", DAYS[1], pe=0)
        self.assertEqual(self.compare(**args), result)
        # 当日已收盘、估值尚未采集。之后可用的记录也不能提前给本次检查。
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat(DAYS[5] + " 19:59:59")):
            self.assertEqual(self.compare(**args)["last"], DAYS[4])

    def test_technical_warmup_break_and_fund_lookback(self):
        self.bars(B, pending=3)
        for i in range(len(DAYS)):
            self.flow(i, B)
        change = term("change", days=1)
        args = dict(codes=B, strategy=rule(change), start=DAYS[1], extra=[term("net5")])
        result = self.compare(**args)
        self.assertEqual(result["coverage"]["technical"], 7)
        self.assertEqual(result["coverage"]["factors"][0]["available"], 6)
        self.assertEqual(result["suggested"], dict(start=DAYS[5], end=DAYS[9], days=5))
        args["strategy"] = rule(change, term("close"), logic="any")
        self.assertEqual(self.compare(**args)["first"], DAYS[4])
        args["extra"] = [term("streak", ">=", 5), term("streak", "=", 5)]
        self.assertEqual(self.compare(**args)["first"], DAYS[5])

    def test_demo_full_coverage(self):
        self.core.switch("demo")
        self.path = self.core.home / "demo.sqlite3"
        result = self.compare(**joint30.options(self.core)["defaults"])
        self.assertEqual(result["gaps"], [])
        self.assertEqual(result["suggested"]["days"], 120)
        self.assertEqual(result["coverage"]["coveragePct"], 100)

    def test_cancel_during_data_read_and_signal_scan(self):
        params = joint30.prepare(self.core, self.draft)
        for phase in ("核对收盘", "核对披露", "逐日核对"):
            cancel = threading.Event()
            with self.subTest(phase=phase), self.assertRaises(InterruptedError):
                sim30.compute(
                    self.path,
                    params,
                    cancel,
                    lambda msg: cancel.set() if phase in msg else None,
                    check_range=True,
                )

    def test_dispatch_success_error_stop_and_switch(self):
        bridge = SimpleNamespace(core=self.core, jobs={}, hub=Mock(), send=Mock(), services=Mock())
        bridge.services.scanner_active.return_value = False
        desk = service27.Desk(bridge)
        self.assertIn("checkRange31", service27.OPERATIONS)
        saved = deepcopy((self.core.config, self.draft))
        with self.assertRaises(ValueError):
            desk.request("checkRange31", dict(self.draft, maxPositions=0))
        for action in ("success", "error", "stop", "switch"):
            desk.request("checkRange31", self.draft)
            name, worker = bridge.hub.run.call_args.args
            token = bridge.jobs[name] = threading.Event()
            with self.assertRaises(ValueError):
                desk.request("runJoint30", self.draft)
            desk.receive(name, "progress", "核对中", token)
            bridge.send.assert_called_with(jointProgress30="核对中")
            data = worker(token, Mock())
            desk.receive(name, "done", data, threading.Event())
            self.assertTrue(desk.request("joint30", {})["checkingRange31"])
            if action == "stop":
                desk.request("stopJoint30", {})
            elif action == "switch":
                self.core.switch("demo")
            if action == "error":
                desk.receive(name, "error", "模拟读取失败", token)
            else:
                desk.receive(name, "done", data, token)
            response = bridge.send.call_args.kwargs
            self.assertTrue(response["jointReady30"] and response["checkedRange31"])
            self.assertFalse(bridge.jobs)
            self.assertFalse(desk.request("joint30", {})["checkingRange31"])
            self.assertNotIn("jointId30", response)
            self.assertEqual(joint30.recent(self.core.db.connection), [])
            if action == "success":
                self.assertEqual(response["range31"], data)
                self.assertEqual((self.core.config, self.draft), saved)
            else:
                self.assertNotIn("range31", response)
                self.assertIn("失败" if action == "error" else "取消", response["message"])


if __name__ == "__main__":
    unittest.main()
