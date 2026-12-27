"""按本地行情时点复盘。只读，不触发扫描、联网、写档或提醒。"""

from collections import Counter, defaultdict
from math import fsum

from radar.base import price_rules, timing
from radar.base.symbols import INDICES, STOCK
from radar.market import bar_quality as quality
from radar.market import breadth as mood
from radar.market import market_scan as scanner
from radar.market import overview as panorama
from radar.market import sector_rotation as sectors
from radar.portfolio import plans as plan19
from radar.strategy import multi_strategy as multi15
from radar.strategy import ranking as screen15
from radar.strategy import session_factors as factors15

_MARKET = (
    "up",
    "flat",
    "down",
    "amount",
    "amountCount",
    "limitCount",
    "limitUp",
    "limitDown",
    "broken",
    "score",
    "sources",
    "calendarVerified",
)
_LEVELS = ("support", "resistance", "stop", "ratioSource")
_UNKNOWN = ("", "-", "--", "—", "未知", "未分类", "未归类")


def _valid(q, clock):
    tick = factors15._tick(q.get("time"))
    return (
        tick
        and tick <= clock
        and q["time"][11:] >= "09:30:00"
        and q.get("quality") not in (timing.STALE, timing.UNDATED)
        and all(price_rules.positive(q.get(k)) for k in ("price", "prev", "volume"))
    )


def _sample(core, clock):
    quotes = [q for c, q in core.q.items() if STOCK.fullmatch(c)]
    valid = [q for q in quotes if _valid(q, clock)]
    return len(quotes), panorama.select_sample(valid, core.mode, clock)


def _excluded(core, stocks, day, clock):
    counts = Counter()
    for code, q in core.q.items():
        if code in stocks or not STOCK.fullmatch(code):
            continue
        tick = factors15._tick(q.get("time"))
        if q.get("suspended"):
            reason = "停牌"
        elif not tick or tick > clock:
            reason = "时点缺失或异常"
        elif not price_rules.positive(q.get("volume")):
            reason = "无有效成交"
        elif (
            (day and q["time"][:10] != day)
            or q.get("quality") in (timing.STALE, timing.UNDATED)
            or timing.quality(q, clock, core.mode) in (timing.STALE, timing.UNDATED)
        ):
            reason = "过期或跨日"
        else:
            reason = "报价或昨收待核"
        counts[reason] += 1
    return counts


def _money(amount):
    if amount >= 1e8:
        return f"{amount / 1e8:,.2f} 亿元"
    if amount >= 1e4:
        return f"{amount / 1e4:,.2f} 万元"
    return f"{amount:,.2f} 元"


def _recent(db, sample):
    """只取前两个交易日的限价证据，按主键分批查询，避免加载逐股历史。"""
    history = defaultdict(list)
    if not sample:
        return history
    last = price_rules.previous_session_iso(sample[0]["time"][:10])
    before = price_rules.previous_session_iso(last)
    codes = [q["code"] for q in sample]
    for start in range(0, len(codes), 256):
        batch = codes[start : start + 256]
        marks = ",".join("?" for _ in batch)
        rows = db.execute(
            f"SELECT code,date,data,finalized FROM bars WHERE code IN ({marks}) AND date IN (?,?)",
            (*batch, before, last),
        )
        for code, day, raw, final in rows:
            b = quality._object(raw)
            if b.get("date") == day:
                history[code].append(dict(b, finalized=bool(final)))
    return history


def _index(core, code, day, clock):
    q = core.q.get(code, {})
    if (
        day
        and _valid(q, clock)
        and q["time"][:10] == day
        and not q.get("suspended")
        and timing.quality(q, clock, core.mode) not in (timing.STALE, timing.UNDATED)
    ):
        return q


def _boards(rows, stocks, market):
    groups = defaultdict(list)
    for r in rows:  # 情绪模块已按涨幅降序排列
        code = r["code"]
        label, _ = sectors.classify(code, r["name"], stocks[code].get("sector"), market)
        if label not in _UNKNOWN:
            groups[label].append(r)
    strong, weak = [], []
    for label, members in groups.items():
        if len(members) < 2:
            continue
        change = round(fsum(round(r["change"], 8) for r in members) / len(members), 6)
        if not change:
            continue
        leader = members[0 if change > 0 else -1]
        (strong if change > 0 else weak).append(
            dict(
                name=label,
                change=change,
                count=len(members),
                up=sum(r["change"] > 0 for r in members),
                leader=leader["name"] or leader["code"],
                code=leader["code"],
                leaderChange=leader["change"],
            )
        )
    for group in (strong, weak):
        group.sort(key=lambda r: (-abs(r["change"]), -r["count"], r["name"]))
    return strong[:5], weak[:5]


