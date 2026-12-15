"""End-of-day flow evidence cannot influence selection or replace a local observation."""

import json
import unittest
from datetime import timedelta
from threading import Event
from unittest.mock import patch

import test_daily50 as daily
from test_daily50 import DATE, D, P, S, quote, snapshot

from radar import daily50, feeds, flow50, funds28, research50, work50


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
            f124=int(t.replace(tzinfo=flow50._CHINA).timestamp()),
        ),
        **changes,
    )


class Market(unittest.TestCase):
    def parse(self, *rows, stock=None, t=D):
        return flow50._parse(rows, {S: stock or quote()}, DATE, t)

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

    def test_batch_limits_and_errors(self):
        groups = {
            k: dict(picks=[dict(code=str(start + i)) for i in range(8)])
            for k, start in [("short", 600000), ("swing", 601000), ("long", 603000)]
        }
        ordered = flow50.candidates(groups)
        self.assertEqual(ordered[:4], ["600000", "601000", "603000", "600001"])
        quotes = {c: quote(c) for c in ordered}
        token = Event()

        def closing():
            return flow50.closing(groups, quotes, {ordered[1]: object()}, DATE, token, lambda m: None)

        with (
            patch.object(flow50.timing, "now", return_value=D),
            patch.object(
                feeds,
                "_get",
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
            with patch.object(feeds, "_get", return_value=raw):
                self.assertFalse(closing())
        with patch.object(feeds, "_get", side_effect=feeds.FeedError("HTTP 429")) as get:
            self.assertFalse(closing())
            self.assertEqual(get.call_count, 1)

        def stop(*args):
            token.set()
            return []

        with patch.object(flow50, "_batch", side_effect=stop), self.assertRaises(InterruptedError):
            closing()
        with patch.object(flow50, "_batch") as get, self.assertRaises(InterruptedError):
            closing()
        get.assert_not_called()


class Review(unittest.TestCase):
    launch = daily.App.launch
    finish = daily.App.finish
    setUp = daily.App.setUp

    def test_offline_online_rescore(self):
        self.d.frame = snapshot(quote(), quote(P))
        get = self.enterContext(
            patch.object(flow50, "_batch", side_effect=lambda codes: [wire(c) for c in codes])
        )
        self.enterContext(patch.object(research50, "enrich", return_value={}))
        self.enterContext(patch.object(daily50, "_recent_bars", return_value={}))
        self.core.db.watch(S, "重点关注", "私人备注")
        funds28._save(self.db, [daily.flow(P, source="本地", main=10000, super=20000, big=-10000)], True)
        self.d._close(False)
        self.finish(work50.CLOSE)
        old = daily50.page(self.db)["report"]
        get.assert_not_called()
        self.d._close(True)
        self.finish(work50.CLOSE)
        get.assert_called_once_with([S])
        view = daily50.page(self.db)["report"]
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
        self.assertEqual(list(research50.flows(self.db, [S, P], DATE, public=True)), [S])
        self.d._close(True)
        self.finish(work50.CLOSE)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(daily50.page(self.db)["report"]["revision"], view["revision"])
        self.d._close(False)
        self.finish(work50.CLOSE)
        self.assertEqual(daily50.page(self.db)["report"]["groups"], view["groups"])

    def test_failure_and_parallel_import(self):
        self.d.frame = snapshot(quote())
        self.enterContext(patch.object(research50, "enrich", return_value={}))
        self.enterContext(patch.object(daily50, "_recent_bars", return_value={}))
        with patch.object(flow50, "_batch", side_effect=feeds.FeedError("timeout")):
            self.d._close(True)
            self.finish(work50.CLOSE)
        group = daily50.page(self.db)["report"]["groups"]["short"]
        self.assertNotIn("flowWan", group["picks"][0])

        def while_downloading(codes):
            funds28._save(self.db, [daily.flow(source="手工", main=10)], True)
            return [wire()]

        with patch.object(flow50, "_batch", side_effect=while_downloading):
            self.d._close(True)
            self.finish(work50.CLOSE)
        self.assertEqual(research50.flows(self.db, [S], DATE)[S]["main"], 10)
        self.assertFalse(research50.flows(self.db, [S], DATE, public=True))
