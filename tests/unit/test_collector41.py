"""Independent process tested with no personal credentials or targets, feeds injected offline."""

import tempfile
import time
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import core
from radar.base import channels as ch
from radar.market import flow_reports as flowfeeds28
from radar.market import refresh_schedule as schedule31
from radar.market import watchlist_refresh as refresh30
from radar.workers import collector as w
from radar.workers import monitor_worker as sentinel34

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
        self.addCleanup(lambda: self.c.db.close())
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

    def test_cache_advances_only_after_a_successful_worker_write(self):
        from tests.unit.test_refresh30 import bar, quote

        self.prepare()
        worker = self.x
        q = quote(C, time=D + " 15:00:00")
        worker.cache[C] = "cached"
        with (
            patch("radar.base.timing.now", return_value=T),
            patch.object(worker.db, "evaluate", side_effect=AssertionError),
        ):
            with patch.object(worker.db, "save_quotes", side_effect=OSError), self.assertRaises(OSError):
                worker.accept([q], evaluate=False)
            self.assertEqual(worker.cache[C], "cached")
            self.assertNotIn(C, worker.q)
            self.assertEqual(worker.revision15, 0)
            self.assertEqual(worker.accept([q], evaluate=False), [])
            self.assertEqual(worker.q[C]["sector"], "银行")
            self.assertNotIn(C, worker.cache)
            worker.accept(
                [
                    dict(q, price=11),
                    dict(q, time=D + " 14:59:59"),
                    dict(q, time=D + " 17:00:01"),
                ]
            )
            self.assertEqual(worker.revision15, 1)
            self.assertEqual(worker.q[C]["price"], 10)
            with self.assertRaises(ValueError):
                worker.accept([q], evaluate=True)
            worker.history[C] = []
            worker.save_bars(C, [bar(D)])
            self.assertEqual(worker.revision15, 2)
            self.assertIn(C, worker.bars_available)
            self.assertEqual(worker.bars(C)[0]["date"], D)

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

    def minutes(self, omit=()):
        from tests.unit.test_lab39 import minute

        return [
            dict(
                code=C,
                mode="live",
                source="测试",
                rows=[minute(i, day=D) for i in range(1, 241) if i not in omit],
            )
        ]

    def test_combined_close_is_complete_and_skips_retry(self):
        self.prepare()
        cfg = dict(CFG, minutes=True)
        ch.write(self.cfg, cfg)
        w.prepare(self.x, cfg, D, T)
        rows = self.minutes({238, 239})
        with patch("radar.base.timing.now", return_value=T):
            self.assertTrue(
                w.work(self.x, cfg, D, (C, "minutes", 0), clock=lambda: T, reader=lambda *args: rows)
            )
        state, note, due = self.db.execute(
            "SELECT state,note,due FROM collect41 WHERE kind='minutes'"
        ).fetchone()
        self.assertEqual((state, due), ("ok", ""))
        self.assertIn("238 分钟", note)
        self.assertIn("集合竞价", note)
        self.assertEqual(self.db.execute("SELECT count(*) FROM minute25").fetchone()[0], 238)
        self.assertIsNone(w.next_item(self.db, D, cfg, ({C}, {"minutes"}), T + timedelta(hours=1)))

    def test_one_true_gap_and_later_patch(self):
        with patch("radar.base.timing.now", return_value=T):
            status, note = w.save(self.c, C, "minutes", self.minutes({45, 238, 239}), D)
            self.assertEqual(status, "missing")
            self.assertIn("仍缺 1 分钟", note)
            row = self.minutes()
            row[0]["rows"] = row[0]["rows"][44:45]
            status, note = w.save(self.c, C, "minutes", row, D)
            self.assertEqual(status, "ok")
            self.assertIn("归档 1 条", note)

    def test_full_day_and_incomplete_closes(self):
        from radar.backtest.minute_engine import grade

        with patch("radar.base.timing.now", return_value=T):
            for absent in (set(), {239}, {238}, {237, 239}, {237, 238, 239}, {238, 239, 240}, {1, 120}):
                with self.subTest(absent=absent):
                    with self.db:
                        self.db.execute("DELETE FROM minute25")
                    data = self.minutes(absent)
                    status, note = w.save(self.c, C, "minutes", data, D)
                    self.assertEqual(status, "missing" if absent else "ok", note)
                    self.assertNotIn("集合竞价", note)
                    self.assertEqual(grade(D, data[0]["rows"], 5, 10)["missing"], len(absent))

    def test_gap_still_schedules_retry(self):
        self.prepare()
        cfg = dict(CFG, minutes=True)
        ch.write(self.cfg, cfg)
        w.prepare(self.x, cfg, D, T)
        data = self.minutes({10, 238, 239})
        with patch("radar.base.timing.now", return_value=T):
            self.assertTrue(
                w.work(self.x, cfg, D, (C, "minutes", 0), clock=lambda: T, reader=lambda *args: data)
            )
        scope = ({C}, {"minutes"})
        self.assertIsNone(w.next_item(self.db, D, cfg, scope, T + timedelta(minutes=14)))
        self.assertEqual(
            w.next_item(self.db, D, cfg, scope, T + timedelta(minutes=15)), (C, "minutes", 1)
        )

    def test_schedule_exclusive(self):
        schedule31.save(self.db, dict(schedule31.DEFAULT, enabled=True))
        with self.assertRaisesRegex(ValueError, "自动更新"):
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

    def test_schedule_enabled_during_a_read_prevents_worker_writes(self):
        scope = self.prepare()
        item = self.x.db.read(w.next_item, D, CFG, scope, T)
        writer = Mock()

        def enable_schedule(*args):
            schedule31.save(self.db, dict(schedule31.DEFAULT, enabled=True))
            return []

        self.assertFalse(self.work(item, enable_schedule, writer=writer))
        writer.assert_not_called()
        self.assertEqual(self.x.db.one("SELECT sum(tries) FROM collect41")[0], 0)

    def test_actual_write_path(self):
        self.prepare()
        stock = flowfeeds28.record("stock", C, "临时证券", D, [1, 0, 0], "临时来源")
        bar = dict(date=D, close=9.8, open=10, high=10.2, low=9.8, volume=10000, amount=100000)
        quote = dict(
            code=C, name="临时证券", price=9.8, prev=10, time=D + " 15:00:00", source="临时来源", **bar
        )
        with patch("radar.base.timing.now", return_value=T), patch("radar.app.core.now", return_value=T):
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
