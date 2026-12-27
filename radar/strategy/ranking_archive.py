"""Immutable close-day snapshots for the multi-strategy scanner."""

import json
import re
import zlib
from collections import Counter
from copy import deepcopy
from datetime import date, datetime

from radar.base.sessions import is_session

_STATES = ("条件满足", "等待确认", "持续观察", "风险升高", "数据不足")
_FINISHED = {"scored", "filtered", "excluded", "short", "suspended"}
_ORDER = "picked DESC, score DESC, code, strategy"
_BLOCK = 96  # Signals per independently compressed JSON Lines block.


def setup(db):
    """Keep earlier versions' reports and archives independent."""
    db.execute("""CREATE TABLE IF NOT EXISTS journal15_days (
        id INTEGER PRIMARY KEY, day TEXT NOT NULL UNIQUE, metadata TEXT NOT NULL,
        block_size INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS journal15_members (
        day_id INTEGER NOT NULL REFERENCES journal15_days(id),
        code INTEGER NOT NULL, state TEXT NOT NULL,
        PRIMARY KEY (day_id, code)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS journal15_blocks (
        day_id INTEGER NOT NULL REFERENCES journal15_days(id),
        block INTEGER NOT NULL, evidence BLOB NOT NULL,
        PRIMARY KEY (day_id, block))""")
    # Keep the hot, sortable columns small. Strategy and status are offsets into
    # the frozen day's own label lists. The full original record is in evidence.
    db.execute("""CREATE TABLE IF NOT EXISTS journal15_signals (
        day_id INTEGER NOT NULL, code INTEGER NOT NULL, strategy INTEGER NOT NULL,
        status INTEGER NOT NULL, picked INTEGER NOT NULL, score INTEGER, seq INTEGER NOT NULL,
        PRIMARY KEY (day_id, code, strategy),
        FOREIGN KEY (day_id, code) REFERENCES journal15_members(day_id, code)) WITHOUT ROWID""")
    db.execute(f"""CREATE INDEX IF NOT EXISTS journal15_results
        ON journal15_signals(day_id, {_ORDER}, status, seq)""")
    db.execute("""CREATE INDEX IF NOT EXISTS journal15_strategy
        ON journal15_signals(day_id, strategy, status, picked DESC, score DESC, code, seq)""")


def exists(db, day):
    return db.execute("SELECT 1 FROM journal15_days WHERE day=?", (day,)).fetchone() is not None


def _dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _summary(day, metadata):
    close = date.fromisoformat(day)
    info = deepcopy(metadata)
    universe = info.pop("universe", None)
    strategies = info.get("strategies")
    if (
        close.isoformat() != day
        or not is_session(close)
        or info.get("date", day) != day
        or info.get("complete") is not True
        or info.get("status", "complete") != "complete"
        or info.get("failed")
        or not info.get("listed", True)
        or not info.get("version")
        or not isinstance(universe, dict)
        or not universe
        or not isinstance(strategies, list)
        or not strategies
        or any(not isinstance(s, str) or not s.strip() for s in strategies)
        or len(set(strategies)) != len(strategies)
        or not isinstance(info.get("weights"), dict)
        or any(type(v) is not int or v < 0 for v in info["weights"].values())
        or sum(info["weights"].values()) != 100
        or type(info.get("minScore")) is not int
        or not 0 <= info["minScore"] <= 100
        or not isinstance(info.get("growth"), bool)
        or not isinstance(info.get("tech"), bool)
    ):
        raise ValueError("多策略归档需要完整的收盘扫描、策略版本、筛选条件和权重")
    for code, state in universe.items():
        if not isinstance(code, str) or not re.fullmatch("[0-9]{6}", code) or state not in _FINISHED:
            raise ValueError("股票清单无效或仍有未完成的代码")
    scope = Counter(universe.values())
    if scope["scored"] != info.get("scored") or any(
        info.get(k, len(universe)) != len(universe) for k in ("total", "done")
    ):
        raise ValueError("清单范围与已评分股票数不符")
    info.update(
        date=day,
        total=len(universe),
        scope=scope,
        signals=scope["scored"] * len(strategies),
        statuses=list(_STATES),
        states=Counter(),
        picked=0,
        available=0,
    )
    return info, universe


