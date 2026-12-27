"""Foreground pricing, network limits and library boundaries."""

import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from radar.app.market_desk import DETAIL, VIEW
from radar.market import data_center as center17
from radar.market import foreground_refresh as viewport50
from radar.market import quotes as feeds
from radar.market.snapshots import stamp
from tests.unit import test_daily50 as f
from tests.unit.test_daily50 import DATE, P, S, quote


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

    def test_personal_tracking_is_optional_never_sends_notes_or_unpriced_stocks(self):
        extra = "600036"
        self.core.q.update({S: quote(S, 10, t=self.now), P: quote(P, 11, t=self.now)})
        self.core.db.watch(S, "自选", "private")
        self.core.db.watch(P, "黑名单")
        self.core.db.watch(extra, "自选")
        args = dict(personal="star", codes=[S, P, S, extra, "600002"])
        self.assertEqual(self.d.request("watchQuotes50", args), {"watching": 0})
        self.assertFalse(self.tick(31))
        self.set_rate()
        self.assertEqual(self.d.request("watchQuotes50", args), {"watching": 1})
        token = self.b.jobs[VIEW]
        self.d.request("watchQuotes50", args)
        self.assertIs(self.b.jobs[VIEW], token)
        self.now += timedelta(seconds=1)
        with patch.object(feeds, "fetch_quotes", return_value=[quote(S, 10.2, t=self.now)]) as fetch:
            self.finish(VIEW)
        fetch.assert_called_once_with([S], book="", cancel=token)
        self.assertEqual(self.d.personal()["quotes"][S]["price"], 10.2)
        self.assertEqual(self.core.q[S]["price"], 10)
        self.assertNotIn(extra, self.core.q)
        self.assertTrue(self.tick(5))
        token = self.b.jobs[VIEW]
        self.set_rate(0)
        self.assertTrue(token.is_set())
        self.assertFalse(self.tick(35))
        self.assertFalse(self.d.focussed)

    def test_personal_prices_recheck_membership_at_send_and_receipt(self):
        self.core.q.update({c: quote(c, 10, t=self.now) for c in [S, P]})
        self.core.db.watch(S, "自选")
        self.core.db.position(S, 9.3, 100)
        self.core.db.position(P, 9.7, 200)
        self.set_rate(10)
        self.d.request("watchQuotes50", dict(personal="star", codes=[S, P]))
        self.assertEqual(self.d.visible(), ([S], ""))
        token = self.b.jobs[VIEW]
        self.d.request("watchQuotes50", dict(personal="wallet", codes=[S, P]))
        self.assertTrue(token.is_set())
        self.assertEqual(self.d.visible(), ([S, P], ""))
        self.core.db.watch(P, "黑名单")
        self.assertTrue(self.tick(5))
        with patch.object(
            feeds, "fetch_quotes", return_value=[quote(S, t=self.now), quote(P, t=self.now)]
        ) as fetch:
            self.finish(VIEW)
        self.assertEqual(fetch.call_args.args, ([S],))
        self.assertNotIn(P, self.d.prices)
        self.assertFalse(self.tick(5))
        self.assertTrue(self.tick(5))
        self.core.db.watch(S, "黑名单")
        self.d.receive(VIEW, "done", [quote(S, 11, t=self.now)], self.b.jobs[VIEW])
        self.assertNotEqual(self.d.prices[S]["price"], 11)
        self.assertFalse(self.tick(10))
        self.assertFalse(self.d.visible()[0])
        self.core.db.watch(S, "自选")
        self.assertTrue(self.tick(10))
        self.core.db.position(S, 0, 0)
        self.assertFalse(self.tick(5))

    def test_personal_list_rejects_mixed_requests_and_obeys_auto_preference(self):
        for extra in [
            dict(personal=4),
            dict(personal="other"),
            dict(personal="star", detail=True),
            dict(personal="wallet", ranking=True),
            dict(personal="wallet", funds=True),
            dict(personal="star", codes=[P] * 31),
        ]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.d.request("watchQuotes50", {"codes": [P], **extra})
        self.set_rate(5)
        self.core.q[P] = quote(P, t=self.now)
        self.core.db.watch(P, "自选")
        self.core.config["auto"] = False
        args = dict(personal="star", codes=[P])
        self.d.request("watchQuotes50", args)
        self.assertFalse(self.tick(5))
        self.core.config["auto"] = True
        self.d.request("watchQuotes50", args)
        self.assertIn(VIEW, self.b.jobs)
        self.core.config["auto"] = False
        self.assertFalse(self.tick(5))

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
        self.now = datetime.fromisoformat("2028-01-04 10:00:00")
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


