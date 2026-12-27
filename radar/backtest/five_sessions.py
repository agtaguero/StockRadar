"""Five exchange sessions. Only a new, admissible observation can cause a trade."""

from datetime import datetime, time

from radar.backtest import execution_ledger as ledger47
from radar.backtest import review as review47
from radar.backtest.review import MODELS, POOLS
from radar.base import price_rules, symbols, timing
from radar.base import sessions as trading
from radar.market import demo
from radar.market import execution as execution16
from radar.market import feed_policy as sources17
from radar.market import volume_units as volume50

INDEX = "sh000300"
DEFAULTS = dict(capital=100000, slots=5, hold=3, stop=5, take=10, strategy="blend", pool="sample")
LIMITS = dict(capital=(10000, 10000000), slots=(1, 10), hold=(1, 4), stop=(1, 20), take=(1, 50))
LAST_ENTRY = time(14, 50)
CUTOFF = time(14, 57)
FINAL = time(15, 5)


def schedule(t):
    d = t.date()
    if not trading.is_session(d) or t.time() >= LAST_ENTRY:
        d = trading.next_session(d)
    dates = []
    while len(dates) < 5:
        if not trading.automatic(d) or not trading.automatic(trading.previous_session(d)):
            raise ValueError(f"五日计划涉及未核验日历，请先在数据中心核验 {d.year} 年交易日")
        dates.append(d.isoformat())
        d = trading.next_session(d)
    return dates


def configuration(params, codes):
    if not isinstance(params, dict) or params.keys() - DEFAULTS.keys():
        raise ValueError("请核对模拟参数")
    cfg = {**DEFAULTS, **params}
    for k, (lo, hi) in LIMITS.items():
        if type(cfg[k]) is not int or not lo <= cfg[k] <= hi:
            raise ValueError(f"本金、仓位或风控参数超出范围（{lo}–{hi} 的整数）")
    if cfg["strategy"] not in MODELS or cfg["pool"] not in POOLS:
        raise ValueError("请选择已支持的策略和股票池")
    if (
        not 1 <= len(codes) <= 50
        or len(set(codes)) != len(codes)
        or any(not isinstance(c, str) or not symbols.STOCK.fullmatch(c) for c in codes)
    ):
        raise ValueError("股票池须有 1–50 只不重复的沪深 A 股")
    return dict(**cfg, codes=list(codes), costs=execution16.validate_costs())


def stamp(t):
    return t.isoformat(" ", timespec="seconds")


def new(params, codes, t, *, simulated=False):
    cfg = configuration(params, codes)
    dates = schedule(t)
    return dict(
        config=cfg,
        dates=dates,
        demo=simulated,
        status="running",
        created=stamp(t),
        since=stamp(t),
        clock=stamp(t),
        updated="",
        message="计划已启动",
        latest={},
        coverage={},
        models={},
        daily=[],
        index={},
        weekly=None,
        frozen={},
        events=[dict(time=stamp(t), text="启动模拟")],
        **{k: ledger47.new(cfg["capital"] * 100) for k in ledger47.BOOKS},
    )


def window(t):
    if not trading.automatic(t.date()):
        return ""
    if time(9, 30) <= t.time() < time(11, 30) or time(13) <= t.time() < CUTOFF:
        return "live"
    if t.time() >= time(15):
        return "close"
    return ""


