"""Five-session cloud experiment. Deterministic paper execution with no broker integration."""

from datetime import datetime, time, timedelta

from radar.ai import decision_inputs as pilot50
from radar.ai import equity_curve as trace50
from radar.ai import evaluation as evaluate50
from radar.ai import order_feedback as feedback50
from radar.ai import price_checks as levels50
from radar.ai import selection_review as score50
from radar.ai import session_comparison as repeat50
from radar.backtest import execution_ledger as ledger47
from radar.backtest import five_sessions as session47
from radar.backtest import holding_review as holding50
from radar.backtest import lots as lots50
from radar.base import price_rules
from radar.base import sessions as trading
from radar.base import usage as usage50
from radar.market import execution as execution16
from radar.market.execution import amount_fen
from radar.market.snapshots import INDEX, stamp, stock
from radar.portfolio import trade_impact as impact50
from radar.research import screen_inputs

ACTIVE = ("running", "paused")


def _day(s, day):
    return dict(
        day=day,
        calls=0,
        callsLeft=s["config"]["requests"],
        inputChars=0,
        outputChars=0,
        orders=0,
        rejected=0,
        errors=0,
        decisions=0,
        advanced=0,
        waits=0,
        frames=0,
        gaps=0,
        scans=0,
        first="",
        last="",
        closes=[],
        maxSeen=0,
        **usage50.counts(),
    )


def event(s, t, kind, text, **extra):
    s["clock"] = stamp(t)
    s["message"] = text
    s.setdefault("_events", []).append(dict(time=stamp(t), kind=kind, text=text, **extra))


def schedule(t, full=False):
    """A late start need not consume a day. Before opening, the current session is still full."""
    if type(full) is not bool:
        raise ValueError("请选择实验开始时间")
    return session47.schedule(t.replace(hour=15) if full and t.time() >= time(9, 30) else t)


def partial(dates, t):
    return bool(dates and dates[0] == str(t.date()) and t.time() >= time(9, 30))


def planning_key(t):
    """Only these boundaries can change an unstarted plan. No account reads or network."""
    day = t.date()
    return (
        day,
        t.time() >= time(9, 30),
        t.time() >= session47.LAST_ENTRY,
        trading.verified(day),
        trading.verified(day.replace(month=1, day=1, year=day.year + 1)) if day.year < 9999 else False,
    )


def planning(t):
    def option(full):
        try:
            return schedule(t, full), ""
        except ValueError as exc:
            return [], str(exc)

    dates, message = option(False)
    complete, full_message = option(True)
    return dict(
        now=stamp(t),
        dates=dates,
        notice=message,
        partial=partial(dates, t),
        fullDates=complete,
        fullNotice=full_message,
    )


def new(config, model, t, *, full=False):
    cfg = pilot50.configuration(config)
    cfg["costs"] = execution16.validate_costs()
    dates = schedule(t, full)
    s = dict(
        config=cfg,
        model=model,
        terms=repeat50.signature(model, cfg),
        dates=dates,
        book=ledger47.new(cfg["capital"] * 100),
        status="running",
        created=stamp(t),
        since=stamp(t),
        index={},
        daily=[],
        weekly=None,
        pending=[],
        frozen={},
        observations={},
        scan={},
        candidates=[],
        decisionDue="",
        lastDecision=None,
        errors=0,
        retry="",
        lastMark="",
        lastClose="",
        lastCall="",
        rescan=False,
        trajectory=[],
        serial=0,
    )
    s["today"] = _day(s, dates[0])
    s["morning"] = impact50.freeze(s["book"])
    event(s, t, "start", "已启动五个交易日的独立虚拟账户")
    return s


def summary(s):
    out = ledger47.summary(s["book"], s["config"]["capital"] * 100)
    idx = s["index"]
    base = round(100 * (idx["mark"] / idx["start"] - 1), 4) if idx else None
    result = dict(out, benchmark=base, excess=round(out["rate"] - base, 4) if base is not None else None)
    if s["status"] not in ACTIVE:
        return evaluate50.qualified(s, result, s["dates"][-1])
    return result


