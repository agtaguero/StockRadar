"""Read-only checklist for the current watch list and manual holdings."""

import json
from collections import defaultdict
from datetime import date, datetime

from . import archive25, center17, demo, finance28, funds28, quality, statements28, timing, trading
from .quote_fields import tick_bar
from .store import _time

KINDS = dict(quote="实时报价", bars="收盘日线", stock="个股资金", value="估值", report="财报")
_FIELDS = {
    "stock": dict(main="主力净额", big="大单净额", super="超大单净额"),
    "value": dict(pe="PE", pb="PB"),
    "report": {k: v[0].split("(")[0] for k, v in statements28.FIELDS["report"].items()},
}
_WINDOW = 5
_CHUNK = 400


def _members(core, scope):
    if scope not in ("all", "watch", "positions"):
        raise ValueError("请选择自选和持仓、自选或持仓")
    db = core.db.connection
    watch = dict(db.execute("SELECT code, group_name FROM watch"))
    held = {r[0] for r in db.execute("SELECT code FROM positions WHERE qty>0")}
    codes = watch.keys() | held if scope == "all" else watch.keys() if scope == "watch" else held
    codes = {c for c in codes if isinstance(c, str) and statements28.STOCK.fullmatch(c)}
    blocked = {c for c in codes if watch.get(c) == "黑名单"}
    return sorted(codes - blocked), watch, held, len(blocked)


def pool(core, scope="all"):
    """Return only eligible symbols, including holdings without a watch entry."""
    return _members(core, scope)[0]


def report_target(day: date) -> str:
    # Use the first calendar day AFTER the conventional deadline. The annual
    # and first-quarter reports share the same deadline.
    if day.month <= 4:
        return f"{day.year - 1}-09-30"
    if day.month <= 8:
        return f"{day.year}-03-31"
    if day.month <= 10:
        return f"{day.year}-06-30"
    return f"{day.year}-09-30"


def _text(value):
    return value.strip()[:100] if isinstance(value, str) and value.isprintable() else ""


def _clock(core, clock):
    if core.mode == "demo":
        return datetime.fromisoformat(demo.AS_OF)
    clock = clock or timing.now()
    return clock.astimezone(timing.CST).replace(tzinfo=None) if clock.tzinfo else clock


def _quote_day(clock):
    return center17.latest(clock) if timing.phase(clock) == timing.PREVIOUS else str(clock.date())


def _date(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.year >= 1990 and parsed.isoformat() == value:
            return parsed
    except (TypeError, ValueError):
        pass
    return None


def _events(db, codes):
    """Read only trading status events, skipping adjustment factors and dividends."""
    result = defaultdict(list)
    marks = ",".join("?" for _ in codes)

    def add(code, day, kind, source):
        if kind in archive25.STATES and _date(day):
            result[code].append((day, kind, _text(source)))

    for code, raw in db.execute(
        f"""SELECT code,data FROM actions17 WHERE code IN ({marks}) AND kind IN ('上市','停牌')
        UNION ALL SELECT code,data FROM adjust_online17 WHERE code IN ({marks}) AND kind='listing'""",
        (*codes, *codes),
    ):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError, RecursionError):
            continue
        for r in data if isinstance(data, list) else [data]:
            if isinstance(r, dict):
                add(code, r.get("date"), r.get("kind"), r.get("source"))
                if r.get("resume"):
                    add(code, r["resume"], "复牌", r.get("source"))
    for row in db.execute(f"SELECT code,day,kind,source FROM states25 WHERE code IN ({marks})", codes):
        add(*row)
    return result


def trading_halts(db, codes, clock):
    """Only report locally documented halts. Missing quotes alone prove nothing."""
    day = str(clock.date())
    result = {}
    for offset in range(0, len(codes), _CHUNK):
        for code, events in _events(db, codes[offset : offset + _CHUNK]).items():
            rule = _excluded(events, [day], {}, clock, code, False).get(day, "")
            if rule.startswith(("停牌", "退市")):
                result[code] = rule
    return result


