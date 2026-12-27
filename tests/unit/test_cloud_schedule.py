"""An unchanged simulated account can wait. Authorization and market deadlines cannot."""

import sqlite3
import unittest
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import cloud_schedule
from radar.market.snapshots import stamp
from tests.unit import test_cloud50 as fixture
from tests.unit.test_cloud50 import at


class WakeTime(unittest.TestCase):
    def setUp(self):
        self.t = at()
        self.s = paper50.new({}, {}, self.t)
        self.s["scan"] = {"completed": True}
        self.s["decisionDue"] = stamp(self.t + timedelta(minutes=1))
        self.version = (12, 34, 56)

    def plan(self, **options):
        return cloud_schedule.next_check(
            self.s, self.t, self.version, **({"listed": True, "last_tick": self.t} | options)
        )

    def test_price_and_decision_deadlines(self):
        wake = self.plan()
        self.assertTrue(wake.idle(self.t + timedelta(seconds=44), self.version))
        self.assertFalse(wake.idle(self.t + timedelta(seconds=45), self.version))
        self.assertFalse(wake.idle(self.t - timedelta(seconds=1), self.version))
        self.assertFalse(wake.idle(self.t, (12, 34, 57)))
        self.s["decisionDue"] = stamp(self.t + timedelta(seconds=20))
        self.assertEqual(self.plan().until, self.t + timedelta(seconds=20))
        self.s["config"]["liveFlow"] = True
        self.assertEqual(self.plan().until, self.t + timedelta(seconds=5))
        self.s["serviceWait"] = stamp(self.t + timedelta(seconds=3))
        self.assertEqual(self.plan().until, self.t + timedelta(seconds=3))

    def test_time_sensitive_events_always_read_the_original_book(self):
        self.assertIsNone(self.plan(listed=False))
        self.assertIsNone(self.plan(last_tick=None))
        for field, value in [
            ("pending", [{}]),
            ("watchLevels", {"serial": 1}),
            ("decisionDue", ""),
            ("rescan", True),
            ("scan", {}),
        ]:
            with self.subTest(field=field), patch.dict(self.s, {field: value}):
                self.assertIsNone(self.plan())

    def test_session_change_ends_idle_even_if_next_mark_would_be_later(self):
        self.t = at(hms="11:29:55")
        self.s["decisionDue"] = stamp(at(hms="13:10:00"))
        self.assertFalse(self.plan().idle(at(hms="11:30:00"), self.version))
        self.t = at(hms="12:59:40")
        self.assertFalse(self.plan().idle(at(hms="13:00:00"), self.version))
        self.t = at(hms="15:00:00")
        self.assertIsNone(self.plan())

    def test_local_and_background_commits_and_rollback(self):
        with TemporaryDirectory() as folder:
            db = Path(folder) / "s.db"
            with closing(sqlite3.connect(db)) as first, closing(sqlite3.connect(db)) as second:
                first.execute("CREATE TABLE counter (value)")
                initial = audit50.change_token(first)
                first.execute("INSERT INTO counter VALUES (1)")
                self.assertIsNone(audit50.change_token(first))
                first.rollback()
                second.execute("INSERT INTO counter VALUES (2)")
                second.commit()
                after = audit50.change_token(first)
                self.assertNotEqual(initial[-1], after[-1])
                self.assertNotEqual(after, audit50.change_token(second))
                first.execute("DELETE FROM counter")
                first.commit()
                self.assertNotEqual(after, audit50.change_token(first))


class WaitingSession(unittest.TestCase):
    setUp = fixture.Integration.setUp
    patch = fixture.Integration.patch
    start = fixture.Integration.start
    configure = fixture.Integration.configure
    quotes = fixture.Integration.quotes
    chat = fixture.Integration.chat

    def test_preopen_polls_still_check_authority_without_decoding_the_ledger(self):
        self.now = at(hms="09:08:15")
        self.start()
        self.d.poll(self.now)
        self.assertIsNotNone(self.d.wake)
        with patch.object(audit50, "read", wraps=audit50.read) as read:
            for second in range(1, 31):
                self.d.poll(self.now + timedelta(seconds=second))
            read.assert_not_called()
            self.d.models.request("clearModelKey29", {})
            self.d.poll(self.now + timedelta(seconds=31))
            self.assertGreater(read.call_count, 0)
        self.assertEqual(audit50.read(self.db)["status"], "paused")
        self.assertFalse(self.b.jobs)
        self.assertFalse(self.b.requests)

    def test_poll_reloads_on_write_and_at_the_directory_boundary(self):
        self.now = at(hms="09:09:45")
        self.start()
        self.d.poll(self.now)
        with patch.object(audit50, "read", wraps=audit50.read) as read:
            self.d.poll(at(hms="09:09:46"))
            read.assert_not_called()
            s = audit50.read(self.db)
            audit50.save(self.db, s)
            read.reset_mock()
            self.d.poll(at(hms="09:09:47"))
            self.assertGreater(read.call_count, 0)
            self.assertFalse(self.b.jobs)
        self.now = at(hms="09:10:00")
        self.d.poll(self.now)
        self.b.drain()
        self.assertEqual(self.d.directory["day"], fixture.DAY)
        self.assertFalse(self.b.requests)
        self.d.detach()
        self.assertIsNone(self.d.wake)