def _reject(s, t, order, reason, *, result=None):
    feedback50.outcome(s, order, result or feedback50.REJECTIONS.get(reason, feedback50.OTHER))
    s["today"]["rejected"] += 1
    event(s, t, "reject", reason, order=order)


def expire(s, t, reason=""):
    remaining = []
    for order in s["pending"]:
        if reason or stamp(t) > order["expires"] or session47.window(t) != "live":
            _reject(
                s,
                t,
                order,
                reason or "委托已过期或连续交易时段已结束",
                result=feedback50.CANCELLED if reason else feedback50.EXPIRED,
            )
        else:
            remaining.append(order)
    changed = len(remaining) != len(s["pending"])
    s["pending"] = remaining
    w = s.get("watchLevels")
    if w and (reason or stamp(t) >= w["stop"] or session47.window(t) != "live"):
        s.pop("watchLevels")
        event(
            s,
            t,
            "price",
            f"#{w['number']} 观察价位已结束，抽样 {w['checks']} 次，未产生提前请求",
            number=w["number"],
            levels=w,
        )
        changed = True
    return changed


def _closing(s, t):
    today = s["today"]
    day = today["day"]
    expire(s, t, "交易日结束，未补单")
    book = s["book"]
    trades = [r for r in book["trades"] if r["time"][:10] == day]
    result = evaluate50.qualified(s, summary(s), day)
    prev = s["daily"][-1]["pnl"] if s["daily"] else 0
    notes = []
    if not today["frames"]:
        notes.append("没有有效盘中采样，未补单")
    elif today["first"][11:] > "09:35:00" or today["last"][11:] < "14:50:00":
        notes.append("盘中观察未覆盖完整交易时段")
    if today["gaps"]:
        notes.append(f"连续交易期间有 {today['gaps']} 段采样间断")
    if not today["decisions"]:
        notes.append("没有收到可执行的云端决策")
    if today.get("modelStop"):
        notes.append(today["modelStop"])
    if usage_issue := usage50.stop(s):
        notes.append(usage_issue)
    if today["errors"]:
        notes.append(f"请求或校验异常 {today['errors']} 次")
    missing = sorted(set(book["holdings"]) - set(today["closes"]))
    if missing:
        notes.append("缺收盘报价，沿用原估值 " + "、".join(missing))
    if INDEX not in today["closes"]:
        notes.append("沪深 300 缺确认收盘")
    if s["scan"].get("shortfall"):
        notes.append(f"本轮合格 {s['scan']['valid']:,} 只，未达到所选 5,000 只门槛")
    elif s["scan"] and s["scan"]["index"] < s["scan"]["parts"]:
        notes.append("本轮全市场初选未完成")
    choice, comparisons = score50.score(s)
    if choice and comparisons:
        event(
            s,
            t,
            "compare",
            f"{day} 首次判断 · 核对 {len(comparisons)} 只候选收盘表现",
            number=choice["number"],
            choice=choice,
            rows=comparisons,
        )
    result.update(
        today,
        choice=choice,
        change=result["pnl"] - prev,
        notes=notes,
        held=len(book["holdings"]),
        buys=sum(r["side"] == "买入" for r in trades),
        sells=sum(r["side"] == "卖出" for r in trades),
        costs=sum(r["fees"] for r in trades),
        holdings=list(book["holdings"]),
        marketReview=s["scan"].copy(),
    )
    result["impact"] = impact50.compare(s, result)
    s["daily"].append(result)
    event(s, t, "close", f"{day} 已结算 · 当日 {result['change'] / 100:+,.2f} 元")
    if len(s["daily"]) == len(s["dates"]):
        s["status"] = "finished"
        s["weekly"] = review(s)
        event(s, t, "finish", "五日实验已结束，已生成周报。不再调用模型。")
    else:
        s.update(
            scan={},
            morning=impact50.freeze(book, day),
            today=_day(s, s["dates"][len(s["daily"])]),
            decisionDue="",
            rescan=False,
            retry="",
            errors=0,
            lastMark="",
            lastClose="",
            observations={},
            lastPrices={},
            candidates=[],
        )


