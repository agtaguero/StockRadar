"""Pure, bounded projections shared by the research assistant and virtual-market checks."""

import math
from datetime import date
from statistics import stdev

from radar.ai import tool_protocol as protocol662
from radar.backtest import strategy_engine as sim26
from radar.base import sessions as trading
from radar.market import execution as execution16
from radar.market import snapshots as market50
from radar.strategy import formulas as formula26
from radar.strategy import indicators as indicators26

_TA = {
    "MA5": ("ma", 5),
    "MA10": ("ma", 10),
    "MA20": ("ma", 20),
    "MA60": ("ma", 60),
    "RSI14": ("rsi", 14),
    "布林上轨": ("bollUpper", 20),
    "布林下轨": ("bollLower", 20),
    "量比": ("volumeRatio", 5),
    "ATR14": ("atr", 14),
    "K": ("kdjK", 9),
    "D": ("kdjD", 9),
    "J": ("kdjJ", 9),
}


def sessions(day, count):
    end = date.fromisoformat(day)
    days = [day]
    for _ in range(count - 1):
        end = trading.previous_session(end)
        days.append(end.isoformat())
    return days[::-1]


def series(rows, period="D"):
    if not rows:
        return []
    data = formula26.prepare_series(rows)
    if not data.segments:
        return []
    last = data.segments[-1]
    if last.bars[-1]["date"] != rows[-1]["date"]:
        return []
    return last.frame(period).bars


def macd(bars):
    """Same 12/26/9 EMA initialization as the crossover in indicators26."""
    if len(bars) < 35:
        return {}
    fast = slow = bars[0]["close"]
    dea = 0
    for bar in bars:
        fast += (bar["close"] - fast) * 2 / 13
        slow += (bar["close"] - slow) * 2 / 27
        dea += (fast - slow - dea) * 2 / 10
    return dict(DIF=round(fast - slow, 4), DEA=round(dea, 4), MACD=round(2 * (fast - slow - dea), 4))


def technical(rows, period="D"):
    bars = series(rows, period)
    if not bars:
        return {}
    data = {}
    for label, (key, n) in _TA.items():
        value = indicators26.values(key, n, bars)[-1]
        if value is not None:
            data[label] = round(value, 4)
    data.update(macd(bars))
    if not data:
        return {}
    return {
        "周期": protocol662.PERIODS[period],
        "截至": bars[-1]["date"],
        "连续根数": len(bars),
        "收盘": bars[-1]["close"],
        **data,
    }


def risk(rows):
    bars = series(rows)[-61:]
    if len(bars) < 6:
        return {}
    peak = low = bars[0]["close"]
    falls = [0]
    changes = []
    for prev, bar in zip(bars, bars[1:]):
        close = bar["close"]
        peak = max(peak, close)
        low = min(low, close)
        falls.append(1 - close / peak)
        changes.append((close / prev["close"] - 1) * 100)
    amounts = [r.get("amount") for r in bars[-5:] if r.get("amount", 0) > 0]
    return {
        "截至": bars[-1]["date"],
        "连续根数": len(bars),
        "区间涨跌": f"{(bars[-1]['close'] / bars[0]['close'] - 1) * 100:.2f}%",
        "最大回撤": f"{max(falls) * 100:.2f}%",
        "日波动率": f"{stdev(changes):.2f}%",
        "最低收盘": low,
        "最高收盘": peak,
        "最差单日": f"{min(changes):.2f}%",
        **({"近五日均额": f"{sum(amounts) / 5e8:.3f}亿元"} if len(amounts) == 5 else {}),
    }


def describe(rule):
    def clause(c):
        if "logic" in c:
            join = " 且 " if c["logic"] == "all" else " 或 "
            return "（" + join.join(map(clause, c["conditions"])) + "）"
        metric = indicators26.BY_KEY[c["metric"]]
        duration = (str(c["days"]) if c["days"] else "") + protocol662.PERIODS[c["period"]]
        count = f"连续{c['streak']}期" if c.get("streak", 1) > 1 else ""
        return f"{count}{duration}{metric['label']} {c['op']} {c['value']}{metric['unit']}"

    return {
        "名称": rule["name"],
        "买入": clause(rule["buy"]),
        "卖出": clause(rule["sell"]),
        "止损": str(rule["stopLoss"]) + "%" if rule["stopLoss"] else "关闭",
        "止盈": str(rule["takeProfit"]) + "%" if rule["takeProfit"] else "关闭",
    }


def replay(rule, bars, names, codes, day, count, control):
    """Reuse the app's actual close-signal, next-open simulator with the task's frozen bars."""
    days = sessions(day, count)
    gaps = ["按当前样本回看，存在选择偏差。含模拟交易费用，不复权，未处理分红送转。"]
    if not all(trading.verified(date.fromisoformat(d)) for d in days):
        gaps.append("部分日期的交易日历未核实。")
    grouped = {c: {b["date"]: b for b in bars[c] if b["date"] <= day} for c in (*codes, market50.INDEX)}
    missing = sum(d not in grouped[c] for d in days for c in codes)
    if missing:
        gaps.append(f"个股缺少 {missing} 根日线，缺失日不补单。")
    if missing == count * len(codes):
        return [], gaps
    snapshot = dict(bars=grouped, names={c: names.get(c, c) for c in codes})
    params = dict(
        codes=codes, capital=100000, maxPositions=min(5, len(codes)), costs=execution16.validate_costs()
    )

    def check():
        market50.check(control)

    run = sim26._Segment(snapshot, days, params, check, control).simulate(rule)
    m = run["metrics"]
    row = {
        "样本": "、".join(codes),
        "规则": rule["name"],
        "起始": days[0],
        "结算": day,
        "本金": "100000元",
        "信号": run["signals"],
        "成交": m["filled"],
        "拒单": m["rejected"],
        "平仓": m["trades"],
        "期末权益": f"{m['final']:.2f}元",
        "收益率": f"{m['totalReturn']:.3f}%",
        "最大回撤": f"{m['maxDrawdown']:.3f}%",
    }
    if m.get("benchmarkReturn") is not None and math.isfinite(m["benchmarkReturn"]):
        row["沪深300"] = f"{m['benchmarkReturn']:.3f}%"
        row["超额"] = f"{m['excessReturn']:.3f}点"
    else:
        gaps.append("缺少同区间沪深 300 对照。")
    if not m["filled"]:
        gaps.append("没有成交，无法由此判断策略优劣。")
    elif m["trades"] < 20:
        gaps.append("平仓不足 20 笔，结果可能受个别交易影响。")
    if run.get("warnings"):
        gaps.append("存在资料或成交限制，正式验证请到策略回测页核对逐笔记录。")
    return [row], gaps
