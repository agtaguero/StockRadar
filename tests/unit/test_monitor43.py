"""Local-only broker ledger, per-instrument disconnect and delivery lifecycle tests."""

import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import monitor_desk as focus34
from radar.app.core import Core
from radar.base import channels as ch
from radar.base import monitor_state
from radar.market import quote_gaps as gaps43
from radar.portfolio import account as account37
from radar.portfolio import held_symbols as coverage43
from radar.workers import collector as daily
from radar.workers import monitor_worker as w
from radar.workers import outbox as delivery43
from tests.unit.test_focus34 import C, T, quote

B = "000001"
PHONE = dict(
    kind="wechat", token="offline-test-channel", dest="", detail=False, after=0, channel_id="test"
)


def at(seconds):
    return T + timedelta(seconds=seconds)


class Local(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / "mode").write_text("live")
        self.core = Core(self.home)
        self.addCleanup(self.core.db.close)
        self.db = self.core.db.connection

    def batch(self, kind="opening", qty=100, day="2026-12-07"):
        item = dict(side=kind, qty=qty, code=C, date=day, price=10, fee=0)
        with patch.object(account37, "clock", return_value=T):
            page, stage = account37.preview(self.core, {}, [(1, item)], "测试")
            self.assertFalse(page["errors"], page)
            return account37.commit(
                self.core, stage, dict(token=stage["token"], confirm=True, acceptUnknown=True)
            )


class Link(Local):
    def test_opt_in_independent_and_undo(self):
        self.batch()
        self.assertEqual(w.resolve(self.db, monitor_state.DEFAULT), [])
        self.assertEqual(daily.pool(self.core, daily.DEFAULT), [])
        self.assertEqual(coverage43.ledger_view(self.core)[0]["focus"], "未纳入")
        f = dict(monitor_state.DEFAULT, enabled=True, ledger=True)
        ch.write(self.home / w.CONFIG, f)
        self.assertEqual(w.resolve(self.db, f), [C])
        row = coverage43.ledger_view(self.core)[0]
        self.assertEqual((row["focus"], row["daily"]), ("已纳入", "未纳入"))
        d = dict(daily.DEFAULT, ledger=True)
        ch.write(self.home / daily.CONFIG, d)
        self.assertEqual(daily.pool(self.core, d), [C])
        self.assertIn("暂停", coverage43.ledger_view(self.core)[0]["daily"])
        self.batch("sell", 50, "2026-12-08")
        self.assertTrue(daily.member(self.db, d, C))
        last = self.batch("sell", 50, "2026-12-09")
        self.assertEqual(w.resolve(self.db, f), [])
        self.assertFalse(daily.member(self.db, d, C))
        account37.undo(self.core, dict(id=last, confirm=True))
        self.assertEqual(w.resolve(self.db, f), [C])
        self.assertEqual(daily.pool(self.core, d), [C])
        with self.assertRaises(ValueError):
            daily.validate(dict(daily.DEFAULT, ledger=1))
        self.assertFalse(focus34.parse(dict(interval=5, ledger="yes"), True)["ledger"])

    def test_dedup_blacklist_and_cap(self):
        self.batch()
        self.core.db.watch(C, "重点关注")
        self.core.db.position(C, 10, 100)
        f = dict(monitor_state.DEFAULT, enabled=True, ledger=True, codes=[C, B])
        self.assertEqual(w.resolve(self.db, f), [C, B])
        f["codes"] = [str(601000 + i) for i in range(30)]
        ch.write(self.home / w.CONFIG, f)
        self.assertIn("30", coverage43.ledger_view(self.core)[0]["focus"])
        self.assertEqual(focus34.summary(self.core)["skipped"], 1)
        self.core.db.watch(C, "黑名单")
        self.assertNotIn(C, w.resolve(self.db, dict(f, codes=[C])))
        self.assertEqual(daily.pool(self.core, dict(daily.DEFAULT, ledger=True)), [])
        self.assertEqual(coverage43.ledger_view(self.core)[0]["daily"], "黑名单")

    def test_ledger_removal_before_collector_write(self):
        key = self.batch()
        cfg = dict(daily.DEFAULT, enabled=True, ledger=True)
        ch.write(self.home / daily.CONFIG, cfg)
        now = T.replace(hour=17)
        day = str(T.date())
        targets = daily.prepare(self.core, cfg, day, now)
        item = daily.next_item(self.db, day, cfg, targets, now)
        self.assertEqual(item[0], C)

        def during(*args):
            account37.undo(self.core, dict(id=key, confirm=True))
            return []

        writer = Mock()
        self.assertFalse(
            daily.work(self.core, cfg, day, item, clock=lambda: now, reader=during, writer=writer)
        )
        writer.assert_not_called()


