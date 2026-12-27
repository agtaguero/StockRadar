"""Wide quote batching is limited to complete market passes and degrades to short pages."""

import unittest
from collections import Counter
from threading import Event, Lock
from unittest.mock import patch
from urllib.error import URLError

from radar.base import timing
from radar.market import feed_policy as sources17
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from tests.unit.test_cloud50 import SYMBOLS, at, directory, quote


class Wide(unittest.TestCase):
    def setUp(self):
        self.stop = Event()
        self.lock = Lock()
        self.clock = at(hms="15:30:00")
        self.directory = directory(self.clock)
        self.codes = list(market50.BENCHMARKS) + sorted(SYMBOLS)
        self.calls = []
        self.progress = []
        self.arrivals = []
        self.limit = None
        self.clockPatch = patch.object(timing, "now", return_value=self.clock)
        self.clockPatch.start()
        self.addCleanup(self.clockPatch.stop)

    def page(self, codes, *, no_trades, conflicts, wide, cancel):
        with self.lock:
            self.calls.append((list(codes), wide))
        self.assertIs(cancel, self.stop)
        self.assertEqual(wide, len(codes) > 80)
        self.assertLessEqual(len(codes), 200)
        if wide and self.limit is not None:
            if self.limit == 0:
                raise feeds.FeedError("bulk response unavailable")
            codes = codes[: self.limit]
        return [quote(self.clock, c) for c in codes]

    def capture(self, key, rows):
        self.arrivals.append(list(rows))

    def download(self):
        with patch.object(feeds, "fetch_quotes", side_effect=self.page):
            return market50.fetch(
                self.directory, self.stop, self.progress.append, self.capture, spacing=0
            )

    def test_first_last_progress_and_complete_once(self):
        r = self.download()
        self.assertEqual(r["batches"], 27)
        self.assertEqual(set(self.codes), set(r["quotes"]))
        self.assertEqual(self.arrivals[0], self.codes[4:80])
        self.assertEqual(self.arrivals[-1][-1], self.codes[-1])
        self.assertIn("80 / 5,214", self.progress[0])
        self.assertIn("5,214 / 5,214", self.progress[-1])
        self.assertEqual(Counter(c for group, wide in self.calls for c in group), Counter(self.codes))

    def test_large_requests_rejected_or_truncated_switch_to_small_and_fill_gaps(self):
        for n in (0, 90, 181):
            self.calls.clear()
            self.limit = n
            r = self.download()
            groups = [g for g, iswide in self.calls if iswide]
            self.assertTrue(1 <= len(groups) <= 2)
            self.assertTrue(r["checkup"]["smallBatches"])
            self.assertEqual(r["checkup"]["checked"], len(groups) * (200 - n))
            self.assertEqual(r["checkup"]["checked"], r["checkup"]["recovered"])
            self.assertEqual(set(self.codes), set(r["quotes"]))
            counts = Counter(c for group, _ in self.calls for c in group)
            self.assertEqual(
                {c for c, n in counts.items() if n > 1}, {c for group in groups for c in group[n:]}
            )
            self.assertEqual(max(counts.values()), 2)

    def test_recheck_and_regular_personal_quotes_still_use_short_pages(self):
        with patch.object(feeds, "fetch_quotes", side_effect=self.page):
            pages = list(market50._pages(SYMBOLS[:960], self.stop, 0))
        self.assertEqual(len(pages), 12)
        self.assertTrue(all(b.span == 80 and not b.short for b in pages))
        with patch.object(feeds.time, "sleep") as wait:
            plain = list(feeds._batches(SYMBOLS[:201]))
            self.assertEqual(list(map(len, plain)), [80, 80, 41])
            self.assertEqual(wait.call_count, 2)
            bulk = list(feeds._batches(SYMBOLS[:201], wide=True))
            self.assertEqual(list(map(len, bulk)), [200, 1])
            self.assertLess(max(len(prefix + ",".join(bulk[0])) for prefix in feeds._QUOTES), 1850)

    def test_cancel_while_in_flight_prevents_fallback(self):
        def fail(*args, **kwargs):
            self.stop.set()
            raise feeds.FeedError("cancelled")

        with (
            patch.object(feeds, "quote_page", side_effect=fail) as fetch,
            patch.object(feeds, "providers", return_value=[0, 1, 2]),
            self.assertRaises(InterruptedError),
        ):
            market50._quotes(self.codes[:200], self.stop)
        fetch.assert_called_once()

    def test_cancelling_retry_does_not_send_a_second_request(self):
        def lost(*args):
            self.stop.set()
            raise feeds.FeedError("temporary") from URLError(ConnectionResetError())

        with (
            patch.object(feeds, "get_text", side_effect=lost) as get,
            patch.object(feeds, "providers", return_value=[0, 1]),
            patch.object(sources17, "_record"),
            patch.object(sources17, "_paused", {}),
            self.assertRaises(InterruptedError),
        ):
            market50._quotes(self.codes[:200], self.stop)
        get.assert_called_once()

    def test_bulk_third_provider_takes_only_a_short_query(self):
        small = []

        def send(codes, provider, **kwargs):
            if provider == 2:
                small.append(len(codes))
            raise feeds.FeedError("no quote")

        with (
            patch.object(feeds, "quote_page", side_effect=send),
            patch.object(feeds, "providers", return_value=[0, 1, 2]),
        ):
            big = market50._quotes(self.codes[:200], self.stop)
            self.assertTrue(big.short)
            self.assertEqual(small, [])
            market50._quotes(self.codes[:80], self.stop)
            self.assertEqual(small, [80])
