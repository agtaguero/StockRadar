"""Dual-source checks with synthetic raw HTTP responses and a fixed Beijing clock."""

import json
import unittest
from datetime import datetime
from unittest.mock import call, patch
from urllib.error import HTTPError

from radar.market import crosscheck
from radar.market import quotes as feeds


def tencent(symbol="sh600519", stamp="2026-12-11 15:00:00", price="10", volume="25"):
    fields = [""] * 38
    fields[1:7] = ["样本", symbol[2:], price, "9", "9.5", volume]
    fields[30] = datetime.fromisoformat(stamp).strftime("%Y%m%d%H%M%S")
    fields[33:38] = ["11", "8", "10/25/25000", "25", "2.5"]
    return f'v_{symbol}="{"~".join(fields)}";'


def sina(symbol="sh600519", stamp="2026-12-11 15:00:00", price="10", volume="2500"):
    fields = ["样本", "9.5", "9", price, "11", "8", "", "", volume, "25000"]
    fields.extend([""] * 20 + stamp.split())
    return f'var hq_str_{symbol}="{",".join(fields)}";'


class OfflineFeeds(unittest.TestCase):
    def setUp(self):
        def start(patcher):
            self.addCleanup(patcher.stop)
            return patcher.start()

        start(patch.dict(feeds._prefer_sina_until, clear=True))
        self.get = start(patch.object(feeds, "get_text"))
        self.now = start(patch.object(crosscheck, "now", return_value=datetime(2026, 12, 12, 10)))
        self.clock = start(patch.object(feeds, "now", return_value=self.now.return_value))


class ManualCheck(OfflineFeeds):
    def test_distinct_sources_request_order_and_categories(self):
        self.get.side_effect = [
            tencent("sh000001", stamp="2026-12-11 16:14:27", price="10.01")
            + tencent("sz000001")
            + tencent("sh600276")
            + tencent("sh600519", price="NaN")
            + tencent("sh601899", stamp="2026-12-10 15:00:00"),
            sina("sh000001", stamp="2026-12-11 15:43:57", price="10.005")
            + sina("sz000001", price="10.01")
            + sina("sh600276", stamp="2026-12-10 15:00:00")
            + sina("sh600519")
            + sina("sh601899", stamp="2026-12-10 15:00:00"),
        ]
        codes = ["sh000001", "000001", "600276", "600519", "601899"]
        result = crosscheck.check([*codes, "SH600519"])
        self.assertEqual(self.get.call_count, 2)
        self.assertIn("qt.gtimg.cn", self.get.call_args_list[0].args[0])
        self.assertIn("hq.sinajs.cn", self.get.call_args_list[1].args[0])
        self.assertTrue(
            all(
                call.args[0].endswith("sh000001,sz000001,sh600276,sh600519,sh601899")
                for call in self.get.call_args_list
            )
        )
        rows = result["rows"]
        self.assertEqual([r["code"] for r in rows], codes)
        self.assertEqual([r["status"] for r in rows], ["一致", "价格冲突", "日期冲突", "缺失", "过期"])
        self.assertEqual(
            [result[k] for k in ("total", "matched", "conflicts", "missing", "delayed")], [5, 1, 2, 1, 1]
        )
        self.assertEqual(rows[0]["tencent"]["source"], "腾讯证券")
        self.assertEqual(rows[0]["sina"]["source"], "新浪财经")
        self.assertEqual(rows[0]["sina"]["price"], 10.005)
        self.assertIsNone(rows[3]["tencent"])
        self.assertIn("腾讯", rows[3]["reason"])
        self.assertEqual(result["checked"], "2026-12-12 10:00:00")
        json.dumps(result, allow_nan=False)

    def test_skew_expiry_and_the_closing_bell(self):
        for clock, left, right, status in (
            ("10:00:00", "09:59:45", "10:00:00", "价格冲突"),
            ("10:00:00", "09:59:44", "10:00:00", "时间差"),
            ("10:00:00", "09:56:40", "09:56:39", "过期"),
            ("10:00:00", "10:00:01", "10:00:00", "过期"),
            ("15:00:03", "14:59:59", "15:00:02", "时间差"),
            ("17:00:00", "15:00:00", "16:30:00", "价格冲突"),
        ):
            with self.subTest(clock=clock, left=left):
                prefix = "2026-12-11 "
                self.now.return_value = datetime.fromisoformat(prefix + clock)
                self.get.side_effect = [
                    tencent(stamp=prefix + left),
                    sina(stamp=prefix + right, price="9.8"),
                ]
                result = crosscheck.check(["600519"])
                self.assertEqual(result["rows"][0]["status"], status)
                self.assertEqual(result["delayed"], int(status in ("时间差", "过期")))

    def test_two_stale_holiday_quotes_never_pass(self):
        self.now.return_value = datetime(2026, 2, 23, 16)
        for stamp, volume, expected in (
            ("2026-02-23 15:00:00", "5", "过期"),
            ("2026-02-13 15:00:00", "0", "过期"),
            ("2026-02-13 15:00:00", "5", "一致"),
        ):
            self.get.side_effect = [tencent(stamp=stamp, volume=volume), sina(stamp=stamp)]
            self.assertEqual(crosscheck.check(["600519"])["rows"][0]["status"], expected)

    @patch.object(feeds, "PAGE_SIZE", 1)
    @patch("radar.market.quotes.time.sleep")
    def test_partial_failure_keeps_rows_and_does_not_cancel_next_batch(self, sleep):
        self.get.side_effect = [feeds.FeedError("离线"), sina(), tencent("sz000001"), sina("sz000001")]
        result = crosscheck.check(["600519", "000001"])
        self.assertEqual((result["matched"], result["missing"]), (1, 1))
        self.assertIn("腾讯证券第 1 批", result["errors"][0])
        self.assertIsNone(result["rows"][0]["tencent"])
        self.assertEqual(result["rows"][0]["sina"]["price"], 10)
        self.assertFalse(feeds._prefer_sina_until)
        sleep.assert_called_once()

    def test_both_sources_unavailable_and_invalid_input(self):
        self.assertEqual(crosscheck.check([])["total"], 0)
        with self.assertRaises(ValueError):
            crosscheck.check(["600519", "000001&bad"])
        self.get.assert_not_called()
        self.get.side_effect = feeds.FeedError("连接失败")
        result = crosscheck.check(["600519", "000001"])
        self.assertEqual((result["missing"], len(result["errors"])), (2, 2))
        self.assertTrue(all(r["status"] == "缺失" for r in result["rows"]))
        self.assertEqual(self.get.call_count, 2)


