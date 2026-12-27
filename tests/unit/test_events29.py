"""Read-only offline fixtures for local event review, storage, and public announcement lookup."""

import json
import sqlite3
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.base.data_access import LibraryAccess
from radar.market import cninfo as news29
from radar.market import event_review as events29


class Analysis(unittest.TestCase):
    def analyze(self, title, body=""):
        return events29.analyze(dict(title=title, body=body, kind="新闻"))

    def test_traceable_mixed_evidence_and_extract(self):
        body = "董事会保证信息披露真实、准确。公司已中标新项目。股东计划减持。交付条款尚待签订。"
        report = self.analyze("中标与股东减持", body)
        self.assertEqual(report["direction"], "多空并存")
        self.assertEqual({a["side"] for a in report["impacts"]}, {"利好", "利空"})
        self.assertLessEqual(len(report["summary"]), 3)
        for s in report["summary"]:
            self.assertIn(s, body)
        for item in report["impacts"]:
            self.assertEqual(item["where"], "正文")
            self.assertIn(item["word"], item["evidence"])
            self.assertIn(item["evidence"], body)
        self.assertTrue(any("条件" in row for row in report["risks"]))

    def test_title_is_not_an_abstract(self):
        r = self.analyze("关于董事会决议的公告")
        self.assertEqual(r["summary"], [])
        self.assertEqual(r["direction"], "方向待核实")
        self.assertIn("仅有标题", r["risks"][0])
        self.assertEqual(r["topics"][0]["label"], "治理与披露")

    def test_negative_and_corrected_reports(self):
        for title, body in (
            ("公司中标", "本公司未中标。"),
            ("业绩预增传闻", "澄清称报道不实。"),
            ("回购计划", "决定终止股份回购。"),
            ("补充公告", "未收到立案调查通知。"),
            ("中标公告", "该中标结果无效。"),
            ("减持计划", "股东并未减持。"),
            ("增持计划已取消", ""),
            ("业绩公告", "净利润同比增长-5%"),
        ):
            with self.subTest(title=title):
                self.assertFalse(self.analyze(title, body)["impacts"])

    def test_topics(self):
        for key in (
            "中标新项目",
            "净利润同比增长",
            "营业收入增加",
            "扭亏为盈",
            "预增",
            "获批创新药",
            "撤销风险警示",
            "推出股份回购方案",
            "向股东派发现金红利",
        ):
            with self.subTest(key=key):
                self.assertEqual(self.analyze(key)["direction"], "潜在利好")
        for key in (
            "立案调查",
            "减持计划",
            "预计业绩下滑",
            "净利润同比减少",
            "终止收购",
            "合同终止",
            "破产清算",
            "产品召回",
            "不派发现金红利",
        ):
            with self.subTest(key=key):
                self.assertEqual(self.analyze(key)["direction"], "潜在利空")
        for key, label in (("关税政策调整", "行业与政策"), ("拟发行可转债", "融资与债务")):
            self.assertEqual(self.analyze(key)["topics"][0]["label"], label)

    def test_limits(self):
        for args in (
            {"title": ""},
            {"title": False},
            {"body": "a" * 30001},
            {"source": "a\0z"},
            {"title": "a\ud800"},
            {"date": "2025-02-29"},
            {"kind": "其它"},
            {"code": "12345x"},
        ):
            with self.assertRaises(ValueError):
                events29.analyze({"title": "报告", **args})
        r = self.analyze("业绩预告", "甲" * 27000 + "净利润预计增长30%。")
        self.assertIn("净利润预计增长30%", r["summary"][0])
        self.assertLess(len(r["summary"][0]), 150)

    def test_prompt_constraints(self):
        s = events29.instructions()
        for key in ("指令", "原文短句", "新数字", "不能核验", "纯文本", "推断", "仅有标题"):
            self.assertIn(key, s)


