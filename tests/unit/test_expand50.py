"""Automatic expansion: consent, data minimization, day boundary and replay-safe writes."""

import unittest
from datetime import timedelta
from threading import Event
from unittest.mock import patch

from radar.app import market_desk as work50
from radar.app import workspace_jobs
from radar.app.market_desk import CLOSE, EXTRA
from radar.market import inputs as research50
from radar.market import peer_valuation as value50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.research import close_downloads as expand50
from radar.research import close_review as daily50
from radar.research import price_downloads as supplement50
from tests.unit import test_daily50 as example
from tests.unit.test_daily50 import DATE, D, P, S, quote, report, series, snapshot
from tests.unit.test_value50 import value

OPTS = dict(enabled=True, network=True, expand=True, confirmExpansion=True)
ALT = "600123"


class Schedule(unittest.TestCase):
    setUp = example.App.setUp
    launch = example.App.launch
    finish = example.App.finish

    def prepare(self):
        self.core.db.watch(S, "自选", "隐私字段")
        self.core.db.position(S, 9.72, 800)
        self.core.db.watch(ALT, "黑名单", "忽略")
        d = dict(names={P: "一", S: "二", ALT: "三"}, complete=True, day=DATE, source="交易所")
        f = dict(snapshot(quote(P), quote(S), quote(ALT)), complete=True)
        for k, v in [("directory", d), ("snapshot", f), ("closing", f)]:
            market50.save(self.db, k, v)
        self.enterContext(patch.object(market50, "MIN_LIST", 3))
        self.enterContext(patch.object(supplement50, "DELAY", 0))
        self.d.directory = d
        self.d.frame = f
        self.d.request("schedule50", OPTS)
        self.d.start_review(False)
        self.finish(CLOSE)
        self.d.set_plan(dict(day=DATE, status="done", attempt=1))
        self.d.poll(self.now)
        self.assertIn(EXTRA, self.b.jobs)
        self.assertEqual(self.d.badge()["expansion"]["status"], "running")
        return self.b.jobs[EXTRA]

    def test_explicit_permission_only_and_hours(self):
        for opt in (
            dict(confirmExpansion=1),
            dict(enabled=False),
            dict(network=False),
            dict(expand=1),
            dict(confirmExpansion=False),
        ):
            with self.assertRaises(ValueError):
                self.d.request("schedule50", OPTS | opt)
        self.assertFalse(self.d.cfg["expand"])
        done = dict(day=DATE, status="done")
        self.assertTrue(expand50.eligible(OPTS, done, {}, DATE, D))
        for h, m in ((9, 10), (10, 25), (12, 33), (14, 0), (15, 4), (15, 10)):
            t = D.replace(hour=h, minute=m) + timedelta(days=1)
            self.assertFalse(expand50.eligible(OPTS, done, {}, DATE, t))
        for f in ("failed", "cancelled", "retry", "running"):
            self.assertFalse(expand50.eligible(OPTS, dict(done, status=f), {}, DATE, D))
        self.assertFalse(expand50.eligible(dict(OPTS, expand=False), done, {}, DATE, D))
        self.assertFalse(expand50.eligible(OPTS, done, dict(day=DATE), DATE, D))

    def test_stop_after_one_batch_or_disable_only_extra_prevents_late_publication(self):
        token = self.prepare()
        self.d.receive(EXTRA, "reports", [report(S)], token)
        self.d.request("stopWork50", dict(name=EXTRA))
        self.assertTrue(token.is_set())
        self.assertTrue(self.d.cfg["expand"])
        self.assertEqual(self.d.plan["status"], "done")
        self.d.receive(EXTRA, "reports", [report(P)], token)
        self.assertEqual([row[0] for row in self.db.execute("SELECT code FROM finance28")], [S])
        self.d.poll(self.now)
        self.assertFalse(self.b.jobs)
        self.assertEqual(self.d.expansion.state["status"], "stopped")
        self.assertEqual(self.d.expansion.state["saved"]["report"], 1)

    def test_revoke_in_flight(self):
        token = self.prepare()
        self.d.request("schedule50", dict(enabled=True, network=True))
        self.assertTrue(token.is_set())
        self.d.receive(EXTRA, "bars", (P, series(P)), token)
        self.assertFalse(self.core.bars(P))
        self.assertFalse(self.d.cfg["expand"])
        self.assertTrue(self.d.cfg["network"])
        self.assertEqual(self.d.expansion.state["status"], "stopped")

    def test_restart_will_not_resend_interrupted_or_complete_jobs(self):
        token = self.prepare()
        self.d.detach()
        self.assertTrue(token.is_set())
        self.d = work50.Desk(self.b)
        self.d.attach()
        self.finish(workspace_jobs.CACHE)
        self.d.poll(self.now)
        self.assertTrue(self.d.cfg["expand"])
        self.assertEqual(self.d.expansion.state["status"], "interrupted")
        self.assertFalse(self.b.jobs)

    def test_success_revises_without_overwriting_original_or_sending_positions(self):
        self.prepare()
        first = daily50.page(self.db)["report"]
        self.assertEqual(first["revision"], 1)
        with (
            patch.object(value50, "fetch", return_value={c: value(c) for c in (S, P)}) as prices,
            patch.object(
                research50, "enrich", side_effect=lambda codes, *a, **kw: {c: report(c) for c in codes}
            ) as reports,
            patch.object(feeds, "fetch_history", side_effect=lambda *a, **kw: series(n=100)) as history,
        ):
            self.finish(EXTRA)
        self.assertEqual([r.args[0] for r in history.call_args_list], [S, P])
        self.assertEqual(set(prices.call_args.args[1]), {S, P, ALT})
        self.assertEqual(set(reports.call_args.args[0]), {P, S, ALT})
        for tool in (prices, reports, history):
            self.assertNotIn("隐私字段", str(tool.call_args_list))
            self.assertNotIn("9.72", str(tool.call_args_list))
        state = self.d.expansion.state
        self.assertEqual(state["status"], "partial")
        self.assertEqual(state["saved"], dict(value=2, report=3, bars=2))
        self.assertEqual(state["needed"], dict(value=3, report=3, bars=2))
        self.assertEqual(list(self.b.jobs), [CLOSE])
        self.finish(CLOSE)
        latest = daily50.page(self.db)["report"]
        self.assertEqual(latest["revision"], 2)
        self.assertEqual(latest["expanded"]["saved"], state["saved"])
        self.assertEqual(latest["coverage"]["series"], 2)
        self.assertEqual(latest["coverage"]["reports"], 2)
        self.assertEqual(daily50.page(self.db, dict(day=DATE, revision=1))["report"], first)
        self.d.poll(self.now)
        self.assertFalse(self.b.jobs)

    def test_stop_on_rate_limit_and_invalid_clock_without_advancing_revision(self):
        self.prepare()
        with (
            patch.object(value50, "fetch", side_effect=feeds.FeedError("HTTP 429")),
            patch.object(feeds, "fetch_history") as history,
            patch.object(research50, "enrich") as reports,
        ):
            self.finish(EXTRA)
        history.assert_not_called()
        reports.assert_not_called()
        self.assertFalse(self.b.jobs)
        self.assertEqual(self.d.expansion.state["status"], "partial")
        self.assertTrue(any("限流" in x for x in self.d.expansion.state["issues"]))
        self.now = D.replace(hour=9, minute=11) + timedelta(days=1)
        with patch.object(value50, "fetch") as fetch:
            r = expand50.run(self.path, {}, DATE, Event(), lambda *a: None)
        fetch.assert_not_called()
        self.assertIn("时段", r["issues"][0])

    def test_yields_before_trading_and_declines_a_mismatched_directory(self):
        self.prepare()

        def after(*args):
            self.now = D.replace(hour=9, minute=10) + timedelta(days=1)
            return {P: value(P)}

        with (
            patch.object(value50, "fetch", side_effect=after),
            patch.object(research50, "enrich") as reports,
        ):
            self.finish(EXTRA)
        reports.assert_not_called()
        self.assertFalse(self.d.expansion.changed())
        self.assertIn("时段", self.d.expansion.state["issues"][0])
        self.now = D
        market50.save(self.db, "directory", dict(self.d.directory, day="2026-12-11"))
        with patch.object(value50, "fetch") as fetch:
            result = expand50.run(self.path, {}, DATE, Event(), lambda *a: None)
        fetch.assert_not_called()
        self.assertTrue(result["issues"])

    def test_nightly_batch_limits_and_reproducible_rotation(self):
        self.prepare()
        codes = [f"{i:06d}" for i in range(1, 333)]
        seen = []

        def enrich(batch, *a, **kw):
            seen.extend(batch)
            return {c: report(c) for c in batch}

        token = Event()
        with (
            patch.object(research50, "enrich", side_effect=enrich),
            patch.object(token, "wait", return_value=False),
        ):
            result = expand50.financials(self.path, codes, D, token, lambda *a: None, automatic=True)
        self.assertEqual(len(set(seen)), 200)
        self.assertEqual(result["needed"]["report"], 200)
        self.assertEqual(seen, sorted(codes, key=lambda c: supplement50.rotation(DATE, c))[:200])
        self.assertNotEqual(
            seen, sorted(codes, key=lambda c: supplement50.rotation("2026-12-15", c))[:200]
        )
        wanted = set(codes) - set(seen)
        seen.clear()
        with (
            patch.object(research50, "enrich", side_effect=enrich),
            patch.object(token, "wait", return_value=False),
        ):
            expand50.financials(
                self.path, codes, D, token, lambda *a: None, automatic=True, preferred=wanted
            )
        self.assertEqual(len(seen), 200)
        self.assertEqual(set(seen[: len(wanted)]), wanted)


if __name__ == "__main__":
    unittest.main()
