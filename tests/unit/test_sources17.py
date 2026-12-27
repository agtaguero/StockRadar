"""Offline verification of the optional third provider and public diagnostics."""

import io
import json
import ssl
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from radar.base import timing
from radar.market import crosscheck, feed_policy
from radar.market import quotes as feeds

CLOCK = datetime(2026, 12, 12, 9)
STAMP = int(datetime(2026, 12, 11, 15, 1, tzinfo=timing.CST).timestamp())


def single(**changes):
    data = dict(
        f43=10, f44=11, f45=8, f46=9.5, f47=25, f48=25000, f57="000001", f58="上证指数", f60=9, f86=STAMP
    )
    return json.dumps({"rc": 0, "data": {**data, **changes}})


def quote(symbol="sh000001"):
    fields = [""] * 38
    fields[1:7] = ["样本", symbol[2:], "10", "9", "9.5", "25"]
    fields[30] = "20261211150000"
    fields[33:38] = ["11", "8", "10/25/25000", "25", "2.5"]
    return f'v_{symbol}="{"~".join(fields)}";'


def sina():
    fields = ["样本", "9.5", "9", "10", "11", "8", "", "", "25", "25000"]
    fields.extend([""] * 20 + ["2026-12-11", "15:00:00"])
    return f'var hq_str_sh000001="{",".join(fields)}";'


