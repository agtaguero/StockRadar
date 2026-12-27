"""Bridge lifecycle, database ownership and end-to-end checks for V2.1 to V2.4."""

import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

from radar.app import strategy_workshop as service24
from radar.app.core import Core
from radar.backtest import event_study as study22


class Workshop(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        c = self.c = Core(self.root / "data")
        self.addCleanup(lambda: c.db.close())
        self.b = SimpleNamespace(
            core=c,
            jobs={},
            send=Mock(),
            services=SimpleNamespace(scanner_active=lambda: False, record_error=Mock()),
            hub=Mock(),
        )
        self.workshop = service24.Workshop(self.b)
        self.ask = self.workshop.request
        self.config = self.ask("study22", {})["defaults"]
        self.db = c.db.connection
        self.wide = dict(
            rule=self.config["rule"],
            filter="all",
            pool="custom",
            codes=[f"{i:06}" for i in range(1, 301)],
        )

    def begin(self, key, x):
        self.ask(key, x)
        name, work = self.b.hub.run.call_args.args
        token = self.b.jobs[name] = Event()
        return work, token

    def test_study_cancel_or_error_never_saves(self):
        for other in ("history17", "validation20", "backtest16", "refresh"):
            self.b.jobs = {other: Event()}
            with self.assertRaises(ValueError):
                self.ask("runStudy22", self.config)
        self.b.jobs.clear()
        for cancel in (True, False):
            _, token = self.begin("runStudy22", self.config)
            self.workshop.receive("progress", "工作中", token)
            self.assertTrue(self.ask("study22", {})["busy"])
            self.assertEqual(self.workshop.progress, "工作中")
            if cancel:
                self.ask("stopStudy22", {})
                self.assertTrue(token.is_set())
            self.workshop.receive("error", "错误", token)
            self.assertEqual(self.b.jobs, {})
            self.assertEqual(self.ask("study22", {})["runs"], [])
        self.b.services.record_error.assert_called_once_with("错误")

    def test_replaced_task_and_partial_result(self):
        work, active = self.begin("runStudy22", self.config)
        data = work(active, Mock())
        self.workshop.receive("done", data, Event())
        self.assertTrue(self.ask("study22", {})["busy"])
        self.assertFalse(study22.recent(self.db))
        self.workshop.receive("done", dict(data, rows=data["rows"][:-1]), active)
        self.assertIn("studyError22", self.b.send.call_args.kwargs)
        self.assertFalse(study22.recent(self.db))

    def test_frozen_report_export_and_mode_separation(self):
        work, token = self.begin("runStudy22", self.config)
        self.workshop.receive("done", work(token, Mock()), token)
        key = self.b.send.call_args.kwargs["studyId22"]
        report = self.ask("reportStudy22", dict(id=key))
        self.assertEqual(report["info"]["signalCount"], 78)
        self.workshop.export(dict(id=key), self.root / "output.csv")
        self.assertGreater((self.root / "output.csv").stat().st_size, 100)
        for blocked in (self.c.home / "data.csv", self.root / "out.db"):
            with self.assertRaises(ValueError):
                self.workshop.export(dict(id=key), blocked)
        self.ask("saveRule21", dict(rule=dict(self.config["rule"], name="隔离测试")))
        game = self.ask("replayStart", dict(code="600519", days=5))
        self.c.switch("live")
        self.assertFalse(self.ask("rules21", {})["rules"])
        self.assertFalse(self.ask("study22", {})["runs"])
        self.assertFalse(self.ask("replayHome", {})["history"])
        self.assertFalse(self.ask("stress24", {})["positions"])
        self.c.switch("demo")
        self.assertEqual(self.ask("replayGet", dict(id=game["id"])), game)
        self.assertEqual(self.ask("reportStudy22", dict(id=key)), report)

    def test_screen_background_and_pagination(self):
        work, token = self.begin("screen21", self.wide)
        self.workshop.receive_screen("progress", "正在筛选", token)
        self.assertEqual(self.b.send.call_args.kwargs["screenProgress21"], "正在筛选")
        self.workshop.receive_screen("done", [], Event())
        self.assertTrue(self.b.jobs)
        with self.assertRaises(ValueError):
            self.ask("screen21", self.wide)
        self.workshop.receive_screen("done", work(token, Mock()), token)
        self.assertNotIn("error", self.b.send.call_args.kwargs["screenResult21"])
        self.assertEqual(self.ask("screen21", dict(self.wide, page=2))["page"], 2)
        self.b.hub.run.assert_called_once()

    def test_cancel_and_stale_screen_do_not_publish_results(self):
        for cancelled in (True, False):
            work, token = self.begin("screen21", self.wide)
            data = work(token, Mock())
            if cancelled:
                token.set()
            else:
                self.c.db.watch("000001", "黑名单")
            self.workshop.receive_screen("done", data, token)
            self.assertIn("error", self.b.send.call_args.kwargs["screenResult21"])
            self.assertFalse(self.b.jobs)
