"""Verify every worker destination against the pre-refactor desktop contract."""

import unittest
from operator import attrgetter
from threading import Event
from unittest.mock import Mock, patch

from radar.ai import providers as model29
from radar.app import dispatch as service27
from radar.app import job_results, web_bridge
from radar.app import routes as routes66
from radar.app import tasks as runtime60

# Targets were captured from the signed 6.6.2 build. Exercise a real delivery for
# every name, not merely the presence of a key in the new dispatch table.
TARGETS = {
    "audit64.receive": "audit64".split(),
    "plus.receive": (
        "assetQuote25 boardCycle50 buildResearch29 cache50 calendar31 checkPool50 close50"
        " cloudCall50 cloudFlow50 cloudInfo50 cloudList50 cloudMarket50 cloudSeries50 cloudTick50"
        " contestPreview56 contestRun56 cycle27 demo47 detail50 eventSearch29 expand50 fetchFunds28"
        " financeFetch28 generateAI29 habits59 historyPreview55 historyRun55 joint30 learn47"
        " maintain25 measure36 modelTest29 notices38 outcomes44 paperModelTest50 planCheck662"
        " planLogin662 planLogout662 planModels662 practice50 preparing59 profileFlow50 quotes47"
        " refresh30 replay32 reports50 research52 researchTask662 run39 screen26 studyBars50"
        " tester26 timeline50 track50 trialCloud50 tryChannel34 viewport50 wide50"
    ).split(),
    "workshop.receive_screen": "screen21".split(),
    "workshop.receive": "study22".split(),
    "desk20.receive": "local20 validation20".split(),
    "minutes.receive": "minutes18".split(),
    "hub.receive": ("calendar17 calendarAuto compact17 diagnose17 history17 syncAdjust17").split(),
    "services.lab.receive": "backtest16".split(),
    "services.multi.receive": "auction15 rank15 study15".split(),
    "services.receive": "backupLocal crosscheck flows panorama quality".split(),
    "sweep_event": "sweep".split(),
    "Bridge.receive": "detail market refresh scan tick".split(),
}
NAMED = {"plus.receive", "desk20.receive", "hub.receive", "services.receive"}


