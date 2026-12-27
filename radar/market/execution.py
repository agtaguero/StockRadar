"""回测和模拟账户共用的开盘撮合。内部金额单位为分，接口单位为元。"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from radar.base import price_rules
from radar.base import sessions as trading
from radar.base.symbols import STOCK as _STOCK
from radar.market.bar_inputs import valid_bar

DEFAULT_COSTS = dict(commissionBps=2.5, minCommission=5, stampBps=5, transferBps=0.1, slippageBps=5)
# 限制单笔规模，确保传入界面再读回时仍可区分每一分。
_MAX_FEN = 10**15


def amount_fen(n):
    """将已经按分计价的元金额还原为整数分，保留现金流方向。报价和预算另行校验。"""
    return round(n * 100)


def fill_amounts_fen(fill, fields):
    """按账本给定的列顺序还原成交金额。滑点已含在成交价中。"""
    return {key: amount_fen(fill[key]) for key in fields}


def validate_costs(costs=None):
    """支持只改部分费用，返回独立、可序列化的完整配置。"""
    if costs is None:
        return DEFAULT_COSTS.copy()
    if not isinstance(costs, dict) or costs.keys() - DEFAULT_COSTS.keys():
        raise ValueError("交易费用设置格式或字段无效")
    result = {**DEFAULT_COSTS, **costs}
    for key, value in result.items():
        if key == "minCommission":
            if type(value) not in (int, float) or not 0 <= value <= 1_000_000:
                raise ValueError("最低佣金须在 0 至 100 万元之间")
            result[key] = _minimum_fee(value) / 100
        elif type(value) not in (int, float) or not 0 <= value <= 10_000:
            raise ValueError("费率和滑点须在 0 至 10000 个基点之间")
    return result


def minimum(code):
    """最小买入股数。"""
    if not isinstance(code, str) or not _STOCK.fullmatch(code):
        raise ValueError("仅支持沪深 A 股六位代码")
    return 200 if code.startswith("68") else 100


def step(code):
    """达到最小申报股数后的买入增量。"""
    return 1 if minimum(code) == 200 else 100


@lru_cache(maxsize=128)
def _minimum_fee(yuan):
    return int((Decimal(str(yuan)) * 100).to_integral_value(rounding=ROUND_HALF_UP))


@lru_cache(maxsize=128)
def _rate(bps):
    numerator, denominator = Decimal(str(bps)).as_integer_ratio()
    return numerator, denominator * 10_000


def prorate_fen(total, numerator, denominator):
    """非负整数分按整数比例分摊，恰好半分向上取整。批次和尾差由各账本处理。"""
    return (total * numerator + denominator // 2) // denominator


def _charge(fen, bps):
    numerator, denominator = _rate(bps)
    return prorate_fen(fen, numerator, denominator)


def _fees(amount, sell, costs):
    commission = max(_minimum_fee(costs["minCommission"]), _charge(amount, costs["commissionBps"]))
    stamp = _charge(amount, costs["stampBps"]) if sell else 0
    transfer = _charge(amount, costs["transferBps"])
    return commission, stamp, transfer


def _affordable(price, increment, budget, costs):
    # 含最低佣金和逐项取整后，总支出仍随股数单调递增。
    low, high = 0, budget // (price * increment)
    while low < high:
        mid = (low + high + 1) // 2
        amount = price * increment * mid
        if amount + sum(_fees(amount, False, costs)) <= budget:
            low = mid
        else:
            high = mid - 1
    return low * increment


def _check_name(name):
    if not isinstance(name, str):
        raise ValueError("股票简称无效")
    if name and (issue := price_rules.name_warning(name)):
        raise ValueError(f"特殊股票暂停撮合（{issue}）")


def _check_bar(code, bar, day, label):
    if not isinstance(bar, dict):
        raise ValueError(f"{label}日线缺失")
    if bar.get("date") != day or bar.get("code", code) != code:
        raise ValueError(f"{label}日线日期或代码不符")
    if bar.get("finalized", True) is not True:
        raise ValueError(f"{label}日线未确认收盘")
    if bar.get("suspended") or bar.get("volume") == 0:
        raise ValueError(f"{label}停牌或无成交")
    if bar.get("adjusted") or bar.get("exRight"):
        raise ValueError(f"{label}为复权或除权数据")
    _check_name(bar.get("name", ""))
    if not valid_bar(bar, code) or not all(
        price_rules.price_fen(bar[k]) for k in ("open", "high", "low", "close")
    ):
        raise ValueError(f"{label}日线量价无效或价格未按分报价")


def _previous_day(day):
    try:
        session = date.fromisoformat(day)
        if session.isoformat() == day and trading.is_session(session):
            return trading.previous_session(session).isoformat()
    except (TypeError, ValueError, OverflowError):
        pass
    raise ValueError("执行日须为 YYYY-MM-DD 格式的沪深交易日")


def _price(code, sell, opening, close, costs):
    upper, lower = price_rules.bounds(close, 20 if code.startswith(("30", "68")) else 10)
    if lower <= 0 or not lower <= opening <= upper:
        raise ValueError("开盘价超出涨跌停估算范围或限价无效，疑似除权或特殊交易")
    if not sell and opening == upper:
        raise ValueError("开盘涨停（含一字涨停），不买入")
    if sell and opening == lower:
        raise ValueError("开盘跌停（含一字跌停），不卖出")
    slip = _charge(opening, costs["slippageBps"])
    return max(lower, opening - slip) if sell else min(upper, opening + slip)


def _fill(code, sell, opening, close, costs, qty, budget, available):
    costs = validate_costs(costs)
    price = _price(code, sell, opening, close, costs)
    lot, increment = minimum(code), step(code)
    if not sell and budget is not None:
        if type(budget) not in (int, float) or not 0 <= budget <= _MAX_FEN // 100:
            raise ValueError("买入预算须为有效的非负金额")
        budget = int(Decimal(str(budget)) * 100)
        if qty is None:
            qty = _affordable(price, increment, budget, costs)
            if qty < lot:
                raise ValueError(f"预算不足以买入 {lot} 股并支付费用")
    if type(qty) is not int or not 0 < qty <= 10**15:
        raise ValueError("委托股数须为有效正整数")
    if sell and (type(available) is not int or not qty <= available <= 10**15):
        raise ValueError("T+1 可卖股数不足或无效")
    if not (sell and qty == available) and (qty < lot or qty % increment):
        raise ValueError(f"申报须至少 {lot} 股，按 {increment} 股递增，零股可一次卖清")
    amount = price * qty
    commission, stamp, transfer = _fees(amount, sell, costs)
    fees = commission + stamp + transfer
    flow = (amount if sell else -amount) - fees
    if max(amount, abs(flow)) > _MAX_FEN:
        raise ValueError("单笔金额超出支持范围")
    if sell and flow <= 0:
        raise ValueError("卖出金额不足以支付交易费用")
    if not sell and budget is not None and -flow > budget:
        raise ValueError("买入预算不足以支付指定股数和费用")
    return dict(
        ok=True,
        reason="",
        qty=qty,
        price=price / 100,
        open=opening / 100,
        amount=amount / 100,
        commission=commission / 100,
        stamp=stamp / 100,
        transfer=transfer / 100,
        fees=fees / 100,
        slippage=abs(opening - price) * qty / 100,
        cashFlow=flow / 100,
    )


def _reject(error):
    return dict(
        ok=False,
        reason=str(error),
        qty=0,
        price=0,
        open=0,
        amount=0,
        commission=0,
        stamp=0,
        transfer=0,
        fees=0,
        slippage=0,
        cashFlow=0,
    )


def match_tick(quote, *, sell_qty=None, budget=None, costs=None):
    """Match an already time-checked continuous-session quote without inventing a daily bar."""
    try:
        code = quote["code"]
        minimum(code)
        _check_name(quote["name"])
        price, prev = price_rules.price_fen(quote["price"]), price_rules.price_fen(quote["prev"])
        if not price or not prev or not quote["name"] or quote.get("suspended"):
            raise ValueError("报价无效或停牌")
        sell = sell_qty is not None
        if sell == (budget is not None):
            raise ValueError("须指定买入预算或可卖股数")
        fill = _fill(code, sell, price, prev, costs, sell_qty, budget, sell_qty)
        fill["quote"] = fill.pop("open")
        return fill
    except (KeyError, TypeError, ValueError) as exc:
        return {"ok": False, "reason": str(exc).replace("开盘", "盘中")}


def match(
    code,
    side,
    day,
    bar,
    previous,
    *,
    costs=None,
    qty=None,
    budget=None,
    available=0,
    name="",
    reference=None,
    halted=(),
):
    """执行日开盘整单模拟撮合。调用方按 T+1 提供可卖股数、按账户余额限制买入预算。"""
    try:
        minimum(code)
        if side not in ("buy", "sell"):
            raise ValueError("委托方向须为 buy 或 sell")
        before = _previous_day(day)
        # A replay may document a contiguous chain of suspended sessions
        # before a sale. Keep the original previous-day requirement otherwise.
        if halted:
            if side != "sell" or not isinstance(halted, tuple):
                raise ValueError("仅卖出时可核对连续停牌日")
            for session in reversed(halted):
                if session != before:
                    raise ValueError("停牌日期不连续，无法核对复牌参考价")
                before = _previous_day(session)
        _check_name(name)
        _check_bar(code, bar, day, "执行日")
        _check_bar(code, previous, before, "上一交易日")
        close = price_rules.price_fen(previous["close"])
        actual = close
        if reference is not None:
            close = price_rules.price_fen(reference)
            if not close:
                raise ValueError("无效的除权参考价")
        if "prev" in bar and price_rules.price_fen(bar["prev"]) not in (actual, close):
            raise ValueError("昨收与上一交易日收盘不符，疑似除权或日线异常")
        # 仅将昨收和开盘价用于盘口判断，不能根据全天是否开板、盘中价差等回填成交通知。
        return _fill(
            code,
            side == "sell",
            price_rules.price_fen(bar["open"]),
            close,
            costs,
            qty,
            budget,
            available,
        )
    except ValueError as error:
        return _reject(error)


def estimate_buy(code, previous, qty, *, costs=None, budget=None, name=""):
    """仅供委托前估算。假设平开，不生成执行日日线，也不保证次日成交。"""
    try:
        minimum(code)
        _check_name(name)
        day = previous.get("date") if isinstance(previous, dict) else None
        _check_bar(code, previous, day, "决策日")
        close = price_rules.price_fen(previous["close"])
        return _fill(code, False, close, close, costs, qty, budget, 0)
    except ValueError as error:
        return _reject(error)