def contributions(s):
    items = {}
    for trade in s["book"]["trades"]:
        c = trade["code"]
        row = items.setdefault(
            c,
            dict(
                code=c,
                name=trade["name"],
                buys=0,
                sells=0,
                fees=0,
                realized=0,
                floating=0,
                opened=trade["time"],
                thesis=trade["reason"],
                last=trade["time"],
                exit="",
                entryDecision=trade["decision"],
            ),
        )
        row["fees"] += trade["fees"]
        row["last"] = trade["time"]
        if trade["side"] == "买入":
            row["buys"] += 1
            row.update(
                thesis=trade["reason"], entryDecision=trade["decision"], opened=trade["time"], exit=""
            )
        else:
            row["sells"] += 1
            row["realized"] += trade["pnl"]
            row["exit"] = trade["reason"]
    for c, row in items.items():
        pos = s["book"]["holdings"].get(c)
        if pos:
            row["floating"] = pos["mark"] * pos["qty"] - pos["cost"]
        row["pnl"] = row["realized"] + row["floating"]
        row["weight"] = round(row["pnl"] / s["config"]["capital"], 4)
    return sorted(items.values(), key=lambda item: item["pnl"], reverse=True)


def review(s):
    r = summary(s)
    trades = s["book"]["trades"]
    closed = sorted((x for x in trades if x["side"] == "卖出"), key=lambda x: x["pnl"])
    all_days = s["daily"] + ([s["today"]] if len(s["daily"]) < len(s["dates"]) else [])
    counts = {
        k: sum(d.get(k, 0) for d in all_days)
        for k in (
            "calls",
            "inputChars",
            "outputChars",
            "decisions",
            "advanced",
            "orders",
            "waits",
            "rejected",
            "errors",
            "gaps",
            *usage50.KEYS,
        )
    }
    attribution = contributions(s)
    if sum(c["pnl"] for c in attribution) != r["pnl"]:
        raise ValueError("收益归因未对平")
    notes = [
        f"其中 {counts['waits']} 次主动观望，{counts['rejected']} 笔未执行。需结合当时的市场覆盖与风险判断。",
        f"卖出 {len(closed)} 笔，成交费用 {r['fees'] / 100:,.2f} 元，滑点成本 {r['slippage'] / 100:,.2f} 元，已计入收益。",
    ]
    if attribution:
        biggest = max(attribution, key=lambda c: abs(c["pnl"]))
        notes.append(
            f"影响最大的是 {biggest['name']}（{biggest['code']}），对初始资金贡献 {biggest['weight']:+.2f} 个百分点，包含浮动盈亏。"
        )
        if r["pnl"] > 0 and r["pnl"] <= biggest["pnl"]:
            notes.append("扣除最大盈利标的后收益不再为正，注意单只股票的影响。")
    else:
        notes.append("本轮没有成交，无法用本轮检验交易收益。可核对观望、拒单和数据缺口。")
    paths = holding50.summarize(s)
    if paths:
        if s["config"].get("rebalance"):
            if sum(item["net"] for item in paths) != r["pnl"]:
                raise ValueError(lots50.CORRUPT)
            notes.append("分批调仓按先买先卖核算，胜率按卖出笔数计算。拆分或合并的批次不比较最佳离场。")
        notes.append(holding50.conclusion(paths))
    if closed:
        notes.append(
            f"每笔卖出平均盈亏 {r['realized'] / len(closed) / 100:+,.2f} 元。对照盈亏贡献和原始假设，检查是否由单笔交易主导。"
        )
    if r["excess"] is not None:
        notes.append(f"相对沪深 300 为 {r['excess']:+.2f} 个百分点，基准自首个有效盘中点位计算。")
    if s["book"]["holdings"]:
        notes.append("期末仍有未卖出股票，权益含未实现盈亏，未强行平仓。")
    if any(d.get("notes") for d in all_days):
        notes.append("部分交易日存在覆盖缺口或缺失估值，逐日说明见日报。")
    if s["status"] == "ended":
        notes.append("本轮提前结束，未满五日。")
    notes.append(
        "一个交易周的样本不足以证明策略稳定。请比较多个独立周期、回撤及费用。模型服务费不计入模拟资产。"
    )
    return dict(
        result=r,
        totals=counts,
        checks=evaluate50.checks(s, r, counts, attribution),
        attribution=attribution,
        impact=impact50.summarize(s["daily"]),
        paths=paths,
        notes=notes,
        best=closed[-1] if closed else None,
        worst=closed[0] if closed else None,
        days=len(s["daily"]),
    )