def _check_quote(day, signal):
    name, price, time = signal.get("name"), signal.get("price"), signal.get("time")
    if not isinstance(time, str) or len(time) != 19:
        raise ValueError("缺少收盘报价时间")
    stamp = datetime.fromisoformat(time)
    if (
        not isinstance(name, str)
        or not name.strip()
        or type(price) not in (int, float)
        or not 0 < price <= 1e16
        or stamp.tzinfo is not None
        or stamp.isoformat(" ") != time
        or stamp.hour < 15
        or stamp.date().isoformat() != day
    ):
        raise ValueError("缺少同日有效收盘报价")
    return name, price, time


def _check_evidence(s, info):
    weights, parts = info["weights"], s.get("parts")
    if (
        s.get("weights") != weights
        or not isinstance(parts, dict)
        or parts.keys() != weights.keys()
        or s.get("coverage") != sum(w for name, w in weights.items() if parts[name] is not None)
        or not isinstance(s.get("trigger"), str)
        or not isinstance(s.get("reasons"), list)
        or not isinstance(s.get("risks"), list)
        or (not s["available"] and not s.get("missing"))
    ):
        raise ValueError("信号缺少当日依据，或有效权重与分项评分不一致")


def _prepare(signals, info, universe):
    """Consume the iterator once, before taking the database write lock."""
    strategies = {s: i for i, s in enumerate(info["strategies"])}
    seen, quotes = {}, {}
    rows, blocks, lines = [], [], []
    for seq, s in enumerate(signals):
        code, strategy = s.get("code"), strategies.get(s.get("strategy"))
        if universe.get(code) != "scored" or strategy is None:
            raise ValueError("信号不在当天评分清单或策略范围内")
        if seen.get(code, 0) & (1 << strategy):
            raise ValueError("同一股票和策略存在重复信号")
        seen[code] = seen.get(code, 0) | (1 << strategy)
        if code not in quotes:
            quotes[code] = _check_quote(info["date"], s)
        elif quotes[code] != (s.get("name"), s.get("price"), s.get("time")):
            raise ValueError("同一股票的收盘报价不一致")
        score, status, picked = s.get("score"), s.get("status"), s.get("picked")
        if (
            "score" not in s
            or (score is not None and (type(score) is not int or not 0 <= score <= 100))
            or s.get("available") is not (score is not None)
            or status not in _STATES
            or (status == "数据不足") != (score is None)
            or type(picked) is not bool
            or (picked and (score is None or score < info["minScore"]))
            or s.get("threshold", info["minScore"]) != info["minScore"]
        ):
            raise ValueError("信号的评分、状态、入选标记或门槛不一致")
        _check_evidence(s, info)
        info["states"][status] += 1
        info["picked"] += picked
        info["available"] += s["available"]
        rows.append((int(code), strategy, _STATES.index(status), picked, score, seq))
        lines.append(_dump(s).encode())
        if len(lines) == _BLOCK:
            blocks.append(zlib.compress(b"\n".join(lines)))
            lines.clear()
    if len(rows) != info["signals"]:
        raise ValueError("每只已评分股票须保留所有策略的信号，包括数据不足的记录")
    if lines:
        blocks.append(zlib.compress(b"\n".join(lines)))
    return rows, blocks


