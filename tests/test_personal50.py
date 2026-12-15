"""Manual watch/holding records never create quotes or grant trading permissions."""

import unittest
from datetime import timedelta
from threading import Event
from unittest.mock import patch

import test_daily50 as daily
from test_daily50 import D, P, S, quote, snapshot

from radar import core, maintenance, market50, work50


class Personal(unittest.TestCase):
    def setUp(self):
        daily.App.setUp(self)
        clock = patch.object(core, "now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    launch = daily.App.launch
    finish = daily.App.finish

    def save(self, code=P):
        self.core.mutate("watch", dict(code=code, manualCode50=code, group="自选", note="本地记录"))
        self.core.mutate("position", dict(code=code, manualCode50=code, qty="200", cost="12.35"))

    def test_no_quote_means_explicit_code_binding_personal_only(self):
        for x in (
            dict(code=P),
            dict(code=P, manualCode50=S),
            dict(code="１２３４５６", manualCode50="１２３４５６"),
            dict(code="sh000001", manualCode50="sh000001"),
            dict(code="999999", manualCode50="999999"),
            dict(code="00001", manualCode50="00001"),
            dict(code=True, manualCode50=True),
        ):
            with self.assertRaises(ValueError):
                self.core.mutate("watch", dict(x, group="自选"))
        entry = dict(code=P, manualCode50=P, group="自选")
        for op in ("rule", "subscribe", "study", "detail", "trade"):
            with self.assertRaises(ValueError):
                self.core.mutate(op, entry)
        for qty, cost in ((True, 10), (20, True), (0, 3), (10, 0), (3.1, 50), ("", 11), (100, "NaN")):
            with self.subTest(qty=qty, cost=cost), self.assertRaises(ValueError):
                self.core.mutate("position", dict(entry, qty=qty, cost=cost))
        self.assertFalse(self.db.execute("SELECT * FROM watch").fetchall())
        self.assertFalse(self.db.execute("SELECT * FROM positions").fetchall())
        self.assertFalse(self.db.execute("SELECT * FROM change35").fetchall())
        self.assertFalse(self.core.q)
        self.core.switch("demo")
        self.addCleanup(self.core.db.close)
        with self.assertRaises(ValueError):
            self.core.mutate("watch", entry)

    def test_edited_pending_row_can_be_deleted_and_restored_without_prices(self):
        self.save()
        self.core.mutate("position", dict(code=P, manualCode50=P, qty=400, cost=12.456))
        self.assertFalse(self.core.q)
        self.assertFalse(self.b.jobs)
        backup = maintenance.create_backup(self.core.home, "live")
        self.core.mutate("watch", dict(code=P, group=""))
        self.core.mutate("position", dict(code=P, qty=0, cost=1))
        self.assertFalse(self.db.execute("SELECT * FROM positions").fetchall())
        self.core.db.close()
        maintenance.restore_backup(self.core.home, "live", backup.name)
        self.core.switch("live")
        self.addCleanup(self.core.db.close)
        state = self.core.state()
        self.assertEqual(state["watch"][0]["note"], "本地记录")
        self.assertEqual(state["positions"][0]["qty"], 400)
        self.assertAlmostEqual(state["positions"][0]["cost"], 12.456)
        self.assertFalse(self.core.q)

    def test_catalogue_and_preview_only_inform_then_matching_first_quote_restores_mark(self):
        self.save()
        d = dict(names={S: "贵州茅台", P: "平安银行"})
        prices = snapshot(quote(P, name="平安银行"), quote())
        self.d.indexed = market50.index(d, {})
        self.d.directory = d
        self.d.pending_prices = prices["quotes"]
        identity = self.d.badge()["unpriced"][P]
        self.assertEqual(identity, dict(code=P, name="平安银行", initials="PAYH"))
        self.assertFalse(self.d._complete_personal({P}))
        self.assertFalse(self.core.q)
        self.d.offer(d, prices)
        with patch.object(self.core.db, "evaluate", side_effect=AssertionError("no alert")):
            self.finish(work50.CACHE)
        self.assertEqual(list(self.core.q), [P])
        self.assertAlmostEqual(self.core.q[P]["price"], 10.3)
        self.assertFalse(self.d.badge()["unpriced"])
        self.assertAlmostEqual(self.packets[-1]["state"]["positions"][0]["cost"], 12.35)

    def test_conflicts_stale_quotes_and_suspensions_do_not_revalue_personal_cost(self):
        self.save()
        for q in (
            quote(P, t=D - timedelta(days=12)),
            quote(P, suspended=True),
            quote(P, priceConflict=True),
            quote(P, t=D + timedelta(seconds=1)),
            quote(P, source="未知"),
            quote(P, adjusted=True),
        ):
            self.d.frame = snapshot(q)
            self.assertFalse(self.d._complete_personal({P}))
        self.d.frame = snapshot(quote(P))
        self.d.prices = {P: quote(P, 11)}
        self.assertFalse(self.d._complete_personal({P}))
        self.assertFalse(self.core.q)
        self.assertAlmostEqual(self.core.state()["positions"][0]["cost"], 12.35)

    def test_visible_tick_applies_to_unpriced_record_without_prior_directory(self):
        self.save()
        self.d.focussed = [P, S]
        token = self.b.jobs[work50.VIEW] = Event()
        self.d.receive(work50.VIEW, "done", [quote(), quote(P)], token)
        self.assertEqual(list(self.core.q), [P])
        self.assertTrue(self.packets[-1]["viewportChanged50"])
        self.assertEqual(self.packets[-1]["state"]["quotes"][0]["code"], P)
