"""All clocks, quotes, sessions and user data in this suite are isolated fixtures."""

import json
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import demo_replay, quant_controller, research_chat
from radar.app import core
from radar.backtest import execution_ledger, five_sessions, review, ridge
from radar.base import quote_fields, timing
from radar.market import demo, execution
from radar.market import quotes as feeds

CODES = ["600030", "601899", "600547"]
INDEX = five_sessions.INDEX
FIRST = "2026-12-14"


def at(day=FIRST, clock="09:31:00"):
    return datetime.fromisoformat(day + " " + clock)


def quote(t, code=CODES[0], price=10.0, prev=10.0, **kwargs):
    return dict(
        dict(
            code=code,
            price=price,
            prev=prev,
            open=price,
            high=price,
            low=price,
            amount=10_000_000,
            volume=1_000_000,
            source="腾讯证券",
            name="虚拟甲",
            time=str(t),
        ),
        **kwargs,
    )


def account(codes=None, **options):
    codes = codes or CODES[:1]
    s = five_sessions.new(options, codes, at(clock="09:11:00"))
    for dt in s["dates"]:
        previous = str(five_sessions.trading.previous_session(at(dt).date()))
        s["models"][dt] = dict(
            day=dt,
            cutoff=previous,
            signals={
                code: dict(score=90 - i, factor=70 + i, why="五日", factorWhy="趋势", prev=10.0)
                for i, code in enumerate(codes)
            },
        )
    return s


def observe(s, number=1, clock="09:31:00", price=10.0, **kwargs):
    t = at(s["dates"][number - 1], clock)
    return five_sessions.observe(s, t, [quote(t, c, price) for c in s["config"]["codes"]], **kwargs)


class Learning(unittest.TestCase):
    def setUp(self):
        self.date = str(demo_replay.start().date())
        self.series = {c: demo.history(c) for c in CODES}

    def test_labels_are_purged_and_today_cannot_influence_ranking(self):
        m = ridge.train(self.series, self.date)
        self.assertEqual(m["cutoff"], "2025-12-10")
        self.assertEqual(m["size"], 3 * 128)
        v = m["stats"]
        self.assertEqual((v["training"], v["validation"]), (318, 60))
        self.assertLess(v["labelEnd"], v["split"])
        for rows in self.series.values():
            for row in rows[-5:]:
                row.update(open=1e6, high=1e6, close=1e6, low=1e6, volume=99999999)
        self.assertEqual(m, ridge.train(self.series, self.date))
        self.assertEqual(m, ridge.train(dict(reversed(list(self.series.items()))), self.date))
        for item in m["signals"].values():
            self.assertAlmostEqual(
                sum(item["impact"]) + m["coefficients"][0], item["prediction"], places=3
            )
            self.assertAlmostEqual(0.65 * item["ml"] + 0.35 * item["factor"], item["score"], delta=0.011)
        self.assertNotEqual(m["coefficients"], [0] * 8)

    def test_validation_fit_excludes_both_holdout_and_embargo(self):
        original = ridge._fit
        with patch.object(ridge, "_fit", wraps=original) as fitted:
            result = ridge.train(self.series, self.date, "ridge")
        subsets = sorted([c.args[0] for c in fitted.call_args_list], key=len)
        self.assertTrue(all(row[1] < result["stats"]["split"] for row in subsets[0]))
        self.assertTrue(all(row[1] <= result["cutoff"] for row in subsets[-1]))
        self.assertTrue(all(s["score"] == s["ml"] for s in result["signals"].values()))

    def test_history_gaps_adjustments_duplicate_and_provisional_bars_excluded(self):
        c = CODES[0]
        for change in [
            dict(finalized=False),
            dict(volume=0),
            dict(close=float("nan")),
            dict(suspended=True),
            dict(adjustment="qfq"),
            dict(adjusted=True),
            dict(code="000001"),
            dict(exRight=True),
        ]:
            rows = deepcopy(self.series[c])
            rows[-10].update(change)
            self.assertFalse(ridge.train({c: rows}, self.date)["signals"], change)
        for rows in [self.series[c][:-7], self.series[c][-74:], self.series[c] + [self.series[c][-7]]]:
            self.assertIn(c, ridge.train({c: rows}, self.date)["excluded"])

    def test_replay_is_reproducible_and_fully_offline(self):
        with patch.object(feeds, "get_text", side_effect=AssertionError("offline")):
            a = demo_replay.play({}, list(quote_fields.SECTORS))
            b = demo_replay.play({}, list(quote_fields.SECTORS))
        self.assertEqual(a, b)
        self.assertEqual(a["status"], "finished")
        self.assertEqual(len(a["models"]), 5)
        self.assertEqual(len(a["daily"]), 5)
        self.assertEqual(a["weekly"]["active"], 5)
        self.assertEqual(a["weekly"]["notes"], [])
        for key in execution_ledger.BOOKS:
            book = a[key]
            self.assertFalse(book["holdings"])
            self.assertGreater(len(book["trades"]), 0)
            self.assertEqual(a["weekly"][key]["pnl"], sum(t["cashFlow"] for t in book["trades"]))
            self.assertEqual(sum(d[key]["change"] for d in a["daily"]), a["weekly"][key]["pnl"])
        exported = research_chat.markdown(review.report(a, detailed=True))
        self.assertIn("逐笔模拟成交", exported)
        self.assertIn("合成演示", exported)
        prompt = review.report(a)
        self.assertNotIn("逐笔模拟成交", json.dumps(prompt, ensure_ascii=False))
        self.assertLessEqual(len(prompt["facts"]), 80)


