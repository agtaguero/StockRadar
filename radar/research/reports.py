"""六类只读投研报告。价格只取已确认的本地原始日线，所有判断可回查证据。"""

from collections import defaultdict
from datetime import date
from statistics import mean, median, stdev

from radar.backtest import daily_account as paper16
from radar.base import price_rules, symbols, timing
from radar.base import sessions as trading
from radar.base.symbols import INDICES
from radar.market import capital_flows as funds28
from radar.market import demo
from radar.market import fundamentals as finance28
from radar.portfolio import risk as risk19

_TITLES = {
    "stock": "个股研究报告",
    "before": "每日盘前简报",
    "after": "盘后复盘",
    "risk": "持仓风险分析",
    "diary": "交易日志与行为纠错",
    "compare": "多股综合对比",
}
_INDEX_NAMES = dict(zip(INDICES, ("上证指数", "深证成指", "创业板指", "沪深300")))
_BARS = "本地已确认日线（不复权）"


def _pct(value):
    return f"{value:+.2f}%"


def _money(value):
    return f"{value:,.2f} 元"


def _move(bars, n=1):
    return (bars[0]["close"] / bars[n]["close"] - 1) * 100


def _code(code):
    return isinstance(code, str) and symbols.STOCK.fullmatch(code)


def _series(db, code, cutoff, limit=21):
    """Newest first. Missing sessions invalidate the window, even across suspensions."""
    rows = risk19._bars(db, code, cutoff, limit)
    result = []
    day = max(rows, default="")
    while day in rows:
        bar = rows[day]
        if result and result[-1].get("prev", bar["close"]) != bar["close"]:
            break
        result.append(bar)
        day = price_rules.previous_session_iso(day)
    return result


class _Report:
    def __init__(self, db, core, kind):
        self.core = core
        self.db = db
        self.kind = kind
        self.title = _TITLES[kind]
        self.demo = core.mode == "demo"
        clock = timing.now()
        self.today = str(clock.date())
        self.now = clock.isoformat(" ", timespec="seconds")
        cutoff = clock.date()
        if kind == "before" or clock.hour < 15 or not trading.is_session(cutoff):
            cutoff = trading.previous_session(cutoff)
        self.cutoff = min(str(cutoff), demo.AS_OF[:10]) if self.demo else str(cutoff)
        self.day = ""
        self.sections = []
        self.facts = []
        self.warnings = []
        self.comparison = None
        if self.demo:
            self.warnings.append("示例库使用虚构行情，数据与分析仅供体验。")
        elif kind != "diary" and not trading.verified(cutoff):
            self.warnings.append("该年度交易日历未核验，请核对休市安排。")

    def section(self, title):
        self.sections.append(dict(title=title, items=[]))

    def fact(self, label, value, source=_BARS, day=None):
        ref = f"E{len(self.facts) + 1}"
        self.facts.append(
            dict(
                id=ref,
                label=label,
                value=str(value),
                source=("示例库 · " if self.demo else "") + source,
                day=self.day if day is None else day,
            )
        )
        return ref

    def item(self, label, value, note="", source=_BARS, day=None):
        ref = self.fact(label, value, source, day)
        self.sections[-1]["items"].append(dict(label=label, value=str(value), note=note, ref=ref))

    def align(self, data):
        self.day = max((bars[0]["date"] for bars in data.values() if bars), default="")
        if not self.day:
            self.warnings.append("缺少有效收盘数据，请补齐已确认的原始日线。")
        elif self.day < self.cutoff:
            self.warnings.append(f"应截至 {self.cutoff}，本地仅至 {self.day}，请先更新日线。")
        return {c: bars for c, bars in data.items() if bars and bars[0]["date"] == self.day}

    def metadata(self, code):
        q = self.core.q.get(code, {})
        stamp = q.get("time") or ""
        if isinstance(stamp, str) and len(stamp) == 19 and stamp[:10] == self.day and stamp <= self.now:
            return q
        return {}

    def name(self, code):
        name = self.metadata(code).get("name")
        return f"{code} {name}" if name else code

    def finish(self, subtitle):
        result = dict(
            kind=self.kind,
            title=self.title,
            day=self.day,
            subtitle=("演示 · " if self.demo else "") + subtitle,
            sections=self.sections,
            facts=self.facts,
            warnings=self.warnings,
        )
        if self.comparison:
            result["comparison"] = self.comparison
        return result


