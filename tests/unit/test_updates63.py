"""Exercise migrations and failures without starting a real network process."""

import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from radar.app import schedule_settings
from radar.app.core import Core
from radar.base import channels
from radar.market import collection_settings, refresh_schedule, watchlist_refresh
from radar.workers import collector, monitor_worker


class CombinedUpdates(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.core = Core(tmp.name)
        self.addCleanup(lambda: self.core.db.close())
        self.core.switch("live")
        self.db = self.core.db.connection
        self.path = self.core.home / collector.CONFIG
        self.desk = collector.Desk(SimpleNamespace(core=self.core, jobs={}))
        self.start = self.enterContext(patch.object(monitor_worker, "start", return_value=None))
        self.core.db.watch("600036", "自选")

    def seed_retry(self):
        with self.db:
            self.db.execute(
                "INSERT INTO refresh30_runs(id,scope,target,started) "
                "VALUES(71,'all','2026-12-11','2026-12-11 16:45:00')"
            )
            refresh_schedule.claim(self.db, 71, "2026-12-11", None, True, True)

    def view(self):
        return collection_settings.preview(self.core, refresh_schedule.settings(self.core.db))

    def request(self, *, consent=False, **changes):
        info = self.view()
        return dict(
            selection=info["selection"] | changes,
            revision=info["revision"],
            consent=consent,
        )

    def test_schedule_preview_and_worker_share_scope_without_starting_jobs(self):
        with self.db:
            self.db.execute("INSERT INTO holdings43(code) VALUES('600519')")
        cfg = dict(collector.DEFAULT, enabled=True, ledger=True, scope="watch")
        channels.write(self.path, cfg)
        desk = watchlist_refresh.Desk(self.desk.b)
        preview = desk.request("schedule31", {})["updates"]
        self.assertEqual(preview, self.view())
        self.assertEqual(preview["withLedger"]["watch"], len(collector.pool(self.core, cfg)))
        self.assertEqual(preview["withLedger"]["watch"], 2)
        self.start.assert_not_called()

    def test_existing_window_and_worker_are_read_without_writes_or_launches(self):
        self.assertFalse(self.view()["selection"]["enabled"])
        self.assertFalse(self.path.exists())
        old = dict(refresh_schedule.DEFAULT, enabled=True, scope="watch", time="17:12", autoRetry=True)
        refresh_schedule.save(self.db, old)
        self.assertLessEqual(old.items(), self.view()["selection"].items())
        self.assertFalse(self.path.exists())
        refresh_schedule.save(self.db, refresh_schedule.DEFAULT)
        cfg = dict(collector.DEFAULT, enabled=True, minutes=True, time="19:57", serial="fixture")
        channels.write(self.path, cfg)
        data = self.path.read_bytes()
        view = self.view()
        self.assertEqual(
            view["selection"],
            dict(
                enabled=True,
                background=True,
                scope="all",
                time="19:57",
                autoRetry=True,
                ledger=False,
                minutes=True,
            ),
        )
        self.assertEqual(self.path.read_bytes(), data)
        self.assertNotIn("fixture", str(view))
        self.start.assert_not_called()
        self.core.switch("demo")
        self.assertFalse(self.view()["selection"]["enabled"])
        with self.assertRaisesRegex(ValueError, "联网"):
            schedule_settings.save(self.desk, self.request(enabled=True))
        self.assertEqual(self.path.read_bytes(), data)

    def test_one_switch_is_exclusive_and_preserves_records(self):
        schedule_settings.save(self.desk, self.request(enabled=True, time="19:10", autoRetry=True))
        self.assertTrue(refresh_schedule.settings(self.db)["enabled"])
        self.assertFalse(self.path.exists())
        self.seed_retry()
        for consent in (False, 1, "yes", None):
            with self.assertRaisesRegex(ValueError, "确认"):
                schedule_settings.save(self.desk, self.request(background=True, consent=consent))
        self.start.assert_not_called()
        self.assertTrue(refresh_schedule.settings(self.db)["enabled"])
        request = self.request(background=True, consent=True, scope="watch", minutes=True)
        self.desk.b.jobs[watchlist_refresh.JOB] = True
        with self.assertRaisesRegex(ValueError, "正在更新"):
            schedule_settings.save(self.desk, request)
        self.desk.b.jobs.clear()
        schedule_settings.save(self.desk, request)
        self.assertFalse(refresh_schedule.settings(self.db)["enabled"])
        self.assertTrue(collection_settings.configured(self.core.home))
        self.assertTrue(self.desk.active)
        self.start.assert_called_once()
        self.assertEqual(self.view()["selection"], request["selection"])
        self.assertEqual(self.db.execute("SELECT allow_retry FROM schedule31").fetchone()[0], 0)
        with self.assertRaisesRegex(ValueError, "已变化"):
            schedule_settings.save(self.desk, request)
        schedule_settings.save(self.desk, self.request(background=False))
        self.assertFalse(self.desk.active or collection_settings.configured(self.core.home))
        self.assertTrue(refresh_schedule.settings(self.db)["enabled"])
        self.assertTrue(self.view()["selection"]["minutes"])
        schedule_settings.save(self.desk, self.request(enabled=False))
        self.assertFalse(self.view()["selection"]["enabled"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM schedule31").fetchone()[0], 1)
        self.start.assert_called_once()

    def test_encryption_change_invalidates_consent_before_launch(self):
        original = self.request(enabled=True, background=True, consent=True)
        self.assertFalse(self.view()["protected"])
        with patch("radar.base.database.active", return_value=True):
            self.assertTrue(self.view()["protected"])
            with self.assertRaisesRegex(ValueError, "已变化"):
                schedule_settings.save(self.desk, original)
            self.assertFalse(self.view()["selection"]["enabled"])
        self.assertFalse(self.path.exists())
        self.start.assert_not_called()

    def test_invalid_options_cannot_authorize_independent_network_access(self):
        for key, value in (
            ("enabled", 1),
            ("background", 1),
            ("scope", "local"),
            ("time", "12:13"),
            ("autoRetry", "true"),
            ("ledger", 1),
            ("minutes", None),
            ("unknown", True),
        ):
            request = self.request(enabled=True, background=True, consent=True)
            request["selection"][key] = value
            with self.assertRaises(ValueError):
                schedule_settings.save(self.desk, request)
        with patch.object(collector, "LIMIT", 0), self.assertRaisesRegex(ValueError, "缩小范围"):
            schedule_settings.save(self.desk, self.request(enabled=True, background=True, consent=True))
        self.assertFalse(self.path.exists())
        self.start.assert_not_called()

    def test_revoke_on_write_or_launch_failure_restores_permissions_and_retry(self):
        refresh_schedule.save(self.db, dict(refresh_schedule.DEFAULT, enabled=True, autoRetry=True))
        self.seed_retry()
        channels.write(self.path, dict(collector.DEFAULT, minutes=True))
        before = self.view()
        req = self.request(background=True, consent=True)
        for obj, method in ((channels, "write"), (monitor_worker, "start")):
            with (
                patch.object(obj, method, side_effect=OSError("local test")),
                self.assertRaisesRegex(ValueError, "原设置已保留"),
            ):
                schedule_settings.save(self.desk, req)
            self.assertEqual(self.view(), before)
            self.assertFalse(self.desk.active)
            self.assertEqual(self.db.execute("SELECT allow_retry FROM schedule31").fetchone()[0], 1)

    def test_preexisting_worker_can_be_paused_without_reauthorizing(self):
        channels.write(self.path, dict(collector.DEFAULT, enabled=True, ledger=True))
        self.desk.active = True
        schedule_settings.save(self.desk, self.request(enabled=False))
        self.assertFalse(self.desk.active)
        self.assertFalse(self.view()["selection"]["enabled"])
        self.assertFalse(collection_settings.configured(self.core.home))
        self.start.assert_not_called()

    def test_corrupt_preferences_dont_enable_a_replacement_task(self):
        channels.write(self.path, {"enabled": "yes"})
        self.assertIn("error", self.view())
        self.assertFalse(refresh_schedule.settings(self.db)["enabled"])
        self.start.assert_not_called()
