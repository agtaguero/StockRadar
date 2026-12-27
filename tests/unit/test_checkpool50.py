"""Public coverage diagnostics must agree with the scout without granting it permission."""

import unittest
from datetime import timedelta
from threading import Event
from unittest.mock import Mock, patch

from radar.ai import decision_inputs, market_inputs, transport
from radar.app import workspace_jobs
from radar.base import timing
from radar.market import listings, snapshots
from radar.market import quotes as feeds
from tests.unit import test_cloud50 as sample
from tests.unit import test_daily50 as app

PRIOR = sample.at("2026-12-11", "15:05:25")
EARLY = sample.at(hms="09:05:27")


class Check(unittest.TestCase):
    def setUp(self):
        self.t = sample.at()
        self.token = Event()
        self.post = Mock()
        self.directory = sample.directory(self.t)
        self.frame = sample.frame(self.t)
        self.enterContext(patch.object(timing, "now", side_effect=lambda: self.t))
        self.fetch = self.enterContext(
            patch.object(snapshots, "fetch", side_effect=lambda *a: self.frame)
        )
        self.cloud = self.enterContext(
            patch.object(transport, "chat", side_effect=AssertionError("No model access"))
        )
        self.addCleanup(self.cloud.assert_not_called)

    def check(self, batch=600):
        return market_inputs.check_pool(self.directory, batch, self.token, self.post)

    def test_same_universe_industry_batching_and_exceptions_as_scout(self):
        self.directory["profiles"] = {c: {"industry": "C 制造业"} for c in sample.SYMBOLS}
        quotes = self.frame["quotes"]
        a, b, c, d, u = sample.SYMBOLS[:5]
        self.frame["noTrades"] = {c: {}}
        del quotes[c], quotes[d]
        quotes[a]["name"] = "ST示例"
        quotes[b]["exRight"] = True
        quotes[u]["time"] = snapshots.stamp(self.t - timedelta(minutes=3))
        result = self.check(300)
        _, scan, groups = market_inputs.sweep(self.directory, 300, self.token, self.post)
        for k in ("day", "listed", "quoted", "valid", "missing", "excluded", "providers", "parts"):
            self.assertEqual(result[k], scan[k])
        self.assertEqual(result["parts"], len(groups))
        self.assertEqual(result["valid"], len(sample.SYMBOLS) - 5)
        self.assertEqual((result["noTrades"], result["missing"]), (1, 2))
        self.assertTrue(result["live"] and result["strict"] and result["enough"])
        self.assertEqual(result["providers"], {"腾讯证券": len(sample.SYMBOLS) - 2})
        raw = snapshots.dump(result)
        for s in (sample.PRIVATE, "模拟甲", "制造业", "quotes", str(sample.LAST)):
            self.assertNotIn(s, raw)

    def test_both_coverage_thresholds_and_never_accept_small_local_list(self):
        quotes = self.frame["quotes"]
        for n in (5000, 4999, 4168, 4167, 0):
            self.frame["quotes"] = {c: quotes[c] for c in sample.SYMBOLS[:n]}
            r = self.check()
            self.assertEqual(r["valid"], n)
            self.assertEqual(r["strict"], n >= 5000)
            self.assertEqual(r["enough"], n >= 4168)
            self.assertEqual(bool(r["parts"]), r["enough"])
            if not r["enough"]:
                with self.assertRaisesRegex(ValueError, "八成"):
                    decision_inputs.population(self.frame, self.t)
        with patch.object(snapshots, "for_quotes", return_value=dict(self.directory, complete=False)):
            with self.assertRaisesRegex(ValueError, "完整清单"):
                self.check()

    def test_receipt_day_mismatch_stale_and_new_listing_disallow_scan(self):
        for changed in (
            {"complete": False},
            {"listed": len(sample.SYMBOLS) - 1},
            {"phase": timing.CLOSED},
            {"date": "2026-12-11"},
            {"started": "2026-12-14 09:22:00"},
            {"observed": "2026-12-14 09:31:11"},
        ):
            with self.subTest(changed), patch.dict(self.frame, changed), self.assertRaises(ValueError):
                self.check()
        self.t = sample.at(hms="09:36:20")
        with self.assertRaisesRegex(ValueError, "耗时过长"):
            self.check()

    def test_priors_are_only_close_samples_until_open(self):
        for t in (sample.at("2026-12-12"), EARLY, PRIOR):
            with self.subTest(t):
                self.t = t
                self.directory = sample.directory(PRIOR)
                self.frame = dict(sample.frame(PRIOR), phase=timing.phase(t))
                self.frame["quotes"][sample.FIRST]["time"] = "2026-12-11 14:59:50"
                r = self.check()
                self.assertFalse(r["live"])
                self.assertEqual((r["day"], r["directoryDay"]), ("2026-12-11",) * 2)
                self.assertEqual(r["checked"], snapshots.stamp(t))
                self.assertEqual(r["valid"], len(sample.SYMBOLS) - 1)
                self.assertEqual(r["excluded"], {"缺当日确认收盘": 1})
                with self.assertRaisesRegex(ValueError, "盘中报价"):
                    decision_inputs.population(self.frame, t)

    def test_bad_batch_auction_break_and_cancelled_do_not_start_network(self):
        with patch.object(snapshots, "for_quotes") as discover:
            for batch in (None, 600.0, True, "600", 199, 801):
                with self.assertRaisesRegex(ValueError, "每批数量"):
                    self.check(batch)
            for tick in ("11:30:15", "12:25:09", "14:58:50"):
                self.t = sample.at(hms=tick)
                with self.assertRaises(ValueError):
                    self.check()
            self.t = sample.at()
            self.token.set()
            with self.assertRaises(InterruptedError):
                self.check()
            discover.assert_not_called()
            self.fetch.assert_not_called()

    def test_crossing_midday_between_collect_and_inspection(self):
        def collect(*a):
            self.t = sample.at(hms="13:03:01")
            return self.directory

        with patch.object(snapshots, "for_quotes", side_effect=collect):
            with self.assertRaisesRegex(ValueError, "跨越"):
                self.check()
            self.fetch.assert_not_called()
        self.t = sample.at()

        def fetch(*a):
            self.t = sample.at(hms="13:03:01")
            return self.frame

        with patch.object(snapshots, "fetch", side_effect=fetch):
            with self.assertRaises(ValueError):
                self.check()


