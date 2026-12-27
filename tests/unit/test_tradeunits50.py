"""A provider uses shares for STAR turnover but still rounds book levels to lots."""

import json
import unittest
from datetime import timedelta
from unittest.mock import patch

from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.market import quote_decoders
from radar.market import quotes as feeds
from tests.unit.test_cloud50 import accept, at, decision


def tencent(symbol, clock, volume=20135):
    f = ["0"] * 53
    f[1:7] = ["样本", symbol[2:], "10.00", "10.00", "10.02", str(volume)]
    f[9:13] = ["9.99", "24", "9.98", "158"]
    f[19:23] = ["10.01", "12", "10.02", "28"]
    f[30] = clock.strftime("%Y%m%d%H%M%S")
    f[33:38] = ["10.12", "9.96", f"10/{volume}/{volume * 10}", str(volume), "20"]
    return f'v_{symbol}="{"~".join(f)}";'


class TradedShares(unittest.TestCase):
    def test_tencent_turnover_and_book_use_different_units(self):
        clock = at()
        for sym, unit in (
            ("sh688001", 1),
            ("sh689009", 1),
            ("sh600000", 100),
            ("sz300750", 100),
            ("bj920001", 100),
            ("sh000300", 100),
        ):
            with self.subTest(sym=sym):
                p = quote_decoders.parse_quotes(tencent(sym, clock), [sym], 0)
                self.assertEqual(p[sym]["volume"], 20135 * unit)
                if sym == "sh000300":
                    continue
                book = quote_decoders.order_book(*p.books[sym])
                self.assertEqual(book["bids"][0]["qty"], 2400)
                self.assertEqual(book["asks"][1]["qty"], 2800)

    def test_sina_shares_and_east_lots_are_unchanged(self):
        symbol = "sh688123"
        f = ["样本", "10", "10", "10", "11", "9", "0", "0", "20135", "201350"]
        f += ["0"] * 20 + ["2026-12-14", "09:31:10"]
        raw = f'var hq_str_{symbol}="{",".join(f)}";'
        self.assertEqual(quote_decoders.parse_quotes(raw, [symbol], 1)[symbol]["volume"], 20135)
        self.assertEqual(quote_decoders.trade_unit(symbol, 2), 100)
        mock = dict(market=1, code=symbol[2:], klines=["2026-12-14,10,10,11,9,201"])
        with patch.object(feeds, "get_text", return_value=json.dumps({"data": mock})):
            rows = feeds._range_page(symbol, 2, at().date(), at().date())
        self.assertEqual(rows[0]["volume"], 20100)

    def test_regular_history_range_and_minute_data_use_consistent_units(self):
        for symbol, unit in (("sh688001", 1), ("sh689009", 1), ("sh600000", 100), ("sz300750", 100)):
            series = [["2026-12-14", "10", "10.00", "10.12", "9.96", "20135.000"]]
            raw = json.dumps(dict(data={symbol: dict(day=series)}))
            with (
                self.subTest(symbol=symbol),
                patch.object(feeds, "get_text", return_value=raw),
                patch.object(feeds, "providers", return_value=(0,)),
                patch.object(feeds, "now", return_value=at("2026-12-15")),
            ):
                day = feeds.fetch_history(symbol[2:], 10, include_source=True)[0]
                ranged = feeds.fetch_history_range(
                    symbol[2:], "2026-12-14", "2026-12-14", include_source=True
                )[0]
                self.assertEqual(day, ranged)
                self.assertEqual(day["volume"], 20135 * unit)
                self.assertEqual(day["source"], "腾讯证券")
                ticks = ["0930 10.00 1103 11030", "1500 10.00 20135 201350", "1530 10.00 20600 206000"]
                data = {symbol: {"data": {"data": ticks}}}
                mins = quote_decoders.tencent_minutes(data, symbol)
                self.assertEqual([r["volume"] for r in mins], [1103 * unit, 19032 * unit, 465 * unit])
                self.assertEqual(sum(r["volume"] for r in mins if r["time"] <= "15:00"), day["volume"])

    def test_no_larger_paper_fill_on_star_when_the_volume_is_measured_in_shares(self):
        symbol = "sh688123"
        code = symbol[2:]
        clock = at()
        s = paper50.new({}, {}, clock)

        def tick(t, qty):
            return quote_decoders.parse_quotes(tencent(symbol, t, qty), [symbol], 0)[symbol]

        thin = pilot50.decision_message(s, {code: tick(clock, 19999)}, clock, {})
        self.assertEqual(thin["rows"][0]["lot"], 200)
        self.assertNotIn("minBuy", thin["rows"][0])
        packet = pilot50.decision_message(s, {code: tick(clock, 20000)}, clock, {})
        self.assertIn("minBuy", packet["rows"][0])
        s["serial"] = 1
        accept(s, clock, msg=decision(code), data=packet)
        later = clock + timedelta(seconds=5)
        paper50.mark(s, later, [tick(later, 20135)])
        self.assertFalse(s["book"]["trades"])
        self.assertEqual(s["book"]["cash"], 10_000_000)
        self.assertEqual(s["today"]["rejected"], 1)
        self.assertEqual(s["outcomes"][code], "成交量不足")