def _market(r):
    # Walk the first key per security using the composite index, not years of OHLCV.
    symbols = r.db.execute(
        """SELECT c FROM (
           WITH RECURSIVE codes(c) AS (
               SELECT MIN(code) FROM bars UNION ALL
               SELECT (SELECT MIN(code) FROM bars WHERE code>c) FROM codes WHERE c IS NOT NULL)
           SELECT c FROM codes WHERE c IS NOT NULL AND EXISTS
               (SELECT 1 FROM bars WHERE code=c AND date<=? AND finalized=1)
        )""",
        (r.cutoff,),
    )
    raw = {c: _series(r.db, c, r.cutoff, 2) for (c,) in symbols if _code(c)}
    same = r.align(raw)
    before = r.kind == "before"
    title = "上次收盘 · 开盘观察" if before else "收盘表现 · 样本分化"
    r.section(title)
    if not same:
        r.item("有效样本", "0 只", "可在数据中心导入沪深股票日线。", day=r.cutoff)
        return r.finish("等待已确认的本地收盘")
    changes = {c: _move(b) for c, b in same.items() if len(b) == 2}
    count = len(changes)
    r.item(
        "可比样本",
        f"{count} / {len(raw)} 只",
        f"同日有效收盘 {len(same)} 只，涨跌只取连续两个交易日。本地样本不代表全市场。",
    )
    if count < len(raw):
        r.warnings.append(f"{len(raw) - count} 只缺同日或相邻收盘，未纳入涨跌统计。")
    if changes:
        up = sum(p > 0 for p in changes.values())
        down = sum(p < 0 for p in changes.values())
        r.item(
            "涨跌分布",
            f"涨 {up} · 平 {count - up - down} · 跌 {down}",
            f"上涨占比 {100 * up / count:.1f}%，下次收盘可对照上涨范围是否扩大。",
        )
        r.item(
            "样本中位涨幅",
            _pct(median(changes.values())),
            "跟踪典型个股与指数是否同向，避免少数权重股掩盖分化。",
        )
    paired = [same[c] for c in changes if all(b.get("amount") for b in same[c])]
    if paired:
        total = sum(b[0]["amount"] for b in paired)
        prev = sum(b[1]["amount"] for b in paired)
        r.item(
            f"同口径成交额（{len(paired)} 只）",
            f"{total / 1e8:,.2f} 亿元 · 较前日 {_pct((total / prev - 1) * 100)}",
            "两日均有成交额才纳入，不用成交量估算。",
        )
    indices = {c: _series(r.db, c, r.day, 2) for c in INDICES}
    usable = {c: b for c, b in indices.items() if b and b[0]["date"] == r.day}
    if usable:
        r.section("指数参照")
        for code, bars in usable.items():
            change = _pct(_move(bars)) if len(bars) == 2 else "缺前收"
            r.item(_INDEX_NAMES[code], f"{bars[0]['close']:.2f} 点 · {change}", "仅取收盘点位。")
    groups = defaultdict(list)
    for code, pct in changes.items():
        sector = r.metadata(code).get("sector")
        if sector and sector not in {"未知", "未分类", "—"}:
            groups[sector].append(pct)
    sectors = sorted(((mean(v), k, v) for k, v in groups.items() if len(v) >= 2), reverse=True)
    if sectors:
        r.section("行业分化 · 同日分类，至少两只")
        for avg, sector, values in sectors[:2] + (sectors[-1:] if len(sectors) > 2 else []):
            r.item(
                f"{sector} · 等权均值",
                _pct(avg),
                f"{len(values)} 只中 {sum(v > 0 for v in values)} 只上涨，核对板块内部一致性。",
                _BARS + "、同日报价行业",
            )
    if before:
        selected = [
            c
            for (c,) in r.db.execute("SELECT code FROM watch WHERE group_name<>'黑名单' ORDER BY rowid")
            if c in same
        ]
        r.section("自选开盘核对" if selected else "样本开盘核对")
        for code in (selected or sorted(same))[:5]:
            b = same[code][0]
            r.item(
                r.name(code),
                f"收 {_money(b['close'])} · 区间 {b['low']:.2f}–{b['high']:.2f} 元",
                "对照开盘是否跳出前日区间，再看能否持续。未使用当日竞价或盘中报价。",
            )
    elif changes:
        r.section("涨跌幅两端 · 留意收盘位置")
        ordered = sorted(changes, key=changes.get, reverse=True)
        for c in dict.fromkeys(ordered[:2] + ordered[-2:]):
            b = same[c][0]
            r.item(
                r.name(c),
                f"{_pct(changes[c])} · 收 {_money(b['close'])}",
                f"日内区间 {b['low']:.2f}–{b['high']:.2f} 元，收盘较最高价 {_pct((b['close'] / b['high'] - 1) * 100)}。",
            )
    return r.finish(f"{'上次有效收盘' if before else '本地收盘复盘'} · {count} 只可比股票")