class Storage(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        self.db = db
        self.core = SimpleNamespace(db=LibraryAccess(db), mode="demo")
        events29.setup(db)
        self.b = SimpleNamespace(core=self.core, jobs={}, hub=Mock(), send=Mock())
        self.desk = events29.Desk(self.b)

    def test_pagination_reopen_delete(self):
        req = self.desk.request
        for n in range(13):
            saved = req(
                "eventSave29",
                dict(title=f"样本 {n}", sample=True, body="股东减持", analysis="不存储模型输出"),
            )
        events29.setup(self.db)
        self.assertEqual(len(req("events29", {})["rows"]), 12)
        self.assertEqual(req("events29", {"page": 2})["rows"][0]["title"], "样本 0")
        restored = req("eventOpen29", saved)
        self.assertEqual(restored["result"]["direction"], "潜在利空")
        self.assertTrue(restored["result"]["material"]["sample"])
        self.assertNotIn("模型输出", json.dumps(restored, ensure_ascii=False))
        req("eventDelete29", saved)
        self.assertEqual(req("events29", {})["total"], 12)
        for arg in (saved, {"id": True}, {"id": "1 OR 1"}):
            with self.assertRaises(ValueError):
                req("eventOpen29", arg)

    def test_demo_live_and_cancellation(self):
        request = self.desk.request
        job = events29.JOB
        with self.assertRaises(ValueError):
            request(job, dict(code="000001"))
        self.core.mode = "live"
        with self.assertRaises(ValueError):
            request(job, dict(code="1&stock=600000"))
        self.b.hub.run.assert_not_called()
        request(job, dict(code="000001"))
        self.b.hub.run.assert_called_once()
        token = self.b.jobs[job] = Event()
        self.desk.receive(job, "done", dict(code="旧任务"), Event())
        self.b.send.assert_not_called()
        request("eventStop29", {})
        self.assertTrue(token.is_set())
        self.desk.receive(job, "done", {"rows": [{}]}, token)
        self.assertIn("已停止", self.b.send.call_args.kwargs["eventResult29"]["error"])
        self.assertNotIn(job, self.b.jobs)
        with self.assertRaises(ValueError):
            request(job, dict(code="600519"))


class CNInfo(unittest.TestCase):
    def setUp(self):
        self.entry = dict(
            secCode="000001",
            secName="示例",
            orgId="gssz0000001",
            announcementId="1225675080",
            announcementTime=1794931200000,
            announcementTitle="发行公告",
        )
        self.catalog = {"stockList": [dict(code="000001", category="A股", orgId="gssz0000001")]}
        self.mock = patch.object(news29, "_directory", {})
        self.mock.start()
        self.addCleanup(self.mock.stop)
        self.expiry = patch.object(news29, "_expires", 0)
        self.expiry.start()
        self.addCleanup(self.expiry.stop)

    def test_lookup_strict_origin_and_code(self):
        entries = [
            self.entry,
            self.entry,
            dict(self.entry, secCode="000002"),
            dict(self.entry, announcementId="bad"),
        ]
        with patch.object(
            news29, "_load", side_effect=[self.catalog, {"announcements": entries}]
        ) as load:
            r = news29.lookup("000001", Event())
        self.assertEqual(len(r["rows"]), 1)
        item = r["rows"][0]
        self.assertEqual(item["date"], "2026-11-18")
        self.assertIn("巨潮资讯", item["source"])
        self.assertEqual(item["body"], "")
        self.assertEqual(load.call_args.args[1]["stock"], "000001,gssz0000001")
        with self.assertRaises(ValueError):
            news29._parse([dict(self.entry, orgId="different")], "000001", "gssz0000001")

    def test_no_request_after_cancel_or_invalid_code(self):
        e = Event()
        with patch.object(news29, "_load") as load:
            with self.assertRaises(ValueError):
                news29.lookup("000001&other=foo", e)
            e.set()
            self.assertEqual(news29.lookup("000001", e), {})
            load.assert_not_called()

    def test_transport_sanitized_errors(self):
        with patch.object(news29, "build_opener") as opener:
            opener.return_value.open.side_effect = OSError("private error")
            with self.assertRaises(RuntimeError) as err:
                news29._load("data/szse_stock.json")
        self.assertNotIn("private", str(err.exception))
        self.assertIsNone(
            news29._NoRedirect().redirect_request(None, None, 302, None, None, "http://invalid/")
        )