def _load(core, codes, days, checked):
    """Seek into each symbol's indexes. Never load all prior bars or financial releases."""
    db = core.db.connection
    rows = {code: {k: {} for k in KINDS} for code in codes}
    for code in codes:
        rows[code]["quote"] = core.q.get(code, {})
    absent = [c for c in codes if c not in core.q]
    if absent:
        marks = ",".join("?" for _ in absent)
        for code, raw in db.execute(f"SELECT code,data FROM quotes WHERE code IN ({marks})", absent):
            rows[code]["quote"] = quality._object(raw)

    def recent(table, columns, where, args, order, limit):
        values = ",".join("(?)" for _ in codes)
        return db.execute(
            f"""WITH wanted(code) AS (VALUES {values})
            SELECT t.code,{columns} FROM wanted w CROSS JOIN {table} t
            WHERE t.rowid IN (SELECT rowid FROM {table} WHERE code=w.code AND {where}
                              ORDER BY {order} DESC LIMIT {limit})""",
            (*codes, *args),
        )

    # Keep a stale date available when there are no recent sessions. A bad
    # weekend row must not push a real trading day out of a LIMIT 5 query.
    target = days[-1]
    marks = ",".join("?" for _ in days)
    dates = (target, days[0], *days)
    for code, day, price, final, raw in recent(
        "bars",
        "date,close,finalized,data",
        f"date<=? AND (date<? OR date IN ({marks}))",
        dates,
        "date",
        _WINDOW,
    ):
        bar = quality._object(raw)
        rows[code]["bars"][day] = dict(bar, _close=price, _final=final)
    if core.mode == "demo":
        # Same local fixtures as the funds and finance workspaces, never a live fallback.
        names = {q["code"] for q in demo.quotes()}
        for code in names.intersection(codes):
            for r in funds28._sample("stock", code)[:_WINDOW]:
                rows[code]["stock"][r["day"]] = dict(r, observed=demo.AS_OF)
        for r in finance28._samples():
            if r["code"] in rows and r["kind"] in ("value", "report"):
                rows[r["code"]][r["kind"]][r["period"]] = r
        return rows
    for code, day, stamp, raw in recent(
        "funds28",
        "day,stamp,data",
        f"kind='stock' AND day<=? AND (day<? OR day IN ({marks})) AND reason='' AND stamp<=?",
        (*dates, checked),
        "day",
        _WINDOW,
    ):
        rows[code]["stock"][day] = dict(quality._object(raw), observed=stamp)
    for kind, end in (("value", target), ("report", checked[:10])):
        for code, period, notice, observed, raw in recent(
            "finance28",
            "period,notice,observed,data",
            "kind=? AND period<=? AND (observed IS NULL OR observed<=?) AND (notice IS NULL OR notice<=?)",
            (kind, end, checked, checked[:10]),
            "period",
            1,
        ):
            r = quality._object(raw)
            mismatch = r.get("observed") != observed or r.get("notice") != notice
            rows[code][kind][period] = dict(r, observed=observed, notice=notice, _mismatch=mismatch)
    return rows


def _excluded(events, days, quote, clock, code, simulate):
    listed = min((d for d, k, _ in events if k == "上市"), default="")
    ordered = sorted(events, key=lambda e: e[0])
    excluded = {}
    for day in days:
        if day < listed:
            excluded[day] = "上市前"
            continue
        current = next((e for e in reversed(ordered) if e[0] <= day), None)
        if current and current[1] in ("停牌", "退市"):
            excluded[day] = " · ".join(filter(None, (current[1], current[2])))
    if quote.get("code") != code or (quote.get("source") == demo.SOURCE) != simulate:
        return excluded
    stamp = _time(quote)
    if stamp and stamp <= clock and trading.is_session(stamp.date()):
        day = str(stamp.date())
        if quote.get("suspended") is True:
            excluded.setdefault(day, "报价提示停牌")
        elif stamp.hour >= 15 and type(quote.get("volume")) in (int, float) and quote["volume"] == 0:
            excluded.setdefault(day, "收盘报价零成交，疑似停牌")
    return excluded


def _item(kind, status, reason, row=None, day="", gaps=None, source=""):
    row = row or {}
    return dict(
        kind=kind,
        label=KINDS[kind],
        status=status,
        date=_text(day),
        source=_text(row.get("source")) or source,
        reason=reason,
        notice=_text(row.get("noticeAt")) or _text(row.get("notice")),
        observed=_text(row.get("observed")),
        gaps=gaps or [],
    )


def _number(value, low=-1e17, high=1e17):
    return type(value) in (int, float) and low <= value <= high


