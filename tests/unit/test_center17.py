import tempfile
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from radar.app import data_hub as service17
from radar.app.core import Core
from radar.market import data_center as center17
from radar.market import feed_policy as sources17
from radar.market import maintenance

DAY = "2026-12-11"
SAT = datetime(2026, 12, 12, 10)
CODE = "600519"


def bar(day=DAY, price=10):
    return dict(date=day, close=price, open=10, high=15, low=8, volume=1000, amount=10000)


def quote():
    return dict(bar(), code=CODE, name="测试", prev=10, time=DAY + " 15:01:00", source="测试", price=12)


class Center(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.core = Core(folder.name)
        self.core.switch("live")
        self.addCleanup(lambda: self.core.db.close())
        self.addCleanup(sources17.set_enabled, False)

    def fetch(self, rows, quotes, clock=SAT):
        token = Mock()
        token.wait.return_value = token.is_set.return_value = False

        def post(op, arg):
            return center17.commit(self.core, arg) if op == "store" else None

        with (
            patch("radar.market.quotes.fetch_history", return_value=rows) as history,
            patch("radar.market.quotes.fetch_quotes", return_value=quotes),
        ):
            result = center17.download(
                [CODE], set(), "watch", 150, self.core.db.history_info(), clock, token, post
            )
            return result, history

    def test_history_does_not_overwrite_existing_or_use_future(self):
        self.core.save_bars(CODE, [bar("2026-12-10", 13)])
        self.fetch([bar("2026-12-10"), bar(), bar("2026-12-14")], [quote()])
        self.assertEqual([r["close"] for r in self.core.bars(CODE)], [13, 12])
        self.assertEqual(self.core.bars(CODE)[-1]["source"], "测试")
        self.assertEqual(self.core.q[CODE]["price"], 12)

    def test_intraday_never_becomes_a_close(self):
        result, _ = self.fetch(
            [bar("2026-12-10"), bar()],
            [dict(quote(), time=DAY + " 10:00:00")],
            datetime(2026, 12, 11, 11),
        )
        self.assertEqual(self.core.db.history_info()[CODE], (1, "2026-12-10"))
        self.assertIn("待核对 0", result)

    def test_missing_quote_and_invalid_bar(self):
        result, _ = self.fetch([bar("2026-12-10"), dict(bar(), volume=0)], [])
        self.assertEqual(self.core.db.history_info()[CODE], (1, "2026-12-10"))
        self.assertIn("待核对 1", result)
        self.assertNotIn(CODE, self.core.q)

    def test_running_update_validates_against_receipt_time(self):
        later = dict(quote(), time=DAY + " 15:03:00")
        with patch("radar.base.timing.now", return_value=datetime(2026, 12, 11, 15, 5)):
            self.fetch([bar()], [later], datetime(2026, 12, 11, 15, 1))
        self.assertEqual(self.core.bars(CODE)[0]["close"], 12)

    def test_incremental(self):
        with patch.object(self.core.db, "history_info", return_value={CODE: (150, DAY)}):
            msg, history = self.fetch([], [])
            self.assertIn("已有 1", msg)
            history.assert_not_called()
        with patch.object(self.core.db, "history_info", return_value={CODE: (150, "2026-12-10")}):
            _, history = self.fetch([bar()], [quote()])
            history.assert_called_once_with(CODE, 5, include_source=True)

    def test_pool_and_pause(self):
        self.core.db.watch(CODE, "黑名单")
        self.assertEqual(center17.pool(self.core, "watch", [CODE, "000001"])[0], ["000001"])
        with (
            patch("radar.market.quotes.iter_market", return_value=[[quote()]]),
            patch("radar.market.quotes.fetch_history") as call,
        ):
            result = center17.download([], set(), "all", 320, {}, SAT, Mock(is_set=lambda: True), Mock())
            self.assertIn("暂停", result)
            call.assert_not_called()

    def test_compaction_and_backup(self):
        self.core.save_bars(CODE, [bar()])
        self.core.db.position(CODE, 10, 100)
        center17.compact(self.core.home, self.core.mode)
        self.assertTrue(maintenance.list_backups(self.core.home, self.core.mode))
        self.assertEqual(self.core.db.snapshot()["positions"][0]["code"], CODE)
        self.assertEqual(self.core.bars(CODE)[0]["date"], DAY)

    def test_modes_and_preferences(self):
        b = Mock(core=self.core, jobs={})
        h = service17.Hub(b, [])
        self.assertFalse(h.auto)
        h.request("toggle17", dict(key="east17", enabled=True))
        self.assertTrue(sources17.enabled())
        self.core.switch("demo")
        h = service17.Hub(b, [])
        self.assertFalse(sources17.enabled())
        with self.assertRaises(ValueError):
            h.request("diagnose17", {})
        self.core.switch("live")
        service17.Hub(b, [])
        self.assertTrue(sources17.enabled())
