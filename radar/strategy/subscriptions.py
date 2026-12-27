"""多策略订阅。只消费主线程已加载的报价和日线，不请求网络或回放存量信号。"""

import json
from collections import defaultdict

from radar.base import price_rules, symbols, timing
from radar.base import sessions as trading
from radar.base.timing import now
from radar.market import demo
from radar.market import feed_policy as sources17
from radar.market.store import _dump, _time
from radar.strategy import multi_strategy as multi15
from radar.strategy import session_factors as factors15
from radar.strategy import signal_lifecycle as lifecycle

_MATCH = "条件满足"
_RISK = "风险升高"
_STATES = (_MATCH, _RISK, "持续观察", "等待确认")
_BENCHMARK = "sh000300"


def setup(db):
    """与原 alerts、lifecycle_evidence 使用同一连接。旧订阅保持原样。"""
    db.execute(
        """CREATE TABLE IF NOT EXISTS watch18_subscriptions (
            code TEXT NOT NULL, strategy TEXT NOT NULL,
            enabled INTEGER NOT NULL, close_only INTEGER NOT NULL,
            state TEXT NOT NULL DEFAULT '等待数据', last_seen TEXT NOT NULL DEFAULT '',
            last_final INTEGER NOT NULL DEFAULT 0, last_status TEXT NOT NULL DEFAULT '',
            stop REAL, confirmed_at TEXT, basis TEXT,
            PRIMARY KEY(code,strategy))"""
    )


def _blocked(db):
    return {row[0] for row in db.execute("SELECT code FROM watch WHERE group_name='黑名单'")}


def listing(core):
    return core.db.read(_listing)


def _listing(db):
    blocked = _blocked(db)
    result = []
    for code, strategy, enabled, close, state, stamp, stop in db.execute(
        """SELECT code,strategy,enabled,close_only,state,last_seen,stop
           FROM watch18_subscriptions ORDER BY rowid"""
    ):
        if not enabled:
            state = "已暂停"
        elif code in blocked:
            state = "黑名单暂停"
        result.append(
            dict(
                code=code,
                strategy=strategy,
                enabled=bool(enabled),
                closeOnly=bool(close),
                state=state,
                last=stamp,
                stop=stop,
            )
        )
    return result


def save(core, x):
    """同一股票可独立订阅多个策略。重复保存相同选项保留原失效参考与时间。"""
    if not isinstance(x, dict):
        raise ValueError("订阅参数无效")
    code, strategy = x.get("code"), x.get("strategy")
    if not isinstance(code, str) or not symbols.STOCK.fullmatch(code):
        raise ValueError("请选择沪深 A 股")
    if strategy not in multi15.STRATEGIES:
        raise ValueError("请选择有效的多策略名称")
    if any(type(x[k]) is not bool for k in ("enabled", "closeOnly", "remove") if k in x):
        raise ValueError("订阅开关无效")
    if x.get("remove"):
        with core.db.writing() as db:
            db.execute("DELETE FROM watch18_subscriptions WHERE code=? AND strategy=?", (code, strategy))
        return listing(core)
    old = core.db.one(
        "SELECT close_only FROM watch18_subscriptions WHERE code=? AND strategy=?", (code, strategy)
    )
    enabled = x.get("enabled", True)
    close = x.get("closeOnly", bool(old and old[0]))
    if enabled or not old:
        if code not in core.q:
            raise ValueError("请先加载个股行情")
        if code in core.db.read(_blocked):
            raise ValueError("黑名单股票暂停订阅")
    with core.db.writing() as db:
        changed = db.execute(
            """INSERT INTO watch18_subscriptions(code,strategy,enabled,close_only) VALUES(?,?,?,?)
               ON CONFLICT(code,strategy) DO UPDATE SET enabled=excluded.enabled,
                 close_only=excluded.close_only,state='等待数据',last_status='',
                 stop=NULL,confirmed_at=NULL,basis=NULL
               WHERE enabled<>excluded.enabled OR close_only<>excluded.close_only""",
            (code, strategy, enabled, close),
        ).rowcount
        if changed and enabled:
            # 只尝试为刚修改的订阅建基线，不推进该股票的其他策略。
            _observe(db, core, {code}, strategy)
    return listing(core)


def _qualified(q, clock, mode):
    """返回是否收盘。None 表示不可用于推进状态。"""
    ts = _time(q)
    low, high, opening = (q.get(key) for key in ("low", "high", "open"))
    if (
        not ts
        or q.get("suspended")
        or q.get("quality") in (timing.STALE, timing.UNDATED)
        or not price_rules.positive(q.get("volume"))
        or not price_rules.price_fen(q.get("price"))
        or not price_rules.price_fen(q.get("prev"))
        or not all(price_rules.positive(x) for x in (low, high, opening))
        or not (low <= q["price"] <= high and low <= opening <= high)
    ):
        return None
    if mode == "demo":
        return True if q.get("source") == demo.SOURCE and q["time"] == demo.AS_OF else None
    if (
        mode != "live"
        or q.get("source") not in sources17.NAMES
        or ts > clock
        or ts.date() != clock.date()
        or not trading.verified(ts.date())
        or not trading.is_session(ts.date())
    ):
        return None
    if timing.confirmed(q, clock):
        return True
    if (
        timing.phase(clock) != timing.LIVE
        or not timing.fresh(q, clock)
        or (clock.hour, clock.minute) == (11, 30)
    ):
        return None
    return False


