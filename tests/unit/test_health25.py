"""Offline end-to-end contracts for health-aware routing, anonymous reports and paged daily bars."""

import io
import json
import ssl
import threading
import unittest
from datetime import date, datetime
from unittest.mock import Mock, call, patch
from urllib.error import HTTPError, URLError

from radar.base import timing
from radar.market import crosscheck, feed_health, feed_policy
from radar.market import quotes as feeds

CLOCK = datetime(2026, 12, 11, 10, 0)
FRESH = "2026-12-11 09:59:58"


def tencent(symbol="sh600519", stamp=FRESH, volume="25"):
    fields = [""] * 38
    fields[1:7] = ["样本", symbol[2:], "10", "9", "9.5", volume]
    fields[30] = datetime.fromisoformat(stamp).strftime("%Y%m%d%H%M%S")
    fields[33:38] = ["11", "8", "10/25/25000", "25", "2.5"]
    return f'v_{symbol}="{"~".join(fields)}";'


def sina(symbol="sh600519", stamp=FRESH, price="10"):
    fields = ["样本", "9.5", "9", price, "11", "8", "", "", "2500", "25000"]
    fields.extend([""] * 20 + stamp.split())
    return f'var hq_str_{symbol}="{",".join(fields)}";'


def days(*dates, key="day", symbol="sh600519"):
    raw = [[d, 8, 10, 11, 7, 12] for d in dates]
    return json.dumps({"data": {symbol: {key: raw}}})


def backup(*dates):
    return json.dumps([dict(day=d, open=8, close=9, high=11, low=7, volume=99) for d in dates])


def reply(s):
    return io.BytesIO(s.encode())


class Offline(unittest.TestCase):
    def setUp(self):
        def start(p):
            self.addCleanup(p.stop)
            return p.start()

        start(patch.dict(feed_policy._health, clear=True))
        start(patch.dict(feed_policy._paused, clear=True))
        start(patch.dict(feeds._prefer_sina_until, clear=True))
        start(patch.dict(feed_health._cross, clear=True))
        start(patch.object(feed_policy, "_enabled", False))
        for module in (timing, crosscheck):
            start(patch.object(module, "now", return_value=CLOCK))
        self.clock = start(patch.object(feeds, "now", return_value=CLOCK))
        self.opening = start(
            patch.object(feeds, "urlopen", side_effect=AssertionError("unexpected request"))
        )
        self.sleep = start(patch.object(feeds.time, "sleep"))


