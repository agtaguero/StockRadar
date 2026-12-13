"""Independent process tested with no personal credentials or targets, feeds injected offline."""

import tempfile
import time
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from radar import channels34 as ch
from radar import collector41 as w
from radar import (
    core,
    flowfeeds28,
    refresh30,
    schedule31,
    sentinel34,
)

T = datetime(2026, 12, 11, 17)
D = str(T.date())
C = "600036"
CFG = dict(w.DEFAULT, enabled=True)


class Collect(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.c = core.Core(tmp.name)
        self.c.switch("live")
        self.home = self.c.home
        self.db = self.c.db.connection
        self.addCleanup(self.c.db.close)
        self.cfg = self.home / w.CONFIG
        self.b = SimpleNamespace(core=self.c, send=lambda **kw: None, jobs={})
        self.desk = w.Desk(self.b)

    def prepare(self):
        self.c.db.watch(C, "自选")
        ch.write(self.cfg, CFG)
        self.x = w.Context(self.home)
        self.addCleanup(self.x.db.close)
        return w.prepare(self.x, CFG, D, T)

    def work(self, k, reader, **kwargs):
        return w.work(self.x, CFG, D, k, clock=lambda: T, reader=reader, **kwargs)

    def test_no_invalid_opt_in(self):
        self.assertFalse(w.current(self.home))
        for details in (dict(consent=False), dict(minutes=1), dict(scope="other"), dict(time="09:59")):
            args = CFG | dict(consent=True) | details
            with self.assertRaises(ValueError):
                self.desk.request("saveCollector41", args)
        self.assertFalse(w.current(self.home))
        ch.write(self.cfg, dict(CFG, time="invalid"))
        self.assertFalse(w.current(self.home))

    def test_weekend_manual(self):
        self.assertEqual(w.target(CFG, T), D)
        self.assertFalse(w.target(CFG, T.replace(hour=14)))
        sat = T + timedelta(days=1)
        self.assertFalse(w.target(CFG, sat))
        self.assertEqual(w.target(dict(CFG, manual=D, requested=str(sat.date())), sat), D)
        self.assertFalse(w.target(dict(CFG, manual=D, requested=D), sat))

    def test_schedule_exclusive(self):
        schedule31.save(self.db, dict(schedule31.DEFAULT, enabled=True))
        with self.assertRaisesRegex(ValueError, "自动维护"):
            self.desk.request("saveCollector41", dict(CFG, consent=True))
        schedule31.save(self.db, schedule31.DEFAULT)
        with patch.object(sentinel34, "start"):
            self.desk.request("saveCollector41", dict(CFG, consent=True))
        with self.assertRaisesRegex(ValueError, "后台积累"):
            refresh30.Desk(self.b).request("saveSchedule31", dict(schedule31.DEFAULT, enabled=True))
        self.desk.detach(switch=True)
        self.assertFalse(w.current(self.home))
        with patch.object(sentinel34, "start"):
            self.desk.attach()
        self.assertTrue(w.current(self.home))
        self.desk.detach()
        self.assertTrue(w.current(self.home))
        self.desk.request("pauseCollector41", {})
        self.assertFalse(w.current(self.home))

    def test_resume_after_interruption(self):
        scope = self.prepare()
        item = w.next_item(self.db, D, CFG, scope, T)
        self.assertEqual(item, (C, "quote", 0))
        self.assertTrue(self.work(item, lambda *a: [], writer=lambda *a: ("ok", "已保存")))
        restart = w.Context(self.home)
        self.addCleanup(restart.db.close)
        new = w.prepare(restart, CFG, D, T)
        self.assertEqual(w.next_item(self.db, D, CFG, new, T), (C, "bars", 0))
        self.assertEqual(self.db.execute("SELECT count(*) FROM collect41").fetchone()[0], 5)
        self.assertEqual(self.db.execute("SELECT count(*) FROM pool32").fetchone()[0], 1)

    def test_failure_backoff_limit_and_private_logs(self):
        scope = self.prepare()
        with self.db:
            self.db.execute("DELETE FROM collect41 WHERE kind<>'quote'")

        def offline(*a):
            raise OSError("private-profile-token")

        for i, delay in enumerate((15, 45, 0)):
            item = w.next_item(self.db, D, CFG, scope, T + timedelta(minutes=60))
            self.assertEqual(item[2], i)
            self.assertTrue(self.work(item, offline))
            self.assertIsNone(
                w.next_item(self.db, D, CFG, scope, T + timedelta(minutes=max(0, delay - 1)))
            )
        self.assertIsNone(w.next_item(self.db, D, CFG, scope, T + timedelta(hours=2)))
        self.assertNotIn("private-profile-token", str(w.snapshot(self.c, {})))

    def test_ignore_inflight_after_pause_or_removal(self):
        scope = self.prepare()
        item = w.next_item(self.db, D, CFG, scope, T)

        def pause(*a):
            ch.write(self.cfg, w.DEFAULT)

        def remove(*a):
            self.c.db.watch(C, "黑名单")

        self.assertFalse(self.work(item, pause))
        ch.write(self.cfg, CFG)
        self.assertFalse(self.work(item, remove))
        self.assertIsNone(w.next_item(self.db, D, CFG, scope, T))
        self.assertEqual(self.db.execute("SELECT sum(tries) FROM collect41").fetchone()[0], 0)

    def test_actual_write_path(self):
        self.prepare()
        stock = flowfeeds28.record("stock", C, "临时证券", D, [1, 0, 0], "临时来源")
        bar = dict(date=D, close=9.8, open=10, high=10.2, low=9.8, volume=10000, amount=100000)
        quote = dict(
            code=C, name="临时证券", price=9.8, prev=10, time=D + " 15:00:00", source="临时来源", **bar
        )
        with patch("radar.timing.now", return_value=T), patch("radar.core.now", return_value=T):
            for kind, row in (("quote", quote), ("bars", bar), ("stock", stock)):
                self.assertTrue(self.work((C, kind, 0), lambda *a: [row]))
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM history30 WHERE code=?", (C,)).fetchone()[0], 1
        )
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM bars32 WHERE code=?", (C,)).fetchone()[0], 1
        )
        self.assertEqual(self.db.execute("SELECT count(*) FROM quotes").fetchone()[0], 1)
        self.assertFalse(
            self.db.execute("SELECT count(*) FROM collect41 WHERE state='failed'").fetchone()[0]
        )

    def test_real_child_reentry_no_targets(self):
        ch.write(self.cfg, CFG)
        child = sentinel34.start(self.home, lock=w.LOCK, command_name="--archive")
        try:
            timeout = time.monotonic() + 9
            while time.monotonic() < timeout and not ch.read(self.home / w.HEART).get("beat"):
                if child.poll() is not None:
                    break
                time.sleep(0.05)
            self.assertTrue(w.running(self.home))
            self.assertIsNone(sentinel34.start(self.home, lock=w.LOCK, command_name="--archive"))
            self.assertTrue(ch.read(self.home / w.HEART)["beat"])
        finally:
            ch.write(self.cfg, w.DEFAULT)
            self.assertEqual(child.wait(timeout=5), 0)
        self.assertFalse(w.running(self.home))
        self.assertEqual(ch.read(self.home / w.HEART)["status"], "已停止")

    def test_demo_isolation(self):
        self.c.switch("demo")
        self.assertTrue(w.snapshot(self.c, {})["demo"])
        with self.assertRaises(ValueError):
            self.desk.request("saveCollector41", CFG)
