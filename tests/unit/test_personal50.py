"""Manual watch/holding records never create quotes or grant trading permissions."""

import unittest
from datetime import timedelta
from threading import Event
from unittest.mock import patch

from radar.app import core, workspace_jobs
from radar.base import timing
from radar.market import maintenance
from radar.market import snapshots as market50
from tests.unit import test_daily50 as daily
from tests.unit.test_daily50 import D, P, S, quote, snapshot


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
        self.assertFalse(self.d.complete_personal({P}))
        self.assertFalse(self.core.q)
        self.d.offer(d, prices)
        with patch.object(self.core.db, "evaluate", side_effect=AssertionError("no alert")):
            self.finish(workspace_jobs.CACHE)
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
            self.assertFalse(self.d.complete_personal({P}))
        self.d.frame = snapshot(quote(P))
        self.d.prices = {P: quote(P, 11)}
        self.assertFalse(self.d.complete_personal({P}))
        self.assertFalse(self.core.q)
        self.assertAlmostEqual(self.core.state()["positions"][0]["cost"], 12.35)

    def test_visible_tick_applies_to_unpriced_record_without_prior_directory(self):
        self.save()
        self.now = D.replace(hour=10)
        self.d.request("watchQuotes50", dict(codes=[P, S]))
        token = self.b.jobs[workspace_jobs.VIEW] = Event()
        self.d.receive(workspace_jobs.VIEW, "done", [quote(t=self.now), quote(P, t=self.now)], token)
        self.assertEqual(list(self.core.q), [P])
        self.assertTrue(self.packets[-1]["viewportChanged50"])
        self.assertEqual(self.packets[-1]["state"]["quotes"][0]["code"], P)

    def test_current_snapshot_matches_daily_without_rewriting_prices_or_rules(self):
        then = self.now - timedelta(minutes=4)
        self.core.accept([quote(P, 10, then), quote(S, 10.05, then)], evaluate=False)
        self.core.db.watch(S, "自选")
        self.core.db.position(P, 10.345, 117)
        newer = quote(P, 10.36, self.now)
        self.d.frame = snapshot(quote(S, 10.12), newer)
        before = self.db.total_changes
        with patch.object(self.core, "accept", side_effect=AssertionError("read only")):
            result = self.d.personal()
        self.assertEqual(before, self.db.total_changes)
        self.assertEqual(self.core.q[P]["price"], 10)
        self.assertEqual(result["quotes"][S]["price"], 10.12)
        self.assertEqual(result["quotes"][P]["price"], 10.36)
        row = result["positions"][P]
        self.assertEqual(row, dict(value=1212.12, floating=1.76, dayPnl=42.12, status=""))
        close = daily.daily50.portfolio(self.db, {P: newer}, {}, daily.DATE)
        self.assertEqual(close["subtotal"], row["value"])
        for k in ("dayPnl", "floating"):
            self.assertEqual(close[k], row[k])

    def test_stale_disputed_and_future_are_not_counted_as_losses(self):
        self.core.db.position(P, 10, 100)
        for changes in (
            dict(t=D - timedelta(days=3)),
            dict(t=D + timedelta(minutes=1)),
            dict(priceConflict=True),
            dict(source="未知来源"),
            dict(suspended=True),
            dict(adjusted=True),
            dict(volume=0),
            dict(time=""),
        ):
            with self.subTest(changes):
                self.core.q[P] = quote(P, **changes)
                result = self.d.personal()["positions"][P]
                self.assertNotIn("value", result)
                self.assertNotIn("dayPnl", result)
                self.assertTrue(result["status"])
        self.core.accept([quote(P)], evaluate=False)
        self.core.accept([quote(P, 10.01)], evaluate=False)
        status = self.d.personal()["positions"][P]
        self.assertEqual(status, dict(status="报价冲突"))
        self.now += timedelta(seconds=2)
        self.d.prices = {P: quote(P, 10.1, self.now)}
        self.assertEqual(self.d.personal()["positions"][P]["dayPnl"], 10)

    def test_newer_holdings_average_cost_and_unverified_ex_dividend(self):
        self.core.db.position(P, 10, 100, stamp=daily.DATE + " 10:10:00")
        self.core.q[P] = quote(P)
        row = self.d.personal()["positions"][P]
        self.assertIsNone(row["dayPnl"])
        self.assertEqual(row["floating"], 30)
        self.assertEqual(row["status"], "当日持仓变动")
        close = daily.daily50.portfolio(self.db, {P: self.core.q[P]}, {}, daily.DATE)
        self.assertIsNone(close["dayPnl"])
        self.core.db.position(P, 10.01, 100, stamp=daily.DATE + " 15:01:00")
        self.assertEqual(self.d.personal()["positions"][P]["status"], "收盘后有调整")
        self.assertIsNone(
            daily.daily50.portfolio(self.db, {P: self.core.q[P]}, {}, daily.DATE)["subtotal"]
        )
        self.core.q[P] = quote(P, name="XD示例")
        self.assertEqual(
            self.d.personal()["positions"][P],
            dict(value=1030.0, floating=None, dayPnl=None, status="除权待核对"),
        )
        self.now += timedelta(hours=17)
        self.assertEqual(self.d.personal()["day"], daily.DATE)
        self.assertIsNone(self.d.personal()["positions"][P]["floating"])

    def test_contemporary_prices_can_replace_old_marks_but_previews_cannot(self):
        self.now = D.replace(hour=10, minute=0)
        self.core.q[P] = quote(P, 10.11, self.now - timedelta(minutes=6))
        self.core.db.position(P, 10, 200)
        self.d.pending_prices = {P: quote(P, 10.2, self.now)}
        self.assertNotIn("value", self.d.personal()["positions"][P])
        self.d.prices = self.d.pending_prices
        self.assertEqual(self.d.personal()["positions"][P]["dayPnl"], 40)
        self.d.frame = snapshot(quote(P, 10.3, self.now))
        self.assertEqual(self.d.personal()["positions"][P], dict(status="报价冲突"))
        self.now += timedelta(seconds=20)
        self.core.q[P] = quote(P, 10.3, self.now)
        self.assertEqual(self.d.personal()["positions"][P]["dayPnl"], 60)
        self.now += timedelta(seconds=121)
        self.assertNotIn("dayPnl", self.d.personal()["positions"][P])

    def test_balance_visibility_is_library_local(self):
        from radar.portfolio import workspace as cockpit35

        for bad in (1, 0, "on", None):
            with self.assertRaises(ValueError):
                cockpit35.save(self.db, {"hideBalance": bad})
        cockpit35.save(self.db, {"hideBalance": True})
        self.assertTrue(self.core.state()["preferences35"]["hideBalance"])
        self.core.switch("demo")
        self.assertFalse(self.core.state()["preferences35"].get("hideBalance"))
        self.core.switch("live")
        self.assertTrue(self.core.state()["preferences35"]["hideBalance"])
        self.addCleanup(self.core.db.close)

    def test_cached_watch_quote_still_expires_and_respects_new_conflicts(self):
        self.now = D.replace(hour=10)
        self.core.db.watch(P, "自选")
        self.core.q[P] = quote(P, 10.1, self.now - timedelta(days=3))
        self.d.frame = snapshot(quote(P, 10.22, self.now))
        for _ in range(2):
            self.assertEqual(self.d.personal()["quotes"][P]["price"], 10.22)
        self.now += timedelta(seconds=121)
        self.assertNotIn(P, self.d.personal()["quotes"])
        self.now -= timedelta(seconds=120)
        self.assertEqual(self.d.personal()["quotes"][P]["price"], 10.22)
        self.d.prices[P] = quote(P, 10.21, self.now - timedelta(seconds=1))
        self.assertEqual(self.d.personal()["quotes"][P], {"quality": "报价冲突"})
        self.d.prices.clear()
        self.core.q[P] = self.d.frame["quotes"][P]
        self.d.frame = snapshot(dict(self.core.q[P], priceConflict=True))
        self.assertEqual(self.d.personal()["quotes"][P], {"quality": "报价冲突"})

    def test_one_time_label_per_batch_never_promotes_ineligible_quotes(self):
        tick = D.replace(hour=11, minute=28, second=59)
        self.now = tick + timedelta(seconds=120)
        codes = ("000002", P, S, "600000", "600001", "600002", "600003")
        for code in codes:
            self.core.db.watch(code, "自选")
            self.core.q[code] = quote(code, 10, tick - timedelta(minutes=2))
        batch = {c: quote(c, t=tick) for c in codes}
        for c, attrs in (
            (codes[0], dict(volume=0)),
            (codes[3], dict(volume=0)),
            (codes[4], dict(source="未知来源")),
            (codes[5], dict(suspended=True)),
            (codes[6], dict(adjusted=True)),
        ):
            batch[c].update(attrs)
        self.d.frame = dict(quotes=batch)
        with patch.object(timing, "quality", wraps=timing.quality) as quality:
            result = self.d.personal()["quotes"]
            self.assertEqual(quality.call_count, 1)
        self.assertEqual(set(result), {P, S})
        self.assertEqual(result[P]["quality"], timing.LIVE)
        self.now += timedelta(seconds=1)
        noon = self.d.personal()["quotes"]
        self.assertEqual(set(noon), {P, S})
        self.assertEqual(noon[S]["quality"], timing.NOON)
        self.now = D.replace(hour=13, minute=0)
        self.assertFalse(self.d.personal()["quotes"])
        # A fresh snapshot after the break can include a previously suspended share.
        self.d.frame = snapshot(quote(codes[5], 10.22, self.now))
        self.assertEqual(self.d.personal()["quotes"][codes[5]]["price"], 10.22)
        self.now += timedelta(days=1)
        self.assertFalse(self.d.personal()["quotes"])

    def test_expired_batch_preserves_conflicts_and_valuations_from_newer_sources(self):
        self.now = D.replace(hour=10)
        tick = self.now - timedelta(seconds=121)
        codes = [f"600{i:03}" for i in range(600)]
        with self.db:
            self.db.executemany("INSERT INTO watch VALUES(?,'自选','')", [(c,) for c in codes])
            self.db.execute(
                "INSERT INTO conflicts42 VALUES(NULL,?,?,10.30,10.31,'腾讯证券','新浪财经')",
                (codes[0], str(tick)),
            )
        self.core.q.update({c: quote(c, 10, tick - timedelta(minutes=1)) for c in codes})
        self.d.frame = dict(quotes={c: quote(c, t=tick) for c in codes})
        self.d.frame["quotes"][codes[1]]["priceConflict"] = True
        self.core.db.position(S, 9.25, 100)
        self.d.cache_prices({S: quote(S, 10.11, self.now)})
        with patch.object(self.d, "quote", wraps=self.d.quote) as merge:
            result = self.d.personal()
            self.assertLessEqual(merge.call_count, 3)
        self.assertEqual(set(result["quotes"]), {codes[0], codes[1], S})
        for c in codes[:2]:
            self.assertEqual(result["quotes"][c], dict(quality="报价冲突"))
        self.assertEqual(result["positions"][S]["value"], 1011)
        self.core.db.position(S, 10, 300)
        self.assertEqual(self.d.personal()["positions"][S]["floating"], 33)
        self.d.prices.clear()
        result = self.d.personal()
        self.assertNotIn(S, result["quotes"])
        self.assertEqual(result["positions"][S], dict(status=timing.STALE))

    def test_only_complete_updates_advance_the_personal_reference(self):
        from radar.app import channel_frames as frames50

        stream = frames50.Stream()
        stream.enabled = True
        keys = [str(n) for n in range(600000, 600610)]
        watch = [dict(code=c, note="不变") for c in keys]
        positions = [dict(code=c, qty=100) for c in keys]
        overlays = {c: dict(code=c, price=10) for c in keys}
        book = dict(mode="live", day=daily.DATE, quotes=overlays)
        state = dict(
            mode="live", quotes=[], signals=[], watch=watch, positions=positions, personal50=book
        )
        frame = stream.initial(state)["initialFrame50"]
        newer = dict(quote(keys[-1], 10.35))
        second = dict(book, quotes=dict(overlays, **{keys[-1]: newer}))
        del second["quotes"][keys[0]]
        partial = stream.pack(dict(personal50=second))
        change = partial["personalDelta50"]
        self.assertEqual(change["base"], frame)
        self.assertNotIn("quotes", partial["personal50"])
        self.assertEqual(change["updates"], {keys[-1]: newer})
        self.assertEqual(change["drop"], keys[:1])
        back = stream.pack(dict(personal50=book))["personalDelta50"]
        self.assertFalse(back["updates"] or back["drop"])
        self.assertEqual(back["base"], frame)
        edit = dict(state, personal50=second, watch=watch.copy(), positions=positions.copy())
        edit["watch"][0] = dict(watch[0], note="批量编辑")
        edit["positions"][-1] = dict(positions[-1], qty=300)
        current = stream.pack(dict(state=edit))
        self.assertEqual(current["personalDelta50"], change)
        self.assertEqual(
            current["frame50"]["changes"],
            {"watch": [(0, edit["watch"][0])], "positions": [(609, edit["positions"][-1])]},
        )
        self.assertNotIn("watch", current["state"])
        self.assertNotIn("positions", current["state"])
        self.assertEqual(
            stream.pack(dict(personal50=book))["personalDelta50"]["base"], current["frame50"]["id"]
        )
        self.assertNotIn("personalDelta50", stream.pack(dict(personal50=dict(book, mode="demo"))))
        self.assertNotIn("personalDelta50", stream.pack(dict(personal50=dict(book, quotes={}))))
        self.assertNotIn(
            "personalDelta50",
            stream.pack(dict(personal50=dict(book, quotes={c: dict(code=c, price=11) for c in keys}))),
        )
        stream.reset()
        self.assertEqual(stream.pack(dict(state=state))["state"], state)
