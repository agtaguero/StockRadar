"""Preview and append hand-entered stocks locally. Never infer orders or replace an existing lot."""

import csv
import hashlib
import json
import re
import secrets
import time
from collections import Counter

from . import cockpit35, timing
from .preferences import POOLS
from .symbols import STOCK

COLUMNS = {
    "code": {"股票代码", "证券代码", "代码", "股票编号", "证券编号", "code", "symbol"},
    "name": {"股票名称", "证券名称", "名称", "证券简称", "股票简称", "name"},
    "cost": {"成本", "成本价", "持仓成本价", "持仓均价", "每股成本", "成本均价", "摊薄成本价", "cost"},
    "qty": {
        "数量",
        "持股数",
        "持仓股数",
        "持有数量",
        "股数",
        "持仓数量",
        "证券数量",
        "证券余额",
        "股票余额",
        "股票数量",
        "qty",
    },
    "note": {"备注", "笔记", "我的笔记", "自选备注", "note"},
}
_FIELDS = {s: k for k, options in COLUMNS.items() for s in options}
_TICKER = re.compile(r"(?:(SH|SZ)\.?)?([0-9]{6})(?:\.(SH|SZ))?", re.I)
_GROUPED = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?")
_LIMIT = 6000
_REVIEW = "预览已失效或自选、持仓、名称有变，请重新预览"


def _ticker(value):
    found = _TICKER.fullmatch(value)
    if found:
        prefix, code, suffix = found.groups()
        exchange = "SH" if code[0] == "6" else "SZ"
        if (
            STOCK.fullmatch(code)
            and not (prefix and suffix)
            and (prefix or suffix or exchange).upper() == exchange
        ):
            return code
    raise ValueError("需六位沪深股票代码，请保留前导零并核对市场")


def _number(text, qty):
    if _GROUPED.fullmatch(text):
        text = text.replace(",", "")
    if qty:
        if re.fullmatch(r"[0-9]{1,10}(?:\.0{1,6})?", text):
            quantity = int(text.split(".")[0])
            if 0 < quantity <= 1_000_000_000:
                return quantity
        raise ValueError("股数须为 1 到 10 亿的整数")
    if re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,6})?", text) and 0.0001 <= float(text) <= 1e9:
        return float(text)
    raise ValueError("每股成本应在 0.0001 到 10 亿之间，最多六位小数")


def _column(value):
    return _FIELDS.get(re.sub(r"[(（](?:元|元/股|股)[）)]$", "", value).strip().lower())


def _parts(line, delim):
    if not delim:
        return re.split(r"\s+", line.strip())
    try:
        return [v.strip() for v in next(csv.reader([line], delimiter=delim, strict=True))]
    except csv.Error:
        raise ValueError("分隔符或双引号有误，每只股票请写在同一行") from None


def _table(text, held):
    if not isinstance(text, str) or len(text) > 400000 or "\0" in text:
        raise ValueError("请粘贴纯文本，每次最多 40 万字符")
    lines = [(n, t) for n, t in enumerate(text.lstrip("\ufeff").splitlines(), 1) if t.strip()]
    if not lines:
        raise ValueError("请先粘贴股票代码或表格")
    first = lines[0][1]
    delim = next((sep for sep in ("\t", ",", "，") if sep in first), None)
    columns = [_column(v) for v in _parts(first, delim)]
    header = any(columns)
    ignored = 0
    if header:
        lines.pop(0)
        required = ["code", "cost", "qty"] if held else ["code"]
        if any(k not in columns for k in required):
            raise ValueError(
                "表头须含证券代码、每股成本、股数，请勿使用总成本或可用股数"
                if held
                else "表头须含证券代码"
            )
        used = set(required + ["name"] + ([] if held else ["note"]))
        if any(columns.count(k) > 1 for k in used):
            raise ValueError("表头有重复含义的列，请只保留一列")
        columns = [k if k in used else None for k in columns]
        ignored = columns.count(None)
    else:
        columns = ["code", "cost", "qty"] if held else ["code"]
    if not lines or len(lines) > _LIMIT:
        raise ValueError("每次可添加 1 到 6000 条，请分批预览")
    rows = []
    for n, line in lines:
        r = {"line": n}
        try:
            if not held and not header:
                parts = re.split(r"[,，;；、\s]+", line.strip())
                if len(parts) + len(rows) > _LIMIT:
                    raise OverflowError
                codes = [_ticker(v) for v in parts]
                rows.extend(dict(line=n, code=c, note="") for c in codes)
                continue
            parts = _parts(line, delim)
            if len(parts) != len(columns):
                raise ValueError("列数不符，请检查分隔符，附加列需要表头")
            data = {k: v for k, v in zip(columns, parts) if k}
            r["code"] = _ticker(data["code"])
            if data.get("name"):
                if len(data["name"]) > 60:
                    raise ValueError("股票名称过长，请检查列顺序")
                r["sourceName"] = data["name"]
            if held:
                r["cost"] = _number(data["cost"], False)
                r["qty"] = _number(data["qty"], True)
            else:
                note = data.get("note", "")
                if len(note) > 300:
                    raise ValueError("备注超过 300 字，请缩短后重试")
                r["note"] = note
        except OverflowError:
            raise ValueError("每次最多 6000 条，请分批预览") from None
        except ValueError as exc:
            r["error"] = str(exc)
        rows.append(r)
        if len(rows) > _LIMIT:
            raise ValueError("每次最多 6000 条，请分批预览")
    return rows, ignored


