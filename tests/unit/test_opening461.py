"""Replay market transitions, partial and erroneous quotes without a live connection."""

import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from radar.app.core import Core
from radar.app.web_bridge import Bridge
from radar.base import timing
from radar.base.preferences import DEFAULTS
from radar.market import crosscheck, opening
from radar.market import feed_health as health25
from radar.market import feed_policy as sources17
from radar.market import quotes as feeds
from radar.strategy import session_factors as factors15
from tests.support.opening_samples461 import at, bar, wire


class Quotes(unittest.TestCase):
    def setUp(self):
        self.clock = at("09:19:30")
        self.get = self.enterContext(patch.object(feeds, "get_text"))
        self.enterContext(patch.dict(sources17._paused, clear=True))
        self.enterContext(patch.dict(sources17._health, clear=True))
        self.enterContext(patch.dict(feeds._prefer_sina_until, clear=True))
        self.enterContext(patch.object(sources17, "_enabled", False))
        for m in (timing, feeds):
            self.enterContext(patch.object(m, "now", side_effect=lambda: self.clock))

    def collect(self, *responses, codes=("600519",)):
        self.get.side_effect = responses
        p = {}
        actual = feeds.fetch_quotes(list(codes), preview=p)
        return actual, p

    def test_overnight_prev_field_without_fake_stamp(self):
        self.clock = at("08:55:00")
        rows, refs = self.collect(wire(stamp="08:53:00"))
        self.assertEqual(rows, [])
        self.assertEqual(refs["600519"]["prev"], 10.2)
        self.assertNotIn("indicative", refs["600519"])
        self.assertNotIn("price", refs["600519"])

    def test_two_sources_independently_preserve_info_with_no_trade(self):
        for i in (0, 1):
            self.get.side_effect = None
            self.get.return_value = wire(sina=i)
            page = feeds.quote_page(["sh600519"], i, clock=self.clock)
            self.assertFalse(page)
            item = page.references["sh600519"]
            self.assertEqual((item["prev"], item["indicative"]), (10.2, 10.3))
            self.assertEqual(item["source"], sources17.NAMES[i])
            self.assertFalse({"volume", "price", "open", "amount", "high", "low"}.intersection(item))
            info = sources17.status()[i]
            self.assertEqual((info["state"], info["successes"], info["failures"]), ("盘前参考", 1, 0))

    def test_quote_only_callers_never_receive_indications(self):
        self.get.side_effect = [wire(), wire(sina=True)]
        with self.assertRaisesRegex(feeds.FeedError, "集合竞价"):
            feeds.fetch_quotes(["600519"])
        self.assertTrue(all(not r["failures"] for r in sources17.status()))

    def test_distinguish_index_stock_and_partial_routing(self):
        rows, p = self.collect(
            wire("sh000001") + wire("sz000001") + wire(ask="10.31"),
            wire(sina=True),
            codes=("sh000001", "000001", "600519", "000001"),
        )
        self.assertFalse(rows)
        self.assertEqual(set(p), {"sh000001", "000001", "600519"})
        self.assertNotIn("indicative", p["sh000001"])
        self.assertEqual(p["000001"]["source"], "腾讯证券")
        self.assertEqual(p["600519"]["source"], "新浪财经")
        self.assertEqual(self.get.call_args.args[0], feeds._QUOTES[1] + "sh600519")

    def test_preserve_price_reference_when_bids_invalid_or_old(self):
        for opts in (
            dict(ask="10.40"),
            dict(bid="NaN"),
            dict(ask="inf"),
            dict(stamp="09:15:00"),
            dict(stamp="09:14:59"),
            dict(bid="0", ask="0"),
        ):
            with self.subTest(opts):
                rows, p = self.collect(wire(**opts), feeds.FeedError("网络或连接异常"))
                self.assertFalse(rows)
                self.assertEqual(p["600519"]["prev"], 10.2)
                self.assertNotIn("indicative", p["600519"])

    def test_reject_invalid_mismatched_and_future_responses(self):
        for raw in (
            wire(stamp="09:19:31"),
            wire().replace("20261214", "20261211"),
            wire().replace("~600519~", "~000001~"),
            wire("sz000001"),
            wire(prev="NaN"),
            wire(prev="-1"),
            wire(prev="inf"),
            wire(volume="5"),
            wire(matched=True),
            wire().replace("~0~0~10.30/", "~0~1~10.30/", 1),
        ):
            with self.subTest(raw[:58]), self.assertRaises(feeds.FeedError):
                self.collect(raw, "")

    def test_skip_only_empty_today_bar_before_opening(self):
        prior = ["2026-12-11", 10.1, 10.2, 10.3, 10, 100]
        today = ["2026-12-14", 0, 0, 0, 0, 0]
        bars = feeds.daily_bars([prior, today], False)
        self.assertEqual([b["date"] for b in bars], ["2026-12-11"])
        with self.assertRaises(ValueError):
            feeds.daily_bars([today], False)
        with self.assertRaises(ValueError):
            feeds.daily_bars([prior, [*today[:5], 1]], False)
        self.clock = at("09:31")
        with self.assertRaises(ValueError):
            feeds.daily_bars([prior, today], False)

    def test_manual_pair_reports_references_without_treating_them_as_live_or_expired(self):
        with (
            patch.object(crosscheck, "now", side_effect=lambda: self.clock),
            patch.dict(health25._cross, clear=True),
        ):
            for stamp, matched in (("09:19:25", False), ("09:25:13", True)):
                self.clock = at(stamp)
                self.get.side_effect = [
                    wire(stamp=stamp, matched=matched, sina=i) for i in (False, True)
                ]
                result = health25.crosscheck(["600519"])
                self.assertEqual(result["rows"][0]["status"], "盘前参考")
                self.assertEqual((result["delayed"], result["matched"], result["preopen"]), (0, 0, 1))
                self.assertEqual(set(result["rows"][0]["references"]), {"tencent", "sina"})
                self.assertNotIn("600519", health25.report())
            self.get.side_effect = [wire(stamp=stamp, matched=True), ""]
            result = health25.crosscheck(["600519"])
            self.assertEqual(result["missing"], 1)
            self.assertIn("新浪财经", result["rows"][0]["reason"])

    def test_only_identical_live_timestamp_reported_as_price_conflict(self):
        self.clock = at("10:00:05")
        for stamp, label in (("10:00:03", "采样时点不同"), ("10:00:01", "价格冲突")):
            self.get.side_effect = [
                wire("sh000001", "10:00:01", matched=True),
                wire("sh000001", stamp, matched=True, sina=True, price="10.31"),
                feeds.FeedError("超时"),
            ]
            self.assertIn("腾讯证券 / 新浪财经 · " + label, crosscheck.diagnose())

    def test_diagnostic_distinguishes_indication_transport_and_missing(self):
        self.get.side_effect = [wire("sh000001"), "", feeds.FeedError("网关 HTTP 502")]
        report = crosscheck.diagnose()
        self.assertIn("尚无开盘成交", report)
        self.assertIn("缺少有效报价", report)
        self.assertIn("HTTP 502", report)
        self.assertNotIn("已过期", report)
        self.assertEqual([x["state"] for x in sources17.status()], ["盘前参考", "数据缺失", "异常"])
        self.assertFalse(sources17.enabled())

    def test_earlier_indication_expires_and_does_not_hide_real_match(self):
        _, p = self.collect(wire())
        self.assertIn("indicative", opening.visible(p["600519"], at("09:21:24")))
        self.assertNotIn("indicative", opening.visible(p["600519"], at("09:21:25")))
        self.clock = at("09:25:15")
        first = wire(stamp="09:24:58")
        last = wire(stamp="09:25:03", matched=True, sina=True)
        rows, new = self.collect(first, last)
        self.assertEqual(rows, [])
        self.assertEqual(new["600519"]["matched"], 10.3)
        opening.merge(p, new["600519"], self.clock)
        self.assertNotIn("indicative", p["600519"])
        self.assertEqual(p["600519"]["source"], "新浪财经")
        self.assertIsNone(opening.visible(p["600519"], at("09:30:00")))
        self.assertIsNone(opening.visible(p["600519"], self.clock + timedelta(days=1)))
        # The independently enabled auction archive can still verify positive-volume trades.
        self.get.side_effect = [first, last]
        official = feeds.fetch_quotes(["600519"])
        self.assertEqual(official[0]["volume"], 2100)
        self.assertFalse(timing.fresh(official[0], self.clock))

    def test_no_match_for_missing_amount_or_price_disagreement(self):
        self.clock = at("09:28:30")
        raw = wire(stamp="09:25:03", matched=True)
        for altered in (
            raw.replace("/21630", "/0"),
            raw.replace("~10.30~10.30~10.30/", "~10.40~10.30~10.30/"),
            wire(stamp="09:25:00", matched=True, volume="0"),
        ):
            with self.subTest(altered):
                rows, p = self.collect(altered, "")
                self.assertFalse(rows)
                self.assertNotIn("matched", p["600519"])

    def test_session_boundary_never_promotes_an_auction_timestamp(self):
        self.clock = at("09:30:06")
        old = wire(stamp="09:25:03", matched=True)
        live = wire(stamp="09:30:01", matched=True, sina=True)
        rows, p = self.collect(old, live)
        self.assertEqual(p, {})
        self.assertEqual(rows[0]["source"], "新浪财经")
        self.assertTrue(timing.fresh(rows[0], self.clock))
        self.assertEqual(sources17.status()[0]["state"], "时效不符")
        with self.assertRaises(feeds.FeedError):
            self.collect(old, feeds.FeedError("超时"))

    def test_real_previous_close_and_today_indication_can_coexist(self):
        prior = wire(stamp="15:00:08", matched=True).replace("20261214", "20261211")
        rows, p = self.collect(prior, wire(sina=True))
        self.assertEqual(rows[0]["time"], "2026-12-11 15:00:08")
        self.assertIn("indicative", p["600519"])

    def test_no_matching_price_from_index_or_unsolicited_code(self):
        self.get.side_effect = [wire("sh000001") + wire("sh600519")]
        p = {}
        self.assertEqual(feeds.fetch_quotes(["sh000001"], preview=p), [])
        self.assertEqual(set(p), {"sh000001"})
        self.assertNotIn("indicative", p["sh000001"])


