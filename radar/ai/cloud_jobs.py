"""Plan the next virtual trading step and reserve model calls before dispatch."""

from datetime import timedelta

from radar.ai import (
    capabilities,
    cloud_engine,
    cloud_policy,
    cloud_schedule,
    decision_inputs,
    decision_protocol,
    market_inputs,
    price_checks,
)
from radar.backtest import five_sessions, intraday_flows
from radar.base import usage
from radar.market import snapshots
from radar.market.snapshots import INDEX, dump, stamp

LIST, MARKET, INPUTS, SERIES, TICK, CALL = (
    "cloudList50",
    "cloudMarket50",
    "cloudInfo50",
    "cloudSeries50",
    "cloudTick50",
    "cloudCall50",
)
MONEY = "cloudFlow50"
TITLES = {
    LIST: "正在核对沪深清单",
    MARKET: "正在核对全市场报价",
    INPUTS: "正在补充候选资料",
    SERIES: "后台更新候选日线、资金及公告",
    TICK: "正在核对新报价",
    MONEY: "后台核对盘中资金时点",
    CALL: "等待云端模型回答",
}


def _run(desk, name, s, t, work, **meta):
    desk.tasks[name] = (s["id"], str(t.date()), five_sessions.window(t), meta)
    desk.progress[name] = TITLES[name]
    desk.b.hub.run(name, work)


def limited(desk, s, t):
    return (
        bool(desk.controls and desk.controls.prompt is not None)
        or s["retry"] > stamp(t)
        or s.get("serviceWait", "") > stamp(t)
        or cloud_policy.elapsed(t, s["lastCall"]) < decision_inputs.gap(s["config"])
        or bool(s["today"].get("modelStop"))
        or s["today"]["callsLeft"] <= 0
        or bool(usage.stop(s))
        or desk.auth.limits.slot.locked()
        or desk.auth.limits.wait() > 0
    )


def request_decision(desk, s, t, kind, packet, **meta):
    if limited(desk, s, t) or not cloud_engine.live(s, t) or not desk.models.current(desk.auth):
        return
    limit = capabilities.output_limit(s["config"].get("outputLimit", 2048))
    marker = (s["id"], s["today"]["day"], kind, s["scan"].get("observed"), packet.get("part"))
    advice, desk.reminder = desk.reminder, None
    if advice and advice[0] == marker:
        revised = dict(packet, formatReminder=decision_inputs.REMINDERS[advice[1]])
        if len(dump(revised)) <= 65536:
            packet = revised
    raw = dump(packet)
    if len(raw) > 65536:
        raise ValueError("本次研究材料超出消息限制，请减小每批数量")
    prompt = decision_protocol.prompt(
        kind, levels=packet.get("priceReview") is True, rebalance=packet.get("rebalance") is True
    )
    # Persist a reservation BEFORE any socket may be opened. Never replay an ambiguous request.
    # Keep fractional seconds for the configured gap. Both old and new
    # reservation timestamps are parsed with datetime.fromisoformat.
    s["lastCall"] = t.isoformat(" ")
    s["serial"] += 1
    n = s["serial"]
    today = s["today"]
    today["calls"] += 1
    today["callsLeft"] -= 1
    size = len(raw) + len(prompt)
    today["inputChars"] += size
    if kind == "scout":
        s["scan"]["attempts"] += 1
        s["scan"]["sent"] += len(packet["rows"])
        text = f"初选 {packet['part']}/{packet['parts']} · {len(packet['rows'])} 只"
    else:
        text = f"交易判断 · {len(packet['rows'])} 只新报价"
        if signal := packet.get("priceTrigger"):
            levels = s.pop("watchLevels")
            today["advanced"] = today.get("advanced", 0) + 1
            text = f"价位提前复查 · {len(packet['rows'])} 只新报价"
            cloud_engine.event(
                s,
                t,
                "price",
                f"#{signal['number']} 观察价位已连续确认，发起 #{n} 提前复查",
                number=signal["number"],
                levels=levels,
                priceTrigger=signal,
                nextNumber=n,
            )
    if kind == "decide" and s["config"].get("liveFlow"):
        count = sum("liveFlowAt" in row for row in packet["rows"])
        meta["liveFlowCount"] = count
        if count < len(packet["rows"]):
            if MONEY in desk.tasks:
                meta["liveFlowHint"] = "发送时盘中资金仍在查询"
            else:
                meta["liveFlowHint"] = desk.flows.issue(t) or "未附资金的股票缺少与当前报价相符的记录"
        text += f" · 盘中资金 {count}/{len(packet['rows'])}"
    if "formatReminder" in packet:
        text += " · 附本机校验提示"
    cloud_engine.event(
        s,
        t,
        "request",
        f"#{n} {text} · 已预留 1 次请求",
        number=n,
        stage=kind,
        prompt=prompt,
        request=packet,
        chars=size,
        outputLimit=limit,
        reasoningEffort=capabilities.effort(desk.auth.provider, desk.auth.model, kind),
        model=s["model"],
        **meta,
    )
    desk.commit(s)
    auth = desk.auth
    _run(
        desk,
        CALL,
        s,
        t,
        lambda token, post: market_inputs.generate(
            auth, kind, packet, market_inputs.Dispatch(token, t), limit=limit
        ),
        stage=kind,
        number=n,
        packet=packet,
        marker=marker,
        sources=meta.get("sources", {}),
    )
    desk.notify()


