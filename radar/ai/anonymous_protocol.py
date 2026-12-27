"""Historical simulator protocol.

Only opaque IDs, relative counters, coarse ranks and synthetic portfolio
percentages cross this boundary. No strings from an input dataset, user text
or model explanations are interpolated into the next request.
"""

import json
import math
import secrets
import string

from radar.backtest import portfolio_book as book54
from radar.base import usage as usage50
from radar.strategy import factors as factors53
from radar.strategy import formulas as formula26
from radar.strategy import versions as strategy54

BATCH = 80
SHORT = 40
TOP = 2
FINAL = 80
FEATURES = {
    "day": "ret1",
    "week": "ret5",
    "trend": "ret20",
    "activity": "amount",
    "flow": "inflow",
    "returnOnEquity": "roe",
    "growth": "profitGrowth",
    "cheap": "pe",
    "risk": "volatility",
}
LABELS = {
    "day": "当日表现",
    "week": "短期表现",
    "trend": "中期趋势",
    "activity": "流动性",
    "flow": "资金占比",
    "returnOnEquity": "净资产收益率",
    "growth": "利润增长",
    "cheap": "估值吸引力",
    "risk": "波动率",
}
MOTIVES = {
    "momentum": ("趋势较强", "buy", ("day", "week", "trend"), "high"),
    "quality": ("看重盈利或增长", "buy", ("returnOnEquity", "growth"), "high"),
    "value": ("估值相对低", "buy", ("cheap",), "high"),
    "flow": ("资金相对活跃", "buy", ("flow",), "high"),
    "reversal": ("短期回落，尝试反转", "buy", ("week", "day"), "low"),
    "defensive": ("偏好低波动", "buy", ("risk",), "low"),
    "weaken": ("价格或资金转弱", "sell", ("day", "week", "trend", "flow"), "low"),
    "risk": ("降低波动风险", "sell", ("risk",), "high"),
    "valuation": ("估值或经营承压", "sell", ("cheap", "returnOnEquity", "growth"), "low"),
    "reduce": ("调整虚拟仓位", "sell", tuple(LABELS), "any"),
}
HOLDS = {
    "trade": "已选择调整",
    "uncertain": "信号不足，观望",
    "protect": "控制风险，保持仓位",
    "patient": "等待更合适的时机",
}
SYSTEM = (
    "你在进行封闭的模拟操盘。不得检索、识别证券、推测日期、调用工具、使用外部事实或预测确定收益。"
    "仅依据本轮 JSON 的相对分档，决定下一交易日开盘的虚拟买卖或观望。"
    "candidates 按 columns 排列，首列为临时编号，其余 1 至 5 档从低到高，null 为缺失。"
    "day/week/trend 分别为当日、短期及中期强弱，activity 成交额，flow 主力净额占比，"
    "returnOnEquity 盈利，growth 利润增长，cheap 越高代表市盈率越低，risk 越高波动越大。"
    "portfolio 只含虚拟现金比例和持仓比例，均为百分点。"
    '只输出一个 JSON 对象 {"hold":"trade","orders":[{"id":"示例编号","side":"buy","size":10,'
    '"motive":"momentum","refs":["trend:5","risk:3"]}]}。每项必须引用该股 2 至 4 个不同且存在的分档，数字必须一致。'
    "无操作时 orders 为空数组，hold 选 uncertain、protect 或 patient。否则 hold 必须是 trade。"
    "买入 size 选 5、10、15 或 20，代表总虚拟资产百分比。卖出 size 只能是 100，表示全卖。"
    "买入依据 momentum 需价格强，quality 需盈利或增长强，value 需 cheap 高，flow 需 flow 高，"
    "defensive 需 risk 低，reversal 需 day 或 week 低。卖出依据 weaken 需价格或资金弱，risk 需波动高，"
    "valuation 需盈利、增长或 cheap 低，reduce 表示调整持仓。强或高指 4 或 5 档，弱或低指 1 或 2 档。"
    "不得重复同一编号。scout 只提名最多两只未持有股票，用买入格式，不成交。"
    "decide 才是最终决定，最多五笔，不能买已持有或卖未持有。可以不买。"
)


class Rejected(ValueError):
    pass


class Budget(RuntimeError):
    pass


class Stopped(InterruptedError):
    pass


class Usage(dict):
    record_model = True


class Identifiers:
    def __init__(self):
        self.ids = {}
        self.map = {}

    def alias(self, code):
        if code not in self.ids:
            while True:
                key = "Q" + "".join(secrets.choice(string.ascii_uppercase) for _ in range(6))
                if key not in self.map:
                    self.ids[code] = key
                    self.map[key] = code
                    break
        return self.ids[code]