class Health(Offline):
    def test_idle_snapshot_is_detached_no_probe(self):
        state = feed_health.snapshot()
        self.assertEqual(state["order"], ["腾讯证券", "新浪财经"])
        self.assertFalse(state["cross"])
        self.assertTrue(all(row["score"] is None for row in state["rows"]))
        state["rows"][0]["error"] = "unrelated"
        self.assertFalse(feed_health.snapshot()["rows"][0]["error"])
        self.assertIn("尚未", feed_health.report())
        json.dumps(feed_health.snapshot(), allow_nan=False)
        self.opening.assert_not_called()

    def test_network_loss_retries_once_and_counts_both_attempts(self):
        self.opening.side_effect = [URLError(ConnectionResetError("proxy-token")), reply(tencent())]
        self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "腾讯证券")
        first, second = (c.args[0].full_url for c in self.opening.call_args_list)
        self.assertEqual(first, second)
        self.assertEqual(first, "https://qt.gtimg.cn/q=sh600519")
        self.sleep.assert_called_once_with(1)
        row = feed_health.snapshot()["rows"][0]
        self.assertEqual((row["retries"], row["failures"], row["successes"]), (1, 1, 1))
        self.assertEqual(row["success_rate"], 50)
        self.assertEqual(row["stability"], 0)
        self.assertNotIn("proxy-token", feed_health.report())

    def test_bounded_disconnect_then_failover_and_redacted_error(self):
        self.opening.side_effect = [ConnectionResetError("account=secret")] * 2 + [reply(sina())]
        self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "新浪财经")
        self.assertEqual(self.opening.call_count, 3)
        self.assertEqual(feed_health.snapshot()["order"][0], "新浪财经")
        self.assertNotIn("secret", json.dumps(feed_health.snapshot()))
        self.assertNotIn("600519", feed_health.report())
        self.sleep.assert_called_once_with(1)

    def test_denied_and_certificate_errors_never_retry(self):
        self.opening.side_effect = [
            HTTPError("https://example.org/", 429, "限流", {"Retry-After": "300"}, None),
            URLError(ssl.SSLCertVerificationError("private")),
        ]
        with self.assertRaisesRegex(feeds.FeedError, "证书验证失败"):
            feeds.fetch_quotes(["600519"])
        self.assertEqual(feed_health.snapshot()["order"], ["新浪财经"])
        self.assertEqual(self.opening.call_count, 2)
        self.sleep.assert_not_called()

    def test_retry_after_on_server_failure_takes_priority_over_retry(self):
        self.opening.side_effect = [
            HTTPError("https://example.org/", 503, "稍后", {"Retry-After": "30"}, None),
            reply(sina()),
        ]
        self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "新浪财经")
        self.assertEqual(feed_policy.status()[0]["state"], "暂停请求")
        self.sleep.assert_not_called()

    def test_window_metrics_distinguish_stability_and_speed(self):
        stable = feed_policy._metrics([(0, True, 100), (1, True, 100)])
        jitter = feed_policy._metrics([(0, True, 10), (1, True, 190)])
        slow = feed_policy._metrics([(0, True, 900), (1, True, 900)])
        self.assertEqual(stable["avg_ms"], jitter["avg_ms"])
        self.assertGreater(stable["stability"], jitter["stability"])
        self.assertGreater(stable["score"], jitter["score"])
        self.assertGreater(stable["speed"], slow["speed"])
        for i in range(48):
            feed_policy.observe(0, "日线", lambda: i >= 24)
        row = feed_health.snapshot()["rows"][0]
        self.assertEqual((row["samples"], row["recent_rate"], row["success_rate"]), (24, 100, 50))

    @patch.object(feeds, "get_text")
    def test_automatic_scoring_never_overrides_timestamps(self, get):
        with patch.object(feeds.time, "monotonic", return_value=1000) as ticks:
            for _ in range(4):
                get.side_effect = [tencent(stamp="2026-12-11 09:54:00"), sina()]
                self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "新浪财经")
            self.assertEqual(feed_health.snapshot()["order"][0], "新浪财经")
            self.assertFalse(feeds._prefer_sina_until)
            get.side_effect = [sina(stamp="2026-12-11 10:00:02"), tencent()]
            self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "腾讯证券")
            self.assertIn("hq.sinajs.cn", get.call_args_list[-2].args[0])
            ticks.return_value += 90
            self.assertEqual(feed_health.snapshot()["order"][0], "腾讯证券")

    @patch.object(feeds, "get_text")
    def test_partial_fallback_intraday_codes_only(self, get):
        get.side_effect = [tencent() + tencent("sz000001", volume="0"), sina("sz000001")]
        rows = feeds.fetch_quotes(["600519", "000001", "600519"])
        self.assertEqual([q["source"] for q in rows], ["腾讯证券", "新浪财经"])
        self.assertEqual(get.call_args.args[0], "https://hq.sinajs.cn/list=sz000001")

    @patch.object(feeds, "get_text")
    def test_previous_close_cannot_hide_today_auction_and_future_never_accepted(self, get):
        self.clock.return_value = datetime(2026, 12, 11, 9, 26)
        get.side_effect = [tencent(stamp="2026-12-10 15:30:00"), sina(stamp="2026-12-11 09:25:00")]
        self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "新浪财经")
        get.side_effect = [tencent(stamp="2026-12-10 15:30:00"), sina(stamp="2026-12-11 09:01:00")]
        self.assertEqual(feeds.fetch_quotes(["600519"])[0]["time"], "2026-12-10 15:30:00")
        get.side_effect = [tencent(), sina()]
        with self.assertRaises(feeds.FeedError):
            feeds.fetch_quotes(["600519"])

    @patch.object(feeds, "get_text")
    def test_dual_check_keeps_prices_but_report_holds_totals_only(self, get):
        feed_policy.set_enabled(True)
        get.side_effect = [tencent(), sina(price="9.8")]
        result = feed_health.crosscheck(["600519", "sh600519"])
        row = result["rows"][0]
        self.assertEqual((row["tencent"]["price"], row["sina"]["price"]), (10, 9.8))
        self.assertEqual((row["status"], row["sina"]["time"]), ("价格冲突", FRESH))
        self.assertEqual(get.call_count, 2)
        state = feed_health.snapshot()
        self.assertEqual(state["cross"]["conflicts"], 1)
        self.assertNotIn("rows", state["cross"])
        state["cross"]["conflicts"] = 0
        self.assertIn("冲突 1", feed_health.report())
        self.assertNotIn("600519", json.dumps(feed_health.snapshot()))
        self.assertEqual(feed_health.snapshot()["order"], list(feed_policy.NAMES))

    @patch.object(feeds, "get_text")
    def test_validation_before_first_page(self, get):
        with self.assertRaises(ValueError):
            feed_health.crosscheck(["600519", "000001&account=private"])
        get.assert_not_called()

    def test_raw_failure_messages_are_not_retained(self):
        def failed():
            raise feeds.FeedError("https://example.org/?token=secret&code=600519")

        with self.assertRaises(feeds.FeedError):
            feed_policy.observe(0, "报价", failed)
        for report in (feed_health.report(), json.dumps(feed_health.snapshot())):
            self.assertNotIn("secret", report)
            self.assertNotIn("600519", report)