def _quote(q, code, clock, day, excluded, simulate):
    def result(status, reason):
        return _item("quote", status, reason, q, q.get("time"))

    if day in excluded:
        return result("suspended", f"{day} {excluded[day]}")
    if not q:
        return result("missing", "本地没有报价")
    stamp = _time(q)
    if not stamp or stamp > clock or not trading.is_session(stamp.date()):
        return result("partial", "报价时间缺失、晚于检查时刻或非交易日")
    if (q.get("source") == demo.SOURCE) != simulate or not _text(q.get("source")):
        return result("partial", "报价来源缺失或与行情库不符")
    if q.get("code") != code or not _text(q.get("name")):
        return result("partial", "报价证券代码不符或缺少名称")
    if str(stamp.date()) != day:
        return result("stale", f"应有 {day} 的有效报价")
    if (
        not _number(q.get("prev"), 0)
        or not q["prev"]
        or q.get("suspended")
        or "price" not in q
        or not quality.valid_bar(tick_bar(q), code)
    ):
        return result("partial", "昨收或成交量价缺失或异常")
    state = timing.quality(q, clock, "live")
    if state == timing.STALE:
        why = {
            timing.LIVE: "盘中须有交易时段内最近 120 秒的报价",
            timing.NOON: "午休须有 11:30:59 前 120 秒内的报价",
        }.get(timing.phase(clock), f"应有 {day} 15:00 起的收盘报价")
        return result("stale", why)
    return result("ok", timing.DEMO if simulate else state)


def check_quote(core, code, quote, *, clock=None):
    """Check an incoming tick before replacing a cached close in the GUI thread."""
    code = archive25.ticker(code)
    clock = _clock(core, clock)
    day = _quote_day(clock)
    q = quote if isinstance(quote, dict) else {}
    events = _events(core.db.connection, [code])[code]
    excluded = _excluded(events, [day], q, clock, code, core.mode == "demo")
    return _quote(q, code, clock, day, excluded, core.mode == "demo")


def _issues(kind, code, day, r, simulate):
    parsed = _date(day)
    if not parsed or (kind != "report" and not trading.is_session(parsed)):
        return "日期异常"
    if kind == "bars":
        if not r["_final"] or r.get("finalized", True) is not True:
            return "尚未确认收盘"
        if r.get("source") == demo.SOURCE and not simulate:
            return "日线来源与行情库不符"
        if (
            r.get("date") != day
            or r.get("close") != r["_close"]
            or r.get("adjusted")
            or not quality.valid_bar(r, code)
        ):
            return "日线日期或量价异常"
        return ""
    if (
        r.get("kind") != kind
        or r.get("code") != code
        or r.get("_mismatch")
        or r.get("day" if kind == "stock" else "period") != day
    ):
        return "记录损坏或与索引不符"
    missing = []
    for key, title in _FIELDS[kind].items():
        bound = 1e16 if kind == "stock" else 1e17 if key == "cashflow" else 1e9
        if not _number(r.get(key), 0 if key == "debt" else -bound, bound):
            missing.append(title)
    if not _text(r.get("source")) or (not simulate and r["source"] in (funds28.SAMPLE, "本地合成")):
        missing.append("真实来源")
    observed = _time({"time": r.get("observed")})
    if (
        not observed
        or str(observed.date()) < day
        or (kind != "report" and str(observed.date()) == day and observed.hour < 15)
    ):
        missing.append("采集时间")
    if kind == "report" and day[5:] not in statements28.PERIOD_ENDS:
        missing.append("季末报告期")
    if kind == "report" or r.get("notice") or r.get("noticeAt"):
        notice = _date(r.get("notice"))
        if not notice or notice < parsed or (observed and notice > observed.date()):
            missing.append("公告日")
        if r.get("noticeAt"):
            try:
                stamp = datetime.fromisoformat(r["noticeAt"])
                if (
                    stamp.tzinfo
                    or str(stamp) != r["noticeAt"]
                    or stamp.date() != notice
                    or (observed and stamp > observed)
                ):
                    missing.append("披露时刻")
            except (TypeError, ValueError):
                missing.append("披露时刻")
    if kind == "report" and missing == [_FIELDS["report"]["margin"]] and r.get("margin") is None:
        return "毛利率未提供，部分行业不适用"
    return "缺失或异常 · " + "、".join(missing) if missing else ""


