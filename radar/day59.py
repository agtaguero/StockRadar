"""Per-revision personal close evidence. The overview stays small even with thousands of symbols."""

import hashlib
import json
from datetime import date

SIZE = 16
KEYS = ("watch", "holdings", "trades")


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS day59(
        day TEXT NOT NULL,revision INTEGER NOT NULL,part TEXT NOT NULL,
        page INTEGER NOT NULL,total INTEGER NOT NULL,body TEXT NOT NULL,
        PRIMARY KEY(day,revision,part,page))""")


def pack(detail):
    pages = []
    digest = hashlib.sha256()
    for name in KEYS:
        items = detail[name]
        digest.update(name.encode())
        for start in range(0, max(1, len(items)), SIZE):
            raw = json.dumps(
                items[start : start + SIZE],
                ensure_ascii=False,
                sort_keys=True,
                allow_nan=False,
                separators=(",", ":"),
            )
            pages.append((name, start // SIZE, len(items), raw))
            digest.update(raw.encode())
    return dict(digest=digest.hexdigest(), pages=pages)


def store(db, report, revision, archive):
    if report["personal"].get("detail59") != archive["digest"]:
        raise ValueError("个人复盘与收盘版本不一致")
    db.executemany(
        "INSERT INTO day59 VALUES(?,?,?,?,?,?)",
        ((report["day"], revision, *r) for r in archive["pages"]),
    )


def page(db, x):
    day, rev, tab, p = x.get("day"), x.get("revision"), x.get("tab"), x.get("page", 0)
    if not (
        isinstance(day, str)
        and len(day) == 10
        and str(date.fromisoformat(day)) == day
        and type(rev) is int
        and 0 < rev < 2**53
        and tab in KEYS
        and type(p) is int
        and 0 <= p < 2**31
    ):
        raise ValueError("请检查日期、版本与页码")
    row = db.execute(
        "SELECT total,body FROM day59 WHERE day=? AND revision=? AND part=? AND page=?",
        (day, rev, tab, p),
    ).fetchone()
    if not row:
        raise ValueError("该版没有这页明细，不使用现在的自选和持仓补写过去的记录")
    n, body = row
    return dict(
        day=day,
        revision=rev,
        tab=tab,
        page=p,
        pages=max(1, (n + SIZE - 1) // SIZE),
        total=n,
        rows=json.loads(body),
    )
