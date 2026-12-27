"""分钟行情、非交易时段与盘中异动的离线合同。"""

import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from radar.base import timing
from radar.market import demo
from radar.market import feed_policy as sources17
from radar.market import intraday as minute18
from radar.market import minute_bars as metric18
from radar.market import quotes as feeds

DAY = "2026-12-11"
OPEN = datetime.fromisoformat(DAY + " 09:30:00")
CODE = "600519"


def bar(n, price=10, volume=100):
    ts = OPEN + timedelta(minutes=n + (90 if n > 120 else 0))
    return dict(
        day=str(ts), open=price, high=price, low=price, close=price, volume=volume, amount=price * volume
    )


def packet(items, code=CODE, name="测试", sector="食品饮料", prev=10, bars=()):
    stamp = items[-1]["day"]
    q = dict(code=code, name=name, time=stamp, sector=sector, prev=prev, source="腾讯证券")
    with patch.object(feeds, "get_text", return_value=json.dumps(items)):
        return minute18.fetch(code, q, bars, "live", datetime.fromisoformat(stamp))


class Minutes(unittest.TestCase):
    def setUp(self):
        # Do not alter process-wide transport status used by the app or other tests.
        for name, value in (("_enabled", False), ("_health", {}), ("_paused", {})):
            p = patch.object(sources17, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_demo_reconciles_each_timeframe_and_never_notifies(self):
        with patch.object(feeds, "get_text", side_effect=AssertionError):
            p = minute18.fetch(CODE, {}, [], "demo")
        q = next(q for q in demo.quotes() if q["code"] == CODE)
        original = json.dumps(p)
        for period in minute18.PERIODS:
            out = minute18.analyze([p], period, mode="demo")
            rows = out["rows"]
            self.assertEqual(len(rows), 240 // period)
            self.assertTrue(all(r["complete"] for r in rows))
            self.assertEqual(rows[len(rows) // 2 - 1]["time"][11:], "11:30:00")
            self.assertEqual(rows[0]["open"], q["open"])
            self.assertEqual(rows[-1]["close"], q["price"])
            self.assertEqual(max(r["high"] for r in rows), q["high"])
            self.assertEqual(min(r["low"] for r in rows), q["low"])
            self.assertEqual(sum(r["volume"] for r in rows), q["volume"])
            self.assertAlmostEqual(rows[-1]["vwap"], q["amount"] / q["volume"])
            self.assertTrue(out["events"])
            self.assertFalse(any(e["eligible"] for e in out["events"]))
        self.assertEqual(json.dumps(p), original)
        self.assertEqual(minute18.analyze([p])["stocks"], [])
        for period in (True, 2, "30", 240):
            with self.assertRaises(ValueError):
                minute18.analyze([], period)
        with self.assertRaises(feeds.FeedError):
            minute18.fetch("600002", {}, [], "demo")

    def test_sina_filters_dates_lunch_future_and_auction(self):
        raw = [
            dict(bar(1), day="2026-12-10 15:00:00"),
            bar(3),
            bar(2),
            bar(0),
            bar(1),
            dict(bar(1), day=DAY + " 12:00:00"),
        ]
        with patch.object(feeds, "get_text", return_value=json.dumps(raw)) as get:
            p = minute18.fetch(CODE, {}, [], "live", OPEN + timedelta(minutes=2, seconds=12))
        self.assertEqual(get.call_count, 1)
        self.assertEqual([b["time"][11:16] for b in p["rows"]], ["09:31", "09:32"])
        self.assertEqual(p["rows"][0]["volume"], 200)
        self.assertIsNone(p["prev"])
        self.assertEqual(p["source"], "新浪财经")
        self.assertEqual(sources17.status()[1]["kind"], "分钟K")
        for rows in (
            [bar(1), bar(1)],
            [dict(bar(1), high=1)],
            [dict(bar(1), volume="NaN")],
            [dict(bar(1), day="09:31")],
            [bar(0)],
            [],
        ):
            with patch.object(feeds, "get_text", return_value=json.dumps(rows)) as get:
                with self.assertRaises(feeds.FeedError):
                    minute18.fetch(CODE, {}, [], "live", OPEN + timedelta(minutes=2))
                self.assertEqual(get.call_count, 1)
        with self.assertRaises(ValueError):
            minute18.fetch("sh000001", {}, [], "live")

    def test_backup_opt_in_lots_code_and_no_splicing(self):
        sources17.set_enabled(True)
        data = dict(
            market=1, code=CODE, name="测试", preClose=9, trends=[DAY + " 09:35,10,10,11,9,13,13000,10"]
        )
        with patch.object(
            feeds, "get_text", side_effect=[json.dumps([bar(1)]), json.dumps(dict(data=data))]
        ):
            p = minute18.fetch(CODE, {}, [], "live", OPEN + timedelta(minutes=5))
        self.assertEqual((p["source"], p["prev"]), ("东方财富", 9))
        self.assertEqual(len(p["rows"]), 1)
        self.assertEqual(p["rows"][0]["volume"], 1300)
        self.assertIsNone(minute18.analyze([p])["rows"][0]["vwap"])
        data["code"] = "600000"
        with patch.object(
            feeds, "get_text", side_effect=[feeds.FeedError("错"), json.dumps(dict(data=data))]
        ):
            with self.assertRaises(feeds.FeedError):
                minute18.fetch(CODE, {}, [], "live", OPEN + timedelta(minutes=5))

    def test_wilder_kdj_boll_obv_missing_turnover(self):
        raw = [bar(i, i, 100) for i in range(1, 21)]
        raw[-1].pop("amount")
        rows = metric18.chart(packet(raw)["rows"], 1)
        self.assertIsNone(rows[7]["k"])
        self.assertAlmostEqual(rows[8]["k"], 200 / 3)
        self.assertAlmostEqual(rows[8]["d"], (100 + 200 / 3) / 3)
        self.assertAlmostEqual(rows[8]["j"], 3 * rows[8]["k"] - 2 * rows[8]["d"])
        self.assertAlmostEqual(rows[13]["atr"], 13 / 14)
        self.assertIsNone(rows[13]["rsi"])
        self.assertAlmostEqual(rows[14]["rsi"], 100)
        self.assertEqual(rows[-1]["obv"], 1900)
        self.assertEqual(rows[-1]["mid"], 10.5)
        self.assertAlmostEqual(rows[-1]["upper"], 10.5 + 2 * 33.25**0.5)
        self.assertAlmostEqual(rows[-1]["lower"], 10.5 - 2 * 33.25**0.5)
        self.assertIsNone(rows[-1]["vwap"])
        self.assertEqual(rows[-2]["vwap"], 10)
        flat = metric18.chart(packet([bar(i) for i in range(1, 21)])["rows"], 1)[-1]
        self.assertEqual((flat["rsi"], flat["k"], flat["obv"]), (50, 50, 0))

    def test_missing_minutes_do_not_compress_time(self):
        p = packet([bar(1), bar(2), bar(4), bar(5), bar(6, 10.5)])
        out = minute18.analyze([p], 5, clock=OPEN + timedelta(minutes=6))
        self.assertEqual([r["complete"] for r in out["rows"]], [False, False])
        self.assertEqual(out["rows"][-1]["time"][11:16], "09:36")
        self.assertIsNone(out["stocks"][0]["speed5"])
        self.assertIsNone(out["stocks"][0]["speed3"])
        self.assertAlmostEqual(out["stocks"][0]["speed1"], 5)
        p = packet([bar(120), bar(121, 11)])
        self.assertIsNone(minute18.analyze([p])["stocks"][0]["speed1"])
        p = packet([bar(i) for i in range(1, 238)] + [bar(240, 10.2)])
        out = minute18.analyze([p], 60, clock=datetime(2026, 12, 12))
        self.assertTrue(out["rows"][-1]["complete"])
        self.assertIsNone(out["stocks"][0]["speed1"])
        self.assertEqual(out["stocks"][0]["speed3"], 2)
        self.assertEqual(out["stocks"][0]["quality"], timing.PREVIOUS)
        self.assertIn("late", {e["kind"] for e in out["events"]})
        shifted = packet([bar(i) for i in range(1, 237)] + [bar(239), bar(240)])
        self.assertFalse(metric18.chart(shifted["rows"], 60)[-1]["complete"])

    def test_alert_scope_and_independent_missing_inputs(self):
        prior = [dict(date="2026-12-" + d, volume=12000) for d in ("04", "07", "08", "09", "10")]
        history = [bar(i) for i in range(1, 21)] + [bar(21, 10.5, 500)]
        p = packet(history, bars=prior + [dict(date=DAY, volume=1e10)])
        clock = OPEN + timedelta(minutes=21)
        out = minute18.analyze([p], clock=clock)
        self.assertEqual(
            {e["kind"] for e in out["events"]},
            {"ratio", "speed1", "speed3", "speed5", "volume", "amount", "high", "platform"},
        )
        self.assertEqual([e["kind"] for e in out["events"] if not e["eligible"]], ["ratio"])
        self.assertAlmostEqual(out["stocks"][0]["ratio"], 2500 * 240 / 21 / 12000)
        self.assertEqual(out["stocks"][0]["amountSpike"], 5.25)
        self.assertIsNone(packet(history, bars=prior[1:])["avgVolume"])
        for delay in (120, 240, 10800):
            out = minute18.analyze([p], clock=clock + timedelta(seconds=delay))
            self.assertFalse(any(e["eligible"] for e in out["events"]))
        self.assertFalse(minute18.analyze([p], clock=OPEN)["stocks"])
        for slot in (120, 237, 240):
            p = packet([bar(slot - 1), bar(slot, 11)])
            out = minute18.analyze([p], clock=datetime.fromisoformat(p["time"]))
            self.assertFalse(out["stocks"][0]["eligible"])
        p = packet([bar(1), bar(2, 11, 0)])
        self.assertFalse(
            minute18.analyze([p], clock=OPEN + timedelta(minutes=2))["stocks"][0]["eligible"]
        )

    def test_limit_reseal_fade_ma_and_sector_are_time_aligned(self):
        rows = [bar(i) for i in range(1, 21)] + [bar(21, 11), bar(22, 9.9), bar(23, 11)]
        packets = [packet(rows, c) for c in (CODE, "600000", "600001")]
        clock = OPEN + timedelta(minutes=23)
        kinds = [e["kind"] for e in minute18.analyze([packets[0]], clock=clock)["events"]]
        for kind in ("limit", "open", "reseal", "fade", "ma20"):
            self.assertEqual(kinds.count(kind), 1)
        for p in (packet(rows, name="*ST测试"), packet(rows, prev=None)):
            self.assertFalse(
                {"limit", "open", "reseal"}.intersection(
                    e["kind"] for e in minute18.analyze([p], clock=clock)["events"]
                )
            )
        out = minute18.analyze(packets + packets, clock=clock)
        self.assertEqual(sum(e["kind"] == "sector" and e["eligible"] for e in out["events"]), 3)
        out = minute18.analyze(packets[:2] * 2, clock=clock)
        self.assertNotIn("sector", {e["kind"] for e in out["events"]})
