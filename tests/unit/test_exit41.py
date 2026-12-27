"""Detached tasks cannot notify a new or destroyed view."""

import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import data_hub as service17
from radar.app import services


class Stop(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        core = SimpleNamespace(mode="demo", home=Path(folder.name))
        b = self.bridge = SimpleNamespace(core=core, send=Mock(), received=Mock(), jobs={})
        b.services = services.DesktopServices(b)
        self.jobs = b.jobs
        self.pool = b.services.thread_map
        self.go = threading.Event()
        self.addCleanup(self.go.set)

    def test_writer_selection(self):
        def simulated(daemon=True, active=True):
            return SimpleNamespace(daemon=daemon, is_alive=lambda: active)

        self.pool.update(
            backupLocal=simulated(),
            sweep=simulated(),
            calendar17=simulated(),
            rank15=simulated(),
            compact17=simulated(active=False),
            history17=simulated(),
        )
        self.assertEqual(self.bridge.services.finishing(), [self.pool["backupLocal"]])
        self.pool.update(rank15=simulated(daemon=False), compact17=simulated())
        self.assertEqual(
            self.bridge.services.finishing(),
            [self.pool[k] for k in ("backupLocal", "compact17", "rank15")],
        )

    def test_stopped_hub_request_cannot_notify_next_session(self):
        def worker(token, report):
            self.go.wait(3)
            report("progress", "stale")
            return "old"

        hub = service17.Hub.__new__(service17.Hub)
        hub.b = self.bridge
        hub.run("history17", worker)
        self.jobs["history17"].set()
        self.jobs["history17"] = threading.Event()
        self.go.set()
        self.pool["history17"].join(timeout=5)
        self.assertFalse(self.pool["history17"].is_alive())
        self.bridge.received.emit.assert_not_called()

    def test_user_cancel_still_receives_completion(self):
        def run(*a, **kw):
            self.go.wait(3)
            kw["progress"]("late")
            return {"status": "cancelled"}

        with patch("radar.app.services.quality.run", side_effect=run):
            self.bridge.services.start("quality", {})
            token = self.jobs["quality"]
            token.set()
            self.go.set()
            self.pool["quality"].join(timeout=5)
        self.bridge.received.emit.assert_called_once_with(
            ("quality", token, "finished", {"status": "cancelled"})
        )

    def test_backup_detachment_without_queued_message(self):
        def save(*a, **kw):
            self.go.wait(3)
            return Path("finished")

        with patch("radar.app.services.maintenance.create_backup", side_effect=save):
            self.bridge.services.start("backupLocal", {})
            self.jobs["backupLocal"].set()
            self.jobs.clear()
            self.go.set()
            self.pool["backupLocal"].join(timeout=5)
        self.assertFalse(self.pool["backupLocal"].is_alive())
        self.bridge.received.emit.assert_not_called()
