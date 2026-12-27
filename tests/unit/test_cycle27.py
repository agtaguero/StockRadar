"""收盘周期、跨节日连板、缺失分钟、历史隔离与异步任务测试。"""

import json
import tempfile
import threading
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app.core import Core
from radar.market import breadth, chart_adjustments, demo, minute_archive
from radar.market.store import Store
from radar.strategy import sentiment_cycle

DAYS = ("2025-09-26", "2025-09-29", "2025-09-30", "2025-10-09", "2025-10-10")
END = DAYS[3]


class CycleTests(unittest.TestCase):
    def setUp(self):
        from pathlib import Path

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name)
        self.c = SimpleNamespace(mode="live", home=home, db=Store(home / "live.sqlite3"))
        self.addCleanup(self.c.db.close)
        self.db = self.c.db.connection
        minute_archive.setup(self.db)
        chart_adjustments.setup(self.db)

    def bars(self, code, values, **today):
        bars = []
        for day, close in zip(DAYS, values):
            if close is None:
                continue
            bar = dict(
                date=day,
                name="测试股",
                sector="样本行业",
                open=close,
                high=close,
                low=close,
                close=close,
                volume=100,
            )
            if day == END:
                bar.update(today)
            bars.append(bar)
        self.c.db.save_bars(code, bars)

    def report(self, **kwargs):
        r = sentiment_cycle.request(self.c, "cycle27", dict(date=END, **kwargs))
        json.dumps(r, allow_nan=False)
        return r

    def test_empty_small_coverage_and_invalid_inputs(self):
        self.assertFalse(sentiment_cycle.request(self.c, "cycle27", {})["available"])
        r = self.report()
        self.assertIsNone(r["today"]["limitUp"])
        self.assertIsNone(r["today"]["score"])
        self.assertIsNone(r["yesterday"]["total"])
        self.assertIsNone(r["yesterday"]["failureRate"])
        for x in (
            None,
            1,
            {"date": True},
            {"date": "2025-10-01"},
            {"date": "2030-12-01"},
            {"example": True},
            {"mode": "demo"},
        ):
            with self.assertRaises(ValueError):
                sentiment_cycle.request(self.c, "cycle27", x)
        for i in range(20):
            self.bars(f"6001{i:02d}", [10, 10, 10, 10 if i < 11 else None])
        r = self.report()
        self.assertEqual(r["today"]["coverage"], 55)
        self.assertIsNone(r["today"]["phase"])
        self.assertEqual(r["strategies"], [])
        self.assertTrue(r["warnings"])

    def test_exact_tick_board_limits_blacklist_and_nontradable(self):
        for code, prev, price in (("600001", 10.05, 11.06), ("300001", 10, 12), ("688001", 10, 12)):
            self.bars(code, [prev, prev, prev, price])
        self.bars("000001", [10, 10, 10, 9])
        self.bars("600002", [10, 10, 10, 10.99], high=11)
        self.bars("600003", [10, 10, 10, 11])
        self.c.db.watch("600003", "黑名单")
        for i, extra in enumerate(
            [
                dict(suspended=True),
                dict(name="*ST风"),
                dict(prev=9),
                dict(high=11.01),
                dict(exRight=True),
                dict(finalized=False),
                dict(adjusted=True),
                dict(volume=0),
                dict(name="N新股"),
            ]
        ):
            self.bars(f"6002{i:02d}", [10, 10, 10, 11], **extra)
        for code in ["sh000001", "920001", "510050"]:
            self.bars(code, [10, 10, 10, 11])
        r = self.report()
        a = r["today"]
        self.assertEqual((a["count"], a["limitUp"], a["first"], a["limitDown"]), (5, 3, 3, 1))
        self.assertEqual((a["broken"], a["breakRate"]), (1, 25))
        self.assertTrue(all(b["locked"] for b in r["pool"]))
        self.assertEqual(r["sectors"][0]["leader"]["code"], "600002")
        self.assertNotIn("600003", json.dumps(r))
        self.assertEqual(r["times"]["observed"], 0)
        self.assertTrue(all(b["firstTouch"] is None for b in r["pool"]))

    def test_holiday_adjacency_floor_and_missing_are_not_failures(self):
        self.bars("600001", [10, 10, 11, 12.1])
        self.bars("600002", [10, 10, 11, 9.9])
        self.bars("600003", [10, 10, 11, None])
        self.bars("600004", [10, 10, None, 11])
        self.bars("600005", [None, None, 10, 11])
        r = self.report()
        self.assertEqual(r["previous"]["date"], DAYS[2])
        self.assertEqual(r["today"]["height"], 2)
        self.assertEqual(r["today"]["uncertain"], 1)
        self.assertEqual(r["today"]["first"], 0)
        self.assertTrue(r["today"]["heightFloor"])
        m = r["yesterday"]
        self.assertEqual((m["total"], m["paired"], m["promoted"], m["failed"]), (3, 2, 1, 1))
        self.assertEqual(
            r["steps"], [dict(height=1, floor=False, total=3, paired=2, promoted=1, failed=1, rate=50)]
        )
        self.assertEqual(
            (m["promotionRate"], m["failureRate"], m["average"], m["upRate"]), (50, 50, 0, 50)
        )
        self.assertIsNone(r["today"]["phase"])

    def test_future_data_cannot_change_history_or_cutoff(self):
        self.bars("600001", [10, 10, 11, 12.1])
        before = self.report()
        self.bars("600001", [10, 10, 11, 12.1, 13.31])
        self.bars("600002", [None, None, None, None, 9])
        self.c.db.save_quotes(
            [dict(code="600001", name="*ST未来", price=13.31, prev=12.1, time=DAYS[4] + " 15:00:00")]
        )
        self.assertEqual(self.report(), before)
        with patch("radar.strategy.rules.timing.now", return_value=datetime(2025, 10, 10, 14, 59)):
            self.assertEqual(sentiment_cycle.request(self.c, "cycle27", {}), dict(before, cutoff=END))
            with self.assertRaises(ValueError):
                sentiment_cycle.request(self.c, "cycle27", {"date": DAYS[4]})

    def test_registered_status_and_actions(self):
        for i in range(5):
            self.bars(f"60000{i}", [10, 10, 10, 11])
        with self.db:
            self.db.executemany(
                "INSERT INTO states25(code,day,kind,source) VALUES(?,?,?,'测试')",
                [
                    ("600000", DAYS[1], "停牌"),
                    ("600000", DAYS[4], "复牌"),
                    ("600001", END, "退市"),
                    ("600002", DAYS[0], "上市"),
                    ("600003", DAYS[4], "停牌"),
                ],
            )
            self.db.execute(
                "INSERT INTO actions17 VALUES('600004','分红送转',?,?)",
                (END, json.dumps(dict(kind="分红送转", date=END))),
            )
        self.assertEqual([r["code"] for r in self.report()["pool"]], ["600003"])

    def test_observation_only_filters_invalid_missing_and_future_minutes(self):
        self.bars("600001", [10, 10, 10, 11], open=10, low=10)

        def add(day, stamp, high=11, volume=100):
            with self.db:
                self.db.execute(
                    "INSERT INTO minute25 VALUES(?,?,?,?,?,?,?,?,?,?)",
                    ("600001", day, day + " " + stamp + ":00", high, 11, 10, 10, volume, None, "测试"),
                )

        add(DAYS[4], "09:31")
        add(DAYS[2], "09:35")
        add(END, "09:20")
        add(END, "09:31", volume=0)
        add(END, "09:44", high=11.01)
        add(END, "12:55")
        self.assertEqual(self.report()["times"]["observed"], 0)
        add(END, "14:52")
        add(END, "13:04")
        r = self.report()
        self.assertEqual(r["times"], dict(total=1, observed=1, bins=[0, 0, 1, 0], complete=0))
        self.assertEqual(r["pool"][0]["firstTouch"], "13:04")
        self.assertFalse(r["pool"][0]["complete"])

    def test_complete_session_accepts_closing_auction_and_checks_last_close(self):
        self.bars("600001", [10, 10, 10, 11], open=10, low=10)
        points = []
        for i in [*range(1, 238), 240]:
            end = 570 + i if i <= 120 else 660 + i
            stamp = f"{END} {end // 60:02d}:{end % 60:02d}:00"
            price = 11 if i >= 30 else 10
            points.append(("600001", END, stamp, price, price, price, price, 100, None, "行情"))
        with self.db:
            self.db.executemany("INSERT INTO minute25 VALUES(?,?,?,?,?,?,?,?,?,?)", points)
        r = self.report()
        self.assertEqual(r["times"], dict(total=1, observed=1, bins=[1, 0, 0, 0], complete=1))
        self.assertEqual(r["pool"][0]["firstTouch"], "10:00")
        with self.db:
            self.db.execute("UPDATE minute25 SET close=10,low=10 WHERE stamp=?", (END + " 15:00:00",))
        self.assertFalse(self.report()["pool"][0]["complete"])

    def test_invalid_json_and_unverified_calendar_do_not_bridge_gaps(self):
        self.bars("600001", [10, 10, 11, 12.1])
        with self.db:
            self.db.execute("UPDATE bars SET data='not json' WHERE date=?", (DAYS[2],))
        self.assertEqual(self.report()["today"]["count"], 0)
        with patch("radar.base.sessions.verified", return_value=False):
            self.assertIn("工作日估算", "".join(self.report()["warnings"]))

    def test_seven_phases_and_missing_prior(self):
        values = [(20, 40), (48, 34), (62, 60), (72, 60), (88, 75), (58, 73), (40, 55)]
        self.assertEqual(
            [sentiment_cycle._phase(s, p, None, 0, 0)[0] for s, p in values],
            list(sentiment_cycle.PHASES),
        )
        self.assertIsNone(sentiment_cycle._phase(80, None, None, 0, 0)[0])
        self.assertEqual(sentiment_cycle._phase(60, 57, 50, 4, 0)[0], "分歧")

    def test_demo_and_isolated_example_match_local_mood(self):
        c = Core(self.c.home)
        self.addCleanup(c.db.close)

        def sample(**x):
            return sentiment_cycle.request(c, "cycle27", x)

        r = sample()
        self.assertEqual(r["today"]["score"], breadth.summarize(demo.quotes(), demo.history)["score"])
        self.assertEqual([s["name"] for s in r["strategies"]], ["放量突破", "MA20 回踩"])
        self.assertEqual(r["today"]["count"], 48)
        self.assertEqual(len(r["history"]), 20)
        self.assertEqual(r["pool"], [])
        example = sample(example=True)
        self.assertTrue(example["example"])
        self.assertEqual(example["times"]["observed"], 5)
        self.assertEqual(example["yesterday"]["promotionRate"], 60)
        self.assertEqual(example["sectors"][0]["streak"], 5)
        self.assertTrue(example["sectors"][0]["catchUp"])
        self.assertEqual(r, sample())

    def test_job_ignores_old_tokens_and_cancellation(self):
        t = threading.Event()
        b = SimpleNamespace(core=self.c, jobs={"cycle27": t}, send=Mock())
        desk = sentiment_cycle.Desk(b)
        desk.receive("cycle27", "done", {}, threading.Event())
        b.send.assert_not_called()
        t.set()
        desk.receive("cycle27", "done", {}, t)
        self.assertFalse(b.jobs)
        self.assertIn("cycleError27", b.send.call_args.kwargs)
