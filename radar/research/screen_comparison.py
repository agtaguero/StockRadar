"""Local, retrospective comparison of first completed market screens with their own batches.

The experimental book never reads these results. Closing analysis alone reads the
archived packets. The desktop and report consume only small, versioned summaries.
"""

import json
from collections import Counter
from datetime import datetime
from math import fsum

from radar.backtest import five_sessions as session47
from radar.base import price_rules, timing
from radar.market import snapshots as market50
from radar.market.inputs import obj
from radar.market.snapshots import check, dump
from radar.research import screen_inputs

RULE = (
    "每天只取首次完整的全市场初选，按各股输入报价至当日收盘的涨跌幅等权计算。"
    "每只入围股都与同批未入围均值比较。同批采样时点可能不同，含等待模型的时段。"
    "不计成交、费用和资金分配，不能当作可交易收益。"
)


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS contrast50(
        owner INTEGER NOT NULL, day TEXT NOT NULL, revision INTEGER NOT NULL,
        summary TEXT NOT NULL, batches TEXT NOT NULL,
        PRIMARY KEY(owner,day,revision)) WITHOUT ROWID""")


def _screens(db, day):
    """Find the first *completed* screen for each account, even after a failed first attempt."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence50'").fetchone():
        return
    seen = set()
    for end, key, raw in db.execute(
        """SELECT id,owner,body FROM evidence50
           WHERE kind='coverage' AND time BETWEEN ? AND ? ORDER BY id""",
        (day + " 09:30:00", day + " 15:00:00"),
    ):
        event = obj(raw)
        scan = event.get("scan") or {}
        if (
            isinstance(scan, dict)
            and key not in seen
            and scan.get("completed")
            and scan.get("day") == day
        ):
            seen.add(key)
            yield key, end, scan


def _batches(db, key, end, scan):
    row = db.execute(
        """SELECT id,body FROM evidence50 WHERE owner=? AND id<? AND kind='scan'
           ORDER BY id DESC LIMIT 1""",
        (key, end),
    ).fetchone()
    if not row or not (
        scan["listed"] >= market50.MIN_LIST
        and scan["listed"] * 0.8 <= scan["seen"] == scan["valid"] <= scan["listed"]
        and 1 <= scan["index"] == scan["parts"] <= screen_inputs.MAX_RESEARCH
        and scan["observed"] <= scan["completed"]
    ):
        raise ValueError
    start = obj(row[1])["scan"]
    if any(start[k] != scan[k] for k in ("day", "started", "observed", "parts", "valid", "listed")):
        raise ValueError
    # A failed request has no accepted 'scout' event and cannot supply names.
    number = 0
    for seq, sent, answered, request, answer in db.execute(
        """SELECT a.number,q.time,a.time,q.body,a.body FROM evidence50 a JOIN evidence50 q
           ON q.owner=a.owner AND q.number=a.number AND q.id<a.id AND q.id>?
           WHERE a.owner=? AND a.kind='scout' AND a.id>? AND a.id<? AND q.kind='request'
           ORDER BY a.id""",
        (row[0], key, row[0], end),
    ):
        packet = obj(request)["request"]
        picks = obj(answer)["answer"]["picks"]
        number += 1
        if (
            packet["part"] != number
            or packet["parts"] != scan["parts"]
            or packet["day"] != scan["day"]
            or packet["columns"] not in (list(screen_inputs.COLUMNS), list(screen_inputs.EXTENDED_COLUMNS))
            or any(len(r) != len(packet["columns"]) for r in packet["rows"])
            or not scan["observed"] <= sent <= answered <= scan["completed"]
            or not 1 <= len(packet["rows"]) <= screen_inputs.BATCH_SIZE[1]
            or not 0 <= len(picks) <= packet["limit"] <= screen_inputs.SHORTLIST
            or packet["snapshot"]["observed"] != scan["observed"]
        ):
            raise ValueError
        wanted = {p["code"] for p in picks}
        if len(wanted) != len(picks):
            raise ValueError
        yield number, seq, packet["rows"], wanted
    if number != scan["parts"]:
        raise ValueError


def _closes(db, day, quotes, token, clock):
    confirmed = {}
    # Historical revisions can arrive after midnight. Never validate a different
    # trade date, or a print that would not yet exist when the review started.
    t = min(clock, datetime.fromisoformat(day + " 23:59:59"))
    if str(t.date()) != day:
        return {}, set()
    old = {
        c: (p, prev, ex or bad)
        for c, p, prev, ex, bad in db.execute(
            "SELECT code,price,prev,ex,conflict FROM observations50 WHERE day=?", (day,)
        )
    }
    finalized = dict(db.execute("SELECT code,close FROM bars WHERE date=? AND finalized=1", (day,)))
    conflicts = {
        (c, tick)
        for c, tick in db.execute(
            "SELECT code,stamp FROM conflicts42 WHERE stamp BETWEEN ? AND ?", (day, day + " 23:59:59")
        )
    }
    for i, (c, q) in enumerate(quotes.items()):
        if not i % 100:
            check(token)
        if not market50.stock(c):
            continue
        issue = session47._check(q, t, False, "close")
        if not issue and (
            q["code"] != c
            or q.get("priceConflict")
            or (c, q["time"]) in conflicts
            or c in old
            and old[c] != (q["price"], q["prev"], 0)
            or c in finalized
            and finalized[c] != q["price"]
        ):
            issue = "已存收盘冲突"
        confirmed[c] = (q, issue)
    return confirmed, conflicts