def _daily(kind, code, series, days, excluded, simulate):
    target = days[-1]
    bad = {day: issue for day, r in series.items() if (issue := _issues(kind, code, day, r, simulate))}
    valid = series.keys() - bad.keys()
    day = max(valid if valid and kind == "bars" else series, default="")
    row = series.get(day, {})
    gaps = [d for d in days if d not in excluded and d not in valid]
    reasons = [f"{d} {bad[d]}" for d in gaps if d in bad]
    if target in excluded:
        status = "suspended"
        reasons.insert(0, f"{target} {excluded[target]}")
    elif not series:
        status = "missing"
        reasons.append(f"本地没有可用{KINDS[kind]}")
    elif target in bad:
        status = "partial"
    elif day < target:
        status = "stale"
        reasons.insert(0, f"尚未更新到 {target}")
    else:
        status = "partial" if gaps else "ok"
    if gaps:
        reasons.append(f"近 {_WINDOW} 个交易日待补 {len(gaps)} 日")
    if not reasons:
        reasons.append(f"近 {_WINDOW} 个交易日应有记录齐全")
    source = (demo.SOURCE if simulate else "本地日线") if kind == "bars" and row else ""
    return _item(kind, status, " · ".join(reasons), row, day, gaps, source)


def _finance(kind, code, series, target, excluded, simulate):
    day = max(series, default="")
    r = series.get(day, {})
    if kind == "value" and target in excluded and day != target:
        return _item(kind, "suspended", f"{target} {excluded[target]}", r, day)
    if not r:
        return _item(kind, "missing", f"本地没有可用{KINDS[kind]}，核对至 {target}")
    issue = _issues(kind, code, day, r, simulate)
    if day < target:
        status = "stale"
        reason = (
            f"按常规披露期限应有 {target} 期或之后财报" if kind == "report" else f"估值应更新到 {target}"
        )
        if issue:
            reason += " · " + issue
    elif issue:
        status, reason = "partial", issue
    else:
        status, reason = "ok", "已覆盖最近到期报告" if kind == "report" else "最近收盘估值齐全"
        if kind == "report" and not r.get("noticeAt"):
            reason += " · 仅有公告日，历史验证最早次日可用"
    return _item(kind, status, reason, r, day)


def _scan(core, codes, clock):
    simulate = core.mode == "demo"
    clock = _clock(core, clock)
    checked = clock.isoformat(" ", timespec="seconds")
    target = center17.latest(clock)
    quote_day = _quote_day(clock)
    report = report_target(clock.date())
    dates = [date.fromisoformat(target)]
    for _ in range(_WINDOW - 1):
        dates.append(trading.previous_session(dates[-1]))
    days = [str(d) for d in reversed(dates)]
    counts = dict.fromkeys(("ok", "missing", "stale", "partial", "suspended"), 0)
    rows = []
    for start in range(0, len(codes), _CHUNK):
        chunk = codes[start : start + _CHUNK]
        events = _events(core.db.connection, chunk)
        data = _load(core, chunk, days, checked)
        for code in chunk:
            rec = data[code]
            q = rec["quote"] if isinstance(rec["quote"], dict) else {}
            excluded = _excluded(events[code], [*days, quote_day], q, clock, code, simulate)
            items = [
                _quote(q, code, clock, quote_day, excluded, simulate),
                _daily("bars", code, rec["bars"], days, excluded, simulate),
                _daily("stock", code, rec["stock"], days, excluded, simulate),
                _finance("value", code, rec["value"], target, excluded, simulate),
                _finance("report", code, rec["report"], report, excluded, simulate),
            ]
            for item in items:
                counts[item["status"]] += 1
            name = _text(q.get("name")) if q.get("code") == code else ""
            name = name or next(
                (
                    _text(r["name"])
                    for k in ("value", "report", "stock")
                    for r in rec[k].values()
                    if r.get("code") == code and _text(r.get("name"))
                ),
                "",
            )
            rows.append(
                dict(
                    code=code,
                    name=name,
                    issues=sum(i["status"] in ("missing", "stale", "partial") for i in items),
                    items=items,
                )
            )
    return dict(
        demo=simulate,
        checked=checked,
        target=target,
        reportTarget=report,
        verified=all(trading.verified(d) for d in [clock.date(), *dates]),
        total=len(rows),
        issues=sum(bool(r["issues"]) for r in rows),
        counts=counts,
        rows=rows,
    )


def inspect(core, code, *, clock=None):
    """Recheck a single symbol after a write without reloading the entire pool."""
    return _scan(core, [archive25.ticker(code)], clock)["rows"][0]


def snapshot(core, scope="all", *, clock=None):
    """Assess the current cache only. Historical point-in-time coverage is separate."""
    codes, watch, held, blocked = _members(core, scope)
    result = _scan(core, codes, clock)
    for row in result["rows"]:
        row.update(watch=row["code"] in watch, position=row["code"] in held)
    return dict(result, scope=scope, blocked=blocked)
