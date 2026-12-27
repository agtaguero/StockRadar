"""Offline rotation and market snapshot tests. Live requests are always mocked."""

import io
import json
import unittest
from datetime import datetime, timedelta, timezone
from threading import Event
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from radar.base.quote_fields import SECTORS
from radar.market import demo, sector_rotation
from radar.market.quotes import FeedError

DAY = "2025-12-17"


def quote(code, price, industry="测试", **values):
    q = dict(
        time=DAY + " 14:10:00",
        code=code,
        name="样本",
        volume=500,
        sector=industry,
        price=price,
        prev=100,
    )
    return {**q, **values}


def history(*prices):
    dates = ("2025-12-11", "2025-12-12", "2025-12-15", "2025-12-16", DAY, "2025-12-18")
    return [dict(date=d, close=p, volume=100) for d, p in zip(dates, prices) if p is not None]


class SectorTests(unittest.TestCase):
    def test_demo_coverage_and_local_tags(self):
        summary = sector_rotation.summarize(demo.quotes(), demo.history)
        self.assertEqual((summary["day"], summary["total"], summary["skipped"]), (DAY, 48, 4))
        self.assertEqual((summary["classified"], summary["themed"]), (48, 48))
        self.assertEqual((len(summary["sectors"]), len(summary["dates"])), (12, 20))
        self.assertEqual(summary["sectors"][0]["leader"], "603993")
        self.assertEqual(sum(s["count"] for s in summary["sectors"]), 48)
        self.assertGreater(sum(s["count"] for s in summary["themes"]), 48)
        for c, industry in SECTORS.items():
            self.assertEqual(sector_rotation.classify(c, "", "")[0], industry)
        self.assertEqual(sector_rotation.classify("300502", "", "")[0], "通信设备")
        self.assertIn("光通信", sector_rotation.classify("300502", "", "")[1])
        self.assertEqual(sector_rotation.classify("600519", "", " 自定义 ")[0], "自定义")
        self.assertEqual(sector_rotation.classify("600123", "", "煤炭")[0], "煤炭")
        self.assertTrue(summary["calendarVerified"])
        json.dumps(summary, allow_nan=False)

    def test_dated_filter_and_unclassified(self):
        quotes = [
            quote("600999", 120, time="2025-12-16 15:00:00"),
            quote("600519", 130, time=""),
            quote("000001", 120, volume=0),
            quote("000002", 111, prev=0),
            quote("000003", float("nan")),
            quote("sh000001", 100),
            quote("920001", 110),
            quote("600001", 95, time=DAY + " 12:00:00"),
            quote("600001", 101, "", name="不是可识别的银行"),
            quote("600002", 102, suspended=True),
        ]
        lookup = Mock()
        data = sector_rotation.summarize(quotes, lookup)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["unclassified"], 1)
        self.assertEqual(data["stocks"]["600001"]["change"], 1)
        self.assertEqual(data["sectors"], [])
        self.assertEqual(data["themes"], [])
        self.assertEqual(data["skipped"], 9)
        lookup.assert_not_called()
        empty = sector_rotation.summarize([], lookup)
        self.assertEqual((empty["day"], empty["dates"], empty["total"]), ("", [], 0))

    def test_equal_weight_and_positive_leaders_only(self):
        rows = [
            quote("600001", 99, "乙"),
            quote("600002", 100, "乙"),
            quote("600003", 104, amount=1e11),
            quote("600004", 101, amount=10),
            quote("600005", 102),
            quote("600006", 97),
            quote("600007", 100, "甲"),
        ]
        data = sector_rotation.summarize(rows, lambda _: [])
        best, flat, weakest = data["sectors"]
        self.assertEqual(best["change"], 1.0)
        self.assertEqual(best["up"], 3)
        self.assertEqual(best["leader"], "600003")
        self.assertEqual(best["followers"], ["600005", "600004"])
        self.assertEqual((best["streak"], best["streakFloor"]), (1, True))
        self.assertIsNone(flat["streak"])
        self.assertIsNone(weakest["leader"])
        self.assertFalse(weakest["followers"])
        self.assertEqual(weakest["streak"], 0)
        self.assertNotIn("net", best)
        self.assertNotIn("net", data["stocks"]["600003"])

    def test_adjacent_closes_and_hot_streak_exclude_current_and_future_bars(self):
        quotes = [quote("600001", 102), quote("600002", 102)]
        lookup = Mock(return_value=history(100, 96, 98, 100, 90, 200))
        result = sector_rotation.summarize(quotes, lookup)
        self.assertEqual(lookup.call_count, 2)
        self.assertEqual(result["dates"][-4:], ["2025-12-12", "2025-12-15", "2025-12-16", DAY])
        row = result["sectors"][0]
        self.assertEqual((row["streak"], row["streakFloor"]), (3, False))
        self.assertEqual(row["series"][-1]["change"], 2)
        self.assertAlmostEqual(row["series"][-2]["change"], 100 * (100 / 98 - 1), places=5)
        self.assertEqual(row["series"][-4]["change"], -4)

    def test_suspension_missing_or_unfinished_bar_stops_hot_streak(self):
        quotes = [quote("600001", 102), quote("600002", 102)]
        for edits in [dict(close=0), dict(volume=0), dict(finalized=False), dict(suspended=True)]:
            with self.subTest(edits=edits):
                bars = history(94, 96, 98, 100)
                bars[2].update(edits)
                row = sector_rotation.summarize(quotes, lambda _: bars)["sectors"][0]
                self.assertIsNone(row["series"][-2]["change"])
                self.assertIsNone(row["series"][-3]["change"])
                self.assertEqual((row["streak"], row["streakFloor"]), (1, True))
        bars = {"600001": history(94, 96, None, 100), "600002": history(94, 96, 98, 100)}
        row = sector_rotation.summarize(quotes, bars.get)["sectors"][0]
        self.assertEqual((row["streak"], row["streakFloor"]), (1, True))
        self.assertEqual(row["series"][-2]["count"], 1)

    def test_calendar_excludes_closed_days_and_csv_gaps(self):
        q = quote("600001", 101, source="本地 CSV", time="2025-10-09 15:00:00")
        bars = [dict(date="2025-09-29", close=100, volume=10)]
        self.assertEqual(sector_rotation.summarize([q], lambda _: bars)["total"], 0)
        bars.append(dict(date="2025-09-30", close=100, volume=10))
        data = sector_rotation.summarize([q], lambda _: bars)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["dates"][-2:], ["2025-09-30", "2025-10-09"])

    def test_classification_is_same_day_only(self):
        rows = [quote("600001", 103, ""), quote("600519", 97, "自定义")]
        market = dict(
            day=DAY,
            classifications={
                "600001": dict(sector="行业 X", themes=["概念 A", "概念 B"]),
                "600519": dict(sector="白酒Ⅱ", themes=["白酒", "概念 B"]),
            },
        )
        result = sector_rotation.summarize(rows, lambda _: [], market)
        self.assertEqual(result["classified"], 2)
        self.assertEqual(result["stocks"]["600519"]["sector"], "自定义")
        self.assertEqual(result["stocks"]["600519"]["themes"].count("白酒"), 1)
        shared = next(s for s in result["themes"] if s["name"] == "概念 B")
        self.assertEqual(shared["count"], 2)
        self.assertEqual(shared["change"], 0)
        old = sector_rotation.summarize(rows, lambda _: [], dict(market, day="2025-12-16"))
        self.assertEqual(old["unclassified"], 1)
        self.assertEqual(old["stocks"]["600001"]["themes"], [])
        combined = sector_rotation.summarize(rows, lambda _: [], dict(market, all=True))
        self.assertEqual(combined["stocks"]["600519"]["sector"], "白酒Ⅱ")


