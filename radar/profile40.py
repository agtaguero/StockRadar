"""Auditable execution review from personal statements, never a trading interface."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import fmean

from . import account37, demo, execution16, facts41, ledger37, portfolio16, sectors, signals16, trading

OPERATIONS = {"profile40"}
LABELS = {
    "chase": "追高观察",
    "early": "卖后上涨",
    "delay": "止损延后",
    "frequency": "连亏后频繁开仓",
    "drift": "偏离数值计划",
}
GUIDE = {
    "chase": "复查每笔买入与上一交易日收盘价的距离，记录是否已有入场条件。",
    "early": "回看卖出时已知的失效条件。卖后上涨只能作为事后观察。",
    "delay": "区分跌停和停牌限制，核对首次可退出日与实际清仓日。",
    "frequency": "将连亏后的开仓次数与平时对照，复查每笔事前理由是否独立。",
    "drift": "开仓前保存并锁定可核对的价格区间和持有期，记录临时调整原因。",
}
INDEX = "sh000300"


def sample_plan(code, strategy, day):
    """Strictly an illustrative scenario, only for built-in demo statements."""
    old = prev(day)
    q = next((b for b in demo.history(code) if b["date"] == old), None)
    if not q:
        return None
    price = q["close"]
    return dict(
        lockId="演示-" + day,
        locked=old + " 18:00:00",
        code=code,
        strategy=strategy,
        entry=price,
        zoneLow=round(price * 0.99, 2),
        zoneHigh=round(price * 1.01, 2),
        stop=round(price * 0.98, 2),
        target=round(price * 1.03, 2),
        days=4,
        confirm="合成样例，仅按价格区间",
        risks="合成资料，不是个人事前记录",
        demo=True,
    )


def prev(day):
    return str(trading.previous_session(date.fromisoformat(day)))


def following(day):
    return str(trading.next_session(date.fromisoformat(day)))


def duration(start, end):
    count = 0
    while start < end:
        start = following(start)
        count += int(start <= end)
    return count


def _label(n):
    return "1 日以内" if n <= 1 else "2 至 5 日" if n <= 5 else "6 至 20 日" if n <= 20 else "超过 20 日"


def split(rows):
    """Only a complete liquidation closes a round. Do not assign post-sale dividends by guesswork."""
    state = ledger37.validate(rows)
    live = {}
    rounds = []
    unassigned = 0
    for r in state.entries:
        code = r["code"]
        if not code:
            continue
        if r["side"] in ("buy", "opening") and r["before"] == 0:
            live[code] = []
        if code not in live:
            unassigned += round(r["pnl"] * 100)
            continue
        live[code].append(r)
        if r["side"] == "sell" and r["after"] == 0:
            rounds.append(live.pop(code))
    return rounds + list(live.values()), unassigned / 100


def exit_path(code, plan, first, series, end, mode="all"):
    """Compare a close trigger with the first executable later open, skipping blocked auctions."""
    day = first
    elapsed = 0
    trigger = ""
    trigger_day = ""
    skipped = []
    while day <= end:
        b = series.get(day)
        if not b or not b.get("volume"):
            return dict(state="缺少日线", why=day + " 无有效行情", trigger=trigger_day, skipped=skipped)
        if trigger:
            order = execution16.match(
                code, "sell", day, b, series.get(prev(day)), qty=1000, available=1000
            )
            if order["ok"]:
                return dict(state="已触发", why=trigger, trigger=trigger_day, exit=day, skipped=skipped)
            if "跌停" not in order["reason"] and "停牌" not in order["reason"]:
                return dict(
                    state="退出资料不足", why=order["reason"], trigger=trigger_day, skipped=skipped
                )
            skipped.append(day + " " + order["reason"])
        elif b["close"] <= plan["stop"]:
            trigger = "收盘跌至失效价"
            trigger_day = day
        elif mode == "all" and (b["close"] >= plan["target"] or elapsed >= plan["days"]):
            trigger = "收盘达到目标价" if b["close"] >= plan["target"] else "达到持有期"
            trigger_day = day
        day = following(day)
        elapsed += 1
    return dict(state="窗口未完成", why=trigger or "尚未触发", trigger=trigger_day, skipped=skipped)


def scenario(code, items, plan, series, end):
    buys = [r for r in items if r["side"] == "buy"]
    if not plan or not buys:
        return dict(state="没有事前计划")
    if any(r["side"] not in ("buy", "sell") for r in items):
        return dict(state="含期初或权益事项，未强行对照")
    if any(r["unknown"] for r in items):
        return dict(state="实际费用未核实")
    if any((r.get("plan") or {}).get("lockId") != plan["lockId"] for r in buys):
        return dict(state="加仓时计划不同或缺失")
    valid = [r for r in buys if plan["zoneLow"] <= r["price"] <= plan["zoneHigh"]]
    if not valid:
        return dict(state="区间外不参与", net=0, qty=0, skipped=[], why="全部买价均在原定范围外")
    first = valid[0]["date"]
    path = exit_path(code, plan, first, series, end)
    if not path.get("exit"):
        return path
    held = [r for r in valid if r["date"] < path["exit"]]
    qty = sum(r["qty"] for r in held)
    cost = sum(r["gross"] + r["fee"] for r in held)
    d = path["exit"]
    fill = execution16.match(
        code,
        "sell",
        d,
        series.get(d),
        series.get(prev(d)),
        qty=qty,
        available=qty,
        name=items[0]["name"],
    )
    if not fill["ok"]:
        return dict(state="未能成交", why=fill["reason"])
    return dict(
        path,
        net=round(fill["cashFlow"] - cost / 100, 2),
        qty=qty,
        entryCost=cost / 100,
        exitPrice=fill["price"],
        fees=fill["fees"],
        excluded=len(buys) - len(held),
    )


def analyze(items, series, index, industry, end):
    first = items[0]
    last = items[-1]
    code = first["code"]
    closed = last["after"] == 0
    plan = first.get("plan")
    start = first["date"]
    done = last["date"] if closed else end
    held = duration(start, done)
    entry = [r for r in items if r["side"] in ("buy", "opening")]
    out = [r for r in items if r["side"] == "sell"]
    strategy = (plan or {}).get("strategy") or first["strategy"] or "未标记"
    pnl = round(sum(r["pnl"] for r in items), 2)
    paid = sum(r["gross"] + r["fee"] for r in entry) / 100
    avg = sum(r["gross"] for r in out) / sum(r["qty"] for r in out) / 100 if out else None
    regime = portfolio16._regime(index, prev(start))
    evidence = []
    notes = []

    def tag(k, msg):
        evidence.append(dict(key=k, text=msg))

    if not plan:
        notes.append("首次成交缺少已锁定的事前计划")
    if first["side"] == "opening":
        notes.append("含期初持仓，实际买入时间未知")
    if any(r["unknown"] for r in items):
        notes.append("部分费用按零暂估")
    for r in entry:
        if r["side"] != "buy":
            continue
        ref = series.get(prev(r["date"]))
        if ref and ref["close"] > 0:
            move = (r["price"] / ref["close"] - 1) * 100
            if move >= 5 - 1e-8:
                tag(
                    "chase",
                    f"{r['date']} 买入 {r['price']:.3f}，较相邻昨收 {ref['close']:.2f} 高 {move:.2f}%",
                )
        else:
            notes.append(r["date"] + " 无相邻昨收，未判断追高")
        own = r.get("plan")
        if own and not own["zoneLow"] <= r["price"] <= own["zoneHigh"]:
            tag(
                "drift",
                f"流水 #{r['id']} 买入 {r['price']:.3f}，原区间 {own['zoneLow']:.2f} 至 {own['zoneHigh']:.2f}",
            )
        if own and r["strategy"] and own["strategy"] != r["strategy"]:
            tag("drift", f"流水 #{r['id']} 登记策略与原策略不一致")
    if plan and held > plan["days"]:
        tag("drift", f"持有 {held} 个交易日，原定 {plan['days']} 日。请核对交易限制")
    if plan:
        # Do not use a closing price learned after the final execution.
        stop = exit_path(code, plan, start, series, done, "stop")
        if stop.get("exit") and stop["exit"] < done:
            tag(
                "delay",
                stop["trigger"]
                + " 收盘触及失效条件，按日线 "
                + stop["exit"]
                + " 首次可退出，持仓至 "
                + done,
            )
        elif stop["state"] in ("缺少日线", "退出资料不足"):
            notes.append("止损检查 · " + stop["why"])
    follow = []
    if closed:
        day = done
        for _ in range(5):
            day = following(day)
            if day > end or not series.get(day, {}).get("volume"):
                break
            follow.append(dict(day=day, close=series[day]["close"]))
        if len(follow) == 5:
            high = max(follow, key=lambda r: r["close"])
            increase = (high["close"] / avg - 1) * 100
            if increase >= 5 - 1e-8:
                tag(
                    "early", f"事后 5 日内 {high['day']} 收盘较本轮卖出均价 {avg:.3f} 高 {increase:.2f}%"
                )
        else:
            notes.append("卖后 5 个交易日未满或有缺口，未判断早卖")
    comparison = scenario(code, items, plan, series, end) if closed else dict(state="尚未清仓")
    if comparison.get("net") is not None:
        comparison["difference"] = round(comparison["net"] - pnl, 2)
    return dict(
        code=code,
        name=first["name"] or code,
        start=start,
        finish=done if closed else None,
        qty=last["after"],
        closed=closed,
        strategy=strategy,
        industry=industry or "未归档",
        regime=regime,
        days=held,
        length=_label(held),
        pnl=pnl,
        cost=paid,
        net=round(100 * pnl / paid, 4) if paid and closed else None,
        realized=closed,
        plan=plan,
        actions=items,
        avgExit=avg,
        evidence=evidence,
        notes=notes,
        follow=follow,
        scenario=comparison,
    )


def overtrade(rounds):
    """Do not count future losses or infer the order of same-day fills with missing timestamps."""
    sequence = []
    for i, r in enumerate(rounds):
        sequence.append((r["actions"][0], False, i))
        if r["closed"]:
            sequence.append((r["actions"][-1], True, i))
    streak = 0
    last = None
    recent = []
    for row, closed, i in sorted(sequence, key=lambda x: ledger37.sort_key(x[0])):
        if closed:
            if rounds[i]["pnl"] < 0:
                streak += 1
                if streak >= 2:
                    if not last or duration(last["date"], row["date"]) > 3:
                        recent = []
                    last = row
            else:
                streak = 0
                recent = []
                last = None
        elif row["side"] == "buy" and last and duration(last["date"], row["date"]) <= 3:
            if last["date"] == row["date"] and (
                not last["hasTime"] or not row["hasTime"] or last["time"] >= row["time"]
            ):
                continue
            recent = [d for d in recent if duration(d, row["date"]) <= 3] + [row["date"]]
            if len(recent) >= 3:
                rounds[i]["evidence"].append(
                    dict(
                        key="frequency",
                        text=f"连续 {streak} 轮亏损后 3 个交易日内已新开 {len(recent)} 轮。分批加仓不重复计数",
                    )
                )


def summary(rows):
    valid = [r for r in rows if r["closed"]]
    pairs = [r for r in valid if "difference" in r["scenario"]]
    net = [r["net"] for r in valid if r["net"] is not None]
    with_plan = [r for r in valid if r["plan"]]
    return dict(
        count=len(rows),
        closed=len(valid),
        planned=len(with_plan),
        wins=sum(r["pnl"] > 0 for r in valid),
        avg=round(fmean(net), 3) if net else None,
        pnl=round(sum(r["pnl"] for r in valid), 2),
        paired=len(pairs),
        difference=round(sum(r["scenario"]["difference"] for r in pairs), 2) if pairs else None,
        deviations=sum(any(x["key"] == "drift" for x in r["evidence"]) for r in with_plan),
    )


def build(rounds):
    overtrade(rounds)
    groups = []
    counts = Counter()
    pending = Counter()
    for r in rounds:
        tags = {item["key"] for item in r["evidence"]}
        counts.update(tags)
        if not r["closed"]:
            pending.update(tags)
    for key, title in (
        ("strategy", "策略"),
        ("length", "持有周期"),
        ("industry", "行业"),
        ("regime", "入场前市场"),
    ):
        buckets = defaultdict(list)
        for r in rounds:
            buckets[r[key]].append(r)
        for value, subset in sorted(buckets.items()):
            groups.append(dict(key=key, title=title, name=value, **summary(subset)))
    guide = [
        dict(key=k, count=counts[k], pending=pending[k], text=GUIDE[k], label=LABELS[k])
        for k in sorted(LABELS, key=lambda k: -counts[k])
    ]
    return dict(summary=summary(rounds), groups=groups, guide=guide, rows=rounds[::-1])


def series(db, mode, code, start, end):
    if mode == "demo":
        return {b["date"]: b for b in demo.history(code) if start <= b["date"] <= end}
    data = {}
    for day, price, raw in db.execute(
        "SELECT date,close,data FROM bars WHERE code=? AND finalized=1 AND date BETWEEN ? AND ?",
        (code, start, end),
    ):
        if b := signals16._bar(code, day, price, raw):
            data[day] = b
    return data


def request(c, op, x, token=None):
    db = c.db.connection
    raw = account37.entries(db)
    rounds, extra = split(raw)
    after = account37.clock(c)
    end = (
        str(after.date())
        if after.hour >= 15 and trading.is_session(after.date())
        else prev(str(after.date()))
    )
    first = min((r["date"] for r in raw), default=end)
    index = series(db, c.mode, INDEX, str(date.fromisoformat(first) - timedelta(days=50)), end)
    items = []
    by_code = defaultdict(list)
    for rows in rounds:
        by_code[rows[0]["code"]].append(rows)
    for code, groups in by_code.items():
        if token is not None and token.is_set():
            raise InterruptedError("已停止核对")
        stock = series(db, c.mode, code, prev(first), end)
        facts = facts41.records(db, c.mode, code, after.isoformat(" "), execution=True)
        for rows in groups:
            entry = rows[0]
            at = entry["date"] + " " + entry["time"]
            prior = facts41.active(facts, entry["date"], at).get("industry")
            industry = (
                prior["value"]
                if prior
                else sectors.classify(code, "", c.q.get(code, {}).get("sector", ""))[0] + "（当前）"
            )
            items.append(analyze(rows, stock, index, industry, end))
    items.sort(key=lambda r: ledger37.sort_key(r["actions"][-1]))
    return dict(
        **build(items),
        extra=extra,
        demo=c.mode == "demo",
        today=end,
        labels=LABELS,
        types=account37.fmt.SIDES,
    )