def roll(s, t, *, confirmed=False, defer_today=False):
    if s["status"] not in ACTIVE or stamp(t) < s["clock"]:
        return False
    changed = expire(s, t)
    while s["status"] in ACTIVE:
        day = s["today"]["day"]
        if (
            day > str(t.date())
            or day == str(t.date())
            and (defer_today or not (t.time() >= session47.FINAL or (confirmed and t.hour >= 15)))
        ):
            break
        _closing(s, t)
        changed = True
    return changed


def control(s, op, t):
    if s["status"] not in ACTIVE or stamp(t) < s["clock"]:
        raise ValueError("此轮已归档或时钟倒退，请刷新后检查")
    if roll(s, t) and s["status"] == "finished":
        return
    if op == "pause" and s["status"] == "running":
        s["status"] = "paused"
        expire(s, t, "暂停时撤销委托")
        event(s, t, "pause", "已暂停云端请求，撤销待成交委托，交易日期不顺延")
    elif op == "resume":
        s.update(status="running", since=stamp(t), errors=0, lastMark="")
        if not s["scan"].get("shortfall"):
            s["retry"] = ""
        if not s["rescan"]:
            s["decisionDue"] = ""
        expire(s, t, "恢复时不重放之前的委托")
        event(s, t, "resume", "已恢复，等待新报价")
    elif op == "end":
        s["status"] = "ended"
        expire(s, t, "提前结束")
        s["weekly"] = review(s)
        event(s, t, "end", "提前结束，按最后有效报价估值，未强行卖出")
    else:
        raise ValueError("状态已变化，请刷新")


