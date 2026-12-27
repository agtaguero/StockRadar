"""Append-only fund and financial observations. All times are Beijing wall times."""

import json
from datetime import date
from random import Random

from radar.base import sessions as trading
from radar.base import timing
from radar.market import capital_flows as funds28
from radar.market import demo
from radar.market import flow_reports as flowfeeds28
from radar.market import fundamentals as finance28
from radar.market import statements as statements28
from radar.market.history_versions import KINDS, _available, _body

OPERATIONS = {"history30"}
_SIGNAL = ("stock", "report", "value")
_MAX_WINDOW = 256


def _synthetic(row, seen, version=1):
    body = _body(row)
    return dict(body, version=version, seen=seen, available=_available(body, seen), origin="合成演示")


def _demo(code, kinds):
    """Offline fixtures use the same current observations as the V2.8 workspaces."""
    for kind in kinds:
        if kind not in flowfeeds28.FIELDS:
            continue
        if kind == "amount":
            quote = next((q for q in demo.quotes() if q["code"] == code), None)
            if not quote:
                continue
            rows = (
                flowfeeds28.record(kind, code, quote["name"], b["date"], [b["amount"]], funds28.SAMPLE)
                for b in demo.history(code)
            )
        else:
            rows = funds28._sample(kind, code)
        for row in rows:
            yield _synthetic(row, row["day"] + " 15:00:00")

    for row in finance28._samples():
        if row["code"] != code or row["kind"] not in kinds:
            continue
        if row["kind"] == "value":
            rng = Random("history30-" + code)
            pe, pb = rng.uniform(10, 40), rng.uniform(1, 5)
            for b in demo.history(code):
                day = b["date"]
                pe *= rng.uniform(0.98, 1.02)
                pb *= rng.uniform(0.98, 1.02)
                rec = (
                    row
                    if day == row["period"]
                    else dict(row, period=day, pe=round(pe, 2), pb=round(pb, 2))
                )
                yield _synthetic(rec, day + " 15:00:00")
            continue
        seen = row["notice"] + " 19:00:00"
        if row["kind"] == "report" and row["period"] == "2025-06-30":
            row = dict(row, noticeAt=row["notice"] + " 18:35:00")
            if code == "600519":
                yield _synthetic(dict(row, roe=round(row["roe"] - 1.2, 2)), seen)
                yield _synthetic(row, "2025-09-11 16:10:00", 2)
                continue
        yield _synthetic(row, seen)


def _read(raw, version, seen, available, origin):
    return dict(json.loads(raw), version=version, seen=seen, available=available, origin=origin)


def _window(current, history_by_day, day, depth, previous):
    if not current:
        return {}
    # Stop at the first missing session. An unobserved day isn't a zero flow.
    history = []
    streak = 0
    for _ in range(depth):
        row = history_by_day.get(day)
        if not row or row.get("main") is None:
            break
        if streak == len(history) and row["main"] > 0:
            streak += 1
        history.append(row)
        if len(history) >= 5 and streak < len(history):
            break
        if day not in previous:
            previous[day] = flowfeeds28.previous(day)
        day = previous[day]
    return dict(
        current,
        window=history,
        streak=streak if history else None,
        floor=bool(history) and streak == len(history),
        net5=sum(r["main"] for r in history[:5]) if len(history) >= 5 else None,
    )


def _cutoff(day, clock):
    return min(day + " 23:59:59.999999", clock)


def _clock(mode):
    if mode == "demo":
        return demo.AS_OF, demo.AS_OF[:10]
    if mode != "live":
        raise ValueError("未知行情模式")
    now = timing.now()
    day = now.date()
    if now.hour < 15 or not trading.is_session(day):
        day = trading.previous_session(day)
    return now.isoformat(" "), str(day)


