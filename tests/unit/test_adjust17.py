"""Corporate action fixtures are synthetic. No exchange requests or user files."""

import copy
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from radar.base.data_access import LibraryAccess
from radar.market import chart_adjustments as adj
from radar.market import quotes as feeds

CODE = "600519"
CSV = "kind,date,cash,bonus,transfer,resume,source\n"
BARS = [
    dict(date=d, open=v, high=v + 1, low=v - 1, close=v, volume=1000, amount=10500, finalized=True)
    for d, v in [("2025-06-24", 9), ("2025-06-25", 10), ("2025-06-26", 5), ("2025-06-27", 6)]
]
FACTOR = """var sh600519hfq={"total":3,"data":[
  {"d":"2025-06-26","f":"2"},{"d":"2000-01-04","f":"1"},{"d":"1900-01-01","f":"1"}]}
  /* comment */"""
BONUS = """(600519)分红配股<table id="sharebonus_1">每10股 送股 转增 派息 除权除息日
<tbody><tr><td>2025-06-23</td><td>3</td><td>5</td><td>10</td><td>实施</td>
<td>2025-06-26</td><td>2025-06-25</td></tr>
<tr><td>2025-01-12</td><td>0</td><td>0</td><td>5</td><td>预案</td>
<td>2025-06-24</td><td>2025-06-23</td></tr></tbody></table>"""
PROFILE = """(600519)公司资料 上市日期：</td><td><a>2000-01-04</a></td>"""


class AdjustmentTest(unittest.TestCase):
    def setUp(self):
        db = self.db = sqlite3.connect(":memory:")
        adj.setup(db)
        self.addCleanup(db.close)
        self.raw = copy.deepcopy(BARS)
        self.core = SimpleNamespace(
            q={CODE: {}}, db=LibraryAccess(db), detail=lambda c: {"bars": self.raw}
        )

    def req(self, op="adjust17", **kwargs):
        return adj.request(self.core, op, dict(code=CODE, **kwargs))

    def test_online_projection_and_no_double_dividend(self):
        with patch.object(feeds, "get_text", side_effect=[FACTOR, BONUS, PROFILE]):
            adj.save_online(self.db, adj.fetch(CODE))
        view = self.req(mode="qfq")
        self.assertEqual(len(view["events"]), 2)
        self.assertEqual(view["estimated"], [])
        self.assertEqual(view["anchor"], "2025-06-27")
        self.assertEqual(view["bars"][1]["close"], 5)
        self.assertEqual(view["bars"][2]["close"], 5)
        self.assertEqual(view["bars"][1]["high"], 5.5)
        self.assertEqual(view["bars"][1]["volume"], 1000)
        self.assertEqual(view["bars"][1]["amount"], 10500)
        back = self.req(mode="hfq")
        self.assertEqual(back["anchor"], "2000-01-04")
        self.assertEqual(back["bars"][2]["low"], 8)
        self.assertEqual(back["bars"][3]["close"], 12)
        self.assertEqual(self.raw, BARS)
        self.assertNotIn("bars", self.req())

    def test_manual_actions_are_scoped_and_reversible(self):
        text = (
            CSV
            + '分红送转,2025-06-26,10,3,5,,"模拟,说明"\n停牌,2025-07-01,,,,2025-07-02,说明\n上市,2020-01-02,,,,,说明'
        )
        self.req("importActions17", csv=text)
        self.req("importActions17", csv=text)
        a = self.req(mode="qfq")
        self.assertEqual(len(a["events"]), 3)
        self.assertEqual(a["estimated"], ["2025-06-26"])
        self.assertAlmostEqual(a["bars"][1]["close"], 5)
        self.assertEqual(self.req(mode="hfq")["bars"][2]["close"], 10)
        self.assertEqual(adj.records(self.db, "000001")["events"], [])
        self.req("deleteAction17", kind="分红送转", date="2025-06-26")
        with self.assertRaisesRegex(ValueError, "暂无"):
            self.req(mode="hfq")

    def test_no_lookahead_or_gap_filling(self):
        a = dict(kind="分红送转", date="2025-06-26", cash=1, bonus=0, transfer=0)
        factors = {"2000-01-04": 1, "2025-06-26": 2}
        view = adj.project(BARS[:2], factors, [a], "qfq")
        self.assertEqual(view["bars"], BARS[:2])
        with self.assertRaisesRegex(ValueError, "前收盘"):
            adj.project(BARS[::2], {}, [a], "hfq")
        with self.assertRaisesRegex(ValueError, "前收盘"):
            adj.project([BARS[0], dict(BARS[1], finalized=False), BARS[2]], {}, [a], "hfq")
        with self.assertRaisesRegex(ValueError, "起点"):
            adj.project(BARS, {"2025-06-26": 1}, [], "hfq")

    def test_csv_rejects_entire_invalid_batch(self):
        first = "上市,2000-02-01,,,,,模拟\n"
        for bad in [
            first,
            "停牌,2025-06-26,,,,2025-06-25,错误",
            "分红送转,2025-06-25,NaN,,,,示例",
            "分红送转,2025-06-25,1,,,,",
            "分红送转,2025-06-28,1,,,,周末",
            "停牌,2025-02-30,,,,,日期异常",
        ]:
            with self.subTest(row=bad), self.assertRaises(ValueError):
                adj.import_actions(self.db, CODE, CSV + first + bad)
            self.assertEqual(self.req()["events"], [])

    def test_corrupt_feed_keeps_cache(self):
        with patch.object(feeds, "get_text", side_effect=[FACTOR, BONUS, PROFILE]):
            adj.save_online(self.db, adj.fetch(CODE))
        before = self.req()
        with patch.object(feeds, "get_text", side_effect=["bad", feeds.FeedError("offline"), PROFILE]):
            result = adj.fetch(CODE)
        self.assertEqual(len(result["errors"]), 2)
        adj.save_online(self.db, result)
        self.assertEqual(self.req()["factors"], before["factors"])
        self.assertEqual(self.req()["events"], before["events"])
        with (
            patch.object(feeds, "get_text", side_effect=feeds.FeedError("offline")),
            self.assertRaises(feeds.FeedError),
        ):
            adj.fetch(CODE)

    def test_bad_factor_documents(self):
        for text in [
            FACTOR.replace("sh600519", "sz000001"),
            FACTOR.replace('"2"', '"NaN"'),
            FACTOR.replace('":3', '":8'),
            FACTOR.replace("2000-01-04", "2025-06-26"),
            FACTOR.replace('"2"', '"0"'),
            FACTOR.replace("hfq", "qfq"),
        ]:
            with self.subTest(sample=text), self.assertRaises(ValueError):
                adj.parse_factors(text, CODE)
        for code in ["sh000001", "600519&x=1", "123456"]:
            with self.assertRaises(ValueError):
                adj.fetch(code)
