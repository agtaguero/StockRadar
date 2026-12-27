"""End-to-end checks for the local review desk without a GUI or live requests."""

import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import review_service as service20
from radar.app.core import Core
from radar.backtest import screening_service as workbench15
from radar.backtest import validation as validation20
from radar.research import review_archive as review20
from tests.support.file_permissions45 import assert_private


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.c = Core(self.root / "profile")
        self.addCleanup(lambda: self.c.db.close())
        self.db = self.c.db.connection
        self.b = SimpleNamespace(
            core=self.c, services=SimpleNamespace(record_error=Mock()), hub=Mock(), send=Mock(), jobs={}
        )
        self.multi = self.b.services.multi = workbench15.Workbench(self.b)
        self.desk = service20.Desk(self.b)
        self.ask = self.desk.request

    def test_query_topic_ambiguity_and_limit(self):
        for query, topic in [
            ("持仓风险", "risk"),
            ("交易日志", "trades"),
            ("板块轮动", "sectors"),
            ("波段", "swing"),
        ]:
            self.assertEqual(review20.resolve(self.c, query), ([], topic))
        x, y = self.c.q["600519"], self.c.q["000001"]
        text = "比较" + x["name"] + " 和 000001 600519"
        self.assertEqual(review20.resolve(self.c, text), (["600519", "000001"], "stocks"))
        x["initials"] = y["initials"] = "ZZTEST"
        for q in ("ZZtest", None, "", "000001 600519 601899", "000000", "?", "x" * 161):
            with self.subTest(q=q), self.assertRaises(ValueError):
                review20.resolve(self.c, q)

    def test_report_pending_without_advancing_account_or_alerts(self):
        self.multi.request = Mock(return_value=dict(busy=True, progress="排队"))
        self.c.db.position("600519", 100, 200)
        before = list(self.db.iterdump())
        data = self.ask("review20", {})
        self.assertTrue(data["busy"])
        self.assertEqual(data["progress"], "排队")
        self.assertEqual(data["report"]["market"]["count"], 48)
        self.assertEqual(data["report"]["market"]["short"], [])
        self.assertEqual(list(self.db.iterdump()), before)
        self.ask("review20", dict(noRank=True))
        self.multi.request.assert_called_once_with("picks15", {})

    def test_export_frozen_report_notes_inert_and_private(self):
        data = self.ask("review20", dict(noRank=True))
        report = data["report"]
        note = '我的笔记\n<img src="image">\n![link](file)'
        params = dict(ticket=data["ticket"], note=note)
        key = self.ask("saveReview20", params)["saved"]
        self.assertEqual(key, self.ask("saveReview20", params)["saved"])
        self.c.q.clear()
        saved = self.ask("readReview20", dict(id=key))
        self.assertEqual(saved["report"]["market"], report["market"])
        self.assertEqual(saved["report"]["note"], note)
        self.assertNotIn("note", report)
        dest = self.root / "report.md"
        self.desk.export("exportReview20", params, dest)
        text = dest.read_text()
        self.assertIn("我的笔记", text)
        self.assertNotIn("<img", text)
        self.assertNotIn("![link]", text)
        assert_private(self, dest)
        for path in (self.c.home / "report.md", self.root / "out.txt"):
            with self.assertRaises(ValueError):
                self.desk.export("exportReview20", params, path)
        with self.assertRaises(ValueError):
            self.ask("saveReview20", dict(params, note="字" * 2001))

    def test_archive_page_delete_and_integrity(self):
        r = self.ask("review20", {"query": "600519 000001"})["report"]
        self.assertTrue(r["comparable"])
        self.assertIn("600519", review20.markdown(r))
        ids = [review20.save(self.db, dict(r, note=str(i))) for i in range(33)]
        page = review20.archive(self.db)
        self.assertTrue(page["more"])
        page2 = review20.archive(self.db, page["items"][-1]["id"])
        self.assertFalse(page2["more"])
        self.assertEqual([item["id"] for item in page["items"] + page2["items"]], ids[::-1])
        self.ask("deleteReview20", dict(id=ids[-1]))
        self.assertGreater(review20.save(self.db, r), ids[-1])
        self.db.execute("UPDATE reviews20 SET payload='{}' WHERE id=?", (ids[0],))
        for k in (ids[0], ids[-1], True, -1, 2**63, "0 OR 1"):
            with self.subTest(k=k), self.assertRaises(ValueError):
                review20.read(self.db, k)

    def test_live_empty_and_mode_isolated(self):
        t = self.ask("review20", dict(query="600519"))["ticket"]
        self.ask("saveReview20", dict(ticket=t))
        self.c.switch("live")
        self.assertFalse(self.ask("history20", {})["items"])
        reply = self.ask("review20", {})
        self.assertFalse(reply["report"]["day"])
        for ticket in (t, reply["ticket"], "invalid"):
            with self.assertRaises(ValueError):
                self.ask("saveReview20", dict(ticket=ticket))
        self.c.switch("demo")
        self.assertEqual(len(self.ask("history20", {})["items"]), 1)

    def test_explain_is_opt_in_uses_only_public_fields(self):
        report = self.ask("review20", dict(noRank=True))["report"]
        for field in ("risk", "ledger", "plans", "validation", "note"):
            report[field] = "不应发送"
        params = dict(
            ticket=self.desk._remember(report, "market")["ticket"], model="local", question="行情如何"
        )
        with self.assertRaises(ValueError):
            self.ask("explain20", params)
        self.b.hub.run.assert_not_called()
        self.desk.receive(service20.MODEL, "ready", dict(models20=["local"]), Event())
        self.ask("explain20", params)
        with patch("radar.ai.ollama.explain", return_value="回答") as explain:
            work = self.b.hub.run.call_args.args[1]
            self.assertEqual(work(Event(), None)["ticket20"], params["ticket"])
            self.assertNotIn("不应发送", explain.call_args.args[2])
            self.assertIn("有效样本", explain.call_args.args[2])

    def test_validation_job_cancel_error_and_persist(self):
        name = service20.CHECK
        params = self.ask("validation20", {})["defaults"]
        self.assertEqual((params["trainPct"], params["folds"]), (60, 2))
        params.update(pool="custom", codes=["300308"], strategies=["放量突破"])
        for event in ("cancel", "error", "ready"):
            self.ask("validate20", params)
            token = self.b.jobs[name] = Event()
            with self.assertRaises(ValueError):
                self.ask("validate20", params)
            self.desk.receive(name, "progress", "进度", token)
            self.assertEqual(self.desk.progress, "进度")
            result = "失败"
            if event == "cancel":
                self.ask("stopValidation20", {})
                self.assertTrue(token.is_set())
            if event == "ready":
                work = self.b.hub.run.call_args.args[1]
                result = work(token, Mock())
            self.desk.receive(name, event, result, token)
            self.assertNotIn(name, self.b.jobs)
            self.assertEqual(len(validation20.recent(self.db)), int(event == "ready"))
        self.b.services.record_error.assert_called_once_with("失败")
        self.assertIn("validationId", self.b.send.call_args.kwargs)