class AutomaticFailover(OfflineFeeds):
    def test_weekend_only_queries_stale_symbols_again(self):
        self.get.side_effect = [
            tencent("sz000001")
            + tencent(stamp="2026-12-10 15:02:00")
            + tencent("sh000001", stamp="2026-12-11 14:59:59"),
            sina() + sina("sh000001"),
        ]
        rows = feeds.fetch_quotes(["000001", "600519", "sh000001"])
        self.assertEqual([q["source"] for q in rows], ["腾讯证券", "新浪财经", "新浪财经"])
        self.assertEqual(self.get.call_args.args[0], "https://hq.sinajs.cn/list=sh600519,sh000001")
        self.assertFalse(feeds._prefer_sina_until)

    def test_long_holiday_and_market_close_never_replace_a_valid_close_with_stale_data(self):
        for clock in (datetime(2026, 2, 23, 10), datetime(2026, 2, 13, 16)):
            self.clock.return_value = clock
            self.get.side_effect = [
                tencent(stamp="2026-02-13 15:01:00", volume="0"),
                sina(stamp="2026-02-13 15:00:05"),
            ]
            self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "新浪财经")
            self.get.side_effect = [tencent(stamp="2026-02-13 14:59:00"), feeds.FeedError("超时")]
            self.assertEqual(feeds.fetch_quotes(["600519"])[0]["time"], "2026-02-13 14:59:00")
            self.get.side_effect = [
                tencent(stamp="2026-02-24 15:00:00"),
                sina(stamp="2026-02-12 15:00:00"),
            ]
            self.assertEqual(feeds.fetch_quotes(["600519"])[0]["time"], "2026-02-12 15:00:00")

    def test_pre_open_auction_is_not_overwritten_by_previous_close(self):
        self.clock.return_value = datetime(2026, 12, 14, 9, 27)
        self.get.return_value = tencent(stamp="2026-12-14 09:26:00")
        self.assertEqual(feeds.fetch_quotes(["600519"])[0]["time"], "2026-12-14 09:26:00")
        self.get.assert_called_once()

    @patch("radar.market.quotes.time.monotonic", return_value=500)
    def test_short_lived_priority_change_does_not_affect_manual_check(self, monotonic):
        self.get.side_effect = [feeds.FeedError("超时"), sina(), sina(), tencent(), sina(), tencent()]
        self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "新浪财经")
        self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "新浪财经")
        self.assertEqual(self.get.call_count, 3)
        self.assertEqual(crosscheck.check(["600519"])["matched"], 1)
        self.assertEqual(self.get.call_count, 5)
        monotonic.return_value += feeds._RETRY_AFTER
        self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "腾讯证券")
        self.assertEqual(self.get.call_count, 6)

    def test_holiday_record_falls_back_for_the_affected_code_only(self):
        self.get.side_effect = [
            tencent("sz000001") + tencent(stamp="2026-10-05 15:00:00"),
            sina(),
        ]
        rows = feeds.fetch_quotes(["000001", "600519"])
        self.assertEqual([q["source"] for q in rows], ["腾讯证券", "新浪财经"])
        self.assertEqual(self.get.call_args.args[0], "https://hq.sinajs.cn/list=sh600519")
        self.assertFalse(feeds._prefer_sina_until)

    def test_unsuccessful_backup_does_not_change_priority(self):
        self.get.side_effect = [feeds.FeedError("超时"), sina(stamp="2026-10-05 15:00:00"), tencent()]
        with self.assertRaises(feeds.FeedError):
            feeds.fetch_quotes(["600519"])
        self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "腾讯证券")
        self.assertEqual(self.get.call_count, 3)

    def test_invalid_daily_date_and_series_specific_priority(self):
        invalid = json.dumps({"data": {"sh600519": {"day": [["2026-10-02", 9, 10, 11, 8, 100]]}}})
        valid = json.dumps([dict(day="2026-09-30", open=9, close=10, high=11, low=8, volume=100)])
        self.get.side_effect = [invalid, valid, feeds.FeedError("超时"), valid, valid, tencent()]
        for _ in range(3):
            self.assertEqual(feeds.fetch_history("600519")[0]["date"], "2026-09-30")
        self.assertEqual(self.get.call_count, 5)
        self.assertEqual(feeds.fetch_quotes(["600519"])[0]["source"], "腾讯证券")

    def test_sina_minute_backup_uses_only_the_latest_day_and_per_bar_shares(self):
        backup = [
            dict(day="2026-12-10 15:00:00", close="9", volume="99"),
            dict(day="2026-12-11 09:32:00", close="10.1", volume="5"),
            dict(day="2026-12-11 09:31:00", close="10", volume="400"),
        ]
        self.get.side_effect = ['{"data":{}}', json.dumps(backup)]
        self.assertEqual(
            feeds.fetch_intraday("600519"),
            [dict(time="09:31", price=10, volume=400), dict(time="09:32", price=10.1, volume=5)],
        )
        self.assertIn("scale=1&", self.get.call_args.args[0])


