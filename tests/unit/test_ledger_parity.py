"""逐笔重放 6.6.2（688bd3a18d73cace715b4024b68a57e2416959bd）的合成样本。

预期值来自该版本的固定回放。新实现只读取样本，不生成或更新预期值。
保留旧账本名称作为用例编号，金额单位和各引擎的取舍见 tests.support.ledger_replay。
"""

import hashlib
import json
import unittest
from copy import deepcopy
from pathlib import Path

from tests.support import ledger_replay as replay

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
REFERENCE = "96774e1f0ecee7174a4bd9e4a7f9c6219c816232695bfffc2cfbb34413164ddd"


def compare(expected, actual, path):
    """定位第一个差异。整数分、浮点数和布尔值即便数值相同也不能互换。"""
    if type(expected) is not type(actual):
        raise AssertionError(f"{path} 预期 {type(expected).__name__}，实际 {type(actual).__name__}")
    if isinstance(expected, dict):
        missing = expected.keys() - actual.keys()
        extra = actual.keys() - expected.keys()
        if missing or extra:
            raise AssertionError(f"{path} 缺少 {sorted(missing)}，多出 {sorted(extra)}")
        for key, value in expected.items():
            compare(value, actual[key], f"{path}.{key}")
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            raise AssertionError(f"{path} 预期 {len(expected)} 项，实际 {len(actual)} 项")
        for index, value in enumerate(expected):
            compare(value, actual[index], f"{path}[{index}]")
    elif expected != actual or (isinstance(expected, float) and expected.hex() != actual.hex()):
        raise AssertionError(f"{path} 预期 {expected!r}，实际 {actual!r}")


class LedgerParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = json.loads((FIXTURES / "ledger_inputs_6_6_2.json").read_text("utf-8"))
        cls.expected = json.loads((FIXTURES / "ledger_expected_6_6_2.json").read_text("utf-8"))

    def test_reference(self):
        data = replay.canonical_json(dict(inputs=self.inputs, outputs=self.expected))
        self.assertEqual(hashlib.sha256(data.encode("utf-8")).hexdigest(), REFERENCE)

    def check_case(self, name, run):
        result = run(deepcopy(self.inputs[name]))
        compare(self.expected[name], result, "outputs." + name)

    def test_matching_and_one_cent_budget_boundary(self):
        self.check_case("execution16", replay.match_orders)

    def test_reserved_orders_cancellations_and_reopening(self):
        self.check_case("paper16", replay.reserved_orders)

    def test_daily_rotation_across_market_holidays(self):
        self.check_case("portfolio16", replay.daily_portfolio)

    def test_statement_partial_sale_and_same_day_rejection(self):
        self.check_case("ledger37", replay.account_statement)

    def test_statement_bonus_dividend_tax_and_withdrawal(self):
        self.check_case("ledger37_rights", replay.account_statement)

    def test_minute_stop_limit_down_and_partial_exit(self):
        self.check_case("engine39", replay.minute_orders)

    def test_strategy_budget_and_lot_cost(self):
        self.check_case("book54", replay.strategy_book)

    def test_strategy_dividend_payment_and_share_listing(self):
        self.check_case("book54_rights", replay.strategy_book)

    def test_independent_intraday_rankings(self):
        self.check_case("ledger47", replay.local_session)

    def test_staged_trades_pause_and_weekly_settlement(self):
        self.check_case("paper50", replay.cloud_session)

    def test_factor_ties_missing_values_and_suspension(self):
        self.check_case("factors53", replay.factor_ranking)

    def test_selection_and_reasons_by_style(self):
        self.check_case("recommend50", replay.recommendations)