def _check(q, t, simulated, period):
    if not isinstance(q, dict) or not isinstance(q.get("name"), str) or not q["name"].strip():
        return "无有效报价"
    if q.get("source") not in ((demo.SOURCE,) if simulated else sources17.NAMES):
        return "非本轮行情源"
    if q.get("suspended") or q.get("adjusted"):
        return "停牌或特殊报价"
    if not (price_rules.positive(q.get("volume")) and price_rules.positive(q.get("amount"))):
        return "无有效成交"
    if period == "live":
        if not timing.fresh(q, t) or window(datetime.fromisoformat(q["time"])) != period:
            return "时间不符或超过 120 秒"
    # Public providers can re-stamp a closing snapshot after 16:00. It is for
    # valuation only and must still belong to this session and be known at t.
    elif period != "close" or not trading.is_session(t.date()) or not timing.confirmed(q, t):
        return "缺当日确认收盘"
    if q["code"] != INDEX:
        if q.get("exRight"):
            return "除权除息"
        if reason := price_rules.name_warning(q["name"]):
            return reason
    price, prev, op, high, low = (
        price_rules.positive(q.get(k)) for k in ("price", "prev", "open", "high", "low")
    )
    if not (price and prev and op and high and low and low <= min(op, price) <= max(op, price) <= high):
        return "量价异常"
    if q["code"] != INDEX:
        if not simulated and period == "live" and volume50.unit_conflict(q):
            return "成交量与成交额单位冲突"
        close, last = price_rules.price_fen(price), price_rules.price_fen(prev)
        if not close or not last:
            return "报价精度异常"
        upper, lower = price_rules.bounds(last, 20 if q["code"].startswith(("30", "68")) else 10)
        if not price_rules.valid_range(q, close, upper, lower):
            return "超出估算涨跌停范围"
    return ""


def _coverage(state, day):
    return state["coverage"].setdefault(
        day,
        dict(
            attempts=0,
            ticks=0,
            frames=0,
            seen=[],
            first="",
            last="",
            errors=0,
            missing={},
            closes=[],
            exitQuotes=[],
            closeChecks=0,
            latest=0,
            failures="",
            gaps=0,
        ),
    )


def _observe(state, rows, t, period, halted, conflicts):
    day = str(t.date())
    coverage = _coverage(state, day)
    current, missing = {}, {}
    quotes = {q.get("code"): q for q in rows if isinstance(q, dict)}
    for code in (*state["config"]["codes"], INDEX):
        q = quotes.get(code)
        reason = state["frozen"].get(code) or halted.get(code) or _check(q, t, state["demo"], period)
        if reason:
            if reason == "除权除息" and any(code in state[k]["holdings"] for k in ledger47.BOOKS):
                state["frozen"][code] = "持仓遇除权除息，冻结并沿用旧估值"
            missing[code] = reason
            continue
        when = stamp(datetime.fromisoformat(q["time"]))
        if (code, when) in conflicts:
            missing[code] = "同秒报价冲突"
            continue
        old = state["latest"].get(code)
        if old and when <= old["time"]:
            if when < old["time"] or q["price"] != old["price"]:
                missing[code] = "乱序或同秒价格不符"
            continue
        if period == "live" and when < state["since"]:
            missing[code] = "等待启动或恢复后的新报价"
            continue
        if (
            old
            and old["time"][:10] == day
            and q["volume"] < old["volume"]
            and old["source"] == q["source"]
        ):
            missing[code] = "成交量倒退"
            continue
        q = dict(q, time=when)
        state["latest"][code] = q
        if code == INDEX:
            if period == "live" and not state["index"]:
                state["index"] = dict(start=q["price"], since=when)
            if state["index"]:
                state["index"].update(mark=q["price"], asof=when, source=q["source"])
        else:
            current[code] = q
    if period == "live":
        coverage["attempts"] += 1
        coverage["latest"] = len(current)
        if current:
            coverage["ticks"] += len(current)
            coverage["frames"] += 1
            coverage["seen"] = sorted(set(coverage["seen"]).union(current))
            if day == state["dates"][-1] and t.time() >= LAST_ENTRY:
                coverage["exitQuotes"] = sorted(
                    set(coverage["exitQuotes"]).union(
                        code for code, q in current.items() if q["time"][11:16] >= "14:50"
                    )
                )
            coverage["first"] = coverage["first"] or stamp(t)
            if coverage["last"]:
                last = datetime.fromisoformat(coverage["last"])
                gap = (t - last).total_seconds()
                if last.hour < 12 <= t.hour:
                    gap -= 5400
                if gap > 180 and not state["demo"]:
                    coverage["gaps"] += 1
            coverage["last"] = stamp(t)
    else:
        coverage["closeChecks"] += 1
        coverage["closes"] = sorted(set(coverage["closes"]).union(current))
    coverage["missing"] = missing
    return current