def accept(s, decision, packet, t, *, sources=None):
    """Bind each decision to the received inputs. A decision never chooses its own fill price."""
    if (
        s["status"] != "running"
        or s["pending"]
        or not live(s, t)
        or packet["now"] < s["since"]
        or packet["now"] > stamp(t)
    ):
        raise ValueError("决策已失效，未生成委托")
    day = s["today"]
    rows = {r["code"]: r for r in packet["rows"]}
    if not rows:
        raise ValueError("没有有效报价")
    staged = bool(s["config"].get("rebalance"))
    if staged != (packet.get("rebalance") is True):
        raise ValueError("分批调仓与已授权方案不符")
    for order in decision["orders"]:
        if (
            staged != ("sellQty" in order)
            or staged
            and (
                type(order["sellQty"]) is not int
                or (order["sellQty"] != 0 if order["side"] == "buy" else order["sellQty"] <= 0)
            )
        ):
            raise ValueError("必须按已授权的委托格式明确卖出数量")
    chosen = {o["code"] for o in decision["orders"]}
    if decision.get("levels"):
        if not s["config"].get("priceReview") or packet.get("priceReview") is not True:
            raise ValueError("本轮未授权观察价位")
        chosen.update(x["code"] for x in decision["levels"])
    if not chosen <= rows.keys():
        raise ValueError("没有提供该股报价")
    for row in rows.values():
        if chosen and row["code"] not in chosen:
            continue
        tick = datetime.fromisoformat(row["at"])
        if (
            not 0 <= (t - tick).total_seconds() <= screen_inputs.STALE_SECONDS
            or row["at"] < s["since"]
            or row["at"] > packet["now"]
            or session47.window(tick) != "live"
        ):
            raise ValueError("决策返回时行情已过期，需要重新观察")
    score50.freeze(s, packet, decision, t)
    s["lastPrices"] = {c: dict(time=r["at"], price=r["price"]) for c, r in rows.items()}
    day["decisions"] += 1
    day["waits"] += int(not decision["orders"])
    day["orders"] += len(decision["orders"])
    s["decisionDue"] = stamp(t + timedelta(minutes=decision["next"]))
    s["rescan"] = decision.get("rescan", False) and day["scans"] < s["config"]["scans"]
    s["outcomes"] = {}
    explanation = levels50.register(s, decision, rows, t)
    annotation = {}
    if explanation:
        annotation["levelStatus"] = explanation
    if trigger := packet.get("priceTrigger"):
        annotation["priceTrigger"] = trigger
    s["lastDecision"] = dict(time=stamp(t), number=s["serial"], **decision, **annotation)
    event(
        s,
        t,
        "decision",
        decision["view"],
        number=s["serial"],
        answer=decision,
        request=packet,
        **annotation,
    )
    for order in decision["orders"]:
        detail = rows[order["code"]]
        expected = dict(
            order,
            accepted=stamp(t),
            expires=stamp(t + timedelta(seconds=screen_inputs.STALE_SECONDS)),
            proposal=detail["price"],
            sample=detail["at"],
            sampleSource=(sources or {}).get(order["code"], ""),
            number=s["serial"],
        )
        violation = _budget(s, expected, t, set())
        if violation:
            _reject(s, t, expected, violation)
        else:
            s["pending"].append(expected)
    s["pending"].sort(key=lambda r: r["side"] != "sell")


def live(s, t):
    return (
        s["status"] == "running"
        and s["today"]["day"] == str(t.date())
        and stamp(t) >= s["clock"]
        and session47.window(t) == "live"
    )


def _budget(s, o, t, blocked, *, price=None):
    c = o["code"]
    book = s["book"]
    cfg = s["config"]
    pos = book["holdings"].get(c)
    if c in s["frozen"]:
        return s["frozen"][c]
    if o["side"] == "sell":
        if not pos:
            return "没有该股模拟持仓"
        if cfg.get("rebalance"):
            return lots50.validate_sale(pos, o.get("sellQty"), str(t.date()))
        if pos["opened"][:10] >= str(t.date()):
            return "当日买入，T+1 尚不可卖"
    else:
        if pos:
            if not cfg.get("rebalance"):
                return "本轮不重复加仓"
            cap = lots50.capacity(cfg, pos, price or price_rules.price_fen(o["proposal"]))
            if o["amount"] * 100 > cap:
                return lots50.EXCEEDS
        if c in blocked:
            return "已在本地黑名单，禁止买入"
        if o["amount"] * 100 > cfg["capital"] * cfg["maxPct"]:
            return "单笔超过初始资金的仓位上限"
    return ""