def _ticks(desk, s, t, decision=False):
    if TICK in desk.tasks:
        return
    interval = (
        5
        if s["pending"]
        else (20 if five_sessions.window(t) == "close" else cloud_schedule.QUOTE_INTERVAL)
    )
    if (
        not decision
        and desk.last_tick
        and 0 <= (t - desk.last_tick).total_seconds() < interval
        and five_sessions.window(desk.last_tick) == five_sessions.window(t)
    ):
        return
    if five_sessions.window(t) == "close":
        decision = False
        codes = cloud_policy.missing_close(s)
        if not codes:
            return
    else:
        codes = {INDEX, *s["book"]["holdings"]}
        codes.update(o["code"] for o in s["pending"])
        if decision:
            codes.update(p["code"] for p in s["candidates"])
        codes.update(price_checks.watching(s, t))
    desk.last_tick = t
    _run(
        desk,
        TICK,
        s,
        t,
        lambda token, post: market_inputs.quotes(codes, token, post, decision=decision),
        decision=decision,
    )


def enrich_early(desk, s, t):
    if SERIES in desk.tasks or usage.stop(s) or not s["today"]["callsLeft"]:
        return
    candidates = desk.picks if cloud_policy.scan_incomplete(s["scan"]) else s["candidates"]
    codes = [
        c
        for c in dict.fromkeys([*s["book"]["holdings"], *(p["code"] for p in candidates)])
        if c not in desk.attempted
    ]
    if not codes:
        return
    path = desk.b.core.home / "live.sqlite3"
    disabled = set(desk.degraded)
    desk.attempted.update(codes)
    limit = min(desk.flow_budget, len(codes))
    desk.flow_budget -= limit
    _run(
        desk,
        SERIES,
        s,
        t,
        lambda token, post: market_inputs.prepare(path, codes, t, token, post, disabled, limit),
        codes=codes,
    )


def _research(desk, s, t):
    codes = sorted(
        set(s["book"]["holdings"]) | {p["code"] for p in s["candidates"]} | price_checks.watching(s, t)
    )
    if not codes:
        # A deliberate cash position still needs contemporaneous index marks for comparison.
        _ticks(desk, s, t)
        return
    path = desk.b.core.home / "live.sqlite3"
    if desk.inputs is None:
        _run(
            desk, INPUTS, s, t, lambda token, post: market_inputs.supplement(path, codes, t, token, post)
        )
        return
    enrich_early(desk, s, t)
    _ticks(desk, s, t, decision=not limited(desk, s, t))