class Trades(unittest.TestCase):
    def test_calendar_cutoffs_and_limits(self):
        self.assertEqual(five_sessions.schedule(at("2026-12-12")), five_sessions.schedule(at()))
        self.assertEqual(five_sessions.schedule(at(clock="14:49:59"))[0], FIRST)
        self.assertEqual(five_sessions.schedule(at(clock="14:50:00"))[-1], "2026-12-21")
        self.assertEqual(five_sessions.schedule(at("2026-09-30"))[1], "2026-10-08")
        with self.assertRaises(ValueError):
            five_sessions.schedule(at("2040-12-31"))
        for k, v in [
            ("take", 0),
            ("capital", True),
            ("stop", 1.1),
            ("slots", 11),
            ("hold", 5),
            ("pool", "all"),
            ("strategy", "invalid"),
            ("costs", {}),
        ]:
            with self.assertRaises(ValueError):
                account(**{k: v})
        for codes in (["sh000001"], ["600000", "600000"], ["0000O0"], ["600%03"], ["300001"] * 51):
            with self.assertRaises(ValueError):
                account(codes)

    def test_reject_noncontinuous_stale_future_placeholder_and_nonlive_ticks(self):
        t = at()
        invalid = [
            quote(t - timedelta(seconds=121)),
            quote(t + timedelta(seconds=1)),
            quote(t, price=11),
            quote(t, price=11.01),
            quote(t, price=10.001),
            quote(t, price=float("inf")),
            quote(t, volume=0),
            quote(t, amount=0),
            quote(t, name="ST甲"),
            quote(t, name="XD甲"),
            quote(t, name="N甲"),
            quote(t, suspended=True),
            quote(t, source=demo.SOURCE),
            quote(t, source="CSV"),
            quote(t, open=1),
            quote(t, high=9),
            quote(t, prev=10.01),
            quote(t, time=""),
            quote(t, adjusted=True),
        ]
        for q in invalid:
            s = account()
            five_sessions.observe(s, t, [q])
            self.assertFalse(s["ai"]["trades"], q)
        for clock in [
            "09:25:00",
            "11:30:00",
            "12:59:59",
            "14:50:00",
            "14:57:00",
            "15:00:00",
            "15:05:00",
        ]:
            s = account()
            observe(s, clock=clock)
            self.assertFalse(s["ai"]["trades"], clock)
        for kw in [
            dict(halted={CODES[0]: "停牌"}),
            dict(blacklist=CODES),
            dict(conflicts={(CODES[0], str(t))}),
        ]:
            s = account()
            five_sessions.observe(s, t, [quote(t)], **kw)
            self.assertFalse(s["ai"]["trades"], kw)

    def test_accounting_rounded_in_fen_and_independent_top_ranks(self):
        s = account(CODES, slots=1)
        observe(s)
        self.assertEqual(list(s["ai"]["holdings"]), CODES[:1])
        self.assertEqual(list(s["factor"]["holdings"]), CODES[-1:])
        buy = s["ai"]["trades"][0]
        self.assertEqual(buy["qty"], 9900)
        self.assertEqual(buy["price"], 1001)
        self.assertEqual(buy["stamp"], 0)
        self.assertEqual(buy["commission"], 2477)
        self.assertEqual(buy["transfer"], 99)
        self.assertEqual(buy["cash"], 10_000_000 - buy["amount"] - buy["fees"])
        self.assertGreaterEqual(buy["cash"], 0)
        info = review.snapshot(s)["ai"]
        self.assertEqual(info["pnl"], -buy["fees"] - buy["slippage"])
        self.assertEqual(info["pnl"], info["floating"])
        self.assertIsNone(info["winRate"])
        self.assertEqual(info["realized"], 0)

    def test_t_plus_one_stop_latched_limit_down_then_sell_once(self):
        s = account()
        observe(s)
        observe(s, clock="10:00:00", price=9.4)
        p = s["ai"]["holdings"][CODES[0]]
        self.assertIn("止损", p["trigger"])
        self.assertEqual(len(s["ai"]["trades"]), 1)
        self.assertIn("T+1", next(iter(s["ai"]["blocks"].values()))["reason"])
        observe(s, 2, price=9.0)
        self.assertEqual(len(s["ai"]["trades"]), 1)
        observe(s, 2, clock="09:32:00", price=10.2)
        sell = s["ai"]["trades"][-1]
        self.assertEqual(sell["side"], "卖出")
        self.assertIn("止损", sell["reason"])
        self.assertGreater(sell["stamp"], 0)
        self.assertEqual(sell["pnl"], s["ai"]["cash"] - 10_000_000)
        observe(s, 2, clock="10:02:00", price=10.3)
        self.assertFalse(s["ai"]["holdings"])
        self.assertEqual(review.snapshot(s)["ai"]["winRate"], 100)
        self.assertEqual(len(s["ai"]["trades"]), 2)

    def test_target_holding_exit_and_cannot_rebuy_same_day(self):
        for cfg, p, why in [({"take": 3}, 10.6, "止盈"), ({"hold": 1}, 10, "持有满")]:
            s = account(**cfg)
            observe(s)
            observe(s, 2, price=p)
            self.assertEqual(len(s["ai"]["trades"]), 2)
            self.assertIn(why, s["ai"]["trades"][-1]["reason"])
            self.assertFalse(s["ai"]["holdings"])
            observe(s, 3)
            self.assertIn(CODES[0], s["ai"]["holdings"])

    def test_no_model_low_coverage_budget_lots_and_thin_market(self):
        s = account(CODES)
        five_sessions.observe(s, at(), [quote(at())])
        self.assertFalse(s["ai"]["trades"])
        s["models"][FIRST]["signals"] = {CODES[0]: s["models"][FIRST]["signals"][CODES[0]]}
        observe(s, clock="09:32:00")
        self.assertFalse(s["ai"]["trades"])
        s["models"].clear()
        observe(s, clock="09:33:00")
        self.assertFalse(s["ai"]["trades"])
        s = account()
        five_sessions.observe(s, at(), [quote(at(), volume=999)])
        self.assertFalse(s["ai"]["trades"])
        self.assertIn("成交量", next(iter(s["ai"]["blocks"].values()))["reason"])
        q = quote(at(), "688001")
        self.assertFalse(execution.match_tick(q, budget=2000)["ok"])
        self.assertEqual(execution.match_tick(q, budget=2020)["qty"], 201)
        self.assertFalse(execution.match_tick(quote(at()), budget=999)["ok"])

    def test_duplicate_backward_clock_partial_frames_and_failure_do_not_trade(self):
        s = account()
        observe(s)
        before = deepcopy(s["ai"])
        observe(s, price=9.25)
        self.assertFalse(observe(s, clock="09:30:00", price=9.2))
        five_sessions.observe(s, at(clock="10:10:00"), [], error="断网")
        self.assertEqual(before, s["ai"])
        self.assertEqual(s["coverage"][FIRST]["errors"], 1)
        self.assertIn("断网", s["coverage"][FIRST]["failures"])
        self.assertFalse(five_sessions.observe(s, at(clock="10:09:00"), [quote(at(clock="10:09:00"))]))
        five_sessions.observe(s, at(clock="10:11:00"), [quote(at(clock="10:11:00"), volume=41)])
        self.assertIn("倒退", s["coverage"][FIRST]["missing"][CODES[0]])

    def test_close_and_late_settlement_never_force_an_unavailable_exit(self):
        s = account(hold=4, stop=20)
        observe(s)
        observe(s, clock="15:00:02")
        self.assertEqual(s["daily"][0]["ai"]["old"], [])
        observe(s, 5, "14:49:59", price=9.0)
        observe(s, 5, "14:51:00", price=9.0)
        observe(s, 5, "15:00:00", price=9.0)
        self.assertEqual(s["status"], "finished")
        self.assertEqual(len(s["daily"]), 5)
        self.assertIn(CODES[0], s["ai"]["holdings"])
        wk = s["weekly"]
        self.assertEqual(wk["ai"]["pnl"], wk["ai"]["floating"])
        self.assertEqual(wk["ai"]["realized"], 0)
        self.assertIsNone(wk["excess"])
        self.assertIn("未扣未来", str(wk["notes"]))
        self.assertIn("盘中跌停", str(s["ai"]["blocks"]))
        self.assertEqual(s["daily"][-1]["ai"]["noExit"], [])
        before = deepcopy(s)
        observe(s, 5, "15:01:00")
        five_sessions.roll(s, at("2026-12-22"))
        self.assertEqual(s, before)

    def test_final_day_no_buys_no_close_fills_and_uses_last_observation_for_marks(self):
        s = account()
        observe(s, 4)
        observe(s, 5, clock="14:49:58")
        self.assertIn(CODES[0], s["ai"]["holdings"])
        stale = at(s["dates"][4], "14:49:59")
        five_sessions.observe(s, stale + timedelta(seconds=4), [quote(stale)])
        self.assertIn(CODES[0], s["ai"]["holdings"])
        observe(s, 5, clock="14:50:30")
        self.assertNotIn(CODES[0], s["ai"]["holdings"])
        observe(s, 5, clock="14:55:00")
        observe(s, 5, clock="15:00:03")
        self.assertEqual(len(s["ai"]["trades"]), 2)
        self.assertEqual(s["weekly"]["groups"][0]["reason"], "期末退出")
        self.assertEqual(s["weekly"]["ai"]["floating"], 0)
        self.assertEqual(s["weekly"]["ai"]["realized"], s["ai"]["cash"] - 10_000_000)
        s = account()
        observe(s, 4)
        observe(s, 5, "13:02:00")
        five_sessions.observe(s, at(s["dates"][4], "15:00:00"), [], error="断网")
        self.assertIsNone(s["weekly"])
        five_sessions.roll(s, at(s["dates"][4], "15:05:00"))
        self.assertEqual(s["daily"][-1]["ai"]["old"], CODES[:1])
        self.assertIn("旧估值", str(s["weekly"]["notes"]))

    def test_late_start_and_missed_exit_are_disclosed_even_with_a_valid_close(self):
        s = account()
        observe(s, 4, "14:11:00")
        observe(s, 5, "09:30:40")
        stale = at(s["dates"][4], "14:49:59")
        five_sessions.observe(s, stale + timedelta(seconds=4), [quote(stale)])
        observe(s, 5, "15:00:02", price=10.2)
        self.assertIn("未覆盖开盘", str(s["daily"][3]["notes"]))
        last = s["daily"][-1]
        self.assertTrue(last["partial"])
        self.assertEqual(last["ai"]["noExit"], CODES[:1])
        self.assertEqual(last["ai"]["old"], [])
        self.assertIn("收盘价只用于估值", str(s["weekly"]["notes"]))
        self.assertEqual(len(s["ai"]["trades"]), 1)
        self.assertNotEqual(s["weekly"]["ai"]["floating"], 0)

    def test_lunch_is_not_a_sampling_gap(self):
        s = account()
        for clock in ("09:32:00", "11:29:45", "13:00:05", "14:55:10", "15:00:02"):
            observe(s, clock=clock)
        self.assertEqual(s["coverage"][FIRST]["gaps"], 2)
        self.assertFalse(s["daily"][0]["partial"])

    def test_offline_week_pause_never_shifts_or_replays(self):
        s = account()
        dates = list(s["dates"])
        five_sessions.control(s, "pause", at())
        self.assertFalse(observe(s, 3))
        five_sessions.control(s, "resume", at(dates[3], "10:30:00"))
        self.assertEqual(len(s["daily"]), 3)
        self.assertEqual(s["dates"], dates)
        old = at(dates[3], "10:29:56")
        five_sessions.observe(s, old + timedelta(seconds=10), [quote(old)])
        self.assertFalse(s["ai"]["trades"])
        five_sessions.control(s, "pause", at(dates[3], "10:31:00"))
        self.assertTrue(five_sessions.roll(s, at("2026-12-20")))
        self.assertEqual(s["weekly"]["ai"]["equity"], 10_000_000)
        self.assertEqual(s["weekly"]["active"], 0)
        self.assertIsNone(s["weekly"]["index"])
        self.assertEqual(s["status"], "finished")
        with self.assertRaises(ValueError):
            five_sessions.control(s, "resume", at("2026-12-21"))

    def test_benchmark_interval_and_frozen_ex_dividend_position(self):
        s = account()
        t = at()
        five_sessions.observe(s, t, [quote(t), quote(t, INDEX, 4000, 3900)])
        tomorrow = at(s["dates"][1])
        five_sessions.observe(s, tomorrow, [quote(tomorrow, name="XD甲", price=9.1)])
        self.assertIn(CODES[0], s["frozen"])
        observe(s, 3, price=9.1)
        end = at(s["dates"][-1], "15:00:30")
        five_sessions.observe(s, end, [quote(end, INDEX, 4200, 4110)])
        five_sessions.roll(s, end + timedelta(minutes=5))
        self.assertEqual(s["weekly"]["index"], 5)
        self.assertAlmostEqual(s["weekly"]["excess"], s["weekly"]["ai"]["rate"] - 5)
        self.assertEqual(s["ai"]["holdings"][CODES[0]]["mark"], 1000)
        self.assertEqual(len(s["ai"]["trades"]), 1)
        self.assertIn("冻结", str(s["weekly"]["notes"]))

    def test_explicit_ex_date_freezes_position_only_after_fresh_quote(self):
        s = account()
        observe(s)
        t = at(s["dates"][1])
        five_sessions.observe(s, t, [quote(t - timedelta(days=1), exRight=True)])
        self.assertFalse(s["frozen"])
        five_sessions.observe(s, t, [quote(t, price=5.0, prev=5.0, exRight=True)])
        observe(s, 3, price=5.0)
        self.assertIn(CODES[0], s["frozen"])
        self.assertEqual(s["ai"]["holdings"][CODES[0]]["mark"], 1000)
        self.assertEqual(len(s["ai"]["trades"]), 1)

    def test_cash_invariant_and_early_close(self):
        s = account()
        observe(s)
        five_sessions.control(s, "end", at(clock="10:00:00"))
        self.assertEqual(s["status"], "ended")
        self.assertEqual(len(s["ai"]["trades"]), 1)
        self.assertFalse(s["daily"])
        self.assertIn("提前结束", s["weekly"]["title"])
        s["ai"]["cash"] += 1
        with self.assertRaises(ValueError):
            review.snapshot(s)


