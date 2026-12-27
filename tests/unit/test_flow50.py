"""End-of-day flow evidence cannot influence selection or replace a local observation."""

import json
import unittest
from contextlib import closing
from datetime import timedelta
from threading import Event
from unittest.mock import patch

from radar.app import workspace_jobs
from radar.base import database
from radar.market import capital_flows, flow_evidence, inputs
from radar.market import quotes as feeds
from radar.research import close_review
from tests.unit import test_daily50 as daily
from tests.unit.test_daily50 import DATE, D, P, S, quote, snapshot


def wire(c=S, t=D, **changes):
    return dict(
        dict(
            f12=c,
            f13=int(c[0] == "6"),
            f14="示例",
            f2=10.3,
            f6=800000000,
            f62=6000000,
            f72=-1000000,
            f66=7000000,
            f297=int(DATE.replace("-", "")),
            f124=int(t.replace(tzinfo=flow_evidence._CHINA).timestamp()),
        ),
        **changes,
    )


class Market(unittest.TestCase):
    def parse(self, *rows, stock=None, t=D):
        return flow_evidence._parse(rows, {S: stock or quote()}, DATE, t)

    def test_exact_symbols_date_price_breakdown(self):
        data = self.parse(wire())
        self.assertEqual(data[S], daily.flow(name="示例"))
        for change in [
            dict(f12=P),
            dict(f13=0),
            dict(f13=True),
            dict(f14=""),
            dict(f2=10.32),
            dict(f2=10.301),
            dict(f62="—"),
            dict(f62=float("inf")),
            dict(f72=771),
            dict(f66=None),
            dict(f6=2),
            dict(f124=0),
            dict(f124=True),
            dict(f297="20261211"),
        ]:
            self.assertFalse(self.parse(wire(**change)), change)
        for t in [D - timedelta(minutes=6), D + timedelta(seconds=10), D - timedelta(days=3)]:
            self.assertFalse(self.parse(wire(t=t)))
        for bad in [None, 1.5, {"f12": []}, wire(P)]:
            self.assertFalse(self.parse(bad))
        for r in [quote(priceConflict=True), quote(P), quote(t=D - timedelta(days=3)), quote(volume=0)]:
            self.assertFalse(self.parse(wire(), stock=r))
        self.assertFalse(self.parse(wire(), wire(f2=11)))
        self.assertTrue(self.parse(wire(), t=D + timedelta(hours=12)))

    def test_unknown_flow_is_distinct_from_zero_and_only_safe_reason_survives(self):
        def closing():
            return flow_evidence.closing(
                {"short": {"picks": [{"code": S}, {"code": P}]}},
                {S: quote(), P: quote(P)},
                {},
                DATE,
                Event(),
                lambda _: None,
            )

        with patch.object(flow_evidence.timing, "now", return_value=D):
            for error, expected in (
                (feeds.FeedError("https://example.test/private HTTP 502 secret"), "http502"),
                (feeds.FeedError("HTTP 503"), "http503"),
                (feeds.FeedError("temporary failure"), "network"),
                (ValueError("HTTP 403"), "format"),
            ):
                with patch.object(flow_evidence, "_batch", side_effect=error):
                    result = closing()
                    self.assertEqual(result, {})
                    self.assertEqual(result.gap, expected)
            with patch.object(
                flow_evidence, "_batch", return_value=[wire(f62=0, f72=0, f66=0), wire(P, f297=20260101)]
            ):
                result = closing()
                self.assertEqual(result.gap, "unconfirmed")
                self.assertEqual(list(result), [S])
                self.assertEqual(result[S]["main"], 0)
            with patch.object(flow_evidence, "_batch", return_value=[wire(), wire(P)]):
                self.assertFalse(closing().gap)
                with patch.object(flow_evidence.snapshots, "asof", return_value="2026-12-15"):
                    self.assertEqual(closing().gap, "day")

    def test_batch_limits_and_errors(self):
        groups = {
            k: dict(picks=[dict(code=str(start + i)) for i in range(8)])
            for k, start in [("short", 600000), ("swing", 601000), ("long", 603000)]
        }
        ordered = flow_evidence.candidates(groups)
        self.assertEqual(ordered[:4], ["600000", "601000", "603000", "600001"])
        quotes = {c: quote(c) for c in ordered}
        token = Event()

        def closing():
            return flow_evidence.closing(
                groups, quotes, {ordered[1]: object()}, DATE, token, lambda m: None
            )

        with (
            patch.object(flow_evidence.timing, "now", return_value=D),
            patch.object(
                feeds,
                "get_text",
                return_value=json.dumps(
                    dict(rc=0, data=dict(diff=[wire(ordered[0]), wire(ordered[-1])]))
                ),
            ) as get,
        ):
            self.assertEqual(list(closing()), [ordered[0]])
            url = get.call_args.args[0]
            self.assertNotIn(ordered[1], url)
            self.assertNotIn(ordered[-1], url)
            self.assertIn("f297", url)
            self.assertEqual(url.split("secids=")[1].split("&")[0].count(","), 14)
            self.assertEqual(get.call_count, 1)
        for raw in ["not json", "[]", "{}", '{"rc":0,"data":null}', '{"rc":3,"data":{"diff":[]}}']:
            with patch.object(feeds, "get_text", return_value=raw):
                self.assertFalse(closing())
        with patch.object(feeds, "get_text", side_effect=feeds.FeedError("HTTP 429")) as get:
            self.assertFalse(closing())
            self.assertEqual(get.call_count, 1)

        def stop(*args):
            token.set()
            return []

        with (
            patch.object(flow_evidence, "_batch", side_effect=stop),
            self.assertRaises(InterruptedError),
        ):
            closing()
        with patch.object(flow_evidence, "_batch") as get, self.assertRaises(InterruptedError):
            closing()
        get.assert_not_called()


