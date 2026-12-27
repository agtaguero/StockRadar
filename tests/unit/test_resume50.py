"""The closing grace interval can collect prices, never trades or paid requests."""

import unittest
from datetime import timedelta

from radar.ai import audit as audit50
from radar.ai import cloud_jobs
from radar.backtest import five_sessions as session47
from radar.market.snapshots import INDEX
from tests.unit import test_cloud50 as fixture
from tests.unit.test_cloud50 import DAY, LAST, at, quote


class Resuming(unittest.TestCase):
    patch = fixture.Integration.patch
    chat = fixture.Integration.chat
    configure = fixture.Integration.configure
    start = fixture.Integration.start
    turn = fixture.Integration.turn
    control = fixture.Integration.control

    def setUp(self):
        fixture.Integration.setUp(self)
        self.slices = []
        self.skip = ()

    def state(self):
        return audit50.read(self.db)

    def quotes(self, codes, **kw):
        if session47.window(self.now) == "close":
            self.slices.append(set(codes))
            return [quote(self.now, c, price=10.2) for c in codes if c not in self.skip]
        return fixture.Integration.quotes(self, codes)

    def purchase(self):
        self.start()
        self.b.drain()
        for _ in range(17):
            self.turn()
        s = self.state()
        self.assertEqual(len(s["book"]["trades"]), 1)
        self.assertEqual(len(self.b.requests), 10)

    def test_wake_late_only_retries_the_missing_position(self):
        self.purchase()
        self.now = at(hms="16:15:00")
        self.skip = (LAST,)
        self.turn(0)
        self.assertEqual(self.slices, [{INDEX, LAST}])
        self.assertEqual(self.state()["today"]["closes"], [INDEX])
        self.turn(19)
        self.assertEqual(self.slices, [{INDEX, LAST}])
        self.assertFalse(self.state()["daily"])
        self.assertIn("还有 1 项", self.d.page()["caption"])
        self.skip = ()
        self.turn(1)
        self.assertEqual(self.slices, [{INDEX, LAST}, {LAST}])
        self.turn(5)
        s = self.state()
        self.assertEqual(s["daily"][0]["closes"], sorted([LAST, INDEX]))
        self.assertEqual(s["daily"][0]["impact"]["rows"][0]["close"]["price"], 1020)
        self.assertEqual(s["daily"][0]["comparisonIssue"], "")
        self.assertEqual(len(s["book"]["trades"]), 1)
        self.assertEqual(len(self.b.requests), 10)

    def test_close_lingers_until_deadline_then_flags_missing_instead_of_stalling(self):
        self.purchase()
        self.now = at(hms="15:04:40")
        self.skip = (INDEX, LAST)
        self.turn(0)
        self.assertFalse(self.state()["lastClose"])
        self.skip = (INDEX,)
        self.turn(20)
        self.assertIn(LAST, self.state()["today"]["closes"])
        self.turn(22)
        self.turn(22)
        self.assertEqual(self.state()["daily"], [])
        self.turn(1)
        self.assertEqual(self.slices, [{INDEX, LAST}, {INDEX, LAST}, {INDEX}, {INDEX}])
        report = self.state()["daily"][0]
        self.assertIsNone(report["excess"])
        self.assertIn("确认收盘", report["comparisonIssue"])
        self.assertIsNotNone(report["impact"]["net"])
        self.assertEqual(len(self.b.requests), 10)

    def test_old_tick_in_flight_and_pending_order_expire_before_close(self):
        self.start()
        self.b.drain()
        for _ in range(20):
            self.turn()
            if self.state()["pending"]:
                break
        self.assertTrue(self.state()["pending"])
        self.now += timedelta(seconds=8)
        self.d.poll(self.now)
        old = self.b.jobs[cloud_jobs.TICK]
        self.now = at(hms="15:11:00")
        self.turn(0)
        self.assertTrue(old.is_set())
        self.d.receive(cloud_jobs.TICK, "done", [quote(at(hms="09:38:00"), LAST)], old)
        self.turn(5)
        s = self.state()
        self.assertEqual(s["daily"][0]["rejected"], 1)
        self.assertEqual(s["daily"][0]["impact"]["count"], 0)
        self.assertEqual(s["book"]["trades"], [])
        self.assertEqual(len(self.b.requests), 10)

    def test_cross_day_wake_updates_today_only_and_stops_on_day_five(self):
        self.purchase()
        days = self.state()["dates"]
        self.now = at(days[-1], "16:19:00")
        self.turn(0)
        self.assertEqual(self.slices, [{INDEX, LAST}])
        self.turn(5)
        s = self.state()
        self.assertEqual(s["status"], "finished")
        self.assertEqual(len(s["daily"]), 5)
        self.assertIsNone(s["weekly"]["impact"]["net"])
        for d in s["daily"][:4]:
            self.assertFalse(d["closes"])
            self.assertIsNone(d["impact"]["net"])
        self.assertEqual(s["daily"][-1]["closes"], sorted([INDEX, LAST]))
        self.assertTrue(s["daily"][-1]["impact"]["estimate"])
        self.assertEqual(s["book"]["holdings"][LAST]["confirmed"]["day"], days[-1])
        self.assertEqual(s["book"]["holdings"][LAST]["mark"], 1020)
        self.assertFalse(self.d.auth or self.d.tasks or self.b.jobs)
        self.turn(300)
        self.assertEqual(len(self.slices), 1)
        self.assertEqual(len(self.b.requests), 10)

    def test_outside_experiment_does_not_collect_a_new_close(self):
        self.purchase()
        self.now = at("2026-12-21", "15:06:00")
        self.turn(0)
        self.assertEqual(self.state()["status"], "finished")
        self.assertFalse(self.slices)
        self.assertFalse(self.d.auth or self.d.tasks or self.b.jobs)
        self.assertEqual(len(self.b.requests), 10)

    def test_paused_at_wakeup_never_fetches(self):
        self.purchase()
        self.control("pause")
        self.now = at(hms="15:05:12")
        self.turn(0)
        self.assertFalse(self.slices)
        self.assertEqual(self.state()["status"], "paused")
        self.assertEqual(self.state()["daily"][0]["day"], DAY)

    def test_exited_stock_still_receives_one_confirmed_close(self):
        self.purchase()
        self.now = at(hms="15:00:05")
        self.turn(0)
        self.turn(5)
        self.now = at("2026-12-15", "09:31:00")

        # Day 1 closed at 10.2. Use its exact close as the day 2 comparison anchor.
        def day_two(codes, **kw):
            if session47.window(self.now) == "close":
                self.slices.append(set(codes))
            return [quote(self.now, code, 10.3, prev=10.2) for code in codes]

        self.patch(fixture.feeds, "fetch_quotes", day_two)
        for _ in range(17):
            self.turn()
        s = self.state()
        self.assertEqual(s["book"]["holdings"], {})
        self.assertEqual(s["book"]["trades"][-1]["side"], "卖出")
        self.assertFalse(s["sample"]["rows"])
        self.now = at("2026-12-15", "15:00:12")
        self.turn(0)
        self.turn(5)
        self.assertEqual(self.slices, [{LAST, INDEX}, {LAST, INDEX}])
        self.assertLess(self.state()["daily"][1]["impact"]["net"], 0)
        self.assertEqual(len(self.b.requests), 20)

    def test_interrupted_scan_with_tight_daily_budget_skips_today_only(self):
        self.wait = True
        self.malformed = True
        self.start(dict(config=dict(requests=10)))
        self.b.drain()
        for _ in range(16):
            self.turn()
        s = self.state()
        self.assertIn("剩余 9 次", self.d.page()["caption"])
        self.assertIn("不足以完成", s["today"]["modelStop"])
        self.assertTrue(s["scan"]["abandoned"])
        self.assertFalse(self.d.parts or self.d.picks)
        self.assertEqual(s["status"], "running")
        self.assertEqual(s["today"]["callsLeft"], 9)
        self.assertEqual(len(self.b.requests), 1)
        self.now = at(hms="15:02:05")
        self.turn(0)
        self.turn(5)
        self.assertIn(s["today"]["modelStop"], self.state()["daily"][0]["notes"])
        self.now = at("2026-12-15", "09:31:00")
        self.malformed = False
        for _ in range(17):
            self.turn()
        s = self.state()
        self.assertNotIn("modelStop", s["today"])
        self.assertEqual(s["today"]["calls"], 10)
        self.assertEqual(s["today"]["waits"], 1)
        self.assertEqual(len(self.b.requests), 11)

    def test_day_limit_smaller_than_actual_batch_count_still_pauses(self):
        self.start(dict(config=dict(requests=10)))
        self.b.drain()
        s = self.state()
        cloud_jobs.scan_shortfall(self.d, s, self.now, 10)
        self.assertEqual(self.state()["status"], "paused")
        self.assertIn("整日上限", self.state()["message"])
        self.assertFalse(self.d.auth)
        self.assertEqual(len(self.b.requests), 0)