def flow(code="BK0475", net=-40000, stamp=DAY + " 15:39:57", **values):
    tz = timezone(timedelta(hours=8))
    tick = int(datetime.fromisoformat(stamp).replace(tzinfo=tz).timestamp())
    return dict(f12=code, f14="样本", f62=net, f124=tick, **values)


def response(*items):
    return io.BytesIO(json.dumps(dict(rc=0, data=dict(diff=items))).encode())


class FlowTests(unittest.TestCase):
    @patch("radar.market.sector_rotation.urlopen")
    def test_dated_net_amount_ratio_and_topics(self, opening):
        opening.return_value = response(
            flow(f184="-2.15"),
            flow("BK0428", 0, f184=0),
            flow("BK0473", 16000, f184="-"),
            flow("600519", "180000000", f100="白酒Ⅱ", f103="白酒,行业 X,行业 X, -,"),
            flow("000001", "-", f100="银行Ⅱ"),
            flow("600001", 22000),  # not requested
            flow("BK0420", 99000, stamp="2025-12-16 14:00:00"),
            flow("BK0421", 500, stamp=DAY + " 08:30:00"),
            flow("BK0422", "nan"),
            flow("BK0427", True),
        )
        result = sector_rotation.fetch_flows(
            DAY, ["600519", "000001", "600519", "000001&key=x", "sh000001"]
        )
        self.assertEqual(result["requested"], 2)
        self.assertEqual([s["net"] for s in result["rows"]], [16000, 0, -40000])
        self.assertEqual([s["ratio"] for s in result["rows"]], [None, 0, -2.15])
        self.assertEqual(result["rows"][0]["time"], DAY + " 15:39:57")
        self.assertEqual(result["stockFlows"]["600519"]["net"], 180000000)
        self.assertNotIn("000001", result["stockFlows"])
        self.assertEqual(result["classifications"]["000001"], dict(sector="银行Ⅱ", themes=[]))
        self.assertEqual(result["classifications"]["600519"]["themes"], ["白酒", "行业 X"])
        self.assertEqual(opening.call_count, 1)
        self.assertTrue(0 < opening.call_args.kwargs["timeout"] <= 5)
        request = opening.call_args.args[0]
        self.assertEqual(request.host, "push2delay.eastmoney.com")
        self.assertTrue(request.full_url.endswith("1.600519,0.000001"))
        self.assertNotIn("key=x", request.full_url)
        json.dumps(result, allow_nan=False)

    @patch("radar.market.sector_rotation.urlopen")
    def test_request_bound_and_partial_result(self, opening):
        opening.return_value = response(flow("600000", "-", f100="银行Ⅱ"))
        result = sector_rotation.fetch_flows(DAY, [str(600000 + i) for i in range(120)])
        self.assertEqual(result["requested"], 80)
        self.assertEqual(result["expected"], 65)
        self.assertFalse(result["stockFlows"])
        self.assertFalse(result["rows"])
        self.assertIn("600000", result["classifications"])
        self.assertNotIn("1.600080", opening.call_args.args[0].full_url)

    @patch("radar.market.sector_rotation.urlopen")
    def test_bad_day_or_payload_is_not_zero_flow(self, opening):
        for day in ("", "2025-10-01", "2025-12-13", "9999-12-31"):
            with self.assertRaises(FeedError):
                sector_rotation.fetch_flows(day)
        opening.assert_not_called()
        for value in (
            response(),
            response(flow(stamp="2025-12-16 15:30:00")),
            response(flow(net="-")),
            response(flow(net=float("inf"))),
            io.BytesIO(b"<html>error"),
            io.BytesIO(b'{"rc":0,"data":null}'),
            io.BytesIO(b"z" * (512 * 1024 + 1)),
        ):
            opening.return_value = value
            with self.assertRaises(FeedError):
                sector_rotation.fetch_flows(DAY)
        opening.side_effect = TimeoutError("timed out")
        with self.assertRaisesRegex(FeedError, "暂不可用"):
            sector_rotation.fetch_flows(DAY)