class Bridge:
    """Capture hub jobs without real threads so completion order can be controlled."""

    def __init__(self, app):
        self.core = app
        self.jobs = {}
        self.work = {}
        self.messages = []
        self.hub = SimpleNamespace(run=self.launch)
        self.send = lambda **kw: self.messages.append(kw)
        self.services = SimpleNamespace(record_error=lambda text: True)

    def launch(self, name, work):
        if name in self.jobs:
            raise AssertionError("duplicate worker")
        self.jobs[name] = Event()
        self.work[name] = work

    def finish(self, desk, name, value=None, event="done"):
        token = self.jobs[name]
        if value is None:
            value = self.work[name](token, None)
        desk.receive(name, event, value, token)


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / "mode").write_text("live", encoding="utf8")
        self.a = core.Core(self.home)
        self.addCleanup(lambda: self.a.db.close())
        self.a.db.configure({"auto": False, "dailyBackup": False})
        self.b = Bridge(self.a)
        self.d = quant_controller.Desk(self.b)
        self.d.attach()
        self.now = at(clock="09:30:00")
        ctx = patch.object(timing, "now", side_effect=lambda: self.now)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.db = self.a.db.connection

    def start(self, config=None, **x):
        params = dict(config=config or {}, **x)
        p = self.d.request("previewQuant47", params)
        return self.d.request("startQuant47", dict(params, check=p["check"], confirm=True))

    def test_preview_consent_manual_watch_blacklist_and_duplicate_activation(self):
        self.a.db.watch(CODES[0], "黑名单")
        self.a.db.watch(CODES[1], "自选")
        plan = self.d.request("previewQuant47", {"config": {"pool": "watch"}})
        self.assertEqual(plan["config"]["codes"], CODES[1:2])
        self.assertEqual(plan["excluded"], 1)
        self.assertFalse(self.b.jobs)
        self.assertFalse(self.d.page()["active"])
        with self.assertRaises(ValueError):
            self.d.request("startQuant47", {"config": {"pool": "watch"}, "check": plan["check"]})
        self.a.db.watch(CODES[2], "自选")
        with self.assertRaises(ValueError):
            self.d.request(
                "startQuant47", {"config": {"pool": "watch"}, "check": plan["check"], "confirm": True}
            )
        run = self.start({"pool": "manual"}, manual="600030, 601899、600547 600547")["run"]
        self.assertEqual(run["config"]["codes"], CODES[1:])
        self.assertEqual(run["config"]["capital"], 100000)
        with self.assertRaises(ValueError):
            self.start()
        self.assertIn("运行中", self.d.badge())
        self.assertEqual(len(self.d.page()["recent"]), 1)
        with self.assertRaises(ValueError):
            self.d.request("controlQuant47", dict(action="end", id=run["id"]))

    def test_delayed_worker_cannot_cross_pause_end_lock_or_switch(self):
        self.start({"pool": "manual"}, manual=CODES[0])
        stale = dict(self.b.jobs)
        self.assertIn(quant_controller.QUOTES, stale)
        self.d.request("controlQuant47", dict(action="pause", id=1, confirm=True))
        self.assertTrue(all(v.is_set() for v in stale.values()))
        self.d.poll(self.now)
        self.assertFalse(self.b.jobs)
        self.d.request("controlQuant47", dict(action="resume", id=1, confirm=True))
        for job, token in stale.items():
            self.d.receive(job, "done", None, token)
        self.assertEqual(set(self.b.jobs), set(stale))
        self.assertFalse(self.d.page()["run"]["models"])
        token = self.b.jobs[quant_controller.TRAIN]
        self.d.detach()
        self.d.receive(quant_controller.TRAIN, "done", None, token)
        self.assertFalse(self.b.jobs)
        self.d.attach()
        self.d.poll(self.now)
        self.b.finish(self.d, quant_controller.QUOTES, ([], "无数据"))
        self.assertFalse(self.d.page()["run"]["ai"]["trades"])
        self.d.request("controlQuant47", dict(action="end", id=1, confirm=True))
        self.assertFalse(self.b.jobs)
        self.assertFalse(self.d.enabled)
        self.d.detach()
        self.a.switch("demo")
        self.d.attach()
        self.assertFalse(self.d.page()["run"])
        self.start()
        self.assertEqual(list(self.b.jobs), [quant_controller.PLAY])
        self.b.finish(self.d, quant_controller.PLAY)
        self.assertTrue(self.d.page()["run"]["demo"])
        self.d.detach()
        self.a.switch("live")
        self.d.attach()
        self.assertEqual(self.d.page()["run"]["status"], "ended")
        self.assertEqual(self.d.page()["run"]["weekly"]["ai"]["pnl"], 0)

    def test_quote_reuse_is_dated_and_delayed_reply_must_not_trade_after_session(self):
        s = account()
        quant_controller._save(self.db, s)
        self.a.q = {c: quote(self.now, c) for c in [CODES[0], INDEX]}
        self.d.attach()
        self.d.poll(self.now)
        self.assertFalse(self.b.jobs)
        self.assertEqual(self.d.page()["run"]["summary"]["ai"]["count"], 1)
        rev = self.d.page()["run"]["revision"]
        self.d.poll(self.now + timedelta(seconds=29))
        self.assertEqual(self.d.page()["run"]["revision"], rev)
        self.now = at(clock="11:29:59")
        self.d.poll(self.now)
        self.assertIn(quant_controller.QUOTES, self.b.jobs)
        late = quote(self.now, price=9.2)
        self.now = at(clock="11:30:03")
        self.b.finish(self.d, quant_controller.QUOTES, ([late], ""))
        self.assertEqual(self.d.page()["run"]["revision"], rev)
        self.assertNotIn("trigger", self.d.page()["run"]["ai"]["holdings"][CODES[0]])

    def test_restart_during_week_and_auto_report_when_app_returns(self):
        s = account()
        quant_controller._save(self.db, s)
        self.d.attach()
        stale = quant_controller._read(self.db, 1)
        self.d.poll(self.now)
        self.b.finish(self.d, quant_controller.QUOTES, ([quote(self.now)], ""))
        with self.assertRaisesRegex(ValueError, "已更新"):
            quant_controller._save(self.db, stale)
        self.d.detach()
        self.a.db.close()
        self.a = core.Core(self.home)
        self.b = Bridge(self.a)
        self.d = quant_controller.Desk(self.b)
        self.d.attach()
        self.assertTrue(self.d.enabled)
        self.now = at("2026-12-19")
        self.d.poll(self.now)
        r = self.d.page()["run"]
        self.assertEqual(len(r["daily"]), 5)
        self.assertEqual(len(r["ai"]["trades"]), 1)
        self.assertFalse(self.d.enabled)
        self.assertFalse(self.b.jobs)
        self.assertIn("周报已生成", self.d.badge())
        self.assertEqual(len([m for m in self.b.messages if "周报" in m.get("message", "")]), 1)
        self.d.poll(self.now + timedelta(days=1))
        self.assertEqual(r["revision"], self.d.page()["run"]["revision"])
        self.assertFalse(self.a.db.quotes())
        self.assertEqual(self.a.db.connection.execute("SELECT count(*) FROM positions").fetchone()[0], 0)
        self.assertEqual(
            self.a.db.connection.execute("SELECT count(*) FROM paper16_trades").fetchone()[0], 0
        )
        self.assertEqual(self.a.db.connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_offline_errors_rate_limit_new_attempts_and_no_old_quote_fallback(self):
        self.start({"pool": "manual"}, manual=CODES[0])
        with (
            patch.object(feeds, "fetch_history", side_effect=feeds.FeedError("offline")),
            patch.object(feeds, "fetch_quotes", side_effect=feeds.FeedError("offline")),
        ):
            self.b.finish(self.d, quant_controller.TRAIN)
            self.b.finish(self.d, quant_controller.QUOTES)
        self.assertFalse(self.d.page()["run"]["models"][FIRST]["size"])
        self.assertIn("失败", self.d.page()["run"]["coverage"][FIRST]["failures"])
        self.d.poll(self.now + timedelta(seconds=40))
        self.assertNotIn(quant_controller.TRAIN, self.b.jobs)
        self.d.poll(self.now + timedelta(minutes=3))
        self.assertIn(quant_controller.TRAIN, self.b.jobs)

    def test_hidden_portfolio_does_not_reach_assistant_or_cloud(self):
        s = account()
        observe(s)
        five_sessions.control(s, "end", at(clock="09:32:00"))
        quant_controller._save(self.db, s)
        owner = SimpleNamespace(report=None, preview="old ticket", current_id=3)
        self.b.plus = SimpleNamespace(desks={research_chat: owner})
        self.d.request("researchQuant47", {"id": 1})
        self.assertFalse(self.b.jobs)
        self.assertIsNone(owner.preview)
        self.assertIsNone(owner.current_id)
        text = research_chat.markdown(owner.report)
        self.assertNotIn(CODES[0], text)
        self.assertNotIn("虚拟甲", text)
        self.assertIn(CODES[0], research_chat.markdown(self.d.report(1, True)))
        self.assertIn("净盈亏", text)
        self.b.jobs[research_chat.MODEL] = Event()
        with self.assertRaises(ValueError):
            self.d.request("researchQuant47", {"id": 1})

    def test_actual_service_five_days_including_midweek_restart(self):
        self.now = demo_replay.start()
        notices = []
        s = self.start({"pool": "manual", "hold": 2}, manual=" ".join(CODES))["run"]
        names = {q["code"]: q["name"] for q in demo.quotes()}
        for i, day in enumerate(s["dates"], -5):
            self.now = at(day, "09:29:00")
            if i == -3:
                notices.extend(p["message"] for p in self.b.messages if p.get("message"))
                self.d.detach()
                self.a.db.close()
                self.a = core.Core(self.home)
                self.b = Bridge(self.a)
                self.d = quant_controller.Desk(self.b)
                self.d.attach()
            self.d.poll(self.now)
            self.assertEqual(list(self.b.jobs), [quant_controller.TRAIN])
            h = {c: demo.history(c)[:i] for c in CODES}
            model = ridge.train(h, day)
            self.b.finish(self.d, quant_controller.TRAIN, model)
            for tick in ["09:31:00", "14:51:00", "15:00:02"]:
                self.now = at(day, tick)
                self.d.poll(self.now)
                self.assertIn(quant_controller.QUOTES, self.b.jobs)
                quotes = [
                    dict(demo_replay._row(c, names[c], demo.history(c), i, self.now), source="腾讯证券")
                    for c in [*CODES, INDEX]
                ]
                self.b.finish(self.d, quant_controller.QUOTES, (quotes, ""))
                self.d.poll(self.now + timedelta(seconds=3))
                self.assertFalse(self.b.jobs)
            self.assertEqual(len(self.d.page()["run"]["daily"]), i + 6)
        run = self.d.page()["run"]
        self.assertEqual(run["status"], "finished")
        self.assertIsNotNone(run["weekly"]["excess"])
        self.assertFalse(self.d.enabled)
        for k in execution_ledger.BOOKS:
            summary = run["weekly"][k]
            self.assertGreater(summary["count"], 0)
            self.assertEqual(summary["positive"] + summary["negative"], summary["realized"])
            self.assertEqual(summary["equity"] - 10_000_000, sum(d[k]["change"] for d in run["daily"]))
        notices.extend(p["message"] for p in self.b.messages if p.get("message"))
        self.assertEqual(len(notices), 5)
        self.assertEqual(sum("日报" in n for n in notices), 4)
        self.assertEqual(sum("周报" in n for n in notices), 1)

    def test_one_close_attempt_after_evening_restart_without_backdated_trade(self):
        s = account()
        observe(s, 4)
        quant_controller._save(self.db, s)
        self.now = at(s["dates"][-1], "17:06:00")
        self.d.attach()
        self.d.poll(self.now)
        self.assertEqual(list(self.b.jobs), [quant_controller.QUOTES])
        t = at(s["dates"][-1], "15:00:01")
        self.b.finish(self.d, quant_controller.QUOTES, ([quote(t, price=10.3)], ""))
        run = self.d.page()["run"]
        self.assertEqual(run["status"], "finished")
        self.assertEqual(len(run["ai"]["trades"]), 1)
        self.assertEqual(run["ai"]["holdings"][CODES[0]]["mark"], 1030)
        self.assertEqual(run["daily"][-1]["ai"]["old"], [])

    def test_restart_hung_request_cannot_block_settlement(self):
        s = account()
        observe(s, 4)
        quant_controller._save(self.db, s)
        self.now = at(s["dates"][-1], "18:00:00")
        self.d.attach()
        self.d.poll(self.now)
        tok = self.b.jobs[quant_controller.QUOTES]
        self.now += timedelta(seconds=46)
        self.d.poll(self.now)
        self.assertTrue(tok.is_set())
        self.assertFalse(self.b.jobs)
        self.assertEqual(self.d.page()["run"]["daily"][-1]["ai"]["old"], CODES[:1])
