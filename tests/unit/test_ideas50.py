"""Intraday comparison is an overlay on the exact edition, never a return attributed in hindsight."""

import json
import unittest
from datetime import datetime, timedelta

from radar.base import timing
from radar.portfolio import blind_replay as replay23
from radar.portfolio import exercise as practice50
from radar.research import close_review as daily50
from radar.research import published_ideas as ideas50
from tests.unit import test_daily50 as fixtures
from tests.unit.test_daily50 import P, S, quote
from tests.unit.test_practice50 import DAYS, raw

DAY = "2026-12-11"
REF = dict(day=DAY, revision=1, kind="short")
TRAIN = dict(REF, day=DAYS[59])
T = datetime.fromisoformat("2026-12-14 10:12:20")


class Tape(unittest.TestCase):
    launch = fixtures.App.launch

    def setUp(self):
        fixtures.App.setUp(self)
        self.now = T
        self.d.cfg["enabled"] = False

    def publish(self, day=DAY, at="", codes=(S, P), kind="short", price=10, version=1, level=None):
        values = [dict(code=c, price=price, threshold=level) for c in codes]
        report = dict(
            day=day,
            market=dict(n=5000),
            groups={kind: dict(picks=values)},
            created=at or day + " 15:06:30",
            method=version,
        )
        daily50.record(self.db, report, {})

    def page(self, **extra):
        return self.d.request("ideaTape50", dict(REF, **extra))

    def read(self):
        return self.db.execute(
            "SELECT day,revision,digest,body FROM closes50 ORDER BY day,revision"
        ).fetchall()

    def test_manual_reminder_confirms_exact_price_then_writes_once(self):
        self.publish(level=9.89)
        self.d.prices = {S: quote(S, 10.2, T)}
        before = list(map(tuple, self.read()))
        preview = self.d.request("adopt50", dict(code=S, idea=REF))
        self.assertEqual(preview["idea"], dict(day=DAY, label="当日高低价中点", value="9.89"))
        self.assertFalse(preview["state"]["rules"])
        form = dict(code=S, kind="below", value="9.89", cooldown="30", createOnly=True)
        self.core.mutate("rule", form)
        rule = self.core.state()["rules"][0]
        self.assertEqual(rule["value"], 9.89)
        self.core.db.toggle(rule["id"], False)
        with self.assertRaisesRegex(ValueError, "已有同类"):
            self.core.mutate("rule", dict(form, value=12))
        with self.assertRaises(ValueError):
            self.core.mutate("rule", dict(form, id=rule["id"], value=12))
        self.core.mutate("rule", dict(form, kind="above", value="11.00"))
        rows = self.core.state()["rules"]
        self.assertEqual([(r["value"], bool(r["enabled"])) for r in rows], [(9.89, False), (11, True)])
        self.assertFalse(self.core.db.evaluate([quote(S, 9.80, T + timedelta(seconds=30))]))
        alert = self.core.db.evaluate([quote(S, 11.1, T + timedelta(minutes=1))])
        self.assertEqual(len(alert), 1)
        self.assertIn("高于", alert[0]["message"])
        self.assertEqual(list(map(tuple, self.read())), before)

    def test_reminder_is_static_and_not_suggested_from_stale_disputed_or_old_versions(self):
        self.publish(kind="swing", level=10.12809)
        ref = dict(REF, kind="swing")

        def read(ref=ref, at=T):
            return ideas50.reminder(self.d, ref, S, at)

        for q in [quote(S, 10.30, T), quote(S, 9.92, T)]:
            self.d.prices[S] = q
            self.assertEqual(read()["value"], "10.13")
        self.assertIn("issue", read(at=T.replace(hour=16)))
        self.assertIn("issue", read(at=T + timedelta(days=1)))
        for change in [
            dict(prev=11),
            dict(adjusted=True),
            dict(exRight=True),
            dict(priceConflict=True),
            dict(time=DAY + " 15:00:00"),
            dict(time=None),
        ]:
            self.d.prices[S] = dict(quote(S, 10.2, T), **change)
            self.assertIn("issue", read())
        self.d.prices[S] = quote(S, 10, datetime.fromisoformat(DAY + " 15:10:00"))
        self.assertEqual(read(at=T.replace(hour=8))["value"], "10.13")
        self.d.prices[S]["price"] = 10.11
        self.assertIn("issue", read(at=T.replace(hour=8)))
        self.d.prices[S] = quote(S, 10.2, T)
        self.publish(kind="long", level=10.33)
        self.assertIn("issue", read())
        self.assertIn("长线", read(dict(ref, kind="long", revision=2))["issue"])
        self.assertFalse(self.core.state()["rules"])

    def test_friday_selection_monday_quote_order_complete_and_read_only(self):
        self.publish()
        self.d.prices = {P: quote(P, 9.9, T), S: quote(S, 10.2, T)}
        before = list(map(tuple, self.read()))
        p = self.page()
        self.assertEqual(p["first"], "2026-12-14")
        self.assertTrue(p["watch"])
        self.assertEqual(p["codes"], [S, P])
        self.assertEqual([r["code"] for r in p["rows"]], [S, P])
        self.assertEqual([r["change"] for r in p["rows"]], [2, -1])
        self.assertEqual(p["average"], 0.5)
        self.assertEqual(p["rows"][0]["vwap"], 10)
        self.assertEqual(p["rows"][0]["time"], str(T))
        self.assertEqual(p["rows"][0]["source"], "腾讯证券")
        self.assertFalse(self.b.jobs)
        self.assertEqual(list(map(tuple, self.read())), before)

    def test_missing_stale_mismatch_conflict_or_corporate_action_exclude_whole_average(self):
        self.publish()
        self.d.prices[P] = quote(P, 9.9, T)
        for changes, why in (
            ({"time": str(T - timedelta(seconds=121))}, "过期"),
            ({"time": str(T + timedelta(seconds=1))}, "过期"),
            ({"time": DAY + " 15:30:00"}, "等候"),
            ({"prev": 10.1}, "昨收"),
            ({"source": "未核实"}, "过期"),
            ({"exRight": True}, "除权"),
            ({"adjusted": True}, "过期"),
            ({"priceConflict": True}, "冲突"),
            ({"name": "XD样例"}, "除权"),
            ({"price": 12, "high": 12}, "超出"),
            ({"time": 123}, "等候"),
        ):
            self.d.prices[S] = dict(quote(S, 10.3, T), **changes)
            page = self.page()
            self.assertEqual(page["count"], 1, changes)
            self.assertIsNone(page["average"])
            row = page["rows"][0]
            self.assertIn(why, row["issue"], changes)
            self.assertNotIn("change", row)
        self.d.prices.pop(S)
        self.d.empty_prints[S] = dict(code=S, time=str(T), source="腾讯证券")
        self.assertEqual(self.page()["rows"][0]["issue"], "无成交")
        self.d.prices[S] = quote(S, 10.3, T)
        self.core.q[S] = quote(S, 10.2, T)
        self.assertIn("冲突", self.page()["rows"][0]["issue"])

    def test_preopen_break_close_and_next_day_never_use_another_sessions_move(self):
        self.publish(codes=(S,))
        self.now = T.replace(hour=9, minute=15)
        self.assertTrue(self.page()["waiting"])
        self.now = T.replace(hour=12)
        self.d.prices[S] = quote(S, 10.2, T.replace(hour=11, minute=30))
        for phase, hour in ((timing.NOON, 12), (timing.CLOSED, 16)):
            self.now = T.replace(hour=hour)
            if hour == 16:
                self.d.prices[S] = quote(S, 10.1, T.replace(hour=15))
            tape = self.page()
            self.assertFalse(tape["watch"])
            self.assertEqual(tape["phase"], phase)
            self.assertEqual(tape["rows"][0]["quality"], phase)
        self.now = T.replace(hour=8) + timedelta(days=1)
        p = self.page()
        self.assertEqual(p["rows"][0]["quality"], timing.PREVIOUS)
        self.assertFalse(p["watch"])
        self.now = T + timedelta(days=1)
        self.d.prices[S] = quote(S, 10.5, self.now)
        p = self.page()
        self.assertFalse(p["watch"] or p["rows"])
        self.assertEqual(p["days"], 1)

    def test_prior_versions_known_before_market_open_and_input_guards(self):
        self.publish(at="2026-12-14 09:29:59")
        self.publish(at="2026-12-14 09:30:00", version=2, codes=(P,))
        self.assertEqual(self.page()["codes"], [S, P])
        self.assertEqual(self.page(revision=2)["codes"], [P])
        self.assertIn("补算", self.page(revision=2)["issue"])
        self.assertFalse(self.page(revision=2)["watch"])
        self.assertFalse(self.page(revision=2)["days"])
        for bad in (
            dict(revision=True),
            dict(day=None),
            dict(kind="invalid"),
            dict(kind="long"),
            dict(revision=3),
            dict(kind=[]),
            dict(codes=[P]),
            dict(day="2026-02-31"),
        ):
            with self.assertRaises(ValueError):
                self.page(**bad)
        self.assertIn("时间异常", ideas50._publication(DAY, DAY + " 14:59:59")[1])
        self.assertIn("时间异常", ideas50._publication(DAY, DAY + " 19:90:30")[1])
        self.assertIn("未核验", ideas50._publication("2099-01-05", "2099-01-05 15:01:00")[1])
        self.now = datetime.fromisoformat(DAY + " 16:00:00")
        self.assertIn("时钟", self.page()["issue"])

    def practice(self, **extra):
        plan = dict(origin=TRAIN, start=DAYS[60], days=5, size=2, codes=[S, P], fixed=True)
        return replay23.request(self.core, "replayStart", dict(plan, **extra))

    def test_disputed_selection_and_later_price_do_not_enter_comparisons_or_practice(self):
        def contest(day):
            with self.db:
                self.db.execute(
                    "INSERT INTO observations50 VALUES(?,?,10,10,100000,'腾讯证券',0,1)", (S, day)
                )

        self.publish(level=9.89)
        self.publish(DAYS[59])
        self.d.prices = {S: quote(S, 10.2, T)}
        self.assertEqual(ideas50.reminder(self.d, REF, S, T)["value"], "9.89")
        contest(DAY)
        self.assertIn("issue", ideas50.reminder(self.d, REF, S, T))
        self.assertIn("收盘记录冲突", self.page()["issue"])
        for c in (S, P):
            self.core.save_bars(c, raw(c))
        self.publish(DAYS[62])
        contest(DAYS[62])
        with self.assertRaisesRegex(ValueError, "收盘记录冲突"):
            self.practice()
        self.assertFalse(self.db.execute("SELECT count(*) FROM replay23_runs").fetchone()[0])

    def test_preserve_published_reference_in_hidden_exercise_only_reveal_on_settlement(self):
        self.publish(DAYS[59])
        self.publish(DAYS[59], codes=(P,), version=2)
        for c in (S, P):
            self.core.save_bars(c, raw(c))
        before = list(map(tuple, self.read()))
        self.assertEqual(self.page(day=DAYS[59])["days"], 120)
        g = self.practice()
        self.assertEqual(len(g["assets"]), 2)
        self.assertNotIn("origin", g)
        self.assertNotIn(DAYS[59], json.dumps(g))
        snap = json.loads(self.db.execute("SELECT snapshot FROM replay23_runs").fetchone()[0])
        self.assertEqual(snap["origin"], TRAIN)
        for i in range(5):
            g = replay23.request(self.core, "replayOrders50", dict(id=g["id"], step=i, orders=[]))
        self.assertEqual(g["origin"], TRAIN)
        self.assertEqual(g["start"], DAYS[60])
        r = replay23.request(self.core, "replayBranch50", dict(id=g["id"], day=5))
        self.assertNotIn("origin", r)
        r = replay23.request(self.core, "replayOrders50", dict(id=r["id"], step=4, orders=[]))
        self.assertEqual(r["origin"], TRAIN)
        one = self.practice(origin=dict(TRAIN, revision=2), size=1, codes=[], code=P)
        self.assertNotIn("origin", one)
        replay23.request(self.core, "replayStep", dict(id=one["id"], step=0, action="hold"))
        r = replay23.request(self.core, "replayFinish", dict(id=one["id"], step=1))
        self.assertEqual(r["origin"], dict(TRAIN, revision=2))
        self.assertEqual(before, list(map(tuple, self.read())))

    def test_reject_swaps_before_network_and_disagreeing_prices_before_commit(self):
        self.publish(DAYS[59], price=10.05)
        self.publish(DAYS[59], at=DAYS[60] + " 11:00:00", version=2)
        desk = practice50.Desk(self.b)
        for extra in (
            dict(start=DAYS[61]),
            dict(fixed=False),
            dict(origin=dict(TRAIN, revision=2)),
            dict(codes=["000002", S]),
            dict(origin=dict(TRAIN, score=100)),
            dict(codes=[], watch=True),
        ):
            plan = dict(origin=TRAIN, start=DAYS[60], days=5, size=2, codes=[S, P], fixed=True)
            with self.assertRaises(ValueError):
                desk.request(
                    "startPractice50", dict(mode="live", network=True, task=10, plan=dict(plan, **extra))
                )
            self.assertFalse(self.b.jobs)
        for c in (S, P):
            self.core.save_bars(c, raw(c))
        with self.assertRaisesRegex(ValueError, "收盘价不一致"):
            self.practice()
        self.assertFalse(self.db.execute("SELECT count(*) FROM replay23_runs").fetchone()[0])
