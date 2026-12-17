"""Close review and dated first-publication evidence. Calculation runs off the Qt thread."""

import hashlib
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time
from statistics import median

from . import (
    annual50,
    contrast50,
    day59,
    demo,
    evidence58,
    feeds,
    finance28,
    flow50,
    market50,
    mood,
    observations50,
    personal50,
    quality30,
    recap50,
    recommend50,
    research50,
    shortlist58,
    sources17,
    supplement50,
    timing,
    trading,
    value50,
)
from .market50 import BENCHMARKS, check, dump, pct, stamp, stock
from .research50 import chart_data, history, number

CLOSE = time(15, 5)
COLD_BARS = 18
COLD_REPORTS = 80


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS closes50(
            day TEXT NOT NULL, revision INTEGER NOT NULL, created TEXT NOT NULL, n INTEGER NOT NULL,
            digest TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(day,revision))""")
        observations50.setup(db)
        shortlist58.setup(db)
        day59.setup(db)


def due(t):
    return str(
        t.date()
        if trading.is_session(t.date()) and t.time() >= CLOSE
        else trading.previous_session(t.date())
    )


def _close(q, day, t, simulated):
    if not market50.valid(q) or q.get("adjusted") or not timing.confirmed(q, t, today=False):
        return False
    tick = q["time"]
    if tick[:10] != day or tick[11:] < "15:00:00":
        return False
    return q["source"] == demo.SOURCE if simulated else q.get("source") in (*sources17.NAMES, "本地 CSV")


def _eod(db, frame, t, day, simulated):
    """Merge only exact-date closes. Do not overwrite a cached close with a live quote."""
    got = {}
    conflict = set()

    def add(c, q):
        if q.get("code") != c or not _close(q, day, t, simulated):
            return
        prev = got.get(c)
        if prev and prev["time"] == q["time"] and prev["price"] != q["price"]:
            conflict.add(c)
        if not prev or q["time"] > prev["time"] or (q["time"] == prev["time"] and "peHint" in q):
            got[c] = q

    for c, q in frame.get("quotes", {}).items():
        add(c, q)
    for code, raw in db.execute(
        "SELECT code,data FROM quotes WHERE time BETWEEN ? AND ?", (day + " 15:00:00", day + " 23:59:59")
    ):
        add(code, research50.obj(raw))
    for code, tick in db.execute(
        "SELECT code,stamp FROM conflicts42 WHERE stamp BETWEEN ? AND ?", (day, day + " 23:59:59")
    ):
        if code in got and got[code]["time"] == tick:
            conflict.add(code)
    conflict.update(c for c, q in got.items() if q.get("priceConflict"))
    for code in conflict:
        got.pop(code, None)
    clean, checks = observations50.reconcile(db, day, got, conflict)
    if conflict:
        # Conflicts with no previous observation still explain an absent symbol.
        checks["conflictCodes"] = sorted(conflict)
    return clean, checks


def _snapshot(q):
    return dict(
        code=q["code"],
        name=q["name"],
        price=q["price"],
        time=q["time"],
        source=q["source"],
        change=pct(q),
        amountYi=round(q["amount"] / 1e8, 2),
    )


def breadth(qs):
    rows = [_snapshot(q) for c, q in qs.items() if stock(c)]
    total = len(rows)
    rows.sort(key=lambda r: (-r["change"], r["code"]))
    up = sum(r["change"] > 0 for r in rows)
    down = sum(r["change"] < 0 for r in rows)
    ratio = round(100 * up / total, 1) if total else None
    trend = (
        "样本不足"
        if total < 5
        else "多数上涨"
        if ratio >= 60
        else "多数下跌"
        if down / total >= 0.6
        else "涨跌分化"
    )
    value = sum(q["amount"] for c, q in qs.items() if stock(c))
    return dict(
        n=total,
        up=up,
        down=down,
        flat=total - up - down,
        ratio=ratio,
        median=round(median(r["change"] for r in rows), 2) if total else None,
        totalYi=round(value / 1e8, 2),
        trend=trend,
        leaders=[r for r in rows[:5] if r["change"] > 0],
        laggards=[r for r in rows[-5:][::-1] if r["change"] < 0],
        liquid=sorted(rows, key=lambda r: -r["amountYi"])[:5],
        indexes=[_snapshot(qs[c]) for c in BENCHMARKS if c in qs],
        sources=dict(Counter(q["source"] for c, q in qs.items() if stock(c))),
    )


def portfolio(db, qs, watch, day, detail=None):
    holdings = []
    missing = []
    changed = {
        c
        for (c,) in db.execute(
            "SELECT DISTINCT code FROM change35 WHERE time>=? AND time<?", (day, day + " 24:00:00")
        )
    }
    later = {
        c for (c,) in db.execute("SELECT DISTINCT code FROM change35 WHERE time>?", (day + " 15:00:00",))
    }
    for c, cost, qty in db.execute("SELECT code,cost,qty FROM positions WHERE qty>0"):
        q = qs.get(c)
        if not q or c in later or not number(qty) or not number(cost):
            missing.append(c)
            continue
        holdings.append(
            dict(_snapshot(q), qty=qty, cost=cost, **personal50.mark(q, cost, qty, c in changed))
        )
    missing = sorted(set(missing) | (later - {r["code"] for r in holdings}))
    known = sum(x["value"] for x in holdings)
    for r in holdings:
        r["weight"] = round(r["value"] / known * 100, 2) if known else None

    def partial(k):
        rows = [r[k] for r in holdings if r[k] is not None]
        return round(sum(rows), 2) if rows else None

    ordered = sorted(holdings, key=lambda r: -r["value"])
    interested = {k: v for k, v in watch.items() if v != "黑名单"}
    moves = sorted(
        (dict(_snapshot(qs[c]), group=group) for c, group in interested.items() if c in qs),
        key=lambda r: (-abs(r["change"]), r["code"]),
    )
    alerts = db.execute(
        "SELECT COUNT(*) FROM alerts WHERE time BETWEEN ? AND ?", (day, day + " 23:59:59")
    ).fetchone()[0]
    if detail is not None:
        detail["holdings"] = ordered + [dict(code=c, missing=True) for c in missing]
        detail["watch"] = moves + [
            dict(code=c, group=interested[c], missing=True) for c in sorted(interested.keys() - qs.keys())
        ]
    return dict(
        holdings=ordered[:100],
        count=len(ordered) + len(missing),
        missing=missing[:100],
        missingN=len(missing),
        subtotal=round(known, 2) if holdings else None,
        floating=partial("floating"),
        dayPnl=partial("dayPnl"),
        dayCount=sum(r["dayPnl"] is not None for r in holdings),
        watchN=len(interested),
        watchPriced=len(moves),
        moves=moves[:10],
        alerts=alerts,
        unusual=sum(abs(r["change"]) >= 3 for r in moves),
        changed=len(changed),
    )


def _score_order(q):
    return (abs(market50.pct(q) - 1.5) * 0.08 - min(q["amount"] / 1e10, 1), -q["amount"], q["code"])


def _series(db, eligible, day, token):
    out = {}
    ordered = sorted(eligible)
    start = day
    # chart_data stops at a gap or 61 sessions. Standalone history keeps its full suffix.
    bulk = len(ordered) >= 500
    if bulk:
        for _ in range(60):
            start = mood._previous(start)
    page = {}
    # Walk adjacent codes within each trading day's pages, regardless of feed arrival order.
    for n, c in enumerate(ordered):
        if not n % 80:
            check(token)
            if bulk:
                page = research50.history_page(db, ordered[n : n + 80], start, day)
        q = eligible[c]
        rows = page[c] if bulk else history(db, c, day)
        if not rows:
            continue
        if rows[-1]["date"] == day:
            if mood._fen(rows[-1]["close"]) != mood._fen(q["price"]):
                continue
            rows[-1] = dict(rows[-1], prev=q["prev"])
        elif rows[-1]["date"] == mood._previous(day):
            if mood._fen(rows[-1]["close"]) != mood._fen(q["prev"]):
                continue
            rows.append(dict(date=day, close=q["price"], prev=q["prev"], volume=q["volume"]))
        data = chart_data(rows, day)
        if data:
            out[c] = data
    return out


def _recent_bars(path, quotes, series, day, token, progress, on_bars):
    fresh = {}
    todo = [
        q
        for c, q in quotes.items()
        if "pct20" not in series.get(c, {}) and q["source"] in sources17.NAMES
    ]
    todo = sorted(todo, key=_score_order)[:COLD_BARS]
    bad = 0
    for i, q in enumerate(todo):
        check(token)
        if i and token.wait(0.40):
            raise InterruptedError
        c = q["code"]
        progress(f"核对波段日线 · {i + 1} / {len(todo)}")
        try:
            rows = feeds.fetch_history(c, 100, include_source=True)
            rows = supplement50.checked(c, rows, day, q)
            if rows:
                with research50.read(path) as db:
                    if not supplement50.agrees(db, c, rows):
                        rows = []
        except (feeds.FeedError, ValueError, OSError):
            rows = []
        if rows:
            check(token)
            fresh[c] = chart_data(rows, day)
            if on_bars:
                on_bars(c, rows)
            bad = 0
        else:
            bad += 1
        if bad >= 3:
            break
    return fresh


def _local(db, frame, t, day, simulated, cfg, token):
    got, checks = _eod(db, frame, t, day, simulated)
    check(token)
    # The user's watchlist, manual changes and active ledger batches must describe one snapshot.
    with db:
        db.execute("BEGIN")
        watch = dict(db.execute("SELECT code,group_name FROM watch"))
        detail = {}
        user = portfolio(db, got, watch, day, detail)
        user["activity"] = recap50.activity(db, got, day, detail)
    archive = day59.pack(detail)
    user["detail59"] = archive["digest"]
    blocked = {c for c, v in watch.items() if v == "黑名单"}
    clock = datetime.fromisoformat(day + " 15:00:00")
    halted = quality30.trading_halts(db, list(got), clock)
    declined = {}
    eligible, excluded = recommend50.universe(got, cfg, blocked, halted, declined=declined)
    finance = {}
    if simulated:
        for r in finance28._samples():
            if r["kind"] in ("report", "value") and r["period"] <= day:
                finance.setdefault(r["code"], {})[r["kind"]] = r
    else:
        # A weekend download can complete a Friday report. The new revision
        # keeps its true creation time and cannot include a later disclosure.
        finance = research50.financials(db, list(eligible), t, close_only=True)
    series = _series(db, eligible, day, token)
    flows = research50.flows(db, list(eligible), day)
    return got, checks, eligible, excluded, user, finance, series, flows, declined, archive


def _lessons(r):
    m, p, c = r["market"], r["personal"], r["coverage"]
    text = []
    if not m["n"]:
        return ["未取得当日有效收盘，暂停本日选股。联网更新或检查数据源后可重新生成。"]
    if c["listed"] and m["n"] >= 0.8 * c["listed"] and c["complete"]:
        text.append(
            f"沪深清单 {c['listed']:,} 只，有效样本 {m['n']:,} 只。{m['trend']}，涨跌中位数 {m['median']:+.2f}%。"
        )
    else:
        text.append(
            f"仅按 {m['n']:,} 只有效样本统计，覆盖有限。上涨 {m['up']} 只，下跌 {m['down']} 只。"
        )
    if p["watchN"]:
        text.append(
            f"生成时的自选中有 {p['unusual']} 只涨跌达到 3%。{p['watchN'] - p['watchPriced']} 只缺少有效收盘。"
        )
    if p["missingN"] or p["dayCount"] < p["count"] or p["changed"]:
        text.append("持仓变动、除权或缺价时，仅汇总可比部分。请到账户核对成交和成本。")
    if p["holdings"]:
        first = p["holdings"][0]
        if (first["weight"] or 0) >= 35:
            text.append(f"{first['name']} 占已定价持仓 {first['weight']:.1f}%，可复查集中度和仓位计划。")
    for kind in recommend50.METHODS:
        picks = r["groups"][kind]["picks"]
        if picks:
            leader = picks[0]
            text.append(f"{recommend50.METHODS[kind]['name']}观察 {leader['name']}。{leader['watch']}。")
    if not c["series"] or not c["reports"]:
        text.append("波段需连续日线，长线需带披露日期的近期财报。补齐资料后可重新生成。")
    return text


def _paired(q, financials):
    pe, pb, _ = recommend50.valuation(q, financials)
    return number(pe) and number(pb)


def _missing_values(frame, eligible, finance, day, t):
    """Limit a new library's first close to one small public valuation request."""
    if frame.get("listed", 0) < market50.MIN_LIST:
        return []
    target = quality30.report_target(date.fromisoformat(day))
    priority = []
    remaining = value50.SMALL
    for c, q in eligible.items():
        group = finance.get(c, {})
        if _paired(q, group):
            remaining -= 1
            if remaining <= 0:
                return []
            continue
        raw = frame.get("quotes", {}).get(c)
        if (
            group.get("value", {}).get("period") == day
            or q.get("source") not in sources17.NAMES
            or not raw
            or raw.get("code") != c
            or raw.get("source") not in sources17.NAMES
            or raw.get("priceConflict")
            or not _close(raw, day, t, False)
        ):
            continue
        current = group.get("report", {}).get("period", "") >= target
        priority.append((not current, -raw["amount"], c))
    return [c for _, _, c in sorted(priority)[:remaining]]