def _average(values):
    return fsum(values) / len(values) if values else None


def _score(db, key, end, scan, confirmed, conflicts, token):
    observed = datetime.fromisoformat(scan["observed"])
    seen = set()
    issues = Counter()
    batches, chosen, reference = [], [], []
    all_selected = 0
    wins = 0
    first, last = None, None
    for number, seq, rows, wanted in _batches(db, key, end, scan):
        check(token)
        picks = []
        peers = []
        for row in rows:
            c, name, clock, price, pct = row[:5]
            tick = scan["day"] + " " + clock
            when = datetime.fromisoformat(tick)
            if (
                not market50.stock(c)
                or c in seen
                or not price_rules.price_fen(price)
                or not 0 <= (observed - when).total_seconds() <= screen_inputs.STALE_SECONDS
                or session47.window(when) != "live"
                or not isinstance(name, str)
            ):
                raise ValueError
            seen.add(c)
            first = min(first or clock, clock)
            last = max(last or clock, clock)
            q, issue = confirmed.get(c, ({}, "缺公开收盘"))
            if not issue and (
                (c, tick) in conflicts
                or not q["low"] <= price <= q["high"]
                or round((price / q["prev"] - 1) * 100, 3) != pct
            ):
                issue = "盘中报价与收盘资料不一致"
            if issue:
                issues[issue] += 1
            rate = None if issue else 100 * (q["price"] / price - 1)
            if c in wanted:
                picks.append(
                    dict(
                        code=c,
                        name=name,
                        at=clock,
                        start=price,
                        rate=rate,
                        issue=issue,
                        close=None if issue else q["price"],
                        source="" if issue else q["source"],
                    )
                )
            elif rate is not None:
                peers.append(rate)
        if len(picks) != len(wanted):
            raise ValueError
        baseline = _average(peers)
        all_selected += len(picks)
        peer_count = len(rows) - len(picks)
        if len(peers) == peer_count and baseline is not None:
            for p in picks:
                if p["rate"] is not None:
                    chosen.append(p["rate"])
                    reference.append(baseline)
                    wins += int(p["rate"] > baseline + 1e-10)
        batches.append(
            dict(
                number=seq,
                part=number,
                peers=peer_count,
                matched=len(peers),
                baseline=baseline if peer_count == len(peers) else None,
                picks=picks,
            )
        )
    if len(seen) != scan["valid"]:
        raise ValueError
    issue = ""
    if issues:
        issue = "有缺失或冲突，暂不比较"
    elif not all_selected:
        issue = "本轮未选出候选"
    elif len(reference) != all_selected:
        issue = "部分入围股缺少同批对照"
    a = _average(chosen) if not issue else None
    b = _average(reference) if not issue else None
    return dict(
        first=first,
        last=last,
        completed=scan["completed"],
        parts=scan["parts"],
        total=len(seen),
        matched=len(seen) - sum(issues.values()),
        issues=dict(issues),
        issue=issue,
        selected=all_selected,
        wins=None if issue else wins,
        picks=a,
        benchmark=b,
        difference=None if issue else round(a - b, 6),
        batches=batches,
    )


def calculate(db, day, quotes, token, *, clock=None):
    results = {}
    clock = clock or timing.now()
    valid = None
    for key, end, scan in _screens(db, day):
        check(token)
        if valid is None:
            valid = _closes(db, day, quotes, token, clock)
        try:
            results[key] = _score(db, key, end, scan, *valid, token)
        except (KeyError, TypeError, AttributeError, ValueError, IndexError, OverflowError):
            results[key] = dict(issue="初选批次或报价无法完整核对", difference=None, batches=[])
    return results


def record(db, day, revision, contrasts):
    for key, row in contrasts.items():
        summary = {k: v for k, v in row.items() if k != "batches"}
        db.execute(
            "INSERT INTO contrast50 VALUES(?,?,?,?,?)",
            (key, day, revision, dump(summary), dump(row["batches"])),
        )


def summary(db, owner):
    rows = [
        dict(obj(raw), day=d, revision=r)
        for d, r, raw in db.execute(
            """SELECT c.day,c.revision,c.summary FROM contrast50 c
          WHERE owner=? AND revision=(SELECT MAX(revision) FROM contrast50
            WHERE owner=c.owner AND day=c.day) ORDER BY day""",
            (owner,),
        )
    ]
    diffs = [r["difference"] for r in rows if r["difference"] is not None]
    return dict(rows=rows, average=_average(diffs), days=len(diffs), rule=RULE)


def detail(db, owner, day, revision):
    if any(type(v) is not int or v <= 0 or v >= 2**53 for v in (owner, revision)) or not isinstance(
        day, str
    ):
        raise ValueError("请选择初选日期与复盘版本")
    row = db.execute(
        "SELECT summary,batches FROM contrast50 WHERE owner=? AND day=? AND revision=?",
        (owner, day, revision),
    ).fetchone()
    if not row:
        raise ValueError("未找到本轮对应的初选对照")
    return dict(day=day, revision=revision, summary=obj(row[0]), batches=json.loads(row[1]), rule=RULE)
