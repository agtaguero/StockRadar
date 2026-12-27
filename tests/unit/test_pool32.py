"""合成股票池和模拟时钟。所有读写使用独立临时库。"""

import json
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from radar.app.core import Core
from radar.backtest import joint
from radar.base import timing
from radar.market import demo, universe_versions
from radar.strategy import rules

DAY = "2025-12-15"
CLOSE = datetime.fromisoformat(DAY + " 15:00:00")
NEXT = "2025-12-16"
LAST = "2025-12-17"


class Membership(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / "mode").write_text("live")
        blocked = patch("radar.market.quotes.urlopen", side_effect=AssertionError("应只读本地"))
        self.addCleanup(blocked.stop)
        self.network = blocked.start()
        clock = patch.object(timing, "now", return_value=CLOSE)
        self.addCleanup(clock.stop)
        self.clock = clock.start()
        self.core = Core(self.home)
        self.addCleanup(lambda: self.core.db.close())
        universe_versions.setup(self.db)

    def tearDown(self):
        self.network.assert_not_called()

    @property
    def db(self):
        return self.core.db.connection

    def view(self, **x):
        return universe_versions.request(self.core, "pool32", x)

    def archive(self, **x):
        return universe_versions.request(self.core, "capturePool32", x)

    def poll(self, t=CLOSE):
        self.clock.return_value = t
        return universe_versions.capture(self.core, t)

    def snap(self, pool="watch", days=(DAY,), **kwargs):
        return universe_versions.snapshots(self.core, pool, days, **kwargs)

    def test_closed_session_verified_only_and_beijing_timezone(self):
        for stamp in ("2025-12-15 14:59:59", "2025-12-13 15:00", "2025-10-01 16:00", "2049-06-10 15:00"):
            self.assertFalse(self.poll(datetime.fromisoformat(stamp)))
            self.assertFalse(self.view()["canCapture"])
            with self.assertRaises(ValueError):
                self.archive()
        self.assertEqual(universe_versions.bounds(self.core)["local"], dict(days=0, first="", last=""))
        self.assertTrue(self.poll(CLOSE.replace(hour=7, tzinfo=timezone.utc)))
        self.assertEqual(self.view()["seen"], str(CLOSE))
        self.assertTrue(self.view()["canCapture"])
        self.assertFalse(self.poll(CLOSE.replace(hour=23, minute=59, second=59)))
        self.assertEqual(self.view()["version"], 1)

    def test_missed_day_empty_pool_and_same_day_restart(self):
        self.assertTrue(self.poll())
        self.assertEqual(self.snap()[DAY]["members"], set())
        self.assertFalse(self.view()["missing"])
        self.assertEqual(self.view()["eligible"], 0)
        self.core.switch("live")
        self.assertFalse(self.poll(CLOSE.replace(hour=17)))
        self.core.db.watch("600519", "自选")
        self.assertTrue(self.poll(CLOSE.replace(hour=18)))
        self.assertTrue(self.poll(CLOSE + timedelta(days=2)))
        self.assertEqual(
            universe_versions.bounds(self.core)["positions"], dict(days=2, first=DAY, last=LAST)
        )
        self.assertEqual(self.view()["days"], [LAST, DAY])
        self.assertEqual(self.view()["version"], 1)
        self.assertEqual(self.view(day=DAY)["version"], 2)
        missing = self.view(day=NEXT)
        self.assertTrue(missing["missing"])
        self.assertIsNone(missing["eligible"])
        self.assertIsNone(missing["removed"])
        self.assertFalse(missing["rows"])
        self.assertEqual(set(self.snap(days=[DAY, NEXT, LAST])), {DAY, LAST})
        self.assertEqual(self.snap("positions", [LAST])[LAST]["codes"], set())

    def test_three_pools_match_original_without_private_values(self):
        core = self.core
        store = core.db
        for code in ("600519", "688981", "300308", "000001", "510300", "sh000001"):
            store.watch(code, "黑名单" if code == "000001" else "自选", "不应保存的备注")
            store.position(code, 927.16, 198765)
            core.q[code] = dict(code=code, name="*ST示例", time="")
        store.save_quotes(core.q.values())
        core.save_bars("600036", [dict(date=DAY, close=25)])
        core.save_bars("600519", [dict(date=DAY, close=14)])
        self.assertTrue(self.poll())
        pools, blocked = rules._members(core)
        for pool, members in pools.items():
            snapshot = self.snap(pool)[DAY]
            eligible = set(joint._codes(core, members, blocked))
            self.assertEqual(snapshot["codes"], eligible)
            self.assertEqual(snapshot["blocked"], {"000001"})
            self.assertEqual(universe_versions.current(core, pool), eligible)
            self.assertNotIn("sh000001", snapshot["members"])
            self.assertNotIn("510300", snapshot["members"])
        self.assertEqual(self.snap("local")[DAY]["codes"], {"600036", "600519"})
        excluded = self.view(pool="positions", filter="excluded")
        self.assertEqual(excluded["total"], 3)
        self.assertEqual(
            {r["reason"] for r in excluded["rows"]}, {"黑名单", "科创板未开启", "创业板未开启"}
        )
        raw = tuple(self.db.execute("SELECT * FROM pool32").fetchone())
        for private in ("927.16", "198765", "不应保存的备注"):
            self.assertNotIn(private, str(raw) + json.dumps(excluded, ensure_ascii=False))
        store.position("600519", 1, 200)
        store.watch("600519", "重点关注", "另一个备注")
        self.assertFalse(self.poll())
        core.config.update(growth=True, tech=True)
        self.assertTrue(self.poll())
        self.assertEqual(self.snap()[DAY]["codes"], {"600519", "688981", "300308"})
        self.assertEqual(self.view(version=1)["added"], 2)

    def test_order_reversion_cutoff_and_no_future_members(self):
        self.core.db.watch("600519", "自选")
        first = self.archive()
        self.assertEqual((first["version"], first["source"]), (1, "手动留档"))
        self.assertEqual(self.archive()["version"], 1)
        self.core.db.watch("600519", "黑名单")
        self.assertTrue(self.poll())
        self.assertEqual(self.view()["source"], "自动留档")
        self.assertEqual(self.view()["eligible"], 0)
        self.core.db.watch("600519", "自选")
        self.assertTrue(self.poll(CLOSE.replace(hour=16)))
        self.assertEqual([r["version"] for r in self.view()["versions"]], [3, 2, 1])
        self.assertFalse(self.snap(as_of=CLOSE - timedelta(seconds=1)))
        old = self.snap(as_of=(str(CLOSE), DAY))
        self.assertEqual(old[DAY]["version"], 2)
        self.assertEqual(old[DAY]["codes"], set())
        self.core.db.watch("600519", "")
        self.assertTrue(self.poll(CLOSE + timedelta(days=1)))
        self.assertEqual(self.snap(as_of=str(CLOSE)), old)
        self.assertEqual(self.snap()[DAY]["codes"], {"600519"})
        self.assertEqual(self.view(day=DAY)["rows"][0]["currentReason"], "已移出")
        self.assertFalse(self.snap(days=[NEXT])[NEXT]["members"])
        self.assertFalse(self.snap(days=[LAST]))

    def test_changes_paging_and_inputs(self):
        with self.db:
            self.db.executemany(
                "INSERT INTO watch VALUES(?,'自选','')", ((f"{n:06}",) for n in range(1, 47))
            )
        self.assertTrue(self.poll())
        self.core.db.watch("000045", "")
        self.core.db.watch("000046", "黑名单")
        self.core.db.watch("600519", "自选")
        page = self.view()
        self.assertEqual((page["total"], page["added"], page["removed"]), (47, 1, 2))
        self.assertEqual([r["code"] for r in page["rows"][:3]], ["000045", "000046", "600519"])
        self.assertEqual(self.view(page=1000)["page"], 3)
        self.assertEqual(len(self.view(page=3)["rows"]), 7)
        self.assertEqual(self.view(filter="changed")["total"], 3)
        self.assertEqual(self.view(filter="eligible")["total"], 46)
        self.assertEqual(self.view(code="000046")["rows"][0]["currentReason"], "黑名单")
        self.assertEqual(self.view(code="600519")["rows"][0]["change"], "仅当前可选")
        for invalid in (
            dict(pool="custom"),
            dict(pool=[]),
            dict(code="0000"),
            dict(code="sh000001"),
            dict(page=True),
            dict(day="2025-02-30"),
            dict(day=NEXT),
            dict(version=False),
            dict(version=2),
            dict(filter="other"),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.view(**invalid)
        for invalid in (dict(day="2025-12-12"), dict(seen=str(CLOSE)), dict(positions=["600519"])):
            with self.assertRaises(ValueError):
                self.archive(**invalid)
        self.assertEqual(self.db.execute("SELECT count(*) FROM pool32").fetchone()[0], 1)

    def test_same_connection_and_external_change_detection(self):
        self.assertTrue(self.poll())
        traces = []
        self.db.set_trace_callback(traces.append)
        try:
            for i in range(60):
                self.assertFalse(self.poll(CLOSE + timedelta(seconds=i)))
        finally:
            self.db.set_trace_callback(None)
        self.assertFalse(any("SELECT" in sql for sql in traces))
        with closing(sqlite3.connect(self.home / "live.sqlite3")) as other, other:
            other.execute("INSERT INTO watch VALUES('600519','自选','')")
        self.assertTrue(self.poll(CLOSE + timedelta(minutes=1)))
        self.assertEqual(self.snap()[DAY]["codes"], {"600519"})
        self.core.db.position("688981", 1, 100)
        self.assertTrue(self.poll(CLOSE + timedelta(minutes=2)))
        self.assertEqual(self.snap("positions")[DAY]["members"], {"688981"})

    def test_limit_uses_last_visible_eligible_count(self):
        with self.db:
            self.db.executemany(
                "INSERT INTO watch VALUES(?,'自选','')", ((f"{n:06}",) for n in range(1, 202))
            )
        self.assertTrue(self.poll())
        self.core.db.watch("000001", "黑名单")
        self.assertTrue(self.poll(CLOSE.replace(hour=16)))
        final = self.snap(max_codes=200)[DAY]
        self.assertEqual((len(final["members"]), len(final["codes"])), (201, 200))
        with self.assertRaisesRegex(ValueError, "201 只"):
            self.snap(as_of=CLOSE, max_codes=200)

    def test_read_only_cancel_and_failure_recovery(self):
        self.db.execute("PRAGMA query_only=ON")
        self.assertFalse(self.view()["canCapture"])
        self.assertEqual(self.view()["day"], DAY)
        with self.assertRaisesRegex(ValueError, "只读"):
            self.archive()
        with self.assertRaises(sqlite3.OperationalError):
            self.poll()
        self.assertFalse(self.db.in_transaction)
        self.db.execute("PRAGMA query_only=OFF")
        self.assertTrue(self.poll())
        path = (self.home / "live.sqlite3").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(path, uri=True)) as other:
            rows = universe_versions.snapshots_db(other, "live", "positions", [DAY, NEXT])
            self.assertEqual(rows[DAY]["members"], set())
            self.assertEqual(universe_versions.current_db(other, "local", False, False), set())
            self.assertEqual(other.total_changes, 0)
        cancel = Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            self.snap(cancel=cancel)

    def test_clock_rollback_and_no_invalid_times(self):
        self.assertTrue(self.poll(CLOSE.replace(hour=17)))
        self.assertFalse(self.snap(as_of=CLOSE))
        with self.assertRaisesRegex(ValueError, "时钟"):
            self.poll(CLOSE)
        self.assertFalse(self.view()["canCapture"])
        with self.assertRaisesRegex(ValueError, "时钟"):
            self.archive()
        self.core.switch("live")
        with self.assertRaisesRegex(ValueError, "时钟"):
            self.poll(CLOSE - timedelta(days=3))
        self.clock.return_value = CLOSE + timedelta(days=2)
        for stamp in ("", "2025-12-15 15:99:00", DAY + " 14:59:59", NEXT + " 15:00:00"):
            with self.db:
                self.db.execute("UPDATE pool32 SET seen=?", (stamp,))
            self.assertFalse(self.snap())
            self.assertTrue(self.view(day=DAY)["missing"])
            self.assertEqual(universe_versions.bounds(self.core)["watch"]["days"], 0)

    def test_nested_capture_rolls_back_without_cache(self):
        self.db.execute("BEGIN")
        self.db.execute("INSERT INTO watch VALUES('600519','自选','')")
        self.assertTrue(self.poll())
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.assertFalse(self.snap())
        self.assertTrue(self.poll())
        self.assertEqual(self.snap()[DAY]["members"], set())
        with self.db:
            self.db.execute("UPDATE pool32 SET watch='600519,broken'")
        with self.assertRaisesRegex(ValueError, "损坏"):
            self.snap()

    def test_demo_isolated_fixed_members_and_revisions(self):
        self.assertTrue(self.poll())
        self.core.switch("demo")
        self.assertFalse(self.poll())
        self.assertFalse(self.view()["canCapture"])
        with self.assertRaisesRegex(ValueError, "示例"):
            self.archive()
        self.assertEqual(self.db.execute("SELECT count(*) FROM pool32").fetchone()[0], 0)
        self.assertEqual(universe_versions.bounds(self.core)["watch"]["days"], 160)
        self.assertEqual(self.view(day=DAY)["version"], 2)
        self.assertEqual(self.view(day=DAY, version=1)["seen"], DAY + " 15:00:00")
        first = self.snap(as_of=DAY + " 15:59:59")[DAY]["codes"]
        last = self.snap()[DAY]["codes"]
        self.assertEqual(first - last, {"600036"})
        self.assertEqual(last - first, {"600580"})
        for pool in ("local", "watch", "positions"):
            rows = self.snap(pool, demo._DAYS)
            self.assertEqual(len(rows), 160)
            self.assertTrue(all("600519" in r["codes"] for r in rows.values()))
        self.assertEqual(self.view(code="002594")["rows"][0]["change"], "仅历史可选")
        self.core.db.watch("600519", "")
        self.assertIn("600519", self.snap()[DAY]["codes"])
        self.core.switch("live")
        self.assertFalse(self.poll())
        self.assertEqual(self.snap()[DAY]["codes"], set())
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