def _supplement(frame, eligible, finance, day, t, token, progress):
    """Single financial worker, concurrent with bars. A rate limit stops the shared endpoint."""
    codes = _missing_values(frame, eligible, finance, day, t)
    added = []
    if codes:
        check(token)
        progress(f"报价估值不足 · 核对 {day} 同日 PE、PB · 最多 {len(codes)} 只")
        try:
            values = value50.fetch(day, codes, token, lambda _, info: progress(info))
        except InterruptedError:
            raise
        except (feeds.FeedError, ValueError, OSError) as exc:
            if any(k in str(exc) for k in ("HTTP 401", "HTTP 403", "HTTP 429", "HTTP 503")):
                progress("估值接口请求受限，本轮停止查询估值和财报")
                return added, True
            progress("未取得一致的收盘估值，仅使用已核实的估值资料")
        else:
            for c, v in values.items():
                if (
                    c in codes
                    and v.get("code") == c
                    and v.get("kind") == "value"
                    and v.get("period") == day
                    and v.get("source") == value50.PROVIDER
                ):
                    finance.setdefault(c, {})["value"] = v
                    added.append(v)
    check(token)
    todo = recommend50.shortlist(eligible, finance, date.fromisoformat(day), limit=COLD_REPORTS)
    if codes and todo and token.wait(0.60):
        raise InterruptedError
    updated = research50.enrich(todo, t, token, progress=progress)
    for c, r in updated.items():
        if r.get("notice") and r["notice"] <= day and r["period"] <= day:
            finance.setdefault(c, {})["report"] = r
            added.append(r)
    return added, getattr(updated, "limited", False)


