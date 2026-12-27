"""Append-only selection trail. No historical reason is reconstructed with today's data."""

import hashlib
import json
import zlib
from collections import Counter

from radar.market import inputs as research50
from radar.market import snapshots as market50
from radar.research import selection as recommend50

PAGE = 15
MAX_BYTES = 16 * 1024 * 1024
STAGES = {
    "picked": "已入选",
    "reserve": "达标未入围",
    "score": "评分不足",
    "rule": "未达到条件",
    "missing": "缺少资料",
    "outside": "范围或交易限制",
    "unpriced": "无有效收盘",
}
KINDS = tuple(recommend50.METHODS)


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS shortlist58(
        day TEXT NOT NULL, revision INTEGER NOT NULL, kind TEXT NOT NULL,
        digest TEXT NOT NULL, body BLOB NOT NULL,
        PRIMARY KEY(day,revision,kind)) WITHOUT ROWID""")


def _pack(rows):
    body = market50.dump(rows).encode()
    if len(body) > MAX_BYTES:
        raise ValueError("逐股筛选记录过大，请核对股票名称与代码")
    return hashlib.sha256(body).hexdigest(), zlib.compress(body, 3)


def _decode(digest, blob):
    decoder = zlib.decompressobj()
    data = decoder.decompress(blob, MAX_BYTES + 1)
    if (
        not decoder.eof
        or len(data) > MAX_BYTES
        or decoder.unused_data
        or hashlib.sha256(data).hexdigest() != digest
    ):
        raise ValueError("当时逐股筛选记录不完整，已保留原始名单")
    return json.loads(data)


def freeze(report, frame, quotes, declined, traces, token):
    """Store only input identities, actual first failure, rank, score and source."""
    omitted = {}
    day = report["day"]
    for c, q in frame.get("noTrades", {}).items():
        if c not in quotes and market50.stock(c) and (q.get("time") or "")[:10] == day:
            omitted[c] = [
                c,
                q.get("name") or c,
                "unpriced",
                "当日记录为无成交",
                None,
                None,
                q.get("source", ""),
            ]
    scope = report["coverage"]
    for c in set(scope.get("disputes", [])) | set(scope.get("conflictCodes", [])):
        if market50.stock(c) and c not in quotes:
            q = frame.get("quotes", {}).get(c, {})
            omitted[c] = [c, q.get("name") or c, "unpriced", "当日收盘记录有冲突", None, None, ""]
    for c, reason in declined.items():
        q = quotes[c]
        omitted[c] = [c, q["name"], "outside", reason, None, None, q["source"]]
    packed = {}
    for kind, checks in traces.items():
        market50.check(token)
        rows = list(omitted.values())
        rows.extend([c, quotes[c]["name"], *v, quotes[c]["source"]] for c, v in checks.items())
        order = {k: i for i, k in enumerate(STAGES)}
        rows.sort(key=lambda v: (order[v[2]], v[5] or 10**6, -(v[4] or 0), v[0]))
        packed[kind] = _pack(rows)
        report["groups"][kind]["audit"] = dict(
            count=len(rows), byStage=dict(Counter(r[2] for r in rows)), digest=packed[kind][0]
        )
    return packed


def record(db, report, revision, archive):
    for kind, (digest, blob) in archive.items():
        if digest != report["groups"][kind]["audit"]["digest"]:
            raise ValueError("名单和逐股筛选记录版本不一致")
        db.execute(
            "INSERT INTO shortlist58 VALUES(?,?,?,?,?)", (report["day"], revision, kind, digest, blob)
        )


def changes(db, current):
    """Prefer that day's first edition, otherwise compare the previous archived close.

    Do not compare the first edition to a correction made after it was published.
    """
    day = current["day"]
    if current["revision"] > 1:
        row = db.execute(
            "SELECT day,revision,body FROM closes50 WHERE day=? AND revision=1", (day,)
        ).fetchone()
    else:
        row = db.execute(
            """SELECT day,revision,body FROM closes50 WHERE day<? AND created<=?
                          ORDER BY day DESC,revision DESC LIMIT 1""",
            (day, current["created"]),
        ).fetchone()
    if not row:
        return {}
    prior = json.loads(row[2])
    keys = ("growth", "tech", "listed", "eligible", "target")
    before = prior.get("coverage", {})
    after = current.get("coverage", {})
    changed = [k for k in keys if before.get(k) != after.get(k)]
    out = {}
    for k in KINDS:
        first = {r["code"]: r for r in prior.get("groups", {}).get(k, {}).get("picks", [])}
        last = {r["code"]: r for r in current.get("groups", {}).get(k, {}).get("picks", [])}

        def label(r):
            return dict(name=r.get("name") or r["code"], code=r["code"], grade=r.get("grade"))

        out[k] = dict(
            added=[label(r) for c, r in last.items() if c not in first],
            left=[label(r) for c, r in first.items() if c not in last],
            kept=len(first.keys() & last.keys()),
        )
    return dict(
        day=row[0],
        revision=row[1],
        groups=out,
        changed=changed,
        previous={k: before.get(k) for k in keys},
        method=prior.get("method", 1),
    )


def page(db, x):
    d, rev, k = x.get("day"), x.get("revision"), x.get("kind")
    term, stage, offset = x.get("term", ""), x.get("stage", "all"), x.get("page", 0)
    if (
        not isinstance(d, str)
        or not research50._day(d)
        or type(rev) is not int
        or not 1 <= rev <= 10**8
        or k not in KINDS
        or type(offset) is not int
        or offset < 0
        or stage not in ("all", *STAGES)
        or not isinstance(term, str)
        or len(term) > 50
    ):
        raise ValueError("请核对所选的收盘版本和筛选条件")
    record = db.execute(
        "SELECT digest,body FROM shortlist58 WHERE day=? AND revision=? AND kind=?", (d, rev, k)
    ).fetchone()
    if not record:
        raise ValueError("此版没有逐股记录。可以核对原名单，不能用今天的资料反推落选原因")
    term = term.strip()
    items = [
        r
        for r in _decode(*record)
        if (stage == "all" or r[2] == stage)
        and (not term or term.lower() in r[0] or term.lower() in r[1].lower())
    ]
    n = len(items)
    pages = max(1, (n + PAGE - 1) // PAGE)
    p = min(offset, pages - 1)
    fields = ("code", "name", "stage", "reason", "grade", "rank", "source")
    return dict(
        day=d,
        revision=rev,
        kind=k,
        stages=STAGES,
        total=n,
        page=p,
        pages=pages,
        stage=stage,
        term=term,
        items=[dict(zip(fields, r, strict=True)) for r in items[p * PAGE : (p + 1) * PAGE]],
    )
