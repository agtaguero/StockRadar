"""Exchange calendar and market-clock tests. All timestamps are Beijing local time."""

import json
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import Mock, patch

from radar.app.web_bridge import Bridge
from radar.base import sessions as trading
from radar.base import timing


class TradingDays(unittest.TestCase):
    def test_every_weekday_closure_and_weekend(self):
        # Independent weekday lists from SSE notices 2023-47, 2024-38, 2025-45 and letter 2026-4229.
        closures = {
            2024: "0101 0209 0212 0213 0214 0215 0216 0404 0405 0501 0502 0503 0610 "
            "0916 0917 1001 1002 1003 1004 1007",
            2025: "0101 0128 0129 0130 0131 0203 0204 0404 0501 0502 0505 0602 "
            "1001 1002 1003 1006 1007 1008",
            2026: "0101 0102 0216 0217 0218 0219 0220 0223 0406 0501 0504 0505 0619 "
            "0925 1001 1002 1005 1006 1007",
            2027: "0101 0205 0208 0209 0210 0211 0212 0405 0503 0504 0505 0609 0915 "
            "1001 1004 1005 1006 1007",
        }
        for year, holidays in closures.items():
            day = date(year, 1, 1)
            closed = set(holidays.split())
            while day.year == year:
                expected = day.weekday() < 5 and day.strftime("%m%d") not in closed
                self.assertEqual(trading.is_session(day), expected, day)
                self.assertTrue(trading.verified(day))
                day += timedelta(days=1)

    def test_strict_adjacency_including_long_breaks(self):
        for last, first in (
            ("2024-02-08", "2024-02-19"),
            ("2024-12-31", "2025-01-02"),
            ("2025-01-27", "2025-02-05"),
            ("2025-09-30", "2025-10-09"),
            ("2025-12-31", "2026-01-05"),
            ("2026-02-13", "2026-02-24"),
            ("2026-09-30", "2026-10-08"),
            ("2026-10-09", "2026-10-12"),
            ("2026-12-31", "2027-01-04"),
            ("2027-02-04", "2027-02-15"),
            ("2027-04-02", "2027-04-06"),
            ("2027-04-30", "2027-05-06"),
            ("2027-06-08", "2027-06-10"),
            ("2027-09-14", "2027-09-16"),
            ("2027-09-30", "2027-10-08"),
        ):
            with self.subTest(first=first):
                before, after = map(date.fromisoformat, (last, first))
                self.assertEqual(trading.previous_session(after), before)
                self.assertEqual(trading.next_session(before), after)

    def test_description_reports_uncertainty(self):
        holiday = trading.describe(date(2026, 2, 23))
        self.assertFalse(holiday["session"])
        self.assertEqual(holiday["label"], "春节休市")
        self.assertEqual((holiday["previous"], holiday["next"]), ("2026-02-13", "2026-02-24"))
        self.assertTrue(holiday["verified"] and holiday["previousVerified"] and holiday["nextVerified"])
        self.assertEqual(trading.describe(date(2026, 2, 28))["label"], "周末休市")
        self.assertTrue(trading.describe(date(2026, 12, 31))["nextVerified"])
        self.assertFalse(trading.describe(date(2027, 12, 31))["nextVerified"])
        future = trading.describe(date(2099, 2, 2))
        self.assertFalse(future["verified"])
        self.assertIn("推算", future["label"])
        self.assertEqual(future["session"], date(2099, 2, 2).weekday() < 5)
        json.dumps(future)


class HolidayTiming(unittest.TestCase):
    def test_holiday_ticks_never_trigger_monitoring_or_close_retries(self):
        for hour in (10, 12, 14, 15, 16):
            clock = datetime(2026, 2, 16, hour)
            tick = dict(time=str(clock), volume=100, price=20)
            self.assertEqual(timing.phase(clock), timing.PREVIOUS)
            self.assertFalse(timing.fresh(tick, clock))
            self.assertFalse(timing.confirmed(tick, clock))
            self.assertEqual(timing.quality(tick, clock, "live"), timing.STALE)
            self.assertFalse(timing.CloseSchedule().due(clock))

    def test_only_the_real_previous_close_is_eligible_before_reopening(self):
        quote = dict(time="2026-02-13 15:15:00", volume=500)
        holiday = datetime(2026, 2, 23, 16)
        opening = datetime(2026, 2, 24, 9, 30)
        for clock in (holiday, opening - timedelta(seconds=1)):
            self.assertEqual(timing.quality(quote, clock, "live"), timing.PREVIOUS)
            for bad in ("2026-02-12 15:00:00", "2026-02-13 14:59:59", "2026-02-16 15:00:00"):
                self.assertEqual(timing.quality(dict(quote, time=bad), clock, "live"), timing.STALE)
        self.assertEqual(timing.quality(quote, opening, "live"), timing.STALE)
        self.assertEqual(timing.quality(quote, opening, "demo"), timing.DEMO)

    def test_holiday_bars_cannot_be_finalized(self):
        rows = [dict(date=d, close=10) for d in ("2026-02-13", "2026-02-16", "2026-02-24")]
        result = timing.finalize_series(rows, {}, datetime(2026, 2, 23, 17))
        self.assertEqual(result, [dict(rows[0], finalized=True)])

    def test_no_automatic_network_on_holidays_even_after_wake(self):
        bridge = Mock()
        bridge.core.mode = "live"
        bridge.core.config = dict(auto=True, autoSweep=True, interval=1)
        bridge.jobs = {}
        bridge.snapshot.return_value = {}
        bridge.services.woke.return_value = True
        bridge.close_schedule = timing.CloseSchedule()
        bridge.close_schedule.complete = True
        with patch("radar.app.web_bridge.now") as now:
            for hour in (10, 16):
                now.return_value = datetime(2026, 2, 16, hour)
                self.assertNotIn("error", json.loads(Bridge.request(bridge, '["init",{}]')))
                Bridge.poll(bridge)
        bridge.launch.assert_not_called()
        bridge.launch_sweep.assert_not_called()