def _metrics(bars, benchmark):
    b = bars[0]
    close = b["close"]
    result = {"收盘价": _money(close)}
    if len(bars) >= 2:
        result["单日涨跌"] = _pct(_move(bars))
    if len(bars) >= 6:
        result["5日涨跌"] = _pct(_move(bars, 5))
        result["成交量 / 前5日均量"] = f"{b['volume'] / mean(d['volume'] for d in bars[1:6]):.2f} 倍"
    if len(bars) >= 20:
        window = bars[:20]
        ma = mean(d["close"] for d in window)
        result["20日均价"] = _money(ma)
        result["偏离20日均价"] = _pct((close / ma - 1) * 100)
        result["20日高低区间"] = (
            f"{min(d['low'] for d in window):.2f}–{max(d['high'] for d in window):.2f} 元"
        )
    if len(bars) >= 21:
        gain = _move(bars, 20)
        result["20日涨跌"] = _pct(gain)
        if len(benchmark) >= 21 and benchmark[0]["date"] == b["date"]:
            result["20日相对沪深300"] = f"{gain - _move(benchmark, 20):+.2f} 个百分点"
        rets = [100 * (a["close"] / z["close"] - 1) for a, z in zip(bars, bars[1:])]
        result["日波动率（近20日）"] = f"{stdev(rets):.2f}%"
        peak = draw = 0
        for bar in reversed(bars):
            peak = max(peak, bar["close"])
            draw = min(draw, 100 * (bar["close"] / peak - 1))
        result["20日最大回撤"] = _pct(draw)
    return result


# Source and date apply to the following fields only. Never backdate an announcement.
_GROUPS = (
    ("资金动向", "资金日期", "资金来源", ("主力净流入", "大单净流入", "超大单净流入", "连续流入")),
    ("交投活跃度", "成交额日期", "成交额来源", ("成交额", "成交额较前5日均值")),
    ("两融余额", "两融日期", "两融来源", ("融资余额", "融资余额变化", "融券余额", "融券余额变化")),
    ("龙虎榜", "龙虎榜日期", "龙虎榜来源", ("龙虎榜净买入",)),
    ("估值与行业", "估值日", "估值来源", ("行业", "PE(TTM)", "PB(MRQ)", "同行PE中位数", "同行PB中位数")),
    (
        "财务质量",
        "公告日",
        "财报来源",
        (
            "报告期",
            "ROE",
            "营收增长率",
            "净利润增长率",
            "资产负债率",
            "经营现金流",
        ),
    ),
    ("盈利与风险提示", "公告日", "财报来源", ("毛利率", "毛利率同比变化", "财务风险预警")),
    ("股东结构", "股东公告日", "股东来源", ("股东统计日", "股东人数", "股东人数变化")),
    ("机构持仓", "机构公告日", "机构来源", ("机构报告期", "机构持仓", "机构持仓变化")),
    ("业绩预告", "预告公告日", "预告来源", ("预告报告期", "业绩预告")),
)


