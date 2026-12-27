"""No network. Two time-stamped sources are required to expose intraday order-size estimates."""

import unittest
from datetime import timedelta
from threading import Event
from unittest.mock import patch

from radar.ai import audit, cloud_engine, cloud_jobs, decision_inputs, decision_protocol
from radar.backtest import intraday_flows
from radar.base import timing
from radar.market import flow_evidence
from radar.market import quotes as feeds
from radar.market.snapshots import dump, stamp
from tests.unit import test_cloud50 as cloud
from tests.unit import test_daily50 as daily
from tests.unit.test_cloud50 import FIRST, LAST, at, decision, quote
from tests.unit.test_daily50 import P, S
from tests.unit.test_flow50 import wire

TIME = at(hms="10:13:12")
JOB = intraday_flows.JOB


def source(code=S, t=TIME, **kw):
    return dict(wire(code, t, f14="模拟甲", f2=10, f6=16000000), **kw)


class TwoFeeds(unittest.TestCase):
    def setUp(self):
        self.q = quote(TIME, S)
        self.obs = intraday_flows.parse([source()], [S], TIME)[S]

    def test_public_values_are_converted_once_and_only_for_the_same_quote(self):
        self.assertEqual(
            self.obs.evidence(self.q, TIME),
            dict(liveFlowAt=stamp(TIME), liveMainWan=600, liveBigWan=-100, liveSuperWan=700),
        )
        self.assertTrue(self.obs.matches(dict(self.q, source="新浪财经", amount=15999999), TIME))
        for change in [
            dict(name="模拟乙"),
            dict(code=P),
            dict(adjusted=True),
            dict(source="手工录入"),
            dict(source="东方财富"),
            dict(quality="报价冲突"),
            dict(priceConflict=True),
            dict(suspended=True),
            dict(time=stamp(TIME + timedelta(seconds=1))),
            dict(time=stamp(TIME - timedelta(seconds=46))),
            dict(price=9.99, low=9.99),
            dict(price=10.01, high=10.01),
            dict(volume=0),
            dict(amount=12800000),
        ]:
            with self.subTest(change=change):
                self.assertFalse(self.obs.evidence(dict(self.q, **change), TIME))
        self.assertTrue(self.obs.matches(self.q, TIME + timedelta(seconds=90)))
        self.assertFalse(self.obs.matches(self.q, TIME + timedelta(seconds=91)))

    def test_bad_rows_duplicates_and_mixed_sessions(self):
        for row in [
            source(P),
            source(f13=0),
            source(f13=True),
            source(f297=20261211),
            source(f124=False),
            source(f124=10**12),
            source(f14=""),
            source(f6=-1),
            source(f62=0),
            source(f2=True),
            source(f2=10.005),
            source(f6=12345),
            source(f66=float("nan")),
            source(f62=True),
            source(f62=17e6, f66=18e6),
            source(t=TIME + timedelta(seconds=1)),
            source(t=TIME - timedelta(seconds=91)),
            None,
            [],
            {"f12": []},
        ]:
            with self.subTest(row=row):
                self.assertFalse(intraday_flows.parse([row], [S], TIME))
        self.assertFalse(intraday_flows.parse([source(), source()], [S], TIME))
        self.assertEqual(set(intraday_flows.parse([source(), source(P), source()], [S, P], TIME)), {P})
        for t in (
            at(hms="09:29:59"),
            at(hms="11:30:00"),
            at(hms="12:59:59"),
            at(hms="14:57:00"),
            at(hms="15:02:00"),
            at("2026-12-13"),
        ):
            self.assertFalse(intraday_flows.parse([source(t=t)], [S], t))

    def test_cancellation_and_cooldown(self):
        token = Event()
        with (
            patch.object(timing, "now", return_value=TIME),
            patch.object(flow_evidence, "_batch", side_effect=feeds.FeedError("HTTP 429")) as ask,
        ):
            self.assertEqual(intraday_flows.fetch([S, S, "junk"], token), ({}, True))
            ask.assert_called_once_with([S])
            self.assertEqual(intraday_flows.fetch(cloud.SYMBOLS[:101], token), ({}, False))
            ask.side_effect = lambda codes: token.set() or [source()]
            with self.assertRaises(InterruptedError):
                intraday_flows.fetch([S], token)
            with self.assertRaises(InterruptedError):
                intraday_flows.fetch([S], token)
            self.assertEqual(ask.call_count, 2)
        cache = intraday_flows.Cache()
        self.assertTrue(cache.start(TIME))
        self.assertFalse(cache.start(TIME + timedelta(seconds=59)))
        cache.receive(({}, True), TIME)
        self.assertFalse(cache.start(TIME + timedelta(seconds=599)))
        self.assertTrue(cache.start(TIME + timedelta(seconds=600)))
        cache.receive(({}, False), TIME + timedelta(seconds=600))
        self.assertFalse(cache.start(TIME + timedelta(seconds=700)))

    def test_local_diagnostic_is_sanitized_and_expires_without_resetting_backoff(self):
        for failure, note, seconds in (
            (feeds.FeedError("push2.eastmoney.com HTTP 502"), "盘中资金源暂时不可用（HTTP 502）", 120),
            (feeds.FeedError("HTTP 429"), "盘中资金查询受限（HTTP 429）", 600),
            (feeds.FeedError("proxy-private-data HTTP 502"), "盘中资金源暂时不可用", 120),
            (ValueError("HTTP 502"), "盘中资金源响应未通过校验", 120),
        ):
            with (
                self.subTest(failure=failure),
                patch.object(timing, "now", return_value=TIME),
                patch.object(flow_evidence, "_batch", side_effect=failure) as ask,
            ):
                cache = intraday_flows.Cache()
                self.assertTrue(cache.start(TIME))
                cache.receive(intraday_flows.fetch([S], Event()), TIME)
                self.assertEqual(cache.issue(TIME), note)
                self.assertFalse(cache.get(S, self.q, TIME))
                self.assertFalse(cache.issue(TIME - timedelta(seconds=1)))
                self.assertFalse(cache.issue(TIME + timedelta(seconds=seconds)))
                self.assertFalse(cache.issue(TIME + timedelta(days=1)))
                cache.clear()
                self.assertFalse(cache.issue(TIME))
                self.assertFalse(cache.start(TIME + timedelta(seconds=seconds - 1)))
                self.assertTrue(cache.start(TIME + timedelta(seconds=seconds)))
                ask.assert_called_once_with([S])


