"""Choice, execution, scoring and information boundaries for synchronized blind practice."""

import copy
import json
from unittest.mock import patch

from radar.market import quotes as feeds
from radar.portfolio import blind_replay as replay23
from radar.portfolio import exercise as practice50
from tests.unit.test_practice50 import DAYS, NOW, ExerciseCase, raw

CODES = ["600000", "000001", "600519", "300166", "688111"]
PLAN = dict(size=2, codes=CODES[:2], days=5, start=DAYS[60], fixed=True, cash=1100)


def buy(slot, qty=100):
    return dict(slot=slot, qty=qty, action="buy")


def sell(slot, qty=100):
    return dict(slot=slot, qty=qty, action="sell")


class Basket(ExerciseCase):
    def setUp(self):
        super().setUp()
        self.stub(feeds, "HISTORY_DELAY", new=0)
        self.h.side_effect = lambda code, *_, **kw: self.bars[code]
        self.bars = {code: raw(code) for code in CODES}
        for i, c in enumerate(CODES):
            self.c.q[c] = dict(code=c, name=f"隐名股票{i}")

    def local(self, **params):
        plan = dict(PLAN, **params)
        for c in plan.get("codes", []):
            self.c.save_bars(c, self.bars[c])
        return self.read("replayStart", **plan)

    def advance(self, g, *items, reason=""):
        return self.read("replayOrders50", id=g["id"], step=g["step"], orders=list(items), reason=reason)

    def finish_now(self, g):
        return self.read("replayFinish", id=g["id"], step=g["step"])

    def frozen(self, g):
        return json.loads(
            self.db.execute("SELECT snapshot FROM replay23_runs WHERE id=?", (g["id"],)).fetchone()[0]
        )

    def test_all_five_blind_synchronized_and_invisible_until_settlement(self):
        g = self.local(size=5, codes=CODES, cash=100000)
        for i in range(5):
            self.assertEqual(g["positions"], [0] * 5)
            self.assertEqual(g["size"], 5)
            self.assertEqual([len(a["bars"]) for a in g["assets"]], [60 + i] * 5)
            self.assertNotIn("lesson", g)
            for a in g["assets"]:
                self.assertFalse(a["code"] or a["name"])
                for b in a["bars"]:
                    self.assertFalse(b["date"])
                    self.assertEqual(set(b), {"date", "day", "open", "close", "high", "low", "volume"})
            for forbidden in ("隐名股票", "内部标记", DAYS[0], DAYS[60], DAYS[64]):
                self.assertNotIn(forbidden, str(g))
                self.assertNotIn(forbidden, str(self.read("replayHome")["history"]))
            g = self.advance(g)
        self.assertTrue(g["finished"])
        self.assertEqual(
            [a["code"] for a in sorted(g["assets"], key=lambda a: a["code"])], sorted(CODES)
        )
        for a in g["assets"]:
            self.assertEqual([r["date"] for r in a["bars"]], DAYS)
        self.assertEqual(g["benchmarkPct"], 0)
        self.assertEqual(len(g["lesson"]["parts"]), 5)
        self.assertEqual(g["lesson"]["passive"]["count"], 5)
        self.assertEqual(g["lesson"]["invested"], 0)
        self.assertEqual(self.read(id=g["id"]), g)

    def test_switch_uses_only_successful_sale_and_orders_have_stable_priority(self):
        g = self.advance(self.local(), buy(1), buy(0), reason="  先试一手  ")
        d = g["decisions"][0]
        self.assertEqual([o["slot"] for o in d["orders"]], [0, 1])
        self.assertEqual([o["fill"]["ok"] for o in d["orders"]], [True, False])
        self.assertEqual(g["positions"], [100, 0])
        self.assertEqual(d["reason"], "先试一手")
        self.assertLess(g["cash"], 100)
        g = self.advance(g, buy(1), sell(0))
        self.assertEqual(g["positions"], [0, 100])
        self.assertEqual([o["action"] for o in g["decisions"][-1]["orders"]], ["sell", "buy"])
        self.assertGreater(g["cash"], 0)
        g = self.finish_now(g)
        self.assertEqual(g["lesson"]["filled"], 3)
        self.assertEqual(g["lesson"]["missed"], 1)
        self.assertEqual(g["lesson"]["passive"]["count"], 0)
        self.assertEqual(g["lesson"]["passive"]["pnl"], 0)
        self.assertAlmostEqual(g["pnl"], -(g["fees"] + g["slippage"]))
        self.assertEqual(g["lesson"]["documented"], 1)
        self.assertEqual(g["lesson"]["parts"][0]["fills"], 2)

    def test_limit_down_blocks_switch_and_limit_up_blocks_purchase(self):
        for c in PLAN["codes"]:
            self.bars[c][61].update(open=9, low=9)
            self.bars[c][62].update(open=11, high=11)
        g = self.advance(self.local(), buy(0))
        again = self.advance(g, sell(0), buy(1))
        self.assertEqual(again["positions"], g["positions"])
        self.assertEqual(again["cash"], g["cash"])
        self.assertEqual(again["fees"], g["fees"])
        missed = again["decisions"][1]["orders"]
        self.assertIn("跌停", missed[0]["fill"]["reason"])
        self.assertIn("预算不足", missed[1]["fill"]["reason"])
        end = self.finish_now(self.advance(again, sell(0), buy(1)))
        self.assertEqual(end["positions"], [0, 0])
        self.assertIn("涨停", end["decisions"][-1]["orders"][-1]["fill"]["reason"])
        self.assertEqual(end["lesson"]["missed"], 3)
        self.assertEqual(end["lesson"]["daily"][1]["overnight"], -100)
        self.assertEqual(end["lesson"]["daily"][1]["intraday"], 100)
        self.assertEqual(end["lesson"]["daily"][2]["overnight"], 100)

    def test_independent_contributions_reconcile_and_benchmarks_include_untraded_stock(self):
        self.bars[CODES[0]][60]["close"] = 10.3
        self.bars[CODES[0]][61].update(open=10.2, close=10.5)
        self.bars[CODES[1]][61].update(open=9.7, close=9.8)
        g = self.local(cash=3000)
        slot = next(i for i, a in enumerate(self.frozen(g)["basket"]) if a["code"] == CODES[0])
        g = self.advance(self.advance(g, buy(slot)), buy(slot))
        self.assertEqual(g["benchmarkPct"], 1.5)
        g = self.finish_now(g)
        report = g["lesson"]
        self.assertEqual(report["overnight"], -10)
        self.assertEqual(report["intraday"], 90)
        self.assertAlmostEqual(report["friction"], g["fees"] + g["slippage"])
        self.assertAlmostEqual(g["pnl"], 80 - report["friction"])
        self.assertEqual(g["pnl"], g["gains"][slot])
        self.assertEqual(g["gains"][1 - slot], 0)
        self.assertEqual(report["parts"][1 - slot]["rate"], -2)
        self.assertEqual(report["parts"][slot]["rate"], 5)
        self.assertEqual(report["passive"]["count"], 2)
        self.assertAlmostEqual(
            report["passive"]["pnl"], sum(r["passive"]["pnl"] for r in report["parts"])
        )
        self.assertAlmostEqual(report["passive"]["rate"], 100 * report["passive"]["pnl"] / 3000, 4)
        self.assertEqual(len(g["assets"][0]["bars"]), 62)

    def test_branch_retains_exact_prefix_but_no_unseen_bars_or_original_moves(self):
        g = self.advance(self.local(), buy(1), reason="跟踪一手")
        old = self.finish_now(self.advance(self.advance(g, sell(1)), reason="不再追"))
        self.db.execute("DELETE FROM bars")
        r = self.read("replayBranch50", id=g["id"], day=2)
        self.assertEqual(r["original"], g["id"])
        self.assertEqual(r["days"], 3)
        for k in ("decisions", "positions", "gains", "assets", "cash", "fees", "slippage", "equity"):
            self.assertEqual(r[k], g[k])
        self.assertEqual([len(a["bars"]) for a in self.frozen(r)["basket"]], [63, 63])
        self.assertNotIn("reference", r)
        self.assertNotIn("不再追", str(r))
        with self.assertRaisesRegex(ValueError, "至少"):
            self.finish_now(r)
        replay = self.advance(self.advance(r), sell(1))
        report = replay["lesson"]["comparison"]
        self.assertEqual(report["changes"], 2)
        self.assertEqual(report["difference"], 0)
        self.assertEqual(self.read(id=old["id"]), old)
        again = self.read("replayBranch50", id=replay["id"], day=1)
        again = self.finish_now(self.advance(again))
        self.assertGreater(again["lesson"]["comparison"]["difference"], 0)
        self.assertEqual(len(again["lesson"]["comparison"]["steps"]), 1)

    def test_bad_fields_duplicate_stale_progress_and_mixed_operations_do_not_advance(self):
        g = self.local()
        for items in (
            [buy(1), sell(1)],
            [buy(2)],
            [buy(True)],
            [sell(-1)],
            [sell(1, False)],
            [buy(1, 0)],
            [dict(buy(0), code=CODES[0])],
            [None],
            [dict(buy(0), action="hold")],
            [buy(0), buy(1), buy(1)],
        ):
            with self.assertRaises(ValueError):
                self.advance(g, *items)
        with self.assertRaises(ValueError):
            self.advance(g, reason="x" * 501)
        with self.assertRaises(ValueError):
            self.read("replayStep", id=g["id"], step=0, action="hold")
        with self.assertRaises(ValueError):
            self.read("replayOrders50", id=g["id"], step=0)
        self.assertEqual(self.read(id=g["id"]), g)
        nextday = self.advance(g)
        with self.assertRaisesRegex(ValueError, "更新"):
            self.advance(g, sell(0))
        self.assertEqual(self.read(id=g["id"]), nextday)
        self.assertEqual(self.saved(), 1)
        single = self.read("replayStart", code=CODES[0], days=5)
        with self.assertRaises(ValueError):
            self.advance(single, buy(0))

    def test_lot_size_and_unheld_sale_rejected_without_stopping_other_fills(self):
        g = self.local(size=3, codes=[CODES[0], CODES[1], CODES[4]], cash=10000)
        slot = next(i for i, v in enumerate(self.frozen(g)["basket"]) if v["code"] == CODES[4])
        other = [i for i in range(3) if i != slot]
        g = self.advance(g, buy(slot), sell(other[0]), buy(other[1]))
        self.assertEqual(g["positions"][other[1]], 100)
        self.assertEqual(g["positions"][slot], 0)
        self.assertIn("200 股", str(g["decisions"]))
        self.assertIn("T+1", str(g["decisions"]))
        g = self.advance(g, buy(slot, 201))
        self.assertEqual(g["positions"][slot], 201)
        g = self.finish_now(self.advance(g, sell(slot, 201)))
        self.assertEqual(g["positions"][slot], 0)

    def test_scope_constraints_and_misaligned_windows(self):
        for wrong in (
            dict(size=0),
            dict(size=True),
            dict(size=6),
            dict(size=1),
            dict(code=CODES[0]),
            dict(codes=CODES),
            dict(codes=CODES[:1] * 2),
            dict(codes=["600000", "invalid"]),
            dict(watch=True),
            dict(codes=""),
            dict(codes=None),
        ):
            with self.assertRaises(ValueError):
                self.read("replayStart", **dict(PLAN, **wrong))
        self.bars[CODES[0]].pop(13)
        with self.assertRaisesRegex(ValueError, "相同"):
            self.local()
        self.c.save_bars(CODES[2], self.bars[CODES[2]])
        with self.assertRaisesRegex(ValueError, "相同"):
            self.read("replayStart", **PLAN)
        self.c.db.watch(CODES[2], "黑名单", "隐私备注")
        with self.assertRaisesRegex(ValueError, "相同"):
            self.read("replayStart", **dict(PLAN, codes=[]))
        self.assertEqual(self.saved(), 0)

    def test_explicit_download_frozen_and_watch_scope_rechecked(self):
        for c in CODES[:2]:
            self.c.db.watch(c, "关注", "私人记录")
        self.start(plan=dict(PLAN, codes=[], watch=True))
        snap = self.render()
        self.c.db.watch(CODES[1], "黑名单", "临时排除")
        self.d.receive(practice50.JOB, "done", snap, self.token)
        self.assertIn("范围", self.sent[-1]["practice50"]["error"])
        self.assertEqual(self.saved(), 0)
        self.c.db.watch(CODES[1], "关注", "私人记录")
        self.start(task=2, plan=PLAN)
        g = self.read(id=self.finish()["id"])
        self.assertTrue(g["online"])
        self.assertFalse(self.discovery.called)
        for c in PLAN["codes"]:
            self.assertNotIn(c, str(self.sent))
        self.assertNotIn("私人记录", str(self.h.call_args_list))
        self.assertEqual(self.db.execute("SELECT count(*) FROM bars").fetchone()[0], 0)
        self.h.side_effect = AssertionError("offline resumption")
        g = self.finish_now(self.advance(g, buy(1)))
        self.assertEqual(g["download"]["scope"], "指定组合")
        self.assertEqual(g["download"]["source"], "腾讯证券")

    def test_bad_download_or_conflicting_local_record_not_committed(self):
        self.start(plan=PLAN)
        snap = self.render()
        snap["basket"][0]["bars"][1]["date"] = DAYS[0]
        with self.assertRaisesRegex(ValueError, "不一致"):
            practice50._commit(self.c, replay23.parameters(PLAN, str(NOW.date())), snap, NOW)
        self.d.detach()
        self.c.save_bars(CODES[1], [dict(self.bars[CODES[1]][5], open=10.3)])
        self.start(task=2, plan=PLAN)
        self.assertIn("冲突", self.finish()["error"])
        self.bars[CODES[0]].pop(5)
        self.start(task=3, plan=PLAN)
        self.assertIn("同一段", self.finish()["error"])
        self.assertEqual(self.saved(), 0)

    def test_different_futures_have_same_decision_inputs(self):
        changed = copy.deepcopy(self.bars)
        changed[CODES[0]][64]["close"] = 10.11
        with patch("radar.portfolio.blind_replay.SystemRandom.shuffle", lambda _, pool: None):
            first = self.local()
            self.bars = changed
            other = self.local()
        slot = next(i for i, a in enumerate(self.frozen(first)["basket"]) if a["code"] == CODES[0])
        self.assertEqual(self.frozen(first)["basket"][slot]["bars"][-1]["close"], 10)
        self.assertEqual(self.frozen(other)["basket"][slot]["bars"][-1]["close"], 10.11)
        for i in range(5):
            self.assertEqual(dict(first, id=0), dict(other, id=0))
            orders = [buy(slot)] if not i else []
            first = self.advance(first, *orders)
            other = self.advance(other, *orders)
        self.assertNotEqual(first["pnl"], other["pnl"])
