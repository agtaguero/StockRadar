"""Replay regressions reported for 4.1. All requests are synthetic and offline."""

import tempfile
import unittest
from datetime import date, datetime
from unittest.mock import patch

from radar.app import core
from radar.base import sessions as trading
from radar.base import timing
from radar.market import corporate_actions as rights33
from radar.market import reference_adjustments as rights42
from radar.market import store
from radar.portfolio import account as account37
from radar.portfolio import broker_statements as broker37
from radar.portfolio import risk as risk19
from radar.research import forward_tracking as forward36
from radar.strategy import forward_records
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34

C = "600036"
PEER = "000001"
T = datetime(2026, 11, 2, 15, 5)
D = forward36.sessions("2026-11-02")


def tick(day, price, stamp="10:00:00", **kw):
    out = dict(
        code=C,
        price=price,
        prev=price,
        volume=100000,
        amount=price * 100000,
        time=day + " " + stamp,
        open=price,
        high=price,
        low=price,
        name="样例",
        source="测试",
        sector="同业",
    )
    return {**out, **kw}


def bar(day, price):
    return dict(
        date=day, open=price, low=price, high=price, close=price, volume=100000, amount=price * 100000
    )


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.c = core.Core(tmp.name)
        self.c.switch("live")
        self.addCleanup(lambda: self.c.db.close())
        self.db = self.c.db.connection

    def reopen(self):
        self.c.db.close()
        self.c = core.Core(self.folder)
        self.db = self.c.db.connection

    def action(self, code=C, at=T, **kw):
        body = dict(
            code=code, notice=D[0], register=D[1], ex=D[2], listed=D[3], bonus=10, source="合成测试"
        )
        with patch.object(timing, "now", return_value=at):
            rights33.request(self.c, "saveRights33", {**body, **kw})

    def test_same_second_repair_survives_weekend_and_restart(self):
        q = tick("2026-12-11", 10, "15:00:00")
        t = datetime(2026, 12, 13, 10)
        with patch.object(core, "now", return_value=t):
            self.c.accept([dict(q, volume=0)])
            self.c.accept([q])
            self.c.accept([dict(q, volume=0), dict(q, price=99, time="2026-12-10 15:00:00")])
            self.assertEqual(self.c.state()["quotes"][0]["quality"], timing.PREVIOUS)
            self.reopen()
            self.assertEqual(self.c.q[C]["volume"], 100000)
            self.assertEqual(self.c.q[C]["price"], 10)

    def test_conflicts_are_deduplicated_and_cannot_change_alerts(self):
        q = tick(D[0], 10)
        self.c.db.rule(C, "above", 10.5, 0)
        with patch.object(core, "now", return_value=datetime.fromisoformat(q["time"])):
            self.c.accept([q])
            other = tick(D[0], 11, source="第二来源")
            for _ in range(2):
                self.assertFalse(self.c.accept([other]))
            book = {}
            sentinel34.process(self.db, book, [other], "", {}, datetime.fromisoformat(q["time"]))
            self.assertEqual(book["quotes"][C]["price"], 10)
        self.assertEqual(self.db.execute("SELECT count(*) FROM conflicts42").fetchone()[0], 1)
        self.assertFalse(self.c.db.snapshot()["alerts"])

    def test_worker_repairs_invalid_without_backdating(self):
        q = tick(D[0], 10)
        self.c.accept([dict(q, volume=0)])
        sentinel34.process(self.db, {}, [q], "", {}, datetime.fromisoformat(q["time"]))
        self.c.accept([dict(q, volume=0)])
        self.assertEqual(self.c.q[C]["volume"], 100000)
        self.assertFalse(store.advances(dict(q, volume=0), q))

    def test_drawdown_crosses_split_once_then_real_alert(self):
        self.action()
        self.c.db.rule(C, "drawdown", 8, 0)
        self.assertFalse(self.c.db.evaluate([tick(D[1], 10), tick(D[2], 5)]))
        self.reopen()
        self.assertFalse(self.c.db.evaluate([tick(D[2], 4.98, "10:10:00")]))
        self.assertEqual(len(self.c.db.evaluate([tick(D[3], 4.6)])), 1)
        self.assertEqual(
            tuple(self.db.execute("SELECT before,adjusted FROM adjustments42").fetchone()), (10, 5)
        )
        self.assertEqual(self.db.execute("SELECT count(*) FROM adjustments42").fetchone()[0], 1)

    def test_initial_peak_crosses_cash_and_bonus_without_prior_tick(self):
        self.action(cash=2, paid=D[2])
        self.c.db.rule(C, "drawdown", 8, 0, initial_price=10, initial_time=D[1] + " 10:00:00")
        self.assertFalse(self.c.db.evaluate([tick(D[2], 4.9)]))
        self.assertEqual(self.db.execute("SELECT peak FROM rules").fetchone()[0], 4.9)

    def test_late_action_does_not_imply_an_earlier_signal(self):
        self.action(at=datetime.fromisoformat(D[2] + " 09:40:00"))
        self.c.db.rule(C, "drawdown", 8, 0)
        self.assertFalse(self.c.db.evaluate([tick(D[1], 10), tick(D[2], 5)]))
        self.assertIsNone(self.db.execute("SELECT adjusted FROM adjustments42").fetchone()[0])

    def test_manual_trailing_reference(self):
        self.action()
        self.c.db.position(C, 10, 100)
        for day, price, expected in [(D[1], 10, 10), (D[2], 4.9, 5), (D[2], 4.92, 5)]:
            self.c.q[C] = tick(day, price)
            with (
                self.db,
                patch.object(timing, "now", return_value=datetime.fromisoformat(day + " 10:00:00")),
            ):
                account = risk19.Account(self.c, 0, self.db)
                account._manual()
                self.assertEqual(account.positions[C]["peak"], expected)

    def test_basket_includes_matching_known_rights(self):
        picks = [dict(code=C, score=88, style="短线", strategy="突破")]
        quotes = {c: tick(D[0], 10, "15:00:00", code=c) for c in (C, PEER)}
        with self.db:
            self.assertTrue(forward_records.freeze(self.db, D[0], "daily", picks, quotes, {}, "live", T))
        for code in quotes:
            self.action(code)
            with patch.object(timing, "now", return_value=datetime.fromisoformat(D[5] + " 18:00:00")):
                self.c.save_bars(code, [bar(d, 10 if d < D[2] else 5) for d in D[:6]])
        with patch.object(timing, "now", return_value=datetime.fromisoformat(D[5] + " 19:00:00")):
            result = forward36.compute(self.c.home / "live.sqlite3", forward36.options({}, "live"))
        h = result["rows"][0]["horizons"]["5"]
        self.assertEqual((h["peerN"], h["sector"], h["sectorAlpha"]), (1, 0, h["net"]))
        self.assertGreater(h["net"], -1)

    def test_missing_peer_and_unknown_split_do_not_enter_basket(self):
        series = {day: bar(day, 10 if day < D[2] else 5) for day in D[:4]}
        self.assertIsNone(rights42.peer_return(C, series, D, 3, {}, set()))
        series[D[2]] = bar(D[2], 10)
        del series[D[2]]
        self.assertIsNone(rights42.peer_return(C, series, D, 3, {}, set()))

    def test_cash_dividend_and_buy_on_ex_day(self):
        series = {day: bar(day, 10 if day < D[2] else 9.8) for day in D[:4]}
        a = dict(cash=2, transfer=0, bonus=0)
        self.assertEqual(rights42.peer_return(C, series, D, 3, {D[1]: a, D[2]: a}, set()), 0)

    def test_short_numbers_and_plans(self):
        plans = [dict(code=C, locked=D[0] + " 09:00:00", ended="")]
        for tm, want in [
            (930, "09:30:00"),
            ("0930", "09:30:00"),
            ("1435", "14:35:00"),
            (93015, "09:30:15"),
            ("093001", "09:30:01"),
            ("9:31", "09:31:00"),
        ]:
            row = broker37.normalize(
                dict(code=C, side="buy", date=D[0], time=tm, price=10, qty=100, fee=5), T
            )
            self.assertEqual(row["time"], want)
            self.assertIsNotNone(account37._link(row, plans))
        for tm in ("9360", "2459", "09", "081288"):
            with self.assertRaises(ValueError):
                broker37.when(dict(date=D[0], time=tm))

    def test_unverified_year_inhibits_both_jobs(self):
        t = datetime(2028, 1, 3, 10)
        self.assertFalse(sentinel34.interval(t, 5, 0))
        self.assertFalse(collector41.target(collector41.DEFAULT, t.replace(hour=17)))
        self.assertIn("2028", trading.describe(date(2027, 12, 13))["notice"])
