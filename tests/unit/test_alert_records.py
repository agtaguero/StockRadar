"""Cross-producer checks for the local alert log and its related state."""

import sqlite3
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.app import intraday_monitor as service18
from radar.app import merge as merge60
from radar.app.core import Core
from radar.backtest import run_history as log54
from radar.base import timing
from radar.market import alert_records
from radar.portfolio import workspace as cockpit35
from radar.strategy import strategy_alerts as alerts26
from radar.workers import outbox as delivery43
from tests.unit.test_alerts26 import strategy
from tests.unit.test_lifecycle import CODE, SHORT, quote, signal


class AlertRecords(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name)
        (home / "mode").write_text("live")
        self.core = Core(home)
        self.addCleanup(self.core.db.close)
        self.db = self.core.db.connection
        self.tick = quote(1, prev=10)
        self.core.q[CODE] = self.tick

    def test_same_tick_keeps_distinct_alerts_in_order_and_pushes_only_price_once(self):
        life = self.core.lifecycle
        life.subscribe(CODE, SHORT)
        life.observe(quote(), [signal("等待确认")])
        self.core.db.rule(CODE, "above", 10, cooldown=0)
        event = dict(self.tick, eligible=True, kind="volume", label="放量", detail="分钟样本")
        (minute,) = service18.notices(self.core, [event, event])
        (confirmed,) = life.observe(self.tick, [signal("条件满足")])
        (price,) = self.core.db.evaluate([self.tick])
        self.assertFalse(service18.notices(self.core, [event]))
        self.assertFalse(life.observe(self.tick, [signal("条件满足")]))
        self.assertFalse(self.core.db.evaluate([self.tick]))

        rows = self.core.db.snapshot()["alerts"][::-1]
        self.assertEqual(minute, {"message": rows[0]["message"]})
        self.assertEqual(rows[1:], [confirmed, price])
        self.assertTrue(all(not row["read"] and row["time"] == self.tick["time"] for row in rows))
        evidence = life.evidence([row["id"] for row in rows])
        self.assertEqual(list(evidence), [confirmed["id"]])
        self.assertEqual(evidence[confirmed["id"]]["signal"], signal("条件满足"))

        self.core.db.read_all()
        self.assertTrue(all(r["read"] for r in self.core.db.snapshot()["alerts"]))
        clock = datetime.fromisoformat(self.tick["time"])
        phone = dict(after=0, kind="test", channel_id="synthetic")
        for _ in range(2):
            delivery43.enqueue(self.db, phone, [CODE], [], clock)
        queued = self.db.execute("SELECT event,message FROM delivery43 ORDER BY id")
        self.assertEqual([tuple(r) for r in queued], [(f"price-{price['id']}", price["message"])])

    def test_failed_price_marker_leaves_no_alert_and_allows_same_tick_retry(self):
        self.core.db.rule(CODE, "above", 10, cooldown=5)
        self.db.execute("""CREATE TEMP TRIGGER reject_marker BEFORE INSERT ON price_ids43
                           BEGIN SELECT RAISE(ABORT,'marker'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "marker"):
            self.core.db.evaluate([self.tick])
        self.assertFalse(self.core.db.snapshot()["alerts"])
        self.assertFalse(self.db.execute("SELECT 1 FROM price_ids43").fetchone())
        self.db.execute("DROP TRIGGER reject_marker")
        (price,) = self.core.db.evaluate([self.tick, self.tick])
        self.assertEqual(self.core.db.snapshot()["alerts"], [price])
        self.assertEqual(
            [key for (key,) in self.db.execute("SELECT id FROM price_ids43")], [price["id"]]
        )

    def test_read_and_append_leave_transaction_to_the_owner(self):
        self.db.execute("BEGIN IMMEDIATE")
        alert = alert_records.append(self.db, CODE, self.tick["time"], "合成记录")
        alert_records.mark_read(self.db)
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.core.db.snapshot()["alerts"], [dict(alert, read=True)])
        self.db.rollback()
        self.assertFalse(self.core.db.snapshot()["alerts"])

    def test_follow_cursor_and_all_selected_rows_roll_back_on_second_failure(self):
        day = "2025-12-15"
        clock = datetime.fromisoformat(day + " 15:00:00")
        with self.db:
            self.db.execute(
                """INSERT INTO follows54(id,strategy,kind,created,start,finish,active,note)
                   VALUES(1,1,'remind',?,?,?,1,'')""",
                (str(clock), day, day),
            )
        params = dict(follow=1, end=day, strategy={"name": "测试"}, identity={"revision": 1}, stamps={})
        picks = [dict(code=code, name="示例", score=80) for code in (CODE, "000001")]
        self.db.execute("""CREATE TEMP TRIGGER reject_second BEFORE INSERT ON alerts
                           WHEN NEW.code='000001' BEGIN SELECT RAISE(ABORT,'second'); END""")
        with patch.object(timing, "now", return_value=clock):
            with self.assertRaisesRegex(sqlite3.IntegrityError, "second"):
                log54.complete(self.db, params, dict(picks=picks))
            self.assertFalse(self.core.db.snapshot()["alerts"])
            self.assertEqual(
                tuple(self.db.execute("SELECT last,active FROM follows54").fetchone()), ("", 1)
            )
            self.db.execute("DROP TRIGGER reject_second")
            sent = log54.complete(self.db, params, dict(picks=picks))
            self.assertFalse(log54.complete(self.db, params, dict(picks=picks)))
        self.assertEqual([item["code"] for item in sent], [CODE, "000001"])
        rows = self.core.db.snapshot()["alerts"][::-1]
        self.assertEqual(sent, [dict(code=r["code"], message=r["message"]) for r in rows])
        self.assertEqual({r["time"] for r in rows}, {str(clock)})

    def seed_watch(self):
        self.core.db.watch(CODE, "自选", "原备注")
        alerts26.request(self.core, "addAlert26", dict(code=CODE, side="buy", rule=strategy()))
        with self.db:
            self.db.execute("UPDATE alert_rules26 SET matched=1,last='2025-12-12',note='样本'")

    def watch_state(self):
        return tuple(
            self.db.execute(
                """SELECT group_name,watch.note,matched,last,alert_rules26.note
               FROM watch JOIN alert_rules26 USING(code) WHERE code=?""",
                (CODE,),
            ).fetchone()
        )

    def test_failed_blacklist_reset_leaves_watch_entry_unchanged(self):
        self.seed_watch()
        before = self.watch_state()
        self.db.execute("""CREATE TEMP TRIGGER reject_reset BEFORE UPDATE ON alert_rules26
                           BEGIN SELECT RAISE(ABORT,'reset'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "reset"):
            self.core.mutate("watch", dict(code=CODE, group="黑名单"))
        self.assertEqual(self.watch_state(), before)
        self.assertFalse(self.db.in_transaction)

    def test_import_keeps_box_and_joins_watch_reset_and_layout_in_one_transaction(self):
        self.seed_watch()
        before = self.watch_state()
        box = [10, 20, 300, 450]
        saved = cockpit35.save(self.db, dict(workspace51=dict(layout="daily", box=box)))
        self.db.execute("BEGIN IMMEDIATE")
        watch = dict(group="watch", key=CODE, value={"group": "黑名单"})
        layout = dict(group="layout", key="layout", value={"workspace51": {"layout": "trade"}})
        merge60._write(self.db, watch, self.tick["time"])
        merge60._write(self.db, layout, self.tick["time"])
        self.assertEqual(self.watch_state(), ("黑名单", "原备注", None, "", ""))
        self.assertEqual(cockpit35.preferences(self.db)["workspace51"], dict(layout="trade", box=box))
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.assertEqual(self.watch_state(), before)
        self.assertEqual(cockpit35.preferences(self.db), saved)
