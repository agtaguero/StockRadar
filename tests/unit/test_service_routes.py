"""Service routing after the bridge has checked the desktop operation."""

import unittest
from threading import Event
from unittest.mock import Mock, patch

from radar.app import data_hub as service17
from radar.app import file_actions as fileops66
from radar.app import review_service as service20
from radar.app import strategy_workshop as service24
from radar.market import chart_adjustments as adjust17
from radar.market import data_center as center17
from radar.market import feed_policy as sources17
from radar.portfolio import blind_replay as replay23
from radar.portfolio import journal as diary20
from radar.portfolio import stress as stress24
from radar.strategy import rules as rules21


class ServiceRoutes(unittest.TestCase):
    def setUp(self):
        self.bridge = Mock(jobs={})
        self.bridge.core.mode = "demo"
        with patch.object(center17, "read", return_value=False), patch.object(sources17, "set_enabled"):
            self.center = service17.Hub(self.bridge, [])
        self.reviews = service20.Desk(self.bridge)
        self.workshop = service24.Workshop(self.bridge)

    def test_only_registered_operations_have_handlers(self):
        for service in (service17, service20, service24):
            self.assertEqual(service.OPERATIONS, set(service.REQUESTS))
        for table in (service17.REQUESTS, service20.REQUESTS, service24.REQUESTS, fileops66.ROUTES):
            self.assertTrue(all(callable(handler) for handler in table.values()))
            with self.assertRaises(TypeError):
                table["extra"] = object()
        self.bridge.core.mode = "live"
        for desk in (self.center, self.reviews, self.workshop):
            with self.assertRaisesRegex(ValueError, "未知"):
                desk.request("not-registered", {})
        self.assertEqual(service17.JOBS - service17.OPERATIONS, {service17.AUTO_CALENDAR})
        with self.assertRaisesRegex(ValueError, "未知"):
            self.center.request(service17.AUTO_CALENDAR, {})
        self.bridge.hub.run.assert_not_called()

    def test_forwarders_use_the_active_library(self):
        for desk, module in (
            (self.center, adjust17),
            (self.reviews, diary20),
            (self.workshop, replay23),
            (self.workshop, stress24),
            (self.workshop, rules21),
        ):
            with patch.object(module, "request") as forward:
                for op in module.OPERATIONS - {service24.SCREEN}:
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
            patch.object(rules21, "prepare", return_value=(cached, None)) as prepare,
            patch.object(rules21, "request") as regular,
        ):
            self.assertIs(self.workshop.request("screen21", {"page": 2}), cached)
            prepare.assert_called_once_with(self.bridge.core, {"page": 2})
            regular.assert_not_called()
            self.bridge.hub.run.assert_not_called()

    def test_stop_actions_only_signal_their_own_jobs(self):
        stops = (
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
