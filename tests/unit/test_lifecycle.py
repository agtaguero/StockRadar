import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from radar.market import demo
from radar.market.store import Store
from radar.strategy import classic as strategy
from radar.strategy.signal_lifecycle import Lifecycle

CODE = "600276"
SHORT = "短线"
SWING = "波段"


def quote(seconds=0, **changes):
    stamp = datetime(2025, 12, 15, 10) + timedelta(seconds=seconds)
    return {"code": CODE, "name": "示例", "price": 10, "time": str(stamp), "volume": 200, **changes}


def signal(status, style=SHORT, stop=9):
    return dict(style=style, status=status, stop=stop, reasons=["测试依据"])


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "test.sqlite")
        self.open_db()

    def open_db(self):
        self.db = Store(self.path)
        self.addCleanup(self.db.close)
        self.monitor = Lifecycle(self.db.connection)

    def state(self):
        return self.monitor.subscriptions()[0]

    def observe(self, sec, status, price=10, stop=9):
        return self.monitor.observe(quote(sec, price=price), [signal(status, stop=stop)])

    def test_real_strategy_isolated_by_style_and_preserves_evidence(self):
        tick = next(q for q in demo.quotes() if q["code"] == CODE)
        bars = demo.history(CODE)
        earlier = dict(tick, volume=tick["volume"] // 2, time="2025-12-17 14:38:00")
        self.monitor.subscribe(CODE, SHORT)
        self.monitor.subscribe(CODE, SWING)
        self.monitor.subscribe("000001", SHORT)
        self.assertFalse(self.monitor.observe(earlier, strategy.analyze(earlier, bars)))
        signals = strategy.analyze(tick, bars)
        (alert,) = self.monitor.observe(tick, signals, final=True)
        self.assertEqual([alert], self.db.snapshot()["alerts"])
        self.assertIn("恒瑞医药 · 短线等待确认 → 条件满足", alert["message"])
        signals[0]["reasons"].clear()
        data = self.monitor.evidence([alert["id"]])[alert["id"]]
        self.assertEqual(data["signal"], strategy.analyze(tick, bars)[0])
        self.assertEqual(data["price"], tick["price"])
        self.assertEqual(data["volume"], tick["volume"])
        self.assertEqual(data["style"], SHORT)
        self.assertTrue(data["final"])
        short, swing, other = self.monitor.subscriptions()
        self.assertEqual(short["stop"], data["signal"]["stop"])
        self.assertEqual(swing["status"], "等待确认")
        self.assertEqual(other["status"], "等待数据")

    def test_original_stop_survives_repeats_restart_and_fluctuation(self):
        key = self.monitor.subscribe(CODE, SHORT)
        self.assertFalse(self.observe(0, "等待确认"))
        self.assertEqual(len(self.observe(1, "条件满足")), 1)
        self.assertFalse(self.observe(2, "条件满足", stop=9.9))
        self.db.close()
        self.open_db()
        self.assertEqual(key, self.monitor.subscribe(CODE, SHORT))
        self.monitor.toggle(key, True)
        self.assertFalse(self.observe(1, "风险升高"))
        self.assertFalse(self.observe(2, "风险升高"))
        self.assertFalse(self.observe(3, "等待确认", price=9))
        self.assertFalse(self.observe(4, "条件满足", stop=8))
        self.assertEqual(self.state()["stop"], 9)
        (alert,) = self.observe(5, "持续观察", price=8.99, stop=8)
        self.assertIn("原条件失效", alert["message"])
        details = self.monitor.evidence([alert["id"]])[alert["id"]]
        self.assertEqual(details["confirmedAt"], quote(1)["time"])
        self.assertEqual(details["stop"], 9)
        self.assertEqual(details["signal"]["stop"], 8)
        self.assertFalse(details["final"])
        self.assertIsNone(self.state()["stop"])
        self.assertFalse(self.observe(6, "持续观察", price=8.98))
        self.assertFalse(self.observe(7, "等待确认"))
        self.assertEqual(len(self.observe(8, "条件满足", stop=9.5)), 1)
        self.assertEqual(self.state()["stop"], 9.5)

    def test_silent_initial_confirmation_and_risk_event_once(self):
        self.monitor.subscribe(CODE, SHORT)
        self.assertFalse(self.observe(0, "条件满足"))
        (alert,) = self.observe(1, "风险升高")
        self.assertIn("风险升高", alert["message"])
        self.assertEqual(self.state()["status"], "原条件失效")
        self.assertFalse(self.observe(2, "风险升高"))
        self.assertFalse(self.observe(3, "条件满足"))
        self.assertFalse(self.observe(4, "风险升高"))

    def test_close_only_requires_distinct_valid_closes(self):
        self.monitor.subscribe(CODE, SHORT, close_only=True)
        self.assertFalse(self.observe(0, "等待确认"))
        self.assertEqual(self.state()["status"], "等待数据")
        close = 5 * 3600
        self.assertFalse(self.monitor.observe(quote(close), [signal("等待确认")], final=True))
        for sec, final in ((close + 1, True), (86400, False)):
            self.assertFalse(self.monitor.observe(quote(sec), [signal("条件满足")], final=final))
        self.assertEqual(self.state()["time"], quote(close)["time"])
        next_close = quote(86400 + close)
        self.assertFalse(self.monitor.observe(next_close, [], final=True))
        alerts = self.monitor.observe(next_close, [signal("条件满足")], final=True)
        self.assertEqual(len(alerts), 1)
        self.assertFalse(self.observe(2 * 86400, "风险升高"))
        self.assertEqual(self.state()["time"], next_close["time"])

    def test_pause_resume_change_mode_and_remove_leave_history_intact(self):
        key = self.monitor.subscribe(CODE, SHORT)
        self.observe(0, "等待确认")
        self.monitor.toggle(key, False)
        self.assertFalse(self.state()["enabled"])
        self.assertFalse(self.observe(1, "条件满足"))
        self.monitor.toggle(key, True)
        self.assertFalse(self.observe(0, "等待确认"))
        self.assertEqual(self.state()["status"], "等待数据")
        self.assertFalse(self.observe(2, "条件满足"))
        (alert,) = self.observe(3, "风险升高")
        self.assertEqual(key, self.monitor.subscribe(CODE, SHORT, True))
        self.assertTrue(self.state()["closeOnly"])
        self.assertIsNone(self.state()["time"])
        self.assertIsNone(self.state()["price"])
        self.monitor.remove(key)
        self.db.read_all()
        self.db.close()
        self.open_db()
        self.assertFalse(self.monitor.subscriptions())
        self.assertTrue(self.db.snapshot()["alerts"][0]["read"])
        self.assertEqual(list(self.monitor.evidence([alert["id"], 9999])), [alert["id"]])
        self.assertEqual(self.monitor.evidence([]), {})

    def test_invalid_input_does_not_advance(self):
        for code, style in (("ABC", SHORT), (CODE, "其他")):
            with self.assertRaises(ValueError):
                self.monitor.subscribe(code, style)
        self.monitor.subscribe(CODE, SHORT)
        self.observe(0, "等待确认")
        for changes in (dict(suspended=True), dict(volume=0), dict(price=float("nan")), dict(time="")):
            self.assertFalse(self.monitor.observe(quote(1, **changes), [signal("条件满足")]))
        for bad in (
            dict(signal("条件满足"), code="000001"),
            signal("条件满足", stop=None),
            signal("其他"),
        ):
            self.assertFalse(self.monitor.observe(quote(1), [bad]))
        self.assertEqual(len(self.observe(1, "条件满足")), 1)

    def test_alert_and_state_rollback_together(self):
        self.monitor.subscribe(CODE, SHORT)
        self.monitor.subscribe(CODE, SWING)
        self.monitor.observe(quote(), [signal("等待确认"), signal("等待确认", SWING)])
        signals = [signal("条件满足"), signal("条件满足", SWING)]
        with self.assertRaises(ValueError):
            self.monitor.observe(quote(1), [signals[0], dict(signals[1], score=float("nan"))])
        self.assertFalse(self.db.snapshot()["alerts"])
        self.assertFalse(self.monitor.evidence([1, 2]))
        self.assertEqual(len(self.monitor.observe(quote(1), signals)), 2)