def _events(db, mode, code, start, warmup, end, cutoff):
    if mode == "demo":
        rows = _demo(code, _SIGNAL)
    else:
        rows = (
            _read(*r)
            for r in db.execute(
                """SELECT data,version,seen,available,origin FROM history30
                   WHERE code=? AND kind IN ('stock','value','report') AND period<=? AND available<=?
                   AND (kind='report' OR (kind='stock' AND period>=?) OR (kind='value' AND period>=?))""",
                (code, end, cutoff, warmup, start),
            )
        )
    return sorted(
        (r for r in rows if r["available"] and r["available"] <= cutoff),
        key=lambda r: (r["available"], r["version"]),
    )


def snapshots_db(db, mode, codes, days, cancel=None, *, window=True, as_of=None, cutoffs=None):
    """Use one _clock(mode) result across batches. Pass False or 5 to limit the lookback."""
    if window is True:
        depth = _MAX_WINDOW
    elif window is False:
        depth = 0
    elif window == 5:
        depth = 5
    else:
        raise ValueError("资金回看窗口无效")
    clock, latest = as_of or _clock(mode)
    dates = sorted({statements28._day(d) for d in days})
    eligible = {d for d in dates if d <= latest and trading.is_session(date.fromisoformat(d))}
    if eligible:
        start, end = min(eligible), max(eligible)
        warmup = start
        for _ in range(depth - 1):
            warmup = flowfeeds28.previous(warmup)
    previous = {}
    result = {}
    for code in dict.fromkeys(statements28.code_of(c) for c in codes):
        if cancel is not None and cancel.is_set():
            return {}
        out = result[code] = {day: {k: {} for k in _SIGNAL} for day in dates}
        if not eligible:
            continue
        events = _events(
            db,
            mode,
            code,
            start,
            warmup,
            end,
            min(cutoffs[end], clock) if cutoffs else _cutoff(end, clock),
        )
        position, latest_report = 0, ""
        known = {k: {} for k in _SIGNAL}
        flows = {}
        for day in dates:
            if cancel is not None and cancel.is_set():
                return {}
            if day not in eligible:
                continue
            cutoff = min(cutoffs[day], clock) if cutoffs else _cutoff(day, clock)
            while position < len(events) and events[position]["available"] <= cutoff:
                row = events[position]
                position += 1
                kind, period = row["kind"], row["period"]
                old = known[kind].get(period)
                if old and old["version"] >= row["version"]:
                    continue
                known[kind][period] = row
                if kind == "report":
                    latest_report = max(latest_report, period)
                elif kind == "stock" and depth:
                    flows[period] = {
                        k: row[k] for k in ("day", "main", "source", "version", "seen", "available")
                    }
            if cutoffs:
                latest_report = max((d for d in known["report"] if d <= day), default="")
            stock = known["stock"].get(day, {})
            out[day] = dict(
                stock=_window(stock, flows, day, depth, previous) if depth else stock,
                report=known["report"].get(latest_report, {}),
                value=known["value"].get(day, {}),
            )
    return result


def snapshots(core, codes, days, cancel=None, *, window=True):
    return core.db.read(snapshots_db, core.mode, codes, days, cancel, window=window)


def _detail(row):
    parts = []
    kind = row["kind"]
    if row["reason"]:
        parts.append(row["reason"])
    if kind in flowfeeds28.FIELDS:
        for k in flowfeeds28.FIELDS[kind]:
            label = funds28.LABELS[k]
            parts.append(f"{label[:-1]} {row[k]:,}{label[-1]}")
    else:
        fields = statements28.FIELDS[kind]
        if kind == "report":
            fields = {**fields, **statements28.REPORT_EXTRA}
        for k, (label, _) in fields.items():
            value = row.get(k)
            if value is not None:
                if isinstance(value, (float, int)):
                    value = f"{value:,}"
                parts.append(f"{label} {value}")
    return " · ".join(parts) or "缺少指标"


def _status(row, cutoff):
    if row["seen"] > cutoff:
        return "尚未采集"
    if not row["available"]:
        return "披露未知"
    if row["available"] > cutoff:
        if row["noticeAt"]:
            return "尚未披露"
        return "次日起可用" if row["notice"] else "尚未收盘"
    return "当时可用" if row["active"] else "已被修订"