def calculate(path, frame, cfg, t, simulated, online, token, progress, on_bars=None):
    """An explicit online run may fetch a bounded supplement. All data must match the close date."""
    if simulated:
        t = datetime.fromisoformat(demo.AS_OF)
    day = market50.asof(t)
    online = online and not simulated
    progress("核对收盘日期、持仓与选股范围")
    with research50.read(path) as db:
        got, checks, eligible, excluded, user, finance, series, flows, declined, archive = _local(
            db, frame, t, day, simulated, cfg, token
        )
        segments = recap50.segments(db, got, day, simulated)
        contrasts = {} if simulated else contrast50.calculate(db, day, got, token, clock=t)
    check(token)
    coverage = breadth(got)
    supplemental = []
    limited = False
    if online and eligible:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="sr-close") as pool:
            task = pool.submit(_supplement, frame, eligible, finance, day, t, token, progress)
            fresh = _recent_bars(path, eligible, series, day, token, progress, on_bars)
            supplemental, limited = task.result()
            series.update(fresh)
    check(token)
    progress("计算三个周期的候选及风险")
    traces = {k: {} for k in recommend50.METHODS}
    groups = recommend50.select(eligible, series, finance, flows, trace=traces)
    if online:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="sr-fund") as pool:
            funding = pool.submit(flow50.closing, groups, eligible, flows, day, token, progress)
            supplemental.extend(
                annual50.compare(
                    path, groups, finance, t, day, False, True, token, progress, limited=limited
                )
            )
            collected = funding.result()
    else:
        collected = {}
        annual50.compare(path, groups, finance, t, day, simulated, False, token, progress)
    check(token)
    if collected:
        flows.update(collected)
        for group in groups.values():
            for pick in group["picks"]:
                if pick["code"] in collected:
                    recommend50.add_flow(pick, collected[pick["code"]])
    candidates = set(flow50.candidates(groups))
    target = quality30.report_target(date.fromisoformat(day))
    frame_day = (frame.get("observed") or "")[:10]
    same = bool(
        frame_day and any(r.get("time", "")[:10] == day for r in frame.get("quotes", {}).values())
    )
    scope = dict(
        eligible=len(eligible),
        excluded=excluded,
        **checks,
        series=sum("pct20" in row for row in series.values()),
        reports=sum(finance.get(c, {}).get("report", {}).get("period", "") >= target for c in eligible),
        valuations=sum(finance.get(c, {}).get("value", {}).get("period") == day for c in eligible),
        valuationPairs=sum(_paired(q, finance.get(c, {})) for c, q in eligible.items()),
        flows=len(flows),
        candidateFlows=len(candidates.intersection(flows)),
        candidateCount=len(candidates),
        listed=frame.get("listed", 0) if same else 0,
        complete=same and frame.get("complete", False),
        growth=cfg["growth"],
        tech=cfg["tech"],
        source=frame.get("source", "") if same else "本地资料",
        directoryDay=frame.get("date", "") if same else "",
        target=target,
    )
    if getattr(collected, "gap", "") and scope["candidateFlows"] < scope["candidateCount"]:
        scope["flowGap"] = collected.gap
    r = dict(
        day=day,
        created=stamp(timing.now()),
        demo=simulated,
        online=online,
        market=coverage,
        personal=user,
        segments=segments,
        groups=groups,
        coverage=scope,
        method=recommend50.VERSION,
        rules=recommend50.METHODS,
    )
    progress("保存判断依据与落选原因")
    with research50.read(path) as db:
        evidence58.attach(
            db,
            r,
            finance,
            series,
            flows,
            eligible,
            datetime.fromisoformat(r["created"]) if online else t,
        )
    trail = shortlist58.freeze(r, frame, got, declined, traces, token)
    r["notes"] = _lessons(r)
    if contrasts:
        # Different evidence must not be discarded as an unchanged closing report.
        r["contrastDigest"] = hashlib.sha256(dump(contrasts).encode()).hexdigest()
    return (
        r,
        got,
        dict(reports=supplemental, contrasts=contrasts, flows=list(collected.values()), trail=trail, archive59=archive),
    )