def _supplement(r, code):

    funds = funds28.evidence(r.core, code)
    finance = finance28.evidence(r.core, code)
    data = {**funds, **finance}
    rows = {}
    for label, key, src, fields in _GROUPS:
        day = data.get(key)
        if key == "机构公告日" and not day:
            day = (data.get("机构采集时间") or "")[:10]
        if not isinstance(day, str) or len(day) != 10 or day > r.day:
            continue
        try:
            if str(date.fromisoformat(day)) != day:
                continue
        except ValueError:
            continue
        values = {k: str(data[k]) for k in fields if data.get(k) not in ("", None, "—")}
        if values:
            fallback = finance.get("来源") if key in finance else None
            origin = str(data.get(src) or fallback or "本地研究快照")
            if key == "机构公告日" and not data.get(key):
                origin += "（按采集日）"
            rows[label] = (day, origin, values)
    return rows


_NOTES = {
    "20日最大回撤": "从先前收盘高点至随后收盘低点的最大跌幅，反映区间内曾承受的损失。",
    "日波动率（近20日）": "取20个日涨跌幅的样本标准差，未经年化。",
    "20日高低区间": "观察价格接近区间边界时成交量能否配合。",
    "20日相对沪深300": "个股减去同期指数的涨跌幅，正值表示跑赢。",
    "成交量 / 前5日均量": "基准不含本日。结合当日涨跌区分放量上行与放量回落。",
}


def _stocks(r, codes):
    comparing = r.kind == "compare"
    aligned = r.align({c: _series(r.db, c, r.cutoff) for c in codes})
    r.title += " · " + ("、".join(codes) if comparing else r.name(codes[0]))
    benchmark = _series(r.db, "sh000300", r.day) if aligned else []
    metrics = {}
    for c in codes:
        bars = aligned.get(c, [])
        if not bars:
            r.warnings.append(f"{c} 缺同日有效收盘，不参与计算。")
        elif len(bars) < 21:
            r.warnings.append(f"{c} 仅有 {len(bars)} 根连续有效日线，缺口不跨日填补。")
        metrics[c] = _metrics(bars, benchmark) if bars else {}
    if not aligned:
        r.section("行情待补")
        r.item("有效收盘", "0 只", "请在数据中心同步或导入对应股票日线。", day=r.cutoff)
        if comparing:
            r.comparison = dict(columns=["指标", *codes], rows=[["收盘价", *(["—"] * len(codes))]])
        return r.finish("等待有效日线")
    extra = {c: _supplement(r, c) if c in aligned else {} for c in codes}
    if comparing:
        return _compare(r, codes, metrics, extra, aligned)
    c = codes[0]
    bars = aligned[c]
    r.section("量价与风险")
    notes = _NOTES.copy()
    if len(bars) >= 6:
        change = _move(bars)
        ratio = bars[0]["volume"] / mean(d["volume"] for d in bars[1:6])
        state = "放量" if ratio > 1 else "缩量" if ratio < 1 else "量平"
        direction = "上涨" if change > 0 else "下跌" if change < 0 else "收平"
        notes["单日涨跌"] = f"{state}{direction}，当日成交量相对前五日均值 {_pct((ratio - 1) * 100)}。"
    if len(bars) >= 21:
        short, long = _move(bars, 5), _move(bars, 20)
        if short * long < 0:
            notes["5日涨跌"] = (
                "近五日回落，二十日仍上涨。关注回落时是否放量。"
                if short < 0
                else "短期反弹，二十日仍下跌。观察反弹能否收复前高。"
            )
    for k, v in metrics[c].items():
        r.item(k, v, notes.get(k, ""), f"{c} · {_BARS}")
    if len(bars) >= 21:
        high = max(b["high"] for b in bars[1:])
        low = min(b["low"] for b in bars[1:])
        close = bars[0]["close"]
        state = "收盘突破前高" if close > high else "收盘跌破前低" if close < low else "收盘仍在区间内"
        r.item(
            "此前20日区间",
            f"{low:.2f}–{high:.2f} 元 · {state}",
            f"对照前高 {high:.2f} 元与前低 {low:.2f} 元，后续收盘是否回到区间可用于复核突破或跌破。",
            f"{c} · {_BARS}",
        )
    if extra[c]:
        for group, fields in (("资金与交易", _GROUPS[:4]), ("估值与基本面", _GROUPS[4:])):
            subset = [(k, extra[c][k]) for k, *_ in fields if k in extra[c]]
            if not subset:
                continue
            r.section(group)
            for title, (day, source, vals) in subset:
                r.item(
                    title,
                    " · ".join(f"{k} {v}" for k, v in vals.items()),
                    f"{day} · {source}",
                    f"{c} · {source}",
                    day,
                )
    for title, part in (("资金", _GROUPS[:4]), ("财务", _GROUPS[4:])):
        if not any(g[0] in extra[c] for g in part):
            r.warnings.append(f"截至收盘日缺少可核实的{title}快照。")
    return r.finish(f"{len(bars)} 根连续日线 · 不复权")


