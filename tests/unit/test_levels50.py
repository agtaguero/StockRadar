"""Opt-in, independently confirmed AI price reviews. All market and transport fixtures are synthetic."""

import json
import unittest
from datetime import datetime, timedelta

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import cloud_jobs, cloud_policy, decision_protocol
from radar.ai import decision_inputs as pilot50
from radar.ai import price_checks as levels50
from radar.ai import report as report50
from radar.market.snapshots import dump, stamp
from tests.unit import test_cloud50 as fixture
from tests.unit.test_cloud50 import FIRST, LAST, PRIVATE, SECRET, accept, at, decision, packet, quote


def level(**override):
    return dict(
        dict(
            code=FIRST,
            price=10.12,
            direction="above",
            basis=["price", "pct"],
            why="放量后重新核对回撤风险",
        ),
        **override,
    )


class Levels(unittest.TestCase):
    def setUp(self):
        self.t = at()
        self.s = paper50.new(dict(priceReview=1), {}, self.t)
        self.s["serial"] = 1
        self.p = packet(self.s, self.t)
        self.up = level()
        self.down = level(price=9.66, direction="below")

    def test_opt_in_prompt_permissions_and_schema(self):
        s = paper50.new({}, {}, self.t)
        self.assertNotIn("priceReview", packet(s, self.t))
        self.assertTrue(self.p["priceReview"])
        self.assertEqual(decision_protocol.prompt("decide"), decision_protocol.DECIDE)
        self.assertEqual(decision_protocol.prompt("scout", levels=True), decision_protocol.SCOUT)
        self.assertNotIn("levels", decision_protocol.schema("gpt-4o-mini", "decide")["schema"]["required"])
        m = decision_protocol.schema("gpt-4o-mini", "decide", levels=True)["schema"]
        self.assertIn("levels", m["required"])
        self.assertEqual(
            m["properties"]["levels"]["items"]["properties"]["direction"]["enum"], ["above", "below"]
        )
        for val in (-1, True, "1", 2, [], None):
            with self.assertRaises(ValueError):
                pilot50.configuration({"priceReview": val})
        with self.assertRaises(ValueError):
            accept(s, self.t, msg=decision(levels=[self.up]))
        with self.assertRaises(ValueError):
            accept(self.s, self.t, msg=decision())
        with self.assertRaises(ValueError):
            paper50.accept(s, decision(levels=[self.up]), self.p, self.t)
        self.assertEqual(s["today"]["decisions"], 0)
        self.assertFalse(s["pending"])

    def test_validated_levels_fail_as_unit_with_otherwise_legal_order(self):
        for bad in [
            "wrong",
            None,
            [[]],
            [self.up] * 4,
            [self.up, self.up],
            [level(code=LAST)],
            [level(price="10.3")],
            [level(price=10.001)],
            [level(price=10)],
            [level(price=9.99)],
            [level(price=10.7, direction="below")],
            [level(direction=[])],
            [level(direction="up")],
            [level(price=True)],
            [level(why="")],
            [level(why="https://example.com")],
            [level(basis=["price", "roe"])],
            [level(basis=["pct", "openPct"])],
            [level(basis=["price", "price"])],
            [level(qty=100)],
            [level(price=float("inf"))],
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                accept(self.s, self.t, msg=decision(levels=bad))
        self.assertFalse(self.s["pending"])
        self.assertEqual(self.s["today"]["decisions"], 0)
        accept(self.s, self.t, msg=decision(orders=[], levels=[self.up, self.down]))
        self.assertEqual(self.s["lastDecision"]["levels"][0]["evidence"][0]["value"], 10)
        self.assertEqual(len(self.s["watchLevels"]["items"]), 2)
        self.assertFalse(self.s["pending"])

    def test_insufficient_budget_interval_rescan_pause_and_session_end(self):
        cases = [
            ({}, dict(next=2), "09:45:00", None),
            (dict(scans=2), dict(rescan=True), "09:45:00", None),
            ({}, {}, "11:29:00", None),
            ({}, {}, "14:55:00", None),
            ({}, {}, "09:45:00", {"callsLeft": 0}),
            (dict(tokenLimit=100), {}, "09:45:00", {"calls": 1, "reports": 1, "inputTokens": 200}),
            (dict(tokenLimit=100), {}, "09:45:00", {"calls": 1, "reports": 0}),
        ]
        for cfg, options, hms, day in cases:
            t = at(hms=hms)
            s = paper50.new(dict(cfg, priceReview=1), {}, self.t)
            s["today"].update(day or {})
            accept(s, t, msg=decision(orders=[], levels=[self.up], **options))
            self.assertNotIn("watchLevels", s)
            self.assertIn("不提前", s["lastDecision"]["levelStatus"])
        for end in ("11:30:00", "13:00:00", "15:00:01"):
            t = at(hms="11:23:00")
            s = paper50.new(dict(priceReview=1), {}, t)
            accept(s, t, msg=decision(orders=[], levels=[self.up]))
            self.assertEqual(s["watchLevels"]["stop"], stamp(at(hms="11:30:00")))
            self.assertTrue(paper50.roll(s, at(hms=end)))
            self.assertNotIn("watchLevels", s)
        accept(self.s, self.t, msg=decision(orders=[], levels=[self.up]))
        for action in ("pause", "resume", "end"):
            paper50.control(self.s, action, self.t)
            self.assertNotIn("watchLevels", self.s)

    def test_ineligible_samples_and_stale_confirmation(self):
        s = self.s
        accept(s, self.t, msg=decision(orders=[], levels=[self.up, self.down]))
        ready = self.t + timedelta(seconds=120)
        for now in [self.t, ready - timedelta(seconds=1), self.t + timedelta(minutes=15)]:
            self.assertFalse(levels50.watching(s, now))

        def check(now, price, *, sample=None, conflicts=()):
            return levels50.check(s, now, {FIRST: quote(sample or now, price=price)}, conflicts)

        self.assertIsNone(check(ready, 10.21, sample=ready - timedelta(seconds=1)))
        self.assertFalse(levels50.requested(s, ready))
        self.assertIsNone(check(ready, 10.12))
        self.assertTrue(levels50.requested(s, ready))
        self.assertIsNone(check(ready, 10.12))
        self.assertFalse(levels50.requested(s, ready))
        self.assertIsNone(check(ready, 10.20))
        self.assertIsNone(check(ready + timedelta(seconds=91), 10.35))
        self.assertIsNone(check(ready, 9.65))
        self.assertIsNone(check(ready + timedelta(seconds=10), 9.60, conflicts={(FIRST, stamp(ready))}))
        self.assertIsNone(check(ready, 9.65))
        signal = check(ready + timedelta(seconds=10), 9.66)
        self.assertEqual(signal["matches"][0]["first"], 9.65)
        self.assertEqual(signal["matches"][0]["current"], 9.66)
        self.assertEqual(signal["matches"][0]["direction"], "below")
        self.assertNotIn("why", str(signal))
        self.assertNotIn("orders", str(signal))
        self.assertIsNone(check(ready, 10.25, conflicts={(FIRST, stamp(self.t))}))
        self.assertTrue(all(x["invalid"] for x in s["watchLevels"]["items"]))
        self.assertFalse(levels50.requested(s, ready))


class Trigger(unittest.TestCase):
    setUp = fixture.Integration.setUp
    patch = fixture.Integration.patch
    start = fixture.Integration.start
    configure = fixture.Integration.configure
    control = fixture.Integration.control
    turn = fixture.Integration.turn
    price = 10
    fail = False

    def quotes(self, codes, **kw):
        return [quote(self.now, c, self.price if c == LAST else 10) for c in codes]

    def chat(self, address, key, payload, cancel):
        system, user = payload["messages"]
        if system["content"] == decision_protocol.SCOUT:
            return fixture.Integration.chat(self, address, key, payload, cancel)
        data = json.loads(user["content"])
        self.assertNotIn(SECRET, dump(payload))
        self.assertNotIn(PRIVATE, dump(payload))
        self.assertIn("levels", payload["response_format"]["json_schema"]["schema"]["required"])
        self.assertEqual(system["content"], decision_protocol.prompt("decide", levels=True))
        self.assertIn("priceReview", data)
        self.b.requests.append(data)
        if not self.actions:
            answer = decision(orders=[], next=40, levels=[level(code=LAST)])
        else:
            answer = decision(LAST, next=25, levels=[])
        self.actions.append(data)
        return dict(
            choices=[
                dict(
                    finish_reason="stop",
                    message=dict(role="assistant", content="invalid" if self.fail else dump(answer)),
                )
            ],
            usage=dict(prompt_tokens=500, completion_tokens=200),
        )

    def launch(self):
        self.start({"config": dict(priceReview=1)})
        self.b.drain()
        for _ in range(21):
            self.turn()
            if self.actions:
                break
        self.assertEqual(len(self.actions), 1)
        s = audit50.read(self.db)
        self.assertIn("watchLevels", s)
        self.assertNotIn("priceTrigger", self.actions[0])
        self.assertNotIn("priceReview", self.b.requests[0])
        self.assertIn("观察价位", cloud_policy.caption(s, self.now))
        self.assertEqual(s["today"]["calls"], 10)
        self.price = 10.30
        self.turn(80)
        self.assertFalse(audit50.read(self.db)["watchLevels"].get("hits"))
        self.turn(50)
        s = audit50.read(self.db)
        self.assertTrue(levels50.requested(s, self.now))
        self.assertEqual(len(self.actions), 1)
        self.assertFalse(s["pending"])
        return s

    def test_confirmed_scheduler_activation_evidence_delayed_fill_and_export(self):
        original = self.launch()
        self.price = 10.16
        self.turn(5)
        s = audit50.read(self.db)
        self.assertEqual(s["today"]["advanced"], 1)
        self.assertEqual(s["today"]["calls"], 11)
        self.assertNotIn("watchLevels", s)
        self.assertTrue(s["pending"])
        self.assertFalse(s["book"]["trades"])
        self.assertEqual(len(self.actions), 2)
        self.assertLess(stamp(self.now), original["decisionDue"])
        signal = self.actions[1]["priceTrigger"]
        self.assertEqual(signal["number"], 10)
        self.assertEqual(signal["matches"][0]["current"], 10.16)
        self.assertEqual(signal["matches"][0]["first"], 10.30)
        self.assertNotIn("放量后", dump(self.actions[1]))
        self.price = 10.14
        self.turn(5)
        s = audit50.read(self.db)
        self.assertEqual(s["book"]["trades"][0]["quote"], 1014)
        self.assertGreater(s["book"]["trades"][0]["time"], signal["matches"][0]["confirmed"])
        for _ in range(5):
            self.turn(45)
        self.assertEqual(len(self.actions), 2)
        triggers = [
            x for x in audit50.journal(self.db, 1, category="trades")["rows"] if x["kind"] == "price"
        ]
        self.assertEqual(len(triggers), 1)
        e = audit50.detail(self.db, dict(id=1, event=triggers[0]["id"]))["item"]
        self.assertEqual(e["nextNumber"], 11)
        self.assertEqual(e["priceTrigger"], signal)
        self.assertEqual(e["levels"]["proof"][LAST]["first"]["source"], "腾讯证券")
        self.assertNotIn("source", dump(signal))
        self.control("end")
        exported = dump(report50.report(self.db, 1))
        self.assertIn("确认 10.16 元", exported)
        self.assertIn("放量后", exported)
        self.assertIn("预留提前复查 1 次", exported)
        self.assertNotIn(SECRET, exported)

    def test_reversal_does_not_spend_or_trade_and_same_second_conflict_cancels(self):
        self.launch()
        self.price = 10.05
        self.turn(5)
        self.assertEqual(len(self.actions), 1)
        self.price = 10.20
        self.turn(45)
        s = audit50.read(self.db)
        self.assertTrue(levels50.requested(s, self.now))
        earlier = datetime.fromisoformat(s["watchLevels"]["items"][0]["at"])
        self.a.db.save_quotes([quote(earlier, LAST, 10)])
        self.a.db.save_quotes([quote(earlier, LAST, 10.04)])
        self.turn(5)
        self.turn(50)
        s = audit50.read(self.db)
        self.assertTrue(s["watchLevels"]["items"][0]["invalid"])
        self.assertFalse(s["pending"])
        self.assertEqual(s["today"]["calls"], 10)
        self.control("pause")
        self.assertNotIn("watchLevels", audit50.read(self.db))

    def test_bad_early_response_keeps_original_due_and_never_replays(self):
        s = self.launch()
        self.fail = True
        self.turn(5)
        self.fail = False
        self.turn(120)
        now = audit50.read(self.db)
        self.assertEqual(s["decisionDue"], now["decisionDue"])
        self.assertFalse(now["pending"])
        self.assertNotIn("watchLevels", now)
        self.assertEqual(len(self.actions), 2)
        self.now = datetime.fromisoformat(s["decisionDue"])
        self.turn(1)
        self.assertEqual(len(self.actions), 3)
        self.assertNotIn("priceTrigger", self.actions[2])

    def test_conflict_found_while_model_answers_revokes_early_decision(self):
        self.launch()
        first = self.now
        self.now += timedelta(seconds=5)
        self.d.auth.limits.starts.clear()
        self.d.poll(self.now)
        self.b.finish(cloud_jobs.TICK)
        self.assertIn(cloud_jobs.CALL, self.b.jobs)
        self.a.db.save_quotes([quote(first, LAST, 10.30)])
        self.a.db.save_quotes([quote(first, LAST, 10.31)])
        self.b.drain()
        s = audit50.read(self.db)
        self.assertFalse(s["pending"])
        self.assertIn("同秒冲突", s["message"])
        self.assertEqual(s["today"]["decisions"], 1)
        self.assertEqual(s["today"]["calls"], 11)
