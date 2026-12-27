"""Offline scheduling, consent, date boundaries, retries and historical visibility."""

import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from queue import Queue
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from radar.app import data_hub as service17
from radar.app import dispatch as service27
from radar.app.core import Core
from radar.base import sessions as trading
from radar.market import data_center as center17
from radar.market import quotes as feeds
from radar.market import refresh_schedule as schedule31
from radar.market import watchlist_refresh as refresh30
from tests.unit.test_refresh30 import CODE, DAY, sample

CLOSE = datetime.fromisoformat(DAY + " 16:30:00")
HALF_HOUR = timedelta(minutes=30)


def partial(code, kind, target, token):
    if kind == "stock":
        raise feeds.FeedError("HTTP 429 proxy-private")
    if kind == "value":
        return []
    return sample(code, kind, target, token)


class Schedule31(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name)
        (home / "mode").write_text("live")
        self.clock = Mock(return_value=CLOSE)
        for name in ("radar.base.timing.now", "radar.app.core.now", "radar.market.quotes.now"):
            self.replace(name, self.clock)
        self.network = self.replace("radar.market.quotes.urlopen", Mock(side_effect=AssertionError("offline")))
        self.replace("radar.market.watchlist_refresh.INTERVAL", 0)
        self.core = Core(home)
        self.addCleanup(lambda: self.core.db.close())
        self.bridge = SimpleNamespace(
            core=self.core,
            jobs={},
            hub=Mock(),
            send=Mock(),
            snapshot=self.core.state,
            services=SimpleNamespace(thread_map={}, has_writer=Mock(return_value=False)),
        )
        self.bridge.hub.run.side_effect = self.submit
        self.desk = refresh30.Desk(self.bridge)
        self.core.db.watch(CODE, "自选", "private-note")

    def tearDown(self):
        self.network.assert_not_called()

    def replace(self, key, value):
        p = patch(key, value)
        self.addCleanup(p.stop)
        return p.start()

    @property
    def db(self):
        return self.core.db.connection

    def submit(self, name, work):
        self.token = self.bridge.jobs[name] = Event()
        self.work = work

    def send(self, event, data):
        self.desk.receive(refresh30.JOB, event, data, self.token)

    def page(self):
        return self.desk.request("schedule31", {})

    def save(self, **kwargs):
        prefs = dict(schedule31.DEFAULT, enabled=True)
        return self.desk.request("saveSchedule31", dict(prefs, **kwargs))

    def poll(self, t=CLOSE):
        self.clock.return_value = t
        self.desk.poll(t)

    def finish(self, fetch=sample):
        with patch.object(refresh30, "_fetch", side_effect=fetch):
            self.work(self.token, self.send)
        self.send("done", None)
        return self.page()

    def test_default_and_strict_consent(self):
        self.assertTrue(schedule31.OPERATIONS <= service27.OPERATIONS)
        self.assertEqual(schedule31.settings(self.db), schedule31.DEFAULT)
        self.assertIsNone(center17.read(self.db, "schedule31"))
        self.poll()
        for key, bad in [
            ("time", "14:59"),
            ("time", "24:00"),
            ("time", "15:60"),
            ("time", "15:3"),
            ("time", "16:30:00"),
            ("time", 1530),
            ("enabled", 1),
            ("autoRetry", "true"),
            ("scope", "local"),
            ("extra", 0),
        ]:
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                self.save(**{key: bad})
        with self.assertRaises(ValueError):
            self.desk.request("saveSchedule31", dict(enabled=True))
        self.assertFalse(self.save(enabled=False, autoRetry=True)["autoRetry"])
        center17.write(self.db, "schedule31", dict(schedule31.DEFAULT, enabled="yes"))
        self.poll()
        self.assertFalse(self.page()["enabled"])
        self.bridge.hub.run.assert_not_called()

    def test_time_session_verified_calendar_and_busy(self):
        self.save()
        self.poll(CLOSE - timedelta(seconds=1))
        for day in ("2026-03-28", "2026-10-01", "2039-03-01"):
            self.poll(datetime.fromisoformat(day + " 18:00:00"))
        self.assertIn("数据中心", self.page()["status"])
        self.bridge.jobs["backupLocal"] = Event()
        self.poll()
        self.assertIn("等待", self.page()["status"])
        self.bridge.jobs.clear()
        self.bridge.services.has_writer.return_value = True
        self.poll()
        self.bridge.hub.run.assert_not_called()
        self.bridge.services.has_writer.return_value = False
        # 08:30 UTC is 16:30 in Shanghai.
        self.desk.poll(CLOSE.replace(hour=8, tzinfo=timezone.utc))
        self.assertEqual(self.page()["last"]["started"], str(CLOSE))
        self.poll()
        self.assertEqual(self.bridge.hub.run.call_count, 1)
        self.finish()
        self.core.switch("live")
        self.save(time="15:00")
        self.poll(CLOSE.replace(hour=20))
        self.assertEqual(self.bridge.hub.run.call_count, 1)

    def test_empty_scope_waits_without_fallback_and_deduplicates(self):
        self.core.db.watch("000001", "黑名单")
        self.core.db.position("000001", 4, 100)
        self.core.db.watch("510300", "自选")
        self.save(scope="positions", time="15:00")
        self.poll(CLOSE.replace(hour=15, minute=0))
        self.assertIsNone(self.page()["last"])
        self.assertIn("暂无", self.page()["status"])
        self.core.db.position(CODE, 321.24, 875432)
        self.core.db.watch("600036", "自选")
        self.poll()
        self.assertEqual(self.page()["counts"], dict(all=2, watch=2, positions=1))
        self.assertEqual(self.page()["last"]["total"], 5)
        self.assertEqual(self.finish()["last"]["ok"], 5)

    def test_hub_keeps_real_seen_time_and_sends_only_typed_arguments(self):
        self.core.db.position(CODE, 321.24, 875432)
        self.save()
        queue = Queue()
        self.bridge.received = SimpleNamespace(emit=queue.put)
        self.bridge.hub = service17.Hub(self.bridge, [])
        observed = CLOSE.replace(hour=17, minute=7)
        self.core.config["auto"] = False
        with patch.object(refresh30, "_fetch", side_effect=sample) as fetch:
            self.poll(observed)
            while self.bridge.jobs:
                name, token, event, data = queue.get(timeout=3)
                self.desk.receive(name, event, data, token)
        self.assertEqual(len(fetch.call_args_list), 5)
        for args, kwargs in fetch.call_args_list:
            self.assertEqual((args[0], args[2], len(args), kwargs), (CODE, DAY, 4, {}))
            self.assertIsInstance(args[3], Event)
        self.assertEqual(self.page()["last"]["ok"], 5)
        self.assertFalse(self.page()["alerts"])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM history30").fetchone()[0], 7)
        for kind, seen in self.db.execute("SELECT kind,seen FROM history30"):
            self.assertIn(kind, ("stock", "value", "report"))
            self.assertEqual(seen, str(observed))
        for value in ("private-note", "321.24", "875432"):
            self.assertNotIn(value, json.dumps(self.page()))

    def test_partial_failure_retry_after_restart_once_and_only_failed_items(self):
        self.save(autoRetry=True)
        self.poll()
        ended = CLOSE + timedelta(minutes=3)
        self.clock.return_value = ended
        first = self.finish(partial)
        run = first["alerts"][0]
        self.assertEqual((run["ok"], run["failed"], run["missing"]), (3, 1, 1))
        self.assertEqual(first["retryAt"], str(ended + HALF_HOUR))
        sent = self.bridge.send.call_args.kwargs
        self.assertEqual(sent["scheduleAlerts31"], 1)
        self.assertIn("未成功", sent["message"])
        self.assertNotIn("proxy-private", str(self.desk.request("quality30", {})))
        self.core.switch("live")
        self.desk = refresh30.Desk(self.bridge)
        self.poll(ended + HALF_HOUR - timedelta(seconds=1))
        self.assertEqual(self.bridge.hub.run.call_count, 1)
        self.poll(ended + HALF_HOUR)
        self.assertEqual(self.page()["alertCount"], 0)
        retry = self.finish(partial)
        second = retry["alerts"][0]
        self.assertEqual((second["attempt"], second["total"], second["retry"]), ("retry", 2, run["id"]))
        self.assertFalse(retry["retryAt"])
        self.poll(ended + 2 * HALF_HOUR)
        self.assertEqual(self.bridge.hub.run.call_count, 2)
        self.desk.request("retrySchedule31", dict(id=second["id"]))
        done = self.finish()
        self.assertEqual((done["last"]["attempt"], done["last"]["ok"]), ("manual", 2))
        self.assertFalse(done["alerts"])
        self.assertEqual(schedule31.alert_count(self.db), 0)
        seen = self.db.execute("SELECT DISTINCT seen FROM history30 WHERE kind='stock'").fetchone()[0]
        self.assertEqual(seen, str(ended + 2 * HALF_HOUR))

    def test_reminder_dismissal_and_journal_outside_recent_window(self):
        self.save(autoRetry=True)
        self.poll()
        key = self.finish(partial)["last"]["id"]
        for _ in range(30):
            self.desk.request("refresh30", {})
            self.send("error", "private")
        page = self.desk.request("quality30", dict(id=key))
        self.assertEqual(page["run"]["id"], key)
        self.assertEqual(len(page["runs"]), 31)
        for bad in (None, False, "1", key + 1):
            with self.assertRaises(ValueError):
                self.desk.request("dismissSchedule31", dict(id=bad))
        self.desk.request("dismissSchedule31", dict(id=key))
        self.poll(CLOSE + HALF_HOUR)
        self.assertFalse(self.bridge.jobs)
        self.assertFalse(self.page()["alerts"])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM refresh30_runs").fetchone()[0], 31)
        with self.assertRaises(ValueError):
            self.desk.request("retrySchedule31", dict(id=key))

    def test_old_manual_retry_resolves_alert_and_cancels_automatic_retry(self):
        self.save(autoRetry=True)
        self.poll()
        run = self.finish(partial)["last"]
        self.desk.request("retryRefresh30", dict(id=run["id"]))
        self.assertEqual(self.finish()["last"]["attempt"], "manual")
        self.poll(CLOSE + HALF_HOUR)
        self.assertEqual(self.bridge.hub.run.call_count, 2)
        self.assertFalse(self.page()["alerts"])

    def test_disabling_retry_or_changing_scope_withdraws_permission(self):
        self.save(autoRetry=True)
        self.poll()
        self.save(autoRetry=False)
        self.save(autoRetry=True)
        self.assertFalse(self.finish(partial)["retryAt"])
        self.poll(CLOSE + HALF_HOUR)
        self.assertFalse(self.bridge.jobs)
        monday = CLOSE + timedelta(days=3)
        self.poll(monday)
        self.assertTrue(self.finish(partial)["retryAt"])
        self.save(autoRetry=True, scope="positions")
        self.assertFalse(self.page()["retryAt"])
        self.poll(monday + HALF_HOUR)
        self.assertFalse(self.bridge.jobs)

    def test_removed_scope_is_rechecked_before_retry(self):
        self.save(autoRetry=True)
        self.poll()
        self.finish(partial)
        self.core.db.watch(CODE, "黑名单")
        self.poll(CLOSE + HALF_HOUR)
        self.assertFalse(self.page()["retryAt"])
        self.assertTrue(self.page()["alerts"])
        self.core.db.watch(CODE, "自选")
        self.poll(CLOSE + 2 * HALF_HOUR)
        self.assertFalse(self.bridge.jobs)

    def test_stop_switch_restart_and_late_response(self):
        self.save(autoRetry=True)
        self.poll()
        key = self.page()["id"]
        with self.assertRaises(ValueError):
            self.desk.request("stopRefresh30", dict(id=key + 1))
        self.assertFalse(self.token.is_set())
        self.desk.request("stopRefresh30", dict(id=key))
        stopped = self.finish()
        self.assertEqual(stopped["last"]["state"], "stopped")
        self.assertFalse(stopped["retryAt"])
        self.poll(CLOSE + HALF_HOUR)
        self.assertFalse(self.bridge.jobs)
        self.poll(CLOSE + timedelta(days=3))
        self.desk.detach()
        self.assertTrue(self.token.is_set())
        self.bridge.jobs.clear()
        self.core.switch("demo")
        self.send("item", (CODE, "stock", [], "", ""))
        self.poll()
        self.assertFalse(self.page()["enabled"])
        self.assertIsNone(self.page()["last"])
        for op in schedule31.OPERATIONS - {"schedule31"}:
            with self.assertRaises(ValueError):
                self.desk.request(op, dict(id=1))
        self.core.switch("live")
        self.assertEqual(self.page()["last"]["state"], "stopped")
        self.assertEqual(self.page()["alertCount"], 2)
        self.assertFalse(self.db.execute("SELECT 1 FROM history30").fetchone())

    def test_unexpected_exit_stops_interrupted_run_without_retry(self):
        self.save(autoRetry=True)
        self.poll()
        self.bridge.jobs.clear()
        self.core.switch("live")
        self.desk = refresh30.Desk(self.bridge)
        self.poll(CLOSE + HALF_HOUR)
        self.assertFalse(self.bridge.jobs)
        self.assertEqual(self.page()["alerts"][0]["skipped"], 5)
        self.assertFalse(self.page()["retryAt"])

    def test_late_worker_error_after_stop_cannot_restart_queries(self):
        self.save(autoRetry=True)
        self.poll()
        self.desk.request("stopRefresh30", {})
        self.send("error", "proxy-private")
        self.assertEqual(self.page()["last"]["state"], "stopped")
        self.assertFalse(self.page()["retryAt"])
        self.poll(CLOSE + HALF_HOUR)
        self.assertFalse(self.bridge.jobs)

    def test_reminder_limit_preserves_earlier_alerts(self):
        self.save()
        day = CLOSE.date()
        for _ in range(31):
            self.poll(datetime.combine(day, CLOSE.time()))
            self.send("error", "proxy-private")
            day = trading.next_session(day)
        d = self.page()
        self.assertEqual((d["alertCount"], len(d["alerts"])), (31, 30))
        self.assertEqual(d["alerts"][-1]["id"], 2)
        d = self.desk.request("dismissSchedule31", dict(id=31))
        self.assertEqual(d["alertCount"], 30)
        self.assertEqual(d["alerts"][-1]["id"], 1)

    def test_late_run_and_retry_never_carry_across_midnight(self):
        self.save(autoRetry=True, time="23:59")
        self.poll(CLOSE.replace(hour=23, minute=59))
        self.assertFalse(self.finish(partial)["retryAt"])
        self.poll(CLOSE + timedelta(days=1))
        self.assertFalse(self.bridge.jobs)
        self.poll((CLOSE + timedelta(days=3)).replace(hour=23, minute=59))
        self.clock.return_value = (CLOSE + timedelta(days=4)).replace(hour=0, minute=0)
        self.send("item", (CODE, "stock", sample(CODE, "stock", DAY, self.token), "", ""))
        self.send("done", None)
        self.assertEqual(self.page()["last"]["state"], "stopped")
        self.assertFalse(self.db.execute("SELECT 1 FROM history30 WHERE kind='stock'").fetchone())

    def test_launch_failure_is_recorded_but_exception_text_is_private(self):
        self.save()
        self.bridge.hub.run.side_effect = RuntimeError("proxy-private")
        self.poll()
        self.assertEqual(self.page()["last"]["state"], "failed")
        self.assertEqual(self.page()["alerts"][0]["skipped"], 5)
        self.assertNotIn("proxy-private", str(self.bridge.send.call_args_list))
        self.assertFalse(self.page()["retryAt"])
        self.poll(CLOSE + HALF_HOUR)
        self.assertEqual(self.bridge.hub.run.call_count, 1)

    def test_storage_error_cannot_authorise_an_untracked_request(self):
        self.save(autoRetry=True)
        self.db.execute("PRAGMA query_only=ON")
        self.bridge.send.reset_mock()
        self.poll()
        self.poll()
        self.assertEqual(self.bridge.send.call_count, 1)
        self.assertIn("存储权限", self.page()["status"])
        self.bridge.hub.run.assert_not_called()
        self.db.execute("PRAGMA query_only=OFF")
        self.poll()
        self.assertTrue(self.bridge.jobs)
        self.db.execute("PRAGMA query_only=ON")
        self.send("item", (CODE, "stock", [], "", ""))
        self.assertFalse(self.bridge.jobs)
        self.assertIn("写入权限", self.page()["status"])
        self.assertIn("写入权限", self.bridge.send.call_args.kwargs["message"])
        self.core.switch("live")
        self.assertEqual(self.page()["last"]["state"], "stopped")
        self.poll(CLOSE + HALF_HOUR)
        self.assertFalse(self.bridge.jobs)

    def test_scheduled_and_manual_versions_share_the_same_archive(self):
        self.save()
        self.poll()
        self.finish()
        before = self.db.execute("SELECT * FROM history30 ORDER BY kind,period").fetchall()
        self.assertEqual(len(before), 7)
        self.clock.return_value = CLOSE + HALF_HOUR
        self.desk.request("refresh30", {})
        self.finish()
        self.assertEqual(
            self.db.execute("SELECT * FROM history30 ORDER BY kind,period").fetchall(), before
        )
        self.assertEqual(self.page()["last"]["id"], 1)
        self.assertFalse(self.page()["alerts"])

    def test_previous_day_manual_retry_never_backdates_or_consumes_today(self):
        self.save()
        self.poll()
        first = self.finish(partial)["last"]
        monday = CLOSE + timedelta(days=3)
        self.clock.return_value = monday
        self.desk.request("retrySchedule31", dict(id=first["id"]))
        retry = self.finish()["last"]
        self.assertEqual((retry["day"], retry["target"]), (DAY, str(monday.date())))
        rows = self.db.execute("SELECT seen,available FROM history30 WHERE kind='stock'").fetchall()
        self.assertTrue(rows)
        self.assertTrue(all(seen == available == str(monday) for seen, available in rows))
        self.poll(monday)
        self.assertEqual(self.page()["last"]["attempt"], "auto")
        self.assertEqual(self.page()["last"]["day"], str(monday.date()))
        self.finish()