def _decode(desk, x):
    kind = x.get("kind")
    if kind not in ("watch", "position"):
        raise ValueError("请选择自选或持仓")
    held = kind == "position"
    group = x.get("group", "")
    if (not held and group not in POOLS[:-1]) or (held and group):
        raise ValueError("请选择普通自选分组")
    rows, ignored = _table(x.get("raw"), held)
    c = desk.b.core
    watch = dict(desk.db.execute("SELECT code,group_name FROM watch"))
    positions = {r[0] for r in desk.db.execute("SELECT code FROM positions")} if held else set()
    counts = Counter(row["code"] for row in rows if "code" in row)
    for row in rows:
        code = row.get("code")
        row["status"] = "skip"
        if not code:
            row["reason"] = row.pop("error")
            continue
        name = str((desk.indexed.get(code) or ("",))[0] or c.q.get(code, {}).get("name", "")).strip()
        row["name"] = name
        if "error" in row:
            row["reason"] = row.pop("error")
        elif counts[code] > 1:
            row["reason"] = "粘贴内容重复，请只保留一行"
        elif watch.get(code) == "黑名单":
            row["reason"] = "已在黑名单"
        elif not held and code in watch:
            row["reason"] = "已在" + watch[code]
        elif code in positions:
            row["reason"] = "已有持仓，请单独编辑"
        elif desk.simulated and code not in c.q:
            row["reason"] = "示例库没有此股"
        elif not name:
            row.update(status="verify", reason="本地未查到名称")
        elif (
            row.get("sourceName")
            and row["sourceName"].replace(" ", "").upper() != name.replace(" ", "").upper()
        ):
            row.update(status="verify", reason="表格名称与本地不符")
        else:
            row.update(status="ready", reason="可添加")
    return dict(mode=c.mode, kind=kind, group=group, rows=rows, ignored=ignored)


def _digest(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()).digest()


def _save(db, data, selected, verified, stamp):
    if (
        not isinstance(selected, list)
        or not 1 <= len(selected) <= _LIMIT
        or not all(isinstance(s, str) for s in selected)
        or len(set(selected)) != len(selected)
    ):
        raise ValueError("请选择需要添加的股票，每只只能勾选一次")
    wanted = set(selected)
    rows = [r for r in data["rows"] if r.get("code") in wanted]
    if len(rows) != len(selected) or any(r["status"] == "skip" for r in rows):
        raise ValueError("仅可添加预览中可勾选的新股票")
    if verified != [r["code"] for r in rows if r["status"] == "verify"]:
        raise ValueError("请逐只核对未识别或名称不符的代码")
    if data["kind"] == "watch":
        db.executemany(
            "INSERT INTO watch(code,group_name,note) VALUES (?,?,?)",
            ((r["code"], data["group"], r["note"]) for r in rows),
        )
    else:
        db.executemany(
            "INSERT INTO positions(code,cost,qty) VALUES(?,?,?)",
            ((r["code"], r["cost"], r["qty"]) for r in rows),
        )
        db.executemany("DELETE FROM peaks19 WHERE code=?", ((c,) for c in selected))
        db.executemany("DELETE FROM peak_days42 WHERE owner=?", (("position:" + c,) for c in selected))
        db.executemany(
            "INSERT INTO change35(time,code,old,qty,cost) VALUES(?,?,0,?,?)",
            ((stamp, r["code"], r["qty"], r["cost"]) for r in rows),
        )
    return wanted


class Batch:
    """Keep only a one-use receipt in memory. Re-read the submitted table under a write lock."""

    def __init__(self):
        self.ticket = None

    def preview(self, desk, x):
        self.ticket = None
        data = _decode(desk, x)
        token = secrets.token_hex(16)
        self.ticket = (token, desk.db, time.monotonic() + 900, _digest(data))
        return dict(token=token, **data)

    def insert(self, desk, x):
        ticket, self.ticket = self.ticket, None
        db = desk.db
        if (
            not ticket
            or ticket[0] != x.get("token")
            or ticket[1] is not db
            or time.monotonic() > ticket[2]
        ):
            raise ValueError(_REVIEW)
        if db.in_transaction:
            raise ValueError("请等待写入完成并重新预览")
        c = desk.b.core
        with db:
            db.execute("BEGIN IMMEDIATE")
            data = _decode(desk, x)
            if ticket[3] != _digest(data):
                raise ValueError(_REVIEW)
            t = timing.now()
            stamp = cockpit35.day_of(c, t) + " " + str(t.time())[:8]
            added = _save(db, data, x.get("selected"), x.get("verified", []), stamp)
        if data["kind"] == "watch":
            c.revision15 += 1
        return added