def _compare(r, codes, metrics, extra, aligned):
    rows = []
    r.section("横向核对 · 同一收盘日")
    for c in codes:
        m = metrics[c]
        if not m:
            continue
        summary = " · ".join(
            f"{k} {v}" for k, v in m.items() if k in ("收盘价", "5日涨跌", "20日涨跌", "20日最大回撤")
        )
        r.item(r.name(c), summary, "关注收益差异是否伴随更深回撤。")
        rest = " · ".join(
            f"{k} {v}"
            for k, v in m.items()
            if k not in ("收盘价", "5日涨跌", "20日涨跌", "20日最大回撤")
        )
        if rest:
            r.fact(f"{c} 量价风险", rest)
    for k in dict.fromkeys(k for m in metrics.values() for k in m):
        rows.append([k] + [metrics[c].get(k, "—") for c in codes])
    for title, _, _, keys in _GROUPS:
        available = {c: extra[c][title] for c in codes if title in extra[c]}
        if not available:
            continue
        rows.append([f"{title}日期"] + [available[c][0] if c in available else "—" for c in codes])
        values = {}
        for c, (day, src, vals) in available.items():
            values[c] = vals
            r.fact(f"{c} {title}", " · ".join(f"{k} {v}" for k, v in vals.items()), src, day)
        for key in keys:
            if any(key in v for v in values.values()):
                rows.append([key] + [values.get(c, {}).get(key, "—") for c in codes])
    r.comparison = dict(columns=["指标"] + [r.name(c) for c in codes], rows=rows)
    if len(aligned) < len(codes):
        r.warnings.append("仅列示同日有效数据，空项不按零值处理。")
    if any(extra.values()):
        r.warnings.append("资金与财务指标按各自快照列示，请核对日期、行业和报告期后再比较。")
    contenders = {c: _move(b, 20) for c, b in aligned.items() if len(b) >= 21}
    if len(contenders) >= 2:
        worst = min(contenders, key=contenders.get)
        best = max(contenders, key=contenders.get)
        spread = contenders[best] - contenders[worst]
        r.item(
            "20日涨幅极差",
            f"{spread:.2f} 个百分点 · {best} {_pct(contenders[best])} / {worst} {_pct(contenders[worst])}"
            if spread
            else "0.00 个百分点",
            f"{best} 与 {worst} 相比，请同时对照日波动率和最大回撤。"
            if spread
            else "可比标的涨幅相同。",
        )
    return r.finish(f"{len(aligned)} / {len(codes)} 只同日可比 · 涨跌按原始收盘价计算")


