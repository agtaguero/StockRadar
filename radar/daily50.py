"""Close review and dated first-publication evidence. Calculation runs off the Qt thread."""

import hashlib
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time
from statistics import median

from . import (
    demo,
    feeds,
    finance28,
    market50,
    mood,
    quality30,
    recommend50,
    research50,
    sources17,
    timing,
    trading,
)
from .market50 import BENCHMARKS, INDEX, check, dump, pct, stamp, stock
from .research50 import chart_data, history, number

CLOSE = time(15, 5)
COLD_BARS = 18
COLD_REPORTS = 80


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS closes50(
            day TEXT NOT NULL, revision INTEGER NOT NULL, created TEXT NOT NULL, n INTEGER NOT NULL,
            digest TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(day,revision))""")
        db.execute("""CREATE TABLE IF NOT EXISTS tracking50(
            code TEXT PRIMARY KEY, day TEXT NOT NULL, price REAL NOT NULL, source TEXT NOT NULL,
            exDay TEXT NOT NULL)""")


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
    for code in conflict:
        got.pop(code, None)
    return got, len(conflict)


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


def portfolio(db, qs, watch, day):
    holdings = []
    missing = []
    changed = {c for (c,) in db.execute("SELECT DISTINCT code FROM change35 WHERE time>=?", (day,))}
    later = {
        c for (c,) in db.execute("SELECT DISTINCT code FROM change35 WHERE time>?", (day + " 15:00:00",))
    }
    for c, cost, qty in db.execute("SELECT code,cost,qty FROM positions WHERE qty>0"):
        q = qs.get(c)
        if not q or c in later or not number(qty) or not number(cost):
            missing.append(c)
            continue
        ex = q.get("exRight") or mood._exception(q["name"]) == "除权除息"
        holdings.append(
            dict(
                _snapshot(q),
                qty=qty,
                cost=cost,
                value=round(q["price"] * qty, 2),
                floating=None if ex else round((q["price"] - cost) * qty, 2),
                dayPnl=None if ex or c in changed else round((q["price"] - q["prev"]) * qty, 2),
                status="除权待核对" if ex else "当日持仓变动" if c in changed else "",
            )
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
    for n, (c, q) in enumerate(eligible.items()):
        if not n % 80:
            check(token)
        rows = history(db, c, day)
        if not rows:
            continue
        if rows[-1]["date"] == day:
            if mood._fen(rows[-1]["close"]) != mood._fen(q["price"]):
                continue
        elif rows[-1]["date"] == mood._previous(day):
            if mood._fen(rows[-1]["close"]) != mood._fen(q["prev"]):
                continue
            rows.append(dict(date=day, close=q["price"], volume=q["volume"]))
        data = chart_data(rows, day)
        if data:
            out[c] = data
    return out


def _recent_bars(quotes, series, day, token, progress):
    fresh = {}
    todo = [q for c, q in quotes.items() if "pct20" not in series.get(c, {})]
    todo = sorted(todo, key=_score_order)[:COLD_BARS]
    bad = 0
    for i, q in enumerate(todo):
        check(token)
        if i and token.wait(0.40):
            raise InterruptedError
        c = q["code"]
        progress(f"核对波段日线 · {i + 1} / {len(todo)}")
        try:
            rows = feeds.fetch_history(c, 65, include_source=True)
            rows = [b for b in rows if b["date"] <= day]
        except (feeds.FeedError, ValueError, OSError):
            rows = []
        if (
            rows
            and rows[-1]["date"] == day
            and mood._fen(rows[-1]["close"]) == mood._fen(q["price"])
            and (len(rows) < 2 or mood._fen(rows[-2]["close"]) == mood._fen(q["prev"]))
        ):
            fresh[c] = chart_data(rows, day)
            bad = 0
        else:
            bad += 1
        if bad >= 3:
            break
    return fresh


def _local(db, frame, t, day, simulated, cfg, token):
    got, conflicts = _eod(db, frame, t, day, simulated)
    check(token)
    watch = dict(db.execute("SELECT code,group_name FROM watch"))
    blocked = {c for c, v in watch.items() if v == "黑名单"}
    clock = datetime.fromisoformat(day + " 15:00:00")
    halted = quality30.trading_halts(db, list(got), clock)
    eligible, excluded = recommend50.universe(got, cfg, blocked, halted)
    user = portfolio(db, got, watch, day)
    finance = {}
    if simulated:
        for r in finance28._samples():
            if r["kind"] in ("report", "value") and r["period"] <= day:
                finance.setdefault(r["code"], {})[r["kind"]] = r
    else:
        finance = research50.financials(
            db, list(eligible), min(t, clock.replace(hour=23, minute=59, second=59))
        )
    series = _series(db, eligible, day, token)
    flows = research50.flows(db, list(eligible), day)
    return got, conflicts, eligible, excluded, user, finance, series, flows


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


def calculate(path, frame, cfg, t, simulated, online, token, progress):
    """An explicit online run may fetch a bounded supplement. All data must match the close date."""
    if simulated:
        t = datetime.fromisoformat(demo.AS_OF)
    day = market50.asof(t)
    online = online and not simulated
    progress("核对收盘日期、持仓与选股范围")
    with research50.read(path) as db:
        got, conflicts, eligible, excluded, user, finance, series, flows = _local(
            db, frame, t, day, simulated, cfg, token
        )
    check(token)
    coverage = breadth(got)
    supplemental = []
    warmed = {}
    if not simulated:
        with research50.read(path) as db:
            cache = market50.stored(db, "study-close")
            if cache.get("day") == day:
                warmed = cache["entries"]
        for c, item in warmed.items():
            if (
                c in eligible
                and "pct20" not in series.get(c, {})
                and eligible[c]["price"] == item["price"]
            ):
                series[c] = item["series"]
    if online and eligible:
        todo = recommend50.shortlist(eligible, finance, date.fromisoformat(day), limit=COLD_REPORTS)
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="sr-close") as pool:
            task = pool.submit(research50.enrich, todo, t, token, progress=progress)
            fresh = _recent_bars(eligible, series, day, token, progress)
            for c, r in task.result().items():
                if r.get("notice") and r["notice"] <= day and r["period"] <= day:
                    finance.setdefault(c, {})["report"] = r
                    supplemental.append(r)
            series.update(fresh)
            warmed.update(
                {c: dict(price=eligible[c]["price"], series=entry) for c, entry in fresh.items()}
            )
    check(token)
    progress("计算三个周期的候选及风险")
    groups = recommend50.select(eligible, series, finance, flows)
    target = quality30.report_target(date.fromisoformat(day))
    frame_day = (frame.get("observed") or "")[:10]
    same = bool(
        frame_day and any(r.get("time", "")[:10] == day for r in frame.get("quotes", {}).values())
    )
    scope = dict(
        eligible=len(eligible),
        excluded=excluded,
        conflicts=conflicts,
        series=sum("pct20" in row for row in series.values()),
        reports=sum(finance.get(c, {}).get("report", {}).get("period", "") >= target for c in eligible),
        flows=len(flows),
        listed=frame.get("listed", 0) if same else 0,
        complete=same and frame.get("complete", False),
        growth=cfg["growth"],
        tech=cfg["tech"],
        source=frame.get("source", "") if same else "本地资料",
        directoryDay=frame.get("date", "") if same else "",
        target=target,
    )
    r = dict(
        day=day,
        created=stamp(timing.now()),
        demo=simulated,
        online=online,
        market=coverage,
        personal=user,
        groups=groups,
        coverage=scope,
        method=1,
    )
    r["notes"] = _lessons(r)
    return r, got, dict(reports=supplemental, cache=dict(day=day, entries=warmed))


def _digest(report):
    # Repeated identical refreshes should never produce a chain of indistinguishable versions.
    data = {k: v for k, v in report.items() if k not in ("created", "revision")}
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def record(db, report, quotes):
    """Append-only day revisions. A refresh with poorer coverage cannot displace a good one."""
    day, n = report["day"], report["market"]["n"]
    digest = _digest(report)
    with db:
        row = db.execute(
            "SELECT revision,n,digest,body FROM closes50 WHERE day=? ORDER BY revision DESC LIMIT 1",
            (day,),
        ).fetchone()
        if row and (row[1] > n or row[2] == digest):
            return dict(json.loads(row[3]), revision=row[0]), "较早记录覆盖更多，已保留" if row[
                1
            ] > n else "内容没有变化"
        rev = (row[0] + 1) if row else 1
        db.execute(
            "INSERT INTO closes50 VALUES(?,?,?,?,?,?)",
            (day, rev, report["created"], n, digest, dump(report)),
        )
        codes = {c for (c,) in db.execute("SELECT code FROM tracking50")}
        codes.update(p["code"] for group in report["groups"].values() for p in group["picks"])
        data = []
        for c in codes | {INDEX}:
            q = quotes.get(c)
            if not q or q["time"][:10] != day:
                continue
            exday = day if q.get("exRight") or mood._exception(q["name"]) == "除权除息" else ""
            data.append((c, day, q["price"], q["source"], exday))
        db.executemany(
            """INSERT INTO tracking50 VALUES(?,?,?,?,?) ON CONFLICT(code) DO UPDATE SET
                         day=excluded.day,price=excluded.price,source=excluded.source,
                         exDay=max(tracking50.exDay,excluded.exDay)
                         WHERE excluded.day>=tracking50.day""",
            data,
        )
    return dict(report, revision=rev), "已保存复盘" if not row else f"已保留原版并保存第 {rev} 版"


def _reference(db, report):
    """This is a dated price comparison. It is NOT an assumed fill at the closing price."""
    day = report["day"]
    index = next((i for i in report["market"]["indexes"] if i["code"] == INDEX), None)
    current = db.execute("SELECT day,price FROM tracking50 WHERE code=?", (INDEX,)).fetchone()
    for group in report["groups"].values():
        for p in group["picks"]:
            r = db.execute(
                "SELECT day,price,source,exDay FROM tracking50 WHERE code=?", (p["code"],)
            ).fetchone()
            if not r or r[0] <= day:
                continue
            comparable = not (r[3] > day or r[0] <= report["created"][:10])
            bench = (
                100 * (current[1] / index["price"] - 1)
                if (index and current and current[0] == r[0])
                else None
            )
            change = 100 * (r[1] / p["price"] - 1) if comparable else None
            p["follow"] = dict(
                day=r[0],
                source=r[2],
                price=r[1],
                change=round(change, 2) if comparable else None,
                excess=round(change - bench, 2) if comparable and bench is not None else None,
                issue="" if comparable else "曾遇除权或数据早于发布时间",
            )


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
            rev = rev or versions[0]["revision"]
            row = db.execute(
                "SELECT body FROM closes50 WHERE day=? AND revision=?", (day, rev)
            ).fetchone()
            if row:
                selected = dict(json.loads(row[0]), revision=rev)
                _reference(db, selected)
        if selected is None:
            raise ValueError("还没有这份收盘复盘")
    return dict(report=selected, days=rows, versions=versions, methods=recommend50.METHODS)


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
        leaders={kind: group["picks"][:1] for kind, group in report["groups"].items()},
        counts={kind: group["total"] for kind, group in report["groups"].items()},
    )
