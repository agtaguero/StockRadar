"""Regression cases from the 1.0 review, plus simulated close-day failures."""

import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from radar.app.core import Core
from radar.app.quote_jobs import active_codes
from radar.app.web_bridge import Bridge
from radar.base.preferences import DEFAULTS
from radar.base.timing import (
    CLOSED,
    LIVE,
    NOON,
    PREVIOUS,
    STALE,
    CloseSchedule,
    finalize_series,
    quality,
)
from radar.market import demo

DAY = demo.AS_OF[:10]


def at(hms):
    return datetime.fromisoformat(f"{DAY} {hms}")


def quote(c, hms):
    return dict(next(q for q in demo.quotes() if q["code"] == c), time=str(at(hms)), source="本地回放")


class TimingTests(unittest.TestCase):
    def test_close_boundary(self):
        q = quote("600276", "11:30:00")
        self.assertEqual(quality(q, at("11:30:00"), "live"), LIVE)
        self.assertEqual(quality(q, at("12:59:59"), "live"), NOON)
        self.assertEqual(quality(q, at("13:00:00"), "live"), STALE)
        q["time"] = str(at("14:59:59"))
        self.assertEqual(quality(q, at("15:00:01"), "live"), STALE)
        q["time"] = str(at("15:00:00"))
        self.assertEqual(quality(q, at("17:00:00"), "live"), CLOSED)
        self.assertEqual(quality(q, at("08:30:00") + timedelta(days=1), "live"), PREVIOUS)

    def test_missing_only_and_retry_limit(self):
        t = at("15:02:00")
        task = CloseSchedule()
        self.assertTrue(task.due(t))
        task.begin(t, ["600519", "600276"])
        task.received("600519")
        task.finish(t)
        self.assertFalse(task.complete)
        self.assertFalse(task.due(t))
        self.assertEqual(task.pending, {"600276"})
        t += timedelta(seconds=60)
        self.assertTrue(task.due(t))
        task.begin(t, task.pending)
        task.finish(t)
        t += timedelta(seconds=300)
        self.assertTrue(task.due(t))
        task.begin(t, task.pending)
        task.finish(t)
        self.assertFalse(task.due(t + timedelta(hours=1)))
        self.assertFalse(task.complete)
        self.assertTrue(task.due(t + timedelta(days=1)))

    def test_first_fetch_fails_second_succeeds(self):
        clock = at("15:10:00")
        task = CloseSchedule()
        task.begin(clock, ["600276"])
        task.finish(clock)
        clock += timedelta(minutes=1)
        task.begin(clock, task.pending)
        task.received("600276")
        task.finish(clock)
        self.assertTrue(task.complete)
        self.assertFalse(task.due(clock + timedelta(hours=1)))
        self.assertFalse(task.due(datetime(2025, 12, 20, 16)))

    def test_auto_sweep_waits_for_close_and_respects_pause(self):
        mock = Mock()
        mock.core.mode = "live"
        mock.ready = True
        mock.core.config = dict(DEFAULTS, autoSweep=True)
        mock.last_phase = CLOSED
        mock.jobs = {}
        mock.auto_started = ""
        mock.scan = {"status": "idle"}
        mock.close_schedule = CloseSchedule()
        with patch("radar.app.web_bridge.now", return_value=at("15:31:00")) as clock:
            Bridge.poll(mock)
            mock.launch.assert_called_once_with("refresh", retry=False)
            mock.launch_sweep.assert_not_called()
            mock.close_schedule.begin(clock(), ["600276"])
            mock.close_schedule.received("600276")
            mock.close_schedule.finish(clock())
            mock.scan = {"status": "paused", "date": DAY}
            Bridge.poll(mock)
            mock.launch_sweep.assert_not_called()
            mock.scan = {"status": "idle"}
            Bridge.poll(mock)
            mock.launch_sweep.assert_called_once()

    def test_active_scan_uses_newest_undated_turnover_only_for_sorting(self):
        rows = [dict(quote("600519", "10:02:00"), time="", amount=1e9)]
        rows.extend(dict(code=f"601{i:03d}", name="样本", amount=1e8) for i in range(1, 70))
        ranked = active_codes(rows, ["601069"], DEFAULTS, set())
        self.assertEqual(ranked[:2], ["601069", "600519"])
        self.assertEqual(len(ranked), 60)
        self.assertNotIn("600519", active_codes(rows, ["600519"], DEFAULTS, {"600519"}))


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.core = Core(temp.name)
        self.addCleanup(self.core.db.close)
        self.core.switch("live")
        self.addCleanup(self.core.db.close)
        now = patch("radar.app.core.now", return_value=at("14:57:00"))
        self.clock = now.start()
        self.addCleanup(now.stop)

    def test_stale_same_day_is_never_selected(self):
        c = self.core
        for code, stamp in [("601899", "09:40:00"), ("600276", "14:57:00")]:
            c.save_bars(code, demo.history(code)[:-1])
            c.accept([quote(code, stamp)])
        self.assertEqual({s["code"] for s in c.state()["picks"]}, {"600276"})
        self.clock.return_value = at("14:59:01")
        self.assertFalse(c.state()["picks"])
        self.assertFalse(c.state()["signals"])

    def test_drawdown_fresh_baseline(self):
        c = self.core
        q = quote("600519", "09:45:00")
        c.accept([dict(q, price=10)])
        c.mutate("rule", dict(code=q["code"], value=5, cooldown=1, kind="drawdown"))
        self.assertEqual(c.accept([dict(q, time=str(self.clock()), price=9.4)]), [])
        self.clock.return_value = at("14:58:00")
        self.assertEqual(len(c.accept([dict(q, time=str(self.clock()), price=8.8)])), 1)

    def test_pending_bar_excluded(self):
        c = self.core
        q = quote("601899", "14:57:00")
        c.db.record(
            dict(q, time="2025-12-16 15:00:00", price=31.55),
            dict(style="短线", strategy="示例", score=83),
        )
        b = dict(demo.history("601899")[-1], close=30.25)
        c.save_bars(q["code"], finalize_series([b], q, self.clock()))
        row = c.state()["records"][0]
        self.assertEqual(row["pending"], ["1"])
        self.assertIsNone(row["returns"]["1"])
        self.clock.return_value = at("15:01:00")
        self.assertFalse(finalize_series([b], q, self.clock())[0]["finalized"])
        c.save_bars(
            q["code"],
            finalize_series(
                [dict(b, close=32.55)], dict(q, time=str(self.clock()), price=32.55), self.clock()
            ),
        )
        self.assertEqual(c.state()["records"][0]["returns"]["1"], 3.17)

    def test_signal_evidence_survives_reload(self):
        c = self.core
        q = quote("600276", "14:57:00")
        c.save_bars(q["code"], demo.history(q["code"])[:-1])
        c.accept([dict(q, volume=q["volume"] // 2)])
        c.mutate("subscribe", dict(code=q["code"], style="短线"))
        self.assertEqual(c.state()["subscriptions"][0]["status"], "等待确认")
        self.clock.return_value = at("14:58:00")
        self.assertEqual(len(c.accept([dict(q, time=str(self.clock()))])), 1)
        c.switch("live")
        self.addCleanup(c.db.close)
        self.assertEqual(c.state()["alerts"][0]["evidence"]["event"], "条件满足")
        self.assertFalse(c.accept([dict(q, time=str(self.clock()))]))

    def test_partial_never_publishes(self):
        self.assertFalse(self.core.publish(dict(status="partial", listed=True), set()))
        self.assertFalse(self.core.last_report())
