"""Exchange calendar, actual worker inputs and twenty verified-day replay. No wall-clock waiting."""

from datetime import datetime, timedelta
from threading import Event
from unittest.mock import patch

from radar.base import channels as ch
from radar.base import monitor_state
from radar.research import forward_tracking
from radar.strategy import forward_records
from radar.workers import monitor_worker as w
from radar.workers import reliability as quality
from tests.unit import test_forward36 as old
from tests.unit.test_focus34 import C, T, quote
from tests.unit.test_monitor43 import B, Local

AFTER = T.replace(hour=17)
SOURCE = dict(source="合成", ms=230, asked=1, valid=1, error=False)


def tick(t, code=C, **kw):
    return dict(quote(code=code), time=str(t)) | kw


class Quality(Local):
    def add(self, t):
        return quality.record(self.db, t, [C], [tick(t)], {}, {}, [SOURCE])

    def report(self, day="", t=AFTER):
        return quality.report(self.core, dict(day=day), t)

    def test_preopen_weekend_holiday_uncertain(self):
        days = quality.window(datetime(2026, 10, 9, 9, 20))
        self.assertEqual(days[:2], ["2026-10-08", "2026-09-30"])
        self.assertNotIn("2026-09-25", days)
        self.assertEqual(quality.window(datetime(2026, 12, 13, 15)), quality.window(T))
        with patch.object(quality.trading, "verified", return_value=False):
            self.assertFalse(quality.window(T))
            self.assertFalse(self.add(T))
            self.assertFalse(self.report()["verified"])
        self.assertFalse(self.add(T.replace(hour=12)))
        self.assertFalse(self.add(T.replace(hour=11, minute=30)))
        self.assertFalse(self.add(T.replace(hour=15, minute=5)))
        self.assertFalse(self.report()["count"])
        self.assertIsNone(self.report()["rate"])
        with self.assertRaises(ValueError):
            self.report("1998-01-01")

    def test_replay_whole_window_and_restart(self):
        anchor = datetime(2026, 10, 20, 17)
        days = quality.window(anchor)
        self.assertEqual(len(days), 20)
        self.assertIn("2026-09-30", days)
        for day in days[::-1]:
            t = datetime.fromisoformat(day + " 09:30:00")
            for i in range(240):
                stamp = t + timedelta(minutes=i + 90 * (i >= 120))
                self.assertTrue(self.add(stamp))
        data = self.report(t=anchor)
        self.assertEqual((data["count"], data["complete"]), (20, 20))
        self.assertEqual(data["totals"]["valid"], 4800)
        self.assertEqual(data["providers"][0]["days"], 20)
        self.assertFalse(self.add(stamp))
        self.assertFalse(self.add(stamp - timedelta(seconds=5)))
        self.core.switch("demo")
        self.assertEqual(self.report(t=anchor)["count"], 0)
        self.addCleanup(lambda: self.core.db.close())
        self.core.switch("live")
        self.db = self.core.db.connection
        self.assertFalse(self.add(stamp))
        data = self.report(t=anchor + timedelta(days=1))
        self.assertEqual(data["count"], 19)
        self.assertEqual(data["days"][0]["status"], "无观测")
        self.assertEqual(data["totals"]["valid"], 4560)
        self.assertNotIn(days[-1], [x["day"] for x in data["days"]])

    def test_partial_stale_and_skips(self):
        def step(dt, qs, skip, sources, **k):
            return quality.record(
                self.db, dt, [C, B], qs, skip, {"gaps": {C: {"seconds": 61}}}, sources, **k
            )

        self.assertTrue(
            step(T, [tick(T - timedelta(seconds=46)), tick(T, B)], {}, [dict(SOURCE, asked=2)])
        )
        self.assertTrue(
            step(
                T + timedelta(seconds=5),
                [],
                {B: "停牌"},
                [dict(SOURCE, ms=12000, valid=0, error=True)],
                notices=[(C, "断报", "测试")],
                outage=True,
            )
        )
        self.assertFalse(step(T + timedelta(seconds=7), [], {}, []))
        data = self.report(str(T.date()))
        self.assertEqual(data["rate"], 33.33)
        self.assertEqual(data["days"][0]["minutes"], 1)
        self.assertFalse(data["complete"])
        self.assertEqual(data["days"][0]["skipped"], 1)
        item = next(r for r in data["codes"] if r["code"] == C)
        self.assertEqual((item["gap"], item["incidents"]), (61, 1))
        p = data["providers"][0]
        self.assertEqual((p["success"], p["rate"], p["failed"], p["faults"]), (50, 33.33, 1, 1))
        self.assertEqual((p["peak"], p["p95"]), (12000, "> 10000"))
        self.assertEqual(self.report(quality.window(T)[1])["providers"], [])

    def test_close_crosscheck_and_late_bar(self):
        d = str(T.date())
        t = T.replace(hour=15)
        self.assertTrue(self.add(t))
        data = self.report()
        self.assertEqual(data["days"][0]["status"], "仅收盘")
        self.assertFalse(data["providers"])
        self.assertEqual(data["codes"][0]["check"], "缺确认日线")
        self.core.db.save_bars(C, [dict(old.bar(d, 11), finalized=False)])
        self.assertEqual(self.report()["codes"][0]["check"], "缺确认日线")
        self.core.db.save_bars(C, [old.bar(d, 11)])
        self.assertEqual(self.report()["totals"]["mismatch"], 1)
        self.core.db.save_bars(C, [old.bar(d, 10)])
        self.assertEqual(self.report()["totals"]["matched"], 1)

    def test_real_heartbeat_and_delivery(self):
        cfg = dict(monitor_state.DEFAULT, codes=[C, B], background=True, enabled=True)
        ch.write(self.home / w.CONFIG, cfg)
        ch.set_channel(
            self.home, dict(type="phone", kind="wechat", token="synthetic-channel", consent=True), 0
        )
        self.core.db.rule(C, "above", 9.5, 1)
        book = {}
        with patch.object(ch, "send") as send:
            for sec in (0, 12, 62, 76):
                t = T + timedelta(seconds=sec)
                quotes = {"sh" + C: tick(t)}
                if sec == 76:
                    quotes["sz" + B] = tick(t, B)
                with patch.object(w.feeds, "quote_page", return_value=quotes):
                    w.tick(self.home, self.db, book, cfg, lambda: t)
            self.assertEqual(send.call_count, 3)
        data = self.report()
        self.assertEqual(data["totals"]["valid"], 5)
        self.assertEqual(data["totals"]["incidents"], 1)
        # The 60-second cooldown elapses. Two messages at +62 s share one transport request.
        self.assertEqual(data["totals"]["prices"], 2)
        self.assertEqual(data["receipts"]["accepted"], 4)
        self.assertEqual(next(r["recoveries"] for r in data["codes"] if r["code"] == B), 1)
        self.assertNotIn("synthetic-channel", str(data))
        self.assertEqual(len(data["providers"]), 2)

    def test_only_mature_locked_samples(self):
        with self.db:
            self.assertTrue(
                forward_records.freeze(
                    self.db, old.DAY, "daily", [old.PICK], old.QUOTES, {}, "live", old.T
                )
            )
        t = old.T + timedelta(days=7)
        path = self.home / "live.sqlite3"
        with patch.object(forward_tracking.timing, "now", return_value=t):
            result = quality.maturities(path, t, Event())
        self.assertEqual([r["h"] for r in result["rows"]], [1, 3, 5])
        self.assertTrue(all(r["missing"] == 1 for r in result["rows"]))
        e = Event()
        e.set()
        with self.assertRaises(InterruptedError):
            quality.maturities(path, t, e)

    def test_malformed_entitlement_isolated(self):
        bars = {d: old.bar(d) for d in old.DATES}
        item = forward_tracking.outcomes(
            old.ITEM,
            old.COHORT,
            lambda _: bars,
            old.DATES,
            old.DATES[5],
            {old.DATES[1]: dict(code=C, ex=old.DATES[1], cash=600, bonus=0, transfer=0)},
        )
        self.assertEqual(item["horizons"]["5"]["state"], "权益待核")
