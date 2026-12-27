"""Bounded public daily downloads. Exercise the real SQLite owner, cancellation and restart."""

import unittest
from datetime import timedelta
from unittest.mock import patch

from radar.app import market_desk as work50
from radar.app import workspace_jobs, workspace_requests
from radar.market import flow_evidence as flow50
from radar.market import inputs as research50
from radar.market import quotes as feeds
from radar.research import close_review as daily50
from radar.research import price_downloads as supplement50
from tests.unit import test_daily50 as example
from tests.unit.test_daily50 import DATE, D, P, S, quote, series, snapshot


class Checks(unittest.TestCase):
    def test_raw_tail_alignment_and_dated_continuity(self):
        bars = series(n=120)
        for reason, case in [
            ("not enough", bars[-20:]),
            ("missing", bars[:-5] + bars[-4:]),
            ("suspended", bars[:-1] + [dict(bars[-1], suspended=True)]),
            ("future only", [dict(bars[-1], date="2026-12-15")]),
            ("provisional", bars[:-1] + [dict(bars[-1], finalized=False)]),
            ("different code", bars[:-1] + [dict(bars[-1], code=P)]),
            ("unidentified", bars[:-1] + [dict(bars[-1], source="本地 CSV")]),
            ("unconfirmed high", bars[:-1] + [dict(bars[-1], high=9)]),
            ("adjusted", bars[:-1] + [dict(bars[-1], adjusted=True)]),
            ("gap", bars[:-1] + [dict(bars[-1], high=12.20)]),
            ("ex", bars[:-1] + [dict(bars[-1], exRight=True)]),
            ("bad", bars[:-1] + [None]),
        ]:
            with self.subTest(reason):
                self.assertEqual(supplement50.checked(S, case, DATE, quote()), [])
        for row in [quote(price=10.41), quote(prev=10.01), quote(P), quote(exRight=True)]:
            self.assertEqual(supplement50.checked(S, bars, DATE, row), [])
        self.assertEqual(
            supplement50.checked(S, bars + [dict(bars[-1], date="2026-12-15")], DATE, quote()), bars
        )
        self.assertEqual(supplement50.checked(S, bars[:2] + bars[20:], DATE, quote()), bars[20:])


