"""User-carried, authenticated, selective exchange. Never uploads or deletes records.

Keep the password out of WebChannel. The encrypted format is independent of the
local SQLCipher setting. Unlike a database restore it does not replace an account,
reconfigure network access or schedule anything.
"""

import json
import os
import re
import stat
from contextlib import closing
from datetime import datetime
from pathlib import Path

from radar.app import vault as vault41
from radar.base import database as sql41
from radar.base import timing
from radar.base.preferences import POOLS, numeric
from radar.base.symbols import STOCK
from radar.portfolio import workspace as cockpit35
from radar.strategy import versions as strategy54

MAGIC = b"SR60SYNC\x01"
SUFFIX = ".srsync"
MAX_BYTES = 16 * 1024 * 1024
MAX_ITEMS = 20000
LABELS = dict(watch="自选及分组", positions="手工持仓", layout="工作台布局", strategies="策略最新定义")
ORDER = tuple(LABELS)
LAYOUT = ("home", "pins", "compact", "finder", "nav", "prioritize", "quick", "workspace51")
NAV = re.compile(r"[A-Za-z][A-Za-z0-9]{0,25}")
INVALID = "同步文件内容不符合当前格式，请从原设备重新导出"


def _require(ok):
    if not ok:
        raise ValueError(INVALID)


def _location(home, path):
    requested = Path(path)
    parent = requested.parent.resolve(strict=True)
    if (
        requested.is_symlink()
        or requested.suffix.lower() != SUFFIX
        or parent.is_relative_to(Path(home).resolve())
    ):
        raise ValueError("请选择资料目录外的普通 .srsync 文件")
    return parent / requested.name


def seal(password, payload):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    raw = strategy54.canonical(validate(payload)).encode("utf-8")
    if len(raw) + vault41.BOX_SIZE + len(MAGIC) + 28 > MAX_BYTES:
        raise ValueError("所选资料超过 16 MiB，请分开导出")
    key = os.urandom(32)
    header = MAGIC + vault41.wrap(password, key, context=MAGIC)
    nonce = os.urandom(12)
    return header + nonce + AESGCM(key).encrypt(nonce, raw, header)


def unseal(password, data, mode):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    prefix = len(MAGIC) + vault41.BOX_SIZE
    if (
        not isinstance(data, bytes)
        or not data.startswith(MAGIC)
        or not prefix + 28 < len(data) <= MAX_BYTES
    ):
        raise ValueError("请选择有效的加密同步文件，整库迁移请使用备份与迁移")
    header = data[:prefix]
    key = vault41.unwrap(password, header[len(MAGIC) :], context=MAGIC)
    try:
        raw = AESGCM(key).decrypt(data[prefix : prefix + 12], data[prefix + 12 :], header)
    except InvalidTag:
        raise ValueError("同步文件校验失败，文件已被修改或损坏") from None
    try:
        obj = json.loads(raw.decode("utf-8"))
        _require(strategy54.canonical(obj).encode("utf-8") == raw)
        validate(obj)
    except (ValueError, TypeError, OverflowError, RecursionError, KeyError, AttributeError, IndexError):
        raise ValueError(INVALID) from None
    if obj["mode"] != mode:
        raise ValueError("示例库和联网库不能混用，请切换到对应资料库")
    return obj


def _chosen(selected, notes):
    if (
        not isinstance(selected, list)
        or not selected
        or not all(k in ORDER for k in selected)
        or len(set(selected)) != len(selected)
        or type(notes) is not bool
        or notes
        and "watch" not in selected
    ):
        raise ValueError("请先选择要交换的资料。自选备注必须随自选导出")
    return [k for k in ORDER if k in selected]


def _layout(p):
    _require(isinstance(p, dict) and set(p) == set(LAYOUT))
    _require(p["home"] in ("home", "cockpit35") and p["nav"] in ("all", "daily", "pinned"))
    _require(
        p["finder"] in ("k", "g", "j", "off")
        and type(p["compact"]) is bool
        and type(p["prioritize"]) is bool
    )
    for name, n in (("pins", 8), ("quick", 6)):
        a = p[name]
        _require(isinstance(a, list) and (len(a) == n if name == "quick" else len(a) <= n))
        _require(
            all(isinstance(k, str) and (NAV.fullmatch(k) or (not k and name == "quick")) for k in a)
        )
    _require(len(set(p["pins"])) == len(p["pins"]))
    spec = cockpit35.workspace(p["workspace51"])
    _require("box" not in spec and all(v is not None for v in spec.get("tabs", {}).values()))


