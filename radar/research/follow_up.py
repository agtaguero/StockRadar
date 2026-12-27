"""Review the last 60 matured recommendation dates without selecting a winning revision."""

import json
from datetime import date
from statistics import fmean, median

from radar.base import sessions as trading
from radar.market import close_series as observations50
from radar.market import inputs as research50
from radar.market.snapshots import INDEX, check
from radar.research import selection as recommend50

WINDOW = 60


def duration(x):
    n = x.get("n")
    if type(n) is not int or n not in observations50.DURATIONS:
        raise ValueError("请选择一个有效的观察期")
    return n


def _sessions(first, through, n):
    """Ascending, verified, including missing records. Never silently skip a holiday year."""
    at = date.fromisoformat(through)
    days = []
    while str(at) >= first and len(days) < WINDOW + n and trading.automatic(at):
        days.append(str(at))
        at = trading.previous_session(at)
    return days[::-1]


def _pending(db, days, n):
    present = {
        r[0]
        for r in db.execute(
            "SELECT DISTINCT day FROM closes50 WHERE day>=?", (days[-min(len(days), n)],)
        )
    }
    count = 0
    first = ""
    for d in days[-n:]:
        if d in present:
            count += 1
            if not first:
                first = d
    future = observations50._sessions(first) if first else []
    return dict(n=count, start=first, end=future[n - 1] if len(future) >= n else "")


def _as_published(db, day, following):
    """Compare one occasion per category and date. The rule is independent of subsequent returns."""
    before = following + " 09:30:00"
    lower = day + " 15:00:00"
    rev = 0
    latest = ""
    issue = "缺当日复盘"
    for k, made in db.execute(
        "SELECT revision,created FROM closes50 WHERE day=? ORDER BY revision", (day,)
    ):
        if made < latest or made < lower:
            issue = "保存时点异常"
            break
        if made >= before:
            issue = "次日开盘前未发布"
            break
        rev, latest = k, made
    if not rev:
        return None, None, issue
    raw = db.execute("SELECT body FROM closes50 WHERE day=? AND revision=?", (day, rev)).fetchone()
    row = json.loads(raw[0])
    if row["day"] != day or row["created"] != latest:
        return None, None, "记录信息不一致"
    return rev, row, ""


def _end(batch, c, p, days):
    start, end = days[0], days[-1]
    return observations50._changes(
        batch[c], days[1:], start, p, end, False, index=c == INDEX, final_only=True
    )[end]


def _dated(db, days, token):
    day, end = days[0], days[-1]
    revision, published, issue = _as_published(db, day, days[1])
    result = dict(
        day=day,
        end=end,
        revision=revision,
        created="",
        benchmark=None,
        status=issue,
        benchmarkIssue="",
        groups={},
    )
    if not published:
        return result
    result["created"] = published["created"]
    result["method"] = published.get("method", 1)
    if not published["market"]["n"]:
        result["status"] = "无有效收盘"
        return result
    idx = next((r for r in published["market"]["indexes"] if r["code"] == INDEX), {})
    batch = observations50.tapes(db, published, end)
    bench = _end(batch, INDEX, idx.get("price"), days)
    result.update(benchmark=bench["change"], benchmarkIssue=bench["issue"])
    values = {}
    for kind in recommend50.METHODS:
        check(token)
        names = published["groups"].get(kind, {}).get("picks", [])
        record = dict(codes=[p["code"] for p in names], change=None, excess=None, issue="", valid=0)
        result["groups"][kind] = record
        if not names:
            record["issue"] = "当日无候选"
            continue
        if len(set(record["codes"])) != len(names):
            record["issue"] = "候选代码重复"
            continue
        matched = []
        for p in names:
            key = (p["code"], p["price"])
            if key not in values:
                values[key] = _end(batch, *key, days)
            hit = values[key]
            if hit["issue"]:
                if not record["issue"]:
                    record["issue"] = p["code"] + " · " + hit["issue"]
            else:
                matched.append(hit["change"])
        record["valid"] = len(matched)
        if len(matched) == len(names):
            value = fmean(matched)
            record["change"] = value
            if bench["change"] is not None:
                record["excess"] = value - bench["change"]
    return result


def _mean(values):
    return round(fmean(values), 2) if values else None


def _summary(rows, kind):
    listed = [row["groups"][kind] for row in rows if not row["status"]]
    active = [g for g in listed if g["codes"]]
    complete = [g for g in active if g["change"] is not None]
    changes = [g["change"] for g in complete]
    pairs = [g["excess"] for g in complete if g["excess"] is not None]
    return dict(
        days=len(active),
        blank=len(listed) - len(active),
        complete=len(changes),
        paired=len(pairs),
        codes=len({c for g in active for c in g["codes"]}),
        appearances=sum(len(g["codes"]) for g in active),
        average=_mean(changes),
        median=round(median(changes), 2) if changes else None,
        worst=round(min(changes), 2) if changes else None,
        best=round(max(changes), 2) if changes else None,
        positive=sum(c > 1e-9 for c in changes),
        above=sum(v > 1e-9 for v in pairs),
        excess=_mean(pairs),
    )


def revision(db):
    return db.execute("SELECT max(rowid) FROM closes50").fetchone()[0]


def analyze(db, n, token):
    check(token)
    before = revision(db)
    first, through = db.execute("SELECT min(day),max(day) FROM closes50").fetchone()
    if not first:
        raise ValueError("请先保存一份收盘复盘")
    days = _sessions(first, through, n)
    if not days:
        raise ValueError("最近收盘日的交易日历未核验，请先核对日历")
    pending = _pending(db, days, n)
    rows = []
    for i in range(len(days) - n - 1, -1, -1):
        check(token)
        rows.append(_dated(db, days[i : i + n + 1], token))
    if revision(db) != before:
        raise ValueError("复盘数据刚刚发生变化，请重新统计")
    groups = {k: _summary(rows, k) for k in recommend50.METHODS}
    for r in rows:
        if r["benchmark"] is not None:
            r["benchmark"] = round(r["benchmark"], 2)
        for item in r["groups"].values():
            for key in ("change", "excess"):
                if item[key] is not None:
                    item[key] = round(item[key], 2)
    return dict(
        n=n,
        through=through,
        pending=pending,
        window=WINDOW,
        groups=groups,
        unavailable=sum(bool(r["status"]) for r in rows),
        methods=sorted({r["method"] for r in rows if r.get("method") and not r["status"]}),
        rows=rows,
    )


def calculate(path, n, token):
    with research50.read(path) as db:
        return analyze(db, n, token)