def _picks(core, book, day, stocks):
    threshold = max(75, core.config["minScore"])
    result = dict(ready=False, threshold=threshold, scored=0, short=[], swing=[])
    if not day:
        return dict(result, pickNote="缺少同日有效行情，暂无候选")
    if not book:
        return dict(result, pickNote="等待多策略计算完成")
    info = book.info
    outdated = dict(result, pickNote="选股截面已变化，请刷新多策略结果")
    if (
        info["day"] != day
        or info["mode"] != core.mode
        or info["version"] != multi15.VERSION
        or info["weights"] != core.weights15
        or info["threshold"] != threshold
        or "stats" not in info
    ):
        return outdated
    blocked = {
        r[0] for r in core.db.connection.execute("SELECT code FROM watch WHERE group_name='黑名单'")
    }
    # 只读已入选的第一页，Book.finish 已按风格各限 5 只并去重。
    rows = book.page()["rows"]
    for row in rows:
        q = stocks.get(row["code"])
        if (
            not q
            or row["time"] != q["time"]
            or row["price"] != q["price"]
            or scanner._excluded(q, core.config, blocked)
        ):
            return outdated
    short = [r for r in rows if r["style"] == "短线"]
    swing = [r for r in rows if r["style"] == "波段"]
    note = (
        f"短线 {len(short)} 只，波段 {len(swing)} 只"
        if rows
        else f"暂无满足条件且达到 {threshold} 分的候选"
    )
    if not info["scored"]:
        note = "没有可评分的股票，请检查日线覆盖和筛选范围"
    return dict(result, ready=True, short=short, swing=swing, scored=info["scored"], pickNote=note)


def build(core, book=None):
    """已就绪的选股截面由调用者按 Workbench 版本传入，空缺时仍可看行情。"""
    clock = timing.now()
    total, sample = _sample(core, clock)
    history = _recent(core.db.connection, sample)
    _, stocks, _ = factors15._snapshot(sample, history.__getitem__)
    pulse = mood.summarize(list(stocks.values()), history.__getitem__)
    day, count = pulse["date"], pulse["count"]
    stamps = [q["time"] for q in stocks.values()]
    market = core.market_info if core.market_info.get("day") == day else None
    strong, weak = _boards(pulse["rows"], stocks, market)
    indices = []
    for code in INDICES:
        if q := _index(core, code, day, clock):
            indices.append(
                dict(
                    code=code,
                    name=q.get("name") or code,
                    time=q["time"],
                    price=q["price"],
                    change=round((q["price"] / q["prev"] - 1) * 100, 6),
                )
            )
    phase = timing.DEMO if core.mode == "demo" else timing.phase(clock)
    notes = [
        "示例库为虚构行情，仅供体验"
        if core.mode == "demo"
        else "仅统计本地同日有效报价，覆盖范围随行情更新变化"
    ]
    summary = "暂无同日有效行情，请先刷新报价或导入日线"
    excluded = Counter()
    if total > count:
        excluded = _excluded(core, stocks, day, clock)
        reasons = "、".join(f"{key} {n} 只" for key, n in excluded.items())
        notes.append(f"排除 {total - count} 只，其中{reasons}")
    if count:
        summary = (
            f"本地 {count} 只，上涨 {pulse['up']} 只、持平 {pulse['flat']} 只、下跌 {pulse['down']} 只。"
        )
        if pulse["amountCount"]:
            summary += f"已知成交额合计 {_money(pulse['amount'])}。"
        if pulse["limitCount"]:
            summary += f"估算涨停 {pulse['limitUp']} 只、跌停 {pulse['limitDown']} 只。"
        if pulse["amountCount"] != count:
            notes.append(f"成交额仅覆盖 {pulse['amountCount']} 只，缺失金额未估算")
        notes.append(f"按普通股限价规则估算涨跌停，可估算 {pulse['limitCount']} 只")
        if not pulse["calendarVerified"]:
            notes.append("交易日历超出已核实年份，休市安排需另核对")
        if phase in (timing.LIVE, timing.NOON):
            notes.append("量价尚未收定，请在收盘后复核")
        if not strong and not weak:
            notes.append("没有至少两只有效成员且平均涨跌幅非零的行业")
    return dict(
        mode=core.mode,
        phase=phase,
        day=day,
        generated=clock.isoformat(" ", timespec="seconds"),
        first=min(stamps, default=""),
        last=max(stamps, default=""),
        total=total,
        count=count,
        stale=excluded["过期或跨日"] + excluded["时点缺失或异常"],
        excluded=dict(excluded),
        notes=notes,
        summary=summary,
        market={k: pulse[k] for k in _MARKET},
        indices=indices,
        strong=strong,
        weak=weak,
        **_picks(core, book, day, stocks),
    )


