"""多策略状态变化与提醒持久化。每个用例在独立临时库执行，离线输入。"""

import sqlite3
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.app.core import Core
from radar.market import demo
from radar.strategy import multi_strategy, subscriptions

CODE = "600276"
RULE = "放量突破"
T = datetime(2025, 12, 17, 10)
Q = next(q for q in demo.quotes() if q["code"] == CODE)


class Watch(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        Path(tmp.name, "mode").write_text("live")
        self.c = Core(tmp.name)
        self.addCleanup(lambda: self.c.db.close())
        subscriptions.setup(self.c.db.connection)
        self.c.db.save_bars(CODE, demo.history(CODE)[:-1])
        fake = patch("radar.strategy.subscriptions.now")
        self.clock = fake.start()
        self.addCleanup(fake.stop)
        self.tick(0, volume=Q["volume"] // 2)

    def tick(self, second, **changes):
        t = T + timedelta(seconds=second)
        self.clock.return_value = t
        q = dict(Q, time=str(t), source="新浪财经")
        q.update(changes)
        self.c.q[CODE] = q
        return q

    def save(self, strategy=RULE, **changes):
        return subscriptions.save(self.c, dict(code=CODE, strategy=strategy, **changes))

    def state(self):
        return subscriptions.listing(self.c)[0]

    def check(self):
        return subscriptions.observe(self.c, [CODE, CODE])

    def test_real_score_lock_and_history_survive_restart(self):
        self.assertEqual(self.save()[0]["state"], "等待确认")
        self.assertFalse(self.c.db.snapshot()["alerts"])
        q = self.tick(1)
        (event,) = self.check()
        self.assertIn(RULE + " 等待确认 → 条件满足", event["message"])
        self.assertEqual([event], self.c.db.snapshot()["alerts"])
        self.assertFalse(self.check())
        stop = self.state()["stop"]
        self.assertLess(stop, q["price"])
        self.assertEqual(self.save()[0]["stop"], stop)
        self.c.switch("live")
        subscriptions.setup(self.c.db.connection)
        self.assertEqual(self.state()["stop"], stop)
        self.tick(2, price=Q["prev"])
        self.assertFalse(self.check())
        self.tick(3)
        self.assertFalse(self.check())
        self.assertEqual(self.state()["stop"], stop)
        self.tick(4, price=round(stop + 0.01, 2), low=round(stop + 0.01, 2))
        self.assertFalse(self.check())
        self.tick(5, price=round(stop - 0.01, 2), low=round(stop - 0.01, 2))
        (broken,) = self.check()
        self.assertIn("跌破首次锁定", broken["message"])
        self.assertEqual(self.state()["state"], "原条件失效")
        self.assertIsNone(self.state()["stop"])
        self.assertEqual(self.save(remove=True), [])
        evidence = self.c.lifecycle.evidence([broken["id"]])[broken["id"]]
        self.assertEqual(evidence["stop"], stop)
        self.assertEqual(evidence["confirmedAt"], q["time"])
        self.assertEqual(evidence["strategy"], RULE)

    def test_first_match_and_risk_transition(self):
        self.tick(1)
        self.assertEqual(self.save()[0]["state"], "条件满足")
        self.assertFalse(self.c.db.snapshot()["alerts"])
        self.tick(2, price=64.5, high=64.5)
        (event,) = self.check()
        self.assertIn("风险升高", event["message"])
        self.assertIsNone(self.state()["stop"])
        self.tick(3, price=64.5, high=64.5)
        self.assertFalse(self.check())

    def test_unavailable_retries_and_each_quote_only_scored_once(self):
        self.c.db.connection.execute("DELETE FROM bars")
        self.assertEqual(self.save()[0]["last"], "")
        self.save("平台突破")
        self.c.db.save_bars(CODE, demo.history(CODE)[:-1])
        with patch.object(multi_strategy, "evaluate", wraps=multi_strategy.evaluate) as evaluate:
            self.assertFalse(subscriptions.observe(self.c, ["600000"]))
            self.assertFalse(evaluate.called)
            self.assertFalse(self.check())
            self.assertEqual(evaluate.call_count, 1)
            self.assertFalse(self.check())
            self.assertEqual(evaluate.call_count, 1)
            self.tick(1)
            self.assertEqual(len(self.check()), 2)
            self.assertEqual(evaluate.call_count, 2)
        self.tick(0)
        self.assertFalse(self.check())

    def test_only_fresh_online_quotes_and_loaded_codes(self):
        self.save()
        for changes in (
            dict(suspended=True),
            dict(volume=0),
            dict(low=100),
            dict(quality="已过期"),
            dict(source=demo.SOURCE),
            dict(source="本地 CSV"),
            dict(time=""),
            dict(time="2025-12-17 10:02:00"),
        ):
            self.tick(1, **changes)
            self.assertFalse(self.check())
        self.tick(1)
        for t in (T + timedelta(seconds=122), T + timedelta(days=1)):
            self.clock.return_value = t
            self.assertFalse(self.check())
        for delay in (5400, 7200):
            self.tick(delay)
            self.assertFalse(self.check())
        self.tick(17999)
        self.clock.return_value = T + timedelta(hours=5)
        self.assertFalse(self.check())
        self.c.q.clear()
        self.assertFalse(self.check())
        self.assertEqual(self.state()["last"], str(T))

    def test_final_checks_day_price_finalized_and_ignores_republication(self):
        self.assertEqual(self.save(closeOnly=True)[0]["last"], "")
        self.tick(1)
        self.assertFalse(self.check())
        self.tick(18000)
        self.assertFalse(self.check())
        b = demo.history(CODE)[-1]
        for change in (dict(finalized=False), dict(close=60)):
            self.c.db.save_bars(CODE, [dict(b, **change)])
            self.assertFalse(self.check())
            self.assertFalse(self.state()["last"])
        self.c.db.save_bars(CODE, [b])
        self.assertFalse(self.check())
        self.assertEqual(self.state()["state"], "条件满足")
        self.tick(18060, price=64.5, high=64.5)
        self.c.db.save_bars(CODE, [dict(b, close=64.5, high=64.5)])
        self.assertFalse(self.check())
        self.assertEqual(self.state()["last"], demo.AS_OF)
        self.c.db.save_bars(CODE, [b])
        end = datetime(2025, 12, 18, 15)
        self.tick((end - T).total_seconds(), price=67, high=67, low=62, open=63, prev=b["close"])
        self.c.db.save_bars(CODE, [dict(b, open=63, close=67, high=67, low=62, date="2025-12-18")])
        (alert,) = self.check()
        self.assertTrue(self.c.lifecycle.evidence([alert["id"]])[alert["id"]]["final"])

    def test_pause_blacklist_validation_and_options(self):
        for changes in (
            dict(code="sh000001", strategy=RULE),
            dict(code="600001", strategy=RULE),
            dict(code=CODE, strategy="短线"),
            dict(code=CODE, strategy=RULE, enabled=1),
        ):
            with self.assertRaises(ValueError):
                subscriptions.save(self.c, changes)
        self.save()
        self.c.db.watch(CODE, "黑名单")
        self.tick(1)
        self.assertFalse(self.check())
        self.assertEqual(self.state()["state"], "黑名单暂停")
        with self.assertRaises(ValueError):
            self.save("首板突破")
        self.assertEqual(self.save(enabled=False)[0]["state"], "已暂停")
        self.c.db.watch(CODE, "自选")
        self.tick(2)
        self.assertFalse(self.check())
        self.assertEqual(self.save(enabled=True)[0]["state"], "条件满足")
        self.assertFalse(self.c.db.snapshot()["alerts"])
        self.assertIsNone(self.save(closeOnly=True)[0]["stop"])
        self.assertTrue(self.save(enabled=False)[0]["closeOnly"])

    def test_alert_evidence_atomic_rollback(self):
        self.save()
        db = self.c.db.connection
        db.execute("""CREATE TRIGGER fail_evidence BEFORE INSERT ON lifecycle_evidence
                      BEGIN SELECT RAISE(ABORT,'failed'); END""")
        self.tick(1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.check()
        self.assertEqual(self.state()["state"], "等待确认")
        self.assertFalse(self.c.db.snapshot()["alerts"])
        db.execute("DROP TRIGGER fail_evidence")
        self.assertEqual(len(self.check()), 1)

    def test_first_stop_still_applies_if_current_factors_unavailable(self):
        self.tick(1)
        initial = self.save()[0]
        stop = initial["stop"]
        with self.c.db.connection:
            self.c.db.connection.execute("DELETE FROM bars")
        self.tick(2, price=stop, low=stop)
        self.assertFalse(self.check())
        self.assertEqual(self.state()["last"], initial["last"])
        lower = round(stop - 0.01, 2)
        self.tick(3, price=lower, low=lower)
        (event,) = self.check()
        self.assertIn("评分取自 " + initial["last"], event["message"])
        ev = self.c.lifecycle.evidence([event["id"]])[event["id"]]
        self.assertEqual(ev["price"], lower)
        self.assertEqual(ev["signal"]["time"], initial["last"])
        self.assertIsNone(self.state()["stop"])
        self.tick(4, price=lower, low=lower)
        self.assertFalse(self.check())

    def test_demo_can_preview_every_rule_without_live_alerts(self):
        self.c.switch("demo")
        subscriptions.setup(self.c.db.connection)
        before = self.c.db.snapshot()["alerts"]
        for strategy in multi_strategy.STRATEGIES:
            self.save(strategy)
        rows = subscriptions.listing(self.c)
        self.assertEqual(len(rows), 12)
        self.assertEqual(next(s["state"] for s in rows if s["strategy"] == "竞价异动"), "等待数据")
        self.assertEqual(next(s["state"] for s in rows if s["strategy"] == "相对强度"), "条件满足")
        self.assertFalse(self.check())
        self.assertEqual(before, self.c.db.snapshot()["alerts"])