class Fallback(unittest.TestCase):
    def test_gateway_uses_only_bounded_single_to_batch_fallback(self):
        clock = at("09:40:06")
        epoch = int(clock.replace(tzinfo=timing.CST).timestamp())
        item = dict(
            f12="000001",
            f13=1,
            f14="上证指数",
            f2=10,
            f15=11,
            f16=9,
            f17=10,
            f18=9.99,
            f5=1,
            f6=100,
            f124=epoch,
        )
        payload = json.dumps(dict(data=dict(diff=[dict(item, f13=0, f2=9), item]))).encode()
        with (
            patch.object(feeds, "urlopen") as get,
            patch.object(feeds, "now", return_value=clock),
            patch.dict(sources17._health, clear=True),
            patch.dict(sources17._paused, clear=True),
            patch("radar.market.feed_policy.time.sleep") as wait,
        ):
            get.side_effect = [
                HTTPError("https://example.org", 502, "gateway", {}, None),
                io.BytesIO(payload),
            ]
            rows = feeds.quote_page(["sh000001"], 2, clock=clock)
            self.assertEqual(rows["sh000001"]["price"], 10)
            self.assertEqual(list(rows), ["sh000001"])
            self.assertIn("stock/get?secid=1.000001", get.call_args_list[0].args[0].full_url)
            self.assertIn("ulist.np/get?fltt=2&secids=1.000001", get.call_args_list[1].args[0].full_url)
            self.assertEqual(get.call_count, 2)
            wait.assert_called_once_with(1)
            self.assertEqual(sources17.status()[2]["retries"], 1)

    def test_gateway_does_not_override_pause(self):
        for status in (403, 429, 503):
            with (
                self.subTest(status),
                patch.object(
                    feeds,
                    "urlopen",
                    side_effect=HTTPError(
                        "https://example.org", status, "limit", {"Retry-After": "30"}, None
                    ),
                ) as get,
                patch.dict(sources17._paused, clear=True),
                patch.dict(sources17._health, clear=True),
            ):
                with self.assertRaises(feeds.FeedError):
                    feeds.quote_page(["sh000001"], 2, clock=at("10:00"))
                self.assertEqual(get.call_count, 1)
                self.assertEqual(sources17.status()[2]["state"], "暂停请求")