def freeze(db, day, signals, metadata, *, on_publish=None):
    """Publish the full first scan atomically. A repeated date leaves its iterator untouched."""
    if exists(db, day):
        return False
    info, universe = _summary(day, metadata)
    rows, blocks = _prepare(signals, info, universe)
    # A concurrent publisher may have finished while the strategies ran. Claim
    # the date and insert all the evidence under one (possibly nested) savepoint.
    db.execute("SAVEPOINT journal15_publish")
    try:
        cursor = db.execute(
            """INSERT INTO journal15_days(day, metadata, block_size) VALUES (?,?,?)
               ON CONFLICT(day) DO NOTHING""",
            (day, _dump(info), _BLOCK),
        )
        inserted = bool(cursor.rowcount)
        if inserted:
            key = cursor.lastrowid
            db.executemany(
                "INSERT INTO journal15_members VALUES (?,?,?)",
                ((key, int(code), state) for code, state in universe.items()),
            )
            db.executemany(
                "INSERT INTO journal15_blocks VALUES (?,?,?)",
                ((key, i, blob) for i, blob in enumerate(blocks)),
            )
            db.executemany(
                "INSERT INTO journal15_signals VALUES (?,?,?,?,?,?,?)", ((key, *r) for r in rows)
            )
            if on_publish:
                on_publish()
        db.execute("RELEASE journal15_publish")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK TO journal15_publish")
            db.execute("RELEASE journal15_publish")
        raise
    return inserted


def _filters(params, latest):
    code = str(params.get("code", "")).strip()
    if not re.fullmatch("[0-9]{0,6}", code):
        raise ValueError("请输入最多六位股票代码")
    picked = params.get("picked", "")
    if picked not in ("", "0", "1", 0, 1):
        raise ValueError("入选条件无效")
    return dict(
        date=params.get("date") or latest,
        strategy=params.get("strategy", ""),
        status=params.get("status", ""),
        picked="" if picked == "" else str(int(picked)),
        code=code,
        page=max(1, int(params.get("page", 1))),
        pageSize=min(50, max(1, int(params.get("pageSize", 25)))),
    )


def _evidence(db, key, size, positions):
    if not positions:
        return []
    blocks = sorted({seq // size for seq in positions})
    placeholders = ",".join("?" for _ in blocks)
    records = db.execute(
        f"SELECT block,evidence FROM journal15_blocks WHERE day_id=? AND block IN ({placeholders})",
        (key, *blocks),
    )
    # Unpack only blocks referenced on this page, parsing just the requested lines.
    lines = {i: zlib.decompress(blob).split(b"\n") for i, blob in records}
    return [json.loads(lines[seq // size][seq % size]) for seq in positions]


def query(db, filters=None):
    """Read one page from frozen evidence. Never consult quotes, bars or current rules."""
    dates = [r[0] for r in db.execute("SELECT day FROM journal15_days ORDER BY day DESC")]
    f = _filters(filters or {}, dates[0] if dates else "")
    result = dict(dates=dates, day=None, filters=f, rows=[], total=0, pages=1)
    if f["date"] not in dates:
        f["page"] = 1
        return result
    key, metadata, block_size = db.execute(
        "SELECT id, metadata, block_size FROM journal15_days WHERE day=?", (f["date"],)
    ).fetchone()
    info = result["day"] = json.loads(metadata)
    where, args = ["day_id=?"], [key]
    if f["code"]:
        where.append("code BETWEEN ? AND ?")
        args.extend(int(f["code"].ljust(6, c)) for c in "09")
    if len(f["code"]) == 6:
        member = db.execute(
            "SELECT state FROM journal15_members WHERE day_id=? AND code=?", (key, int(f["code"]))
        ).fetchone()
        result["member"] = member[0] if member else None
    for column, labels in (("strategy", info["strategies"]), ("status", info["statuses"])):
        if f[column]:
            where.append(f"{column}=?")
            args.append(labels.index(f[column]) if f[column] in labels else -1)
    if f["picked"] != "":
        where.append("picked=?")
        args.append(int(f["picked"]))
    predicate = " AND ".join(where)
    count = db.execute(f"SELECT count(*) FROM journal15_signals WHERE {predicate}", args).fetchone()[0]
    size = f["pageSize"]
    result["total"] = count
    result["pages"] = max(1, (count + size - 1) // size)
    f["page"] = min(result["pages"], f["page"])
    page = db.execute(
        f"SELECT seq FROM journal15_signals WHERE {predicate} ORDER BY {_ORDER} LIMIT ? OFFSET ?",
        (*args, size, (f["page"] - 1) * size),
    )
    result["rows"] = _evidence(db, key, block_size, [r[0] for r in page])
    return result
