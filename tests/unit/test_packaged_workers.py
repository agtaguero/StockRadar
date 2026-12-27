"""Packaging checks must stop both independent processes before deleting a test profile."""

import io
import subprocess
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from radar.base import monitor_state
from radar.market import collection_settings
from tests.release import package_workers41 as package


class PackagedWorkers(unittest.TestCase):
    def setUp(self):
        # Only running() depends on a real OS lock. Keep the actual configuration owners.
        owners = [(flag, state) for flag, state, _ in package.WORKERS]
        self.assertEqual(owners, [("--monitor", monitor_state), ("--archive", collection_settings)])
        self.stops = {}
        self.procs = []
        self.fail_stop = None
        workers = tuple(
            (flag, state, lambda home, s=state: s.CONFIG not in self.stops) for flag, state in owners
        )
        heartbeat = {"beat": "2026-12-25 16:00:00", "codes": [], "status": "已停止"}
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(package, "WORKERS", workers))
        stack.enter_context(patch.object(package.database, "key", return_value=bytes(range(32))))
        self.home = Path(stack.enter_context(TemporaryDirectory()))
        for _, owner in owners:
            package.channels.write(self.home / owner.HEART, heartbeat)
        stack.enter_context(patch.object(package.channels, "write", side_effect=self.write))
        stack.enter_context(patch.object(package.subprocess, "Popen", side_effect=self.start))

    def start(self, command, **kwargs):
        duplicate = len(self.procs) % 2
        proc = Mock(stdin=io.BytesIO(), returncode=2 if duplicate else 0)
        proc.poll.return_value = None
        proc.wait.return_value = proc.returncode
        self.procs.append(proc)
        return proc

    def write(self, path, settings):
        if not settings["enabled"]:
            self.stops[path.name] = settings
            if path.name == self.fail_stop:
                raise OSError("stop write failed")

    def assert_stopped(self):
        self.assertEqual(
            self.stops,
            {owner.CONFIG: owner.DEFAULT for owner in (monitor_state, collection_settings)},
        )
        self.assertEqual(len(self.procs), 4)
        for proc in self.procs:
            self.assertTrue(proc.stdin.closed)
            proc.wait.assert_called_with(timeout=20)

    def test_both_configs_and_all_child_handles(self):
        package.check_workers(Path("StockRadar"), self.home, False, False)
        self.assert_stopped()

    def test_failed_stop_still_requests_other_stop_and_waits_for_children(self):
        self.fail_stop = collection_settings.CONFIG
        with self.assertRaisesRegex(OSError, "stop write failed"):
            package.check_workers(Path("StockRadar"), self.home, False, False)
        self.assert_stopped()

    def test_unresponsive_child_is_reaped(self):
        proc = Mock()
        proc.wait.side_effect = [
            subprocess.TimeoutExpired("worker", 20),
            subprocess.TimeoutExpired("worker", 10),
            -1,
        ]
        package.wait_for_exit(proc)
        proc.terminate.assert_called_once_with()
        proc.kill.assert_called_once_with()
        self.assertEqual(proc.wait.call_count, 3)