def level(percentile):
    if percentile is None:
        return None
    return min(5, int(percentile // 20) + 1)


def features(samples, ids):
    """Rank usable members independently each day. Absent data stays absent."""
    usable = {k: s for k, s in samples.items() if s.member and not s.reason}
    out = {ids.alias(k): [] for k in usable}
    for field, k in FEATURES.items():
        ranks = factors53.ranks(
            {
                code: s.features[k]
                for code, s in usable.items()
                if factors53.valid_number(s.features.get(k))
            }
        )
        for c in usable:
            v = ranks.get(c)
            if field == "cheap" and v is not None:
                v = 100 - v
            out[ids.alias(c)].append(level(v))
    return out


def _fraction(n, equity):
    return min(100, max(0, 5 * round(20 * n / equity))) if equity > 0 else 0


def portfolio(book, ids):
    return dict(
        cash=_fraction(book.cash, book.equity),
        positions={
            ids.alias(c): _fraction(lot.value, book.equity) for c, lot in sorted(book.lots.items())
        },
    )


def request(number, kind, keys, features, account):
    if kind not in ("scout", "decide") or type(number) is not int or not 1 <= number <= 650:
        raise ValueError("模拟轮次不符")
    if len(keys) > BATCH + 5 or len(keys) != len(set(keys)):
        raise ValueError("分组超过上限或出现重复标识")
    payload = dict(
        round=number,
        stage=kind,
        columns=["id", *FEATURES],
        portfolio=account,
        candidates=[[k, *features[k]] for k in keys],
    )
    # Validate the final, serializable shape, including the virtual account.
    positions = account.get("positions")

    def valid(k):
        return (
            isinstance(k, str)
            and len(k) == 7
            and k[0] == "Q"
            and all(c in string.ascii_uppercase for c in k[1:])
        )

    if (
        set(account) != {"cash", "positions"}
        or not isinstance(positions, dict)
        or len(positions) > 5
        or not all(valid(k) for k in positions)
        or not all(
            type(v) is int and 0 <= v <= 100 and v % 5 == 0
            for v in [account["cash"], *positions.values()]
        )
    ):
        raise ValueError("虚拟账户的脱敏检查未通过")
    for row in payload["candidates"]:
        if (
            not valid(row[0])
            or len(row) != len(FEATURES) + 1
            or not all(v is None or type(v) is int and 1 <= v <= 5 for v in row[1:])
        ):
            raise ValueError("候选特征的脱敏检查未通过")
    return payload


def _check(o, rows, held, scout):
    if not isinstance(o, dict) or set(o) != {"id", "refs", "motive", "size", "side"}:
        raise Rejected("交易字段不完整或含额外内容")
    k, side, refs, motive, size = (o[n] for n in ("id", "side", "refs", "motive", "size"))
    if not isinstance(k, str) or k not in rows or side not in ("buy", "sell"):
        raise Rejected("编号或方向不在本次允许范围")
    if (
        type(size) is not int
        or (side == "buy" and (size not in (5, 10, 15, 20) or k in held))
        or (side == "sell" and (size != 100 or k not in held or scout))
    ):
        raise Rejected("持仓方向或虚拟仓位无效")
    if (
        not isinstance(refs, list)
        or not 2 <= len(refs) <= 4
        or not isinstance(motive, str)
        or motive not in MOTIVES
    ):
        raise Rejected("缺少可核对的依据")
    values = {key: value for key, value in zip(FEATURES, rows[k]) if value is not None}
    expected = {f"{name}:{level}": name for name, level in values.items()}
    if any(not isinstance(r, str) or r not in expected for r in refs) or len(set(refs)) != len(refs):
        raise Rejected("引用的指标缺失、重复或与原始分档不符")
    _, direction, fields, relation = MOTIVES[motive]
    if side != direction or not any(
        expected[r] in fields
        and (
            relation == "any"
            or (relation == "high" and values[expected[r]] >= 4)
            or (relation == "low" and values[expected[r]] <= 2)
        )
        for r in refs
    ):
        raise Rejected("交易理由与引用证据不一致")


def parse(raw, payload):
    if not isinstance(raw, str) or len(raw) > 12000:
        raise Rejected("回答超出长度限制")
    try:
        data = json.loads(raw, object_pairs_hook=formula26._unique)
    except (ValueError, RecursionError) as exc:
        raise Rejected("未收到唯一、完整的结构化回答") from exc
    scout = payload["stage"] == "scout"
    if (
        not isinstance(data, dict)
        or set(data) != {"hold", "orders"}
        or not isinstance(data["orders"], list)
        or len(data["orders"]) > (TOP if scout else 5)
        or not isinstance(data["hold"], str)
        or data["hold"] not in HOLDS
        or bool(data["orders"]) != (data["hold"] == "trade")
    ):
        raise Rejected("选择数量、观望原因或回答格式无效")
    seen = set()
    rows = {row[0]: row[1:] for row in payload["candidates"]}
    for o in data["orders"]:
        _check(o, rows, payload["portfolio"]["positions"], scout)
        if o["id"] in seen:
            raise Rejected("同一编号重复决策")
        seen.add(o["id"])
    return data


def explain(o):
    parts = [MOTIVES[o["motive"]][0]]
    for ref in o["refs"]:
        k, v = ref.split(":")
        parts.append(f"{LABELS[k]}第 {v} 档")
    return " · ".join(parts)


def demo_reply(payload):
    """Protocol fixture for an explicitly labelled, free and offline walkthrough."""
    held = payload["portfolio"]["positions"]
    orders = []
    for row in payload["candidates"]:
        k = row[0]
        vals = {key: v for key, v in zip(FEATURES, row[1:]) if v is not None}
        if len(vals) < 2:
            continue
        sell = k in held
        if sell and (payload["stage"] == "scout" or payload["round"] % 3):
            continue
        if not sell and vals.get("day", 0) < 4:
            continue
        refs = [f"{name}:{v}" for name, v in vals.items()][:2]
        orders.append(
            dict(
                id=k,
                side="sell" if sell else "buy",
                size=100 if sell else 20,
                motive="reduce" if sell else "momentum",
                refs=refs,
            )
        )
        if len(orders) >= 2:
            break
    return strategy54.canonical(dict(hold="trade" if orders else "uncertain", orders=orders))


def bins(day, mode, held):
    keys = sorted(k for k in day if k not in held)
    if mode == "short":
        # A fixed PUBLIC filter, unrelated to a saved strategy, watch list or user's portfolio.
        def key(k):
            r = day[k]
            return (-(r[2] or 0), -(r[3] or 0), -(r[1] or 0), k)

        # A common shortlist is fixed before considering any account's holdings.
        return [k for k in sorted(day, key=key)[:SHORT] if k not in held]
    return keys


def upper(size, mode):
    if not size:
        return 0
    if mode == "short" or size <= FINAL:
        return 1
    calls = 0
    while size > FINAL:
        groups = math.ceil(size / BATCH)
        calls += groups
        size = groups * TOP
    return calls + 1


def totals():
    return dict(attempted=0, accepted=0, errors=0, estimated=0, versions=[], **usage50.counts())


def price(stats, params):
    if params.get("plan") or not stats["reports"]:
        return None
    return round(
        (stats["inputTokens"] * params["rateIn"] + stats["outputTokens"] * params["rateOut"])
        / 1_000_000,
        6,
    )


class Agent:
    def __init__(self, params, ids, ask):
        self.params, self.ids, self.ask = params, ids, ask
        self.stats = totals()
        self.audit = []

    def call(self, payload):
        stats = self.stats
        if stats["attempted"] >= self.params["calls"]:
            raise Budget("达到预授权的调用次数")
        if stats["attempted"] and not self.params.get("sample"):
            if stats["reports"] != stats["attempted"]:
                raise Budget("服务未报告完整用量，已停止后续请求")
            if stats["inputTokens"] + stats["outputTokens"] >= self.params["tokens"]:
                raise Budget("达到已报告的令牌停止线")
        user = strategy54.canonical(payload)
        record = dict(
            number=stats["attempted"] + 1,
            request=payload,
            hash=strategy54.digest(payload),
            accepted=False,
        )
        self.audit.append(record)
        usage = Usage()
        stats["attempted"] += 1
        try:
            raw = self.ask(payload["stage"], SYSTEM, user, usage)
            answer = parse(raw, payload)
            record.update(accepted=True, answer=answer)
            stats["accepted"] += 1
            return answer
        except (Stopped, InterruptedError):
            record["error"] = "已撤销或停止，本轮回答未采用"
            raise
        except Rejected as exc:
            record["error"] = str(exc)
            stats["errors"] += 1
            raise
        except Exception as exc:
            stats["errors"] += 1
            record["error"] = "服务未返回可核对的答复，未采用操作"
            raise Rejected(record["error"]) from exc
        finally:
            usage50.record(stats, usage)
            record["usage"] = {k: usage[k] for k in usage50.KEYS if k in usage}
            if usage.get("model") and usage["model"] not in stats["versions"]:
                stats["versions"].append(usage["model"])
            stats["estimated"] = price(stats, self.params)

    def decide(self, day, number, book):
        account = portfolio(book, self.ids)
        held = account["positions"]
        candidates = bins(day, self.params["selection"], held)
        initial = len(candidates)
        while len(candidates) > FINAL:
            shortlist = []
            for i in range(0, len(candidates), BATCH):
                key = candidates[i : i + BATCH]
                reply = self.call(request(number, "scout", key, day, account))
                shortlist.extend(r["id"] for r in reply["orders"])
            candidates = shortlist
        keys = [k for k in held if k in day] + candidates
        if not keys:
            return [], "没有可核对的候选，未下达委托", initial
        answer = self.call(request(number, "decide", keys, day, account))
        orders = []
        for o in answer["orders"]:
            orders.append(
                book54.order(
                    self.ids.map[o["id"]],
                    o["side"],
                    explain(o),
                    size=o["size"],
                    alias=o["id"],
                    refs=o["refs"],
                )
            )
        return orders, HOLDS[answer["hold"]], initial