def _contexts(core, clock, blocked, history, final):
    """评估只限订阅股票。同行和指数仅用于同日板块、市场及相对强度因子。"""
    sample, benchmark = [], None
    for code, q in core.q.items():
        if code in blocked or q.get("code") != code or _qualified(q, clock, core.mode) is not final:
            continue
        if code == _BENCHMARK:
            benchmark = q
        elif symbols.STOCK.fullmatch(code):
            sample.append(q)

    def bars(code):
        if code in history:
            return history[code]
        # 市场情绪只需要判断昨日是否涨停，读取至多两根前序日线。
        return core.db.bars(code, limit=21 if code == _BENCHMARK else 3)

    day = sample[0]["time"][:10] if sample else ""
    return factors15.contexts(
        sample,
        bars,
        benchmark=benchmark,
        auctions=core.db.read(factors15.load_auctions, day) if day else {},
        market=core.market_info,
    )


def _alert(db, q, signal, final, event, reason, stop, confirmed):
    """快照复用提醒中心的依据格式，保留多策略名称、门槛和首次锁定时点。"""
    code, stamp = q["code"], q["time"]
    name = q.get("name") or code
    message = f"{name} · {signal['strategy']} {reason}，现价 {q['price']:.2f} 元"
    # 旧提醒详情只接受数值分项，原始评分中的缺失维度在快照中单独标出。
    parts = signal["parts"]
    snapshot = dict(signal, parts={k: v for k, v in parts.items() if v is not None})
    evidence = dict(
        signal=snapshot,
        missingParts=[k for k, v in parts.items() if v is None],
        price=q["price"],
        volume=q["volume"],
        source=q["source"],
        style=signal["style"],
        strategy=signal["strategy"],
        final=final,
        stop=stop,
        event=event,
        reason=reason,
        confirmedAt=confirmed,
    )
    return lifecycle.record_alert(db, code, stamp, message, evidence)


def _advance(db, row, q, signal, final, live):
    stamp, old = q["time"], row["last_status"]
    stop, confirmed, basis = row["stop"], row["confirmed_at"], row["basis"]
    status = signal["status"] if signal.get("available") else None
    state, reason = status, ""
    if stop is not None and q["price"] < stop:
        state = "原条件失效"
        reason = f"原条件失效，跌破首次锁定的失效参考 {stop:.2f} 元"
        if not status:
            # 当前板块或指数缺失时，锁定价格仍有效，使用锁定时的评分并标明时间。
            signal = json.loads(basis)
            reason += f"（评分取自 {confirmed}）"
    elif status not in _STATES:
        return None
    elif status == _RISK and old and old != status:
        reason = f"{old} → {_RISK}"
    elif status == _MATCH and old != status and stop is None:
        stop = price_rules.positive(signal.get("stop"))
        if not stop or stop >= q["price"]:
            return None
        confirmed, basis = stamp, _dump(signal)
        if old:
            reason = f"{old} → {_MATCH}"

    result = None
    if reason and live:
        result = _alert(db, q, signal, final, state, reason, stop, confirmed)
    if state in ("原条件失效", _RISK):
        stop = confirmed = basis = None
    db.execute(
        """UPDATE watch18_subscriptions SET state=?,last_status=?,last_seen=?,last_final=?,
           stop=?,confirmed_at=?,basis=? WHERE code=? AND strategy=?""",
        (state, status or state, stamp, final, stop, confirmed, basis, row["code"], row["strategy"]),
    )
    return result


def _observe(db, core, wanted, baseline=""):
    clock = now()
    blocked = _blocked(db)
    pending = defaultdict(list)
    for row in db.execute("SELECT * FROM watch18_subscriptions WHERE enabled=1"):
        code = row["code"]
        if code not in wanted or code in blocked or (baseline and row["strategy"] != baseline):
            continue
        q = core.q.get(code)
        if not q or q.get("code") != code:
            continue
        final = _qualified(q, clock, core.mode)
        if final is None or (row["close_only"] and not final):
            continue
        stamp = q["time"]
        if stamp < row["last_seen"] or (
            row["last_status"]
            and (
                stamp == row["last_seen"] or (row["last_final"] and stamp[:10] == row["last_seen"][:10])
            )
        ):
            continue
        pending[code].append(row)
    if not pending:
        return []
    # 同一时点只可能处于一个交易时段，盘中与收盘不会互相代入。
    final = core.mode == "demo" or timing.phase(clock) == timing.CLOSED
    history = {}
    for code in pending:
        q = core.q[code]
        bars = core.db.bars(code, limit=60)
        if final and (
            not bars
            or bars[-1]["date"] != q["time"][:10]
            or not bars[-1].get("finalized", True)
            or bars[-1]["close"] != q["price"]
        ):
            continue
        history[code] = bars
    if not history:
        return []
    ctx = _contexts(core, clock, blocked, history, final)
    alerts = []
    for code, bars in history.items():
        q = core.q[code]
        signals = {
            s["strategy"]: s for s in multi15.evaluate(q, bars, ctx.get(code, {}), core.weights15)
        }
        for row in pending[code]:
            signal = signals.get(row["strategy"])
            if not signal:
                continue
            event = _advance(db, row, q, signal, final, core.mode == "live" and not baseline)
            if event:
                alerts.append(event)
    return alerts


def observe(core, codes):
    """每股每个报价时点至多评分一次，状态推进与提醒及依据在同一事务中提交。"""
    wanted = {codes} if isinstance(codes, str) else set(codes)
    if not wanted:
        return []
    with core.db.writing() as db:
        return _observe(db, core, wanted)
