"""Read-only research tools. Inputs and outputs have two independent, narrow allowlists."""

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from radar.ai import analysis as analysis662
from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import materials as material662
from radar.ai import tool_protocol as protocol662
from radar.market import inputs as research50
from radar.market import snapshots as market50
from radar.strategy import formulas as formula26
from radar.strategy import rules as rules21

_STEPS = (3, 5, 8)
_FINANCE = {
    "pe": ("市盈率", "倍"),
    "pb": ("市净率", "倍"),
    "roe": ("净资产收益率", "%"),
    "profitGrowth": ("净利润同比", "%"),
    "revenueGrowth": ("营收同比", "%"),
    "operatingCashYi": ("经营现金流", "亿元"),
    "margin": ("毛利率", "%"),
    "debt": ("负债率", "%"),
}
_UNITS = {
    "pct": "%",
    "amount": "亿元",
    "turnover": "%",
    "price": "元",
    "pe": "倍",
    "pb": "倍",
    "roe": "%",
    "growth": "%",
    "main": "万元",
}
_LABELS = {k: v.removesuffix(_UNITS[k]) for k, v in protocol662.SCREEN.items()}
_PRIVATE = {"paper", "holdings"}
_EXERCISE = ("screen", "technical", "risk", "backtest")
EXAMPLE = "从成交额靠前的股票中选取两只，核对趋势和波动，再用放量突破规则回看六十个交易日。"


def _weights(db):
    weights = {}
    for code, qty, cost in db.execute("SELECT code,qty,cost FROM positions WHERE qty>0"):
        if not (
            market50.stock(code)
            and research50.number(qty)
            and research50.number(cost)
            and qty > 0
            and cost > 0
        ):
            raise ValueError("有持仓无法计算成本占比，请先检查持仓管理")
        weights[code] = qty * cost
    if not 1 <= len(weights) <= 60:
        raise ValueError("集中度分析支持 1 至 60 只有效持仓")
    total = sum(weights.values())
    return {
        k: round(100 * v / total, 2) for k, v in sorted(weights.items(), key=lambda x: (-x[1], x[0]))
    }


def _paper(db):
    """A bounded projection, never expose trading prompts, logs, quantities, prices or model names."""
    state = audit50.read(db)
    if not state:
        raise ValueError("还没有可复盘的云端模拟记录")
    summary = paper50.summary(state)
    trades = state["book"]["trades"]
    row = {
        "虚拟成交笔数": len(trades),
        "盈利卖出笔数": summary["wins"],
        "亏损卖出笔数": summary["losses"],
    }
    for k, label in (("rate", "账面收益"), ("benchmark", "沪深300"), ("excess", "超额")):
        if research50.number(summary.get(k)):
            row[label] = str(summary[k]) + ("点" if k == "excess" else "%")
    items = [row]
    for t in trades[-10:]:
        if (
            market50.stock(t.get("code"))
            and t.get("side") in ("买入", "卖出")
            and isinstance(t.get("time"), str)
            and market50.stamp(datetime.fromisoformat(t["time"])) == t["time"]
        ):
            items.append({"代码": t["code"], "方向": t["side"], "成交时间": t["time"]})
    return items


@dataclass(frozen=True, repr=False)
class Seed:
    path: Path
    mode: str
    question: str
    steps: int
    exercise: bool
    fresh: bool
    quotes: dict
    watch: tuple | None
    weights: dict
    paper: list

    @property
    def holding_codes(self):
        return tuple(self.weights)[:12]

    def allowed(self):
        if self.exercise:
            return _EXERCISE
        return tuple(
            k
            for k in protocol662.TOOLS
            if k not in _PRIVATE or (k == "paper" and self.paper) or (k == "holdings" and self.weights)
        )

    def scope(self):
        return dict(
            question=self.question,
            steps=self.steps,
            mode=self.mode,
            exercise=self.exercise,
            fresh=self.fresh,
            watch=list(self.watch or ()),
            holdings={k: self.weights[k] for k in self.holding_codes},
            holdingCount=len(self.weights),
            paper=self.paper,
            tools=[protocol662.TOOLS[k] for k in self.allowed()],
        )

    def __reduce_ex__(self, protocol):
        raise TypeError("研究范围仅存于本机内存")