def _catalogue(db, mode, code, kind, cutoff):
    """Count all categories without decoding their payloads on every page."""
    samples = []
    if mode == "demo":
        samples = sorted(
            _demo(code, KINDS), key=lambda r: (r["period"], r["reason"], r["version"]), reverse=True
        )
        rows = ((r["kind"], r["period"], r["reason"], r["version"], r["available"]) for r in samples)
    else:
        rows = db.execute(
            """SELECT kind,period,reason,version,available FROM history30 WHERE code=?""", (code,)
        )
    counts = {k: dict(total=0, usable=0) for k in KINDS}
    first, last, active = "", "", {}
    for category, period, reason, version, available in rows:
        counts[category]["total"] += 1
        if category == kind:
            first = min(first or period, period)
            last = max(last, period)
        if available and available <= cutoff:
            key = category, period, reason
            if key not in active:
                counts[category]["usable"] += 1
            active[key] = max(version, active.get(key, 0))
    return counts, first, last, active, samples


def _page(db, mode, code, kind, samples, active, button, offset, limit):
    def matches(period, reason, version):
        current = active.get((kind, period, reason)) == version
        return button == "all" or current == (button == "active")

    if mode == "demo":
        rows = [
            r for r in samples if r["kind"] == kind and matches(r["period"], r["reason"], r["version"])
        ]
        return rows[offset : offset + limit]
    rows = []
    for period, reason, version, data, seen, available, origin in db.execute(
        """SELECT period,reason,version,data,seen,available,origin FROM history30
           WHERE code=? AND kind=? ORDER BY period DESC,reason DESC,version DESC""",
        (code, kind),
    ):
        if not matches(period, reason, version):
            continue
        if offset:
            offset -= 1
            continue
        rows.append(_read(data, version, seen, available, origin))
        if len(rows) == limit:
            break
    return rows


def request(core, op, x):
    """All revisions for audit, with a separate flag for the signal-day inputs."""
    if op != "history30" or not isinstance(x, dict):
        raise ValueError("请选择历史档案操作")
    kind = x.get("kind", "stock")
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError("请选择资金或财务类别")
    code = funds28._symbol(kind, x.get("code", funds28.DEFAULTS.get(kind, "600519")))
    mode = core.mode
    clock, latest = _clock(mode)
    day = statements28._day(x.get("day") or latest)
    if day > clock[:10]:
        raise ValueError("查询日不能晚于今天")
    cutoff = _cutoff(day, clock)
    button = x.get("filter", "all")
    if button not in ("all", "active", "inactive"):
        raise ValueError("请选择有效的版本筛选条件")
    offset, limit = x.get("offset", 0), x.get("limit", 60)
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("请检查页码，每次可查询 1 至 200 行")
    store = core.db
    counts, first, last, active, samples = store.read(_catalogue, mode, code, kind, cutoff)
    total, usable = counts[kind]["total"], counts[kind]["usable"]
    matched = {"all": total, "active": usable, "inactive": total - usable}[button]
    rows = store.read(_page, mode, code, kind, samples, active, button, offset, limit)
    signal_period = (
        max((p for k, p, _ in active if k == "report"), default="") if kind == "report" else day
    )
    closed = day <= latest and trading.is_session(date.fromisoformat(day))
    for r in rows:
        r["active"] = active.get((kind, r["period"], r["reason"])) == r["version"]
        r["status"] = _status(r, cutoff)
        r["detail"] = _detail(r)
        r["signal"] = closed and kind in _SIGNAL and r["active"] and r["period"] == signal_period
    return dict(
        code=code,
        kind=kind,
        day=day,
        today=clock[:10],
        latest=latest,
        demo=mode == "demo",
        kinds=KINDS,
        counts=counts,
        total=total,
        usable=usable,
        matched=matched,
        first=first,
        last=last,
        offset=offset,
        limit=limit,
        filter=button,
        rows=rows,
    )
