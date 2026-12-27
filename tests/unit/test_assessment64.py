"""The user must explicitly start an offline task. Only a complete run may replace the last result."""

import tempfile
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from radar.ai import transport as transport29
from radar.app import core
from radar.app import tasks as runtime60
from radar.market import quotes as feeds
from radar.research import assessment as assessment64
from radar.research import study_inputs as history64
from tests.unit.test_comparison64 import one_day


class Audit(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        c = core.Core(folder.name)
        self.addCleanup(lambda: c.db.close())
        self.b = SimpleNamespace(
            core=c, jobs=runtime60.Jobs(), hub=SimpleNamespace(run=self.submit), send=Mock()
        )
        self.d = assessment64.Desk(self.b)
        for method in (
            patch.object(feeds, "get_text", side_effect=AssertionError("network")),
            patch.object(transport29, "chat", side_effect=AssertionError("model")),
        ):
            net = method.start()
            self.addCleanup(method.stop)
            self.addCleanup(net.assert_not_called)

    def submit(self, name, work):
        self.token = self.b.jobs[name] = Event()
        self.work = work

    def req(self, op="audit64", **kwargs):
        return self.d.request(op, kwargs)

    def launch(self, **args):
        return self.req("startAudit64", **(dict(days=90, confirm=True) | args))

    def result(self):
        return self.work(self.token, lambda k, v: self.d.receive(k, v, self.token))

    def finish(self):
        self.d.receive("done", self.result(), self.token)
        return self.req()["reports"]

    def test_ranges_include_the_signal_next_open_and_last_exit(self):
        limits = self.req()["limits"]
        self.assertEqual((limits["signals"], limits["intervals"], limits["sessions"]), (60, 20, 1200))
        self.assertEqual(
            limits["minimum"],
            {"1": 62, "3": 81, "5": 121, "10": 221, "20": 421, "30": 621, "120": 2421, "250": 5021},
        )
        for duration, days in limits["minimum"].items():
            h = int(duration)
            for n, sufficient in ((days - 1, False), (days, True)):
                buys = list(range(1, n - h))
                disjoint = buys[:: h + 1]
                self.assertEqual(len(buys) >= 60 and len(disjoint) >= 20, sufficient)
        self.assertFalse(self.b.jobs)

    def test_offline_permissions_validation_and_persisted_drilldown(self):
        self.assertFalse(self.req()["reports"])
        for x in (
            dict(confirm=1),
            dict(confirm=False),
            dict(basis="published"),
            dict(days=0),
            dict(costs={"slippageBps": True}),
            dict(costs={"commissionBps": float("nan")}),
            dict(costs={"stampBps": -1}),
        ):
            with self.assertRaises(ValueError):
                self.launch(**x)
        self.assertFalse(self.b.jobs)
        status = self.launch(costs={"commissionBps": 3.25})
        self.assertTrue(status["running"])
        with self.assertRaises(ValueError):
            self.launch()
        r = self.finish()["replay"]
        self.assertNotIn("details", r)
        self.assertEqual(r["costs"]["commissionBps"], 3.25)
        self.assertEqual(r["basis"], "demo")
        self.assertFalse(self.b.jobs)
        self.d = assessment64.Desk(self.b)
        self.assertEqual(self.req()["reports"]["replay"], r)
        args = dict(mode="replay", id=r["id"], h=1, page=0)
        data = self.req("auditPage64", **args)
        self.assertEqual(len(data["rows"]), 12)
        self.assertGreater(data["pages"], 1)
        self.assertTrue(data["rows"][-1]["orders"])
        for bad in (
            dict(id="unknown"),
            dict(h=True),
            dict(h=120),
            dict(page=999),
            dict(page=False),
            dict(mode=[]),
        ):
            with self.assertRaises(ValueError):
                self.req("auditPage64", **(args | bad))
        self.b.core.switch("live")
        self.assertNotIn("replay", self.req()["reports"])

    def test_stop_error_switch_and_storage_failure_never_replace_the_previous_result(self):
        self.launch()
        old = self.finish()
        first = self.launch()
        waiting = self.result()
        with self.assertRaises(ValueError):
            self.req("stopAudit64", id="none")
        self.req("stopAudit64", id=first["id"])
        self.assertTrue(self.token.is_set())
        self.d.receive("done", waiting, self.token)
        self.assertEqual(self.req()["reports"], old)
        self.launch()
        with self.assertRaises(ValueError):
            self.req("stopAudit64", id=first["id"])
        self.d.receive("error", "offline test", self.token)
        self.assertEqual(self.req()["reports"], old)
        self.launch()
        waiting = self.result()
        db = self.b.core.db.connection
        db.execute("PRAGMA query_only=ON")
        try:
            self.d.receive("done", waiting, self.token)
        finally:
            db.execute("PRAGMA query_only=OFF")
        self.assertEqual(self.req()["reports"], old)
        self.assertFalse(self.b.jobs)
        self.assertIn("保存", self.req()["note"])
        self.launch()
        self.b.core.switch("live")
        self.d.receive("done", waiting, self.token)
        self.assertEqual(self.req()["reports"], {})

    def test_retire_large_tapes_individually_on_success_and_during_stop(self):
        for interrupted in (False, True):
            self.launch()
            book = one_day()
            self.assertTrue(book.stocks)
            with patch.object(history64, "load", return_value=book):
                if interrupted:
                    with patch.object(assessment64.evidence64, "evaluate", side_effect=InterruptedError):
                        self.token.set()
                        self.assertIsNone(self.result())
                    self.d.receive("done", None, self.token)
                else:
                    self.finish()
            self.assertFalse(book.stocks)
            self.assertFalse(book.publications)

    def test_damaged_summary_can_be_rebuilt_with_original_scope_intact(self):
        self.launch()
        old = self.finish()["replay"]["id"]
        db = self.b.core.db.connection
        for malformed in (b"broken", assessment64._encode({"id": old}), assessment64._encode([])):
            with db:
                db.execute("UPDATE audit64 SET body=? WHERE horizon=0", (malformed,))
            status = self.req()
            self.assertFalse(status["reports"])
            self.assertIn("重新检验", status["notice"])
            with self.assertRaises(ValueError):
                self.req("auditPage64", id=old, mode="replay", h=1, page=0)
        self.launch()
        self.assertNotEqual(self.finish()["replay"]["id"], old)
        self.assertFalse(self.req()["notice"])

    def test_two_sources_never_overwrite_each_other_and_cancel_during_compute(self):
        self.b.core.switch("live")
        with patch.object(history64, "load", return_value=one_day()):
            self.launch(basis="published")
            self.finish()
        self.launch(days=10, basis="rebuild")
        reports = self.finish()
        self.assertEqual(set(reports), {"replay", "published"})
        self.assertNotIn("long", reports["replay"]["groups"])
        self.assertIn("long", reports["published"]["groups"])
        self.launch()
        self.token.set()
        self.assertIsNone(self.result())
        self.d.receive("done", None, self.token)
        self.assertEqual(self.req()["reports"], reports)