class BatchFlowTests(unittest.TestCase):
    def setUp(self):
        self.cancel = Mock()
        self.cancel.is_set.return_value = False
        self.cancel.wait.return_value = False
        self.progress = Mock()
        self.codes = [str(600000 + i) for i in range(500)]

    @patch("radar.market.sector_rotation.urlopen")
    def test_disjoint_batches_keep_good_pages_and_report_coverage(self, opening):
        opening.side_effect = [
            response(flow(), flow("600000", 1200, f100="银行Ⅱ")),
            TimeoutError("test"),
            response(flow("600160", 0, f103="概念一,概念二"), flow("600000", -1), flow("BK0428", 9999)),
        ]
        codes = self.codes[:161] + ["600160", "600000", "sh000001"]
        result = sector_rotation.fetch_all(DAY, codes, self.cancel, self.progress)
        self.assertTrue(result["all"])
        self.assertFalse(result["stoppedEarly"])
        self.assertEqual((result["requested"], result["target"], result["failedBatches"]), (161, 161, 1))
        self.assertEqual([s["code"] for s in result["rows"]], ["BK0475"])
        self.assertEqual(result["stockFlows"]["600000"]["net"], 1200)
        self.assertEqual(result["stockFlows"]["600160"]["net"], 0)
        self.assertEqual(result["classifications"]["600160"]["themes"], ["概念一", "概念二"])
        urls = [a.args[0].full_url.split("secids=")[1].split(",") for a in opening.call_args_list]
        self.assertEqual([len(batch) for batch in urls], [65 + 80, 80, 1])
        self.assertEqual(urls[0][65:] + urls[1] + urls[2], ["1." + c for c in self.codes[:161]])
        self.assertTrue(all(call.args[0] >= 0.6 for call in self.cancel.wait.call_args_list))
        self.assertEqual(self.cancel.wait.call_count, 2)
        self.assertIn("失败 1 批", self.progress.call_args.args[0])
        self.assertEqual(self.progress.call_count, 3)

    @patch("radar.market.sector_rotation.urlopen")
    def test_rate_limit_stops_immediately(self, opening):
        for code in (403, 429):
            with self.subTest(code=code):
                opening.reset_mock()
                opening.side_effect = [
                    response(flow(), flow("600000")),
                    HTTPError("https://example.org", code, "test", {}, None),
                ]
                result = sector_rotation.fetch_all(DAY, self.codes, self.cancel, self.progress)
                self.assertEqual(opening.call_count, 2)
                self.assertTrue(result["stoppedEarly"])
                self.assertEqual(result["requested"], 160)
                self.assertIn(str(code), result["stopReason"])
                self.assertIn("600000", result["stockFlows"])

    @patch("radar.market.sector_rotation.urlopen")
    def test_repeated_failures_are_bounded(self, opening):
        opening.side_effect = TimeoutError("test")
        with self.assertRaisesRegex(FeedError, "失败 3 批"):
            sector_rotation.fetch_all(DAY, self.codes, self.cancel, self.progress)
        self.assertEqual(opening.call_count, 3)

    @patch("radar.market.sector_rotation.urlopen")
    def test_cancel_before_or_between_requests(self, opening):
        event = Event()
        event.set()
        with self.assertRaises(InterruptedError):
            sector_rotation.fetch_all(DAY, self.codes, event, self.progress)
        opening.assert_not_called()
        self.cancel.wait.return_value = True
        opening.return_value = response(flow(), flow("600000"))
        with self.assertRaises(InterruptedError):
            sector_rotation.fetch_all(DAY, self.codes, self.cancel, self.progress)
        self.assertEqual(opening.call_count, 1)