def capture(core, x):
    """Qt thread. Freeze the optional personal projections at consent, not at model call time."""
    for key in ("exercise", "watch", "holdings", "paper", "fresh"):
        if type(x.get(key, False)) is not bool:
            raise ValueError("请明确选择研究范围")
    exercise = x.get("exercise", False)
    if exercise and any(x.get(k) for k in ("watch", "holdings", "paper", "fresh")):
        raise ValueError("内置演练仅使用合成行情")
    mode = "demo" if exercise else core.mode
    steps = 5 if exercise else x.get("steps", 5)
    if type(steps) is not int or steps not in _STEPS:
        raise ValueError("研究轮数可选 3、5 或 8")
    question = EXAMPLE if exercise else protocol662.clean(x.get("question"))
    if mode == "demo" and x.get("fresh"):
        raise ValueError("演示库不能联网补充行情")
    db = core.db.connection if any(x.get(k) for k in ("watch", "holdings", "paper")) else None
    watch = None
    if x.get("watch"):
        watch = tuple(
            r[0]
            for r in db.execute(
                "SELECT DISTINCT code FROM watch WHERE group_name<>'黑名单' ORDER BY code"
            )
            if market50.stock(r[0])
        )
        if not 1 <= len(watch) <= 200:
            raise ValueError("请选择包含 1 至 200 只有效沪深股票的自选范围")
    weights = _weights(db) if x.get("holdings") else {}
    paper = _paper(db) if x.get("paper") else []
    codes = (
        set(watch or ()) | set(tuple(weights)[:12]) | set(re.findall(r"(?<!\d)[0-9]{6}(?!\d)", question))
    )
    quotes = {}
    if mode == "live":
        quotes = {c: core.q[c].copy() for c in codes if market50.stock(c) and c in core.q}
    return Seed(
        core.home / f"{mode}.sqlite3",
        mode,
        question,
        steps,
        exercise,
        x.get("fresh", False),
        quotes,
        watch,
        weights,
        paper,
    )


def _fmt(field, value):
    return f"{value:.3f}".rstrip("0").rstrip(".") + _UNITS[field]


def _source(sources):
    return "、".join(sorted(sources)) or "未取得可核实来源"


def _criteria(args):
    labels = [
        _LABELS[f["field"]] + f["op"] + str(f["value"]) + _UNITS[f["field"]] for f in args["filters"]
    ]
    if args["sector"]:
        labels.insert(0, "行业包含" + args["sector"])
    labels.append(
        "按"
        + _LABELS[args["by"]]
        + ("升序" if args["ascending"] else "降序")
        + f"取前 {args['take']} 只"
    )
    return "，".join(labels)