class Catalog(unittest.TestCase):
    def setUp(self):
        self.token = Event()
        self.t = EARLY
        self.enterContext(patch.object(timing, "now", side_effect=lambda: self.t))
        self.get = self.enterContext(patch.object(listings, "public", side_effect=listings.Unavailable))
        self.paging = self.enterContext(patch.object(feeds, "iter_market", return_value=[]))

    def read(self, directory):
        return snapshots.for_quotes(directory, {}, self.token, Mock())

    def refresh(self, directory):
        return snapshots.for_quotes(directory, {}, self.token, Mock(), retry_profiles=True)

    def official(self, clock):
        names = sample.directory(clock)["names"]
        profiles = {c: dict(industry="C 制造业", listed="2018-07-10") for c in names}
        return dict(
            names=names, profiles=profiles, source=listings.SOURCE, complete=True, day=str(clock.date())
        )

    def test_recover_only_the_same_verified_market_on_a_later_request(self):
        self.t = sample.at("2026-12-12", "13:02:00")
        self.paging.return_value = [[dict(code=c, name="示例甲") for c in sample.SYMBOLS]]
        previous = self.refresh({})
        self.assertEqual(previous["source"], snapshots.BACKUP_LIST)
        self.assertIn("行业", previous["warning"])
        self.assertEqual(self.get.call_count, 1)  # no automatic retry after rejection
        self.get.reset_mock()
        self.get.side_effect = None
        self.get.return_value = self.official(PRIOR)
        self.assertIs(self.read(previous), previous)
        self.get.assert_not_called()
        result = self.refresh(previous)
        self.get.assert_called_once_with("2026-12-12", self.token, for_close=True)
        self.assertEqual(result["closeOnly"], str(PRIOR.date()))
        self.assertEqual(result["source"], listings.SOURCE)
        self.assertEqual(result["names"].keys(), previous["names"].keys())
        self.assertEqual(result["profiles"][sample.FIRST]["industry"], "C 制造业")
        self.assertNotIn("profiles", previous)
        self.assertEqual(self.paging.call_count, 1)

    def test_mismatched_profiles_never_replace_the_market_or_start_a_second_pagination(self):
        self.t = sample.at()
        previous = sample.directory(self.t)
        official = self.official(self.t)
        other = {**official["names"], "688099": "样本乙"}
        del other[sample.FIRST]
        self.get.side_effect = None
        for changed in [
            dict(day=str(PRIOR.date())),
            dict(names=other),
            dict(profiles={}),
            dict(complete=False),
            dict(source="unverified"),
        ]:
            with self.subTest(keys=list(changed)):
                self.get.return_value = dict(official, **changed)
                result = self.refresh(previous)
                self.assertIs(result["names"], previous["names"])
                self.assertIn("行业", result["warning"])
                self.assertNotIn("profiles", result)
        self.get.side_effect = listings.Unavailable
        self.assertIn("行业", self.refresh(previous)["warning"])
        self.paging.assert_not_called()

    def test_recovery_respects_cancellation_and_market_open(self):
        previous = sample.directory(EARLY)

        def cross_open(*args, **kwargs):
            self.t = sample.at()
            return self.official(PRIOR)

        self.get.side_effect = cross_open
        with self.assertRaisesRegex(ValueError, "跨越开盘"):
            self.refresh(previous)
        self.get.side_effect = lambda *a, **kw: self.token.set()
        with self.assertRaises(InterruptedError):
            self.refresh(previous)
        with self.assertRaises(InterruptedError):
            self.refresh(previous)
        self.assertEqual(self.get.call_count, 2)
        self.paging.assert_not_called()

    def test_cached_directory_restricted_until_open_and_not_eligible_for_scout(self):
        previous = sample.directory(PRIOR)
        directory = self.read(previous)
        self.assertNotIn("closeOnly", previous)
        self.assertEqual(directory["closeOnly"], previous["day"])
        self.assertIn("上次收盘", directory["warning"])
        self.get.assert_not_called()
        self.paging.assert_not_called()
        with self.assertRaisesRegex(ValueError, "今天的完整"):
            market_inputs.collect(directory, self.token, Mock())
        self.get.assert_called_once_with(sample.DAY, self.token)
        self.t = sample.at()
        with self.assertRaisesRegex(ValueError, "已过期"):
            snapshots.fetch(directory, self.token)
        current = sample.directory(self.t)
        self.get.side_effect = None
        self.get.return_value = current
        self.assertIs(self.read(directory), current)
        self.assertIs(market_inputs.collect(current, self.token, Mock()), current)
        self.assertEqual(self.get.call_count, 2)

    def test_already_published_today_excludes_new_listings_for_previous_close_only(self):
        current = sample.directory(EARLY)
        current["profiles"] = {
            sample.FIRST: dict(listed=sample.DAY),
            sample.LAST: dict(listed="2023-02-13"),
        }
        directory = self.read(current)
        self.assertNotIn(sample.FIRST, directory["names"])
        self.assertNotIn(sample.FIRST, directory["profiles"])
        self.assertIn(sample.LAST, directory["names"])
        self.assertEqual(directory["day"], str(PRIOR.date()))
        self.assertIn(sample.FIRST, current["names"])
        self.assertIs(market_inputs.collect(current, self.token, Mock()), current)

    def test_older_than_previous_or_network_spanning_open_rejected(self):
        older = sample.directory(PRIOR - timedelta(days=1))
        with self.assertRaisesRegex(ValueError, "完整清单"):
            market_inputs.check_pool(older, 600, self.token, Mock())
        self.get.assert_called_once_with(sample.DAY, self.token, for_close=True)

        def cross(*a, **kw):
            self.t = sample.at()
            return sample.directory(PRIOR)

        self.get.side_effect = cross
        with self.assertRaisesRegex(ValueError, "跨越开盘"):
            self.read({})