class OnOpen(unittest.TestCase):
    launch = f.App.launch
    finish = f.App.finish

    def setUp(self):
        f.App.setUp(self)
        self.d.cfg["enabled"] = False
        self.core.config["auto"] = False
        self.clock = 50.0
        self.enterContext(patch.object(viewport50, "monotonic", side_effect=lambda: self.clock))
        self.b.window = SimpleNamespace(
            guard=SimpleNamespace(locked=False),
            isVisible=lambda: True,
            isMinimized=lambda: False,
        )

    def select(self, code=S, column="trend"):
        self.d.request("watchQuotes50", dict(codes=[code], detail=True, column=column))

    def enable(self, value=True):
        return self.d.request("autoProfile50", dict(enabled=value))["autoProfile"]

    def wake(self, seconds=0.7, code=S, column="trend"):
        self.clock += seconds
        self.d.request("readVisible50", dict(code=code, column=column))
        return DETAIL in self.b.jobs

    def test_disabled_and_only_the_active_view_can_trigger(self):
        self.select()
        self.assertFalse(self.wake())
        self.assertFalse(self.d.badge()["autoProfile"])
        for bad in ("yes", 1, [], None, {}):
            with self.assertRaises(ValueError):
                self.enable(bad)
        for bad in ("all", "quick", 1, [], None, {}):
            with self.assertRaises(ValueError):
                self.select(S, bad)
        with self.assertRaises(ValueError):
            self.d.request("watchQuotes50", dict(codes=[S, P], column="trend"))
        self.assertTrue(self.enable())
        self.assertFalse(self.wake(0.4))
        self.select(P, "report")
        self.assertFalse(self.wake())
        self.assertTrue(self.wake(code=P, column="report"))
        self.assertEqual(self.d.wanted, ("finance",))
        token = self.b.jobs[DETAIL]
        self.d.detach()
        self.assertTrue(token.is_set())
        self.d.attach()
        self.assertTrue(self.d.badge()["autoProfile"])
        self.assertFalse(self.wake(code=P, column="report"))
        self.assertFalse(self.enable(False))

    def test_automatic_cancels_while_manual_updates_continue(self):
        self.enable()
        self.select()
        self.assertTrue(self.wake())
        old = self.b.jobs[DETAIL]
        self.assertEqual(self.d.wanted, ("quote", "bars"))
        self.select(S, "news")
        self.assertTrue(old.is_set())
        self.d.receive(DETAIL, "section", ("quote", quote(), ""), old)
        self.assertNotIn(S, self.core.q)
        self.assertFalse(self.wake(column="news"))
        self.assertTrue(self.wake(3, column="news"))
        self.assertEqual(self.d.wanted, ("company", "news"))
        token = self.b.jobs[DETAIL]
        self.d.request("updateProfile50", dict(code=S, group="quick"))
        self.assertTrue(token.is_set())
        manual = self.b.jobs[DETAIL]
        self.select(P)
        self.d.poll(self.now)
        self.enable(False)
        self.assertFalse(manual.is_set())
        with patch.object(feeds, "fetch_quotes", return_value=[quote()]):
            self.finish(DETAIL)
        self.assertIn(S, self.core.q)
        self.assertFalse(self.wake(6, P))

    def test_switching_off_minimizing_locking_and_leaving_end_automatic_work(self):
        self.enable()
        self.select()
        self.wake()
        old = self.b.jobs[DETAIL]
        self.b.window.guard.locked = True
        self.d.receive(DETAIL, "section", ("quote", quote(), ""), old)
        self.assertTrue(old.is_set())
        self.assertNotIn(S, self.core.q)
        self.select(P)
        self.assertFalse(self.wake(4, P))
        self.b.window.guard.locked = False
        self.d.poll(self.now)
        token = self.b.jobs[DETAIL]
        self.b.window.isMinimized = lambda: True
        self.d.poll(self.now)
        self.assertTrue(token.is_set())
        self.b.window.isMinimized = lambda: False
        self.select()
        self.assertTrue(self.wake(4))
        token = self.b.jobs[DETAIL]
        self.d.request("watchQuotes50", dict(codes=[]))
        self.assertTrue(token.is_set())
        self.select()
        self.assertTrue(self.wake(4))
        token = self.b.jobs[DETAIL]
        self.enable(False)
        self.assertTrue(token.is_set())
        self.enable()
        self.assertTrue(self.wake(4))
        self.d.request("stopWork50", dict(name=DETAIL))
        self.select()
        self.assertFalse(self.wake(5))

    def test_complete_data_reuses_daily_bars_and_repeated_visits_are_quiet(self):
        self.core.db.save_bars(S, f.series(n=120))
        self.enable()
        self.select()
        self.assertTrue(self.wake())
        self.assertEqual(self.d.wanted, ("quote",))
        with patch.object(feeds, "fetch_quotes", return_value=[quote()]):
            self.finish(DETAIL)
        self.select(P)
        self.select()
        self.assertFalse(self.wake(4))
        self.assertFalse(self.wake(40))
        self.select(P)
        self.select()
        self.assertTrue(self.wake(1))
        self.assertEqual(self.d.wanted, ("quote",))

    def test_throttling_also_applies_across_companies_and_columns(self):
        self.enable()
        self.select(S, "press")
        self.assertTrue(self.wake(column="press"))
        self.assertEqual(self.d.wanted, ("press",))
        token = self.b.jobs[DETAIL]
        self.d.receive(DETAIL, "section", ("press", None, "HTTP 429"), token)
        self.d.receive(DETAIL, "done", S, token)
        self.select(P, "funds")
        self.assertFalse(self.wake(59, P, "funds"))
        self.assertTrue(self.wake(1, P, "funds"))
        self.assertEqual(self.d.wanted, ("stock", "margin", "dragon"))

    def test_stream_in_flight_keeps_priority_over_automatic_book(self):
        self.enable()
        self.core.config["auto"] = True
        self.now = datetime.fromisoformat(DATE + " 10:00:00")
        self.d.request("visibleRate50", dict(seconds=5))
        self.select()
        existing = self.b.jobs[VIEW]
        self.assertTrue(self.wake())
        self.assertEqual(self.d.wanted, ("bars",))
        self.assertFalse(existing.is_set())