class MorningBoard(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "mode").write_text("live")
        self.core = Core(folder)
        self.addCleanup(lambda: self.core.db.close())
        self.db = self.core.db.connection
        self.board = opening.Board(["600519", "600036"])
        self.t = at("09:19:26")

    def test_offline_preopen_includes_previous_watch_and_position_without_blacklist(self):
        self.core.db.watch("600276", "自选", "")
        self.core.db.watch("600900", "黑名单", "")
        self.core.db.position("000001", 10, 100)
        self.core.config["auto"] = False
        self.core.save_bars("600276", [bar()])
        view = self.board.view(self.core, at("08:55"))
        records = {r["code"]: r for r in view["rows"]}
        self.assertFalse(view["auto"])
        self.assertEqual(records["600276"]["close"], 10.20)
        self.assertIn("000001", records)
        self.assertNotIn("600900", records)

    def test_display_keeps_true_previous_close_distinct_from_ex_date_reference(self):
        self.core.save_bars("600519", [bar(price=10.71)])
        self.core.save_bars("600036", [bar(day="2026-12-10"), dict(bar(), finalized=False)])
        self.board.prepare(self.core, self.t)
        row = opening.reference("600519", "样本", "腾讯证券", self.t, 10.2, 10.3, 10.3)
        self.board.receive({"600519": row}, self.t)
        view = self.board.view(self.core, self.t)
        self.assertEqual(view["previous"], "2026-12-11")
        q, other = view["rows"]
        self.assertEqual(
            (q["close"], q["closeSource"], q["prev"], q["indicative"]), (10.71, "测试日线", 10.2, 10.3)
        )
        self.assertNotIn("close", other)
        self.assertNotIn("halt", other)
        self.assertEqual(self.core.q, {})
        self.assertEqual(self.core.db.quotes(), [])
        self.assertEqual(factors15.capture_auctions(self.db, view["rows"], at("09:26")), 0)
        with patch("radar.app.core.now", return_value=self.t):
            state = self.core.state(record=True)
        for k in ("quotes", "picks", "signals", "indices"):
            self.assertFalse(state[k])
        self.assertIsNone(self.board.view(self.core, at("09:30")))
        self.assertNotIn("indicative", self.board.view(self.core, at("09:24"))["rows"][0])

    def test_status_requires_evidence_and_respects_resumption(self):
        with self.db:
            self.db.executemany(
                "INSERT INTO states25(code,day,kind,source) VALUES (?,?,?,?)",
                [
                    ("600519", "2026-12-11", "停牌", "公司披露"),
                    ("600519", "2026-12-15", "复牌", "公司披露"),
                ],
            )
        self.board.prepare(self.core, self.t)
        self.board.receive(
            {"600519": opening.reference("600519", "样本", "腾讯证券", self.t, 10.2, 10.3, 10.3)}, self.t
        )
        r = self.board.view(self.core, self.t)["rows"][0]
        self.assertIn("停牌", r["halt"])
        self.assertNotIn("indicative", r)
        later = self.board.view(self.core, self.t + timedelta(days=1))["rows"][0]
        self.assertNotIn("halt", later)
        self.assertNotIn("prev", later)

    def test_no_stale_or_unconfirmed_close_on_holiday_gap(self):
        first = datetime.fromisoformat("2026-02-24 08:00:00")
        self.core.save_bars("600519", [bar("2026-02-13")])
        self.core.save_bars("600036", [bar("2026-02-12")])
        view = self.board.view(self.core, first)
        self.assertEqual(view["previous"], "2026-02-13")
        self.assertIn("close", view["rows"][0])
        self.assertNotIn("close", view["rows"][1])
        self.assertIsNone(self.board.view(self.core, first - timedelta(days=1)))
        self.core.switch("demo")
        self.assertIsNone(self.board.view(self.core, first))

    def test_late_earlier_response_never_replaces_newer_match(self):
        current = at("09:25:03")
        self.board.prepare(self.core, current)
        item = opening.reference(
            "600519",
            "样本",
            "腾讯证券",
            current,
            10.2,
            trade=dict(price=10.31, open=10.31, high=10.31, low=10.31, volume=10, amount=103.10),
        )
        self.board.receive({"a": item}, current)
        self.board.receive(
            {"b": opening.reference("600519", "样本", "新浪财经", self.t, 10.2, 10.25, 10.25)}, current
        )
        self.assertEqual(self.board.view(self.core, current)["rows"][0]["matched"], 10.31)
        self.assertNotIn("matched", self.board.view(self.core, current + timedelta(days=1))["rows"][0])


