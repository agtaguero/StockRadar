import json
import unittest
from copy import deepcopy

from radar import execution16 as execution

DAY = "2025-12-17"
BEFORE = "2025-12-16"
ZERO = dict.fromkeys(execution.DEFAULT_COSTS, 0)


def flat(price=10, day=DAY):
    return dict(date=day, open=price, high=price, low=price, close=price, volume=200_000)


class OpeningExecution(unittest.TestCase):
    def trade(self, **options):
        request = dict(
            code="600000",
            side="buy",
            day=DAY,
            bar=flat(),
            previous=flat(day=BEFORE),
            qty=100,
            available=100,
        )
        request.update(options)
        result = execution.match(**request)
        json.dumps(result, allow_nan=False)
        return result

    def rejected(self, reason, **options):
        result = self.trade(**options)
        self.assertFalse(result["ok"])
        self.assertIn(reason, result["reason"])
        for key in result.keys() - {"ok", "reason"}:
            self.assertEqual(result[key], 0, key)

    def test_default_costs_and_partial_overrides(self):
        expected = dict(commissionBps=2.5, minCommission=5, stampBps=5, transferBps=0.1, slippageBps=5)
        rates = execution.validate_costs()
        self.assertEqual(rates, expected)
        rates.clear()
        changed = dict(minCommission=2.005, transferBps=0)
        self.assertEqual(
            execution.validate_costs(changed), dict(expected, minCommission=2.01, transferBps=0)
        )
        self.assertEqual(changed, dict(minCommission=2.005, transferBps=0))
        self.assertEqual(execution.DEFAULT_COSTS, expected)
        self.assertEqual(execution.validate_costs(ZERO), ZERO)

    def test_invalid_fees_never_default_silently(self):
        for invalid in ([], "5", False, {"other": 1}, {"minCommission": 1_000_001}):
            with self.assertRaises(ValueError):
                execution.validate_costs(invalid)
            self.rejected("", costs=invalid)
        for key in ZERO:
            for bad in (True, -1, "5", None, float("nan"), float("inf"), 1_000_001):
                with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                    execution.validate_costs({key: bad})
        self.rejected("费率", costs=dict(commissionBps=10001))

    def test_buy_sell_net_flows_and_tick_rounding(self):
        self.assertEqual(
            self.trade(),
            dict(
                ok=True,
                reason="",
                qty=100,
                price=10.01,
                open=10,
                amount=1001,
                commission=5,
                stamp=0,
                transfer=0.01,
                fees=5.01,
                slippage=1,
                cashFlow=-1006.01,
            ),
        )
        self.assertEqual(
            self.trade(side="sell"),
            dict(
                ok=True,
                reason="",
                qty=100,
                price=9.99,
                open=10,
                amount=999,
                commission=5,
                stamp=0.5,
                transfer=0.01,
                fees=5.51,
                slippage=1,
                cashFlow=993.49,
            ),
        )
        buy = self.trade(qty=10_000)
        self.assertEqual((buy["commission"], buy["transfer"], buy["cashFlow"]), (25.03, 1, -100126.03))
        self.assertEqual(self.trade(costs=ZERO)["cashFlow"], -1000)
        self.assertEqual(self.trade(side="sell", costs=ZERO)["cashFlow"], 1000)

    def test_round_each_fee_to_cents_before_adding_them(self):
        rates = dict(ZERO, commissionBps=0.05, transferBps=0.05, stampBps=0.05)
        self.assertEqual(self.trade(costs=rates)["fees"], 0.02)
        self.assertEqual(self.trade(costs=rates, side="sell")["fees"], 0.03)
        self.rejected("不足以支付交易费用", side="sell", costs=dict(minCommission=999))

    def test_budget_includes_all_charges_and_never_resizes_explicit_order(self):
        self.assertEqual(self.trade(qty=None, budget=1006.01)["qty"], 100)
        self.assertEqual(self.trade(qty=None, budget=2007.02)["qty"], 200)
        self.assertEqual(self.trade(qty=None, budget=2007.01)["qty"], 100)
        self.rejected("预算不足", qty=200, budget=2007.01)
        for small in (0, 1001, 1006, 1006.009):
            self.rejected("预算不足", qty=None, budget=small)
        for bad in (-1, "2007", True, 10**20, float("inf"), float("nan")):
            self.rejected("预算", budget=bad)
        self.rejected("委托股数", qty=None)

    def test_maximum_affordable_size_at_fee_and_increment_boundaries(self):
        for code, lot, increment in (("000001", 100, 100), ("688001", 200, 1)):
            for shares in (lot + increment, 2000, 4200, 210_000):
                params = dict(code=code, costs=dict(commissionBps=5.5, transferBps=0.31))
                needed = -self.trade(qty=shares, **params)["cashFlow"]
                exact = self.trade(qty=None, budget=needed, **params)
                below = self.trade(qty=None, budget=round(needed - 0.01, 2), **params)
                self.assertEqual((exact["qty"], below["qty"]), (shares, shares - increment))

    def test_lot_sizes_and_one_time_sale_of_odd_lot(self):
        for code in ("600000", "002001", "301001"):
            self.assertEqual((execution.minimum(code), execution.step(code)), (100, 100))
            self.rejected("100 股", code=code, qty=101)
            self.assertTrue(self.trade(code=code, side="sell", qty=57, available=57)["ok"])
            self.rejected("100 股", code=code, side="sell", qty=57, available=157)
        for code in ("688001", "689009"):
            self.assertEqual((execution.minimum(code), execution.step(code)), (200, 1))
            self.rejected("200 股", code=code, qty=199)
            self.rejected("200 股", code=code, qty=None, budget=1990, costs=ZERO)
            self.assertEqual(self.trade(code=code, qty=None, budget=2010, costs=ZERO)["qty"], 201)
            self.assertTrue(self.trade(code=code, qty=301)["ok"])
            self.rejected("200 股", code=code, qty=100, side="sell", available=300)
            self.assertTrue(self.trade(code=code, side="sell", qty=199, available=199)["ok"])

    def test_only_unlocked_shares_are_available_to_sell(self):
        for bad in (0, 99, -1, 100.0, True, "200", None):
            self.rejected("T+1", side="sell", available=bad)
        self.rejected("T+1", side="sell", available=100, qty=200)
        self.assertTrue(self.trade(side="sell", available=100, qty=100)["ok"])

    def test_order_identity_and_size_are_strict(self):
        for code in ("sh000300", "60000", "6000０0", "920000", 600000, None):
            with self.assertRaises(ValueError):
                execution.minimum(code)
            self.rejected("沪深", code=code)
        for qty in (0, -100, 100.0, "100", None, True, 10**20):
            self.rejected("股数", qty=qty)
        self.rejected("方向", side="BUY")
        self.rejected("单笔金额", qty=10**15)

    def test_adjacent_exchange_days_even_over_holidays(self):
        after = "2026-02-24"
        self.assertTrue(
            self.trade(day=after, bar=flat(day=after), previous=flat(day="2026-02-13"))["ok"]
        )
        for day in ("2026-02-23", "2025-12-14", "2025-02-29", "20251217", "0001-01-01", "", None, 1):
            self.rejected("交易日", day=day)
        for day in ("2025-12-15", DAY, "2025-12-18"):
            self.rejected("上一交易日", previous=flat(day=day))
        self.rejected("执行日", bar=flat(day=BEFORE))
        self.rejected("上一交易日", previous=None, bar=dict(flat(), prev=10))
        self.rejected("执行日", bar=None)

    def test_both_bars_must_be_confirmed_valid_and_tradable(self):
        for key, day in (("bar", DAY), ("previous", BEFORE)):
            for change, label in (
                (dict(suspended=True), "停牌"),
                (dict(volume=0), "无成交"),
                (dict(finalized=False), "未确认"),
                (dict(finalized=1), "未确认"),
                (dict(code="600001"), "代码"),
                (dict(amount=-1), "量价"),
                (dict(volume=True), "量价"),
                (dict(close=float("nan")), "量价"),
                (dict(open=0), "量价"),
                (dict(high=10.001), "量价"),
                (dict(low=11), "量价"),
                (dict(adjusted=True), "复权"),
            ):
                with self.subTest(key=key, change=change):
                    self.rejected(label, **{key: dict(flat(day=day), **change)})
        self.assertTrue(self.trade(bar=dict(flat(), amount=0, finalized=True, code="600000"))["ok"])

    def test_special_names_and_unreliable_previous_close(self):
        for name in ("*ST风险", " Ｓ ｔ 测试", "测试退", "C新股", "N新股", "XD除息", "XR除权", "DR除权"):
            self.rejected("特殊股票", name=name)
            self.rejected("特殊股票", bar=dict(flat(), name=name), name="普通股")
        self.rejected("特殊股票", previous=dict(flat(day=BEFORE), name="*ST风险"))
        self.rejected("除权", bar=dict(flat(), exRight=True))
        for prev in (10.01, None, "10", 10.001):
            self.rejected("除权", bar=dict(flat(), prev=prev))
        self.assertTrue(self.trade(bar=dict(flat(), prev=10))["ok"])

    def test_open_at_limit_blocks_only_the_queueing_direction_even_if_reopened(self):
        for code, upper, lower in (("600000", 11, 9), ("300001", 12, 8), ("688001", 12, 8)):
            opts = dict(code=code, qty=200, available=200)
            for bar in (flat(upper), dict(flat(upper), low=10, close=10)):
                self.rejected("涨停", bar=bar, **opts)
                self.assertTrue(self.trade(side="sell", bar=bar, **opts)["ok"])
            for bar in (flat(lower), dict(flat(lower), high=10, close=10)):
                self.rejected("跌停", side="sell", bar=bar, **opts)
                self.assertTrue(self.trade(bar=bar, **opts)["ok"])
            self.rejected("疑似除权", bar=flat(upper + 0.01), **opts)
            self.rejected("疑似除权", bar=flat(lower - 0.01), **opts)

    def test_half_up_price_limits_clip_actual_slippage(self):
        opts = dict(previous=flat(10.05, BEFORE), costs=dict(slippageBps=1000))
        buy = self.trade(bar=flat(11.05), **opts)
        sell = self.trade(side="sell", bar=flat(9.06), **opts)
        self.assertEqual((buy["price"], buy["slippage"]), (11.06, 1))
        self.assertEqual((sell["price"], sell["slippage"]), (9.05, 1))
        self.rejected("涨停", bar=flat(11.06), **opts)
        self.rejected("跌停", side="sell", bar=flat(9.05), **opts)

    def test_later_prices_and_volume_cannot_improve_or_invalidate_an_open_fill(self):
        for side in ("buy", "sell"):
            expected = self.trade(side=side)
            for close in (9, 10, 11):
                bar = dict(flat(), low=9, high=11, close=close, volume=100_000_000, amount=1_000_000_000)
                self.assertEqual(self.trade(side=side, bar=bar), expected)

    def test_flat_open_preview_is_read_only_and_does_not_guarantee_execution(self):
        previous = flat(day=BEFORE)
        rates = dict(slippageBps=10)
        saved = deepcopy((previous, rates))
        preview = execution.estimate_buy("600000", previous, 100, costs=rates)
        self.assertEqual(preview, self.trade(previous=previous, costs=rates))
        self.assertEqual((previous, rates), saved)
        self.rejected("预算不足", bar=flat(10.2), budget=-preview["cashFlow"], costs=rates)
        self.assertFalse(execution.estimate_buy("600000", None, 100)["ok"])


if __name__ == "__main__":
    unittest.main()
