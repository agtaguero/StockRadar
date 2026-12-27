"""逐日盲盘。只在开局时读取日线，界面永远只收到已经走过的部分。"""

import json
from datetime import date
from random import SystemRandom

from radar.backtest import daily_account as paper16
from radar.base import price_rules, symbols, timing
from radar.base import sessions as trading
from radar.base.transactions import atomic
from radar.market import demo
from radar.market import execution as execution16
from radar.portfolio import basket as basket50
from radar.portfolio import practice_origin
from radar.portfolio import risk as risk19
from radar.portfolio import settlement_review as lessons50

_WARMUP = 60
_PAGE = 30
_PRICES = ("open", "high", "low", "close", "volume")
_FIELDS = {
    "replayHome": {"before"},
    "replayStart": {"origin", "size", "codes", "code", "watch", "start", "end", "days", "cash", "fixed"},
    "replayBranch50": {"id", "day"},
    "replayGet": {"id"},
    "replayOrders50": {"id", "step", "orders", "reason"},
    "replayStep": {"id", "step", "action", "qty", "reason"},
    "replayFinish": {"id", "step"},
}
OPERATIONS = set(_FIELDS)


class NoWindow(ValueError):
    """A user-facing, anonymous explanation that is safe to show before settling a run."""


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS replay23_runs (
        id INTEGER PRIMARY KEY, mode TEXT NOT NULL, overview TEXT NOT NULL,
        snapshot TEXT NOT NULL, decisions TEXT NOT NULL
    )""")


def _integer(value, low, high, title):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{title}须为 {low} 至 {high} 的整数")
    return value


def _date(value):
    try:
        d = date.fromisoformat(value)
        if 1990 <= d.year < 9999 and d.isoformat() == value:
            return value
    except (ValueError, TypeError):
        pass
    raise ValueError("训练区间请填写 YYYY-MM-DD 格式的有效日期")


def _cutoff(core, clock):
    if core.mode == "demo":
        return demo.AS_OF[:10]
    today = clock.date()
    if clock.hour < 15 or not trading.is_session(today):
        today = trading.previous_session(today)
    return today.isoformat()


def _universe(core, cutoff, code="", watch=False):
    """利用日线主键跳到下一代码和首末日，避免扫描或反序列化所有股票的多年行情。"""
    db = core.db.connection
    groups = dict(db.execute("SELECT code,group_name FROM watch"))
    rows = (
        db.execute(
            """WITH RECURSIVE symbols(code) AS (
            SELECT MIN(code) FROM bars
            UNION ALL SELECT (SELECT MIN(code) FROM bars WHERE code>symbols.code)
            FROM symbols WHERE code IS NOT NULL)
        SELECT code,
            (SELECT date FROM bars WHERE code=symbols.code AND finalized=1 AND date<=?
                ORDER BY date LIMIT 1),
            (SELECT date FROM bars WHERE code=symbols.code AND finalized=1 AND date<=?
                ORDER BY date DESC LIMIT 1)
        FROM symbols WHERE code IS NOT NULL""",
            (cutoff, cutoff),
        )
        if not code
        else [(code, "", cutoff)]
    )
    for symbol, first, last in rows:
        if not isinstance(symbol, str) or not symbols.STOCK.fullmatch(symbol) or not last:
            continue
        if groups.get(symbol) == "黑名单" or (watch and symbol not in groups):
            continue
        name = core.q.get(symbol, {}).get("name") or symbol
        if (
            not isinstance(name, str)
            or not name.isprintable()
            or len(name) > 32
            or price_rules.name_warning(name)
        ):
            continue
        yield dict(code=symbol, name=name), symbol in groups, first, last


def _home(core, x, cutoff):
    before = x.get("before")
    if before is not None:
        _integer(before, 1, 2**53 - 1, "训练编号")
    runs = [
        dict(json.loads(raw), id=key)
        for key, raw in core.db.connection.execute(
            """SELECT id,overview FROM replay23_runs WHERE mode=? AND id<?
               ORDER BY id DESC LIMIT ?""",
            (core.mode, before or 2**53, _PAGE + 1),
        )
    ]
    stocks, watch, first, last = [], [], "", ""
    for stock, watched, low, high in _universe(core, cutoff):
        stocks.append(stock)
        if watched:
            watch.append(stock)
        first, last = min(first or low, low), max(last, high)
    return dict(
        mode=core.mode,
        demo=core.mode == "demo",
        history=runs[:_PAGE],
        hasMore=len(runs) > _PAGE,
        stocks=stocks,
        watch=watch,
        first=first,
        last=last,
        warmup=_WARMUP,
        costs=execution16.validate_costs(),
    )


def _sample(db, code, earliest, end, days, rng, following, *, grouped=False):
    size = _WARMUP + days
    bounds = (code, earliest, end)
    if (
        db.execute(
            """SELECT date FROM bars WHERE code=? AND date BETWEEN ? AND ? AND finalized=1
            LIMIT 1 OFFSET ?""",
            (*bounds, size - 1),
        ).fetchone()
        is None
    ):
        return None
    # 全市场历史可能在同一天断档，先只读覆盖索引，跳过没有连续窗口的股票。
    dates = db.execute(
        """SELECT date FROM bars WHERE code=? AND date BETWEEN ? AND ?
           AND finalized=1 ORDER BY date""",
        bounds,
    )
    expected, count = None, 0
    for (day,) in dates:
        if day not in following:
            following[day] = paper16._next(day) if paper16._valid_session(day) else None
        count = count + 1 if day == expected else 1
        expected = following[day]
        if count >= size and expected:
            break
    else:
        return None

    rows = db.execute(
        """SELECT code,date,close,data FROM bars WHERE code=? AND date BETWEEN ? AND ?
           AND finalized=1 ORDER BY date""",
        bounds,
    )
    return _window(code, (paper16._usable(r) for r in rows), days, rng, grouped=grouped)


def _window(code, checked, days, rng, *, grouped=False):
    """Both local practice and an explicitly downloaded exercise use the same selection rules."""
    size = _WARMUP + days
    bars, ends = [], []
    previous = None
    count = 0
    for bar in checked:
        if (
            not bar
            or bar.get("exRight")
            or not isinstance(bar.get("name", ""), str)
            or (bar.get("name") and price_rules.name_warning(bar["name"]))
        ):
            previous = None
            continue
        day = bar["date"]
        if previous is None or paper16._next(previous["date"]) != day:
            count = 0
        else:
            prev = price_rules.price_fen(previous["close"])
            upper, lower = price_rules.bounds(prev, 20 if code.startswith(("30", "68")) else 10)
            if (
                price_rules.price_fen(bar.get("prev", previous["close"])) != prev
                or lower <= 0
                or price_rules.price_fen(bar["low"]) < lower
                or price_rules.price_fen(bar["high"]) > upper
            ):
                count = 0
        previous = bar
        count += 1
        bars.append({k: bar[k] for k in (*_PRICES, "date")})
        if count >= size:
            ends.append(len(bars))
    if grouped:
        return bars, ends
    if ends:
        i = rng.choice(ends)
        return bars[i - size : i]


def parameters(x, cutoff):
    code, watch = x.get("code", ""), x.get("watch", False)
    if code != "":
        execution16.minimum(code)
    if type(watch) is not bool:
        raise ValueError("自选范围参数无效")
    size = _integer(x.get("size", 1), 1, basket50.LIMIT, "股票数量")
    codes = x.get("codes", [])
    if (
        not isinstance(codes, list)
        or (codes and (len(codes) != size or size == 1 or watch))
        or (size > 1 and code)
    ):
        raise ValueError("请按所选组合数量提供代码，或选择随机及自选范围")
    for symbol in codes:
        execution16.minimum(symbol)
    if len(set(codes)) != len(codes):
        raise ValueError("组合中的股票代码不能重复")
    days = _integer(x.get("days", 20), 5, 120, "训练天数")
    initial = risk19.cents(x.get("cash", 100000), "初始资金", 100000000)
    if initial < 100000:
        raise ValueError("初始资金至少 1000 元")
    start, end = x.get("start", ""), x.get("end", "")
    fixed = x.get("fixed", False)
    if type(fixed) is not bool or fixed and not start:
        raise ValueError("请选择首个执行交易日")
    start = "1990-01-01" if start == "" else _date(start)
    end = cutoff if end == "" else min(_date(end), cutoff)
    if start > end:
        raise ValueError("起日不能晚于止日或最近收盘日")
    # 开始日是最早执行日。即使它是休市日，向前数 60 个交易日也正好覆盖预热。
    earliest = date.fromisoformat(start)
    if fixed:
        if not trading.is_session(earliest):
            raise ValueError("首个执行日须是交易日")
        last = earliest
        for _ in range(days - 1):
            last = trading.next_session(last)
        if last.isoformat() > end:
            raise ValueError("所选首日之后的已收盘交易日不足，请前移首日或缩短天数")
        end = last.isoformat()
    for _ in range(_WARMUP):
        earliest = trading.previous_session(earliest)
    return dict(
        code=code,
        watch=watch,
        size=size,
        codes=list(codes),
        initial=initial,
        days=days,
        first=earliest.isoformat(),
        end=end,
        fixed=fixed,
        ranged=bool(x.get("start")),
    )


def local(core, config, token=None):
    days, end = config["days"], config["end"]
    following = {}
    rng = SystemRandom()
    pool = [s for s, _, _, _ in _universe(core, end, config["code"], config["watch"])]
    need = config["size"]
    if config["codes"]:
        wanted = set(config["codes"])
        pool = [s for s in pool if s["code"] in wanted]
    rng.shuffle(pool)
    group = basket50.Common(need, _WARMUP + days, rng) if need > 1 else None
    sampled = 0
    db = core.db.connection
    for stock in pool:
        if token is not None and token.is_set():
            raise InterruptedError("训练准备已停止")
        bars = _sample(
            db, stock["code"], config["first"], end, days, rng, following, grouped=bool(group)
        )
        if group:
            if bars and bars[1]:
                if frozen := group.add(stock, bars):
                    return frozen
                sampled += 1
                if sampled >= basket50.LOCAL:
                    raise NoWindow("试过的 30 只有效股票缺少共同历史，请指定代码或缩短区间")
            continue
        if bars:
            break
    else:
        if group:
            raise NoWindow(
                f"未找到 {need} 只符合范围且有相同的 {_WARMUP + days} 个连续交易日的股票，请更换区间、减小组合或补充日线"
            )
        raise NoWindow(
            f"未找到连续、有效的已收盘日线。需要此前 {_WARMUP} 根及区间内 {days} 根，"
            "请扩大区间、缩短天数、调整股票范围或补齐本地日线。"
        )
    return dict(stock, bars=bars, costs=execution16.validate_costs())


def plan(db, x, cutoff):
    config = parameters(x, cutoff)
    if "origin" in x:
        if not config["fixed"] or config["watch"]:
            raise ValueError("练习原有推荐时请固定首日和股票")
        practice_origin.validate(db, x["origin"], config["codes"] or [config["code"]], x["start"], config["end"])
        config["origin"] = dict(x["origin"])
    return config


def open_exercise(core, config, snap, stamp):
    if "origin" in config:
        practice_origin.attach(core, config["origin"], snap, config["days"], _WARMUP)
    return _create(core, snap, config["days"], config["initial"], stamp)


def _start(core, x, cutoff, stamp):
    config = plan(core.db.connection, x, cutoff)
    snap = local(core, config)
    return open_exercise(core, config, snap, stamp)


def _create(core, snap, days, initial, stamp, prefix=()):
    info = dict(
        mode=core.mode,
        demo=core.mode == "demo",
        step=0,
        days=days,
        finished=False,
        created=stamp,
        updated=stamp,
        code="",
        name="",
        start="",
        end="",
        initial=initial / 100,
        cash=initial / 100,
        equity=initial / 100,
        shares=0,
        pnl=0,
        fees=0,
        slippage=0,
        returnPct=0,
        benchmarkPct=0,
        excessPct=0,
    )
    if "basket" in snap:
        info.pop("shares")
        info.update(basket50.opening(len(snap["basket"])))
    if "reference" in snap:
        info.update(original=snap["reference"]["id"], restart=snap["reference"]["day"])
    if "download" in snap:
        info["online"] = True
    decisions = list(prefix)
    if prefix and "basket" in snap:
        basket50.restore(info, prefix[-1])
    elif prefix:
        latest = prefix[-1]
        info.update(
            {k: latest[k] for k in ("step", "cash", "shares", "equity", "returnPct", "benchmarkPct")}
        )
        info.update(
            pnl=(round(latest["equity"] * 100) - initial) / 100,
            excessPct=round(latest["returnPct"] - latest["benchmarkPct"], 6),
        )
        for k in ("fees", "slippage"):
            info[k] = (
                sum(round(d["fill"][k] * 100) for d in prefix if d["fill"] and d["fill"]["ok"]) / 100
            )
    key = core.db.connection.execute(
        "INSERT INTO replay23_runs(mode, overview, snapshot, decisions) VALUES(?,?,?,?)",
        (core.mode, paper16._dump(info), paper16._dump(snap), paper16._dump(decisions)),
    ).lastrowid
    return _view(key, info, snap, decisions)


def _branch(core, key, info, snap, decisions, day, stamp):
    if not info["finished"] or not decisions or len(decisions) != info["step"]:
        raise ValueError("请先结算原训练，再从已走过的某天重练")
    day = _integer(day, 1, info["step"], "重练起点")
    # Keep only prices the player has already seen, even for an early settlement.
    # Overwrite the previous reference so repeated practice never builds a chain of snapshots.
    frozen = (
        basket50.branch(key, snap, decisions, day, _WARMUP)
        if "basket" in snap
        else dict(
            snap,
            bars=snap["bars"][: _WARMUP + info["step"]],
            reference=dict(
                id=key, day=day, path=[{k: d[k] for k in ("action", "qty", "equity")} for d in decisions]
            ),
        )
    )
    return _create(core, frozen, info["step"], round(info["initial"] * 100), stamp, decisions[: day - 1])


def _reason(x):
    reason = x.get("reason", "")
    if (
        not isinstance(reason, str)
        or len(reason) > 500
        or any(not c.isprintable() and c not in "\r\n\t　" for c in reason)
    ):
        raise ValueError("决策理由请填写有效文本，最多 500 字")
    return reason.strip()


def _step(x, info, snap, decisions):
    action, qty, reason = x.get("action"), x.get("qty", 0), _reason(x)
    if action not in ("buy", "sell", "hold"):
        raise ValueError("请选择买入、卖出或观望")
    if action == "hold":
        if type(qty) is not int or qty != 0:
            raise ValueError("观望无需填写股数")
    else:
        _integer(qty, 1, 10**9, "委托股数")
    bars, i = snap["bars"], _WARMUP + info["step"]
    bar, previous = bars[i], bars[i - 1]
    cash, shares = round(info["cash"] * 100), info["shares"]
    fill = None
    if action != "hold":
        # 每次决策只执行一笔。上一执行日买入的股票到本次开盘已过 T+1。
        fill = execution16.match(
            snap["code"],
            action,
            bar["date"],
            bar,
            previous,
            costs=snap["costs"],
            name=snap["name"],
            qty=qty,
            budget=cash / 100,
            available=shares,
        )
        if fill["ok"]:
            cash += round(fill["cashFlow"] * 100)
            shares += qty if action == "buy" else -qty
            for key in ("fees", "slippage"):
                info[key] = (round(info[key] * 100) + round(fill[key] * 100)) / 100
    initial = round(info["initial"] * 100)
    equity = cash + shares * price_rules.price_fen(bar["close"])
    gain = round((equity - initial) * 100 / initial, 6)
    benchmark = round((bar["close"] / bars[_WARMUP]["open"] - 1) * 100, 6)
    point = dict(
        step=info["step"] + 1,
        cash=cash / 100,
        shares=shares,
        equity=equity / 100,
        returnPct=gain,
        benchmarkPct=benchmark,
    )
    info.update(point, pnl=(equity - initial) / 100, excessPct=round(gain - benchmark, 6))
    decisions.append(
        dict(
            point,
            action=action,
            qty=qty,
            reason=reason,
            fill=fill,
            open=bar["open"],
            close=bar["close"],
        )
    )


def _view(key, info, snap, decisions):
    # 不向前端传递原始日线对象、未执行日、抽样参数或可定位日期的元数据。
    def revealed(asset):
        return [
            dict({k: b[k] for k in _PRICES}, day=i, date=b["date"] if info["finished"] else "")
            for i, b in enumerate(asset["bars"][: _WARMUP + len(decisions)], 1 - _WARMUP)
        ]

    curve = [dict(step=0, equity=info["initial"], returnPct=0, benchmarkPct=0)]
    curve.extend({k: d[k] for k in curve[0]} for d in decisions)
    result = dict(info, id=key, curve=curve, decisions=decisions, costs=snap["costs"])
    if "basket" in snap:
        result["assets"] = [
            dict(
                bars=revealed(a),
                code=a["code"] if info["finished"] else "",
                name=a["name"] if info["finished"] else "",
            )
            for a in snap["basket"]
        ]
    else:
        result["bars"] = revealed(snap)
    if info["finished"]:
        if "download" in snap:
            result["download"] = snap["download"]
        if "origin" in snap:
            result["origin"] = snap["origin"]
        if "basket" in snap:
            result["lesson"] = basket50.review(info, snap, decisions, _WARMUP)
            return result
        observed = snap["bars"][_WARMUP - 1 : _WARMUP + len(decisions)]
        result["lesson"] = lessons50.review(snap, info, decisions, observed)
    return result


def request(core, op, x):
    if not isinstance(op, str) or op not in OPERATIONS or not isinstance(x, dict):
        raise ValueError("未知盲盘操作或参数无效")
    if x.keys() - _FIELDS[op] - {"mode"}:
        raise ValueError("训练请求字段无效")
    if x.get("mode", core.mode) != core.mode:
        raise ValueError("行情模式已切换，请重新打开盲盘训练")
    db, clock = core.db.connection, timing.now()
    stamp = clock.isoformat(" ", timespec="seconds")
    with atomic(db):
        if op == "replayHome":
            return _home(core, x, _cutoff(core, clock))
        if op == "replayStart":
            return _start(core, x, _cutoff(core, clock), stamp)
        key = _integer(x.get("id"), 1, 2**53 - 1, "训练编号")
        row = db.execute(
            "SELECT overview,snapshot,decisions FROM replay23_runs WHERE mode=? AND id=?",
            (core.mode, key),
        ).fetchone()
        if not row:
            raise ValueError("当前行情库中没有这局训练")
        info, snap, decisions = map(json.loads, row)
        if op == "replayBranch50":
            return _branch(core, key, info, snap, decisions, x.get("day"), stamp)
        if op != "replayGet":
            if info["finished"]:
                raise ValueError("此局训练已结束，仅供复盘")
            if _integer(x.get("step"), 0, 120, "当前进度") != info["step"]:
                raise ValueError("训练进度已更新，请重新读取后再决策")
            if op in ("replayStep", "replayOrders50"):
                if (op == "replayOrders50") != ("basket" in snap):
                    raise ValueError("委托类型与当前训练不符，请重新读取")
                if op == "replayOrders50":
                    basket50.step(x.get("orders"), _reason(x), info, snap, decisions, _WARMUP)
                else:
                    _step(x, info, snap, decisions)
            elif not decisions or len(decisions) < info.get("restart", 1):
                raise ValueError("至少完成一个交易日后才能提前结束")
            info["updated"] = stamp
            if op == "replayFinish" or info["step"] == info["days"]:
                asset = snap["basket"][0] if "basket" in snap else snap
                info.update(
                    finished=True,
                    code=snap.get("code", ""),
                    name=f"组合 · {info['size']} 只" if "basket" in snap else snap["name"],
                    start=asset["bars"][_WARMUP]["date"],
                    end=asset["bars"][_WARMUP + info["step"] - 1]["date"],
                )
            db.execute(
                "UPDATE replay23_runs SET overview=?, decisions=? WHERE id=?",
                (paper16._dump(info), paper16._dump(decisions), key),
            )
        return _view(key, info, snap, decisions)
