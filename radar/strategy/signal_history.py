"""单股、单策略的收盘日重算。后续价格只用于计量，永不传给策略内核。"""

from collections import Counter, deque
from datetime import date
from math import fsum

from radar.base import sessions as trading
from radar.market.bar_inputs import valid_bar
from radar.strategy import multi_strategy as multi15
from radar.strategy import session_factors as factors15

_WINDOW = 60
_PERIODS = (1, 3, 5, 10, 20)
_STATES = ("条件满足", "等待确认", "持续观察", "风险升高", "全部")
_BENCHMARK = "sh000300"


def _series(bars, code):
    slots, pending = {}, set()
    last = ""
    for bar in bars:
        if not isinstance(bar, dict):
            continue
        day = bar.get("date")
        try:
            session = date.fromisoformat(day)
        except (ValueError, TypeError):
            continue
        if day != session.isoformat() or not trading.is_session(session):
            continue
        if day <= last:
            raise ValueError("同类信号研究需要日期严格递增、无重复的日线")
        last = day
        if bar.get("finalized", True) is not True:
            pending.add(day)
        slots[day] = bar if day not in pending and valid_bar(bar, code) else None
    return slots, pending


def _quote(code, name, window):
    bar = window[-1]
    return dict(
        code=code,
        name=name,
        time=bar["date"] + " 15:00:00",
        price=bar["close"],
        prev=window[-2]["close"],
        open=bar["open"],
        high=bar["high"],
        low=bar["low"],
        volume=bar["volume"],
        amount=bar.get("amount") or bar["volume"] * bar["close"],
    )


def _index_return(day, benchmark, positions):
    i = positions.get(day)
    if i is None or i < 20:
        return None
    bar = benchmark[i]
    if (
        bar.get("finalized", True) is not True
        or bar.get("suspended")
        or bar.get("code", _BENCHMARK) != _BENCHMARK
    ):
        return None
    q = dict(code=_BENCHMARK, time=day + " 15:00:00", price=bar.get("close"), volume=bar.get("volume"))
    return factors15.benchmark20(q, benchmark[i - 20 : i])


def _signals(q, slots, strategy, benchmark, auctions, weights, skipped):
    # 只按信号日找指数位置。不可把今天的报价、行业排名或市场情绪回填。
    positions = {
        b["date"]: i
        for i, b in enumerate(benchmark)
        if isinstance(b, dict) and isinstance(b.get("date"), str)
    }
    window = deque(maxlen=_WINDOW)
    previous = None
    for i, (day, bar) in enumerate(slots.items()):
        session = date.fromisoformat(day)
        if previous is not None and trading.next_session(previous) != session:
            window.clear()
        previous = session
        if bar is None:
            window.clear()
        else:
            window.append(bar)
        if len(window) < _WINDOW:
            if i >= _WINDOW - 1:
                skipped["日线缺失、无效或未收盘"] += 1
            continue
        quote = _quote(q["code"], q.get("name", ""), window)
        ctx = dict(
            sector="",
            sectorRank=0,
            sectorCount=0,
            sectorChange=None,
            sectorScore=None,
            moodScore=None,
            moodCount=0,
            benchmark20=None,
            auction=None,
        )
        if strategy == "相对强度":
            ctx["benchmark20"] = _index_return(day, benchmark, positions)
            if ctx["benchmark20"] is None:
                skipped["缺少同日沪深300或此前 20 个交易日的有效收盘价"] += 1
                continue
        if strategy == "竞价异动":
            ctx["auction"] = factors15.auction_for(quote, auctions.get(day))
            if ctx["auction"] is None:
                skipped["无当日有效的集合竞价记录"] += 1
                continue
        signals = multi15.evaluate(quote, list(window), ctx, weights=weights)
        signal = next((s for s in signals if s["strategy"] == strategy), None)
        if not signal or not signal["available"] or signal["status"] == "数据不足":
            reason = signal.get("missing") if signal else None
            skipped[reason or "未通过策略的数据检查"] += 1
            continue
        yield dict(
            date=day,
            price=bar["close"],
            strategy=strategy,
            score=signal["score"],
            status=signal["status"],
            risk=signal["risk"],
            matched=signal["matched"],
            parts=signal["parts"],
            coverage=signal["coverage"],
            trigger=signal["trigger"],
            reasons=signal["reasons"],
            risks=signal["risks"],
        )


def _measure(row, slots, pending, last):
    day = date.fromisoformat(row["date"])
    targets, changes, provisional = {}, {}, []
    for offset in range(1, _PERIODS[-1] + 1):
        day = trading.next_session(day)
        if offset not in _PERIODS:
            continue
        key, target = str(offset), day.isoformat()
        bar = slots.get(target)
        close = bar["close"] if bar else None
        if close is not None:
            state = "已完成"
        elif target in pending:
            state = "待收盘"
            provisional.append(key)
        elif target > last:
            state = "未到期"
        else:
            state = "缺失"
        targets[key] = dict(date=target, price=close, state=state)
        changes[key] = (round(100 * (close / row["price"] - 1), 2) or 0.0) if close is not None else None
    row.update(returns=changes, targets=targets, pending=provisional)


def _summary(rows):
    periods = {}
    for n in _PERIODS:
        key = str(n)
        states = Counter(row["targets"][key]["state"] for row in rows)
        values = [row["returns"][key] for row in rows if row["returns"][key] is not None]
        count = len(values)
        up, down = sum(x > 0 for x in values), sum(x < 0 for x in values)
        periods[key] = dict(
            count=count,
            up=up,
            flat=count - up - down,
            down=down,
            average=(round(fsum(values) / count, 2) or 0.0) if count else None,
            upRate=round(100 * up / count, 1) if count else None,
            pending=states["待收盘"],
            immature=states["未到期"],
            missing=states["缺失"],
        )
    return dict(count=len(rows), periods=periods)


def research(q, bars, strategy, *, benchmark=None, auctions=None, weights=None):
    """按已载入日线重算。返回各状态的完整明细及分周期汇总，按日期升序。"""
    if strategy not in multi15.STRATEGIES:
        raise ValueError("请选择有效的多策略名称")
    weights = multi15.validated(weights)
    slots, pending = _series(bars, q["code"])
    first, last = next(iter(slots), ""), next(reversed(slots), "")
    skipped = Counter()
    message = ""
    rows = []
    if strategy == "板块龙头":
        message = "缺少历史当日的行业成分和涨跌分布，无法重建板块龙头。可到多策略档案核对当时的信号。"
    elif len(slots) < _WINDOW:
        message = f"日线不足，需要连续 {_WINDOW} 个交易日的有效收盘数据。"
    else:
        rows = list(_signals(q, slots, strategy, benchmark or [], auctions or {}, weights, skipped))
        if not rows:
            message = "没有可重算的交易日。" + skipped.most_common(1)[0][0] + "。"
    # 筛选完成后独立查找目标交易日。缺失、未确认的收盘价不以其他日期替代。
    for row in rows:
        _measure(row, slots, pending, last)
    return dict(
        code=q["code"],
        name=q.get("name", ""),
        strategy=strategy,
        weights=weights,
        window=_WINDOW,
        start=first,
        end=last,
        bars=len(bars),
        closed=sum(b is not None for b in slots.values()),
        pending=len(pending),
        skipped=dict(skipped),
        message=message,
        rows=rows,
        summary={
            s: _summary(rows if s == "全部" else [r for r in rows if r["status"] == s]) for s in _STATES
        },
    )