class Range(Offline):
    @patch.object(feeds, "get_text")
    def test_multiple_raw_windows_inclusive_ascending(self, get):
        get.side_effect = [days("2025-12-31", "2024-03-11"), days("2023-05-04", "2023-01-03")]
        rows = feeds.fetch_history_range("600519", date(2023, 1, 3), "2025-12-31")
        self.assertEqual(
            [r["date"] for r in rows], ["2023-01-03", "2023-05-04", "2024-03-11", "2025-12-31"]
        )
        self.assertEqual(rows[0]["volume"], 1200)
        self.assertNotIn("source", rows[0])
        self.assertTrue(
            get.call_args_list[0].args[0].endswith("sh600519,day,2024-01-02,2025-12-31,640,")
        )
        self.assertTrue(
            get.call_args_list[1].args[0].endswith("sh600519,day,2023-01-03,2024-01-01,640,")
        )
        self.sleep.assert_called_once_with(0.5)

    @patch.object(feeds, "get_text")
    def test_failed_page_does_not_splice_providers(self, get):
        get.side_effect = [
            days("2025-12-31"),
            feeds.FeedError("离线"),
            backup("2022-12-30", "2023-01-03", "2025-12-31", "2026-01-05"),
        ]
        rows = feeds.fetch_history_range("600519", "2023-01-03", "2025-12-31", include_source=True)
        self.assertEqual({row["source"] for row in rows}, {"新浪财经"})
        self.assertEqual(
            [(r["date"], r["volume"]) for r in rows], [("2023-01-03", 99), ("2025-12-31", 99)]
        )
        self.assertIn("scale=240", get.call_args.args[0])

    @patch.object(feeds, "get_text")
    def test_range_rejects_bad_pages_and_future_dates(self, get):
        for first in (
            days("2026-12-10", key="qfqday"),
            days("2026-12-10", symbol="sz000001"),
            days("2026-12-09"),
            days("2026-12-10", "2026-12-10"),
            days("2026-12-14"),
            days("2026-12-06"),
        ):
            get.side_effect = [first, "[]"]
            with self.assertRaises(feeds.FeedError):
                feeds.fetch_history_range("600519", "2026-12-10", "2026-12-10")
        self.assertFalse(feed_policy.enabled())

    @patch.object(feeds, "get_text")
    def test_inadequate_sina_depth_is_a_failure(self, get):
        with patch.object(feeds, "_SINA_RANGE_LIMIT", 2):
            get.side_effect = ["{}", backup("2026-12-10", "2026-12-11")]
            with self.assertRaises(feeds.FeedError):
                feeds.fetch_history_range("600519", "2026-01-05", "2026-12-11")

    @patch.object(feeds, "get_text")
    def test_eastmoney_opt_in_market_check_and_raw_prices(self, get):
        feed_policy.set_enabled(True)
        east = dict(market=1, code="600519", klines=["2026-12-10,9,10,11,8,20"])
        get.side_effect = ["{}", "[]", json.dumps(dict(data=east))]
        rows = feeds.fetch_history_range("600519", "2026-12-10", "2026-12-10")
        self.assertEqual(rows[0]["volume"], 2000)
        self.assertIn("fqt=0&beg=20261210&end=20261210", get.call_args.args[0])
        get.side_effect = ["{}", "[]", json.dumps(dict(data=dict(east, market=0)))]
        with self.assertRaises(feeds.FeedError):
            feeds.fetch_history_range("600519", "2026-12-10", "2026-12-10")

    @patch.object(feeds, "get_text")
    def test_no_request_malformed_dates_or_pre_cancel(self, get):
        for start, end in (
            (False, "2026-01-02"),
            ("20261211", "2026-12-11"),
            ("2026-12-11", "2026-12-14"),
            ("2026-12-11", "2026-12-10"),
            ("1989-12-31", "2026-12-11"),
        ):
            with self.assertRaises(ValueError):
                feeds.fetch_history_range("600519", start, end)
        event = threading.Event()
        event.set()
        with self.assertRaises(InterruptedError):
            feeds.fetch_history_range("600519", "2025-12-31", "2026-12-10", cancel=event)
        self.assertFalse(feeds.fetch_history_range("600519", "2026-12-05", "2026-12-06"))
        get.assert_not_called()

    @patch.object(feeds, "get_text")
    def test_cancel_between_pages_prevents_next_download(self, get):
        token = Mock()
        token.is_set.return_value = False
        token.wait.return_value = True
        get.return_value = days("2025-12-31")
        with self.assertRaises(InterruptedError):
            feeds.fetch_history_range("600519", "2020-12-31", "2025-12-31", cancel=token)
        token.wait.assert_called_once_with(0.5)
        self.assertEqual(get.call_count, 1)

    def test_retry_on_502_in_series_and_long_history(self):
        def attempt():
            return [HTTPError("https://example.org/", 502, "error", {}, None), reply(days("2026-12-10"))]

        self.opening.side_effect = attempt() + attempt()
        short = feeds.fetch_history("600519")
        long = feeds.fetch_history_range("600519", "2026-12-10", "2026-12-10")
        self.assertEqual(short, long)
        self.assertEqual(self.sleep.call_args_list, [call(1), call(1)])
        self.assertEqual(feed_policy.status()[0]["retries"], 2)
        self.assertIn(",day,,,150,", self.opening.call_args_list[0].args[0].full_url)


if __name__ == "__main__":
    unittest.main()