class Episodes(Local):
    def test_library_switch_resets_episode_but_background_reattach_keeps_it(self):
        desk = focus34.Desk(SimpleNamespace(core=self.core, jobs={}))
        path = self.home / w.CONFIG
        with patch.object(w, "start"):
            desk.request("saveFocus34", dict(enabled=True, background=True, codes=C, interval=5))
            initial = ch.read(path)
            desk.detach()
            desk.attach()
            self.assertEqual(ch.read(path)["session43"], initial["session43"])
            desk.detach(switch=True)
            self.core.db.rule(C, "above", 9.5, 1)
            self.assertEqual(len(w.store.evaluate_rules(self.db, [quote(30)])), 1)
            desk.attach()
            resumed = ch.read(path)
            self.assertNotEqual(resumed["session43"], initial["session43"])
            self.assertGreater(resumed["after43"], initial["after43"])

    def test_rapid_resume_starts_new_observation_and_price_cursor(self):
        desk = focus34.Desk(SimpleNamespace(core=self.core, jobs={}))
        cfg = dict(enabled=True, codes=C + " " + B, interval=5)
        book = {}
        ch.set_channel(
            self.home, dict(type="phone", kind="wechat", token="offline-test-channel", consent=True), 0
        )
        self.core.db.rule(C, "above", 9.5, 1)

        def poll(sec):
            with patch.object(w.feeds, "quote_page", return_value={"sz" + B: quote(sec, B)}):
                w.tick(self.home, self.db, book, ch.read(self.home / w.CONFIG), lambda: at(sec))

        with patch.object(w, "start"), patch.object(ch, "send") as send:
            desk.request("saveFocus34", cfg)
            poll(0)
            desk.request("pauseFocus34", {})
            # A foreground price alert can still fire while the separate monitor is paused.
            self.assertEqual(len(w.store.evaluate_rules(self.db, [quote(30)])), 1)
            desk.request("saveFocus34", cfg)
            poll(70)
            self.assertEqual(book["gaps"][C]["seconds"], 0)
            send.assert_not_called()
            # An ordinary interval edit must not restart the episode.
            desk.request("saveFocus34", dict(cfg, interval=10))
            poll(131)
            send.assert_called_once()
            self.assertEqual([r["kind"] for r in delivery43.summary(self.db)], ["断报"])

    def test_partial_missing_recovery_and_pause(self):
        book = {}

        def step(seconds, found=(B,), skip=None):
            return gaps43.observe(book, [C, B], found, skip or {}, at(seconds))

        for i in (0, 10, 45, 59):
            self.assertFalse(step(i))
        self.assertEqual(step(60)[0][:2], (C, "断报"))
        self.assertFalse(step(70))
        self.assertEqual(step(75, [C, B])[0][:2], (C, "恢复"))
        self.assertFalse(step(76, [C, B]))
        self.assertFalse(step(80))
        self.assertFalse(step(180, [], {C: "停牌"}))
        self.assertFalse(step(240))
        self.assertFalse(step(310, []))
        self.assertFalse(step(3600))
        self.assertEqual(book["gaps"][C]["seconds"], 0)
        gaps43.observe(book, [C, B], [B], {}, T.replace(hour=11, minute=29))
        self.assertFalse(gaps43.observe(book, [C, B], [B], {}, T.replace(hour=13)))
        self.assertEqual(book["gaps"][C]["seconds"], 0)
        self.assertFalse(gaps43.observe(book, [C, B], [B], {}, T.replace(hour=15)))
        self.assertFalse(book["gaps"])

    def test_recorded_halt_excluded_and_resumed(self):
        with self.db:
            self.db.execute(
                """INSERT INTO facts41(code,day,kind,slot,value,published,source,seen,version,void)
                VALUES(?,'2026-12-10','trade','','停牌','2026-12-09','合成','2026-12-10 09:00:00',1,0)""",
                (C,),
            )
        self.assertEqual(gaps43.exclusions(self.db, [C, B], T), {C: "停牌"})
        with self.db:
            self.db.execute(
                """INSERT INTO facts41(code,day,kind,slot,value,published,source,seen,version,void)
                VALUES(?,'2026-12-11','trade','','复牌','2026-12-10','合成','2026-12-11 10:00:30',1,0)""",
                (C,),
            )
        self.assertEqual(gaps43.exclusions(self.db, [C, B], T), {C: "停牌"})
        self.assertFalse(gaps43.exclusions(self.db, [C, B], at(35)))

    def test_actual_monitor_rejects_changed_scope(self):
        key = self.batch()
        cfg = dict(monitor_state.DEFAULT, background=True, enabled=True, ledger=True)
        ch.write(self.home / w.CONFIG, cfg)
        book = {}

        def receive(*args):
            account37.undo(self.core, dict(id=key, confirm=True))
            return {"sh" + C: quote()}

        with patch.object(w.feeds, "quote_page", side_effect=receive):
            w.tick(self.home, self.db, book, cfg, lambda: T)
        self.assertFalse(book.get("quotes"))
        self.assertFalse(self.core.db.quotes())