class Reasons(unittest.TestCase):
    def setUp(self):
        self.s = cloud_engine.new({"liveFlow": 1}, {}, TIME)
        self.q = quote(TIME, FIRST)
        self.inputs = {
            FIRST: dict(flowWan=-400, flowDay="2026-12-11", liveMainWan=34, liveFlowAt=stamp(TIME))
        }
        self.cache = intraday_flows.Cache()
        self.cache.receive((intraday_flows.parse([source(FIRST)], [FIRST], TIME), False), TIME)
        self.data = self.packet()

    def packet(self, t=TIME):
        return decision_inputs.decision_message(
            self.s, {FIRST: self.q}, t, self.inputs, flows=self.cache
        )

    def parse(self, text, field="liveMainWan"):
        action = decision(FIRST)
        action["orders"][0].update(why=text, basis=["price", field])
        return decision_protocol.parse(dump(action), "decide", self.data)["orders"][0]

    def test_prior_and_current_flows_have_separate_evidence(self):
        row = self.data["rows"][0]
        self.assertEqual((row["liveMainWan"], row["flowWan"]), (600, -400))
        proof = self.parse("上次收盘主力净流出400万元，盘中主力净流入600万元")["evidence"][1]
        self.assertIn("东方财富", proof["reference"])
        self.assertEqual(proof["asof"], stamp(TIME))
        self.parse("今日主力资金净额为正")
        self.parse("盘中主力净额600万元")
        self.parse("主力资金净流入")
        self.parse("盘中大单净流出100万", "liveBigWan")
        self.parse("超大单净流入", "liveSuperWan")
        self.parse("昨日主力净流出400万", "flowWan")
        for why, basis in [
            ("盘中主力净额为负", "liveMainWan"),
            ("今日主力净流出400万", "liveMainWan"),
            ("今日主力净流出400万", "flowWan"),
            ("今天主力净流入", "flowWan"),
            ("上一交易日主力资金净流入600万", "flowWan"),
            ("今日超大单净流出", "liveSuperWan"),
            ("超大单净额600万元", "liveSuperWan"),
            ("大单净流入100万", "liveBigWan"),
            ("大单净流出", "liveMainWan"),
            ("昨日超大单净流入", "liveSuperWan"),
            ("主力净流入", "pct"),
        ]:
            with self.subTest(why=why, basis=basis), self.assertRaisesRegex(ValueError, "证据"):
                self.parse(why, basis)

    def test_disabled_stale_or_untrusted_snapshot_cannot_supply_a_claim(self):
        self.assertNotIn("liveMainWan", decision_protocol.SCOUT_UNITS)
        self.assertNotIn("liveMainWan", self.packet(TIME + timedelta(seconds=91))["rows"][0])
        self.s["config"]["liveFlow"] = 0
        self.data = self.packet()
        self.assertNotIn("liveMainWan", self.data["rows"][0])
        with self.assertRaisesRegex(ValueError, "证据"):
            self.parse("今日主力净流出", "flowWan")
        self.s["config"]["liveFlow"] = 1
        self.cache.rows.clear()
        self.assertNotIn("liveFlowAt", self.packet()["rows"][0])