class Tools:
    def __init__(self, seed, cancel, progress):
        self.seed = seed
        self.data = material662.Materials(seed, cancel, progress)
        self.draft = None
        self.draft_id = ""

    def _screen(self, a):
        data = self.data
        pool = data.pool
        keys = list(dict.fromkeys([a["by"], *[f["field"] for f in a["filters"]]]))
        need_report = bool(set(keys) & {"pe", "pb", "roe", "growth"})
        reports = data.financial(pool) if need_report else {}
        flow = data.flow(pool) if "main" in keys and data.quote_day >= data.day else {}
        gaps = []
        source = data.source or "无行情"
        if need_report or "main" in keys:
            if not data.example and (flow or any(reports.values())):
                source += " · 东方财富"
            gaps.append("筛选使用已取得的财务或资金资料，不为全市场逐只补取。")
        if "main" in keys and data.quote_day > data.day:
            gaps.append("盘中按上一收盘日的资金数据筛选。")
        values = []
        missing = 0
        unknown = 0
        for i, c in enumerate(pool):
            if i % 250 == 0:
                data.check()
            sector = data.sectors.get(c, "")
            if a["sector"] and a["sector"] not in sector:
                unknown += not sector
                continue
            q = data.quotes[c]
            r = reports.get(c, {})
            if (
                r.get("reportPublished", "") > data.quote_day
                or r.get("valuationDay", "") > data.quote_day
            ):
                r = {
                    k: v
                    for k, v in r.items()
                    if (
                        k in ("pe", "pb", "valuationDay") and r.get("valuationDay", "") <= data.quote_day
                    )
                    or (
                        k not in ("pe", "pb", "valuationDay")
                        and r.get("reportPublished", "") <= data.quote_day
                    )
                }
            v = dict(
                pct=market50.pct(q),
                amount=q["amount"] / 1e8,
                turnover=q.get("turnoverPct"),
                price=q["price"],
                pe=r.get("pe"),
                pb=r.get("pb"),
                roe=r.get("roe"),
                growth=r.get("profitGrowth"),
                main=flow[c]["main"] / 1e4 if c in flow else None,
            )
            if any(not research50.number(v.get(k)) for k in keys):
                missing += 1
                continue
            if not all(rules21._COMPARE[f["op"]](v[f["field"]], f["value"]) for f in a["filters"]):
                continue
            values.append((v[a["by"]], c, v, r))
        if unknown:
            gaps.append(f"{unknown} 只缺少行业，未参与行业筛选。")
        if missing:
            gaps.append(f"{missing} 只缺少所需字段，未按零值补齐。")
        rows = []
        for _, c, v, r in sorted(values, key=lambda x: (x[0] if a["ascending"] else -x[0], x[1]))[
            : a["take"]
        ]:
            q = data.quotes[c]
            row = {"代码": c, "名称": q["name"], "报价": q["time"]}
            if sector := data.sectors.get(c):
                row["行业"] = sector
            row.update({_LABELS[k]: _fmt(k, v[k]) for k in dict.fromkeys(["price", "pct", *keys])})
            if "main" in keys:
                row["资金日"] = data.day
            if need_report:
                if "pe" in keys or "pb" in keys:
                    row["估值日"] = r["valuationDay"]
                if "roe" in keys or "growth" in keys:
                    row["报告期"] = r["reportDay"]
                    row["披露日"] = r["reportPublished"]
            rows.append(row)
        if rows and not data.example and any("行业" in row for row in rows):
            source += " · 沪深交易所名录"
        if not rows:
            gaps.append("没有满足全部条件的可验证候选。")
            if missing and data.fresh and (need_report or "main" in keys):
                gaps.append("可先按公开行情缩小范围，再逐只核对财务或资金条件。结果只代表核对过的样本。")
        return dict(
            source=source,
            rows=rows,
            gaps=gaps,
            note=f"{_criteria(a)}。同日有效非 ST、非退市标记股票 {len(pool)} 只，符合 {len(values)} 只。",
        )

    def _quote(self, codes):
        rows = []
        sources = set()
        gaps = []
        for c in codes:
            q = self.data.quotes.get(c)
            if not q:
                gaps.append(c + " 缺少有效报价。")
                continue
            sources.add(q["source"])
            row = {
                "股票": self.data.label(c),
                "报价": q["time"],
                "现价": _fmt("price", q["price"]),
                "昨收": _fmt("price", q["prev"]),
                "涨跌幅": _fmt("pct", market50.pct(q)),
                "成交额": _fmt("amount", q["amount"] / 1e8),
            }
            for key, label in (("open", "开盘"), ("high", "最高"), ("low", "最低")):
                row[label] = _fmt("price", q[key])
            if "turnoverPct" in q:
                row["换手率"] = _fmt("turnover", q["turnoverPct"])
            rows.append(row)
        return dict(rows=rows, source=_source(sources), gaps=gaps)

    def _series(self, tool, codes, a):
        rows = []
        sources = set()
        gaps = []
        for c in codes:
            bars, origin = self.data.bars(c)
            sources.update(origin)
            before = len(rows)
            if bars and bars[-1]["date"] < self.data.day:
                gaps.append(c + " 日线尚未更新到最近收盘。")
            if tool == "candles":
                period = a["period"]
                frame = analysis662.series(bars, period)[-a["count"] :]
                if frame and len(frame) < a["count"]:
                    gaps.append(f"{c} 仅有 {len(frame)} 根连续的完整 K 线。")
                for bar in frame:
                    rows.append(
                        {
                            "股票": self.data.label(c),
                            "周期": protocol662.PERIODS[period],
                            "截至": bar["date"],
                            "开": bar["open"],
                            "高": bar["high"],
                            "低": bar["low"],
                            "收": bar["close"],
                            "成交股数": bar["volume"],
                        }
                    )
            else:
                stats = (
                    analysis662.risk(bars)
                    if tool == "risk"
                    else analysis662.technical(bars, a["period"])
                )
                if stats:
                    rows.append({"股票": self.data.label(c), **stats})
            if len(rows) == before:
                gaps.append(c + " 可核实的连续日线不足。")
        note = "不复权，仅使用已收盘和连续的完整周期。"
        if tool == "risk":
            note += "最多取最近 61 根，日波动率为每日收益样本标准差，回撤按收盘价计算。"
        return dict(rows=rows, source=_source(sources), gaps=gaps, note=note)

    def _facts(self, tool, codes):
        rows = []
        gaps = []
        if tool == "flow":
            data = self.data.flow(codes, detail=True)
            note = "按最近收盘日核对，大单与超大单之和为主力净额。"
        elif tool == "fundamentals":
            data = self.data.financial(codes, detail=True)
            note = "仅使用近期已披露财报和最近收盘日估值，未列出的字段缺失。"
        else:
            data = {c: self.data.events(c) for c in codes}
            note = "近七日样本关键词计数，不能替代公告原文或推断事件影响。"
        for c in codes:
            raw = data.get(c, {})
            if not raw:
                gaps.append(c + " 没有可核实的对应资料。")
                continue
            item = {"股票": self.data.label(c)}
            if tool == "flow":
                item.update(
                    {
                        "资金日": raw["day"],
                        **{
                            label: _fmt("main", raw[k] / 1e4)
                            for k, label in (
                                ("main", "主力净额"),
                                ("big", "大单净额"),
                                ("super", "超大单净额"),
                            )
                        },
                    }
                )
            elif tool == "fundamentals":
                for k, label in (
                    ("reportDay", "报告期"),
                    ("reportPublished", "披露日"),
                    ("valuationDay", "估值日"),
                ):
                    if k in raw:
                        item[label] = raw[k]
                item.update(
                    {label: str(raw[k]) + unit for k, (label, unit) in _FINANCE.items() if k in raw}
                )
            else:
                item.update(raw)
            rows.append(item)
        source = (
            "合成示例"
            if self.data.example
            else ("东方财富 · 公开资料" if tool != "events" else "东方财富公告与公开资讯")
        )
        return dict(rows=rows, gaps=gaps, note=note, source=source)

    def _simulate(self, codes, a):
        control = self.data.cancel
        key = a["rule"]
        if key == "draft":
            if not self.draft:
                return dict(rows=[], gaps=["本次还没有策略草案，需先拟定规则。"], source="本地模拟")
            rule = self.draft
        else:
            rule = formula26.normalize(formula26.TEMPLATES[protocol662.RULES[key]])
        bars = {}
        names = {}
        sources = set()
        for c in (*codes, market50.INDEX):
            bars[c], origin = self.data.bars(c)
            names[c] = self.data.label(c)
            sources.update(origin)
        rows, gaps = analysis662.replay(rule, bars, names, codes, self.data.day, a["sessions"], control)
        note = f"{a['sessions']} 个交易日，按收盘信号在下一交易日开盘尝试成交，T+1。"
        if key == "draft":
            note += "使用本次草案 " + self.draft_id + "。"
        return dict(rows=rows, gaps=gaps, note=note, source=_source(sources) + " · 观潮回测")

    def run(self, step, index):
        tool, a = step["tool"], step["args"]
        if tool not in self.seed.allowed():
            raise ValueError(protocol662.INVALID)
        item = dict(
            id=f"E{index}",
            tool=tool,
            title=protocol662.TOOLS[tool],
            reason=step["reason"],
            args=a,
            asOf=self.data.as_of,
            note="",
            rows=[],
            gaps=[],
            source="",
        )
        self.data.check()
        codes = a.get("codes", [a["code"]] if "code" in a else [])
        if any(c not in self.data.allowed for c in codes):
            result = dict(source="范围检查", gaps=["有股票不在本次范围或可核实的名录内，整步未查询。"])
        elif tool == "screen":
            result = self._screen(a)
        elif tool == "quote":
            result = self._quote(codes)
        elif tool in ("technical", "candles", "risk"):
            result = self._series(tool, codes, a)
        elif tool in ("fundamentals", "events", "flow"):
            result = self._facts(tool, codes)
        elif tool == "sectors":
            rows = self.data.sectors_view()
            source = self.data.source or "本机行情"
            covered = sum(bool(self.data.sectors.get(c)) for c in self.data.pool)
            total = sum(r["股票数"] for r in rows)
            with_flow = sum(r["有资金数据"] for r in rows)
            gaps = []
            if not rows:
                gaps.append("缺少同日行业分类或报价。")
            elif with_flow < total:
                gaps.append(f"所示行业资金覆盖 {with_flow}/{total} 只，缺失不按零计算。")
            if not self.data.example:
                if rows:
                    source += " · 沪深交易所名录"
                if with_flow:
                    source += " · 东方财富"
            result = dict(
                rows=rows,
                source=source,
                note=f"行业分类覆盖 {covered}/{len(self.data.pool)} 只，按数量展示前十组。"
                + "涨跌等权，资金日 "
                + self.data.day
                + "，仅合计有数据的股票。",
                gaps=gaps,
            )
        elif tool == "strategy":
            self.draft = protocol662.rule(a)
            self.draft_id = item["id"]
            result = dict(
                rows=[analysis662.describe(self.draft)],
                source="本机规则校验",
                gaps=["仅为草案，没有启用或交易。可在完成后审阅并另存最新草案。"],
            )
        elif tool == "backtest":
            result = self._simulate(codes, a)
        elif tool == "paper":
            result = dict(
                rows=self.seed.paper,
                source="已授权虚拟账户",
                gaps=["预览时账面快照和最近至多十笔成交，不代表最终结算。"],
            )
        elif tool == "holdings":
            result = dict(
                rows=[
                    {"代码": c, "成本占比": str(w) + "%"}
                    for c, w in list(self.seed.weights.items())[:12]
                ],
                source="已授权持仓摘要",
                gaps=[f"共 {len(self.seed.weights)} 只，按投入成本展示前十二只，不含现金及浮盈亏。"],
            )
        else:
            raise ValueError(protocol662.INVALID)
        self.data.check()
        item.update(result)
        return item
