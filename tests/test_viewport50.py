"""Foreground pricing, network limits and library boundaries."""

import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import test_daily50 as f
from test_daily50 import DATE, P, S, quote

from radar import center17, feeds, viewport50
from radar.market50 import stamp
from radar.work50 import DETAIL, VIEW


class Focused(unittest.TestCase):
    launch = f.App.launch
    finish = f.App.finish

    def setUp(self):
        f.App.setUp(self)
        self.d.cfg["enabled"] = False
        self.now = datetime.fromisoformat(DATE + " 10:00:00")
        self.b.window = SimpleNamespace(
            guard=SimpleNamespace(locked=False),
            isVisible=lambda: True,
            isMinimized=lambda: False,
        )

    def set_rate(self, seconds=5):
        return self.d.request("visibleRate50", dict(seconds=seconds))["viewport"]

    def view(self, c=S):
        self.d.request("watchQuotes50", dict(codes=[c] if c else [], detail=bool(c)))

    def tick(self, seconds):
        self.now += timedelta(seconds=seconds)
        self.d.poll(self.now)
        return VIEW in self.b.jobs

    def result(self, c=S):
        self.d.receive(VIEW, "done", [quote(c, t=self.now)], self.b.jobs[VIEW])

    def test_setting_is_local_to_live_library_and_does_not_change_other_intervals(self):
        self.assertEqual(self.d.badge()["viewport"]["seconds"], 0)
        self.assertEqual(self.set_rate(10)["seconds"], 10)
        self.assertEqual(self.core.config["interval"], 30)
        for n in (True, 1, 30, 5.0, "5", None, {}, []):
            with self.assertRaises(ValueError):
                self.set_rate(n)
        self.d.detach()
        self.d.attach()
        self.assertEqual(self.d.rate.seconds, 10)
        self.assertFalse(self.b.jobs)
        self.set_rate(0)
        self.assertEqual(center17.read(self.db, viewport50.KEY, None), 0)

    def test_fast_enter_cancel_stale_and_enforce_all_page_floor(self):
        self.set_rate()
        self.view()
        token = self.b.jobs[VIEW]
        self.assertTrue(self.tick(15))
        self.assertIs(self.b.jobs[VIEW], token)
        self.view(P)
        self.assertTrue(token.is_set())
        still = self.b.jobs[VIEW]
        self.view(S)
        self.assertTrue(still.is_set())
        self.d.receive(VIEW, "done", [quote(P, t=self.now)], still)
        self.assertFalse(self.d.prices)
        self.assertFalse(self.tick(4))
        self.assertTrue(self.tick(0.98))
        current = self.b.jobs[VIEW]
        with patch.object(feeds, "fetch_quotes", return_value=[quote(t=self.now)]) as http:
            self.finish(VIEW)
        http.assert_called_once_with([S], book=S, cancel=current)
        self.assertFalse(self.tick(4))
        self.assertTrue(self.tick(1))
        self.result()
        self.set_rate(10)
        self.assertFalse(self.tick(5))
        self.assertTrue(self.tick(5))
        self.view("")
        self.assertFalse(self.tick(10))

    def test_errors_and_empty_response_back_off_even_during_switches(self):
        self.set_rate()
        self.view()
        self.d.receive(VIEW, "error", "HTTP 429", self.b.jobs[VIEW])
        self.assertEqual(self.d.badge()["viewport"]["retry"], stamp(self.now + timedelta(seconds=60)))
        self.view(P)
        self.assertFalse(self.tick(55))
        self.assertTrue(self.tick(5))
        self.d.receive(VIEW, "done", [], self.b.jobs[VIEW])
        self.assertFalse(self.tick(25))
        self.view(P)
        self.assertTrue(self.tick(5))
        self.result(P)
        self.assertFalse(self.d.badge()["viewport"]["retry"])
        self.assertTrue(self.tick(5))
        self.now += timedelta(seconds=76)
        self.d.viewport -= 76  # Heartbeat expiry uses a separate monotonic clock.
        self.result(P)
        self.assertEqual(self.d.prices[P]["time"], stamp(self.now - timedelta(seconds=81)))
        self.assertFalse(self.tick(10))

    def test_no_default_fast_lane_or_power_to_enable_automatic_updates(self):
        self.view()
        self.assertNotIn(VIEW, self.b.jobs)
        self.assertTrue(self.tick(5))
        self.result()
        self.assertFalse(self.tick(15))
        self.assertTrue(self.tick(15))
        self.core.config["auto"] = False
        self.assertFalse(self.tick(5))
        self.set_rate()
        self.view(P)
        self.assertFalse(self.tick(5))
        self.core.config["auto"] = True
        self.assertTrue(self.tick(5))
        self.b.window.guard.locked = True
        self.result(P)
        self.assertNotIn(P, self.d.prices)
        self.assertFalse(self.tick(5))
        self.b.window.guard.locked = False
        self.b.window.isMinimized = lambda: True
        self.assertFalse(self.tick(5))
        self.b.window.isMinimized = lambda: False
        self.b.window.isVisible = lambda: False
        self.assertFalse(self.tick(5))
        self.b.window.isVisible = lambda: True
        self.b.sensitive = True
        self.assertFalse(self.tick(5))
        self.b.sensitive = False
        self.assertTrue(self.tick(5))

    def test_off_session_and_disabled_permissions_are_respected(self):
        self.set_rate()
        for clock in ("08:30:00", "09:25:00", "11:31:00", "12:59:59", "15:00:00", "16:31:00"):
            self.now = datetime.fromisoformat(DATE + " " + clock)
            self.view()
            self.assertFalse(self.tick(0), clock)
        self.now = datetime.fromisoformat("2026-12-19 10:00:00")
        self.view()
        self.assertFalse(self.tick(5))
        self.now = datetime.fromisoformat("2027-01-04 10:00:00")
        self.view()
        self.assertFalse(self.tick(5))

    def test_order_book_updates_have_precedence(self):
        self.set_rate()
        self.view()
        previous = self.b.jobs[VIEW]
        self.d.request("updateProfile50", dict(code=S, quick=True))
        self.assertTrue(previous.is_set())
        self.assertFalse(self.tick(6))
        token = self.b.jobs[DETAIL]
        self.d.receive(DETAIL, "section", ("quote", quote(t=self.now), ""), token)
        self.assertFalse(self.tick(2))
        self.assertTrue(self.tick(3))
