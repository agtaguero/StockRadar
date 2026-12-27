"""Verify as-of research and exact, immutable per-code decisions without a cloud provider."""

import copy
import json
import unittest
from datetime import timedelta

from radar.market import fundamentals as finance28
from radar.market import snapshots as market50
from radar.research import close_review as daily50
from radar.research import company_profile as dossier50
from radar.research import selection as recommend50
from radar.research import selection_evidence as evidence58
from radar.research import selection_history as shortlist58
from tests.unit import test_daily50 as daily
from tests.unit.test_daily50 import DATE, D, P, S, flow, quote, report, snapshot


def brief(**changes):
    fields = dict(
        code=S,
        day=DATE,
        clock=D,
        company={},
        report=report(),
        valuation={},
        peers={},
        tech={},
        bar_source="",
        flow=flow(),
        news={},
    )
    fields.update(changes)
    return evidence58.summary(**fields)


class Evidence(unittest.TestCase):
    def test_late_notices_observations_and_stale_reports(self):
        for override in [
            dict(notice="2026-12-15"),
            dict(noticeAt=DATE + " 15:06:00"),
            dict(observed=DATE + " 15:06:00"),
            dict(notice=""),
            dict(period="2026-12-31"),
        ]:
            a = brief(report=report(**override))
            self.assertEqual(a["items"][1]["status"], "缺项")
            self.assertNotIn("归母净利润", str(a["support"]))
        old = brief(report=report(period="2025-12-31", debt=80))
        self.assertEqual(old["items"][2]["status"], "过往记录")
        self.assertNotIn("负债", str(old["counter"]))
        a = brief(report=report(observed=DATE + " 17:05:00"), issued="2026-12-15 09:00:00")
        self.assertEqual(a["items"][1]["status"], "已核对")

    def test_counterpoints_do_not_impute_missing_or_stale(self):
        d = brief(
            report=report(roe=-5, cashflow=-1e8, debt=73, profitGrowth=-17, revenueGrowth=-3),
            tech=dict(seriesDay=DATE, ma20=11, seriesClose=10, depth=21, pct20=-1, volRatio=1.2),
            flow=flow(main=-12340000),
        )
        self.assertEqual(len(d["counter"]), 7)
        self.assertIn("1,234.00 万元", str(d["counter"]))
        self.assertIn("1.00 亿元", str(d["counter"]))
        self.assertFalse(d["support"])
        self.assertEqual(brief(flow=flow(day="2026-12-11", main=-1e9))["items"][5]["status"], "过往记录")
        x = brief(flow={}, report={})
        self.assertFalse(x["support"] or x["counter"])
        self.assertEqual(x["ready"], 0)
        self.assertEqual(len(x["gaps"]), 7)

    def test_news_only_at_retrieval_and_publication(self):
        headline = dict(
            code=S,
            title="风险提示公告",
            at=DATE + " 13:00:00",
            date=DATE,
            source="东方财富 · AN2026121412345678",
        )
        n = dict(code=S, rows=[headline], time=DATE + " 14:55:00")
        self.assertIn("风险词", str(brief(news=n)["counter"]))
        for changes in [
            dict(code=P),
            dict(rows=[dict(headline, code=P)]),
            dict(time=DATE + " 16:00:01"),
            dict(rows=[dict(headline, at=DATE + " 15:03:00")]),
            dict(rows=[dict(headline, source="手工")]),
        ]:
            self.assertNotIn("风险提示公告", str(brief(news={**n, **changes})))

    def test_decisions_have_one_origin_and_keep_score_ties(self):
        universe = {str(600000 + j): quote(str(600000 + j)) for j in range(8)}
        trace = {k: {} for k in recommend50.METHODS}
        result = recommend50.select(universe, {}, {}, {}, trace=trace)
        self.assertEqual(result, recommend50.select(universe, {}, {}, {}))
        self.assertEqual([r["code"] for r in result["short"]["picks"]], list(universe)[:5])
        self.assertEqual(trace["short"]["600005"][0], "reserve")
        self.assertEqual(trace["short"]["600005"][3], 6)
        self.assertEqual(trace["long"]["600000"][0], "missing")
        self.assertIn("21 根", trace["swing"]["600000"][1])
        eligible = {S: quote(price=9.9)}
        recommend50.select(eligible, {}, {S: dict(report=report(cashflow=0))}, {}, trace=trace)
        self.assertIn("涨幅", trace["short"][S][1])
        self.assertIn("经营现金流", trace["long"][S][1])
        self.assertEqual(trace["long"][S][0], "rule")


