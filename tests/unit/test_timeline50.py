"""Visible chart sessions use a separate, bounded cache and never synthesize missing data."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from radar.app import market_desk, workspace_jobs
from radar.base import timing
from radar.market import demo, intraday
from radar.market.snapshots import stamp
from radar.research import intraday_timeline
from radar.research.intraday_timeline import JOB
from tests.unit import test_daily50 as fixture
from tests.unit.test_daily50 import DATE, P, S, quote


def at(clock):
    return datetime.fromisoformat(DATE + " " + clock + ":00")


def bar(slot, price=10, **extra):
    start = at("09:30") if slot <= 120 else at("11:00")
    return dict(
        dict(
            time=stamp(start + timedelta(minutes=slot)),
            open=price,
            high=price,
            low=price,
            close=price,
            volume=100,
            amount=price * 100,
        ),
        **extra,
    )


def packet(*rows, code=S, **extra):
    return dict(
        dict(code=code, time=rows[-1]["time"], mode="live", source="新浪财经", rows=list(rows), prev=10),
        **extra,
    )


class TimeAxis(unittest.TestCase):
    def shape(self, *rows, **extra):
        return intraday_timeline.shape(S, packet(*rows, **extra), at("15:10"))

    def test_minute_slots_break_and_auction(self):
        rows = [bar(k, 10 + k / 100) for k in [*range(1, 238), 240]]
        v = self.shape(*rows)
        self.assertEqual((v["gaps"], v["auction"]), (0, True))
        self.assertEqual(len(v["points"]), 238)
        self.assertEqual(v["points"][119][:2], [120, "11:30"])
        self.assertEqual(v["points"][120][:2], [121, "13:01"])
        self.assertEqual(v["points"][-1][:2], [240, "15:00"])
        self.assertAlmostEqual(v["points"][-1][-1], sum(r["amount"] for r in rows) / 23800, places=4)
        v = self.shape(bar(1), bar(2, 11), bar(4, 12))
        self.assertEqual(v["gaps"], 1)
        self.assertEqual(v["points"][1][-1], 10.5)
        self.assertIsNone(v["points"][2][-1])
        for amount in [None, 0, 5_000_000]:
            v = self.shape(bar(1, amount=amount), bar(2, 10.30))
            self.assertIsNone(v["points"][-1][-1])

    def test_bad_date_source_code_and_previous_close(self):
        for raw in [
            packet(bar(1), bar(1)),
            packet(bar(2), bar(1)),
            packet(bar(1), bar(2, time=stamp(at("12:00")))),
            packet(bar(1), bar(240)),
            packet(bar(1), bar(2, time="2026-12-11 09:32:00")),
            packet(bar(1), mode="demo"),
            packet(bar(1), source="本地 CSV"),
            packet(bar(1), code=P),
            packet(bar(1), time=stamp(at("09:32"))),
        ]:
            with self.assertRaises(ValueError):
                intraday_timeline.shape(S, raw, at("14:01"))
        data = self.shape(bar(1))
        now = at("09:32")
        report = intraday_timeline.describe(data, quote(t=now, prev=9.1), now, False)
        self.assertIsNone(report["prev"])
        self.assertIn("昨收", report["notice"])
        for q in (
            quote(t=now + timedelta(seconds=1), prev=9.1),
            quote(t=now, prev=9.1, priceConflict=True),
            quote(t=now, prev=9.1, time=None),
            quote(t=now, prev=9.1, time="2026-12-14 09:31:00+08:00"),
        ):
            self.assertEqual(intraday_timeline.describe(data, q, now, False)["prev"], 10)
        self.assertEqual(
            intraday_timeline.describe(data, {}, at("09:34"), False)["quality"], timing.STALE
        )
        with self.assertRaises(ValueError):
            intraday_timeline.describe(data, {}, at("09:30"), False)
        data = self.shape(bar(240))
        self.assertIn(
            "收盘价",
            intraday_timeline.describe(data, quote(t=at("15:02")), at("15:02"), False)["notice"],
        )

    def test_minute_update_window(self):
        for clock in ("09:31", "11:32", "13:01", "14:59", "15:02"):
            self.assertTrue(intraday_timeline.due(at(clock)))
        for clock in ("09:30", "11:33", "12:15", "13:00", "15:03"):
            self.assertFalse(intraday_timeline.due(at(clock)))
        self.assertFalse(intraday_timeline.due(at("10:30") - timedelta(days=1)))


class Timeline(unittest.TestCase):
    setUp = fixture.App.setUp
    launch = fixture.App.launch
    finish = fixture.App.finish

    def watch(self, c=S, visible=True):
        self.d.request("watchQuotes50", dict(codes=[c], detail=True, timeline=visible))

    def get(self, action="view", c=S):
        return self.d.request(JOB, dict(code=c, action=action))

    def test_loading_ignores_late_replies_and_never_overwrites_price(self):
        self.now = at("10:02")
        self.d.cfg["enabled"] = False
        with self.assertRaises(ValueError):
            self.get("show")
        with self.assertRaises(ValueError):
            self.d.request("watchQuotes50", dict(codes=[S, P], timeline=True))
        self.watch()
        self.assertTrue(self.get("show")["busy"])
        old = self.b.jobs[JOB]
        self.watch()
        self.assertIs(self.b.jobs[JOB], old)
        self.watch(P)
        self.assertTrue(old.is_set())
        self.get("show", P)
        new = self.b.jobs[JOB]
        self.d.receive(JOB, "done", dict(code=S), old)
        self.assertIs(new, self.b.jobs[JOB])
        with patch.object(intraday, "fetch", return_value=packet(bar(32), code=P)):
            self.finish(JOB)
        self.assertEqual(self.get(c=P)["series"]["code"], P)
        self.assertNotIn(P, self.core.q)
        self.assertFalse(self.d.prices)
        self.d.detach()
        self.assertFalse(self.d.line.cache)

    def test_manual_cancel_error_duplicate_and_stale_values(self):
        self.now = at("10:00")
        self.watch()
        self.core.config["auto"] = False
        self.d.line.poll(self.now)
        self.assertNotIn(JOB, self.b.jobs)
        self.get("show")
        with patch.object(intraday, "fetch", return_value=packet(bar(30))):
            self.finish(JOB)
        self.assertEqual(self.get()["series"]["quality"], timing.LIVE)
        for row in (bar(29), bar(30, 10.10)):
            self.get("refresh")
            with patch.object(intraday, "fetch", return_value=packet(row)):
                self.finish(JOB)
            status = self.get()
            self.assertTrue(status["issue"])
            self.assertEqual(status["series"]["points"][-1][5], 10)
        self.now = at("10:03")
        self.get("refresh")
        self.d.receive(JOB, "error", "unexpected source text", self.b.jobs[JOB])
        self.assertNotIn("unexpected", str(self.get()))
        self.assertEqual(self.get()["series"]["quality"], timing.STALE)
        self.assertEqual(self.d.line.cache[S]["time"], stamp(at("10:00")))
        self.get("refresh")
        token = self.b.jobs[JOB]
        self.get("stop")
        self.assertTrue(token.is_set())
        self.core.config["auto"] = True
        self.d.line.poll(at("10:07"))
        self.assertFalse(self.b.jobs)

    def test_cadence_limited_cache_auctions_and_hidden_views(self):
        self.now = at("10:00")
        self.watch()
        self.d.line.poll(self.now)
        with patch.object(intraday, "fetch", return_value=packet(bar(30))):
            self.finish(JOB)
        self.d.line.poll(self.now + timedelta(seconds=59))
        self.assertNotIn(JOB, self.b.jobs)
        self.d.line.poll(self.now + timedelta(seconds=60))
        self.assertIn(JOB, self.b.jobs)
        self.watch(visible=False)
        self.assertFalse(self.b.jobs)
        self.d.line.poll(at("10:10"))
        self.assertFalse(self.b.jobs)
        self.watch()
        self.d.viewport -= 76
        self.d.line.poll(at("10:10"))
        self.assertFalse(self.b.jobs)
        self.watch()
        self.now = at("15:00")
        self.d.line.poll(self.now)
        with patch.object(intraday, "fetch", return_value=packet(bar(240))):
            self.finish(JOB)
        self.d.line.poll(at("15:02"))
        self.assertFalse(self.b.jobs)
        for i in range(10):
            c = f"600{i:03d}"
            self.watch(c)
            self.get("show", c)
            with patch.object(intraday, "fetch", return_value=packet(bar(240), code=c)):
                self.finish(JOB)
        self.assertEqual(len(self.d.line.cache), intraday_timeline.CACHE)
        self.assertNotIn(S, self.d.line.cache)
        self.assertEqual(len(self.d.line.started), intraday_timeline.CACHE)

    def test_pause_survives_hide_and_stale_or_conflicting_reference_updates(self):
        self.now = at("10:02")
        self.watch()
        self.d.prices[S] = quote(t=self.now)
        self.get("show")
        with patch.object(intraday, "fetch", return_value=packet(bar(32), prev=None)):
            self.finish(JOB)
        self.assertEqual(self.get("stop")["series"]["prev"], 10)
        self.d.request("watchQuotes50", {"codes": []})
        self.watch()
        self.assertTrue(self.get("show")["paused"])
        self.core.config["auto"] = True
        self.packets.clear()
        self.now += timedelta(minutes=3)
        for _ in range(3):
            self.d.line.poll(self.now)
        self.assertNotIn(JOB, self.b.jobs)
        self.assertEqual(self.packets, [{"timelineChanged50": S}])
        self.assertEqual(self.get()["series"]["quality"], timing.STALE)
        with patch("radar.research.company_profile.price_conflict", return_value=True):
            self.d.line.poll(self.now)
            self.assertIsNone(self.get()["series"]["prev"])
        self.now = at("10:01")
        self.d.line.poll(self.now)
        self.assertIsNone(self.get()["series"])
        self.assertIn("本机时钟", self.get()["issue"])
        self.now = at("10:07")
        self.assertTrue(self.get("refresh")["busy"])
        self.assertFalse(self.get()["paused"])

    def test_demo_is_offline(self):
        self.d.detach()
        self.core.switch("demo")
        self.d = market_desk.Desk(self.b)
        self.d.attach()
        self.finish(workspace_jobs.CLOSE)
        with patch.object(intraday, "_live", side_effect=AssertionError("network")):
            d = self.get("show")
        self.assertEqual(d["series"]["source"], demo.SOURCE)
        self.assertEqual(d["series"]["quality"], timing.DEMO)
        self.assertFalse(self.b.jobs)