class Review(unittest.TestCase):
    launch = daily.App.launch
    finish = daily.App.finish
    setUp = daily.App.setUp

    def test_many_flow_rows_keep_candidate_order_visibility_and_exact_day(self):
        codes = [f"{n:06d}" for n in range(800, 0, -1)]
        batch = []
        expected, public = {}, {}
        for n, code in enumerate(codes):
            row = daily.flow(code, main=n - 123)
            imported = n % 5 == 0
            if n % 17 == 0:
                row["source"] = "本机"
            if n % 11 == 0:
                row["day"] = "2026-12-11"
            elif n % 13 == 0:
                row["reason"] = "不同记录"
            elif n % 7 == 0:
                row["code"] = "999999"
            elif n % 19 == 0:
                row["main"] = None
            else:
                expected[code] = row
                if not imported and row["source"] == "东方财富":
                    public[code] = row
            batch.append(("stock", code, row["day"], row["reason"], imported, json.dumps(row), DATE))
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO funds28 VALUES(?,?,?,?,?,?,?)", batch)
        queries = []
        self.db.set_trace_callback(queries.append)
        try:
            self.assertEqual(inputs.flows(self.db, [], DATE), {})
            for scope, want in ((False, expected), (True, public)):
                result = inputs.flows(self.db, iter(codes + codes[:10]), DATE, public=scope)
                self.assertEqual(list(result), list(want))
                self.assertEqual(result, want)
        finally:
            self.db.set_trace_callback(None)
        self.assertLessEqual(len(queries), 6)

    def test_offline_online_rescore(self):
        self.d.frame = snapshot(quote(), quote(P))
        get = self.enterContext(
            patch.object(flow_evidence, "_batch", side_effect=lambda codes: [wire(c) for c in codes])
        )
        self.enterContext(patch.object(inputs, "enrich", return_value={}))
        self.enterContext(patch.object(close_review, "_recent_bars", return_value={}))
        self.core.db.watch(S, "重点关注", "私人备注")
        capital_flows._save(
            self.db, [daily.flow(P, source="本地", main=10000, super=20000, big=-10000)], True
        )
        self.d.start_review(False)
        self.finish(workspace_jobs.CLOSE)
        old = close_review.page(self.db)["report"]
        get.assert_not_called()
        self.d.start_review(True)
        self.finish(workspace_jobs.CLOSE)
        get.assert_called_once_with([S])
        view = close_review.page(self.db)["report"]
        self.assertEqual(view["coverage"]["candidateCount"], 2)
        self.assertEqual(view["coverage"]["candidateFlows"], 2)
        candidates = view["groups"]["short"]["picks"]
        self.assertEqual(
            [(p["code"], p["grade"]) for p in candidates],
            [(p["code"], p["grade"]) for p in old["groups"]["short"]["picks"]],
        )
        scores = {r["code"]: r for r in candidates}
        self.assertEqual((scores[P]["flowSource"], scores[P]["flowWan"]), ("本地", 1))
        self.assertEqual(
            [scores[S][k] for k in ("flowDay", "flowWan", "bigWan", "superWan")], [DATE, 600, -100, 700]
        )
        self.assertEqual(list(inputs.flows(self.db, [S, P], DATE, public=True)), [S])
        self.d.start_review(True)
        self.finish(workspace_jobs.CLOSE)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(close_review.page(self.db)["report"]["revision"], view["revision"])
        self.d.start_review(False)
        self.finish(workspace_jobs.CLOSE)
        self.assertEqual(close_review.page(self.db)["report"]["groups"], view["groups"])

    def test_failed_close_reason_frozen_and_recovery_in_new_edition(self):
        self.d.frame = snapshot(quote())
        self.enterContext(patch.object(inputs, "enrich", return_value={}))
        self.enterContext(patch.object(close_review, "_recent_bars", return_value={}))

        def run():
            self.d.start_review(True)
            self.finish(workspace_jobs.CLOSE)
            return close_review.page(self.db)["report"]

        with patch.object(flow_evidence, "_batch", side_effect=feeds.FeedError("private-url HTTP 502")):
            first = run()
            self.assertEqual(first["coverage"]["flowGap"], "http502")
            self.assertEqual(first["coverage"]["candidateFlows"], 0)
            self.assertNotIn("private-url", json.dumps(first))
            self.assertEqual(run()["revision"], first["revision"])
        with patch.object(flow_evidence, "_batch", return_value=[wire()]):
            later = run()
            self.assertNotIn("flowGap", later["coverage"])
            self.assertEqual(later["coverage"]["candidateFlows"], 1)
            self.assertEqual(later["revision"], first["revision"] + 1)
            self.assertEqual(
                first["groups"]["short"]["picks"][0]["grade"],
                later["groups"]["short"]["picks"][0]["grade"],
            )
            prior = self.db.execute("SELECT body FROM closes50 WHERE revision=1").fetchone()[0]
            self.assertEqual(json.loads(prior)["coverage"]["flowGap"], "http502")

    def test_failure_and_parallel_import(self):
        self.d.frame = snapshot(quote())
        self.enterContext(patch.object(inputs, "enrich", return_value={}))
        self.enterContext(patch.object(close_review, "_recent_bars", return_value={}))
        with patch.object(flow_evidence, "_batch", side_effect=feeds.FeedError("timeout")):
            self.d.start_review(True)
            self.finish(workspace_jobs.CLOSE)
        group = close_review.page(self.db)["report"]["groups"]["short"]
        self.assertNotIn("flowWan", group["picks"][0])

        def while_downloading(codes):
            # Use the writer's own connection while the price worker is awaiting a reply.
            with closing(database.connect(self.path)) as writer, writer:
                capital_flows._save(writer, [daily.flow(source="手工", main=10)], True)
            return [wire()]

        with patch.object(flow_evidence, "_batch", side_effect=while_downloading):
            self.d.start_review(True)
            self.finish(workspace_jobs.CLOSE)
        self.assertEqual(inputs.flows(self.db, [S], DATE)[S]["main"], 10)
        self.assertFalse(inputs.flows(self.db, [S], DATE, public=True))