def _risk(r):
    import json

    positions = {
        code: (qty, cost)
        for code, qty, cost in r.db.execute("SELECT code,qty,cost FROM positions ORDER BY code")
        if _code(code) and type(qty) is int and qty > 0 and price_rules.positive(cost)
    }
    source = "手动持仓、" + _BARS
    r.section("组合敞口 · 当前手动持仓")
    if not positions:
        r.item("已登记持仓", "0 只", "添加股数及成本后，可核对集中度与压力损失。", "手动持仓", r.today)
        return r.finish("尚无有效手动持仓")
    aligned = r.align({c: _series(r.db, c, r.cutoff, 2) for c in positions})
    missing = positions.keys() - aligned.keys()
    r.item(
        "同日可估值",
        f"{len(aligned)} / {len(positions)} 只",
        "按当前登记股数回算收盘市值，成本按录入值。未还原历史仓位，未另计卖出税费。",
        source,
        r.day or r.cutoff,
    )
    if missing:
        r.warnings.append(f"{'、'.join(sorted(missing)[:10])} 等持仓缺同日收盘，暂停组合合计与权重。")
    if not aligned:
        return r.finish("等待持仓收盘数据")
    config = r.db.execute("SELECT data FROM risk19 WHERE account=0").fetchone()
    defaults = dict(risk19.DEFAULTS, equity=500000 if r.demo else None)
    settings = risk19.settings(json.loads(config[0]) if config else {}, defaults)
    equity = settings["equity"]
    prices = {c: b[0]["close"] for c, b in aligned.items()}
    values = {c: price * positions[c][0] for c, price in prices.items()}
    order = sorted(values, key=values.get, reverse=True)
    if not missing:
        total = sum(values.values())
        basis = sum(qty * cost for qty, cost in positions.values())
        r.item("持仓市值", _money(total), f"合计录入成本 {_money(basis)}。", source)
        r.item(
            "浮动盈亏",
            f"{_money(total - basis)} · {_pct(100 * (total / basis - 1))}",
            "收益率按持仓总成本加权，尚未兑现。",
            source,
        )
        c = order[0]
        r.item(
            "最大单股集中度",
            f"{r.name(c)} · 占持仓 {values[c] / total:.2%}",
            f"仅该股下跌 5% 时，组合市值将减少 {_money(values[c] * 0.05)}。",
            source,
        )
        if equity:
            limit = settings["maxTotalPct"]
            actual = 100 * total / equity
            r.item(
                "总仓位",
                f"{actual:.2f}% · 上限 {limit:g}% · 总资产 {_money(equity)}",
                "总资产取风控设置的固定值，实际权益变动后请同步更新。",
                source + "、风险设置",
            )
            if actual >= limit:
                r.warnings.append(f"总仓位达到设置上限 {limit:g}%，请核对资产与仓位。")
            cap = settings["maxStockPct"]
            over = [c for c in order if values[c] * 100 / equity >= cap]
            r.item(
                "单股仓位检查",
                f"{len(over)} 只达到总资产的 {cap:g}% 上限",
                "、".join(over[:10]) or "按单只持仓市值占总资产计算。",
                source + "、风险设置",
            )
            if over:
                r.warnings.append(f"{'、'.join(over[:10])} 达到单股仓位上限。")
            sectors = defaultdict(float)
            for code, value in values.items():
                sector = r.metadata(code).get("sector")
                if sector and sector not in {"未知", "未分类", "—"}:
                    sectors[sector] += value
            if sectors:
                largest = max(sectors, key=sectors.get)
                share = 100 * sectors[largest] / equity
                threshold = settings["maxSectorPct"]
                r.item(
                    "已分类行业最大敞口",
                    f"{largest} · 占总资产 {share:.2f}% · 上限 {threshold:g}%",
                    f"行业分类覆盖持仓市值 {sum(sectors.values()) / total:.1%}。同一行业多只股票可能同步波动。",
                    source + "、同日报价行业、风险设置",
                )
                if share >= threshold:
                    r.warnings.append(f"{largest} 达到行业仓位上限，请核对集中风险。")
        else:
            r.warnings.append("未登记总资产，仅能检查持仓内部集中度。")
        r.item(
            "全仓同步下跌 5%",
            f"市值减少 {_money(total * 0.05)}",
            "固定持仓的假设情景，不代表预测或最大可能损失。",
            source + "、情景假设",
        )
    r.section("市值较大持仓 · 最多十只")
    for c in order[:10]:
        qty, cost = positions[c]
        delta = (prices[c] / cost - 1) * 100
        r.item(
            r.name(c),
            f"市值 {_money(values[c])} · 浮动 {_pct(delta)}",
            f"{qty:,} 股，成本 {_money(cost)}，收盘 {_money(prices[c])}。",
            source,
        )
    return r.finish(f"手动持仓 {len(positions)} 只 · 按登记成本与已确认收盘估值")


