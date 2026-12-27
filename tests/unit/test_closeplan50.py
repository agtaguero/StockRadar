"""Automatic close fetches remain bounded across interruptions and the opening auction."""

import unittest
from datetime import datetime, timedelta

from radar.app import market_desk as work50
from radar.app.market_desk import CLOSE, WIDE
from radar.market import data_center as center17
from radar.market.snapshots import stamp
from radar.research import close_schedule as plan
from tests.unit import test_daily50 as example
from tests.unit.test_daily50 import DATE, D, P, S, quote


class Attempts(unittest.TestCase):
    setUp = example.App.setUp
    launch = example.App.launch
    finish = example.App.finish
    seed = example.App.seed

    def enable(self):
        self.seed()
        self.d.request("schedule50", dict(enabled=True, network=True))
        self.d.poll(self.now)
        self.assertEqual(list(self.b.jobs), [CLOSE])
        self.finish(CLOSE)
        self.assertEqual(self.d.card["n"], 1)
        self.d.poll(self.now)
        self.assertEqual(list(self.b.jobs), [WIDE])

    def failure(self):
        self.d.receive(WIDE, "error", "断网", self.b.jobs[WIDE])
        self.assertEqual(self.b.jobs, {})
        self.assertEqual(self.d.card["n"], 1)
        self.assertFalse(self.d.review_after)

    def step(self, seconds):
        self.now += timedelta(seconds=seconds)
        self.d.poll(self.now)
        return list(self.b.jobs)

    def restart(self):
        self.d.detach()
        self.d = work50.Desk(self.b)
        self.d.attach()
        self.d.poll(self.now)

    def test_network_retry_cap_restart_and_next_session(self):
        self.enable()
        for i, seconds in enumerate((300, 1200), 1):
            self.failure()
            self.restart()
            retry = self.now + timedelta(seconds=seconds)
            p = self.d.badge()["plan"]
            self.assertEqual(p["retry"], stamp(retry))
            self.assertIn(f"第 {i + 1} 次", p["message"])
            self.assertEqual(self.step(seconds - 1), [])
            self.assertEqual(self.step(1), [WIDE])
            self.assertEqual(self.d.plan["attempt"], i + 1)
        self.failure()
        self.assertEqual(self.d.plan["status"], "failed")
        self.restart()
        self.assertEqual(self.step(3600), [])
        self.assertEqual(self.d.badge()["plan"]["upcoming"], "2026-12-15 15:05:00")
        self.now = D + timedelta(days=1)
        self.assertEqual(self.step(0), [CLOSE])
        self.finish(CLOSE)
        self.assertEqual(self.step(2), [WIDE])
        self.assertEqual(self.d.plan["attempt"], 1)

    def test_crash_while_fetching_and_user_cancels_pending_retry(self):
        self.enable()
        token = self.b.jobs[WIDE]
        self.restart()
        self.assertTrue(token.is_set())
        self.assertEqual(self.d.plan["status"], "retry")
        self.d.receive(WIDE, "done", {}, token)
        self.assertEqual(self.d.plan["status"], "retry")
        self.d.request("cancelRetry50", {})
        self.restart()
        self.assertEqual(self.step(3601), [])
        self.assertEqual(self.d.plan["status"], "cancelled")
        with self.assertRaises(ValueError):
            self.d.request("cancelRetry50", {})

    def test_stop_active_and_pause_settings(self):
        self.enable()
        token = self.b.jobs[WIDE]
        self.d.request("stopWork50", {"name": WIDE})
        self.assertTrue(token.is_set())
        self.assertEqual(self.step(1500), [])
        self.d.request("schedule50", dict(enabled=False, network=True))
        self.assertEqual(self.d.badge()["plan"], {})
        self.assertFalse(self.d.cfg["network"])
        self.restart()
        self.assertEqual(self.step(86400), [])

    def test_new_local_coverage_after_a_gap_only_once(self):
        self.d.poll(self.now)
        self.finish(CLOSE)
        self.assertEqual(self.d.card["n"], 0)
        self.core.q[S] = dict(quote(), time=None)
        self.assertEqual(self.step(120), [])
        self.core.db.save_quotes([quote()])
        self.core.q[S] = quote()
        self.assertEqual(self.step(300), [CLOSE])
        self.finish(CLOSE)
        self.assertEqual(self.d.card["n"], 1)
        self.core.db.save_quotes([quote(P)])
        self.core.q[P] = quote(P)
        self.restart()
        self.finish(CLOSE)
        self.assertEqual(self.d.card["n"], 2)
        self.assertEqual(self.step(300), [])
        self.assertEqual(self.d.card["revision"], 3)

    def test_auction_intraday_unverified_midnight_and_persisted_legacy_day(self):
        center17.write(self.db, plan.KEY, DATE)
        p = plan.load(self.db, D)
        self.assertFalse(plan.should(p, DATE, D))
        self.assertTrue(plan.should({}, DATE, D))
        self.assertFalse(plan.eligible(D - timedelta(seconds=1)))
        for t in ("2026-12-15 09:10", "2026-12-15 12:06", "2026-12-15 14:59", "2035-12-14 18:12"):
            self.assertFalse(plan.eligible(datetime.fromisoformat(t)))
        prev = datetime.fromisoformat("2026-12-14 23:59")
        p = plan.failed(plan.begin({}, DATE, prev), prev)
        self.assertFalse(plan.should(p, DATE, prev + timedelta(minutes=4)))
        self.assertTrue(plan.should(p, DATE, prev + timedelta(minutes=5)))
        self.assertTrue(plan.should(p, DATE, datetime.fromisoformat("2026-12-15 09:09")))
        cfg = dict(enabled=True, network=True)
        self.assertFalse(plan.badge(p, cfg, datetime.fromisoformat("2026-12-15 09:10"))["retry"])

    def test_accept_only_a_dated_and_sufficient_close(self):
        p = plan.begin({}, DATE, D)
        c = dict(complete=True, listed=5200, directoryDay=DATE)
        r = dict(day=DATE, coverage=c, market=dict(n=4160))
        self.assertEqual(plan.after(p, r, D)["status"], "done")
        for kw in (
            dict(market=dict(n=4159)),
            dict(coverage=dict(c, directoryDay="2026-12-12")),
            dict(coverage=dict(c, directoryDay="2026-12-15")),
            dict(coverage=dict(c, complete=False)),
        ):
            self.assertEqual(plan.after(p, dict(r, **kw), D)["status"], "retry")
        later = D + timedelta(hours=10)
        self.assertEqual(
            plan.after(p, dict(r, coverage=dict(c, directoryDay="2026-12-15")), later)["status"], "done"
        )
