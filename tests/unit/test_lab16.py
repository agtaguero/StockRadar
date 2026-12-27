"""End-to-end checks for the V1.6 research workspace, using a temporary demo database."""

import json
import sqlite3
import tempfile
import threading
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import backtest_service as service16
from radar.app import core
from radar.backtest import daily as lab16
from radar.backtest import daily_account as paper16
from radar.market import demo, maintenance
from radar.strategy import ranking as screen15


class Lab(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.c = c = core.Core(folder.name)
        self.addCleanup(lambda: self.c.db.close())
        self.db = c.db.connection
        self.path = c.home / "demo.sqlite3"
        self.options = lab16.options(c)
        self.params = dict(
            self.options["defaults"],
            codes="300308，002463 300308",
            pool="custom",
            start="2025-08-11",
            end="2025-08-20",
            maxPositions=1,
            strategies=["竞价异动", "放量突破"],
            holdingDays=1,
        )

    def prepare(self, **values):
        return lab16.parameters(self.c, {**self.params, **values})

    def batch(self, **values):
        p = self.prepare(**values)
        rows = lab16.compute(self.path, p, threading.Event(), lambda s: None)
        key = lab16.save(self.db, p, rows)
        return lab16.batch(self.db, key)

    def freeze(self):
        code, day = "300308", "2025-08-12"
        bars = demo.history(code)
        i = next(i for i, b in enumerate(bars) if b["date"] == day)
        q = dict(self.c.q[code], **bars[i])
        q.update(price=q["close"], prev=bars[i - 1]["close"], time=day + " 15:00:00")
        result = screen15.build(
            self.path,
            [q],
            "demo",
            dict(self.c.config, minScore=75, growth=True),
            set(),
            self.c.weights15,
            {},
            core.now(),
            scope={code: "scored"},
            day=day,
        )
        self.assertTrue(result.info["saved"])

    def test_options_and_validation(self):
        self.assertEqual(len(self.options["allStrategies"]), 12)
        self.assertEqual(self.options["defaults"]["start"], demo.history("000001")[59]["date"])
        p = self.prepare()
        self.assertEqual(p["codes"], ["300308", "002463"])
        self.assertEqual(p["strategies"], ["放量突破", "竞价异动"])
        for kw in [
            dict(strategies=[]),
            dict(strategies=["伪策略"]),
            dict(end="2025-08-16"),
            dict(end=self.params["start"]),
            dict(start="2025-02-30"),
            dict(start="2023-08-10"),
            dict(end="9999-01-01"),
            dict(codes="000001,000001x"),
            dict(capital=12.003),
            dict(maxPositions=0),
            dict(holdingDays=1.5),
            dict(stopLoss=float("nan")),
            dict(minScore=74),
            dict(split="false"),
            dict(source="journal", pool="archive"),
        ]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.prepare(**kw)
        self.c.db.watch("002463", "黑名单", "测试")
        self.assertNotIn("002463", self.prepare(pool="local")["codes"])
        with self.assertRaisesRegex(ValueError, "黑名单"):
            self.prepare()

    def test_history_is_independent_or_merged_and_persists(self):
        batch = self.batch()
        a, b = batch["items"]
        self.assertGreater(a["filled"], 0)
        self.assertEqual(b["available"], 0)
        self.assertEqual(b["filled"], 0)
        self.assertEqual(len(a["line"]), 8)
        self.assertEqual(a["metrics"]["initial"], b["metrics"]["initial"])
        combined = self.batch(split=False)
        self.assertEqual(len(combined["items"]), 1)
        self.assertEqual(combined["items"][0]["metrics"], a["metrics"])
        self.assertEqual([r["id"] for r in lab16.recent_runs(self.db, combined["id"])], [batch["id"]])
        self.c.switch("live")
        self.assertEqual(lab16.options(self.c)["runs"], [])
        with self.assertRaises(ValueError):
            lab16.report(self.c.db.connection, a["id"])
        self.c.switch("demo")
        self.assertEqual(lab16.batch(self.c.db.connection, batch["id"]), batch)

    def test_frozen_close_is_used_next_day_without_recalculation(self):
        self.freeze()
        args = dict(source="journal", pool="archive", strategies=["放量突破"])
        with patch("radar.strategy.multi_strategy.evaluate", side_effect=AssertionError("不能重算")):
            batch = self.batch(**args)
            r = lab16.report(self.db, batch["items"][0]["id"])
            self.assertEqual(r["info"]["journalDays"], 1)
            independent = self.batch(**dict(args, strategies=["放量突破", "首板突破"]))
            self.assertEqual([row["symbolCount"] for row in independent["items"]], [1, 0])
            self.assertEqual(r["info"]["signalCount"], 1)
            self.assertEqual(r["params"]["weights"], {})
            self.assertEqual([row["date"] for row in r["orders"]], ["2025-08-13", "2025-08-14"])
            self.assertEqual(r["orders"][0]["signalDate"], "2025-08-12")
            self.assertEqual(r["metrics"]["trades"], 1)
            final = self.batch(**args, end="2025-08-12")["items"][0]
            self.assertEqual((final["signalCount"], final["filled"]), (1, 0))
            self.assertIn("末日", lab16.report(self.db, final["id"])["info"]["warnings"][0])
            filtered = self.batch(**args, minScore=91)["items"][0]
            self.assertEqual((filtered["available"], filtered["signalCount"]), (1, 0))
            self.assertEqual(lab16.report(self.db, r["id"]), r)

    def test_export_and_replace_are_atomic(self):
        ids = [s["id"] for s in self.batch()["items"]]
        out = self.path.with_name("报告.zip")
        lab16.export_zip(self.db, ids + ids, out)
        with zipfile.ZipFile(out) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(z.namelist()), 11)
            self.assertEqual(len(z.read("汇总.csv").decode("utf-8-sig").splitlines()), 3)
            for key in ids:
                self.assertEqual(
                    json.loads(z.read(f"{key:04d}/完整报告.json")), lab16.report(self.db, key)
                )
        saved = out.read_bytes()
        with self.assertRaises(ValueError):
            lab16.export_zip(self.db, ids + [999], out)
        with self.assertRaises(ValueError):
            lab16.export_zip(self.db, ids, self.path)
        self.assertEqual(saved, out.read_bytes())
        data = lab16._csv([{"name": " =formula", "value": -12}], {"name": "名称", "value": "值"})
        self.assertIn("' =formula,-12", data.decode("utf-8-sig"))

    def test_incomplete_or_interrupted_batches_leave_no_record(self):
        p = self.prepare()
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            lab16.compute(self.path, p, cancel, lambda _: None)
        with self.assertRaises(ValueError):
            lab16.save(self.db, p, [])
        with self.assertRaises(sqlite3.IntegrityError):
            lab16.save(self.db, p, [("{}", b"ok"), ("{}", None)])
        self.assertEqual(lab16.recent_runs(self.db), [])
        self.assertEqual(self.db.execute("select count(*) from lab16_results").fetchone()[0], 0)

    def test_restore_includes_reports_positions_and_pending_orders(self):
        def paper(op="paper16", **kw):
            return paper16.request(self.c.db.connection, "demo", op, kw)

        batch = self.batch()
        report = lab16.report(self.db, batch["items"][0]["id"])
        paper("openPaper16", name="测试备份", capital=100000)
        paper("orderPaper16", account=1, side="buy", code="000001", qty=300)
        paper("stepPaper16", account=1, days=1)
        paper("orderPaper16", account=1, side="sell", code="000001", qty=100)
        before = paper()
        self.assertEqual(len(before["trades"]), 1)
        self.assertEqual(before["summary"]["pending"], 1)
        backup = maintenance.create_backup(self.c.home, "demo")
        self.batch(split=False)
        paper("stepPaper16", account=1, days=1)
        self.assertEqual(len(paper()["trades"]), 2)
        self.c.db.close()
        maintenance.restore_backup(self.c.home, "demo", backup.name)
        self.c.switch("demo")
        restored = self.c.db.connection
        self.assertEqual(paper(), before)
        self.assertEqual(lab16.report(restored, report["id"]), report)
        self.assertEqual(len(lab16.recent_runs(restored)), 1)
        self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertFalse(restored.execute("PRAGMA foreign_key_check").fetchall())
        paper("stepPaper16", account=1, days=1)
        self.assertEqual(len(paper()["trades"]), 2)

    def test_late_cancellation_before_ui_commit(self):
        events = []
        bridge = SimpleNamespace(
            jobs={},
            core=self.c,
            services=SimpleNamespace(thread_map={}),
            send=Mock(),
            received=SimpleNamespace(emit=events.append),
        )
        api = service16.Service(bridge)
        api.request("run16", self.params)
        with self.assertRaises(ValueError):
            api.request("run16", self.params)
        worker = bridge.services.thread_map[service16.JOB]
        worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(events[-1][2], "ready")
        api.request("cancel16", {})
        for _, token, name, value in events:
            api.receive(name, value, token)
        self.assertTrue(bridge.send.call_args.kwargs["labCancelled"])
        self.assertEqual(bridge.jobs, {})
        self.assertEqual(api.request("runs16", {})["runs"], [])


if __name__ == "__main__":
    unittest.main()