def _fill(s, o, q, t, blocked):
    code = o["code"]
    why = _budget(s, o, t, blocked, price=price_rules.price_fen(q["price"]))
    if why:
        return why
    buy = o["side"] == "buy"
    book, cfg = s["book"], s["config"]
    number = s["dates"].index(str(t.date())) + 1
    p = book["holdings"].get(code)
    if abs(q["price"] / o["proposal"] - 1) > 0.02500001:
        return "相对决策报价偏离超过 2.5%，请重新观察"
    if buy:
        if not p and len(book["holdings"]) >= cfg["slots"]:
            return "已满仓位上限"
        if book["cash"] < o["amount"] * 100:
            return "可用现金不足，未擅自缩减预算"
    if buy and q.get("limitUp") and q["price"] >= q["limitUp"]:
        return "触及涨停，禁止买入"
    if not buy and q.get("limitDown") and q["price"] <= q["limitDown"]:
        return "触及跌停，禁止卖出"
    staged = cfg.get("rebalance")
    action = dict(budget=o["amount"]) if buy else dict(sell_qty=o["sellQty"] if staged else p["qty"])
    fill = execution16.match_tick(q, **action, costs=cfg["costs"])
    if not fill["ok"]:
        return fill["reason"]
    if fill["qty"] * 100 > q["volume"]:
        return "股数超过当日累计成交量的 1%"
    pnl, allocations = None, []
    if not buy:
        basis = p["cost"]
        if staged:
            updated, allocations, basis, pnl = lots50.sell(
                p, fill["qty"], amount_fen(fill["price"]), amount_fen(fill["fees"]), str(t.date())
            )
            if pnl != amount_fen(fill["cashFlow"]) - basis:
                raise ValueError(lots50.CORRUPT)
            if updated:
                book["holdings"][code] = updated
            else:
                del book["holdings"][code]
        else:
            del book["holdings"][code]
            pnl = amount_fen(fill["cashFlow"]) - basis
    trade = ledger47.record_trade(book, q, fill, o["why"], pnl=pnl)
    trade.update(
        decision=o["number"],
        decided=o["accepted"],
        sample=o["sample"],
        sampleSource=o.get("sampleSource", ""),
        proposal=o["proposal"],
        evidence=o["evidence"],
        risk=o["risk"],
        budget=o["amount"],
    )
    if buy:
        fresh = ledger47.new_holding(code, trade, number)
        holding50.opening(fresh, q, o["number"])
        book["holdings"][code] = lots50.add(p, fresh, o["number"]) if staged else fresh
    else:
        trade.update(entryTime=p["opened"], invested=basis, age=number - p["entry"])
        if staged:
            trade["allocations"] = allocations
        else:
            trade["path"] = p.get("path")
    if staged:
        current = book["holdings"].get(code)
        trade.update(
            beforeQty=p["qty"] if p else 0,
            afterQty=current["qty"] if current else 0,
            sellableAfter=lots50.available(current, str(t.date())) if current else 0,
        )
    feedback50.outcome(s, o, feedback50.FILLED)
    event(s, t, "fill", f"{trade['side']} {trade['name']} {trade['qty']} 股", trade=trade)
    return ""


def admissible(s, t, rows, *, halted=None, conflicts=()):
    phase = session47.window(t)
    valid = {}
    reasons = {}
    for q in rows:
        if not isinstance(q, dict):
            continue
        c = q.get("code")
        if c != INDEX and not stock(c):
            continue
        violation = (halted or {}).get(c) or s["frozen"].get(c)
        if not violation:
            try:
                violation = session47._check(q, t, False, phase)
            except (KeyError, ValueError, TypeError, OverflowError):
                violation = "异常报价"
        held = s["book"]["holdings"].get(c, {})
        close = held.get("confirmed", {})
        if (
            not violation
            and close
            and close["day"] == price_rules.previous_session_iso(str(t.date()))
            and price_rules.price_fen(q["prev"]) != close["price"]
        ):
            s["frozen"][c] = "持仓昨收与前一交易日确认收盘不符，冻结并保留原估值"
            violation = "昨收不连续"
        if violation == "除权除息" and c in s["book"]["holdings"]:
            s["frozen"][c] = "持仓出现除权除息，冻结并保留前次估值"
        if not violation and phase == "live" and q["time"] < s["since"]:
            violation = "等待启动后的报价"
        last = s["observations"].get(c)
        if not violation and last:
            if q["time"] < last["time"]:
                violation = "逆序报价"
            elif q["time"] == last["time"] and q["price"] != last["price"]:
                violation = "同秒价格冲突"
            elif c != INDEX and "prev" in last and q["prev"] != last["prev"]:
                violation = "昨收不连续"
            elif q["source"] == last["source"] and q["volume"] < last["volume"]:
                violation = "累计成交量倒退"
        if not violation and (c, q["time"]) in conflicts:
            violation = "同秒价格冲突"
        if (
            not violation
            and c in valid
            and valid[c]["time"] == q["time"]
            and valid[c]["price"] != q["price"]
        ):
            violation = "同秒价格冲突"
        if violation:
            reasons[c] = violation
            valid.pop(c, None)
        elif c not in reasons and q["time"] >= valid.get(c, {}).get("time", ""):
            valid[c] = q
    return valid, reasons