class Profile(unittest.TestCase):
    launch = daily.App.launch
    finish = daily.App.finish

    def setUp(self):
        daily.App.setUp(self)
        self.d.cfg["enabled"] = False
        self.now = TIME
        self.d.prices[S] = quote(TIME, S)
        self.patch = patch.object(flow_evidence, "_batch", return_value=[source()])
        self.ask = self.patch.start()
        self.addCleanup(self.patch.stop)

    def follow(self, code=S, funds=True):
        self.d.request("watchQuotes50", dict(codes=[code], detail=True, funds=funds))

    def get(self):
        return self.d.request("profileTicks50", dict(codes=[S]))["items"][0].get("liveFlow", {})

    def test_visible_manual_and_stale(self):
        self.core.config["auto"] = False
        self.follow()
        self.assertFalse(self.b.jobs)
        self.assertFalse(self.get()["auto"])
        self.d.request("updateProfile50", dict(code=S, group="funds"))
        self.assertTrue(self.get()["pending"])
        self.assertIn("quote", self.d.wanted)
        self.finish(JOB)
        self.assertNotIn(JOB, self.packets[-1]["jobs"])
        self.assertEqual(self.get()["liveMainWan"], 600)
        self.d.prices[S].update(price=10.01, high=10.01)
        self.assertTrue(self.get()["mismatch"])
        self.assertNotIn("liveMainWan", self.get())
        self.d.prices[S].update(price=10)
        self.now += timedelta(seconds=91)
        self.d.money.poll(self.now)
        self.assertNotIn("liveMainWan", self.get())
        self.assertNotIn(JOB, self.b.jobs)
        self.ask.assert_called_once_with([S])

    def test_abandon_hidden_and_late_updates(self):
        self.core.config["auto"] = True
        self.follow(funds=False)
        self.assertNotIn(JOB, self.b.jobs)
        self.follow()
        token = self.b.jobs[JOB]
        self.follow(P)
        self.assertNotIn(JOB, self.packets[-1]["jobs"])
        self.assertTrue(token.is_set())
        self.assertNotIn(JOB, self.b.jobs)
        self.d.receive(JOB, "done", ({}, False), token)
        self.follow()
        self.assertNotIn(JOB, self.b.jobs)
        self.now += timedelta(seconds=60)
        self.d.money.poll(self.now)
        self.assertIn(JOB, self.b.jobs)
        self.b.sensitive = True
        self.d.money.poll(self.now)
        self.assertNotIn(JOB, self.b.jobs)
        self.b.sensitive = False
        self.now = at(hms="11:30:00")
        self.d.money.poll(self.now)
        self.assertFalse(self.get())
        self.ask.assert_not_called()

    def test_manual_failure_is_local_to_the_security_and_recovers(self):
        self.core.config["auto"] = False
        self.ask.side_effect = feeds.FeedError("push2.eastmoney.com HTTP 502")
        self.follow()
        self.d.request("updateProfile50", dict(code=S, group="funds"))
        self.finish(JOB)
        item = self.get()
        self.assertIn("HTTP 502", item["issue"])
        self.assertNotIn("liveMainWan", item)
        self.assertEqual(item["retry"], stamp(TIME + timedelta(minutes=2)))
        self.follow(P)
        self.follow()
        self.assertFalse(self.get()["issue"])
        self.assertEqual(self.ask.call_count, 1)
        self.now += timedelta(minutes=2)
        self.d.prices[S] = quote(self.now, S)
        self.ask.side_effect = None
        self.ask.return_value = [source(t=self.now, f62=0, f72=0, f66=0)]
        self.core.config["auto"] = True
        self.d.money.poll(self.now)
        self.finish(JOB)
        self.assertEqual(self.get()["liveMainWan"], 0)
        self.assertFalse(self.get()["issue"])

    def test_toggle_validation(self):
        for request in (
            dict(codes=[S], funds=True),
            dict(codes=[S], detail=True, funds=True, timeline=True),
        ):
            with self.assertRaises(ValueError):
                self.d.request("watchQuotes50", request)