class MarketPages(unittest.TestCase):
    @patch.object(feeds, "PAGE_SIZE", 1)
    @patch("radar.market.quotes.time.sleep")
    @patch.object(feeds, "get_text")
    def test_transient_error_resumes_on_the_same_page_once(self, get, sleep):
        def page(code):
            quote = dict(
                code=code,
                symbol="sh" + code,
                name="样本",
                trade=10,
                settlement=10,
                open=9,
                high=11,
                low=8,
                volume=100,
                amount=1000,
            )
            return json.dumps([quote])

        get.side_effect = [page("600001"), feeds.FeedError("超时"), page("600002"), "[]"]
        self.assertEqual([batch[0]["code"] for batch in feeds.iter_market()], ["600001", "600002"])
        self.assertEqual(get.call_count, 4)
        self.assertEqual(get.call_args_list[1], get.call_args_list[2])
        self.assertIn("page=2", get.call_args_list[2].args[0])
        self.assertEqual(sleep.call_args_list, [call(0.5), call(1.5), call(0.5)])

    @patch("radar.market.quotes.time.sleep")
    @patch.object(feeds, "urlopen")
    def test_error_limit_does_not_retry_rate_limits_or_denied_access(self, opening, sleep):
        for status, attempts in ((403, 1), (429, 1), (408, 2), (503, 2)):
            with self.subTest(status=status):
                opening.reset_mock()
                sleep.reset_mock()
                opening.side_effect = HTTPError("https://example.com/", status, "失败", {}, None)
                with self.assertRaisesRegex(feeds.FeedError, "第 1 页"):
                    next(feeds.iter_market())
                self.assertEqual(opening.call_count, attempts)
                self.assertEqual(sleep.call_count, attempts - 1)
