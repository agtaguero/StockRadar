"""Clock error estimates, short holds and the visible notice. No network or system changes."""

import unittest
from datetime import datetime, timedelta
from email.utils import formatdate
from unittest.mock import MagicMock, patch

from radar.base import clock_check as clock
from radar.base import timing
from radar.market import feed_policy as sources17
from radar.market import quotes as feeds

BASE = 1_798_077_600.0


class Machine:
    """A steady clock and a wall clock whose error can change while the program runs."""

    def __init__(self, error=0.0):
        self.steady = 1000.0
        self.error = error

    @property
    def true(self):
        return BASE + self.steady - 1000

    def wall(self):
        return self.true + self.error

    def reply(self, host, *, wrong=0, took=0.2, **headers):
        started = self.steady
        self.steady += took
        clock.observe(host, {"Date": formatdate(self.true + wrong, usegmt=True), **headers}, started)


class Estimate(unittest.TestCase):
    def setUp(self):
        clock.reset()
        self.addCleanup(clock.reset)
        self.m = Machine()
        for p in (
            patch.object(clock, "_steady", lambda: self.m.steady),
            patch.object(clock.time, "time", lambda: self.m.wall()),
        ):
            p.start()
            self.addCleanup(p.stop)

    def both(self, **kw):
        self.m.reply("a.example", **kw)
        self.m.reply("b.example", **kw)

    def test_unknown_accurate_and_small_errors_are_quiet(self):
        self.assertIsNone(clock.offset())
        self.assertEqual(clock.notice(), {})
        for error in (0, -4, 4, 29):
            clock.reset()
            self.m.error = error
            self.both()
            self.assertEqual(clock.offset(), 0, error)
            self.assertEqual(clock.notice(), {})

    def test_slow_and_fast_clocks_and_units(self):
        for error, label in (
            (-12, "本机时间约慢 1"),
            (-600, "本机时间约慢 9 分钟"),
            (45, "本机时间约快 4"),
            (-3 * 3600 - 60, "本机时间约慢 3 小时"),
        ):
            clock.reset()
            self.m.error = error
            self.both()
            self.assertAlmostEqual(clock.offset(), -error, delta=2)
            self.assertTrue(clock.notice()["label"].startswith(label), clock.notice())

    def test_two_hosts_must_agree(self):
        self.m.error = -60
        self.m.reply("a.example")
        self.m.reply("a.example")
        self.assertEqual(clock.offset(), 0)
        self.m.error = 0
        clock.reset()
        self.m.reply("a.example")
        self.m.reply("b.example", wrong=3600)
        self.m.reply("c.example", wrong=-3600)
        self.assertEqual(clock.offset(), 0)

    def test_correction_clears_immediately_and_old_samples_expire(self):
        self.m.error = -60
        self.both()
        self.assertTrue(clock.notice())
        self.m.error = 0
        self.assertEqual(clock.notice(), {})
        self.m.error = -60
        self.m.steady += clock._WINDOW + 1
        self.assertIsNone(clock.offset())

    def test_missing_cached_slow_or_malformed_replies(self):
        started = self.m.steady
        for headers in (None, {}, {"Date": "bad"}, {"Date": "Mon, 99 Foo 2026"}, MagicMock()):
            clock.observe("a.example", headers, started)
        self.both(wrong=-3600, Age="3600")
        self.both(wrong=-3600, took=clock._SPAN + 1)
        self.assertIsNone(clock.offset())

    def test_host_table_is_bounded(self):
        for i in range(40):
            self.m.reply(f"{i}.example")
        self.assertEqual(len(clock._hosts), 16)


class Hold(unittest.TestCase):
    """The local clock runs slow while the exchange already reports a later trade."""

    def setUp(self):
        self.clock = datetime(2026, 12, 24, 10, 0, 0)
        self.waits = []
        self.addCleanup(clock.reset)
        self.addCleanup(sources17._health.clear)

        def wait(seconds):
            self.waits.append(seconds)
            self.clock += timedelta(seconds=seconds)

        for p in (
            patch.object(clock.time, "sleep", wait),
            patch.object(feeds, "now", lambda: self.clock),
            patch.object(timing, "now", lambda: self.clock),
        ):
            p.start()
            self.addCleanup(p.stop)

    def fetch(self, ahead):
        stamp = self.clock + timedelta(seconds=ahead)
        fields = [""] * 50
        fields[1:7] = ["贵州茅台", "600519", "1436.25", "1420", "1425", "1000"]
        fields[30] = stamp.strftime("%Y%m%d%H%M%S")
        fields[33:36] = ["1440", "1420", "1436.25/1000/143625000"]
        body = 'v_sh600519="' + "~".join(fields) + '";'
        with patch.object(feeds, "get_text", return_value=body):
            return feeds.fetch_quotes(["600519"]), stamp

    def test_short_lead_is_used_only_after_the_local_clock_reaches_it(self):
        rows, stamp = self.fetch(3)
        self.assertEqual([r["time"] for r in rows], [str(stamp)])
        self.assertEqual(len(self.waits), 1)
        self.assertGreaterEqual(self.clock, stamp)
        self.assertEqual(timing.quality(rows[0], self.clock, "live"), timing.LIVE)

    def test_past_quotes_do_not_wait(self):
        rows, _ = self.fetch(-3)
        self.assertEqual((len(rows), self.waits), (1, []))

    def test_long_lead_is_still_refused(self):
        with self.assertRaises(feeds.FeedError):
            self.fetch(60)
        self.assertEqual(self.waits, [])

    def test_waiting_is_not_reported_as_provider_latency(self):
        self.fetch(3)
        self.assertLess(sources17.status()[0]["latency_ms"], 1000)

    def test_cancelled_wait(self):
        token = MagicMock()
        token.wait.return_value = True
        with self.assertRaises(InterruptedError):
            clock.settle([self.clock + timedelta(seconds=2)], lambda: self.clock, token)


class Transport(unittest.TestCase):
    def test_get_records_the_server_date_and_tolerates_its_absence(self):
        clock.reset()
        self.addCleanup(clock.reset)
        for headers in (None, {"Date": formatdate(usegmt=True)}):
            reply = MagicMock()
            reply.__enter__.return_value = reply
            reply.geturl.return_value = "https://qt.gtimg.cn/q="
            reply.read.return_value = b"ok"
            reply.headers = headers
            with patch.object(feeds, "urlopen", return_value=reply):
                self.assertEqual(feeds.get_text("https://qt.gtimg.cn/q="), "ok")
            self.assertEqual(len(clock._hosts), int(headers is not None))


if __name__ == "__main__":
    unittest.main()