def mark(s, t, rows, *, halted=None, conflicts=(), blocked=()):
    """Only authenticated fresh ticks after receipt of an order can fill it."""
    if stamp(t) < s["clock"] or str(t.date()) != s["today"]["day"] or s["status"] != "running":
        return {}
    expire(s, t)
    phase = session47.window(t)
    if not phase:
        return {}
    quotes, missing = admissible(s, t, rows, halted=halted, conflicts=conflicts)
    return _account_tick(s, t, phase, quotes, missing, halted, conflicts, blocked)


def _account_tick(s, t, phase, quotes, missing, halted, conflicts, blocked):
    """Apply previously checked ticks to a book. Public sessions always enter through mark()."""
    book, cov = s["book"], s["today"]
    previous, count = book["drawdown"], len(book["trades"])
    for c, p in book["holdings"].items():
        if c in quotes and quotes[c]["time"] <= p["asof"]:
            if quotes[c]["time"] < p["asof"] or price_rules.price_fen(quotes[c]["price"]) != p["mark"]:
                missing[c] = "逆序或同秒报价冲突"
                del quotes[c]
    for c, q in quotes.items():
        s["observations"][c] = {k: q[k] for k in ("price", "time", "source", "volume", "prev")}
    idx = quotes.get(INDEX)
    if idx:
        if not s["index"] and phase == "live":
            s["index"] = dict(start=idx["price"], since=idx["time"])
        if s["index"] and idx["time"] > s["index"].get("asof", ""):
            s["index"].update(mark=idx["price"], asof=idx["time"], source=idx["source"])
    ledger47.mark(book, quotes)
    holding50.observe(s, quotes, phase)
    if phase == "close":
        impact50.watch(s, conflicts, missing)
        for c, p in book["holdings"].items():
            if c in quotes:
                p["confirmed"] = dict(day=str(t.date()), price=p["mark"])
        cov["closes"] = sorted(set(cov["closes"]).union(quotes))
        if quotes:
            s["lastClose"] = stamp(t)
    elif quotes:
        cov["frames"] += 1
        cov["first"] = cov["first"] or stamp(t)
        if cov["last"]:
            prev = datetime.fromisoformat(cov["last"])
            if (t - prev).total_seconds() - (5400 if prev.hour < 12 <= t.hour else 0) > 240:
                cov["gaps"] += 1
        cov["last"] = stamp(t)
    if phase == "live":
        left = []
        for o in s["pending"]:
            code = o["code"]
            if (code, o["sample"]) in conflicts:
                original = s.get("sample", {}).get("rows", {}).get(code)
                if original and original["at"] == o["sample"]:
                    original["issue"] = "判断前报价存在同秒冲突"
                _reject(s, t, o, "判断前报价存在同秒冲突，撤销委托")
                continue
            q = quotes.get(code)
            if not q or q["time"] <= o["accepted"]:
                reason = (halted or {}).get(code) or missing.get(code)
                if reason and (
                    code in (halted or {})
                    or code in s["frozen"]
                    or reason == "昨收不连续"
                    or reason
                    in (
                        "同秒价格冲突",
                        "除权除息",
                        "停牌或特殊报价",
                        "累计成交量倒退",
                        "风险警示或退市",
                        "成交量与成交额单位冲突",
                    )
                ):
                    _reject(s, t, o, reason)
                else:
                    left.append(o)
                continue
            if why := _fill(s, o, q, t, set(blocked)):
                _reject(s, t, o, why)
        s["pending"] = left
    ledger47.measure(book, s["config"]["capital"] * 100)
    if quotes:
        point = summary(s)
        s["lastMark"] = stamp(t)
        trace50.capture(s, quotes, point, previous, count)
    s["clock"] = stamp(t)
    return quotes
