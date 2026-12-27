"""Point-in-time adjustment of live references and per-share comparison baskets."""

from decimal import Decimal

from radar.base import price_rules
from radar.market import corporate_actions
from radar.market.corporate_actions import ratio, reference

_DELETE_DAY = "DELETE FROM peak_days42 WHERE owner=?"


def reset_position_peak(db, code, cost, qty):
    """在单笔持仓写入前核对旧仓。成本和数量均不变时保留已观察到的峰值及日期。"""
    # 与持仓共用事务。备份验证会拒绝包含触发器的资料库。
    db.execute(
        """DELETE FROM peaks19 WHERE code=? AND NOT EXISTS(
            SELECT 1 FROM positions WHERE code=? AND cost=? AND qty=? AND qty>0)""",
        (code, code, cost, qty),
    )
    if not db.execute("SELECT 1 FROM peaks19 WHERE code=?", (code,)).fetchone():
        db.execute(_DELETE_DAY, ("position:" + code,))


def clear_position_peaks(db, codes: list[str]):
    """批量新建持仓时清除这些代码残留的峰值和日期。"""
    db.executemany("DELETE FROM peaks19 WHERE code=?", ((c,) for c in codes))
    db.executemany(_DELETE_DAY, (("position:" + c,) for c in codes))


def save_position_peak(db, code, price_fen):
    db.execute("INSERT OR REPLACE INTO peaks19 VALUES(?,?)", (code, price_fen))


def reset_rule_day(db, rule_id, initial_time=None):
    """删除或更换规则类型时清理旧日期。新回撤规则可以从已核实的报价起算。"""
    key = "rule:" + str(rule_id)
    db.execute(_DELETE_DAY, (key,))
    if initial_time:
        db.execute("INSERT OR IGNORE INTO peak_days42 VALUES(?,?)", (key, initial_time[:10]))


def seed_rule_day(db, code, initial_time):
    """按代码保存回撤规则时，只为尚未观察过行情的规则补初始日期。"""
    db.execute(
        """INSERT OR IGNORE INTO peak_days42 SELECT 'rule:'||id,? FROM rules
           WHERE code=? AND kind='drawdown' AND last_seen IS NULL""",
        (initial_time[:10], code),
    )


def known(db, code, after, through, clock):
    """Only actions known by that opening auction. A late version cannot erase an earlier one."""
    if (
        through <= after
        or not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='rights33'"
        ).fetchone()
    ):
        return {}, set()

    if not db.execute(
        "SELECT 1 FROM rights33 WHERE code=? AND ex>? AND ex<=? LIMIT 1", (code, after, through)
    ).fetchone():
        return {}, set()
    selected, skipped = corporate_actions.schedule(db, "live", {code}, after, through, clock, "known")
    actions = {d: a for d, a in selected.get(code, {}).items() if d > after}
    uncertain = {a["ex"] for a in skipped if a["ex"] > after and not a["void"]} - actions.keys()
    return actions, uncertain


def peak(db, key, q, prior, initial=""):
    """Advance exactly once across all ex dates since the last sample, even after a restart."""
    code, stamp = q["code"], q["time"]
    day = stamp[:10]
    saved = db.execute("SELECT day FROM peak_days42 WHERE owner=?", (key,)).fetchone()
    previous = saved[0] if saved else initial[:10]
    if previous and previous >= day:
        return prior
    db.execute("INSERT OR REPLACE INTO peak_days42 VALUES(?,?)", (key, day))
    if not prior:
        return None
    actions, uncertain = known(db, code, previous or day, day, stamp)
    special = q.get("exRight") or str(q.get("name", "")).upper().startswith(("XR", "XD", "DR"))
    if special and day not in actions:
        uncertain.add(day)
    adjusted = prior
    if actions:
        for ex in sorted(actions):
            try:
                adjusted = reference(adjusted, actions[ex])
            except ValueError:
                uncertain.add(ex)
    if actions or uncertain:
        note = "权益资料待核，按当日重建峰值" if uncertain else "按除权日已知方案调整"
        db.execute(
            """INSERT OR REPLACE INTO adjustments42
            (owner,code,day,before,adjusted,note) VALUES (?,?,?,?,?,?)""",
            (key, code, day, prior, None if uncertain else adjusted, note),
        )
    return None if uncertain else adjusted


def comparable(code, current, previous, action):
    """Exclude obvious unexplained gaps. Do not price a split as a one-day loss."""

    if not previous or not current or not current.get("volume"):
        return False
    if not action and (
        current.get("exRight") or str(current.get("name", "")).upper().startswith(("XR", "XD", "DR"))
    ):
        return False
    try:
        before = previous["close"]
        ex = reference(before, action) if action else before
        if "prev" in current and price_rules.price_fen(current["prev"]) not in (
            price_rules.price_fen(before),
            price_rules.price_fen(ex),
        ):
            return False
        upper, lower = price_rules.bounds(
            price_rules.price_fen(ex), 20 if code.startswith(("30", "68")) else 10
        )
        return all(lower <= price_rules.price_fen(current[key]) <= upper for key in ("open", "close"))
    except (TypeError, ValueError, KeyError, ArithmeticError):
        return False


def peer_return(code, series, dates, h, actions, uncertain):
    """One opening notional per peer. Include later rights, even if cash has not settled."""

    first = series.get(dates[1])
    if not first or not first.get("volume") or not first.get("open"):
        return None
    shares, cash = Decimal(1), Decimal(0)
    last = first
    for day in dates[2 : h + 1]:
        bar = series.get(day)
        event = actions.get(day)
        if day in uncertain or not comparable(code, bar, last, event):
            return None
        if event:
            cash += shares * Decimal(str(event["cash"])) / 10
            shares *= 1 + ratio(event)
        last = bar
    value = shares * Decimal(str(last["close"])) + cash
    return round(float(100 * (value / Decimal(str(first["open"])) - 1)), 5)
