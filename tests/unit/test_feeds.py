"""Offline provider contracts. No test makes a network request."""

import io
import json
import unittest
from datetime import datetime
from unittest.mock import patch

from radar.market import quotes as feeds


def tencent(symbol="sh600519", price="10", amount="10/18/18012"):
    fields = [""] * 38
    fields[1:7] = ["样本", symbol[2:], price, "9.8", "9.9", "18"]
    fields[30] = "20260327150102"
    fields[33:38] = ["11", "9", amount, "18", "1.8"]
    return f'v_{symbol}="{"~".join(fields)}";'


def sina(symbol):
    fields = ["样本", "9.9", "9.8", "10", "11", "9", "", "", "18", "180.3"]
    fields.extend([""] * 20 + ["2026-03-27", "15:01:02"])
    return f'var hq_str_{symbol}="{",".join(fields)}";'


def market(code):
    return dict(
        symbol="sh" + code,
        code=code,
        name="样本",
        trade="10",
        settlement="9.80",
        open="9.90",
        high="11",
        low="9",
        amount=180.3,
        volume=18,
        ticktime="15:01:02",
    )


class FeedTests(unittest.TestCase):
    def setUp(self):
        clock = patch.object(feeds, "now", return_value=datetime(2026, 3, 28, 10))
        self.addCleanup(clock.stop)
        clock.start()

    @patch("radar.market.quotes.urlopen")
    def test_gbk_quotes_and_units(self, opening):
        text = tencent() + tencent("bj920000", amount="") + tencent("sz000001")
        opening.return_value = io.BytesIO(text.encode("gb18030"))
        rows = feeds.fetch_quotes(["000001", "600519", "920000", "600519"])
        self.assertEqual([q["code"] for q in rows], ["000001", "600519", "920000"])
        self.assertEqual(
            rows[1],
            dict(
                code="600519",
                name="样本",
                price=10,
                prev=9.8,
                open=9.9,
                high=11,
                low=9,
                volume=1800,
                amount=18012,
                time="2026-03-27 15:01:02",
                source="腾讯证券",
            ),
        )
        self.assertEqual(rows[2]["amount"], 18000)
        self.assertGreater(opening.call_args.kwargs["timeout"], 0)
        self.assertEqual(
            opening.call_args.args[0].full_url, "https://qt.gtimg.cn/q=sz000001,sh600519,bj920000"
        )

    @patch("radar.market.quotes.get_text")
    def test_fallback_only_for_missing_and_invalid(self, get):
        get.side_effect = [
            tencent("sz000001") + tencent("sh000001", price="NaN"),
            sina("sh000001") + sina("sz399006") + sina("sh600519"),
        ]
        rows = feeds.fetch_quotes(["sh000001", "000001", "sz399006"])
        self.assertEqual(get.call_args.args[0], "https://hq.sinajs.cn/list=sh000001,sz399006")
        self.assertEqual([q["code"] for q in rows], ["sh000001", "000001", "sz399006"])
        self.assertEqual([q["volume"] for q in rows], [1800, 1800, 18])
        self.assertEqual(rows[-1]["source"], "新浪财经")

    @patch("radar.market.quotes.urlopen", side_effect=FileNotFoundError(2, "No such file or directory"))
    def test_missing_https_file_reports_local_problem(self, opening):
        with self.assertRaisesRegex(feeds.FeedError, "程序安装和证书配置") as caught:
            feeds.fetch_quotes(["600519"])
        self.assertNotIn("停牌", str(caught.exception))
        self.assertEqual(opening.call_count, 2)

    @patch("radar.market.quotes.urlopen", side_effect=TimeoutError("超时"))
    def test_network_error_is_explicit(self, opening):
        self.assertEqual(feeds.fetch_quotes([]), [])
        for bad in ("600519&x=2", "sh000002", "bad", "001"):
            with self.assertRaises(ValueError):
                feeds.fetch_quotes([bad])
        opening.assert_not_called()
        with self.assertRaisesRegex(feeds.FeedError, "超时"):
            feeds.fetch_quotes(["600519"])
        self.assertEqual(opening.call_count, 2)

    @patch("radar.market.quotes.get_text")
    def test_unusable_records_are_not_synthesized(self, get):
        get.side_effect = [
            tencent().replace("20260327", "20260230"),
            sina("sh600519").replace("180.3", "1e200"),
        ]
        with self.assertRaises(feeds.FeedError):
            feeds.fetch_quotes(["600519"])
        with self.assertRaises(ValueError):
            feeds.fetch_history("600519", True)
        self.assertEqual(get.call_count, 2)

    @patch("radar.market.quotes.get_text")
    def test_raw_daily_bars_in_order(self, get):
        rows = [
            ["2026-03-27", "9.9", "10", "11", "9", "18.000"],
            ["2026-03-26", "9", "9.8", "10", "8", "21"],
        ]
        get.return_value = json.dumps({"data": {"sh600519": {"day": rows}}})
        bars = feeds.fetch_history("600519", 2)
        self.assertTrue(get.call_args.args[0].endswith("sh600519,day,,,2,"))
        tagged = feeds.fetch_history("600519", 2, include_source=True)
        self.assertEqual(tagged, [dict(bar, source="腾讯证券") for bar in bars])
        self.assertEqual(bars[0]["date"], "2026-03-26")
        self.assertEqual(
            bars[1], dict(date="2026-03-27", open=9.9, close=10, high=11, low=9, volume=1800)
        )

    @patch("radar.market.quotes.get_text")
    def test_no_adjusted_substitution(self, get):
        rows = [["2026-03-27", "9", "9", "9", "9", "18"]]
        adjusted = json.dumps({"data": {"sh600519": {"qfqday": rows}}})
        raw = dict(day="2026-03-27", open="9.9", close="10", high="11", low="9", volume="1789")
        get.side_effect = [adjusted, json.dumps([raw])]
        bar = feeds.fetch_history("600519")[0]
        self.assertEqual((bar["close"], bar["volume"]), (10, 1789))
        get.side_effect = [adjusted, json.dumps([dict(raw, low="12")])]
        with self.assertRaises(feeds.FeedError):
            feeds.fetch_history("600519")

    @patch("radar.market.quotes.get_text")
    def test_intraday_cumulative_volume(self, get):
        ticks = ["0930 9.9 2 1980", "0931 10 6 5980", "0931 10.1 7 7000"]
        get.return_value = json.dumps({"data": {"sh600519": {"data": {"data": ticks}}}})
        self.assertEqual(
            feeds.fetch_intraday("600519"),
            [dict(time="09:30", price=9.9, volume=200), dict(time="09:31", price=10.1, volume=500)],
        )
        get.return_value = '{"data":{}}'
        self.assertEqual(feeds.fetch_intraday("600519"), [])
        get.return_value = "<html>error</html>"
        with self.assertRaises(feeds.FeedError):
            feeds.fetch_intraday("600519")
        ticks.append("0932 10.1 5 5000")
        get.return_value = json.dumps({"data": {"sh600519": {"data": {"data": ticks}}}})
        with self.assertRaises(feeds.FeedError):
            feeds.fetch_intraday("600519")

    @patch("radar.market.quotes.PAGE_SIZE", 2)
    @patch("radar.market.quotes.time.sleep")
    @patch("radar.market.quotes.get_text")
    def test_market_stream_keeps_dates_unknown(self, get, sleep):
        get.side_effect = [
            json.dumps([market("600001"), market("600002")]),
            json.dumps([market("600002"), market("600003")]),
            "[]",
        ]
        pages = feeds.iter_market()
        first = next(pages)
        self.assertEqual(get.call_count, 1)
        self.assertEqual((first[0]["time"], first[0]["ticktime"]), ("", "15:01:02"))
        self.assertEqual(first[0]["volume"], 18)
        self.assertEqual([q["code"] for q in next(pages)], ["600003"])
        self.assertIn("page=2", get.call_args.args[0])
        self.assertEqual(list(pages), [])
        sleep.assert_called()

    @patch("radar.market.quotes.PAGE_SIZE", 1)
    @patch("radar.market.quotes.time.sleep")
    @patch("radar.market.quotes.get_text")
    def test_repeated_page_fails_instead_of_looping(self, get, sleep):
        get.return_value = json.dumps([market("600519")])
        pages = feeds.iter_market()
        self.assertEqual(len(next(pages)), 1)
        with self.assertRaisesRegex(feeds.FeedError, "第 2 页"):
            next(pages)