class Previous(unittest.TestCase):
    def test_no_future_no_manual_and_abort_early(self):
        events = []

        def post(k, value):
            events.append((k, value))

        row = daily.flow()
        valid = dict(row)
        for bad in [
            dict(row, code=P),
            dict(row, day="2026-12-15"),
            dict(row, big=0),
            dict(row, source="手工"),
        ]:
            self.assertFalse(flow_evidence.evidence(bad, S, DATE))
        with patch.object(
            flow_evidence.flow_reports, "_series", return_value=[dict(row, day="2026-12-15"), valid]
        ):
            self.assertTrue(flow_evidence.previous([S], DATE, Event(), post))
            self.assertEqual(events, [("fund", (S, valid))])
        events.clear()
        token = Event()
        with patch.object(
            flow_evidence.flow_reports, "_series", side_effect=feeds.FeedError("HTTP 429")
        ) as get:
            self.assertFalse(flow_evidence.previous([S, P], DATE, token, post))
            self.assertEqual(get.call_count, 1)
        with (
            patch.object(flow_evidence.flow_reports, "_series", return_value=[row, dict(row, big=2)]),
            patch.object(token, "wait", return_value=False),
        ):
            self.assertFalse(flow_evidence.previous([S, P], DATE, token, post))
        token.set()
        with patch.object(flow_evidence.flow_reports, "_series") as get:
            flow_evidence.previous([S], DATE, token, post)
            get.assert_not_called()
        self.assertFalse(events)

    def test_merge_and_revalidate_prior_close(self):
        from radar.ai import cloud_engine, decision_inputs, market_inputs
        from tests.unit.test_cloud50 import FIRST, at
        from tests.unit.test_cloud50 import quote as current

        t = at()
        s = cloud_engine.new({}, {}, t)

        def sent(values):
            return decision_inputs.decision_message(s, {FIRST: current(t)}, t, {FIRST: values})["rows"][
                0
            ]

        day = "2026-12-11"
        first = dict(flowDay=day, flowWan=214.5)
        self.assertEqual(sent(first)["flowWan"], 214.5)
        for extra in [
            dict(first, flowDay="2026-12-14"),
            dict(first, flowDay="2026-12-10"),
            dict(first, flowWan=True),
            dict(first, flowWan=float("nan")),
            dict(flowWan=1),
        ]:
            self.assertNotIn("flowWan", sent(extra))
            self.assertNotIn("flowDay", sent(extra))
        row = first.copy()
        market_inputs.merge_features(row, dict(first, flowWan=-100))
        self.assertNotIn("flowDay", row)
        market_inputs.merge_features(row, first)
        self.assertNotIn("flowWan", row)
        cached = first.copy()
        market_inputs.merge_features(cached, row)
        self.assertNotIn("flowWan", cached)
        market_inputs.merge_features(cached, dict(first, flowDay=DATE))
        self.assertEqual(cached["flowWan"], 214.5)