class Routing(unittest.TestCase):
    def test_registered_jobs_and_argument_order(self):
        self.assertEqual(set(job_results.RECEIVERS), set().union(*TARGETS.values()))
        self.assertEqual(set(service27.JOBS), set(TARGETS["plus.receive"]))
        for path, names in TARGETS.items():
            for name in names:
                with self.subTest(name=name):
                    token = Event()
                    bridge = Mock(jobs={name: token})
                    bridge.core.mode = "live"
                    web_bridge.Bridge.receive(bridge, (name, token, "progress", "data"))
                    if path == "Bridge.receive":
                        bridge.send.assert_called_once_with(progress="data")
                    elif path == "services.multi.receive":
                        bridge.services.multi.receive.assert_called_once_with(name, "progress", "data")
                    elif path == "sweep_event":
                        bridge.sweep_event.assert_called_once_with("progress", "data")
                    else:
                        prefix = (name,) if path in NAMED else ()
                        attrgetter(path)(bridge).assert_called_once_with(
                            *prefix, "progress", "data", token
                        )
                    self.assertIs(bridge.jobs[name], token)
                    self.assertFalse(token.is_set())

    def test_replaced_profiles_and_late_results(self):
        bridge = Mock(jobs={})
        for name in ("cloudCall50", "history17", "audit64", "sweep", "refresh"):
            dropped = Event()
            bridge.jobs[name] = Event()
            web_bridge.Bridge.receive(bridge, (name, dropped, "done", 1))
            self.assertFalse(bridge.mock_calls)
        bridge.jobs.clear()
        web_bridge.Bridge.receive(bridge, ("audit64", None, "done", None))
        self.assertFalse(bridge.mock_calls)
        token = bridge.jobs["cloudCall50"] = Event()
        previous = bridge.plus
        bridge.plus = Mock()
        web_bridge.Bridge.receive(bridge, ("cloudCall50", token, "done", 2))
        previous.receive.assert_not_called()
        bridge.plus.receive.assert_called_once_with("cloudCall50", "done", 2, token)

    def test_daily_callback_and_error_cleanup(self):
        t = Event()
        b = Mock(jobs={"panorama": t, "panoramaWide": t})
        b.services.receive.side_effect = ValueError("synthetic")
        with patch.object(job_results.traceback, "print_exc"):
            web_bridge.Bridge.receive(b, ("panorama", t, "done", 1))
        self.assertEqual(b.jobs, {})
        self.assertTrue(t.is_set())
        b.services.record_error.assert_called_once()
        b.send.assert_called_once()
        self.assertIn("synthetic", b.send.call_args.kwargs["message"])

    def test_exception_after_receiver_removes_or_restarts_a_job(self):
        for name, receiver, event in (
            ("close50", "plus.receive", "done"),
            ("panorama", "services.receive", "finished"),
            ("sweep", "sweep_event", "finish"),
            ("refresh", "opening.receive", "preview"),
        ):
            for restart in (False, True):
                with self.subTest(name=name, restart=restart):
                    self._failed_receiver(name, receiver, event, restart)

    def _failed_receiver(self, name, receiver, event, restart):
        jobs = runtime60.Jobs()
        failed = jobs[name] = Event()
        replacement = Event()
        if name == "panorama":
            jobs["panoramaWide"] = failed
        bridge = Mock(jobs=jobs, scan={"status": "running"})
        bridge.core.scan_busy = True

        def fail(*args):
            del jobs[name]
            if restart:
                jobs[name] = replacement
                if name == "panorama":
                    jobs["panoramaWide"] = replacement
            raise RuntimeError("failed after removal")

        attrgetter(receiver)(bridge).side_effect = fail
        with patch.object(job_results.traceback, "print_exc"):
            web_bridge.Bridge.receive(bridge, (name, failed, event, None))
        self.assertTrue(failed.is_set())
        bridge.services.record_error.assert_called_once()
        message = bridge.send.call_args.kwargs
        self.assertIn("failed after removal", message["message"])
        self.assertEqual(message["jobs"], list(jobs))
        if restart:
            self.assertIs(jobs[name], replacement)
            self.assertFalse(replacement.is_set())
            self.assertIn(name, jobs.items60)
            self.assertNotIn("progress", message)
            if name == "panorama":
                self.assertIs(jobs["panoramaWide"], replacement)
        else:
            self.assertEqual(jobs, {})
            self.assertEqual(message["progress"], "")
        if name == "sweep":
            self.assertEqual(bridge.core.scan_busy, restart)
            self.assertEqual(bridge.scan["status"], "running" if restart else "error")
        if name == "refresh":
            self.assertEqual(bridge.close_schedule.finish.call_count, 0 if restart else 1)

    def test_regular_panorama_restart_releases_the_failed_wide_run(self):
        failed, replacement = Event(), Event()
        jobs = {"panorama": failed, "panoramaWide": failed}
        bridge = Mock(jobs=jobs)

        def replace(*args):
            jobs["panorama"] = replacement
            raise ValueError("replaced")

        bridge.services.receive.side_effect = replace
        with patch.object(job_results.traceback, "print_exc"):
            web_bridge.Bridge.receive(bridge, ("panorama", failed, "finished", {}))
        self.assertEqual(jobs, {"panorama": replacement})

    def test_immutable_table_and_duplicate_owners(self):
        with self.assertRaisesRegex(ValueError, "重复登记"):
            routes66.owners(({"refresh"}, object()), ({"refresh"}, object()))
        for mapping in (service27.REQUESTS, service27.RESULTS, job_results.RECEIVERS):
            with self.assertRaises(TypeError):
                mapping["new"] = object()

    def test_each_active_desk_owns_its_declared_requests_and_replies(self):
        for module in service27.DESKS:
            for name in module.OPERATIONS:
                self.assertIs(service27.REQUESTS[name], module)
            for name in module.JOBS:
                self.assertIs(service27.RESULTS[name], module)
        hub = Mock()
        live, previous = Mock(), Mock()
        hub.desks = {model29: previous}
        hub.desks[model29] = live
        service27.Desk.request(hub, "saveModel29", {})
        previous.request.assert_not_called()
        live.request.assert_called_once_with("saveModel29", {})
