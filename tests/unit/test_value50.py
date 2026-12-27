"""Point-in-time valuation coverage and the data a cloud decision can actually see."""

import json
import unittest
from datetime import timedelta
from threading import Event
from unittest.mock import Mock, patch

from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.app import workspace_jobs
from radar.base import timing
from radar.market import fundamentals as finance28
from radar.market import inputs as research50
from radar.market import peer_valuation as value50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.research import close_review as daily50
from radar.research import company_profile as dossier50
from tests.unit import test_daily50 as example
from tests.unit.test_cloud50 import SYMBOLS, at
from tests.unit.test_cloud50 import quote as tick
from tests.unit.test_daily50 import DATE, D, P, S, quote, report, snapshot


def valuation(c, **kw):
    return dict(
        dict(
            SECURITY_CODE=c,
            SECURITY_NAME_ABBR="示例" + c,
            TRADE_DATE=DATE + " 00:00:00",
            BOARD_CODE="0171",
            BOARD_NAME="测试行业",
            PE_TTM=13.5,
            PB_MRQ=1.2,
        ),
        **kw,
    )


def value(c, pe=13.5, pb=1.2, **kw):
    return dict(
        dict(
            code=c,
            name="示例" + c,
            kind="value",
            source=value50.PROVIDER,
            period=DATE,
            notice=None,
            noticeAt=None,
            observed=market50.stamp(D),
            industry="测试行业",
            pe=pe,
            pb=pb,
        ),
        **kw,
    )


def raw_report(c):
    return dict(
        SECURITY_CODE=c,
        SECURITY_NAME_ABBR="示例" + c,
        CURRENCY="CNY",
        NOTICE_DATE="2026-10-21 00:00:00",
        REPORT_DATE="2026-09-30 00:00:00",
        ROEJQ=10.7,
    )