class Receipts(Local):
    def send(self, sec=0, phone=PHONE, codes=(C,), guard=None):
        return delivery43.dispatch(self.db, phone, codes, at(sec), guard)

    def start(self):
        row = ("note", str(T), C, "断报", "离线提醒")
        for _ in range(2):
            delivery43.enqueue(self.db, PHONE, [C], [row], T)
        self.assertEqual(len(delivery43.summary(self.db)), 1)

    def receipt(self):
        return delivery43.summary(self.db)[0]

    def test_retry_with_ack(self):
        self.start()
        with patch.object(
            ch, "post", side_effect=[{"errcode": 45009}, {"errcode": 1}, {"errcode": 0}]
        ) as post:
            for sec in (0, 0, 9, 10, 39, 40, 41, 119):
                self.send(sec)
            self.assertEqual(post.call_count, 3)
            self.assertNotIn("离线提醒", str(post.call_args))
        self.assertEqual(self.receipt()["state"], "accepted")
        self.assertNotIn(PHONE["token"], "".join(self.db.iterdump()))
        self.assertNotIn("audience", json.dumps(focus34.summary(self.core)))

    def test_failure_limit(self):
        self.start()
        with patch.object(ch, "post", return_value={"errcode": 3}) as post:
            for sec in (0, 10, 40, 100, 120):
                self.send(sec)
            self.assertEqual(post.call_count, 3)
        self.assertEqual(self.receipt()["state"], "failed")

    def test_ambiguous_delivery_no_retry(self):
        self.start()
        with patch.object(ch, "post", return_value={}) as post:
            self.send()
            self.send(12)
            post.assert_called_once()
        self.assertEqual(self.receipt()["state"], "unknown")
        with self.db:
            self.db.execute("UPDATE delivery43 SET state='sending'")
        delivery43.recover(self.db)
        self.assertEqual(self.receipt()["state"], "unknown")

    def test_revoked_and_stale(self):
        self.start()
        with patch.object(ch, "send") as send:
            for args, expected in [
                ({"phone": None}, "cancelled"),
                ({"phone": dict(PHONE, channel_id="changed")}, "cancelled"),
                ({"codes": (B,)}, "cancelled"),
                ({"sec": 121}, "expired"),
                ({"guard": lambda: False}, "cancelled"),
            ]:
                with self.db:
                    self.db.execute("UPDATE delivery43 SET state='queued'")
                self.send(**args)
                self.assertEqual(self.receipt()["state"], expected)
            send.assert_not_called()

    def test_pause_cancels_pending(self):
        self.start()
        focus34.Desk(SimpleNamespace(core=self.core)).request("pauseFocus34", {})
        self.assertEqual(self.receipt()["state"], "cancelled")

    def test_excludes_non_price_alerts(self):
        with self.db:
            self.db.execute(
                "INSERT INTO alerts(code,time,message) VALUES(?,?,?)", (C, str(T), "内部账本备注")
            )
        with patch.object(ch, "send") as send:
            w.process(self.db, dict(codes=[C]), [], "", dict(phone=dict(PHONE, detail=True)), T)
            send.assert_not_called()
