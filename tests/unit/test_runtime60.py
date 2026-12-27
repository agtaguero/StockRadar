"""Lifecycle and job identity on temporary profiles, without a shell tray or network."""

import json
import tempfile
import unittest
from datetime import timedelta
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.ai import historical_trials as experiment55
from radar.ai import model_comparison as contest56
from radar.ai import session_controller as cloud50
from radar.ai import training_desk as study59
from radar.app import core, workspace_jobs
from radar.app import exchange as exchange60
from radar.app import market_desk as work50
from radar.app import merge as merge60
from radar.app import native_dialogs as native41
from radar.app import research_desk as research52
from radar.app import tasks as runtime60
from radar.base import timing


class Registry(unittest.TestCase):
    def test_status_and_completion_are_bounded_and_do_not_capture_data(self):
        jobs = runtime60.Jobs()
        for n in range(70):
            name = "refresh" if n % 2 else "sweep"
            token = Event()
            jobs[name] = token
            token.secret = "financial-contents"
            if n % 4 == 0:
                jobs.received(name, "error")
            if n % 4 == 1:
                token.set()
            jobs.pop(name)
        recent = jobs.recent()
        self.assertEqual(len(recent), 35)
        self.assertEqual(set(v["state"] for v in recent), {"已结束", "已停止", "未完成"})
        self.assertNotIn("financial-contents", json.dumps(recent))
        self.assertFalse(jobs.items60)
        jobs.clear()
        self.assertFalse(jobs.recent())

    def test_jobs_are_opaque_and_an_old_button_never_cancels_a_new_run(self):
        jobs = runtime60.Jobs()
        t = Event()
        jobs["panorama"] = jobs["panoramaWide"] = t
        self.assertEqual(len(jobs.items60), 1)
        key = jobs.items60["panorama"]["id"]
        jobs.verify("panorama", key)
        jobs["panorama"] = Event()
        with self.assertRaises(ValueError):
            jobs.verify("panorama", key)
        jobs.pop("panoramaWide")
        self.assertEqual(jobs.recent()[0]["state"], "已替换")
        jobs.clear()
        jobs["history17"] = t
        t.set()
        with self.assertRaises(ValueError):
            jobs.verify("history17", jobs.items60["history17"]["id"])


