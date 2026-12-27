"""A small, numeric feedback loop. Never replay model prose, broker data or diagnostics."""

from radar.backtest import execution_ledger as ledger47
from radar.backtest import lots as lots50
from radar.market.snapshots import INDEX, stamp, stock

# Local explanations may contain private filters, a note, or an upstream error.
# Only publish predetermined outcomes for the immediately preceding decision.
REJECTIONS = {
    lots50.EXCEEDS: "追加额度不足",
    lots50.UNAVAILABLE: "T+1 可卖股数不足",
    lots50.INVALID: "股数不合规",
    "没有该股模拟持仓": "无持仓",
    "当日买入，T+1 尚不可卖": "T+1 不可卖",
    "本轮不重复加仓": "不加仓",
    "单笔超过初始资金的仓位上限": "超单股预算",
    "已满仓位上限": "持仓数量已满",
    "可用现金不足，未擅自缩减预算": "现金不足",
    "相对决策报价偏离超过 2.5%，请重新观察": "价格偏离",
    "触及涨停，禁止买入": "涨停",
    "触及跌停，禁止卖出": "跌停",
    "股数超过当日累计成交量的 1%": "成交量不足",
    "预算不足以买入 100 股并支付费用": "未满足最低买入预算",
    "预算不足以买入 200 股并支付费用": "未满足最低买入预算",
}
OTHER = "未通过本地校验"
FILLED, EXPIRED, CANCELLED = "已成交", "已失效", "已撤销"
ALLOWED = {FILLED, EXPIRED, CANCELLED, OTHER, *REJECTIONS.values()}


def outcome(s, order, result):
    if (s.get("lastDecision") or {}).get("number") == order["number"]:
        s.setdefault("outcomes", {})[order["code"]] = result if result in ALLOWED else OTHER


def previous(s, t):
    last = s.get("lastDecision")
    if not last or last["time"] > stamp(t):
        return None
    rows = []
    for order in last["orders"]:
        c = order["code"]
        status = s.get("outcomes", {}).get(c)
        if not stock(c) or order["side"] not in ("buy", "sell") or type(order["amount"]) is not int:
            continue
        rows.append(
            dict(
                code=c,
                action=order["side"],
                budget=order["amount"],
                **({"sellQty": order["sellQty"]} if type(order.get("sellQty")) is int else {}),
                result=status if status in ALLOWED else "无确认结果",
            )
        )
    return dict(at=last["time"], orders=rows)


def account(s, quotes):
    """Round-trip cents only once, at the JSON boundary. Don't invent a market baseline."""
    b = s["book"]
    day = s["today"]
    v = ledger47.summary(b, s["config"]["capital"] * 100)
    missing = sorted(c for c in b["holdings"] if c not in quotes or c in s["frozen"])
    info = dict(
        **{k: v[k] / 100 for k in ("equity", "pnl", "floating", "realized", "fees")},
        returnPct=v["rate"],
        sampledMaxDrawdownPct=v["drawdown"],
        missingQuotes=missing,
        todayOrders=day["orders"],
        todayUnfilled=day["rejected"],
        todaySamplingGaps=day["gaps"],
        todayDecisions=day["decisions"],
    )
    idx = s["index"]
    tick = quotes.get(INDEX)
    if (
        idx
        and tick
        and idx["asof"] == tick["time"]
        and idx["mark"] == tick["price"]
        and idx["since"][:10] == s["dates"][0]
        and (not b["trades"] or b["trades"][0]["time"] >= idx["since"])
    ):
        info["benchmark"] = dict(
            since=idx["since"],
            asof=idx["asof"],
            returnPct=round(100 * (idx["mark"] / idx["start"] - 1), 4),
        )
    return info