_ADVICE = {
    "未按计划入场": "复盘入场时计划条件是否全部满足，下次在成交前逐项确认。",
    "追涨": "入场前记录可接受的价格区间，再复核成交价是否超过上沿。",
    "过早卖出": "记录卖出时触发的具体条件，将计划内分批退出和临时退出分开统计。",
    "止损不及时": "分别记录失效时间与首次可执行时间，区分执行延误、跌停和 T+1 限制。",
    "仓位过重": "对照当时总资产与单股仓位上限，复算成交后的仓位。",
    "频繁交易": "按交易日记录重复入场的原因和费用，检查重复交易的净收益。",
    "无计划交易": "下次交易前写明入场条件、失效条件和仓位上限，再记录实际执行情况。",
    "其他偏差": "将偏差细分为可复核的执行步骤，下轮检查是否重复出现。",
}


def _closed(r):
    """Project only numbers, dates and preset deviation values inside SQLite."""

    manual, paper = [], []
    skipped = 0
    for buy, sell, qty, start, end, paid, received, deviation in r.db.execute(
        """
        SELECT json_extract(data,'$.buyDate'),json_extract(data,'$.sellDate'),
        json_extract(data,'$.qty'),json_extract(data,'$.buyPrice'),json_extract(data,'$.sellPrice'),
        json_extract(data,'$.buyFees'),json_extract(data,'$.sellFees'),json_extract(data,'$.deviation')
        FROM diary20_manual WHERE mode=? AND json_valid(data) ORDER BY 2,id""",
        (r.core.mode,),
    ):
        if (
            not paper16._valid_session(buy)
            or not paper16._valid_session(sell)
            or not buy < sell <= r.today
            or not all(type(n) is int and n > 0 for n in (qty, start, end))
            or not all(type(n) is int and n >= 0 for n in (paid, received))
            or received >= end * qty
        ):
            skipped += 1
            continue
        cost = qty * start + paid
        manual.append((sell, qty * end - received - cost, cost, deviation))
    # Reconcile accounts independently. A partial sale uses the ledger's actual
    # realized result and allocated basis, without estimating a rounded buy price.
    accounts = r.db.execute(
        """SELECT a.id,a.day,a.capital,d.cash,d.realized,d.fees
        FROM paper16_accounts a LEFT JOIN paper16_daily d ON d.account=a.id AND d.day=a.day
        WHERE a.mode=? ORDER BY a.id""",
        (r.core.mode,),
    )
    for owner, day, cash, final, profit, paid in accounts:
        if not paper16._valid_session(day) or day > r.today:
            skipped += 1
            continue
        rows = []
        pnl = fees = 0
        for sell, side, flow, realized, charge, dev in r.db.execute(
            """
            SELECT o.target,o.side,t.cashFlow,t.realized,t.fees,
            CASE WHEN json_valid(n.data) THEN json_extract(n.data,'$.deviation') END
            FROM paper16_orders o JOIN paper16_trades t ON t.id=o.id
            LEFT JOIN diary20_notes n ON n.account=o.account AND n.trade=o.id AND n.mode=?
            WHERE o.account=? AND o.status='filled' AND o.target<=? ORDER BY o.target,o.id""",
            (r.core.mode, owner, day),
        ):
            cash += flow
            pnl += realized
            fees += charge
            if side == "sell":
                rows.append((sell, realized, flow - realized, dev))
        if (cash, pnl, fees) != (final, profit, paid) or any(
            cost <= 0 or not paper16._valid_session(s) for s, _, cost, _ in rows
        ):
            skipped += 1
        else:
            paper.extend(rows)
    if skipped:
        r.warnings.append(f"已排除 {skipped} 条日期、金额或账本核验异常的手工记录或模拟账户。")
    return manual, paper