def advance(desk, s, t):
    day = s["today"]
    period = five_sessions.window(t)
    if period == "live" and s.get("serviceWait", "") > stamp(t):
        _ticks(desk, s, t)
        return
    if period != "live":
        # The sender checks its own deadline immediately before transmission.
        # Allow an outstanding reply to report usage even at the lunch break.
        for name in (MARKET, INPUTS, SERIES, TICK, MONEY):
            if name in desk.tasks and desk.tasks[name][2] != period:
                desk.cancel_tasks(name)
        if period == "close":
            if not cloud_policy.missing_close(s):
                cloud_engine.roll(s, t, confirmed=True)
                desk.commit(s)
                desk.reset_day()
                desk.notify("云端模拟 · " + s["message"])
            else:
                _ticks(desk, s, t)
            return
    elif s["pending"] or day.get("modelStop") or not day["callsLeft"] or usage.stop(s):
        _ticks(desk, s, t)
        return
    # Establish the daily universe around opening, with a new attempt on an incomplete list.
    if desk.directory.get("day") != day["day"]:
        if (
            cloud_schedule.DIRECTORY_START <= t.time() < five_sessions.CUTOFF
            and LIST not in desk.tasks
            and stamp(t) >= s["retry"]
        ):
            previous = snapshots.stored(desk.db, "directory")
            if previous.get("day") == day["day"] and previous.get("complete"):
                desk.directory = previous
            else:
                _run(desk, LIST, s, t, lambda token, post: market_inputs.collect(previous, token, post))
    if period != "live":
        return
    if (
        s["retry"] > stamp(t)
        or set(desk.tasks) & {LIST, MARKET, CALL, INPUTS}
        or desk.directory.get("day") != day["day"]
    ):
        _ticks(desk, s, t)
        return
    scan = s["scan"]
    if cloud_policy.scan_incomplete(scan) and (
        not desk.parts or cloud_policy.elapsed(t, scan["observed"]) > decision_inputs.BATCH_LIFE
    ):
        cloud_policy.cancel_scan(s, t)
        desk.commit(s)
        desk.notify()
    if cloud_policy.scan_incomplete(scan):
        if day["callsLeft"] < scan["parts"] - scan["index"] + 1:
            scan_shortfall(desk, s, t, scan["parts"])
            desk.notify()
            return
        if not limited(desk, s, t):
            # Even an immediate answer cannot make this batch useful before the break.
            required = (scan["parts"] - scan["index"]) * decision_inputs.gap(s["config"])
            if t + timedelta(seconds=required) >= decision_inputs.session_end(t):
                cloud_policy.cancel_scan(s, t)
                desk.parts = []
                desk.picks = []
                desk.cancel_tasks(SERIES)
                morning = t.hour < 12
                s["retry"] = stamp(
                    t.replace(hour=13 if morning else 15, minute=0, second=0, microsecond=0)
                )
                reason = (
                    "剩余时段不足以按间隔完成初选，午后重新取价"
                    if morning
                    else "剩余时段不足以完成初选，保留持仓估值"
                )
                cloud_engine.event(s, t, "coverage", reason)
                desk.commit(s)
                desk.notify()
                _ticks(desk, s, t)
                return
            request = decision_inputs.scout_message(scan, desk.parts[scan["index"]])
            if request["part"] == scan["parts"] and cloud_policy.room_for_scan(
                s, t, decision_protocol.FREQUENCY[0], before_final=True
            ):
                # This flag only depends on the approved budget and public time.
                # Even the last batch has no information about previous picks or the book.
                request["emptyReview"] = True
            request_decision(desk, s, t, "scout", request, providers=scan["providers"])
        _ticks(desk, s, t)
        return
    # Start a single optional public query just ahead of an expected check.
    # MONEY is never a prerequisite for TICK or CALL, including on a slow feed.
    if (
        s["config"].get("liveFlow")
        and scan
        and scan.get("completed")
        and not s["rescan"]
        and not scan.get("abandoned")
        and MONEY not in desk.tasks
        and (
            cloud_policy.elapsed(t, s["decisionDue"]) >= -cloud_schedule.FLOW_LEAD
            or price_checks.requested(s, t)
        )
    ):
        codes = sorted(set(s["book"]["holdings"]) | {p["code"] for p in s["candidates"]})
        if codes and desk.flows.start(t):
            _run(desk, MONEY, s, t, lambda token, post: intraday_flows.fetch(codes, token))
    if s["decisionDue"] > stamp(t) and not price_checks.requested(s, t):
        _ticks(desk, s, t)
        return
    if not scan or scan.get("abandoned") or s["rescan"]:
        if s["rescan"] and scan and day["callsLeft"] < scan["parts"] + 1 and not scan.get("abandoned"):
            s["rescan"] = False
            cloud_engine.event(s, t, "coverage", "本日余额不足以重新初选，继续跟踪已有观察名单")
            desk.commit(s)
            desk.notify()
        else:
            directory = desk.directory
            batch = s["config"]["batch"]
            _run(
                desk,
                MARKET,
                s,
                t,
                lambda token, post: market_inputs.sweep(directory, batch, token, post),
            )
            _ticks(desk, s, t)
            return
    _research(desk, s, t)
    _ticks(desk, s, t)


def scan_shortfall(desk, s, t, count):
    if count + 1 > s["config"]["requests"]:
        desk.pause(s, t, f"本次需要 {count} 批初选及至少一次决策。高于整日上限，已暂停")
        return
    desk.cancel_tasks(SERIES)
    desk.parts = []
    desk.picks = []
    cloud_policy.cancel_scan(s, t)
    day = s["today"]
    s["rescan"] = False
    day["modelStop"] = (
        f"今日剩余 {day['callsLeft']} 次请求，不足以完成初选及判断。今天只跟踪估值，原授权和次日上限不变"
    )
    cloud_engine.event(s, t, "coverage", day["modelStop"])
    desk.commit(s)
