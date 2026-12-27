import tempfile
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from radar.app import intraday_monitor
from radar.app.core import Core


class Service(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.core = Core(tmp.name)
        self.addCleanup(lambda: self.core.db.close())
        self.b = Mock(core=self.core, jobs={})
        self.m = intraday_monitor.Monitor(self.b)

    def test_settings_and_limits(self):
        m = self.m
        with self.assertRaises(ValueError):
            m.request(
                "settingsMinute18", dict(settings=dict(pool="custom", codes=[], auto=True, notify=False))
            )
        m.request(
            "settingsMinute18", dict(settings=dict(pool="local", codes=[], auto=True, notify=False))
        )
        self.assertEqual(len(intraday_monitor.select(self.core, m.settings, "")), 20)
        self.assertTrue(intraday_monitor.Monitor(self.b).settings["auto"])
        self.core.switch("live")
        self.assertFalse(intraday_monitor.Monitor(self.b).settings["auto"])

    def test_demo_cannot_notify_and_cached_cannot_trigger(self):
        c = "600519"
        self.m.request(
            "refreshMinute18",
            dict(code=c, settings=dict(pool="custom", codes=[c], auto=False, notify=True)),
        )
        token = Mock()
        token.wait.return_value = token.is_set.return_value = False
        result = self.b.hub.run.call_args.args[1](token, Mock())
        self.m.receive("done", result, token)
        self.b.notify.assert_not_called()
        data = self.m.request("minute18", dict(code=c, period=5))
        self.assertEqual(data["stocks"][0]["code"], c)
        self.assertTrue(data["rows"])
        self.m.receive("done", ([], ["受限"]), token)
        self.assertIn(c, self.m.cached)
        self.assertTrue(self.m.view()["errors"])
        self.assertTrue(all(not e["eligible"] for e in self.m.view()["events"]))

    def test_alert_cooldown_and_mode(self):
        c = "600519"
        e = dict(
            code=c,
            name="样本",
            kind="speed1",
            eligible=True,
            time="2026-12-11 10:31:00",
            price=10,
            label="加速",
            detail="1 分钟",
        )
        self.assertFalse(intraday_monitor.notices(self.core, [e]))
        self.core.switch("live")
        self.core.q[c] = dict(code=c)
        with (
            patch("radar.market.alert_records.append", side_effect=OSError("alert failed")),
            self.assertRaisesRegex(OSError, "alert failed"),
        ):
            intraday_monitor.notices(self.core, [e])
        self.assertIsNone(self.core.db.one("SELECT 1 FROM minute18_notices"))
        self.assertEqual(len(intraday_monitor.notices(self.core, [e, e])), 1)
        self.assertFalse(intraday_monitor.notices(self.core, [dict(e, time="2026-12-11 10:35:00")]))
        self.assertTrue(intraday_monitor.notices(self.core, [dict(e, time="2026-12-11 10:36:00")]))
        self.assertFalse(intraday_monitor.notices(self.core, [dict(e, eligible=False, kind="limit")]))
        self.assertEqual(len(self.core.db.snapshot()["alerts"]), 2)

    def test_poll_and_stop(self):
        self.m.settings = dict(intraday_monitor.DEFAULTS, auto=True)
        self.m.poll(datetime(2026, 12, 12, 10))
        self.b.hub.run.assert_not_called()
        self.m.poll(datetime(2026, 12, 11, 10))
        self.m.poll(datetime(2026, 12, 11, 10, 0, 5))
        self.b.hub.run.assert_called_once()
        self.b.jobs[intraday_monitor.JOB] = token = Mock()
        self.m.request("stopMinute18", {})
        token.set.assert_called_once()
        self.m.receive("done", ([], []), token)
        self.assertTrue(self.b.send.call_args.kwargs["minuteReady"])
        self.assertFalse(self.b.jobs)
