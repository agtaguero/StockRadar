"""Balanced whole-market batches, explicit thresholds and autonomous abstention."""

import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from radar.ai import audit, cloud_policy, decision_inputs, decision_protocol
from radar.market import snapshots
from radar.market.snapshots import dump, stamp
from tests.unit import test_cloud50 as fixture
from tests.unit.test_cloud50 import DAY, FIRST, LAST, SYMBOLS, at, frame, quote


class Distribution(unittest.TestCase):
    def test_mix_never_ranks_or_drops_any_board_and_rotates_across_dates(self):
        t = at()
        universe = [
            *(f"{i:06}" for i in range(1, 1680)),
            *(str(i) for i in range(300000, 301150)),
            *(str(i) for i in range(600000, 601456)),
            *(str(i) for i in range(688000, 688923)),
        ]
        rows = [decision_inputs.fact(quote(t, c)) for c in universe]

        def codes(parts):
            return [[r[0] for r in g] for g in parts]

        for cap in (200, 500, 600, 800):
            groups = decision_inputs.chunks(rows, cap)
            self.assertEqual(sorted(r[0] for g in groups for r in g), sorted(universe))
            self.assertEqual(groups, decision_inputs.chunks(list(reversed(rows)), cap))
            self.assertEqual(
                codes(groups), codes(decision_inputs.chunks([dict(r, pct=7) for r in rows], cap))
            )
            next_session = [dict(r, at="2026-12-15 09:30:40") for r in rows]
            self.assertNotEqual(codes(groups), codes(decision_inputs.chunks(next_session, cap)))
            stats = decision_inputs.distribution(groups)
            self.assertEqual(len(stats["boards"]), 4)
            for population in (stats["sizes"], *stats["boards"].values()):
                self.assertLessEqual(max(population) - min(population), 1)
                self.assertGreater(min(population), 0)
            for part in groups:
                self.assertLessEqual(len(part), cap)
                self.assertLessEqual(len(dump(part)), 62001)

    def test_largest_packets_still_fit_message_cap(self):
        rows = [
            dict(
                decision_inputs.fact(quote(at(), c, name="样本" * 10)),
                peHint=-165434563221.37,
                pbHint=324234252.12322,
                turnoverPct=45.941333,
            )
            for c in SYMBOLS
        ]
        chunks = decision_inputs.chunks(rows, 800)
        self.assertGreater(len(chunks), (len(rows) + 799) // 800)
        for i, part in enumerate(chunks):
            msg = decision_inputs.scout_message(dict(day=DAY, index=i, parts=len(chunks)), part)
            self.assertLessEqual(len(dump(dict(msg, emptyReview=True))), 65536)
        self.assertEqual(sum(map(len, chunks)), len(SYMBOLS))
        self.assertFalse(decision_inputs.chunks([], 200))

    def test_revisit_is_scoped_to_an_explicit_request(self):
        base = dict(day=DAY, parts=1, index=0)
        msg = decision_inputs.scout_message(
            base, decision_inputs.chunks([decision_inputs.fact(quote(at(), FIRST))], 200)[0]
        )
        approved = dict(msg, emptyReview=True)
        answer = dict(view="等待更广泛的成交确认", picks=[])
        for bad in (True, None, "10", 1, -35, 61, 2.5):
            with self.assertRaises(ValueError):
                decision_protocol.parse(dump(dict(answer, revisit=bad)), "scout", approved)
        for minutes in (0, 2, 15, 60):
            raw = dump(dict(answer, revisit=minutes))
            self.assertEqual(decision_protocol.parse(raw, "scout", approved)["revisit"], minutes)
            with self.assertRaises(ValueError):
                decision_protocol.parse(raw, "scout", msg)
        with self.assertRaises(ValueError):
            decision_protocol.parse(dump(answer), "scout", approved)
        for bad in (True, -1, 2, "1", None):
            with self.assertRaises(ValueError):
                decision_inputs.configuration(dict(strictCoverage=bad))


class Universe(unittest.TestCase):
    setUp = fixture.Integration.setUp
    patch = fixture.Integration.patch
    quotes = fixture.Integration.quotes
    configure = fixture.Integration.configure
    start = fixture.Integration.start
    turn = fixture.Integration.turn
    control = fixture.Integration.control
    minutes = 10

    def chat(self, address, key, payload, cancel):
        res = fixture.Integration.chat(self, address, key, payload, cancel)
        msg = self.b.requests[-1]
        schema = payload["response_format"]["json_schema"]["schema"]
        self.assertEqual(bool(msg.get("emptyReview")), "revisit" in schema["required"])
        if msg.get("emptyReview"):
            self.assertEqual(msg["part"], msg["parts"])
            self.assertNotIn("positions", msg)
            self.assertNotIn("account", msg)
            self.assertNotIn("picks", msg)
            content = res["choices"][0]["message"]
            content["content"] = dump(dict(json.loads(content["content"]), revisit=self.minutes))
        return res

    def simulate(self, cfg, steps=16):
        self.start(dict(config=cfg))
        self.b.drain()
        for _ in range(steps):
            self.turn()
        return audit.read(self.db)

    def test_watch_universe_shortfall_and_recover_only_on_real_new_quotes(self):
        def partial(*args):
            f = frame(self.now)
            for c in SYMBOLS[:180]:
                f["quotes"].pop(c)
            for c in SYMBOLS[180:211]:
                f["quotes"][c]["name"] = "*ST示例"
            return f

        with patch.object(snapshots, "fetch", side_effect=partial) as source:
            s = self.simulate(dict(strictCoverage=1))
            self.assertTrue(s["scan"]["shortfall"])
            self.assertEqual(s["scan"]["valid"], 4999)
            self.assertEqual(s["scan"]["missing"], 180)
            self.assertEqual(sum(s["scan"]["excluded"].values()), 31)
            self.assertIn("4,999", self.d.page()["caption"])
            self.assertEqual(s["scan"]["attempts"], 0)
            self.assertFalse(self.b.requests)
            self.assertEqual(s["today"]["callsLeft"], 36)
            self.assertEqual(source.call_count, 1)
            self.assertTrue(s["index"]["start"])
            self.control("pause")
            resumed = self.start({"id": 1})
            self.assertEqual(resumed["session"]["retry"], s["retry"])
            self.turn()
            self.assertEqual(source.call_count, 1)
        self.now = datetime.fromisoformat(s["retry"])
        for _ in range(17):
            self.turn()
        s = audit.read(self.db)
        self.assertFalse(s["scan"].get("shortfall"))
        self.assertEqual(s["scan"]["seen"], len(SYMBOLS))
        self.assertEqual(s["today"]["decisions"], 1)
        self.assertEqual(s["scan"]["distribution"]["method"], "boards-v1")
        self.assertEqual(s["book"]["trades"][0]["code"], LAST)

    def test_empty_market_model_schedules_a_second_scan_not_a_stock_order(self):
        self.empty = True
        s = self.simulate(dict(scans=2))
        self.assertTrue(s["rescan"])
        self.assertIn("重新扫描", s["message"])
        self.assertEqual(s["today"]["waits"], 1)
        self.assertEqual(s["today"]["calls"], 9)
        self.assertEqual(s["today"]["orders"], 0)
        self.assertEqual(sum("emptyReview" in x for x in self.b.requests), 1)
        self.assertEqual(
            datetime.fromisoformat(s["decisionDue"]),
            datetime.fromisoformat(s["scan"]["completed"]) + timedelta(minutes=10),
        )
        self.control("pause")
        self.start({"id": 1})
        self.turn(30)
        self.assertEqual(len(self.b.requests), 9)
        self.now = datetime.fromisoformat(s["decisionDue"])
        for _ in range(20):
            self.turn()
        s = audit.read(self.db)
        self.assertEqual(s["today"]["scans"], 2)
        self.assertEqual(s["today"]["waits"], 2)
        self.assertEqual(s["today"]["calls"], 18)
        self.assertFalse(s["rescan"])
        self.assertFalse(self.actions)
        self.assertEqual(sum("emptyReview" in x for x in self.b.requests), 1)
        self.turn(3700)
        self.assertEqual(len(self.b.requests), 18)

    def test_shortfall_discloses_breaks_and_cutoff(self):
        for hms, text in [("11:42:03", "13:00"), ("14:10:03", "14:10:03"), ("15:03:00", "只跟踪估值")]:
            self.assertIn(text, cloud_policy.next_check(stamp(at(hms=hms))))

    def test_no_repeat_if_model_declines(self):
        self.empty = True
        self.minutes = 0
        s = self.simulate(dict(scans=3))
        self.assertFalse(s["rescan"])
        self.assertEqual(len(self.b.requests), 9)
        self.turn(3700)
        self.assertEqual(len(self.b.requests), 9)

    def test_revisit_cannot_override_a_real_decision(self):
        s = self.simulate(dict(scans=2))
        self.assertFalse(s["rescan"])
        self.assertEqual(sum("emptyReview" in x for x in self.b.requests), 1)
        self.assertTrue(s["candidates"])
        self.assertEqual(len(self.actions), 1)
        self.assertEqual(s["today"]["orders"], 1)

    def test_no_agreement_if_spending_budget_insufficient(self):
        self.empty = True
        s = self.simulate(dict(scans=2, requests=18))
        self.assertFalse(s["rescan"])
        self.assertFalse(any("emptyReview" in x for x in self.b.requests))
        self.assertEqual(s["today"]["calls"], 9)

    def test_revisit_window_accounts_for_cutoff_and_request_spacing(self):
        self.now = at(hms="14:28:00")
        self.empty = True
        self.minutes = 60
        s = self.simulate(dict(scans=2))
        self.assertFalse(s["rescan"])
        self.assertEqual(sum("emptyReview" in x for x in self.b.requests), 1)
        self.assertIn("无法执行", s["message"])
        self.assertTrue(cloud_policy.room_for_scan(s, self.now, 2))
        self.assertFalse(cloud_policy.room_for_scan(s, at(hms="14:54:00"), 2))