class Editions(unittest.TestCase):
    setUp = daily.App.setUp
    launch = daily.App.launch
    calculate = daily.App.calculate
    seed = daily.App.seed

    def save(self, frame):
        r, got, extra = self.calculate(frame)
        return daily50.record(self.db, r, got, trail=extra["trail"])[0]

    def page(self, **kwargs):
        args = {"day": DATE, "revision": 1, "kind": "short"}
        args.update(kwargs)
        return self.d.request("shortlist58", args)

    def test_rejected_query_pagination_and_stable_editions(self):
        self.seed()
        stock = [quote(str(600000 + i), name=f"样本{i}") for i in range(35)]
        stock.append(quote(P, amount=9000, name="小额"))
        first = self.save(snapshot(*stock))
        a = self.page(stage="outside")
        self.assertEqual(a["items"][0]["reason"], "成交额低于一亿")
        self.assertEqual(a["items"][0]["name"], "小额")
        self.assertGreater(self.page()["pages"], 1)
        self.assertEqual(self.page(term="小额"), self.page(term=" 小额 "))
        self.assertEqual(len(self.page(stage="picked")["items"]), 5)
        self.assertEqual(self.page()["total"], first["groups"]["short"]["audit"]["count"])
        again = self.save(snapshot(*reversed(stock)))
        self.assertEqual(again["revision"], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM shortlist58").fetchone()[0], 3)
        self.core.db.watch("600000", "黑名单", "私人备注")
        self.now += timedelta(minutes=1)
        new = self.save(snapshot(*stock))
        self.assertEqual(new["revision"], 2)
        self.assertEqual(self.page(term="600000")["items"][0]["stage"], "picked")
        self.assertEqual(self.page(term="600000", revision=2)["items"][0]["reason"], "黑名单")
        changes = daily50.page(self.db)["report"]["changes58"]
        self.assertEqual(changes["groups"]["short"]["left"][0]["code"], "600000")
        self.assertEqual(changes["groups"]["short"]["kept"], 4)
        self.assertIn("eligible", changes["changed"])
        self.assertNotIn("私人备注", str(new))
        self.assertNotIn("私人备注", str(self.page()))
        self.assertFalse(daily50.page(self.db, dict(day=DATE, revision=1))["report"]["changes58"])

    def test_first_close_conflict_remains_searchable(self):
        self.seed()
        result = self.save(snapshot(quote(price=10.15), quote(P)))
        self.assertEqual(result["coverage"]["conflictCodes"], [S])
        row = self.page(term=S)["items"][0]
        self.assertEqual(row["stage"], "unpriced")
        self.assertIn("冲突", row["reason"])
        self.assertNotIn(S, {i["code"] for i in result["groups"]["short"]["picks"]})

    def test_full_market_returns_one_small_page_and_every_decision(self):
        self.seed()
        names = [
            quote(f"{p}{i:03d}", name=f"合成公司{i}", price=round(9.75 + (i % 80) / 100, 2))
            for p in ("600", "601", "603", "605", "000", "001")
            for i in range(1, 1000)
        ][:5200]
        r = self.save(snapshot(*names))
        self.assertEqual(r["market"]["n"], 5199)
        for kind, group in r["groups"].items():
            self.assertEqual(group["audit"]["count"], 5200)
            self.assertEqual(sum(group["audit"]["byStage"].values()), 5200)
            page = self.page(kind=kind)
            self.assertEqual(page["total"], 5200)
            self.assertEqual(len(page["items"]), 15)
            self.assertLess(len(market50.dump(page).encode()), 10000)
        self.assertEqual(self.page(term=S)["items"][0]["stage"], "unpriced")

    def test_gaps_scope_staleness_and_tamper(self):
        self.seed()
        frame = snapshot(quote(), quote(P))
        frame["noTrades"] = {
            "600001": dict(name="缺成交", time=DATE + " 15:01:00"),
            "600002": dict(time="2026-12-11 15:01:00"),
        }
        self.save(frame)
        self.assertEqual(self.page(stage="unpriced")["total"], 1)
        for bad in [
            dict(kind="xx"),
            dict(term=["x"]),
            dict(page=True),
            dict(page=-2),
            dict(revision=True),
            dict(revision=9),
            dict(stage="xxx"),
            dict(day="2026-07"),
            dict(term="x" * 51),
        ]:
            with self.assertRaises(ValueError):
                self.page(**bad)
        self.db.execute("UPDATE shortlist58 SET digest='changed'")
        with self.assertRaisesRegex(ValueError, "不完整"):
            self.page()

    def test_non_quote_changes_make_revision_and_hash_failure_rolls_back(self):
        self.seed()
        self.save(snapshot(quote()))
        original = self.page(kind="long", term=S)
        self.assertEqual(original["items"][0]["stage"], "picked")
        self.now += timedelta(minutes=1)
        finance28._save(self.db, [report(cashflow=-3e8, observed=DATE + " 15:05:50")])
        new, got, extra = self.calculate(snapshot(quote()))
        bad = copy.deepcopy(extra["trail"])
        bad["swing"] = ("wrong", bad["swing"][1])
        with self.assertRaisesRegex(ValueError, "不一致"):
            daily50.record(self.db, new, got, trail=bad)
        self.assertEqual(self.db.execute("SELECT count(*) FROM closes50").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM shortlist58").fetchone()[0], 3)
        current = daily50.record(self.db, new, got, trail=extra["trail"])[0]
        self.assertEqual(current["revision"], 2)
        self.assertEqual(self.page(kind="long", term=S), original)
        self.assertIn("没有转正", str(self.page(kind="long", revision=2, term=S)))

    def test_profile_and_frozen_screen_have_their_own_sources(self):
        self.seed()
        m = dict(
            code=S, observed=DATE + " 14:00:00", business="制造", full="示例公司", source="历史来源"
        )
        market50.save(self.db, "company:" + S, m)
        self.db.commit()
        saved = self.save(snapshot(quote()))
        proof = saved["groups"]["short"]["picks"][0]["evidence58"]
        self.assertIn("制造", str(proof))
        self.assertIn("历史来源", str(proof))
        self.assertIn("行情参考值", str(proof))
        market50.save(self.db, "company:" + S, dict(m, business="研发"))
        self.db.commit()
        self.assertIn("研发", str(dossier50.page(self.core, S, quote(), {})["evidence58"]))
        old = daily50.page(self.db)["report"]["groups"]["short"]["picks"][0]["evidence58"]
        self.assertEqual(proof, old)
        self.assertNotIn("私人备注", json.dumps(proof, ensure_ascii=False))
        self.assertNotIn("私人备注", str(self.page()))

    def test_profile_skips_intraday_future_filing(self):
        self.seed()
        raw = report(notice=DATE, noticeAt=DATE + " 18:00:00")
        with self.db:
            self.db.execute(
                "UPDATE finance28 SET data=?,notice=? WHERE code=? AND kind='report'",
                (market50.dump(raw), DATE, S),
            )
        d = dossier50.page(self.core, S, quote(), {})
        self.assertFalse(d["finance"]["latest"]["report"])
        self.assertEqual(d["evidence58"]["items"][1]["status"], "缺项")

    def test_unreadable_or_missing_edition_does_not_invent_a_record(self):
        self.seed()
        first, got, _ = self.calculate(snapshot(quote()))
        first["groups"]["short"].pop("audit")
        daily50.record(self.db, first, got)
        self.assertEqual(daily50.page(self.db)["report"]["revision"], 1)
        with self.assertRaisesRegex(ValueError, "没有逐股"):
            self.page()
        digest, blob = shortlist58._pack([["ok"]])
        with self.assertRaisesRegex(ValueError, "不完整"):
            shortlist58._decode(digest, blob + b"extra")