def _metrics(bars, best):
    def mean(key, period, offset=0):
        return fsum(b[key] for b in bars[-period - offset : -offset or None]) / period

    atr = (
        fsum(
            max(today["high"], prev["close"]) - min(today["low"], prev["close"])
            for prev, today in zip(bars[-15:-1], bars[-14:])
        )
        / 14
    )
    return dict(
        ma5=round(mean("close", 5), 8),
        ma20=round(mean("close", 20), 8),
        ma60=round(mean("close", 60), 8),
        atr14=round(atr, 6),
        change20=round((bars[-1]["close"] / bars[-21]["close"] - 1) * 100, 6),
        volumeRatio=round(bars[-1]["volume"] / mean("volume", 5, 1), 6),
        **{k: best[k] for k in _LEVELS},
    )


def _evidence(out, best):
    m, price = out["metrics"], out["price"]
    fast, mid, slow = m["ma5"], m["ma20"], m["ma60"]
    if fast > mid > slow:
        trend = "均线呈多头排列（MA5 > MA20 > MA60）"
    elif fast < mid < slow:
        trend = "均线呈空头排列（MA5 < MA20 < MA60）"
    else:
        trend = "均线未呈单向排列"
    strengths, risks = out["strengths"], out["risks"]
    delta = 100 * (price / mid - 1)
    position = "高于" if delta > 0 else "低于" if delta < 0 else "等于"
    out["trend"] = f"现价{position} MA20，{trend}"
    if delta:
        (strengths if delta > 0 else risks).append(f"现价{position} 20 日均线 {abs(delta):.2f}%")
    if m["change20"]:
        (strengths if m["change20"] > 0 else risks).append(f"近 20 个交易日涨跌幅 {m['change20']:+.2f}%")
    if best["sectorChange"] is not None:
        relative = best["change"] - best["sectorChange"]
        if relative:
            label = "领先" if relative > 0 else "落后"
            (strengths if relative > 0 else risks).append(
                f"当日{label}{best['sector']}样本均值 {abs(relative):.2f} 个百分点（{best['sectorCount']} 只）"
            )
    matches = [s["strategy"] for s in out["signals"] if s["status"] == "条件满足"]
    if matches:
        strengths.append("、".join(matches) + "满足条件")
    else:
        risks.append("目前没有策略满足全部确认条件")
    risks.extend(best["risks"])
    if best["risk"] == "高":
        risks.insert(0, f"{best['strategy']}风险升高，需核实形态是否已失效")
    if best["parts"]["市场情绪"] is None:
        out["gaps"].append("同日样本不足 20 只，市场情绪未参与评分")
    if best["parts"]["板块强度"] is None:
        out["gaps"].append("同日可比行业不足，板块强度未参与评分")
    if not m["amount"]:
        out["gaps"].append("当日成交额缺失，未用成交量代替")
    out.update(
        confirmed=len(matches),
        available=True,
        best=best,
        summary=f"现价 {price:.2f} 元（{best['change']:+.2f}%），累计成交量为前 5 日均量的 {m['volumeRatio']:.2f} 倍。"
        f"可评估 {out['scored']} 项，满足条件 {len(matches)} 项。"
        f"{best['strategy']} {best['score']} 分，{best['status']}。",
    )


