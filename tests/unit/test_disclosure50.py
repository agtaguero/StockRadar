"""Public report amounts travel with their own disclosure; CSV and scoring stay unchanged."""

import json
import unittest
from threading import Event
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.market import fundamentals as finance28
from radar.market import inputs as research50
from radar.market import quarter_comparison as annual50
from radar.market import quotes as feeds
from radar.market import statements as statements28
from radar.market.snapshots import dump
from radar.research import selection as recommend50
from tests.unit import test_cloud50 as cloud
from tests.unit import test_daily50 as daily

CODE = cloud.FIRST
PERIOD = "2026-09-30"
WHEN = "2026-10-26"
STAMP = "2026-12-11 16:00:00"


def filing(**updates):
    row = dict(
        SECURITY_CODE=CODE,
        SECURITY_NAME_ABBR="示例证券",
        REPORT_DATE=PERIOD,
        CURRENCY="CNY",
        NOTICE_DATE=WHEN,
        ROEJQ=16.3,
        TOTALOPERATEREVETZ=7.5,
        PARENTNETPROFITTZ=20.1,
        NETCASH_OPERATE_PK=8e8,
        TOTALOPERATEREVE="50501234567.89",
        PARENTNETPROFIT=6e9,
        KCFJCXSYJLR=-3.5e8,
        KCFJCXSYJLRTZ=-131.09,
        EPSJB=0,
        BPS=7.52,
    )
    row.update(updates)
    return row


def parse(**updates):
    return statements28._public("report", filing(**updates), STAMP)


class Original(unittest.TestCase):
    def test_same_batch_does_not_change_csv(self):
        result = dict(success=True, result=dict(data=[filing()]))
        with patch.object(feeds, "get_text", return_value=json.dumps(result)) as fetch:
            (stock,) = research50.period_reports([CODE], PERIOD)
        self.assertEqual(fetch.call_count, 1)
        columns = parse_qs(urlsplit(fetch.call_args.args[0]).query)["columns"][0].split(",")
        for _, field in statements28.REPORT_EXTRA.values():
            self.assertEqual(columns.count(field), 1)
        self.assertEqual(stock["revenue"], 50501234567.89)
        self.assertEqual(stock["coreProfit"], -350000000)
        self.assertEqual(stock["basicEps"], 0)
        self.assertEqual(stock["bookPerShare"], 7.52)
        self.assertEqual(len(statements28.FIELDS["report"]), 6)
        self.assertNotIn("归母净利润(元)", statements28.header("report"))

    def test_bad_extra_is_absent_not_a_zero_and_preserves_the_core(self):
        stock = parse(
            KCFJCXSYJLR="--", TOTALOPERATEREVE=True, BPS="inf", EPSJB=10**10, KCFJCXSYJLRTZ=float("nan")
        )
        self.assertEqual(statements28.supplement(stock), dict(parentProfit=6e9))
        self.assertEqual(stock["roe"], 16.3)
        self.assertEqual(statements28.supplement(dict(stock, source="CSV · 自填")), {})
        self.assertEqual(statements28.supplement(dict(stock, parentProfit=True)), {})
        with self.assertRaises(ValueError):
            parse(CURRENCY="USD")

    def test_same_selection_and_explicit_disclosure(self):
        row = parse()
        old = {k: v for k, v in row.items() if k not in statements28.REPORT_EXTRA}
        q = daily.quote(CODE)
        pick = recommend50.long(q, {"report": row})
        self.assertIsNotNone(pick)
        self.assertEqual(pick, recommend50.long(q, {"report": old}))
        current = annual50._cut(row, daily.DATE, daily.D)
        self.assertEqual(current["coreGrowth"], -131.09)
        self.assertEqual(current["notice"], WHEN)
        self.assertNotIn("basicEps", annual50._cut(old, daily.DATE, daily.D))
        self.assertIsNone(annual50._cut(dict(row, notice="2026-12-15"), daily.DATE, daily.D))

    def test_revisions_do_not_mix_or_borrow_values(self):
        rows = {CODE: {}}
        for stock in [parse(), parse(NOTICE_DATE="2026-12-01", KCFJCXSYJLR=None, ROEJQ=None), parse()]:
            research50.merge_finance(rows, {CODE: dict(report=stock)}, cloud.at())
        latest = rows[CODE]
        self.assertNotIn("coreProfitYi", latest)
        self.assertNotIn("roe", latest)
        self.assertEqual(latest["reportPublished"], "2026-12-01")
        self.assertEqual(latest["parentProfitYi"], 60)

    def test_dated_cloud_evidence_and_conversions(self):
        t = cloud.at()
        rows = {CODE: {}}
        research50.merge_finance(rows, {CODE: dict(report=parse())}, t)
        p = pilot50.decision_message(paper50.new({}, {}, t), {CODE: cloud.quote(t)}, t, rows)
        r = p["rows"][0]
        self.assertEqual(r["reportPublished"], WHEN)
        self.assertEqual(r["revenueYi"], 505.0123456789)
        self.assertEqual(r["basicEps"], 0)
        self.assertNotIn("revenue", r)
        self.assertFalse(set(research50.DISCLOSURE_UNITS) & set(decision_protocol.SCOUT_UNITS))
        idea = cloud.decision()
        order = idea["orders"][0]
        order.update(
            basis=["coreProfitYi", "parentProfitYi", "coreGrowth", "basicEps"],
            why="归母净利润60亿，扣非净利-35000万元，扣非净利润同比下降131.09%，基本每股收益0元",
        )
        parsed = decision_protocol.parse(dump(idea), "decide", p)
        for fact in parsed["orders"][0]["evidence"]:
            self.assertEqual(fact["asof"], PERIOD)
            self.assertEqual(fact["published"], WHEN)
        for why in (
            "扣非归母净利润为正",
            "归母净利润为-3.5亿",
            "扣非归母净利润60亿",
            "基本每股收益为7.52元",
            "扣非净利润同比增长20.1%",
            "扣非归母净利润同比下滑11%",
            "营收增长率70%",
            "归母净利润增长60亿元",
        ):
            order["why"] = why
            with self.assertRaises(ValueError, msg=why):
                decision_protocol.parse(dump(idea), "decide", p)
        order.update(basis=["revenueYi", "bookPerShare"], why="营业总收入505.01亿元，每股净资产7.52元")
        self.assertTrue(decision_protocol.parse(dump(idea), "decide", p)["orders"])
        order.update(
            basis=["revenueGrowth", "coreGrowth", "profitGrowth"],
            why="营收增长7.5%，归母净利润增长20.1%，扣非归母净利润下滑131.09%",
        )
        self.assertTrue(decision_protocol.parse(dump(idea), "decide", p)["orders"])
        self.assertNotIn("coreProfitYi", pilot50._fit(dict(rows=p["rows"], held=" " * 65537))["rows"][0])


class Availability(unittest.TestCase):
    setUp = daily.App.setUp
    launch = daily.App.launch
    finish = daily.App.finish

    def test_read_before_observation_old_cache_and_private_csv(self):
        self.assertEqual(finance28._save(self.db, [parse()]), 1)

        def facts(t):
            return research50.cloud_inputs(self.path, [CODE], t, Event())[CODE]

        self.assertNotIn("revenueYi", facts(cloud.at("2026-12-11")))
        self.assertEqual(facts(cloud.at())["parentProfitYi"], 60)
        csv = dict(parse(), observed="2026-12-14 09:31:00", source="CSV · 自填")
        self.assertEqual(finance28._save(self.db, [csv]), 1)
        self.assertNotIn("parentProfitYi", facts(cloud.at()))
