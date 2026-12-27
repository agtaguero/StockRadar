"""Boundary and consistency checks for the 1.4 desktop workflow."""

import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from radar.app.core import Core
from radar.app.services import DesktopServices
from radar.app.web_bridge import Bridge
from radar.base.preferences import DEFAULTS
from radar.base.timing import LIVE, PREVIOUS, CloseSchedule
from radar.market import demo
from radar.market import overview as panorama
from radar.market import quotes as feeds
from radar.market.daily_csv import read_csv
from radar.strategy import classic_archive as archive


class Samples(unittest.TestCase):
    def setUp(self):
        self.clock = datetime.fromisoformat(demo.AS_OF).replace(hour=17)
        self.cancel = threading.Event()
        self.quotes = demo.quotes()[4:]

    def test_only_current_stock_sample(self):
        a, b, c, d, e, f = self.quotes[:6]
        items = [
            a,
            dict(a, time="2025-12-17 16:00:01"),
            dict(b, time=""),
            dict(c, time="2025-12-16 16:00:01"),
            dict(d, suspended=True),
            dict(e, volume=0),
            dict(f, time="2025-12-17 14:59:59"),
            demo.quotes()[0],
        ]
        selected = panorama.select_sample(items, "live", self.clock)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["time"], "2025-12-17 16:00:01")
        self.assertFalse(panorama.select_sample(items, "live", self.clock + timedelta(days=1)))

    def test_collect_unique_batches_and_mark_partial(self):
        quotes = [dict(self.quotes[0], code=f"600{i:03}") for i in range(85)]
        with (
            patch.object(feeds, "iter_market", return_value=[quotes[:80], quotes[79:]]),
            patch.object(
                feeds, "fetch_quotes", side_effect=[quotes[:80], feeds.FeedError("no response")]
            ) as query,
        ):
            rows, n, failed = panorama.collect(self.cancel, Mock(), lambda: self.clock, interval=0)
        self.assertEqual([len(q.args[0]) for q in query.call_args_list], [80, 5])
        self.assertEqual((len(rows), n, failed), (80, 85, 1))

    def test_no_mix_across_phase_boundary(self):
        with (
            patch.object(feeds, "iter_market", return_value=[self.quotes]),
            patch.object(feeds, "fetch_quotes", return_value=self.quotes),
        ):
            with self.assertRaisesRegex(feeds.FeedError, "时段已切换"):
                panorama.collect(
                    self.cancel,
                    Mock(),
                    Mock(side_effect=[self.clock.replace(hour=14), self.clock]),
                    interval=0,
                )

    def test_snapshot_is_read_only(self):
        with tempfile.TemporaryDirectory() as home:
            core = Core(home)
            try:
                db = core.db.connection
                sample = list(core.q.values())
                before = db.total_changes
                with patch.object(feeds, "urlopen", side_effect=AssertionError("network")) as net:
                    page = panorama.analyze(
                        core.home / "demo.sqlite3", sample, "demo", self.cancel, Mock()
                    )
                self.assertEqual(page["mood"]["count"], 48)
                self.assertEqual(page["sector"]["total"], 48)
                self.assertEqual(db.total_changes, before)
                self.assertFalse(archive.query(db)["dates"])
                self.assertTrue(json.dumps(page, allow_nan=False))
                net.assert_not_called()
            finally:
                core.db.close()

    def test_first_day_after_spring_festival_uses_previous_session(self):
        with tempfile.TemporaryDirectory() as home:
            core = Core(home)
            try:
                c = "600519"
                core.switch("live")
                bars = demo.history(c)[-60:]
                bars[-1]["date"] = "2026-02-13"
                core.save_bars(c, bars)
                original = next(q for q in self.quotes if q["code"] == c)
                core.q[c] = dict(original, time="2026-02-24 10:00:00")
                self.assertEqual(len(core.analyze(c)), 2)
                core.cache.clear()
                core.q[c]["time"] = "2026-02-25 10:00:00"
                self.assertFalse(core.analyze(c))
            finally:
                core.db.close()

    def test_cancellation(self):
        self.cancel.set()
        with (
            patch.object(feeds, "iter_market", return_value=[self.quotes]),
            patch.object(feeds, "fetch_quotes") as fetch,
        ):
            with self.assertRaises(InterruptedError):
                panorama.collect(self.cancel, Mock(), lambda: self.clock, interval=0)
            fetch.assert_not_called()

    def test_bad_date_in_cache_or_import(self):
        with tempfile.TemporaryDirectory() as home:
            core = Core(home)
            try:
                c = "600519"
                db = core.db.connection
                with db:
                    db.execute(
                        "UPDATE bars SET data=? WHERE code=? AND date=?",
                        ('{"date":"bad date","close":100}', c, self.clock.date().isoformat()),
                    )
                self.assertEqual(len(core.db.bars(c)), 159)
                core.state()
                file = Path(home) / "holidays.csv"
                file.write_text(
                    "code,name,date,open,high,low,close,volume\n600519,示例,2025-10-01,2,2,2,2,1\n"
                )
                with self.assertRaisesRegex(ValueError, "第 2 行"):
                    read_csv(file)
            finally:
                core.db.close()

    def test_invalid_market_scope_rolls_back(self):
        with tempfile.TemporaryDirectory() as home:
            core = Core(home)
            try:
                day = demo.AS_OF[:10]
                summary = dict(status="complete", listed=True, scored=1, total=1, date=day)
                self.assertFalse(core.publish(summary, {"600519"}, universe={"600519": "suspended"}))
                self.assertIsNone(core.last_report())
            finally:
                core.db.close()


class Polling(unittest.TestCase):
    def setUp(self):
        self.b = Mock(last_clock="")
        self.b.jobs = {}
        self.b.core.mode = "live"
        self.b.core.config = dict(DEFAULTS, dailyBackup=False)
        self.b.ready = True
        self.b.last_tick = 0
        self.b.last_snapshot = 0
        self.b.last_phase = LIVE
        self.b.last_date = "2026-12-11"
        self.b.close_schedule = CloseSchedule()
        self.b.services = DesktopServices(self.b)

    def test_wake_refreshes_once(self):
        t = datetime(2026, 12, 11, 10)
        self.b.services.last_seen = t - timedelta(hours=2)
        with patch("radar.app.web_bridge.now", return_value=t):
            Bridge.poll(self.b)
        self.b.launch.assert_called_once_with("refresh")
        self.assertEqual(self.b.services.wake, str(t))
        self.assertFalse(self.b.services.woke(t + timedelta(seconds=5)))

    def test_holiday_no_background_network(self):
        t = datetime(2026, 10, 1, 10)
        self.b.services.last_seen = t - timedelta(hours=2)
        self.b.last_phase = PREVIOUS
        with patch("radar.app.web_bridge.now", return_value=t):
            Bridge.poll(self.b)
        self.b.launch.assert_not_called()
        self.b.launch_sweep.assert_not_called()
        self.b.send.assert_called_once()

    def test_wake_respects_repair_and_disabled_auto(self):
        t = datetime(2026, 12, 11, 10)
        with patch("radar.app.web_bridge.now", return_value=t):
            for auto in (True, False):
                self.b.services.last_seen = t - timedelta(hours=2)
                self.b.core.config["auto"] = auto
                self.b.jobs = {"quality": None} if auto else {}
                Bridge.poll(self.b)
        self.b.launch.assert_not_called()
