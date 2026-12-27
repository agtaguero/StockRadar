"""Service routing after the bridge has checked the desktop operation."""

import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock, call, patch

from radar.app import (
    backtest_service,
    data_hub,
    file_actions,
    review_service,
    services,
    strategy_workshop,
)
from radar.backtest import daily_account
from radar.base.symbols import INDICES
from radar.market import (
    chart_adjustments,
    data_center,
    feed_health,
    feed_policy,
    maintenance,
    overview,
    sector_rotation,
)
from radar.portfolio import blind_replay, journal, stress
from radar.strategy import rules
from radar.workers import collector, monitor_worker


class ServiceRoutes(unittest.TestCase):
    def setUp(self):
        self.bridge = Mock(jobs={})
        self.bridge.core.mode = "demo"
        self.bridge.core.home = Path("library")
        self.tools = services.DesktopServices(self.bridge)
        with (
            patch.object(self.bridge.core.db, "read", return_value=False) as read,
            patch.object(feed_policy, "set_enabled"),
        ):
            self.center = data_hub.Hub(self.bridge, [])
            read.assert_called_once_with(data_center.read, "auto17", False)
        self.reviews = review_service.Desk(self.bridge)
        self.workshop = strategy_workshop.Workshop(self.bridge)

    def test_only_registered_operations_have_handlers(self):
        desks = (data_hub, review_service, strategy_workshop, backtest_service, services)
        for service in desks:
            self.assertEqual(service.OPERATIONS, set(service.REQUESTS))
        self.assertEqual(services.EXTRA_JOBS, set(services.JOB_PREPARERS))
        tables = [desk.REQUESTS for desk in desks]
        for table in [*tables, file_actions.ROUTES, services.JOB_PREPARERS]:
            self.assertTrue(all(callable(handler) for handler in table.values()))
            with self.assertRaises(TypeError):
                table["extra"] = object()
        self.bridge.core.mode = "live"
        for desk in (self.center, self.reviews, self.workshop, self.tools, self.tools.lab):
            with self.assertRaisesRegex(ValueError, "未知"):
                desk.request("not-registered", {})
        self.assertEqual(data_hub.JOBS - data_hub.OPERATIONS, {data_hub.AUTO_CALENDAR})
        with self.assertRaisesRegex(ValueError, "未知"):
            self.center.request(data_hub.AUTO_CALENDAR, {})
        self.bridge.hub.run.assert_not_called()

    def test_forwarders_use_the_active_library(self):
        for desk, module in (
            (self.center, chart_adjustments),
            (self.reviews, journal),
            (self.workshop, blind_replay),
            (self.workshop, stress),
            (self.workshop, rules),
        ):
            with patch.object(module, "request") as forward:
                for op in module.OPERATIONS - {strategy_workshop.SCREEN}:
                    with self.subTest(op=op):
                        for mode in ("demo", "live"):
                            current = self.bridge.core = Mock(mode=mode)
                            payload = {"id": 3}
                            self.assertIs(desk.request(op, payload), forward.return_value)
                            forward.assert_called_once_with(current, op, payload)
                            forward.reset_mock()

    def test_demo_cannot_start_online_actions(self):
        for op in (
            "history17",
            "diagnose17",
            "calendar17",
            "syncAdjust17",
            "toggle17",
            "previewCalendar66",
            "confirmCalendar66",
        ):
            with self.subTest(op=op), self.assertRaisesRegex(ValueError, "请先切换到联网行情"):
                self.center.request(op, {})
        self.assertEqual(self.bridge.jobs, {})
        self.assertIsNone(self.center.calendar_preview)

    def test_cached_screen_uses_screen_preparation_without_a_job(self):
        cached = {"page": 2}
        with (
            patch.object(rules, "prepare", return_value=(cached, None)) as prepare,
            patch.object(rules, "request") as regular,
        ):
            self.assertIs(self.workshop.request("screen21", {"page": 2}), cached)
            prepare.assert_called_once_with(self.bridge.core, {"page": 2})
            regular.assert_not_called()
            self.bridge.hub.run.assert_not_called()

    def test_stop_actions_only_signal_their_own_jobs(self):
        stops = (
            (self.tools.lab, "cancel16", "backtest16"),
            (self.center, "stop17", "history17"),
            (self.reviews, "stopValidation20", "validation20"),
            (self.reviews, "stopLocal20", "local20"),
            (self.workshop, "stopStudy22", "study22"),
        )
        names = [name for _, _, name in stops] + ["screen21", "backupLocal"]
        for desk, op, target in stops:
            with self.subTest(op=op):
                jobs = self.bridge.jobs = {name: Event() for name in names}
                self.assertEqual(desk.request(op, {}), {"jobs": names})
                self.assertEqual([name for name, token in jobs.items() if token.is_set()], [target])

    def test_paper_account_tracks_current_library_and_blocks_only_writes(self):
        payload = {"account": 4}
        with patch.object(daily_account, "request") as forward:
            for mode in ("demo", "live"):
                current = self.bridge.core = Mock(mode=mode)
                for busy in (None, "quality", "sweep"):
                    self.bridge.jobs = {busy: Event()} if busy else {}
                    for op in backtest_service.PAPER:
                        with self.subTest(mode=mode, busy=busy, op=op):
                            forward.reset_mock()
                            if busy and op != "paper16":
                                with self.assertRaisesRegex(ValueError, "收盘扫描或数据修复"):
                                    self.tools.lab.request(op, payload)
                                forward.assert_not_called()
                            else:
                                self.assertIs(self.tools.lab.request(op, payload), forward.return_value)
                                forward.assert_called_once_with(current.db.connection, mode, op, payload)

    def test_tool_alias_foreign_jobs_and_unknown_names_never_start(self):
        with patch("threading.Thread") as thread:
            for name in ("panoramaWide", "backtest16", "unknown"):
                with self.subTest(name=name):
                    with self.assertRaisesRegex(ValueError, "未知"):
                        self.tools.request(name, {})
                    with self.assertRaisesRegex(ValueError, "未知"):
                        self.tools.start(name, {})
            for name in ("crosscheck", "flows"):
                with self.assertRaisesRegex(ValueError, "请切换到联网行情"):
                    self.tools.request(name, {})
            thread.assert_not_called()
        self.assertEqual(self.bridge.jobs, {})
        self.assertEqual(self.tools.thread_map, {})
        self.bridge.send.assert_not_called()

    def test_busy_analysis_and_data_writers_do_not_create_another_job(self):
        self.bridge.core.q = {}
        for operation, payload, running, reason in (
            ("quality", {}, "tick", "行情更新"),
            ("panorama", {"wide": True}, "sweep", "获取沪深快照"),
            ("panorama", {}, "flows", "当前分析"),
            ("quality", {}, "quality", "相同任务"),
        ):
            with self.subTest(operation=operation, running=running), patch("threading.Thread") as thread:
                token = Event()
                self.bridge.jobs = {running: token}
                with self.assertRaisesRegex(ValueError, reason):
                    self.tools.request(operation, payload)
                self.assertEqual(self.bridge.jobs, {running: token})
                thread.assert_not_called()
        self.bridge.send.assert_not_called()

    def test_login_start_requires_an_explicit_boolean(self):
        with (
            patch.object(maintenance, "set_autostart") as apply,
            patch.object(self.tools, "context") as context,
        ):
            for value in (None, 1, "on"):
                with self.assertRaisesRegex(ValueError, "请选择"):
                    self.tools.request("startLogin", {"enabled": value})
            apply.assert_not_called()
            self.assertIs(self.tools.request("startLogin", {"enabled": False}), context.return_value)
            apply.assert_called_once_with(False, home=self.bridge.core.home)

    def test_cancel_tool_protects_backups_and_other_services(self):
        names = ["quality", "panoramaWide", "backtest16", "backupLocal"]
        jobs = self.bridge.jobs = {name: Event() for name in names}
        for name in names:
            self.assertEqual(self.tools.request("cancelTool", {"name": name}), {"jobs": names})
        self.assertEqual([key for key, token in jobs.items() if token.is_set()], ["quality"])

    def test_restore_checks_active_library_writers_and_live_workers_before_close(self):
        b = self.bridge
        payload = {"mode": "live", "name": "test"}
        with self.assertRaisesRegex(ValueError, "已改变"):
            self.tools.request("restoreBackup", payload)
        b.core.mode = "live"
        with (
            patch.object(collector, "running", return_value=True),
            patch.object(monitor_worker, "running", return_value=True) as monitor,
        ):
            with self.assertRaisesRegex(ValueError, "请暂停重点监测"):
                self.tools.request("restoreBackup", payload)
            monitor.assert_not_called()
        self.tools.thread_map["backupLocal"] = Mock()
        with (
            patch.object(collector, "running", return_value=False),
            patch.object(monitor_worker, "running", return_value=False),
        ):
            with self.assertRaisesRegex(ValueError, "请等待后台任务"):
                self.tools.request("restoreBackup", payload)
        b.timer.stop.assert_not_called()
        b.core.db.close.assert_not_called()

    def test_restore_reopens_and_restarts_schedule_even_on_failure(self):
        b = self.bridge
        payload = {"mode": "demo", "name": "test"}
        expected = [
            call.timer.stop(),
            call.core.db.close(),
            call.restore(b.core.home, "demo", "test", prepare=b.core.prepare_restore),
            call.core.switch("demo"),
            call.reset_schedule(),
            call.timer.start(5000),
        ]
        with patch.object(maintenance, "restore_backup", b.restore):
            b.restore.side_effect = OSError("restore failed")
            with self.assertRaisesRegex(OSError, "restore failed"):
                self.tools.request("restoreBackup", payload)
            self.assertEqual(b.mock_calls, expected)
            b.reset_mock()
            b.restore.side_effect = None
            self.assertIs(self.tools.request("restoreBackup", payload), b.snapshot.return_value)
            self.assertEqual(b.mock_calls, [*expected, call.snapshot()])

    def queue_tool(self, name, payload, *aliases):
        # Run the captured target later so reads on either side of start are observable.
        expected = {"jobs": [name, *aliases]}
        with patch("threading.Thread") as thread:
            self.assertEqual(self.tools.request(name, payload), expected)
            self.bridge.send.assert_called_once_with(**expected)
            thread.return_value.start.assert_called_once_with()
            self.assertIs(self.tools.thread_map[name], thread.return_value)
            return thread.call_args.kwargs["target"]

    def test_crosscheck_reads_active_codes_before_starting_the_worker(self):
        core = self.bridge.core
        core.mode = "live"
        core.q = {"held": {}, "seen": {}}
        core.db.snapshot.return_value = {"positions": [{"code": "held"}], "watch": [], "rules": []}
        core.lifecycle.subscriptions.return_value = [
            {"code": "on", "enabled": True},
            {"code": "off", "enabled": False},
        ]
        with patch.object(feed_health, "crosscheck", return_value={"ok": True}) as fetch:
            run = self.queue_tool("crosscheck", {})
            core.db.snapshot.assert_called_once_with()
            core.lifecycle.subscriptions.assert_called_once_with()
            fetch.assert_not_called()
            core.q.clear()
            run()
            fetch.assert_called_once_with([*INDICES, "held", "on", "seen"])
        self.bridge.received.emit.assert_called_once_with(
            ("crosscheck", self.bridge.jobs["crosscheck"], "finished", {"ok": True})
        )

    def test_panorama_alias_shares_token_and_drops_late_results(self):
        b = self.bridge
        b.core.q = {"a": {"code": "a"}}
        with patch.object(overview, "analyze") as analyze:
            run = self.queue_tool("panorama", {"wide": True}, "panoramaWide")
            token = b.jobs["panorama"]
            self.assertIs(b.jobs["panoramaWide"], token)
            analyze.assert_not_called()
            b.core.q.clear()
            b.jobs["panorama"] = Event()
            run()
            self.assertEqual(
                analyze.call_args.args[:4],
                (b.core.home / "demo.sqlite3", [{"code": "a"}], "demo", token),
            )
            self.assertTrue(analyze.call_args.kwargs["wide"])
        b.received.emit.assert_not_called()

    def test_flows_use_the_snapshot_taken_at_launch(self):
        self.bridge.core.mode = "live"
        day = self.tools.last_panorama_day = "2025-01-02"
        sample = self.tools.last_quotes = [{"code": "600000", "name": "test"}]
        with (
            patch.object(sector_rotation, "fetch_flows", return_value={}) as fetch,
            patch.object(overview, "compute", return_value=(None, ["sector"])) as compute,
        ):
            run = self.queue_tool("flows", {})
            fetch.assert_not_called()
            self.tools.last_panorama_day = ""
            self.tools.last_quotes = []
            run()
            fetch.assert_called_once_with(day, ["600000"])
            self.assertIs(compute.call_args.args[1], sample)
        self.bridge.received.emit.assert_called_once_with(
            ("flows", self.bridge.jobs["flows"], "finished", {"market": {}, "sector": ["sector"]})
        )
