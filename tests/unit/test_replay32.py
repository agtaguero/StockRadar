"""Desktop archive, pagination and job lifecycle tests on isolated SQLite databases."""

import sqlite3
import tempfile
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

from radar.app import core
from radar.backtest import historical_universe as replay
from radar.backtest import historical_universe_engine
from radar.market import demo


class Replay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.core = core.Core(temp.name)
        self.addCleanup(lambda: self.core.db.close())
        self.db = self.core.db.connection
        self.form = replay.options(self.core, {"start": "2025-12-09"})["defaults"]
        self.params = replay.prepare(self.core, self.form)

    def compute(self):
        return historical_universe_engine.compute(self.core.home / "demo.sqlite3", self.params)

    def keep(self, result):
        return replay.save(self.db, self.params, replay.archive(self.params, result))

    def test_options_only_allow_archived_pools(self):
        self.assertEqual(self.params["pool"], "watch")
        for pool in ("custom", "", None, []):
            with self.assertRaises(ValueError):
                replay.prepare(self.core, dict(self.form, pool=pool, codes=["600519"]))
        forged = dict(self.form, codes=["600519"], growth=not self.core.config["growth"], mode="live")
        self.assertEqual(self.params, replay.prepare(self.core, forged))
        self.core.switch("live")
        empty = replay.options(self.core, {})
        self.assertEqual((empty["first"], empty["last"], empty["runs"]), ("", "", []))
        with self.assertRaisesRegex(ValueError, "暂无"):
            replay.prepare(self.core, self.form)

    def test_evidence_frozen_across_change_switch_and_reopen(self):
        key = self.keep(self.compute())
        query = dict(id=key, day="2025-12-10", code="600519", filter="signalChanged")
        page = replay.page(self.db, query)
        (row,) = page["rows"]
        self.assertEqual((row["version"], row["latestVersion"]), (1, 2))
        self.assertEqual((row["close"], row["latestClose"]), (1449, 1456.09))
        self.assertEqual((row["matched"], row["corrected"], row["current"]), (False, True, True))
        report = replay.report(self.db, key)
        self.assertEqual(report["params"], self.params)
        self.assertEqual(report["run"]["signals"], report["summary"]["matched"])
        self.core.mutate("watch", dict(code="600519", group="黑名单"))
        self.assertEqual(replay.page(self.db, query), page)
        self.core.switch("live")
        with self.assertRaisesRegex(ValueError, "当前行情库"):
            replay.report(self.core.db.connection, key)
        self.core.switch("demo")
        db = self.core.db.connection
        self.assertEqual(replay.recent(db)[0]["id"], key)
        self.assertEqual(replay.report(db, key), report)
        self.assertEqual(replay.page(db, query), page)

    def test_paging_and_filter_counts(self):
        result = self.compute()
        key = self.keep(result)
        for kind in ("all", "matched", "missing", "memberChanged", "revised", "late", "signalChanged"):
            page = replay.page(self.db, dict(id=key, filter=kind))
            expected = [r for r in result["rows"] if kind == "all" or r[kind]]
            self.assertEqual(page["total"], len(expected))
            rows = []
            for number in range(1, page["pages"] + 1):
                batch = replay.page(self.db, dict(id=key, page=number, filter=kind))
                self.assertLessEqual(len(batch["rows"]), 20)
                rows.extend(batch["rows"])
            self.assertEqual(rows, expected)
        for bad in (
            {"id": True},
            {"page": 0},
            {"code": "600"},
            {"day": "2025-02-29"},
            {"filter": "other"},
        ):
            with self.assertRaises(ValueError):
                replay.page(self.db, {"id": key, **bad})

    def test_no_pool_is_reported_separately_from_failed_conditions(self):
        c = self.core
        c.switch("live")
        c.save_bars("600519", demo.history("600519")[-10:], source="临时数据")
        p = replay.prepare(c, dict(self.form, pool="local"))
        result = historical_universe_engine.compute(c.home / "live.sqlite3", p)
        self.assertEqual(result["summary"]["missingDays"], p["dayCount"])
        self.assertIsNone(result["summary"]["coveragePct"])
        self.assertEqual(result["run"]["signals"], 0)
        key = replay.save(c.db.connection, p, replay.archive(p, result))
        missing = replay.page(c.db.connection, dict(id=key, filter="missing"))
        self.assertEqual(missing["total"], p["dayCount"])
        self.assertTrue(all(r["member"] is None and r["matched"] is None for r in missing["rows"]))

    def test_validation_and_atomic_save(self):
        result = self.compute()
        p = self.params
        for invalid in (
            dict(result, days=result["days"][:-1]),
            dict(result, rows=result["rows"][:-1]),
            dict(result, params=dict(p, pool="other")),
            dict(result, run=dict(result["run"], signals=-1)),
        ):
            with self.assertRaisesRegex(ValueError, "不完整"):
                replay.archive(p, invalid)
        cancel = Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            replay.archive(p, result, cancel)
        packed = replay.archive(p, result)
        packed[-1][-1] = packed[-1][0]
        with self.assertRaises(sqlite3.IntegrityError):
            replay.save(self.db, p, packed)
        self.assertEqual(replay.recent(self.db), [])
        self.assertFalse(self.db.execute("SELECT 1 FROM replay32_rows").fetchone())

    def test_damaged_report_and_evidence_do_not_silently_truncate(self):
        key = self.keep(self.compute())
        for sql, read in [
            ("UPDATE replay32_runs SET payload=x'00'", lambda: replay.report(self.db, key)),
            ("UPDATE replay32_rows SET marks=x'00'", lambda: replay.page(self.db, dict(id=key))),
            ("UPDATE replay32_rows SET payload=x'00'", lambda: replay.page(self.db, dict(id=key))),
            (
                "DELETE FROM replay32_rows WHERE day='2025-12-10'",
                lambda: replay.page(self.db, dict(id=key)),
            ),
        ]:
            self.db.execute(sql)
            with self.assertRaisesRegex(ValueError, "不完整"):
                read()
            self.db.rollback()

    def test_desk_cancellation_stale_results_progress_and_retry(self):
        services = Mock()
        services.scanner_active.return_value = False
        b = SimpleNamespace(
            core=self.core, jobs={"refresh30": Event()}, services=services, send=Mock(), hub=Mock()
        )
        desk = replay.Desk(b)
        with self.assertRaisesRegex(ValueError, "请等待"):
            desk.request("runReplay32", self.form)
        b.jobs.clear()

        def launch(job, fn):
            b.jobs[job] = Event()
            return fn

        b.hub.run.side_effect = launch
        desk.request("runReplay32", self.form)
        first = b.jobs[replay.JOB]
        desk.receive(replay.JOB, "progress", "准备", first)
        b.send.assert_called_once_with(replayProgress32="准备")
        desk.request("stopReplay32", {})
        self.assertTrue(first.is_set())
        desk.receive(replay.JOB, "done", None, first)
        self.assertNotIn("replayId32", b.send.call_args.kwargs)
        fn = desk.request("runReplay32", self.form)
        token = b.jobs[replay.JOB]
        desk.receive(replay.JOB, "done", None, first)
        self.assertIs(b.jobs[replay.JOB], token)
        data = fn(token, Mock())
        desk.receive(replay.JOB, "done", data, token)
        key = b.send.call_args.kwargs["replayId32"]
        self.assertEqual(desk.request("reportReplay32", dict(id=key))["params"], self.params)
        self.assertFalse(b.jobs)
        desk.request("runReplay32", self.form)
        self.core.switch("live")
        desk.receive(replay.JOB, "done", data, b.jobs[replay.JOB])
        self.assertFalse(replay.recent(self.core.db.connection))
        self.assertNotIn("replayId32", b.send.call_args.kwargs)
