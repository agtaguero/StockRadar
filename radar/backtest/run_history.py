"""Versioned backtests and opt-in, on-device post-close follows.

A follow can begin only at a future close. Each received vintage is frozen.
Never replace the prior paper record if any earlier decision changes.
"""

import json
import zlib
from datetime import date, timedelta

from radar.backtest import portfolio_book as book54
from radar.base import sessions as trading
from radar.base import timing
from radar.market import alert_records
from radar.strategy import versions as strategy54

OPERATIONS = {"runs54", "inspectRun54", "follow54", "stopFollow54"}
LIMIT = 24 * 1024 * 1024


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS runs54(
        id INTEGER PRIMARY KEY, strategy INTEGER NOT NULL, kind TEXT NOT NULL, created TEXT NOT NULL,
        summary TEXT NOT NULL, body BLOB NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS follows54(
        id INTEGER PRIMARY KEY, strategy INTEGER NOT NULL, kind TEXT NOT NULL, created TEXT NOT NULL,
        start TEXT NOT NULL, finish TEXT NOT NULL, active INTEGER NOT NULL, last TEXT NOT NULL DEFAULT '',
        run INTEGER, note TEXT NOT NULL, stamps TEXT NOT NULL DEFAULT '{}',retry TEXT NOT NULL DEFAULT '')""")


def pack(value):
    raw = strategy54.canonical(value).encode()
    if len(raw) > LIMIT:
        raise ValueError("结果超过 24 MB，请缩短区间或减少调仓次数")
    return zlib.compress(raw, 3)


def unpack(blob):
    decoder = zlib.decompressobj()
    data = decoder.decompress(blob, LIMIT + 1)
    if not decoder.eof or len(data) > LIMIT or decoder.unused_data:
        raise ValueError("记录大小或压缩格式异常")
    return json.loads(data)


def recent(db):
    return [
        dict(json.loads(v), id=k, kind=kind, created=t, strategy=s)
        for k, s, kind, t, v in db.execute(
            "SELECT id,strategy,kind,created,summary FROM runs54 ORDER BY id DESC LIMIT 120"
        )
    ]


def load(db, key):
    if type(key) is int and key > 0:
        r = db.execute("SELECT body FROM runs54 WHERE id=?", (key,)).fetchone()
        if r:
            return unpack(r[0])
    raise ValueError("未找到这次历史验证记录")


def table(value, tab="orders", page=0):
    if (
        tab not in ("orders", "trades", "decisions", "holdings", "curve", "actions")
        or type(page) is not int
        or page < 0
    ):
        raise ValueError("请选择检查项目与正确页码")
    size = 12
    rows = value[tab]
    pages = max(1, (len(rows) + size - 1) // size)
    page = min(page, pages - 1)
    end = len(rows) - page * size
    return dict(
        page=page,
        pages=pages,
        count=len(rows),
        tab=tab,
        items=list(reversed(rows[max(0, end - size) : end])),
    )


def overview(v):
    return dict(
        meta=v["meta"],
        spec=v["spec"],
        identity=v["identity"],
        metrics=v["metrics"],
        ready=v["ready"],
        curve=v["curve"],
        ledger=table(v),
    )


def prefix(raw, until):
    return strategy54.digest(
        {
            k: [r for r in raw[k] if r[field] <= until]
            for k, field in (
                ("curve", "date"),
                ("decisions", "day"),
                ("orders", "date"),
                ("trades", "exit"),
            )
        }
    )


def compute(data, x):
    run = book54.validate_run(data, x)
    if x.get("older"):
        old = load(data.db, x["older"])
        last = old["meta"]["last"]
        if prefix(old, last) != prefix(run, last):
            raise ValueError("先前虚拟账本的依据发生变化，已保留旧记录，未改写历史")
    return dict(**overview(run), _blob=pack(run))


def save(db, raw, kind):
    meta = raw["meta"]
    summary = dict(
        first=meta["first"],
        last=meta["last"],
        basis=meta["basis"],
        scope=meta["scope"],
        name=raw["spec"]["name"],
        version=raw["identity"]["revision"],
        fingerprint=raw["identity"]["fingerprint"],
        metrics=raw["metrics"],
    )
    return db.execute(
        "INSERT INTO runs54(strategy,kind,created,summary,body) VALUES(?,?,?,?,?)",
        (
            raw["identity"]["id"],
            kind,
            timing.now().isoformat(" ", timespec="seconds"),
            strategy54.canonical(summary),
            raw["_blob"],
        ),
    ).lastrowid


def follows(db):
    return [
        dict(r)
        for r in db.execute("""SELECT f.id,f.strategy,f.kind,f.created,f.start,f.finish,f.active,
        f.last,f.run,f.note,s.name,s.revision FROM follows54 f JOIN strategy54 s ON s.id=f.strategy
        ORDER BY f.active DESC, f.id DESC LIMIT 40""")
    ]


def subscribe(db, x, t):
    r = strategy54.load(db, x.get("id"))
    kind = x.get("kind")
    if kind not in ("paper", "remind") or x.get("confirm") is not True:
        raise ValueError("请确认仅在本机启用收盘提醒或模拟账户")
    days = x.get("days", 5)
    if type(days) is not int or days not in (5, 10, 20):
        raise ValueError("请选择 5、10 或 20 个交易日")
    active = [v for v in follows(db) if v["active"]]
    if len(active) >= 8 or any(v["strategy"] == r["id"] and v["kind"] == kind for v in active):
        raise ValueError("请勿重复启用，同时最多跟踪 8 项")
    day = t.date()
    if not trading.is_session(day) or t.hour >= 15:
        day = trading.next_session(day)
    finish = day
    for _ in range(days - 1):
        finish = trading.next_session(finish)
    with db:
        return db.execute(
            """INSERT INTO follows54(strategy,kind,created,start,finish,active,note)
          VALUES(?,?,?,?,?,1,?)""",
            (
                r["id"],
                kind,
                t.isoformat(" ", timespec="seconds"),
                str(day),
                str(finish),
                "等待启用后的第一个收盘",
            ),
        ).lastrowid


def due(core, t):
    if core.mode != "live":
        return
    clock = t.isoformat(" ", timespec="microseconds")
    day = t.date()
    if not trading.is_session(day) or t.hour < 15:
        day = trading.previous_session(day)
    tasks = core.db.rows(
        "SELECT * FROM follows54 WHERE active=1 AND start<=? AND last<? AND retry<=? ORDER BY last,id",
        (str(day), str(day), clock),
    )
    for row in tasks:
        # Catch up one session per poll. Never skip a missing opening in a paper book.
        item = dict(row)
        target = (
            str(trading.next_session(date.fromisoformat(item["last"])))
            if item["last"]
            else item["start"]
        )
        if target > item["finish"]:
            continue
        params = core.db.read(
            strategy54.prepare,
            dict(
                id=item["strategy"],
                start=item["start"] if item["kind"] == "paper" else target,
                end=target,
            ),
            strict=True,
        )
        stamps = json.loads(item["stamps"])
        stamps[target] = min(clock, target + " " + params["cutoff"] + ":59.999999")
        params.update(forward=True, stamps=stamps, follow=item["id"], older=item["run"])
        return item["kind"], params


def reminder(data, x):
    r = strategy54.scan(data, x)
    if not r["members"] or not any(
        v["score"] is not None and v["coverage"] >= r["spec"]["minCoverage"] for v in r["rows"]
    ):
        raise ValueError("等待收盘档案或足够的可评分样本")
    rows = [dict(code=v["code"], name=v["name"], score=v["score"]) for v in r["rows"] if v["picked"]]
    return dict(picks=rows)


def complete(db, x, raw, error=""):
    record = db.execute("SELECT * FROM follows54 WHERE id=? AND active=1", (x["follow"],)).fetchone()
    if not record or record["last"] >= x["end"]:
        return []
    alerts = []
    with db:
        if error:
            # A failed task must not starve later subscriptions, or duplicate alerts.
            retry = (timing.now() + timedelta(minutes=5)).isoformat(" ", timespec="seconds")
            db.execute(
                "UPDATE follows54 SET note=?,retry=? WHERE id=?", (error[:180], retry, x["follow"])
            )
            return []
        kind = record["kind"]
        run = None
        if kind == "paper":
            if not raw["ledger"] or x["end"] in raw["meta"]["missing"]:
                raise ValueError("等待收盘资料，本次不改虚拟账本")
            run = save(db, raw, "paper")
            note = f"虚拟净值 {raw['metrics']['ending']:.2f} 元 · 成交 {raw['metrics']['filled']} 笔"
        else:
            note = f"当日入选 {len(raw['picks'])} 只"
            for picked in raw["picks"]:
                text = f"{x['end']} · {x['strategy']['name']} v{x['identity']['revision']} 入选 · {picked['name']} {picked['code']} · {picked['score']:.2f} 分"
                alerts.append(dict(code=picked["code"], message=text))
                alert_records.append(
                    db, picked["code"], timing.now().isoformat(" ", timespec="seconds"), text
                )
        db.execute(
            "UPDATE follows54 SET last=?,active=?,run=?,note=?,stamps=? WHERE id=?",
            (
                x["end"],
                int(x["end"] < record["finish"]),
                run,
                note,
                strategy54.canonical(x["stamps"]),
                x["follow"],
            ),
        )
    return alerts


def request(core, op, x):
    if op == "inspectRun54":
        value = core.db.read(load, x.get("id"))
        if x.get("tab"):
            return table(value, x["tab"], x.get("page", 0))
        return dict(**overview(value), runId=x["id"])
    if op == "follow54":
        if core.mode != "live":
            raise ValueError("示例库没有后续交易日，请在联网库启用收盘跟踪")
        core.db.run(subscribe, x, timing.now())
    if op == "stopFollow54":
        if type(x.get("follow")) is not int:
            raise ValueError("请选择跟踪项目")
        with core.db.writing() as db:
            db.execute(
                "UPDATE follows54 SET active=0,note='已手动结束' WHERE id=? AND active=1", (x["follow"],)
            )
    return dict(runs=core.db.read(recent), follows=core.db.read(follows))