class Pilot(unittest.TestCase):
    setUp = cloud.Integration.setUp
    patch = cloud.Integration.patch
    quotes = cloud.Integration.quotes
    start = cloud.Integration.start
    configure = cloud.Integration.configure
    control = cloud.Integration.control
    chat = cloud.Integration.chat
    turn = cloud.Integration.turn

    def test_cloud_log_links_the_outage_without_sending_it_to_the_model(self):
        def unavailable(codes):
            raise feeds.FeedError("push2.eastmoney.com HTTP 502")

        self.patch(flow_evidence, "_batch", unavailable)
        self.start(dict(config=dict(liveFlow=1)))
        self.b.drain()
        for _ in range(17):
            self.turn()
        s = audit.read(self.db, active=True)
        self.assertEqual(len(self.b.requests), 10)
        self.assertEqual(len(s["book"]["trades"]), 1)
        self.assertNotIn("HTTP 502", dump(self.b.requests))
        self.assertNotIn("liveFlowHint", dump(self.b.requests))
        self.assertNotIn("liveFlowAt", self.actions[0]["rows"][0])
        item = audit.detail(self.db, dict(id=s["id"], number=10))["item"]
        self.assertEqual(item["kind"], "decision")
        self.assertEqual(item["liveFlowCount"], 0)
        self.assertIn("HTTP 502", item["liveFlowHint"])
        self.assertNotIn("HTTP 502", dump(item["request"]))
        self.assertFalse(self.b.errors)
        self.control("pause")
        self.assertFalse(self.d.flows.issue(self.now))

    def test_only_candidates_and_no_new_model_charge(self):
        seen = []

        def money(codes):
            seen.append(codes)
            return [source(c, self.now) for c in codes]

        self.patch(flow_evidence, "_batch", money)
        self.start(dict(config=dict(liveFlow=1)))
        self.b.drain()
        for _ in range(17):
            self.turn()
        self.assertTrue(self.actions)
        self.assertEqual(seen, [[LAST]])
        self.assertEqual(self.actions[0]["rows"][0]["liveMainWan"], 600)
        s = audit.read(self.db, active=True)
        n = len(self.b.requests)
        self.assertEqual(n, 10)
        self.assertEqual(s["today"]["callsLeft"], 36 - n)
        self.assertEqual(len(s["book"]["trades"]), 1)
        self.assertFalse(self.db.execute("SELECT 1 FROM funds28").fetchone())
        self.assertFalse(self.b.errors)
        self.control("pause")
        self.assertFalse(self.d.flows.rows)

    def test_slow_public_feed_does_not_block_price_checks_or_fills(self):
        self.start(dict(config=dict(liveFlow=1)))
        for _ in range(20):
            self.now += timedelta(seconds=15)
            self.d.auth.limits.starts.clear()
            self.d.poll(self.now)
            for job in list(self.b.jobs):
                if job != cloud_jobs.MONEY:
                    self.b.finish(job)
        self.assertIn(cloud_jobs.MONEY, self.b.jobs)
        self.assertNotIn("liveFlowAt", self.actions[0]["rows"][0])
        s = audit.read(self.db, active=True)
        self.assertEqual(len(s["book"]["trades"]), 1)
        details = audit.detail(self.db, dict(id=s["id"], number=10))
        self.assertIn("仍在查询", details["item"]["liveFlowHint"])
        token = self.b.jobs[cloud_jobs.MONEY]
        self.control("pause")
        self.assertTrue(token.is_set())
        self.d.receive(cloud_jobs.MONEY, "done", ({}, False), token)
        self.assertFalse(self.d.flows.rows)