class Paging(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.object(timing, "now", return_value=D).start()
        self.token = Mock(is_set=lambda: False, wait=lambda n: False)

    def fetch(self, pages, codes=(P, S)):
        with patch.object(value50, "_read", side_effect=pages):
            return value50.fetch(DATE, codes, self.token, lambda *a: None)

    def test_no_mixing_pages_sources_or_sessions(self):
        c = SYMBOLS[1]
        one = dict(count=3, pages=2, data=[valuation(P), valuation(c)])
        two = dict(count=3, pages=2, data=[valuation(S)])
        with patch.object(value50, "PAGE", 2):
            self.assertEqual(set(self.fetch([one, two], [P, S, c])), {P, S, c})
            for change in (
                dict(count=4),
                dict(pages=1),
                dict(data=[]),
                dict(data=[valuation(c)]),
                dict(data=[valuation(S, TRADE_DATE="2026-12-11")]),
                dict(data=[valuation(S, BOARD_NAME="错误类别")]),
                dict(data=[valuation(S, BOARD_CODE="0172")]),
            ):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    self.fetch([one, {**two, **change}], [P, S, c])
            with (
                patch.object(timing, "now", side_effect=[D, D + timedelta(days=1)]),
                self.assertRaises(ValueError),
            ):
                self.fetch([one, two], [P, S, c])
            self.token.wait = lambda n: True
            with self.assertRaises(InterruptedError):
                self.fetch([one, two], [P, S, c])

    def test_small_request_cannot_publish_other_symbols_or_missing_values(self):
        rows = [valuation(P), valuation(S, PE_TTM=None, PB_MRQ="--")]
        self.assertEqual(set(self.fetch([dict(count=2, pages=1, data=rows)])), {P})
        with self.assertRaises(ValueError):
            self.fetch([dict(count=1, pages=1, data=[valuation("600000")])], [P])
        payload = json.dumps(dict(success=True, result=dict(count=2, pages=1, data=rows)))
        with patch.object(feeds, "get_text", return_value=payload) as call:
            self.assertEqual(set(value50.fetch(DATE, [S, P], self.token, lambda *a: None)), {P})
        self.assertIn("RPT_VALUEANALYSIS_DET", call.call_args.args[0])
        self.assertIn("600519", call.call_args.args[0])
        self.assertNotIn("个人", call.call_args.args[0])

    def test_quarterly_window_limited_and_exact_revisions(self):
        codes = SYMBOLS[:40]

        def response(rows, extra=0):
            return json.dumps(
                dict(
                    success=True,
                    result=dict(count=len(rows) + extra, data=[raw_report(c) for c in rows]),
                )
            )

        with patch.object(
            feeds, "get_text", side_effect=[response(codes, 1), response(codes[:20]), response(codes[20:])]
        ) as call:
            rows = research50.enrich(codes, D, self.token, group=40)
            self.assertEqual(set(codes), set(rows))
            self.assertEqual(call.call_count, 3)
            for c in call.call_args_list:
                self.assertIn("pageSize=40", c.args[0])
        with patch.object(feeds, "get_text", side_effect=feeds.FeedError("HTTP 429")) as call:
            self.assertEqual(research50.enrich(codes, D, self.token), {})
            self.assertEqual(call.call_count, 1)
        with self.assertRaises(ValueError):
            research50.latest_reports(SYMBOLS[:41], D)

    def test_bounded_values_and_midrank(self):
        info = value50.comparison(
            value(S, 10, 1),
            [
                value(S, 10, 1),
                value(P, 5, 1),
                value("600000", 10, 0),
                value("600001", 15, 3),
                value("600002", -1, 0),
                value("600003", 99, 1, source="CSV · 演示"),
            ],
        )
        self.assertEqual(info["count"], 4)
        self.assertEqual(info["pe"], dict(n=3, median=10))
        self.assertEqual(info["pb"], dict(n=2, median=2))
        self.assertEqual(info["rank"], dict(pe=50))


class Local(unittest.TestCase):
    setUp = example.App.setUp
    launch = example.App.launch
    finish = example.App.finish

    def run_scope(self, scope):
        self.d.request("deepen50", dict(scope=scope, confirm=True))
        self.finish(workspace_jobs.DEEP)

    def test_public_records_respect_user_imports_and_avoid_repeat_downloads(self):
        self.d.frame = snapshot(quote(), quote(P))
        self.d.directory = dict(complete=True, names={P: "一", S: "二"}, day=DATE)
        original = value(S, 33, source="CSV · 本机资料")
        finance28._save(self.db, [original])
        with (
            patch.object(value50, "fetch", return_value={P: value(P)}) as call,
            patch.object(
                research50, "enrich", side_effect=lambda codes, *a, **kw: {c: report(c) for c in codes}
            ) as files,
        ):
            self.run_scope("all")
            self.assertEqual(call.call_args.args[1], [P])
            self.assertEqual(files.call_args.args[0], [P, S])
            self.finish(workspace_jobs.CLOSE)
            r = daily50.page(self.db)["report"]["coverage"]
            self.assertEqual((r["valuations"], r["reports"]), (2, 2))
        with patch.object(feeds, "get_text", side_effect=AssertionError("unexpected request")):
            self.run_scope("reports")
            self.run_scope("values")
            self.assertFalse(self.b.jobs)
        self.assertEqual(finance28._save(self.db, [value(S)]), 0)
        self.assertEqual(finance28._view(self.core, S)["metrics"]["pe"], 33)
        self.assertNotIn("value", research50.financials(self.db, [S], D, public=True)[S])
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM history30 WHERE code=? AND kind='value'", (S,)
            ).fetchone()[0],
            1,
        )

    def test_user_initiation_open_day_and_limited_provider(self):
        for args in ({}, {"scope": "no", "confirm": True}, {"scope": "all", "confirm": True}):
            with self.assertRaises(ValueError):
                self.d.request("deepen50", args)
        self.d.directory = dict(complete=True, names={P: "一", S: "二"}, day=DATE)
        with patch.object(feeds, "get_text", side_effect=feeds.FeedError("HTTP 429")) as call:
            self.run_scope("all")
            self.assertEqual(call.call_count, 1)
        self.assertIn("限流", self.d.issues[workspace_jobs.DEEP])
        self.assertFalse(self.b.jobs)
        self.d.request("deepen50", dict(scope="all", confirm=True))
        token = self.b.jobs[workspace_jobs.DEEP]
        self.d.request("stopWork50", dict(name=workspace_jobs.DEEP))
        self.d.receive(workspace_jobs.DEEP, "reports", [value(P)], token)
        self.assertFalse(research50.financials(self.db, [P], D))

    def test_industry_and_cloud_consume_only_visible_and_comparable_numbers(self):
        rows = [
            value(S, 10, 2),
            value(P, 7, 1),
            value("600000", 15, 4),
            value("600001", 25, 4),
            value("600002", 6, 4, industry="其他"),
            value("600060", 44, 22, source="CSV · 私人来源"),
            value("600020", 11, 2, period="2026-12-11"),
        ]
        finance28._save(self.db, rows)
        view = dossier50.page(self.core, S, quote(), {})["finance"]["peers"]
        self.assertEqual(view["pe"], dict(median=15, n=3))
        self.assertEqual(view["rank"]["pe"], 33.3)
        t = at("2026-12-15")
        enriched = research50.cloud_inputs(self.path, [S], t, Event())
        p = pilot50.decision_message(paper50.new({}, {}, t), {S: tick(t, S)}, t, enriched)
        r = p["rows"][0]
        self.assertEqual((r["pePeerCount"], r["pePeerMedian"], r["pePercentile"]), (3, 15, 33.3))
        self.assertEqual(r["pbPercentile"], 33.3)
        self.assertNotIn("私人", json.dumps(p, ensure_ascii=False))
        self.assertNotIn("测试行业", json.dumps(p, ensure_ascii=False))
        self.assertNotIn(
            "pe", research50.cloud_inputs(self.path, [S], t + timedelta(days=1), Event())[S]
        )

    def test_weekend_can_fill_friday_but_a_saturday_disclosure_does_not_leak(self):
        friday = D + timedelta(days=4)
        self.now = friday
        day = str(friday.date())
        snapshot_at_close = snapshot(quote(t=friday), quote(P, t=friday))
        self.now += timedelta(days=1)
        saturday = market50.stamp(self.now)
        finance28._save(
            self.db,
            [
                value(S, period=day, observed=saturday),
                report(observed=saturday),
                report(P, notice=saturday[:10], observed=saturday),
            ],
        )

        def generate():
            return daily50.calculate(
                self.path,
                snapshot_at_close,
                self.core.config,
                self.now,
                False,
                False,
                Event(),
                lambda x: None,
            )[0]

        report_at_weekend = generate()
        coverage = report_at_weekend["coverage"]
        self.assertEqual((coverage["valuations"], coverage["reports"]), (1, 1))
        self.assertEqual(report_at_weekend["created"], saturday)
        self.assertEqual([p["code"] for p in report_at_weekend["groups"]["long"]["picks"]], [S])
        self.now = friday
        self.assertEqual(generate()["coverage"]["valuations"], 0)

    def test_price_only_closes_get_one_valuation_page_before_report_selection(self):
        f = snapshot(*[quote(c, peHint=None, pbHint=None, source="新浪财经") for c in (P, S)])
        f["listed"] = 5210

        def create(online):
            return daily50.calculate(
                self.path, f, self.core.config, self.now, False, online, Event(), lambda _: None
            )

        data = [valuation(P), valuation(S)]
        with (
            patch.object(value50, "_read", return_value=dict(count=2, pages=1, data=data)) as get,
            patch.object(daily50, "_recent_bars", return_value={}),
            patch.object(
                research50, "enrich", side_effect=lambda codes, *a, **kw: {c: report(c) for c in codes}
            ) as reports,
            patch.object(daily50.annual50, "compare", return_value=[]),
            patch.object(daily50.flow50, "closing", return_value={}),
            patch.object(feeds, "get_text", side_effect=AssertionError("unexpected network")),
        ):
            local = create(False)[0]
            self.assertEqual(local["coverage"]["valuationPairs"], 0)
            self.assertFalse(local["groups"]["long"]["picks"])
            get.assert_not_called()
            reports.assert_not_called()
            online, _, extra = create(True)
            self.assertEqual(online["coverage"]["valuationPairs"], 2)
            self.assertEqual(online["coverage"]["valuations"], 2)
            self.assertEqual(online["groups"]["long"]["total"], 2)
            self.assertEqual(set(reports.call_args.args[0]), {P, S})
            self.assertEqual(finance28._save(self.db, extra["reports"]), 4)
            repeat, _, cached = create(True)
            self.assertFalse(cached["reports"])
            self.assertEqual(daily50._digest(online), daily50._digest(repeat))
            self.assertEqual(create(False)[0]["groups"], online["groups"])
            get.assert_called_once_with(DATE, 1, {P, S})
            self.assertIsNone(f["quotes"][P]["peHint"])

    def test_bounded_to_missing_public_codes_prioritizes_known_reports(self):
        codes = SYMBOLS[:85]
        f = snapshot(
            *[
                quote(c, peHint=None, pbHint=None, source="新浪财经", amount=1e8 + i * 1e6)
                for i, c in enumerate(codes)
            ]
        )
        candidates = f["quotes"].copy()
        finance = {
            codes[0]: dict(report=report(codes[0])),
            codes[-1]: dict(value=value(codes[-1], pe=None)),
        }

        def plan():
            return daily50._missing_values(f, candidates, finance, DATE, D)

        self.assertEqual(plan(), [])
        f["listed"] = 5210
        candidates[S] = quote(S, source="本地 CSV", peHint=None, pbHint=None)
        f["quotes"][codes[-2]]["priceConflict"] = True
        f["quotes"][codes[-3]]["time"] = "2026-12-11 15:00:00"
        f["quotes"][codes[-4]]["source"] = "本地 CSV"
        self.assertEqual(plan(), [codes[0], *codes[-5:-44:-1]])
        for c in codes[1:40]:
            finance[c] = dict(value=value(c))
        self.assertEqual(plan(), [codes[0]])
        finance[codes[40]] = dict(value=value(codes[40], pe=-1.2))
        self.assertEqual(plan(), [])

    def test_rejection_bad_date_and_cancel_never_turn_into_new_values(self):
        f = dict(snapshot(quote(S, peHint=None, pbHint=None)), listed=5210)
        for failure in (feeds.FeedError("HTTP 429"), ValueError("unexpected date"), InterruptedError()):
            finance = {}
            with (
                patch.object(value50, "fetch", side_effect=failure),
                patch.object(research50, "enrich", return_value={}) as report_page,
            ):

                def fetch():
                    return daily50._supplement(f, f["quotes"], finance, DATE, D, Event(), lambda _: None)

                if isinstance(failure, InterruptedError):
                    self.assertRaises(InterruptedError, fetch)
                else:
                    self.assertEqual(fetch(), ([], isinstance(failure, feeds.FeedError)))
                if not isinstance(failure, ValueError):
                    report_page.assert_not_called()
                self.assertFalse(finance)
        with (
            patch.object(value50, "fetch", return_value={P: value(P), S: value(S, period="2026-12-11")}),
            patch.object(research50, "enrich", return_value={}) as report_page,
        ):
            self.assertEqual(fetch(), ([], False))
            self.assertFalse(finance)
            self.assertEqual(report_page.call_args.args[0], [])
