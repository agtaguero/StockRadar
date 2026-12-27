"""No extra feed request, no stale summary and no simulated fill from a displayed order."""

import unittest
from copy import deepcopy
from datetime import timedelta
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import market_inputs as scout50
from radar.app import market_desk as work50
from radar.backtest import order_book as depth50
from radar.base import quote_fields
from radar.market import quote_decoders
from radar.market import quotes as feeds
from radar.market.snapshots import dump
from tests.unit.test_cloud50 import FIRST, LAST, PRIVATE, accept, at, decision, packet, quote


def book():
    return dict(
        bids=[dict(price=round(10 - i / 100, 2), qty=2000) for i in range(1, 6)],
        asks=[dict(price=round(10 + i / 100, 2), qty=1000) for i in range(1, 6)],
    )


EXPECTED = dict(
    bid1=9.99, ask1=10.01, spreadYuan=0.02, bidShares5=10000, askShares5=5000, imbalance5=33.333
)


class Levels(unittest.TestCase):
    def test_integrity_range_and_age(self):
        t = at()
        q = quote(t, depth=book())
        self.assertEqual(depth50.current(q, t + timedelta(seconds=30)), EXPECTED)
        self.assertEqual(depth50.current(dict(q, source="新浪财经"), t), EXPECTED)
        for seconds in (-1, 30.01, 86400):
            self.assertEqual(depth50.current(q, t + timedelta(seconds=seconds)), {})
        for hms in ("09:29:50", "11:40:00", "14:57:05", "15:00:00"):
            pause = at(hms=hms)
            close = quote(pause, depth=book())
            self.assertEqual(depth50.snapshot(close), EXPECTED)
            self.assertEqual(depth50.current(close, pause), {})
        self.assertFalse(depth50.current(dict(q, time=""), t))
        self.assertFalse(depth50.current(dict(q, time="2026-12-14 09:31:10+08:00"), t))
        for change in (
            dict(source="模拟"),
            dict(code="abcdef"),
            dict(code="000300x"),
            dict(prev=True),
            dict(limitUp=10.04),
            dict(limitDown=9.96),
            dict(priceConflict=True),
            dict(noTrade=True),
            dict(exRight=True),
            dict(adjusted=True),
            dict(suspended=True),
            dict(price=14),
            dict(limitUp=None),
        ):
            with self.subTest(change=change):
                self.assertEqual(depth50.snapshot(dict(q, **change)), {})
        q["depth"]["asks"][-1]["price"] = 11.01
        self.assertFalse(depth50.snapshot(q))
        self.assertEqual(depth50.snapshot(dict(q, code="688001")), EXPECTED)
        self.assertEqual(depth50.snapshot(dict(q, code="300750")), EXPECTED)

    def test_missing_crossed_repeated_unordered_malformed(self):
        b = book()
        for sides in (
            None,
            {},
            dict(b, asks=b["asks"][:4]),
            dict(b, bids=[]),
            dict(b, asks=b["asks"] + [{}]),
            dict(b, bids=b["bids"][::-1]),
        ):
            self.assertEqual(depth50.snapshot(quote(at(), depth=sides)), {})
        for side, key, values in (
            ("bids", "qty", (True, 0, -2, 3.5, 10**12 + 1, "5000")),
            ("asks", "price", (True, 10.003, 9.99, 9.98, 10.02, 0, float("nan"))),
        ):
            for value in values:
                with self.subTest(side=side, key=key, value=value):
                    d = book()
                    d[side][0][key] = value
                    self.assertFalse(depth50.snapshot(quote(at(), depth=d)))

    def test_requested_same_response_only_not_index_or_reference(self):
        t = at()
        for requested, sina in ((True, True), (True, False), (False, False)):
            page = quote_decoders.QuotePage()
            for code in (FIRST, LAST):
                sym = quote_fields.symbol(code)
                page[sym] = quote(t, code, source="新浪财经" if sina else "腾讯证券")
                if code == LAST:
                    continue
                fields = ["0"] * 53
                for i, level in enumerate(book()["bids"] + book()["asks"]):
                    offset = 2 * i
                    fields[(11 if sina else 9) + offset] = str(level["price"])
                    fields[10 + offset] = str(level["qty"] if sina else level["qty"] // 100)
                page.books[sym] = (fields, sina)
            token = Event()
            with (
                patch.object(feeds, "providers", return_value=[int(sina)]),
                patch.object(feeds, "now", return_value=t),
                patch.object(feeds, "quote_page", return_value=page) as get,
            ):
                rows = scout50.quotes([FIRST, LAST], token, None, decision=requested)
            self.assertEqual(get.call_count, 1)
            self.assertIs(get.call_args.kwargs["cancel"], token)
            self.assertEqual(len(rows), 2)
            found = {r["code"]: r for r in rows}
            self.assertEqual(depth50.current(found[FIRST], t), EXPECTED if requested else {})
            self.assertNotIn("depth", found[LAST])

    def test_cache_does_not_mix_equal_price_time(self):
        t = at()
        q = quote(t, depth=book())
        for changed in ({}, {"source": "新浪财经"}, {"volume": 123456}, {"amount": 1234567}):
            desk = SimpleNamespace(prices={FIRST: q})
            work50.Desk.cache_prices(desk, {FIRST: quote(t, **changed)})
            self.assertEqual("depth" in desk.prices[FIRST], not changed)
        desk = SimpleNamespace(prices={FIRST: q})
        work50.Desk.cache_prices(desk, {FIRST: quote(t + timedelta(seconds=1))})
        self.assertNotIn("depth", desk.prices[FIRST])

    def test_decision_only_proof_and_units(self):
        t = at()
        s = paper50.new({}, {}, t)
        b = dict(book(), private=PRIVATE)
        p = packet(s, t, depth=b, note=PRIVATE)
        self.assertNotIn(PRIVATE, dump(p))
        r = p["rows"][0]
        self.assertEqual({k: r[k] for k in depth50.UNITS}, EXPECTED)
        self.assertFalse({"bids", "asks", "depth"} & r.keys())
        self.assertFalse(set(depth50.UNITS) & pilot50.fact(quote(t, depth=b)).keys())
        stale = pilot50.decision_message(s, {FIRST: quote(t - timedelta(seconds=31), depth=b)}, t, {})
        self.assertTrue(set(depth50.UNITS).isdisjoint(stale["rows"][0]))

        def read(keys, why, data=p):
            msg = decision()
            msg["orders"][0].update(why=why, basis=keys)
            return decision_protocol.parse(dump(msg), "decide", data)["orders"][0]["evidence"][1]

        for field, good, bad in (
            ("bid1", "买一价9.99元", "买一价10元"),
            ("ask1", "卖一价10.01元", "卖一价9.99元"),
            ("spreadYuan", "买卖价差0.02元", "一档价差0.03元"),
            ("imbalance5", "五档委比33.33%", "委比为负"),
            ("bidShares5", "五档买量100手", "五档买量100股"),
            ("askShares5", "五档卖量5000股", "五档卖量5000手"),
        ):
            with self.subTest(field=field):
                item = read(["price", field], "现价10元，" + good)
                self.assertEqual(item["asof"], r["at"])
                self.assertIn("挂单可撤", item["reference"])
                with self.assertRaises(ValueError):
                    read(["price", field], "现价10元，" + bad)
                with self.assertRaises(ValueError):
                    read(["price", field], "现价10元，" + good, stale)
                with self.assertRaisesRegex(ValueError, "盘口数据须列入证据"):
                    read(["price", "pct"], "现价10元，" + good)
        with self.assertRaisesRegex(ValueError, "非盘口证据"):
            read(["ask1", "bid1"], "买一卖一价差不大")

    def test_keep_all_positions_by_dropping_depth_as_one_group(self):
        pdata = dict(rows=[dict(padding="0" * 65475, **EXPECTED)])
        out = pilot50._fit(pdata)
        self.assertEqual(set(out["omitted"]), set(depth50.UNITS))
        self.assertEqual(set(out["rows"][0]), {"padding"})

    def test_book_does_not_drive_or_block_fill(self):
        t = at()
        s = paper50.new({}, {}, t)
        s["serial"] = 1
        accept(s, t, data=packet(s, t, depth=book()))
        later = t + timedelta(seconds=5)
        without = deepcopy(s)
        self.assertFalse(s["book"]["trades"])
        paper50.mark(without, later, [quote(later)])
        thin = book()
        for ask in thin["asks"]:
            ask["qty"] = 10
        paper50.mark(s, later, [quote(later, depth=thin)])
        self.assertEqual(s["book"]["trades"], without["book"]["trades"])
        self.assertGreater(s["book"]["trades"][0]["qty"], 50)