class Desk(unittest.TestCase):
    setUp = app.App.setUp
    launch = app.App.launch
    finish = app.App.finish

    def test_manual_market_refresh_can_restore_a_cached_backup_but_background_does_not_retry(self):
        self.now = sample.at()
        previous = self.d.directory = sample.directory(self.now)
        official = dict(previous, source=listings.SOURCE, profiles={c: {} for c in previous["names"]})
        with (
            patch.object(listings, "public", return_value=official) as read,
            patch.object(feeds, "iter_market", side_effect=AssertionError("unexpected second listing")),
            patch.object(snapshots, "fetch", side_effect=AssertionError("names only")),
        ):
            self.d.refresh_market(names_only=True)
            self.finish(workspace_jobs.WIDE)
            read.assert_not_called()
            self.d.request("updateMarket50", dict(namesOnly=True))
            self.finish(workspace_jobs.WIDE)
            read.assert_called_once()
        self.assertEqual(snapshots.stored(self.db, "directory"), official)

    def test_inspection_result_is_ephemeral_and_cancelled_result_ignored(self):
        self.now = sample.at()
        self.d.directory = sample.directory(self.now)
        self.assertIsNone(self.d.badge()["poolCheck"])
        writes = self.db.total_changes
        with patch.object(snapshots, "fetch", return_value=sample.frame(self.now)):
            self.d.request(workspace_jobs.POOL, {})
            with self.assertRaisesRegex(ValueError, "正在进行"):
                self.d.request(workspace_jobs.POOL, {})
            with self.assertRaises(ValueError):
                self.d.request("updateMarket50", {})
            self.finish(workspace_jobs.POOL)
        result = self.d.badge()["poolCheck"]
        self.assertEqual(result["valid"], len(sample.SYMBOLS))
        self.assertFalse(self.d.frame)
        self.d.request(workspace_jobs.POOL, {"batch": 500})
        self.assertIsNone(self.d.badge()["poolCheck"])
        old = self.b.jobs[workspace_jobs.POOL]
        self.d.request("stopWork50", {"name": workspace_jobs.POOL})
        self.assertTrue(old.is_set())
        self.d.receive(workspace_jobs.POOL, "done", result, old)
        self.assertIsNone(self.d.badge()["poolCheck"])
        self.assertEqual(self.db.total_changes, writes)
        self.d.detach()
        self.assertIsNone(self.d.pool_check)

    def test_mark_sample_stale_once_only_without_another_network_request(self):
        for before, after, live in (
            (sample.at(), sample.at() + timedelta(seconds=121), True),
            (sample.at(hms="11:29:15"), sample.at(hms="11:30:00"), True),
            (sample.at(hms="14:56:55"), sample.at(hms="14:57:20"), True),
            (EARLY, sample.at(), False),
            (PRIOR, EARLY, False),
            (sample.at(), sample.at() - timedelta(minutes=1), True),
        ):
            with self.subTest(before, after=after):
                self.packets.clear()
                self.d.pool_check = dict(checked=snapshots.stamp(before), live=live)
                self.d._expire_pool(before)
                self.assertFalse(self.packets)
                self.d._expire_pool(after)
                self.d._expire_pool(after)
                self.assertEqual(len(self.packets), 1)
                self.assertTrue(self.packets[0]["workBadge50"]["poolCheck"]["stale"])
                self.assertFalse(self.b.jobs)

    def test_demo_invalid_configuration_and_busy_desk_rejected(self):
        with self.assertRaisesRegex(ValueError, "每批数量"):
            self.d.request(workspace_jobs.POOL, {"batch": 199})
        for task in ("cloudList50", "cloudMarket50", workspace_jobs.CLOSE):
            with patch.dict(self.b.jobs, {task: Event()}), self.assertRaises(ValueError):
                self.d.request(workspace_jobs.POOL, {})
        with patch.object(self.core, "mode", "demo"), self.assertRaisesRegex(ValueError, "联网行情"):
            self.d.request(workspace_jobs.POOL, {})
        self.assertNotIn(workspace_jobs.POOL, self.b.jobs)
