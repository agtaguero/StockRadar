"""策略提醒收盘核验、状态转移与文件交换。离线临时库，不发系统通知。"""

import json
import sqlite3
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.app import dispatch
from radar.app.core import Core
from radar.base import timing
from radar.market import demo
from radar.strategy import formulas, strategy_alerts

CODE = "600276"


def strategy(metric="close", threshold=10):
    def group(op):
        return dict(logic="all", conditions=[dict(metric=metric, op=op, value=threshold)])

    return formulas.normalize(dict(name="收盘观察", buy=group(">"), sell=group("<")))


class LocalDB(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        home = self.folder / "home"
        home.mkdir()
        (home / "mode").write_text("live")
        self.c = Core(str(home))
        self.addCleanup(lambda: self.c.db.close())


class Alerts(LocalDB):
    def setUp(self):
        super().setUp()
        mocked = patch.object(timing, "now")
        self.clock = mocked.start()
        self.addCleanup(mocked.stop)
        self.close(15, 10)

    def close(self, day, price, *, save=True, **bar_changes):
        clock = datetime(2025, 12, day, 15)
        self.clock.return_value = clock
        q = dict(
            code=CODE,
            name="样例股票",
            time=str(clock),
            price=price,
            prev=10,
            open=10,
            high=max(price, 10),
            low=min(price, 10),
            volume=10000,
            amount=100000,
            source="新浪财经",
        )
        self.c.q[CODE] = q
        if save:
            bar = dict(
                date=str(clock.date()),
                close=price,
                open=q["open"],
                high=q["high"],
                low=q["low"],
                volume=q["volume"],
                amount=q["amount"],
            )
            self.c.db.save_bars(CODE, [dict(bar, **bar_changes)])
        return q

    def add(self, **changes):
        payload = dict(code=CODE, rule=strategy(), side="buy")
        return strategy_alerts.request(self.c, "addAlert26", dict(payload, **changes))["rows"][0]

    def observe(self):
        return strategy_alerts.observe(self.c, [CODE, CODE])

    def panel(self):
        return strategy_alerts.request(self.c, "alerts26", {})

    def state(self):
        return self.panel()["rows"][0]

    def test_false_to_true_once_preserve_snapshot_and_rearm(self):
        draft = dict(strategy(), id=123)
        baseline = self.add(rule=draft)
        self.assertEqual((baseline["last"], baseline["matched"]), ("2025-12-15", 0))
        self.assertNotIn("id", baseline["rule"])
        draft["buy"]["conditions"][0]["value"] = 100
        self.close(16, 10.5)
        self.assertFalse(strategy_alerts.observe(self.c, {"600519"}))
        (notice,) = self.observe()
        self.assertIn("买入条件", notice["message"])
        self.assertEqual(self.c.db.snapshot()["alerts"][0]["message"], notice["message"])
        self.assertFalse(self.observe())
        self.close(16, 9.8)
        self.assertFalse(self.observe())
        self.assertEqual(self.state()["matched"], 1)
        self.c.switch("live")
        self.close(17, 10.8)
        self.assertFalse(self.observe())
        self.close(18, 10)
        self.assertFalse(self.observe())
        self.close(19, 10.4)
        self.assertEqual(len(self.observe()), 1)
        events = self.panel()["events"]
        self.assertEqual([e["stamp"] for e in events], ["2025-12-19 15:00:00", "2025-12-16 15:00:00"])
        self.assertEqual(events[1]["detail"]["checks"][0]["actual"], 10.5)
        self.assertEqual(events[1]["rule"], strategy())
        self.assertEqual(len(self.c.db.snapshot()["alerts"]), 2)

    def test_first_true_no_notification_buy_and_sell_independent(self):
        self.close(15, 10.5)
        self.assertEqual(self.add()["matched"], 1)
        self.assertEqual(self.add(side="sell")["matched"], 0)
        self.assertEqual(strategy_alerts.codes(self.c), [CODE])
        self.assertFalse(self.panel()["events"])
        self.assertFalse(self.c.db.snapshot()["alerts"])
        self.close(16, 9.8)
        (event,) = self.observe()
        self.assertIn("卖出条件", event["message"])
        self.assertEqual(self.panel()["events"][0]["side"], "sell")
        self.close(17, 10.5)
        self.assertIn("买入条件", self.observe()[0]["message"])

    def test_requires_current_qualified_quote_and_consistent_final_bar(self):
        self.add()
        self.close(16, 10.5, save=False)
        self.assertFalse(self.observe())
        self.close(16, 10.5, finalized=False)
        self.assertFalse(self.observe())
        self.close(16, 10.5, close=10.2)
        self.assertFalse(self.observe())
        self.close(16, 10.5)
        original = self.c.q[CODE]
        for q_change in (
            dict(time="2025-12-16 14:59:59"),
            dict(time="2025-12-16 15:00:01"),
            dict(time="2025-12-15 15:00:00"),
            dict(time=""),
            dict(source="本地 CSV"),
            dict(source=demo.SOURCE),
            dict(volume=0),
            dict(suspended=True),
            dict(code="600519"),
            dict(quality=timing.STALE),
            dict(low=20),
        ):
            with self.subTest(changes=q_change):
                self.c.q[CODE] = dict(original, **q_change)
                self.assertFalse(self.observe())
                self.assertEqual(self.state()["last"], "2025-12-15")
        self.c.q[CODE] = original
        self.clock.return_value = datetime(2025, 12, 16, 14, 59)
        self.assertFalse(self.observe())
        self.clock.return_value = datetime(2025, 12, 17, 10)
        self.assertFalse(self.observe())
        self.clock.return_value = datetime(2025, 12, 16, 15, 5)
        self.assertEqual(len(self.observe()), 1)

    def test_missing_retry_without_backfill(self):
        self.close(15, 10, amount=0)
        row = self.add(rule=strategy("amount", 0))
        self.assertIsNone(row["matched"])
        self.assertIn("成交额", row["note"])
        self.close(15, 10)
        self.assertFalse(self.observe())
        row = self.state()
        self.assertEqual((row["last"], row["matched"], row["note"]), ("2025-12-15", 1, ""))
        self.assertFalse(self.panel()["events"])

    def test_watchlist_blacklist_resets_baseline(self):
        self.add()
        self.c.mutate("watch", dict(code=CODE, group="黑名单"))
        self.assertIsNone(self.state()["matched"])
        self.c.mutate("watch", dict(code=CODE, group=""))
        self.close(16, 10.5)
        self.assertFalse(self.observe())
        self.assertEqual(self.state()["matched"], 1)

    def test_blacklist_pause_resume_remove(self):
        key = self.add()["id"]
        self.c.db.watch(CODE, "黑名单")
        self.assertFalse(strategy_alerts.codes(self.c))
        self.assertTrue(self.state()["blocked"])
        with self.assertRaises(ValueError):
            self.add(side="sell")
        self.close(16, 10.5)
        self.assertFalse(self.observe())
        self.assertEqual(self.state()["last"], "2025-12-15")
        self.c.db.watch(CODE, "自选")
        strategy_alerts.request(self.c, "toggleAlert26", dict(id=key, enabled=False))
        self.assertFalse(strategy_alerts.codes(self.c))
        self.assertFalse(self.observe())
        strategy_alerts.request(self.c, "toggleAlert26", dict(id=key, enabled=True))
        self.assertEqual(self.state()["last"], "2025-12-16")
        self.assertEqual(self.state()["matched"], 1)
        self.assertFalse(self.panel()["events"])
        self.close(17, 9.9)
        self.assertFalse(self.observe())
        self.close(18, 10.4)
        self.assertEqual(len(self.observe()), 1)
        result = strategy_alerts.request(self.c, "removeAlert26", dict(id=key))
        self.assertFalse(result["rows"])
        self.assertFalse(strategy_alerts.codes(self.c))
        self.assertEqual(len(result["events"]), 1)

    def test_reject_duplicate_invalid_and_excess_subscriptions(self):
        key = self.add()["id"]
        for changes in (
            dict(),
            dict(rule=dict(strategy(), id=99)),
            dict(code="sh000300"),
            dict(code="600000"),
            dict(side="bad"),
            dict(side="sell", rule=dict(strategy(), sell=None)),
        ):
            with self.assertRaises(ValueError):
                self.add(**changes)
        for cmd, args in (
            ("toggleAlert26", dict(id=key, enabled=1)),
            ("removeAlert26", dict(id=True)),
            ("removeAlert26", dict(id=key + 1)),
        ):
            with self.assertRaises(ValueError):
                strategy_alerts.request(self.c, cmd, args)
        with patch.object(strategy_alerts, "LIMIT", 1), self.assertRaisesRegex(ValueError, "最多"):
            self.add(side="sell")
        self.assertEqual(len(self.panel()["rows"]), 1)

    def test_demo_updates_display_without_local_alert(self):
        self.clock.return_value = datetime(2025, 12, 17, 16)
        self.c.switch("demo")
        before = self.c.db.snapshot()["alerts"]
        row = self.add(rule=strategy(threshold=0))
        self.assertEqual((row["matched"], row["last"]), (1, demo.AS_OF[:10]))
        # 模拟库日期固定。模拟前次可判断且未满足，检查再次观察仍不产生通知。
        db = self.c.db.connection
        with db:
            db.execute("UPDATE alert_rules26 SET matched=0,last='2025-12-16' WHERE id=?", (row["id"],))
        self.assertFalse(self.observe())
        self.assertEqual(self.state()["matched"], 1)
        self.assertFalse(self.panel()["events"])
        self.assertEqual(self.c.db.snapshot()["alerts"], before)

    def test_evidence_failure_rolls_back_state_and_notice(self):
        self.add()
        self.close(16, 10.6)
        db = self.c.db.connection
        db.execute("""CREATE TRIGGER bad_event BEFORE INSERT ON alert_events26
                   BEGIN SELECT RAISE(ABORT,'test'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.observe()
        self.assertEqual(self.state()["matched"], 0)
        self.assertFalse(self.panel()["events"])
        self.assertFalse(self.c.db.snapshot()["alerts"])
        db.execute("DROP TRIGGER bad_event")
        self.assertEqual(len(self.observe()), 1)


class Exchange(LocalDB):
    def test_utf8_file_round_trip_as_unsaved_draft(self):
        target = self.folder / "观察模板.JSON"
        original = formulas.TEMPLATES[0]
        exported = dispatch.transfer(
            self.c, "exportFormula26", dict(rule=dict(original, id=99)), target
        )
        self.assertEqual(exported["path"], str(target))
        text = target.read_text("utf-8")
        self.assertIn(original["name"], text)
        self.assertNotIn("id", json.loads(text)["rule"])
        result = dispatch.transfer(self.c, "importFormula26", {}, target)
        self.assertEqual(result, dict(rule=original))
        self.assertFalse(formulas.saved(self.c.db.connection))

    def test_protect_home_and_reject_malformed_or_large_files(self):
        for path in (self.folder / "模板.txt", self.c.home / "模板.json"):
            for op in ("importFormula26", "exportFormula26"):
                with self.assertRaises(ValueError):
                    dispatch.transfer(self.c, op, dict(rule=strategy()), path)
            self.assertFalse(path.exists())
        target = self.folder / "test.json"
        with self.assertRaises(ValueError):
            dispatch.transfer(self.c, "importFormula26", {}, target)
        for raw in (
            b"{",
            b"[]",
            b" " * 65537,
            b"\xff",
            formulas.export_json(strategy()).replace('"close"', '"unknown"').encode(),
        ):
            target.write_bytes(raw)
            with self.assertRaises(ValueError):
                dispatch.transfer(self.c, "importFormula26", {}, target)
        self.assertFalse(formulas.saved(self.c.db.connection))

    def test_failed_export_preserves_original_file(self):
        target = self.folder / "手稿.json"
        target.write_text("original")
        existing = set(self.folder.iterdir())
        with self.assertRaises(ValueError):
            dispatch.transfer(self.c, "exportFormula26", dict(rule={}), target)
        with patch.object(dispatch.os, "replace", side_effect=OSError("write error")):
            with self.assertRaises(OSError):
                dispatch.transfer(self.c, "exportFormula26", dict(rule=strategy()), target)
        self.assertEqual(target.read_text(), "original")
        self.assertEqual(set(self.folder.iterdir()), existing)


if __name__ == "__main__":
    unittest.main()
