"""Strategy file limits, parser fidelity, order accounting and opt-in forwards."""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from threading import Event
from unittest.mock import patch

from radar.app import core, dispatch, research_desk
from radar.backtest import portfolio_book, run_history
from radar.market import dataset
from radar.strategy import expressions, factors
from radar.strategy import versions as s
from tests.unit.test_sim32 import DAYS, ZERO
from tools.scale52 import seed


def definition(expr):
    return [dict(key="user1", title="测试逻辑", expr=expr)]


def price_spec(**x):
    spec = s.build()
    spec.update(
        factors=[dict(key="price", weight=100, direction="high", required=True)],
        minScore=0,
        limit=3,
        costs=ZERO.copy(),
        rebalance=1,
    )
    spec.update(x)
    return spec


def frame(i, op=10, close=10, **kw):
    d = DAYS[i]
    bar = dict(date=d, open=op, high=max(op, close), low=min(op, close), close=close, volume=2000, **kw)
    return {
        code: factors.Sample(code, d, code, "测试", "", True, dict(price=close), bar, {}, "", None)
        for code in ("600519", "600000", "000001")
    }


class Rules(unittest.TestCase):
    def test_input_clause_semantics(self):
        r = s.parse("涨幅大于0%，主力净流入大于0元，ROE大于0%，跌破10日均线卖出，止损6%")
        self.assertFalse(r["issues"])
        p = r["patch"]
        self.assertEqual([g["key"] for g in p["filters"]], ["ret1", "main", "roe"])
        self.assertEqual(p["exits"], [dict(key="cross10", op="<", value=0)])
        self.assertEqual(p["stopLoss"], 6)
        self.assertEqual(s.parse("行业为银行，ROE大于10%，止损5%")["patch"]["industryName"], "银行")
        self.assertEqual(s.parse("成交额大于3亿")["patch"]["filters"][0]["value"], 3e8)
        self.assertEqual(s.parse("量比大于1.5或涨幅大于1%")["patch"]["entryLogic"], "any")
        self.assertTrue(s.parse("ROE大于8%，量比大于2或涨幅大于1%")["issues"])
        for text in (
            "周线MACD金叉",
            "持股十倍",
            "PE小于20且负债爆炸",
            "站上7日均线",
            "股东户数小于10000户",
        ):
            self.assertTrue(s.parse(text)["issues"], text)

    def test_true_cross_versus_level(self):
        from types import SimpleNamespace

        def read(prior):
            bars = [dict(close=10)] * 9 + [dict(close=prior), dict(close=9)]
            return factors.values(SimpleNamespace(info={}, day=DAYS[0]), bars, {}, {"cross10", "ma10"})

        self.assertLess(read(9)["ma10"], 0)
        self.assertEqual(read(9)["cross10"], 0)
        self.assertEqual(read(10)["cross10"], -1)

    def test_expression_engine_is_numeric_only(self):
        for x in (
            "__import__('os')",
            "price.__class__",
            "open(1)",
            "price[0]",
            "2**price",
            "lambda: ret5",
            "sum([1])",
            "1e333",
            "False + ret5",
            "ret5 # trailing",
            "user1 + 1",
            "(ret1, 3)",
            "abs(*[ret1])",
            "x:=ret1",
            "1",
            "ret1",
            "-" * 24 + "ret1",
            "ret5+" * 99 + "ret1",
        ):
            with self.subTest(x=x), self.assertRaises(ValueError):
                expressions.Program(definition(x))
        program = expressions.Program(definition("min(10, abs(ret5)) / pe if roe > 0 else -max(roe, 2)"))
        self.assertEqual(program.inputs, {"ret5", "pe", "roe"})
        for features, expected in (
            (dict(roe=3, pe=10, ret5=-30), 1),
            (dict(roe=-1), -2),
            (dict(roe=5, pe=0, ret5=1), None),
            ({}, None),
        ):
            program.apply(features)
            self.assertEqual(features.get("user1"), expected)

    def test_reject_invalid_and_duplicate_parameters(self):
        for x in (
            dict(rebalance=0),
            dict(hold=-1),
            dict(industryCap=101),
            dict(capital=True),
            dict(pool="portfolio"),
            dict(rotate=1),
            dict(stopLoss=float("nan")),
            dict(name=""),
            dict(cutoff="14:00"),
            dict(custom=definition("ret1 + 1") * 2),
            dict(costs={}),
        ):
            with self.subTest(x=x), self.assertRaises(ValueError):
                s.validate(price_spec(**x))
        bad = price_spec()
        bad["factors"][0]["payload"] = 1
        with self.assertRaises(ValueError):
            s.validate(bad)
        for data in (b"{}", b" " * 65537, b'{"type":"ok","type":"bad"}'):
            with self.assertRaises(ValueError):
                s.import_json(data)

    def test_revision_snapshot_no_overwrite_or_unchecked_import(self):
        with tempfile.TemporaryDirectory() as h, tempfile.TemporaryDirectory() as out:
            c = core.Core(h)
            try:
                db = c.db.connection
                a = s.save(db, price_spec())
                b = s.save(db, price_spec(stopLoss=10), a["id"])
                self.assertEqual(b["revision"], 2)
                self.assertEqual(
                    s.comparison(db, 1, 2)["changes"], [dict(field="stopLoss", previous=6, current=10)]
                )
                with self.assertRaises(ValueError):
                    s.save(db, a["spec"], 1)
                file = Path(out, "stock.json")
                dispatch.transfer(c, "exportStrategy54", dict(id=1), file)
                self.assertEqual(dispatch.transfer(c, "importStrategy54", {}, file)["spec"], a["spec"])
                self.assertEqual(len(s.saved(db)), 2)
                body = json.loads(file.read_bytes())
                body["strategy"]["name"] = "篡改"
                with self.assertRaisesRegex(ValueError, "校验"):
                    s.import_json(json.dumps(body).encode())
                with self.assertRaises(ValueError):
                    dispatch.transfer(c, "exportStrategy54", dict(id=2), Path(h, "export.json"))
            finally:
                c.db.close()