def _diary(r):
    manual, paper = _closed(r)
    r.day = max((s for records in (manual, paper) for s, *_ in records), default="")
    if not r.day:
        r.section("建立可复核的交易样本")
        r.item(
            "手工平仓与模拟卖出",
            "0 笔",
            "在交易日志登记完整买卖或完成模拟卖出，再标注执行情况。",
            "手工日志、模拟账本",
            r.today,
        )
        r.warnings.append("没有已实现样本，无法判断行为偏差。未成交委托和未卖出的买单不计入。")
        return r.finish("等待首笔已实现交易")
    for label, rows in (("手工平仓", manual), ("模拟卖出", paper)):
        if not rows:
            continue
        r.section(label + " · 扣费后")
        day = max(s for s, *_ in rows)
        start = min(s for s, *_ in rows)
        n = len(rows)
        pnl = sum(net for _, net, _, _ in rows)
        cost = sum(c for _, _, c, _ in rows)
        wins = [net for _, net, _, _ in rows if net > 0]
        losses = [net for _, net, _, _ in rows if net < 0]
        source = label + "日志"
        r.item(
            label + "净盈亏",
            f"{n} 笔 · {_money(pnl / 100)} · 成本收益率 {_pct(100 * pnl / cost)}",
            f"卖出日 {start} 至 {day}，净损益除以对应含费成本。",
            source,
            day,
        )
        r.item(
            label + "胜率",
            f"{len(wins) / n:.1%} · 盈 {len(wins)} / 平 {n - len(wins) - len(losses)} / 亏 {len(losses)}",
            "平手计入分母，以扣费后净盈亏判定。",
            source,
            day,
        )
        if wins and losses:
            ratio = -mean(wins) / mean(losses)
            r.item(
                label + "平均盈亏比",
                f"{ratio:.2f} 倍 · 均盈 {_money(mean(wins) / 100)} · 均亏 {_money(mean(losses) / 100)}",
                "平均亏损超过平均盈利，复核大额亏损的退出条件。"
                if ratio < 1
                else "均盈除以均亏绝对值，需同时看胜率。",
                source,
                day,
            )
        groups = defaultdict(list)
        for s, net, _, dev in rows:
            if dev in _ADVICE or dev == "按计划执行":
                groups[dev].append((s, net))
        tagged = sum(map(len, groups.values()))
        deviations = [k for k in groups if k in _ADVICE]
        r.item(
            label + "执行标注",
            f"{tagged} / {n} 笔已标注 · 按计划 {len(groups.get('按计划执行', []))} 笔",
            "只统计预设自评。未标注不等于无计划，建议对照原始交易补记。",
            source,
            day,
        )
        for key in sorted(deviations, key=lambda k: -len(groups[k])):
            records = groups[key]
            net = sum(p for _, p in records)
            r.item(
                f"{label}自评 · {key}",
                f"{len(records)} 笔 · 净盈亏 {_money(net / 100)}",
                _ADVICE[key],
                source + " · 执行标注",
                max(s for s, _ in records),
            )
        if n < 10:
            r.warnings.append(f"{label}不足 10 笔，仅供逐笔核对，样本不足以判断稳定性。")
    r.warnings.append(
        "偏差来自执行自评，盈亏无法证明因果。模拟账户合并统计，每笔卖出独立计数，含部分卖出。"
    )
    return r.finish(f"手工 {len(manual)} 笔 · 模拟 {len(paper)} 笔 · 分开核算")


def build(core, x):
    """Build from a Core or a read-only worker snapshot, without touching GUI state."""
    kind = x.get("kind") if isinstance(x, dict) else None
    if not isinstance(kind, str) or kind not in _TITLES:
        raise ValueError("请选择有效的报告类型")
    return core.db.read(_build, core, kind, x)


def _build(db, core, kind, x):
    report = _Report(db, core, kind)
    if kind in ("before", "after"):
        return _market(report)
    if kind == "risk":
        return _risk(report)
    if kind == "diary":
        return _diary(report)
    codes = [x.get("code")] if kind == "stock" else x.get("codes")
    if kind == "compare" and (not isinstance(codes, list) or not 2 <= len(codes) <= 5):
        raise ValueError("请选择 2 至 5 只股票进行对比")
    if not all(_code(c) for c in codes) or len(set(codes)) != len(codes):
        raise ValueError("请使用不重复的六位沪深股票代码")
    return _stocks(report, codes)
