"""Opt-in full-market rankings, bounded retries and unchanged priorities for manual/AI jobs."""

import time
import unittest
from datetime import datetime, timedelta
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from radar.app import workspace_jobs
from radar.base import timing
from radar.market import data_center as center17
from radar.market import rankings as board50
from radar.market import snapshots as market50
from radar.market.rankings import JOB
from tests.unit import test_daily50 as f
from tests.unit.test_cloud50 import SYMBOLS, directory, frame

START = datetime.fromisoformat("2026-12-14 09:31:00")


class Ranking(unittest.TestCase):
    launch = f.App.launch
    finish = f.App.finish

    def setUp(self):
        f.App.setUp(self)
        self.now = START
        self.d.cfg["enabled"] = False
        self.core.config["auto"] = True
        self.b.window = SimpleNamespace(
            guard=SimpleNamespace(locked=False), isVisible=lambda: True, isMinimized=lambda: False
        )
        self.mocks = {}
        for name, fn in (
            ("discover", lambda *_: directory(self.now)),
            ("fetch", lambda *_: frame(self.now)),
        ):
            handle = patch.object(market50, name, side_effect=fn)
            self.mocks[name] = handle.start()
            self.addCleanup(handle.stop)

    def select(self, n=5):
        return self.d.request("rankingRate50", dict(minutes=n))["ranking"]

    def show(self, visible=True):
        self.d.request("watchQuotes50", dict(codes=[], ranking=visible))

    def tick(self, t=None):
        self.now = t or self.now
        self.d.poll(self.now)
        return JOB in self.b.jobs

    def test_off_by_default_precise_minutes_and_focus(self):
        self.assertEqual(self.d.badge()["ranking"], dict(minutes=0))
        self.show()
        self.assertFalse(self.tick())
        for n in (True, False, "5", 1, 2, 60, 5.0, None):
            with self.assertRaises(ValueError):
                self.select(n)
        for x in (dict(ranking=1), dict(ranking=True, codes=["000001"], detail=True)):
            with self.assertRaises(ValueError):
                self.d.request("watchQuotes50", x)
        self.show(False)
        self.select()
        self.assertFalse(self.tick())
        self.show()
        self.assertTrue(self.tick())
        token = self.b.jobs[JOB]
        self.assertTrue(self.tick())
        self.assertIs(self.b.jobs[JOB], token)
        self.show(False)
        self.assertTrue(token.is_set())
        self.assertFalse(self.tick())
        self.show()
        self.assertFalse(self.tick(START + timedelta(seconds=299)))
        self.assertTrue(self.tick(START + timedelta(seconds=300)))
        token = self.b.jobs[JOB]
        self.d.request("stopWork50", dict(name=JOB))
        self.assertTrue(token.is_set())
        self.assertEqual(self.d.badge()["ranking"], dict(minutes=0))
        self.assertFalse(self.tick(START + timedelta(minutes=30)))
        self.mocks["discover"].assert_not_called()

    def test_live_only_opening_grace_and_session_boundaries(self):
        self.select(10)
        self.show()
        for hms in ("09:29:59", "09:30:59", "11:28:00", "11:40:00", "13:00:59", "14:58:00", "15:06:00"):
            self.assertFalse(self.tick(datetime.fromisoformat("2026-12-14 " + hms)), hms)
        self.assertFalse(self.tick(START - timedelta(days=1)))
        self.assertFalse(self.tick(START.replace(year=2099)))
        for hms, stop in (("11:27:58", "11:30:00"), ("13:01:00", "15:00:00")):
            self.assertTrue(self.tick(datetime.fromisoformat("2026-12-14 " + hms)))
            token = self.b.jobs[JOB]
            self.assertFalse(self.tick(datetime.fromisoformat("2026-12-14 " + stop)))
            self.assertTrue(token.is_set())

    def test_lease_invisibility_lock_and_auto_off_reject_even_a_completed_packet(self):
        for i, modify in enumerate(("expired", "hidden", "minimized", "locked", "auto", "sensitive")):
            self.show()
            self.assertEqual(self.select()["minutes"], 5)
            self.b.sensitive = False
            self.b.window.guard.locked = False
            self.b.window.isMinimized = lambda: False
            self.b.window.isVisible = lambda: True
            self.core.config["auto"] = True
            self.assertTrue(self.tick(START + timedelta(minutes=6 * i)))
            token = self.b.jobs[JOB]
            if modify == "expired":
                self.d.viewport = time.monotonic() - 80
            elif modify == "hidden":
                self.b.window.isVisible = lambda: False
            elif modify == "minimized":
                self.b.window.isMinimized = lambda: True
            elif modify == "locked":
                self.b.window.guard.locked = True
            elif modify == "auto":
                self.core.config["auto"] = False
            else:
                self.b.sensitive = True
            self.d.receive(JOB, "done", object(), token)
            self.assertTrue(token.is_set(), modify)
            self.assertFalse(self.tick(), modify)
            self.d.receive(JOB, "error", "late", token)
            self.assertFalse(self.d.frame or self.d.issues)
        self.d.detach()
        self.core.switch("demo")
        with self.assertRaises(ValueError):
            self.select()

    def test_discard_small_or_late_frame_keep_manual_and_cloud_first(self):
        self.select()
        self.show()
        for key in board50.RIVALS:
            self.b.jobs[key] = Event()
            self.assertFalse(self.tick(), key)
            self.b.jobs.pop(key)
        self.assertTrue(self.tick())
        token = self.b.jobs[JOB]
        self.d.request("updateMarket50", dict(review=False))
        self.assertTrue(token.is_set())
        self.assertIn(workspace_jobs.WIDE, self.b.jobs)
        self.show(False)
        self.select(0)
        self.assertIn(workspace_jobs.WIDE, self.b.jobs)
        self.d.receive(JOB, "done", object(), token)
        self.d.request("stopWork50", dict(name=workspace_jobs.WIDE))
        self.select()
        self.show()
        self.assertTrue(self.tick(START + timedelta(minutes=6)))
        token = self.b.jobs[JOB]
        self.b.jobs["cloudMarket50"] = Event()
        self.d.receive(JOB, "progress", "waiting", token)
        self.assertTrue(token.is_set())
        self.assertNotIn(JOB, self.b.jobs)
        self.b.jobs.pop("cloudMarket50")
        self.assertTrue(self.tick(START + timedelta(minutes=12)))
        response = self.pending[JOB](self.b.jobs[JOB], lambda *_: None)
        self.now += timedelta(seconds=121)
        self.d.receive(JOB, "done", response, self.b.jobs[JOB])
        self.assertIn("失效", self.d.issues[JOB])
        self.assertFalse(self.d.frame)

    def test_persisted_floor_backoff_rate_limit_and_pause(self):
        self.show()
        self.select()

        def fail(reason):
            self.assertTrue(self.tick())
            self.d.receive(JOB, "error", reason, self.b.jobs[JOB])
            return self.d.badge()["ranking"]

        self.assertEqual(fail("HTTP 429")["retry"], "2026-12-14 10:01:00")
        self.select(0)
        self.select(5)
        self.assertFalse(self.tick(START + timedelta(minutes=6)))
        self.d.detach()
        self.d.attach()
        self.d.cfg["enabled"] = False
        self.show()
        self.assertFalse(self.tick(START + timedelta(minutes=29)))
        self.now = START + timedelta(minutes=30)
        self.assertEqual(fail("timeout")["retry"], "2026-12-14 10:21:00")
        self.now = START + timedelta(minutes=50)
        self.assertTrue(fail("timeout")["stopped"])
        self.assertFalse(self.tick(START + timedelta(minutes=100)))
        self.assertTrue(self.tick(START.replace(hour=13, minute=2)))
        self.assertFalse(self.d.badge()["ranking"]["stopped"])
        self.assertFalse(self.d.issues)

    def test_verified_full_frame_visible_cached_and_reused(self):
        self.show()
        self.select(10)
        self.assertTrue(self.tick())
        self.finish(JOB)
        self.assertEqual(self.d.summary["count"], len(SYMBOLS))
        self.assertEqual(self.d.badge()["ranking"]["next"], "2026-12-14 09:41:00")
        self.assertEqual(market50.stored(self.db, "directory")["day"], str(START.date()))
        self.assertEqual(market50.stored(self.db, "snapshot")["observed"], str(START))
        self.assertFalse(market50.stored(self.db, "closing"))
        self.assertTrue(any(p.get("workChanged50") == "wide50" for p in self.packets))
        self.assertFalse(self.tick(START + timedelta(minutes=9)))
        self.d.frame["observed"] = "2026-12-14 09:39:00"
        self.assertFalse(self.tick(START + timedelta(minutes=11)))
        self.assertTrue(self.tick(START + timedelta(minutes=18)))

    def test_preopen_retrieval_of_previous_close_never_delays_live_session(self):
        self.select(15)
        self.show()
        for phase, day in ((timing.PREVIOUS, "2026-12-11"), (timing.CLOSED, "2026-12-14")):
            self.d.frame = dict(observed="2026-12-14 09:28:00", phase=phase, date=day)
            self.assertIsNone(self.d.board.eligible_at(START))
        self.assertTrue(self.tick())

    def test_worker_declines_wrong_date_incomplete_and_small_snapshots(self):
        self.show()
        self.select(5)
        self.assertTrue(self.tick())
        for bad in (dict(complete=False), dict(day="2026-12-11"), dict(names={"000001": "测试"})):
            self.mocks["discover"].side_effect = None
            self.mocks["discover"].return_value = dict(directory(self.now), **bad)
            with self.assertRaisesRegex(ValueError, "名录"):
                self.pending[JOB](self.b.jobs[JOB], lambda *_: None)
        self.mocks["fetch"].assert_not_called()
        self.mocks["discover"].return_value = directory(self.now)
        self.mocks["fetch"].side_effect = None
        self.mocks["fetch"].return_value = dict(frame(self.now), quotes={})
        with self.assertRaisesRegex(ValueError, "八成"):
            self.pending[JOB](self.b.jobs[JOB], lambda *_: None)
        self.assertFalse(self.d.frame)

    def test_malformed_settings_never_enable_background_network(self):
        for value in (
            True,
            {},
            dict(minutes="5"),
            dict(minutes=15.0, last=12, failures=1),
            dict(minutes=1),
        ):
            center17.write(self.db, board50.KEY, value)
            self.d.board.load()
            self.assertEqual(self.d.board.minutes, 0)
        self.assertEqual(timing.phase(START), timing.LIVE)