def stock(core, code):
    """按计划页的策略状态和分数选取参考形态，诊断本身不参与候选排序。"""
    if not isinstance(code, str) or not STOCK.fullmatch(code):
        raise ValueError("请输入沪深 A 股六位代码")
    clock, db = timing.now(), core.db.connection
    blocked = db.execute("SELECT 1 FROM watch WHERE group_name='黑名单' AND code=?", (code,)).fetchone()
    q = core.q.get(code, {})
    stamp = q["time"] if factors15._tick(q.get("time")) else ""
    day = stamp[:10]
    market = core.market_info if core.market_info.get("day") == day else None
    industry, themes = sectors.classify(code, q.get("name"), q.get("sector"), market)
    label = (
        timing.quality(q, clock, core.mode)
        if stamp and price_rules.positive(q.get("volume"))
        else timing.UNDATED
    )
    metrics = dict.fromkeys(
        ("ma5", "ma20", "ma60", "volumeRatio", "amount", "change20", "atr14", *_LEVELS)
    )
    out = dict(
        code=code,
        name=q.get("name") or code,
        day=day,
        time=stamp,
        source=q.get("source") or "",
        mode=core.mode,
        quality=label,
        industry=industry if industry not in _UNKNOWN else "",
        themes=themes,
        price=None,
        change=None,
        available=False,
        blocked=bool(blocked),
        trend="",
        metrics=metrics,
        strengths=[],
        risks=[],
        gaps=[],
        signals=[],
        confirmed=0,
        scored=0,
        best=None,
    )

    def unavailable(reason):
        out["gaps"].append(reason)
        out["summary"] = reason
        return out

    if blocked:
        return unavailable("该股在黑名单中，暂停诊断和候选展示")
    if not q or not stamp:
        return unavailable("缺少带交易日期的本地行情，请先加载个股报价")
    if q.get("suspended") or not price_rules.positive(q.get("volume")):
        return unavailable("停牌或缺少有效成交，无法评估当前策略")
    if (
        label == timing.STALE
        or q.get("quality") in (timing.STALE, timing.UNDATED)
        or stamp > clock.isoformat(" ", timespec="seconds")
    ):
        out["quality"] = timing.STALE
        return unavailable("行情已过期或时点异常，请刷新后再诊断")
    if not _valid(q, clock) or not price_rules.price_fen(q.get("price")) or not price_rules.price_fen(q.get("prev")):
        return unavailable("报价时点、现价或昨收无效，请先核对行情")
    _, sample = _sample(core, clock)
    if not sample or sample[0]["time"][:10] != day:
        out["quality"] = timing.STALE
        return unavailable("报价与当前行情交易日不同，请先刷新")
    bars = screen15._history(db, code, day)
    window, problem = multi15._window(q, bars)
    ctx = {}
    if not problem:
        # 仅诊断目标股票。行业及昨板因子与 1.5 同口径，其他股票只查前两交易日。
        history = _recent(db, sample)
        index = _index(core, "sh000300", day, clock)
        if index:
            history["sh000300"] = screen15._history(db, "sh000300", day)
        history[code] = bars
        ctx = factors15.contexts(
            sample,
            history.__getitem__,
            benchmark=index,
            market=market,
            auctions={code: factors15.auction_history(db, code).get(day)},
        ).get(code, {})
    signals = multi15.evaluate(q, bars, ctx, core.weights15)
    out["signals"] = signals
    for row in signals:
        row["threshold"] = max(75, core.config["minScore"])
    valid = [s for s in signals if s["available"]]
    if not valid:
        return unavailable(problem or signals[0]["missing"] or "当前没有可评估的策略")
    best = min(valid, key=lambda s: (plan19._ORDER.index(s["status"]), -s["score"]))
    out.update(price=q["price"], change=best["change"], scored=len(valid))
    metrics.update(_metrics(window, best), amount=price_rules.positive(q.get("amount")))
    out["gaps"].extend(f"{s['strategy']} · {s['missing']}" for s in signals if not s["available"])
    if scanner._excluded(q, core.config, set()):
        out["gaps"].append("当前筛选设置未包含该股票所属市场，个股诊断独立计算")
    _evidence(out, best)
    return out