class Ledger(unittest.TestCase):
    def setUp(self):
        self.book = portfolio_book.Book(price_spec())
        self.c = "600519"

    def step(self, i, rows=None):
        rows = rows or frame(i)
        self.book.open(DAYS[i], rows)
        self.book.close(DAYS[i], rows)

    def test_deferred_limits_sector_and_partial_sale(self):
        b = self.book
        self.step(0)
        b.place([portfolio_book.order(c, "buy", "同日排名") for c in frame(0)])
        self.assertEqual(len(b.lots), 0)
        self.step(1)
        self.assertEqual(len(b.lots), 2)
        self.assertEqual(b.cash, 6000000)
        self.assertIn("行业", b.orders[-1]["reason"])
        self.assertEqual(b.snapshot()[0]["available"], 0)
        b.place([portfolio_book.order(self.c, "sell", "减仓", qty=500)])
        self.step(2, frame(2, 10.5, 10.5))
        self.assertEqual(b.lots[self.c].quantity, 1500)
        self.assertEqual(b.trades[0]["pnl"], 250)
        self.assertEqual(b.equity, 10200000)
        self.assertEqual(sum(v["pnl"] for v in b.snapshot()) + 250, b.result()["metrics"]["pnl"])
        with self.assertRaises(ValueError):
            b.open(DAYS[2], frame(2))

    def test_price_limit_and_opening_restrictions(self):
        for r, why in ((frame(1, 11, 10.5), "涨停"), (frame(1, 10, 10, prev=8), "昨收")):
            b = portfolio_book.Book(price_spec())
            b.close(DAYS[0], frame(0))
            b.place([portfolio_book.order(self.c, "buy", "信号")])
            b.open(DAYS[1], r)
            self.assertIn(why, b.orders[-1]["reason"])
            self.assertFalse(b.lots)
        r = frame(1)
        r[self.c].opening = "停牌"
        self.step(0)
        self.book.place([portfolio_book.order(self.c, "buy", "信号")])
        self.step(1, r)
        self.assertEqual(self.book.orders[-1]["reason"], "停牌")

    def test_stop_retries_after_limit_down(self):
        b = self.book
        self.step(0)
        b.place([portfolio_book.order(self.c, "buy", "入选")])
        rows = frame(1, 10, 9.4)
        self.step(1, rows)
        portfolio_book.fixed(b, rows, b.spec, [])
        self.assertIn("止损", b.queue[0]["why"])
        self.step(2, frame(2, 8.46, 9))
        self.assertIn("跌停", b.orders[-1]["reason"])
        portfolio_book.fixed(b, frame(2), b.spec, [])
        self.step(3, frame(3, 9, 9))
        self.assertFalse(b.lots)
        self.assertEqual(b.trades[0]["pnl"], -2000)

    def test_rights_and_frozen_shares(self):
        event = dict(
            cash=1,
            bonus=2,
            transfer=0,
            paid=DAYS[3],
            listed=DAYS[4],
            register=DAYS[1],
            ex=DAYS[2],
            code=self.c,
        )
        self.book = portfolio_book.Book(price_spec(), {self.c: {DAYS[2]: event}})
        b = self.book
        self.step(0)
        b.place([portfolio_book.order(self.c, "buy", "信号")])
        self.step(1)
        b.place([portfolio_book.order(self.c, "sell", "退出")])
        self.step(2, frame(2, 8.25, 8.25))
        self.assertIn("送转", b.orders[-1]["reason"])
        self.assertEqual(b.snapshot()[0]["qty"], 2400)
        self.assertEqual(b.snapshot()[0]["frozen"], 400)
        self.assertEqual(b.equity, b.initial)
        self.step(3, frame(3, 8.25, 8.25))
        self.assertEqual(b.cash, 8020000)
        b.place([portfolio_book.order(self.c, "sell", "退出")])
        self.step(4, frame(4, 8.25, 8.25))
        self.assertEqual(b.cash, b.initial)
        self.assertEqual(b.trades[0]["pnl"], 0)