class Control(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.c = core.Core(temp.name)
        self.addCleanup(self.c.db.close)
        self.db = self.c.db.connection
        self.cloud = SimpleNamespace(active=None, label="", attached=True, auth=None)
        self.work = SimpleNamespace(card={}, cfg={"enabled": False, "network": False}, plan={})
        self.study = SimpleNamespace(active="learn", detach=Mock())
        self.desks = {
            cloud50: self.cloud,
            work50: self.work,
            research52: self.study,
            experiment55: SimpleNamespace(paused=Event()),
            contest56: SimpleNamespace(paused=Event()),
        }
        self.b = SimpleNamespace(
            core=self.c,
            send=Mock(),
            jobs=runtime60.Jobs(),
            scan={},
            hub=Mock(),
            plus=SimpleNamespace(desks=self.desks, request=Mock()),
            snapshot=Mock(return_value={}),
            window=SimpleNamespace(continuity=SimpleNamespace(tray_available=Mock(return_value=False))),
            services=SimpleNamespace(backup_day="", has_writer=Mock(return_value=False)),
        )
        self.run60 = runtime60.Desk(self.b)
        self.b.console60 = self.run60

    def job(self, name):
        self.b.jobs[name] = Event()
        return next(r for r in self.run60.status()["active"] if r["name"] == name)

    def test_route_task_pause_only_by_current_token(self):
        for name, op in [(experiment55.JOB, "pause55"), (contest56.JOB, "pause56")]:
            row = self.job(name)
            self.assertTrue(row["canPause"])
            self.run60.request("pauseTask60", dict(row, paused=True))
            self.b.plus.request.assert_called_with(op, {"paused": True})
            self.b.jobs[name] = Event()
            with self.assertRaises(ValueError):
                self.run60.request("stopTask60", dict(row, confirm=True))
            self.assertFalse(self.b.jobs[name].is_set())
        row = self.job("research52")
        self.assertEqual(row["page"], "learn57")
        self.run60.request("stopTask60", dict(row, confirm=True))
        self.study.detach.assert_called_once()
        row = self.job("sweep")
        self.run60.request("stopTask60", dict(row, confirm=True))
        self.assertTrue(self.b.jobs["sweep"].is_set())
        self.assertIn("暂停", self.b.scan["stage"])

    def test_owners_handle_stop_without_bypassing_atomic_commit(self):
        row = self.job("backupLocal")
        self.assertFalse(row["canStop"])
        with self.assertRaises(ValueError):
            self.run60.request("stopTask60", dict(row, confirm=True))
        self.assertFalse(self.b.jobs["backupLocal"].is_set())
        for name, op in [
            (workspace_jobs.CLOSE, "stopWork50"),
            (contest56.JOB, "stop56"),
            ("habits59", "stop59"),
            ("refresh30", "stopRefresh30"),
            (experiment55.JOB, "stop55"),
        ]:
            q = self.job(name)
            self.run60.request("stopTask60", dict(q, confirm=True))
            self.assertEqual(self.b.plus.request.call_args.args[0], op)
        row = self.job("history17")
        self.run60.request("stopTask60", dict(row, confirm=True))
        self.b.hub.request.assert_called_once_with("stop17", {})

    def test_runtime_reports_capabilities_without_private_data(self):
        self.cloud.active = 1
        self.cloud.auth = SimpleNamespace(secret="not-a-real-credential")
        self.c.db.watch("600036", "重点关注", "隐私备注")
        page = self.run60.request("runtime60", {})
        self.assertFalse(page["available"])
        self.assertTrue(page["cloud"]["enabled"])
        self.assertNotIn("not-a-real", json.dumps(page))
        self.assertNotIn("隐私备注", str(page))
        self.assertNotIn("600036", str(page))
        for changes in (dict(id=1), dict(id=True, confirm=True), dict(id=2, confirm=True)):
            with self.assertRaises(ValueError):
                self.run60.request("pauseAccount60", dict(source="cloud", **changes))
        self.b.plus.request.assert_not_called()
        self.run60.request("pauseAccount60", dict(source="cloud", id=1, confirm=True))
        self.b.plus.request.assert_called_with(
            "controlCloud50", dict(id=1, action="pause", confirm=True)
        )

    def test_tray_requires_real_availability_and_preserves_other_settings(self):
        before = self.c.config.copy()
        with self.assertRaises(ValueError):
            self.run60.request("tray60", dict(tray=True))
        self.b.window.continuity.tray_available.return_value = True
        self.assertTrue(self.run60.request("tray60", dict(tray=True))["tray"])
        self.assertEqual(self.c.config, dict(before, tray=True))
        self.b.window.continuity.tray_available.return_value = False
        self.assertFalse(self.run60.request("tray60", dict(tray=False))["tray"])
        self.assertEqual(self.c.config, before)

    def test_recover_expire_and_clear_draft_in_either_library(self):
        t = timing.now()
        v = merge60.Review(self.db, "demo", exchange60.package(self.db, "demo", ["watch"]))
        self.run60.preview = v
        self.run60.poll(t)
        self.run60.request("discard60", dict(token="stale"))
        self.assertIs(self.run60.preview, v)
        v.wall -= 700
        self.run60.poll(t + timedelta(minutes=20))
        self.assertIsNone(self.run60.preview)
        self.assertTrue(self.run60.wake)
        self.b.send.assert_called_once_with(discarded60=True)
        self.run60.poll(t + timedelta(minutes=20, seconds=5))
        self.b.send.assert_called_once()
        self.b.plus.request.assert_not_called()
        with self.assertRaises(ValueError):
            self.run60.request("exchangePage60", dict(token=v.token))

    def test_detached_exercise_releases_blocker_and_ignores_last_reply(self):
        desk = study59.Desk(self.b)
        desk.active = "preparing59"
        self.b.jobs[desk.active] = token = Event()
        desk.token = token
        desk.owner = self.c.db
        desk.detach()
        self.assertNotIn("preparing59", self.b.jobs)
        self.assertTrue(token.is_set())
        desk.receive("preparing59", "done", {}, token)
        self.b.send.assert_not_called()

    def test_no_native_commit_before_second_quiescence_check(self):
        data = exchange60.package(self.db, "demo", ["watch"])
        self.c.db.watch("600036", "黑名单")
        draft = self.run60.preview = merge60.Review(self.db, "demo", data)
        for v in draft.entries:
            if v["state"] == "conflict":
                draft.change("toggle", dict(number=v["number"], checked=True))

        def conflict(*args):
            self.b.jobs["backupLocal"] = Event()

        with (
            patch.object(native41, "confirm", side_effect=conflict),
            patch.object(native41, "progress") as task,
        ):
            with self.assertRaisesRegex(ValueError, "等待"):
                native41._action(
                    self.b,
                    "applySync60",
                    dict(token=draft.token, confirm=True, selected=len(draft.selected)),
                )
            task.assert_not_called()