class MorningSchedule(unittest.TestCase):
    def test_clock_boundaries_and_trade_clock_unchanged(self):
        for stamp, label in (
            ("09:14:59", opening.BEFORE),
            ("09:15", opening.CALL),
            ("09:24:59", opening.CALL),
            ("09:25", opening.WAIT),
            ("09:29:59", opening.WAIT),
            ("09:30", ""),
            ("11:31", ""),
            ("13:00", ""),
            ("15:00", ""),
        ):
            self.assertEqual(opening.stage(at(stamp)), label)
            if label:
                self.assertEqual(timing.phase(at(stamp)), timing.PREVIOUS)
                self.assertFalse(timing.session(at(stamp)))
        self.assertEqual(opening.stage(at("09:20") - timedelta(days=1)), "")

    def test_missed_boundaries_have_no_catchup_storm(self):
        bell = opening.Schedule(at("08:50"))
        for stamp, job in (("09:15", "tick"), ("09:25:04", "tick"), ("09:30:10", "refresh")):
            t = at(stamp)
            self.assertEqual(bell.due(t), job)
            self.assertEqual(bell.due(t + timedelta(seconds=5)), job)
            bell.begin(t, job, [], Event())
            self.assertFalse(bell.due(t + timedelta(seconds=10)))
        self.assertFalse(bell.due(at("13:00")))
        self.assertEqual(bell.due(at("09:31") + timedelta(days=1)), "refresh")

    def test_bounded_retries_only_for_missing_codes(self):
        bell = opening.Schedule(at("09:19"))
        token = Event()
        bell.begin(at("09:30"), "refresh", ["600519", "600036"], token)
        bell.received(Event(), "600036")
        bell.received(token, "600519")
        bell.finish(token, at("09:31"))
        self.assertEqual(bell.pending, {"600036"})
        self.assertFalse(bell.due(at("09:31:59")))
        self.assertEqual(bell.due(at("09:32")), "retry")
        for stamp in ("09:32", "09:37"):
            t = at(stamp)
            self.assertEqual(bell.due(t), "retry")
            task = Event()
            bell.begin(t, "refresh", bell.pending, task, retry=True)
            bell.finish(task, t)
        self.assertFalse(bell.due(at("09:58")))
        self.assertFalse(bell.due(at("13:15")))

    def test_cancellation_never_restarts_a_retry(self):
        t = at("09:30:01")
        bell = opening.Schedule(t)
        for explicit in (True, False):
            token = Event()
            bell.begin(t, "refresh", ["600519"], token)
            if explicit:
                bell.cancel()
            else:
                token.set()
            bell.finish(token, t)
            self.assertFalse(bell.due(t + timedelta(minutes=2)))

    def test_busy_manual_disabled_and_unverified_day(self):
        b = Mock()
        b.core.mode = "live"
        b.core.config = dict(DEFAULTS, auto=True)
        b.ready = True
        b.last_tick = 10**12
        b.last_phase = timing.PREVIOUS
        b.last_opening = opening.CALL
        b.last_date = "2026-12-14"
        b.last_snapshot = 0
        b.services.woke.return_value = False
        b.close_schedule = timing.CloseSchedule()
        b.bell = opening.Schedule(at("09:18"))
        with patch("radar.app.web_bridge.now", return_value=at("09:25:10")):
            b.jobs = {"refresh": Event()}
            Bridge.poll(b)
            b.jobs = {}
            b.core.config["auto"] = False
            Bridge.poll(b)
            b.core.config["auto"] = True
            with patch("radar.app.web_bridge.trading.automatic", return_value=False):
                Bridge.poll(b)
            b.launch.assert_not_called()
            Bridge.poll(b)
            b.launch.assert_called_once_with("tick", retry=False)
