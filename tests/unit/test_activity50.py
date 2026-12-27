"""No-volume observations are read-only and may not become open, close, or tradable prices."""

import unittest
from datetime import timedelta
from threading import Event
from unittest.mock import patch

from radar.app import workspace_jobs
from radar.market import quote_decoders
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.research import company_profile as dossier50
from tests.support.opening_samples461 import wire
from tests.unit import test_daily50 as app
from tests.unit.test_daily50 import DATE, D, P, S, quote

SAMPLE = dict(code=S, time=DATE + " 15:01:00", source="腾讯证券")
LIST = dict(day=DATE, names={S: "示例", P: "银行"}, complete=True, source="示例")


class NoTrades(unittest.TestCase):
    setUp = app.App.setUp
    launch = app.App.launch
    finish = app.App.finish

    def test_no_trade_wire_and_unchanged_trade_keep_separate_destinations(self):
        with (
            patch.object(feeds, "now", return_value=D),
            patch.object(feeds, "providers", return_value=(0, 1)),
            patch.object(feeds, "get_text") as read,
        ):
            read.side_effect = [wire(stamp="15:01:00", price="10.20"), wire(stamp="15:00:58", sina=True)]
            row = dossier50._part("quote", S, D, Event())
            self.assertEqual(row, {"noTrade": SAMPLE})
            self.assertFalse(market50.valid(row))
            read.side_effect = [
                wire(stamp="15:01:00", price="10.20"),
                wire(stamp="15:00:58", price="10.20", matched=True, sina=True),
            ]
            row = dossier50._part("quote", S, D, Event())
            self.assertEqual(row["price"], 10.20)
            self.assertEqual(row["source"], "新浪财经")
            self.assertNotIn("noTrade", row)
        for text in (
            wire(stamp="15:01:00", price="11.1"),
            wire(stamp="15:01:00", volume="20", price="10.20"),
            wire(stamp="09:18:00"),
            wire(stamp="15:00:00", symbol="sh600099", price="10.20"),
        ):
            self.assertFalse(quote_decoders.parse_quotes(text, ["sh" + S], False).no_trades)

    def test_session_clock_and_sanitizing(self):
        self.assertEqual(market50.no_trade(dict(SAMPLE, price=55), S, D), SAMPLE)
        self.assertTrue(market50.no_trade(SAMPLE, S, D + timedelta(hours=18)))
        self.assertFalse(market50.no_trade(SAMPLE, S, D + timedelta(hours=19)))
        self.assertFalse(market50.no_trade(SAMPLE, P, D))
        self.assertFalse(market50.no_trade(dict(SAMPLE, source="自报"), S, D))
        self.assertFalse(market50.no_trade(dict(SAMPLE, time=DATE + " 15:06:00"), S, D))
        self.assertFalse(market50.no_trade(dict(SAMPLE, time=DATE + " 14:59:57"), S, D))
        morning = D.replace(hour=11, minute=30, second=50)
        row = dict(SAMPLE, time=str(morning))
        self.assertTrue(market50.no_trade(row, S, morning))
        self.assertTrue(market50.no_trade(row, S, morning.replace(hour=12)))
        self.assertFalse(market50.no_trade(row, S, morning.replace(hour=13)))

    def test_persisted_evidence_and_independent_profile_update(self):
        page = market50._Batch()
        page.empty_prints = {S: SAMPLE}
        page.extend([quote(P)])
        self.d.request("updateMarket50", {})
        with (
            patch.object(market50, "discover", return_value=LIST),
            patch.object(market50, "_pages", return_value=[page]),
        ):
            self.finish(workspace_jobs.WIDE)
        self.assertEqual(self.d.frame["noTrades"], {S: SAMPLE})
        self.assertNotIn(S, self.d.frame["quotes"])
        self.assertNotIn("noTrades", self.d.badge()["scope"])
        self.assertEqual(self.d.badge()["scope"]["zeroVolume"], 1)
        empty = self.d.request("market50", dict(side="unknown"))["rows"]
        self.assertEqual(len(empty), 1)
        self.assertEqual(empty[0]["noTrade"], SAMPLE)
        self.assertNotIn("price", empty[0])
        self.d.section_code = S
        self.d.wanted = ("quote",)
        latest = dict(SAMPLE, time=DATE + " 15:02:00")
        self.d.section(("quote", dict(noTrade=latest), ""))
        self.assertEqual(self.d.request("profile50", dict(code=S))["noTrade"], latest)
        self.assertFalse(self.core.q)
        with self.assertRaises(ValueError):
            self.d.request("adopt50", dict(code=S))
        self.d.prices[S] = quote(S)
        self.assertNotIn("noTrade", self.d.request("profile50", dict(code=S)))
        self.assertNotIn("noTrade", self.d.request("market50", dict(term=S))["rows"][0])


if __name__ == "__main__":
    unittest.main()