class ThirdSource(unittest.TestCase):
    def setUp(self):
        for item in (
            patch.object(feed_policy, "_enabled", True),
            patch.dict(feed_policy._health, clear=True),
            patch.dict(feed_policy._paused, clear=True),
            patch.dict(feeds._prefer_sina_until, clear=True),
            patch.object(feeds, "now", return_value=CLOCK),
            patch.object(timing, "now", return_value=CLOCK),
        ):
            item.start()
            self.addCleanup(item.stop)

    @patch.object(feeds, "get_text")
    def test_disabled_and_first_success_no_extra_requests(self, get):
        feed_policy.set_enabled(False)
        self.assertFalse(feed_policy.status()[2]["enabled"])
        get.side_effect = [feeds.FeedError("超时"), "{}", quote()]
        with self.assertRaises(feeds.FeedError):
            feeds.fetch_quotes(["sh000001"])
        self.assertEqual(get.call_count, 2)
        feed_policy.set_enabled(True)
        self.assertEqual(feeds.fetch_quotes(["sh000001"])[0]["source"], "腾讯证券")
        self.assertEqual(get.call_count, 3)
        self.assertEqual(feed_policy.status()[2]["state"], "未检测")
        with self.assertRaises(ValueError):
            feed_policy.set_enabled("False")

    @patch.object(feeds, "get_text")
    def test_partial_and_old_quotes_only_requery_missing(self, get):
        get.side_effect = [
            quote("sz000001") + quote().replace("20261211", "20261210"),
            feeds.FeedError("超时"),
            single(),
        ]
        rows = feeds.fetch_quotes(["sh000001", "000001", "sh000001"])
        self.assertIn("stock/get?secid=1.000001&", get.call_args.args[0])
        self.assertNotIn("0.000001", get.call_args.args[0])
        self.assertEqual([r["source"] for r in rows], ["东方财富", "腾讯证券"])
        self.assertEqual(
            rows[0],
            dict(
                code="sh000001",
                name="上证指数",
                source="东方财富",
                price=10,
                high=11,
                low=8,
                prev=9,
                open=9.5,
                volume=2500,
                amount=25000,
                time="2026-12-11 15:01:00",
            ),
        )
        self.assertEqual(feed_policy.status()[1]["error"], "超时")

    @patch.object(feeds, "get_text")
    def test_batch_combines_market_and_code(self, get):
        row = dict(
            f2=10,
            f5=25,
            f6=25000,
            f12="000001",
            f13=1,
            f14="指数",
            f15=11,
            f16=8,
            f17=9.5,
            f18=9,
            f124=STAMP,
        )
        items = [dict(row, f13=0, f14="股票"), row, dict(row, f12="600519", f2="-")]
        get.side_effect = ["", "", json.dumps({"data": {"diff": items}})]
        result = feeds.fetch_quotes(["sh000001", "000001", "600519"])
        self.assertEqual([r["name"] for r in result], ["指数", "股票"])
        self.assertIn("secids=1.000001,0.000001,1.600519", get.call_args.args[0])
        self.assertEqual(get.call_count, 3)

    @patch.object(feeds, "get_text")
    def test_invalid_wrong_code_or_time_not_replaced_with_local_time(self, get):
        for changes in (
            {"f57": "600519"},
            {"f86": STAMP + 86400},
            {"f86": None},
            {"f86": STAMP + 3 * 86400},
            {"f43": "NaN"},
            {"f44": 8.5},
        ):
            with self.subTest(changes=changes), self.assertRaises(feeds.FeedError):
                get.side_effect = ["", "", single(**changes)]
                feeds.fetch_quotes(["sh000001"])

    @patch.object(feeds, "get_text")
    def test_single_unadjusted_daily_series(self, get):
        data = dict(
            market=1, code="600519", klines=["2026-12-11,9.5,10,11,8,25", "2026-12-10,9.5,9,11,8,12"]
        )
        get.side_effect = [feeds.FeedError("超时"), "[]", json.dumps({"data": data})]
        bars = feeds.fetch_history("600519", 2)
        self.assertIn("secid=1.600519&klt=101&fqt=0", get.call_args.args[0])
        self.assertEqual([b["date"] for b in bars], ["2026-12-10", "2026-12-11"])
        self.assertEqual(
            bars[-1], dict(date="2026-12-11", open=9.5, high=11, low=8, close=10, volume=2500)
        )
        self.assertEqual(feed_policy.status()[2]["kind"], "日线")
        for invalid in (dict(data, market=0), dict(data, klines=["2026-12-12,9.5,10,11,8,25"])):
            get.side_effect = ["{}", "[]", json.dumps({"data": invalid})]
            with self.assertRaisesRegex(feeds.FeedError, "东方财富"):
                feeds.fetch_history("600519", 2)

    @patch.object(feeds, "get_text")
    def test_manual_pairs_and_minutes_stay_two_source(self, get):
        get.side_effect = ["", "", '{"data":{}}', "[]"]
        self.assertIsNone(feeds.fetch_quote_pairs(["sh000001"])[0][0]["sina"])
        self.assertFalse(feeds.fetch_intraday("600519"))
        self.assertEqual(get.call_count, 4)
        self.assertEqual(feed_policy.status()[2]["state"], "未检测")

    @patch.object(feeds, "get_text")
    def test_diagnostics_fixed_public_symbol_independent_sources(self, get):
        feed_policy.set_enabled(False)
        get.side_effect = [quote(), sina(), single(f43=9.9)]
        report = crosscheck.diagnose()
        self.assertIn("腾讯证券 / 新浪财经 · 一致", report)
        self.assertIn("新浪财经 / 东方财富 · 价格冲突", report)
        self.assertEqual(get.call_count, 3)
        self.assertTrue(
            all("000001" in c.args[0] and c.args[0].startswith("https://") for c in get.call_args_list)
        )
        self.assertFalse(feed_policy.enabled())
        self.assertFalse(feeds._prefer_sina_until)

    @patch.object(feeds, "urlopen")
    def test_cert_error_and_rate_limit(self, opening):
        error = HTTPError("https://example.com", 429, "限流", {"Retry-After": "120"}, None)
        opening.side_effect = [URLError(ssl.SSLCertVerificationError("无效")), io.BytesIO(b""), error]
        with patch("radar.market.feed_policy.time.monotonic", return_value=100) as ticks:
            report = crosscheck.diagnose()
            self.assertIn("HTTPS 证书验证失败", report)
            self.assertIn("无法判断一致性", report)
            self.assertEqual(feed_policy.status()[2]["state"], "暂停请求")
            ticks.return_value = 219
            with self.assertRaisesRegex(feeds.FeedError, "限流"):
                feeds.quote_page(["sh000001"], 2)
            self.assertEqual(opening.call_count, 3)
            ticks.return_value = 220
            opening.side_effect = [io.BytesIO(single().encode())]
            self.assertIn("sh000001", feeds.quote_page(["sh000001"], 2))
            self.assertEqual(feed_policy.status()[2]["state"], "可用")

    def test_snapshots_do_not_alias_and_concurrent_counts_are_exact(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda i: feed_policy.observe(0, "报价", lambda: i % 2), range(200)))
        copy = feed_policy.status()[0]
        self.assertEqual((copy["successes"], copy["failures"]), (100, 100))
        self.assertGreaterEqual(copy["latency_ms"], 0)
        copy["successes"] = 0
        self.assertEqual(feed_policy.status()[0]["successes"], 100)
        json.dumps(feed_policy.status(), allow_nan=False)


if __name__ == "__main__":
    unittest.main()