def validate(payload):
    _require(
        isinstance(payload, dict) and set(payload) == {"version", "mode", "created", "items", "notes"}
    )
    _require(
        type(payload["version"]) is int
        and payload["version"] == 1
        and payload["mode"] in ("live", "demo")
    )
    stamp = payload["created"]
    _require(
        isinstance(stamp, str)
        and len(stamp) == 19
        and datetime.fromisoformat(stamp).isoformat(" ", timespec="seconds") == stamp
    )
    items = payload["items"]
    _require(isinstance(items, dict))
    keys = _chosen(list(items), payload["notes"])
    total = 0
    for k in keys:
        group = items[k]
        _require(isinstance(group, dict))
        total += len(group)
        _require(total <= MAX_ITEMS)
        if k == "layout":
            _require(set(group) == {"desktop"})
            _layout(group["desktop"])
            continue
        for code, value in group.items():
            _require(isinstance(code, str) and isinstance(value, dict))
            if k == "strategies":
                spec = strategy54.validate(value)
                _require(value == spec and strategy54.digest(spec) == code)
                continue
            _require(STOCK.fullmatch(code))
            if k == "watch":
                _require(set(value) == ({"group", "note"} if payload["notes"] else {"group"}))
                _require(value["group"] in POOLS)
                note = value.get("note", "")
                _require(
                    isinstance(note, str)
                    and len(note) <= 300
                    and all(c.isprintable() or c in "\r\n\t　" for c in note)
                )
            else:
                _require(
                    set(value) == {"qty", "cost"}
                    and type(value["qty"]) is int
                    and 0 < value["qty"] <= 1_000_000_000
                )
                _require(type(value["cost"]) in (int, float))
                numeric(value["cost"])
    if not total:
        raise ValueError("这些分类还没有可导出的资料")
    return payload


def layout(db):
    p = cockpit35.preferences(db)
    value = {k: p[k] for k in LAYOUT if k != "workspace51"}
    value["workspace51"] = {k: v for k, v in p.get("workspace51", {}).items() if k != "box"}
    return value


def read(db, selected, notes=False, *, latest=False):
    items = {}
    for k in _chosen(selected, notes):
        if k == "layout":
            items[k] = dict(desktop=layout(db))
        elif k == "watch":
            items[k] = {
                c: (dict(group=g, note=n) if notes else dict(group=g))
                for c, g, n in db.execute("SELECT code,group_name,note FROM watch ORDER BY code")
            }
        elif k == "positions":
            items[k] = {
                c: dict(cost=v, qty=q)
                for c, v, q in db.execute("SELECT code,cost,qty FROM positions ORDER BY code")
            }
        else:
            query = "SELECT fingerprint,body FROM strategy54"
            if latest:
                query += " WHERE id IN (SELECT max(id) FROM strategy54 GROUP BY family)"
            items[k] = {i: json.loads(v) for i, v in db.execute(query + " ORDER BY id")}
    return items


def inventory(db):
    return dict(
        watch=db.execute("SELECT count(*) FROM watch").fetchone()[0],
        positions=db.execute("SELECT count(*) FROM positions").fetchone()[0],
        layout=1,
        strategies=db.execute("SELECT count(DISTINCT family) FROM strategy54").fetchone()[0],
    )


def package(db, mode, selected, notes=False):
    return validate(
        dict(
            version=1,
            mode=mode,
            created=timing.now().isoformat(" ", timespec="seconds"),
            notes=notes,
            items=read(db, selected, notes, latest=True),
        )
    )


def export(home, mode, path, password, selected, notes=False):
    target = _location(home, path)
    if mode not in ("live", "demo"):
        raise ValueError(INVALID)
    with closing(
        sql41.connect((home / f"{mode}.sqlite3").resolve().as_uri() + "?mode=ro", uri=True, timeout=4)
    ) as db:
        db.execute("BEGIN")
        payload = package(db, mode, selected, notes)
    data = seal(password, payload)
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    except FileExistsError:
        raise ValueError("同名文件已存在，请更换文件名以保留上一份") from None
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        vault41.sync(target.parent)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return dict(
        count=sum(map(len, payload["items"].values())), size=len(data), created=payload["created"]
    )


def load(home, mode, path, password):
    source = _location(home, path)
    if not source.is_file() or source.stat().st_size > MAX_BYTES:
        raise ValueError("请选择 16 MiB 以内的普通同步文件")
    with source.open("rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError(INVALID)
        data = f.read(MAX_BYTES + 1)
    return unseal(password, data, mode)
