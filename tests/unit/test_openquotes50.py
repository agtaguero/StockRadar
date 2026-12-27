"""A snapshot must describe a single time interval, with no conflicts or invented ticks."""

import unittest
from datetime import timedelta
from threading import Event
from unittest.mock import patch

from radar.base import timing
from radar.market import snapshots as market50
from tests.unit.test_cloud50 import SYMBOLS, at, directory, quote


class Collection(unittest.TestCase):
    def setUp(self):
        self.stop = Event()
        self.t = at()
        clock = patch.object(timing, "now", side_effect=lambda: self.t)
        clock.start()
        self.addCleanup(clock.stop)
        self.source = directory(self.t)
        self.source["names"] = dict.fromkeys(SYMBOLS[:10], "例子")
        self.calls = []
        self.messages = []

    def run_pages(self, fn):
        def pages(codes, *args):
            self.calls.append(codes)
            yield from fn()

        with patch.object(market50, "_pages", side_effect=pages):
            return market50.fetch(self.source, self.stop, self.messages.append, spacing=0)

    def batch(self, n):
        return [quote(self.t, c) for c in SYMBOLS[:n]]

    def test_missing_first_print_rechecked_exactly_once_ignores_unrequested_ticks(self):
        def pages():
            if len(self.calls) == 1:
                yield self.batch(8) + [quote(self.t, c) for c in market50.BENCHMARKS]
            else:
                self.t += timedelta(seconds=3)
                yield [
                    quote(self.t, SYMBOLS[8]),
                    quote(self.t, SYMBOLS[12]),
                    quote(self.t, SYMBOLS[0], 10.3),
                ]

        result = self.run_pages(pages)
        self.assertEqual(self.calls[1:], [SYMBOLS[8:10]])
        self.assertEqual(
            result["checkup"], dict(initial=8, checked=2, recovered=1, expired=0, conflicts=0)
        )
        self.assertEqual(result["quotes"][SYMBOLS[0]]["price"], 10)
        self.assertNotIn(SYMBOLS[12], result["quotes"])
        stats = market50.compact(result)
        self.assertEqual(stats["count"], 9)
        self.assertEqual(stats["providers"], {"腾讯证券": 9})
        self.assertIn("补查", self.messages[-1])

    def test_same_second_conflict_only_later_replacement_can_restore_price(self):
        def pages():
            if len(self.calls) == 1:
                yield self.batch(10) + [quote(self.t, c, 10.3) for c in SYMBOLS[:2]]
            else:
                yield [quote(self.t, SYMBOLS[0])]
                self.t += timedelta(seconds=1)
                yield [quote(self.t, SYMBOLS[1])]

        result = self.run_pages(pages)
        self.assertNotIn(SYMBOLS[0], result["quotes"])
        self.assertIn(SYMBOLS[1], result["quotes"])
        self.assertEqual(result["checkup"]["conflicts"], 1)
        self.assertEqual(result["checkup"]["recovered"], 1)

    def test_stale_and_cancelled_during_supplement_are_not_fresh(self):
        def pages():
            if len(self.calls) == 1:
                yield self.batch(9)
            else:
                self.t += timedelta(seconds=121)
                yield [quote(self.t, SYMBOLS[9])]

        result = self.run_pages(pages)
        self.assertEqual(result["checkup"]["expired"], 9)
        self.assertEqual(len(result["quotes"]), 1)

        def cancel():
            if len(self.calls) == 1:
                yield self.batch(9)
            else:
                self.stop.set()
                yield [quote(self.t, SYMBOLS[9])]

        self.calls.clear()
        with self.assertRaises(InterruptedError):
            self.run_pages(cancel)

    def test_transition_at_lunch_reopen_or_close_invalidates_partial_snapshot(self):
        for hms in ("09:29:58", "11:30:58", "12:59:58", "14:59:58"):
            self.t = at(hms=hms)

            def cross():
                yield self.batch(8)
                self.t += timedelta(seconds=4)
                yield [quote(self.t, SYMBOLS[9])]

            with self.assertRaisesRegex(ValueError, "跨越"):
                self.run_pages(cross)

    def test_widespread_failure_and_small_close_gaps_do_not_trigger_more_requests(self):
        result = self.run_pages(lambda: iter([self.batch(7)]))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result["checkup"]["checked"], 0)
        self.t = at(hms="15:02:01")
        result = self.run_pages(lambda: iter([self.batch(9)]))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(result["checkup"]["checked"], 0)

    def test_bounded_second_pass(self):
        self.source = directory(self.t)

        def pages():
            if len(self.calls) == 1:
                yield self.batch(4200)
            else:
                yield []

        self.run_pages(pages)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(len(self.calls[1]), 960)
