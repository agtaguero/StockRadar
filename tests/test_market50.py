"""Partial page updates do not change ranks or turn a page change into a network loop."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import test_daily50 as example
from test_daily50 import DATE, P, S, quote, snapshot

from radar import feeds
from radar.market50 import stamp
from radar.work50 import CACHE, VIEW


class Visible(unittest.TestCase):
    setUp = example.App.setUp
    launch = example.App.launch
    finish = example.App.finish

    def start(self):
        self.now = datetime.fromisoformat(DATE + " 10:00:10")
        self.d.cfg["enabled"] = False
        f = snapshot(
            quote(S, 10.8, t=self.now, name="贵州茅台"), quote(P, 10.2, t=self.now, name="平安银行")
        )
        self.d.offer(dict(names={S: "贵州茅台", P: "平安银行"}), f)
        self.finish(CACHE)

    def view(self, codes, full=False):
        self.d.request("watchQuotes50", dict(codes=codes, detail=full))
        self.d.poll(self.now)

    def test_snapshot_ranks_and_personal_scope(self):
        self.start()
        self.now += timedelta(seconds=5)
        self.view([S, P])
        with patch.object(
            feeds, "fetch_quotes", return_value=[quote(S, 9.5, t=self.now, name="贵州茅台")]
        ):
            self.finish(VIEW)
        result = self.d.request("market50", dict(by="pct", side="up"))
        self.assertEqual([r["code"] for r in result["rows"]], [S, P])
        first = result["rows"][0]
        self.assertEqual(first["change"], -5)
        self.assertGreater(first["time"], first["rankedAt"])
        self.assertTrue(result["badge"]["issues"][VIEW])
        self.core.db.watch(S, "自选", "绝非行情数据")
        self.core.db.watch(P, "黑名单", "我的笔记")
        self.core.db.position(P, 12.0, 200)
        self.core.db.position("600000", 9.9, 400)
        found = self.d.request("market50", dict(scope="watch"))
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["rows"][0]["code"], S)
        self.assertNotIn("绝非行情数据", str(found))
        held = self.d.request("market50", dict(scope="held", by="code"))
        self.assertEqual(held["total"], 2)
        self.assertEqual(held["rows"][-1]["quality"], "无报价")
        with self.assertRaises(ValueError):
            self.d.request("market50", dict(scope="SQL"))
        self.assertFalse(self.core.q)

    def test_switch_aborts_stale_response_and_first_next_visible_tick_refreshes(self):
        self.start()
        self.view([S])
        old = self.b.jobs[VIEW]
        self.view([S])
        self.assertIs(old, self.b.jobs[VIEW])
        self.now += timedelta(seconds=5)
        self.view([P])
        self.assertTrue(old.is_set())
        self.d.receive(VIEW, "done", [quote(S, 9.0, t=self.now)], old)
        self.assertNotIn(S, self.d.prices)
        with patch.object(
            feeds, "fetch_quotes", return_value=[quote(P, 10.6, t=self.now), quote(S, t=self.now)]
        ):
            self.finish(VIEW)
        self.assertEqual(list(self.d.prices), [P])
        self.assertNotIn(VIEW, self.d.issues)
        self.view([P])
        self.assertFalse(self.b.jobs)
        self.now += timedelta(seconds=5)
        self.view([P], True)
        with patch.object(
            feeds, "fetch_quotes", return_value=[quote(P, 10.2, t=self.now - timedelta(seconds=10))]
        ) as call:
            self.finish(VIEW)
        call.assert_called_once_with([P], book=P)
        self.assertEqual(self.d._quote(P)["price"], 10.6)
        self.view([S])
        self.d.receive(VIEW, "error", "网络暂不可用", self.b.jobs[VIEW])
        self.assertIn(VIEW, self.d.issues)
        self.view([])
        self.assertFalse(self.b.jobs)
        self.assertNotIn(VIEW, self.d.issues)
        self.assertEqual(self.d.prices[P]["time"], stamp(self.now - timedelta(seconds=5)))

    def test_quote_cache_is_bounded_to_eight_pages_and_does_not_extend_core(self):
        self.start()
        for i in range(10):
            self.now += timedelta(seconds=5)
            codes = [f"60{n:04d}" for n in range(30 * i, 30 * i + 30)]
            self.view(codes)
            self.d.receive(VIEW, "done", [quote(c, t=self.now) for c in codes], self.b.jobs[VIEW])
        self.assertEqual(len(self.d.prices), 240)
        self.assertNotIn("600000", self.d.prices)
        self.assertFalse(self.core.q)