def _digest(report):
    # Repeated identical refreshes should never produce a chain of indistinguishable versions.
    data = {k: v for k, v in report.items() if k not in ("created", "revision")}
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def record(db, report, quotes, *, contrasts=None, trail=None, archive59=None):
    """Append-only day revisions. A refresh with poorer coverage cannot displace a good one."""
    day, n = report["day"], report["market"]["n"]
    digest = _digest(report)
    with db:
        row = db.execute(
            "SELECT revision,n,digest,body FROM closes50 WHERE day=? ORDER BY revision DESC LIMIT 1",
            (day,),
        ).fetchone()
        if row:
            checks = report.get("coverage", {})
            if checks.get("disputes"):
                observations50.flag(db, day, checks["disputes"])
            previous = dict(json.loads(row[3]), revision=row[0])
            width = previous.get("coverage", {}).get("received", row[1])
            if width > checks.get("received", n):
                return previous, "较早记录覆盖更多，已保留"
            if row[2] == digest:
                return previous, "内容没有变化"
        rev = (row[0] + 1) if row else 1
        db.execute(
            "INSERT INTO closes50 VALUES(?,?,?,?,?,?)",
            (day, rev, report["created"], n, digest, dump(report)),
        )
        observations50.store(db, report, quotes)
        if archive59:
            day59.store(db, report, rev, archive59)
        if trail:
            shortlist58.record(db, report, rev, trail)
        if contrasts:
            contrast50.record(db, day, rev, contrasts)
    return dict(report, revision=rev), "已保存复盘" if not row else f"已保留原版并保存第 {rev} 版"