class Supply(unittest.TestCase):
    setUp = example.App.setUp
    finish = example.App.finish
    launch = example.App.launch
    calculate = example.App.calculate

    def prepare(self):
        self.core.db.watch(S, "自选", "隐私")
        self.core.db.position(P, 10, 100)
        self.core.db.watch("600000", "黑名单", "不联网")
        self.d.frame = snapshot(quote(), quote(P, amount=2_000_000), quote("600000"), quote("600100"))
        self.addCleanup(patch.stopall)
        patch.object(supplement50, "DELAY", 0).start()
        return patch.object(feeds, "fetch_history", side_effect=lambda *a, **kw: series(n=100)).start()

    def start(self, scope="personal"):
        self.d.request("deepenBars50", dict(scope=scope, confirm=True))

    def test_scope_requires_opt_in_ignores_blacklist_and_reuses_on_restart(self):
        public = self.prepare()
        for x in [
            {},
            dict(scope="personal"),
            dict(confirm=1, scope="next"),
            dict(confirm=True, scope="xx"),
        ]:
            with self.assertRaises(ValueError):
                self.d.request("deepenBars50", x)
        self.start()
        for k, x in [("refreshClose50", {}), ("deepen50", dict(confirm=True)), ("updateMarket50", {})]:
            with self.assertRaises(ValueError):
                self.d.request(k, x)
        self.finish(workspace_jobs.BARS)
        self.assertEqual({x.args[0] for x in public.call_args_list}, {S, P})
        self.assertEqual(len(self.core.bars(S)), 100)
        self.assertEqual(len(self.core.bars(P)), 100)
        self.assertEqual(self.db.execute("SELECT count(*) FROM bars32").fetchone()[0], 200)
        self.finish(workspace_jobs.CLOSE)
        self.assertEqual(daily50.page(self.db)["report"]["coverage"]["series"], 1)
        self.d.detach()
        self.d = work50.Desk(self.b)
        self.d.attach()
        self.d.frame = snapshot(quote(), quote(P), quote("600000"), quote("600100"))
        self.start("next")
        self.finish(workspace_jobs.BARS)
        self.assertEqual(public.call_count, 3)
        self.assertEqual(public.call_args.args[0], "600100")
        self.finish(workspace_jobs.CLOSE)
        self.start("all")
        self.finish(workspace_jobs.BARS)
        self.assertEqual(public.call_count, 3)
        self.assertNotIn(workspace_jobs.CLOSE, self.b.jobs)

    def test_confirmed_imports_preserved_including_contradictions(self):
        self.prepare()
        b = series()
        original = dict(b[3], source="本地 CSV", memo="保留")
        self.core.save_bars(S, [original])
        self.assertEqual(supplement50.save(self.core, S, b), 60)
        self.assertEqual(self.core.bars(S)[3], original)
        self.assertEqual(supplement50.save(self.core, S, b), 0)
        disputed = dict(b[-3], close=10.07)
        self.core.save_bars(P, [disputed])
        self.assertEqual(supplement50.save(self.core, P, b), 0)
        self.assertEqual(self.core.bars(P), [disputed])
        self.assertEqual(self.db.execute("SELECT count(*) FROM bars32 WHERE version>1").fetchone()[0], 0)
        self.assertFalse(supplement50.agrees(self.db, P, b))
        self.assertTrue(supplement50.agrees(self.db, S, b))

    def test_manual_stop_keeps_first_symbol_and_drops_late_frames(self):
        public = self.prepare()
        self.start()
        name = workspace_jobs.BARS
        token = self.b.jobs[name]

        def post(event, arg):
            self.d.receive(name, event, arg, token)
            if event == "bars":
                self.d.request("stopWork50", dict(name=name))

        with self.assertRaises(InterruptedError):
            self.pending[name](token, post)
        self.assertTrue(token.is_set())
        self.assertEqual(public.call_count, 1)
        first = public.call_args.args[0]
        self.assertEqual(len(self.core.bars(first)), 100)
        self.d.receive(name, "bars", ("600000", series()), token)
        self.assertFalse(self.core.bars("600000"))
        self.start()
        self.finish(name)
        self.assertEqual(public.call_count, 2)
        self.assertNotEqual(public.call_args.args[0], first)

    def test_stop_after_three_errors_and_missing_close(self):
        public = self.prepare()
        public.side_effect = feeds.FeedError("离线")
        self.d.frame["quotes"].update({c: quote(c) for c in ["600012", "600013", "600014"]})
        self.start("all")
        self.finish(workspace_jobs.BARS)
        self.assertEqual(public.call_count, 3)
        self.assertIn("三次", self.d.issues[workspace_jobs.BARS])
        self.d.frame = {}
        self.start()
        with self.assertRaisesRegex(ValueError, "收盘"):
            self.finish(workspace_jobs.BARS)

    def test_across_session_boundary_abort_and_batch_limit(self):
        public = self.prepare()
        self.d.frame["quotes"].update({c: quote(c) for c in ["600012", "600013"]})
        with patch.object(supplement50, "CHUNK", 1):
            self.start("next")
            self.finish(workspace_jobs.BARS)
            self.assertEqual(public.call_count, 1)
            self.finish(workspace_jobs.CLOSE)
        self.start()
        self.now = D + timedelta(days=1)
        with self.assertRaisesRegex(ValueError, "收盘时点"):
            self.finish(workspace_jobs.BARS)
        self.assertEqual(public.call_count, 1)

    def test_light_close_same_evidence_for_trend_profile_and_training(self):
        public = self.prepare()
        self.d.frame = snapshot(quote())
        with (
            patch.object(research50, "enrich", return_value={}),
            patch.object(flow50, "_batch", return_value=[]),
        ):
            self.d.start_review(True)
            self.finish(workspace_jobs.CLOSE)
            self.assertEqual(public.call_count, 1)
            self.assertEqual(workspace_requests.profile(self.d, S)["tech"]["depth"], 61)
            self.assertEqual(daily50.page(self.db)["report"]["coverage"]["series"], 1)
            self.assertEqual(len(self.core.bars(S)), 100)
            self.d.start_review(True)
            self.finish(workspace_jobs.CLOSE)
            self.assertEqual(public.call_count, 1)
            self.assertEqual(daily50.page(self.db)["report"]["revision"], 1)

    def test_preview_and_manual_csv_do_not_issue_bulk_queries(self):
        public = self.prepare()
        self.d.frame = snapshot(quote(S, source="本地 CSV"))
        self.start()
        with self.assertRaisesRegex(ValueError, "收盘"):
            self.finish(workspace_jobs.BARS)
        self.assertFalse(public.called)
        self.d.detach()
        self.assertFalse(self.b.jobs)
        with patch.object(work50.Desk, "simulated", True), self.assertRaisesRegex(ValueError, "确认"):
            self.start()