class Forward(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.core, self.codes = seed(tmp.name, 15, 5)
        self.addCleanup(self.core.db.close)
        self.db = self.core.db.connection
        self.v = s.save(self.db, price_spec())
        self.path = self.core.home / "live.sqlite3"

    def test_next_unseen_close_only_reminders_and_no_duplicates(self):
        at = datetime.fromisoformat(DAYS[0] + " 15:30:00")
        x = dict(id=1, kind="remind", confirm=True)
        run_history.subscribe(self.db, x, at)
        self.assertIsNone(run_history.due(self.core, at))
        with self.assertRaises(ValueError):
            run_history.subscribe(self.db, x, at)
        at = datetime.fromisoformat(DAYS[1] + " 17:00:00")
        k, params = run_history.due(self.core, at)
        self.assertEqual(params["start"], DAYS[1])
        with patch("radar.base.timing.now", return_value=at):
            r = research_desk.compute(self.path, "live", k, params, Event(), lambda *a: None)
            self.assertEqual(len(run_history.complete(self.db, params, r)), 3)
            self.assertFalse(run_history.complete(self.db, params, r))
            self.assertIsNone(run_history.due(self.core, at))
        self.assertEqual(self.db.execute("SELECT count(*) FROM alerts").fetchone()[0], 3)

    def test_forward_pins_receipt_time_does_not_rewrite_previous(self):
        first = datetime.fromisoformat(DAYS[0] + " 10:00:00")
        run_history.subscribe(self.db, dict(id=1, kind="paper", confirm=True), first)
        for i, d in enumerate(DAYS[:5]):
            at = datetime.fromisoformat(d + " 17:00:00")
            kind, p = run_history.due(self.core, at)
            with patch("radar.base.timing.now", return_value=at):
                r = research_desk.compute(self.path, "live", kind, p, Event(), lambda *a: None)
                self.assertEqual(r["meta"]["last"], d)
                self.assertEqual(len(p["stamps"]), i + 1)
                run_history.complete(self.db, p, r)
        follow = run_history.follows(self.db)[0]
        self.assertFalse(follow["active"])
        self.assertEqual(len(run_history.recent(self.db)), 5)
        self.assertGreater(run_history.load(self.db, follow["run"])["metrics"]["filled"], 0)
        self.assertEqual(run_history.load(self.db, 1)["orders"], [])
        self.assertIsNone(run_history.due(self.core, at))
        with self.assertRaisesRegex(ValueError, "历史时点"):
            dataset.Dataset(self.db, "live", dict(p, stamps={}))

    def test_backtest_is_same_calculation_as_screen_and_log(self):
        x = s.prepare(self.db, dict(id=1, start=DAYS[0], end=DAYS[4]))
        full = research_desk.compute(self.path, "live", "validate", x, Event(), lambda *a: None)
        with self.db:
            key = run_history.save(self.db, full, "history")
        data = run_history.load(self.db, key)
        self.assertEqual(full["metrics"], data["metrics"])
        for day in data["decisions"]:
            one = research_desk.compute(
                self.path,
                "live",
                "custom",
                dict(x, start=day["day"], end=day["day"]),
                Event(),
                lambda *a: None,
            )
            self.assertEqual(
                [r["code"] for r in day["picks"]], [r["code"] for r in one["rows"] if r["picked"]]
            )
            self.assertEqual(one["identity"]["fingerprint"], self.v["fingerprint"])
        self.assertEqual(data["orders"][0]["date"], DAYS[1])
        self.assertEqual(data["orders"][0]["signal"], DAYS[0])
