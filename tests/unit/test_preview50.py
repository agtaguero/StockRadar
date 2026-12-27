"""Interactive first quotes must never leak into the investment or research data."""

import unittest
from datetime import timedelta
from unittest.mock import patch

from radar.app import workspace_jobs
from radar.base import timing
from radar.market import snapshots
from tests.unit import test_daily50 as example
from tests.unit.test_daily50 import DATE, D, P, S, quote, snapshot

WIDE = workspace_jobs.WIDE
T = D.replace(hour=10)
LIST = dict(names={S: "贵州茅台", P: "平安银行"}, day=DATE, source="交易所", complete=True)


class VisibleOnly(unittest.TestCase):
    setUp = example.App.setUp
    launch = example.App.launch
    finish = example.App.finish

    def start(self, *, names=False):
        self.now = T
        self.d.request("updateMarket50", dict(namesOnly=names))
        self.d.request("watchQuotes50", dict(codes=[P, S]))
        return self.b.jobs[WIDE]

    def page(self, **options):
        return self.d.request("market50", dict(preview=True, **options))["rows"]

    def test_only_names_does_not_fetch_or_overwrite_an_earlier_quote(self):
        prior = snapshot(quote(S, 11, t=T), quote(P, 9, t=T))
        self.d.offer(dict(LIST, day="2026-12-11"), prior)
        self.finish(workspace_jobs.CACHE)
        self.start(names=True)
        self.assertTrue(self.d.badge()["namesOnly"])
        with (
            patch.object(snapshots, "discover", return_value=LIST),
            patch.object(snapshots, "fetch") as spy,
        ):
            self.finish(WIDE)
            spy.assert_not_called()
        self.assertEqual(snapshots.stored(self.db, "directory"), LIST)
        self.assertEqual(snapshots.stored(self.db, "snapshot"), prior)
        self.assertEqual([r["code"] for r in self.page(by="pct")], [S, P])
        self.assertEqual(self.d.badge()["catalog"]["listed"], 2)
        self.assertFalse(self.d.badge()["namesOnly"])
        self.assertFalse(self.b.jobs)
        with self.assertRaises(ValueError):
            self.d.request("updateMarket50", dict(namesOnly=True, review=True))

    def test_display_conflict_withdrawal_recovery_and_publication(self):
        self.start()

        def pages(*a):
            yield [quote(P, 11, t=T), *(quote(c, t=T) for c in snapshots.BENCHMARKS)]
            shown = self.page()
            self.assertTrue(shown[0]["preview"])
            self.assertEqual(shown[0]["price"], 11)
            self.assertNotIn("price", shown[1])
            self.assertEqual(len(self.page(side="unknown")), 2)
            self.assertNotIn("price", self.d.request("market50", {})["rows"][0])
            self.assertFalse(self.d.quote(P))
            self.assertFalse(self.d.frame)
            self.assertFalse(self.d.prices)
            self.assertFalse(self.core.q)
            self.assertFalse(snapshots.stored(self.db, "snapshot"))
            self.assertNotIn("count", self.d.badge()["scope"])
            with self.assertRaises(ValueError):
                self.d.request("adopt50", dict(code=P))
            yield [quote(P, 11.1, t=T)]
            self.assertNotIn("price", self.page()[0])
            self.now += timedelta(seconds=1)
            yield [quote(P, 11.1, t=self.now), quote(S, 12, t=self.now)]
            self.assertEqual([r["code"] for r in self.page(by="pct")], [P, S])
            self.assertEqual(sum(1 for x in self.packets if x.get("previewQuotes50")), 3)
            self.assertTrue(all(r["preview"] for r in self.page()))

        with (
            patch.object(snapshots, "discover", return_value=LIST),
            patch.object(snapshots, "_pages", side_effect=pages),
        ):
            self.finish(WIDE)
        rows = self.page(by="pct")
        self.assertEqual([r["code"] for r in rows], [S, P])
        self.assertFalse(any(r["preview"] for r in rows))
        self.assertFalse(self.d.pending_prices)
        self.assertEqual(self.d.badge()["scope"]["count"], 2)
        self.assertFalse(self.core.q)
        self.assertNotIn("preview", snapshots.stored(self.db, "snapshot")["quotes"][P])

    def partial(self, tick=T):
        token = self.start()
        self.d.receive(WIDE, "listing", (LIST, snapshots.index(LIST, {}), snapshots.dump(LIST)), token)
        self.d.receive(WIDE, "previews", (snapshots.phase_key(T), {P: quote(P, 11, t=tick)}), token)
        return token

    def test_explicit_stop_or_error_drops_temporary_values_and_ignores_late_results(self):
        for action in ("stop", "error", "detach"):
            token = self.partial()
            self.assertTrue(self.page()[0]["preview"])
            if action == "stop":
                self.d.request("stopWork50", {"name": WIDE})
            elif action == "error":
                self.d.receive(WIDE, "error", "网络异常", token)
            else:
                self.d.detach()
            self.assertFalse(self.d.pending_prices)
            self.d.receive(WIDE, "previews", (snapshots.phase_key(T), {P: quote(P, 11, t=T)}), token)
            self.assertNotIn("price", self.page()[0])
            self.assertFalse(self.d.pending_prices)

    def test_expiry_phase_boundary_and_same_second_disagreement(self):
        token = self.partial()
        self.d.prices[P] = quote(P, 9.5, t=T)
        self.assertEqual(self.page()[0]["quality"], "报价冲突")
        self.d.prices[P] = quote(P, 10, t=T + timedelta(seconds=1))
        self.assertEqual(self.page()[0]["price"], 10)
        self.d.prices[P] = quote(P, 9, t=T - timedelta(seconds=1))
        self.assertTrue(self.page()[0]["preview"])
        self.now += timedelta(seconds=121)
        self.d._expire_previews(self.now)
        self.assertFalse(self.d.pending_prices)
        self.assertTrue(self.packets[-1]["previewQuotes50"])
        self.now = T.replace(hour=11, minute=30, second=58)
        self.d.receive(
            WIDE, "previews", (snapshots.phase_key(self.now), {P: quote(P, 11, t=self.now)}), token
        )
        self.assertTrue(self.page()[0]["preview"])
        self.now += timedelta(seconds=3)
        self.assertEqual(timing.phase(self.now), timing.NOON)
        self.assertFalse(self.page()[0]["preview"])
        self.d._expire_previews(self.now)
        self.assertFalse(self.d.pending_prices)


if __name__ == "__main__":
    unittest.main()