def page(db, x=None):
    x = x or {}
    day = x.get("day")
    if day is not None and not research50._day(day):
        raise ValueError("请选择复盘日期")
    rev = x.get("revision")
    if rev is not None and (type(rev) is not int or not 1 <= rev <= 10**8):
        raise ValueError("请选择有效版本")
    rows = [
        dict(day=d, versions=n)
        for d, n in db.execute(
            "SELECT day,max(revision) FROM closes50 GROUP BY day ORDER BY day DESC LIMIT 260"
        )
    ]
    selected = None
    versions = []
    if rows or day:
        day = day or rows[0]["day"]
        versions = [
            dict(revision=r, created=t, count=n)
            for r, t, n in db.execute(
                "SELECT revision,created,n FROM closes50 WHERE day=? ORDER BY revision DESC LIMIT 100",
                (day,),
            )
        ]
        if versions:
            # A 250-session observation can link to an edition older than the picker window.
            if not any(item["day"] == day for item in rows):
                rows.append(dict(day=day, versions=versions[0]["revision"]))
            rev = rev or versions[0]["revision"]
            row = db.execute(
                "SELECT body FROM closes50 WHERE day=? AND revision=?", (day, rev)
            ).fetchone()
            if row:
                selected = dict(json.loads(row[0]), revision=rev)
                if not any(item["revision"] == rev for item in versions):
                    versions.append(
                        dict(revision=rev, created=selected["created"], count=selected["market"]["n"])
                    )
                observations50.attach(db, selected)
                selected["changes58"] = shortlist58.changes(db, selected)
        if selected is None:
            raise ValueError("还没有这份收盘复盘")
    return dict(
        report=selected,
        days=rows,
        versions=versions,
        methods=selected.get("rules", recommend50.ORIGINAL) if selected else recommend50.METHODS,
    )


def digest(report):
    if not report:
        return {}
    m = report["market"]
    return dict(
        day=report["day"],
        created=report["created"],
        revision=report["revision"],
        n=m["n"],
        trend=m["trend"],
        up=m["up"],
        down=m["down"],
        ratio=m["ratio"],
        eligible=report["coverage"]["eligible"],
        leaders={
            kind: [
                {k: v for k, v in p.items() if k not in ("follow", "windows")}
                for p in group["picks"][:1]
            ]
            for kind, group in report["groups"].items()
        },
        counts={kind: group["total"] for kind, group in report["groups"].items()},
        selected={kind: len(group["picks"]) for kind, group in report["groups"].items()},
    )