def _end_day(state, day):
    _coverage(state, day)
    state["daily"].append(review47.daily(state, day))
    if day == state["dates"][-1]:
        state.update(status="finished", message="五日模拟已结束，周报已生成")
        state["weekly"] = review47.weekly(state)
    else:
        state["message"] = f"{day} 日报已生成"


def roll(state, t, *, defer_today=False):
    """Settle expired days from last observed marks, never with future prices or invented orders."""
    if state["status"] not in ("running", "paused") or stamp(t) < state["clock"]:
        return False
    day = str(t.date())
    count = len(state["daily"])
    for due in state["dates"][count:]:
        if due > day or (due == day and (defer_today or t.time() < FINAL)):
            break
        _end_day(state, due)
    if len(state["daily"]) != count:
        state["clock"] = stamp(t)
        return True
    return False


def control(state, op, t):
    if stamp(t) < state["clock"]:
        raise ValueError("本机时间倒退，请先校准时钟")
    if state["status"] not in ("running", "paused"):
        raise ValueError("此轮已归档")
    if roll(state, t) and state["status"] == "finished":
        return
    if op == "pause" and state["status"] == "running":
        state.update(status="paused", message="已暂停 · 交易日期照常推进，恢复后不补单")
    elif op == "resume" and state["status"] == "paused":
        state.update(status="running", since=stamp(t), message="已恢复，等待新报价")
    elif op == "end":
        state.update(status="ended", message="提前结束，按最后可用估值归档，未模拟平仓")
        state["weekly"] = review47.weekly(state)
    else:
        raise ValueError("状态已变化，请刷新后重试")
    state["clock"] = stamp(t)
    state["events"].append(dict(time=stamp(t), text=state["message"]))


def observe(state, t, rows, *, halted=None, blacklist=(), conflicts=(), error=""):
    if state["status"] != "running" or stamp(t) < state["clock"]:
        return False
    day, period = str(t.date()), window(t)
    rolled = roll(state, t, defer_today=period == "close")
    if not period or day not in state["dates"][len(state["daily"]) :]:
        return rolled
    number = state["dates"].index(day) + 1
    state["updated"] = state["clock"] = stamp(t)
    current = _observe(state, rows, t, period, halted or {}, conflicts)
    cov = state["coverage"][day]
    cov["failures"] = error
    if error:
        cov["errors"] += 1
    if period == "close":
        held = set()
        for key in ledger47.BOOKS:
            ledger47.mark(state[key], current)
            ledger47.measure(state[key], state["config"]["capital"] * 100)
            held.update(state[key]["holdings"])
        idx = state["index"]
        if t.time() >= FINAL or (
            held.issubset(cov["closes"]) and (not idx or idx["asof"] >= day + " 15:00:00")
        ):
            _end_day(state, day)
        else:
            state["message"] = "等待确认收盘 · 15:05 起按最后可用价格注明估值缺口"
        return True
    model = state["models"].get(day)
    if model and (model["day"] != day or model["cutoff"] != str(trading.previous_session(t.date()))):
        model = None
    ready = model and len(model["signals"]) * 2 >= len(state["config"]["codes"])
    enough = len(current) * 2 >= len(state["config"]["codes"])
    late = t.time() >= LAST_ENTRY
    ledger47.transact(
        state, current, number, model, blacklist, buy=not late and enough, liquidate=number == 5 and late
    )
    state["message"] = (
        "行情请求异常，等待重试"
        if error and not current
        else "本次没有新报价，不成交"
        if not current
        else "收盘前尝试平仓"
        if number == 5 and late
        else "仅检查卖出与估值"
        if number == 5 or late
        else "本次新报价覆盖不足一半，暂停开仓"
        if not enough
        else "有效日线不足一半，暂停开仓"
        if model and not ready
        else "等待训练，仍检查持仓风险"
        if not ready
        else f"本轮已检查 {len(current)} 只 · 仅考虑得分高于 50 的股票"
    )
    return True
