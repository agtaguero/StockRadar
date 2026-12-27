"""Daily capital flow workspace. Each source and instrument stays in its own series."""

import csv
import io
import json
import re
from datetime import date
from functools import lru_cache
from random import Random

from radar.base import sessions as trading
from radar.base.symbols import STOCK
from radar.market import demo, history_versions
from radar.market import etfs_and_bse as assets25
from radar.market import flow_reports as feed

JOB = "fetchFunds28"
JOBS = {JOB}
OPERATIONS = {"funds28", "refreshFunds28", "stopFunds28", "importFunds28"}
SAMPLE = "本地合成示例"
DEFAULTS = dict(etf="510300", shares="510300", sector=feed.BOARDS[0])
LABELS = dict(
    main="主力净流入元",
    big="大单净流入元",
    super="超大单净流入元",
    amount="成交额元",
    buy="榜单买入元",
    sell="榜单卖出元",
    finance="融资余额元",
    short="融券余额元",
    shares="总份额份",
    nav="单位净值元",
)


def setup(db):
    db = getattr(db, "connection", db)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS funds28(
          kind TEXT NOT NULL,code TEXT NOT NULL,day TEXT NOT NULL,reason TEXT NOT NULL,
          imported INTEGER NOT NULL, data TEXT NOT NULL, stamp TEXT NOT NULL,
          PRIMARY KEY(kind,code,day,reason))""")
        db.execute("CREATE INDEX IF NOT EXISTS funds28_day ON funds28(kind,day)")


def _symbol(kind, value):
    if not isinstance(value, str):
        raise ValueError("请输入代码")
    code = value.strip().upper()
    if kind == "sector":
        if re.fullmatch(r"BK[0-9]{4,5}", code):
            return code
        raise ValueError("请输入东方财富板块代码，如 BK0420")
    if kind in ("etf", "shares"):
        if assets25.symbol(code)[:2] in ("sh", "sz"):
            return assets25.symbol(code)[2:]
        raise ValueError("请输入沪深 ETF 代码")
    if STOCK.fullmatch(code):
        return code
    raise ValueError("请输入沪深 A 股六位代码")


def _asof(core):
    return demo.AS_OF[:10] if core.mode == "demo" else feed.closed()


def _params(core, x):
    kind = x.get("kind", "stock")
    if not isinstance(kind, str) or kind not in feed.FIELDS:
        raise ValueError("未识别的资金类型")
    code = _symbol(kind, x.get("code", DEFAULTS.get(kind, "600519")))
    day = x.get("day") or _asof(core)
    if not isinstance(day, str) or not re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        raise ValueError("日期应为 YYYY-MM-DD")
    try:
        current = date.fromisoformat(day)
    except ValueError as exc:
        raise ValueError("请检查日期") from exc
    if current.year < 1990 or day > _asof(core):
        raise ValueError("截止日期不能早于 1990 年或晚于最近收盘日")
    return kind, code, day


def _headers(kind):
    return [
        "日期",
        "代码",
        "名称",
        *[LABELS[k] for k in feed.FIELDS[kind]],
        *(["上榜原因"] if kind == "dragon" else []),
        "来源",
    ]


def _parse(kind, text):
    if not isinstance(text, str) or len(text) > 500000:
        raise ValueError("CSV 不能超过 50 万字符")
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    header = _headers(kind)
    rows = {}
    end = feed.closed()
    try:
        first = next(reader, [])
        if first == [*header, "披露时间"]:
            header = first
        elif first != header:
            raise ValueError("请按模板原样保留表头")
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError("列数不符")
            cells = [c.strip() for c in row]
            notice = cells.pop() if header[-1] == "披露时间" else None
            day, code, name, *fields, src = cells
            code = _symbol(kind, code)
            if day > end:
                raise ValueError("仅支持已收盘日期")
            if not src or not src.isprintable() or len(src) > 48:
                raise ValueError("请注明数据来源，最多 48 字")
            reason = fields.pop() if kind == "dragon" else ""
            r = feed.record(kind, code, name, day, fields, "CSV · " + src, reason, notice=notice)
            key = code, day, reason
            if key in rows:
                raise ValueError("日期、代码或上榜原因重复")
            if len(rows) >= 2000:
                raise ValueError("每次最多 2000 行")
            rows[key] = r
    except (ValueError, csv.Error) as exc:
        raise ValueError(f"CSV 第 {reader.line_num or 1} 行 · {exc}") from exc
    if not rows:
        raise ValueError("请在表头下一行粘贴数据")
    return list(rows.values())


def _save(db, rows, imported):
    count = 0
    with history_versions.write(db) as stamp:
        for r in rows:
            saved = db.execute(
                """INSERT INTO funds28 VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(kind,code,day,reason) DO UPDATE SET imported=excluded.imported,
                  data=excluded.data,stamp=excluded.stamp WHERE excluded.imported>=funds28.imported""",
                (
                    r["kind"],
                    r["code"],
                    r["day"],
                    r["reason"],
                    int(imported),
                    json.dumps(r, ensure_ascii=False, allow_nan=False),
                    stamp,
                ),
            )
            if saved.rowcount:
                history_versions.append(db, r, stamp, imported)
                count += 1
    return count


@lru_cache(maxsize=200)
def _sample(kind, code):
    if kind == "sector":
        if code not in feed.BOARDS:
            return []
        name = ("航空机场", "电力行业", "食品饮料", "银行", "有色金属", "软件服务")[
            feed.BOARDS.index(code)
        ]
    elif kind in ("etf", "shares"):
        name = assets25.SEEDS.get(code)
    else:
        name = next((q["name"] for q in demo.quotes() if q["code"] == code), None)
    if not name:
        return []
    rng = Random(kind + code)
    rows = []
    day = demo.AS_OF[:10]
    for i in range(len(demo.history(code)) if kind == "stock" else 64):
        big = rng.randint(-8500, 9000) * 10000
        sup = rng.randint(-12500, 13000) * 10000
        if kind == "stock" and code == "600519" and i <= 4:
            big, sup = (abs(big), abs(sup)) if i < 4 else (-abs(big), -abs(sup))
        reason = ""
        if kind == "sector":
            values = [(big + sup) * 8]
        elif kind == "margin":
            values = [(120000 + rng.randrange(5000)) * 10000, (2400 + rng.randrange(500)) * 10000]
        elif kind == "shares":
            values = [(760000 + rng.randrange(3000)) * 10000, round(4 + rng.random() * 0.12, 4)]
        elif kind == "dragon":
            if i % 13:
                day = feed.previous(day)
                continue
            reason = "模拟上榜 · 日换手率异常"
            values = [abs(big), abs(sup)]
        else:
            values = [big + sup, big, sup]
        rows.append(feed.record(kind, code, name, day, values, SAMPLE, reason))
        day = feed.previous(day)
    return rows


def _amounts(core, code, day):
    if core.mode == "demo":
        rows = demo.history(code)
    else:
        rows = []
        for (raw,) in core.db.connection.execute(
            """SELECT data FROM bars
           WHERE code=? AND finalized=1 AND date<=? ORDER BY date DESC LIMIT 150""",
            (code, day),
        ):
            try:
                r = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if isinstance(r, dict):
                rows.append(r)
    name = core.q.get(code, {}).get("name") or code
    results = {}
    for r in rows:
        if not r.get("finalized", True) or r.get("suspended") or not r.get("amount"):
            continue
        try:
            if r["date"] <= day and r.get("volume", 0) > 0:
                results[r["date"]] = feed.record(
                    "amount",
                    code,
                    name,
                    r["date"],
                    [r["amount"]],
                    SAMPLE if core.mode == "demo" else "本地收盘日线",
                )
        except (KeyError, TypeError, ValueError):
            continue
    if core.mode == "live":
        try:
            q = feed.amount_quote(core.q.get(code), code, day)
            if q:
                results.setdefault(q["day"], q)
        except (ValueError, TypeError, KeyError):
            pass
    return results


def _raw(core, kind, code, day):
    amounts = _amounts(core, code, day) if kind == "amount" else {}
    if core.mode == "demo":
        if kind == "amount":
            return sorted(amounts.values(), key=lambda r: r["day"], reverse=True)
        return [r.copy() for r in _sample(kind, code) if r["day"] <= day]
    rows = [
        dict(json.loads(raw), stamp=stamp)
        for raw, stamp in core.db.connection.execute(
            """SELECT data,stamp FROM funds28 WHERE kind=? AND code=? AND day<=?
      ORDER BY day DESC,reason DESC LIMIT 256""",
            (kind, code, day),
        )
    ]
    if amounts:
        amounts.update({r["day"]: r for r in rows})
        return sorted(amounts.values(), key=lambda r: r["day"], reverse=True)
    return rows


def _series(core, kind, code, day):
    rows = _raw(core, kind, code, day)
    prior = None
    for i in range(len(rows) - 1, -1, -1):
        r = rows[i]
        if prior and feed.previous(r["day"]) != prior["day"]:
            prior = None
        if kind in ("stock", "etf", "sector"):
            r["change"] = r["main"] - prior["main"] if prior else None
            r["streak"] = (prior["streak"] if prior else 0) + 1 if r["main"] > 0 else 0
            r["floor"] = r["main"] > 0 and (not prior or prior["floor"])
            r["net5"] = (
                sum(t["main"] for t in rows[i : i + 5]) if _contiguous(rows[i : i + 5], 5) else None
            )
        elif kind == "dragon":
            r["net"] = round(r["buy"] - r["sell"], 2)
        elif kind == "margin":
            r["df"] = r["finance"] - prior["finance"] if prior else None
            r["ds"] = r["short"] - prior["short"] if prior else None
        elif kind == "shares":
            r["delta"] = r["shares"] - prior["shares"] if prior else None
            r["estimate"] = round(r["delta"] * r["nav"], 2) if prior else None
        elif kind == "amount":
            r["mean"] = (
                sum(t["amount"] for t in rows[i + 1 : i + 6]) / 5
                if _contiguous(rows[i : i + 6], 6)
                else None
            )
            r["ratio"] = r["amount"] / r["mean"] if r["mean"] else None
            r["signal"] = (
                "待补齐"
                if r["ratio"] is None
                else "放量"
                if r["ratio"] >= 1.5
                else "缩量"
                if r["ratio"] <= 0.5
                else "常规"
            )
        prior = r
    return rows


def _contiguous(rows, n):
    return len(rows) == n and all(feed.previous(a["day"]) == b["day"] for a, b in zip(rows, rows[1:]))


def _boards(core, day):
    if core.mode == "demo":
        codes = feed.BOARDS
    else:
        codes = [
            c
            for (c,) in core.db.connection.execute(
                "SELECT code FROM funds28 WHERE kind='sector' AND day=?", (day,)
            )
        ]
    rows = []
    for code in codes:
        series = _series(core, "sector", code, day)
        if series and series[0]["day"] == day:
            r = series[0]
            r["prior"] = series[1]["main"] if r["change"] is not None else None
            rows.append(r)
    return sorted(rows, key=lambda r: (r["change"] is None, -(r["change"] or 0), r["code"]))


def batch(core, codes):
    """Compact, read-only CNY values with explicit observation dates for stock filters."""
    end = _asof(core)
    wanted = set(codes)
    if core.mode == "demo":
        wanted.intersection_update(q["code"] for q in demo.quotes())
    else:
        wanted.intersection_update(
            c
            for (c,) in core.db.connection.execute(
                "SELECT DISTINCT code FROM funds28 WHERE kind='stock' AND day<=?", (end,)
            )
        )
    result = {}
    for code in wanted:
        rows = _series(core, "stock", code, end)
        if rows:
            result[code] = {k: rows[0][k] for k in ("main", "big", "super", "day", "streak", "source")}
    return result


def _unit(x, unit="元"):
    return None if x is None else f"{round(x, 2):.2f}".rstrip("0").rstrip(".") + unit


def evidence(core, code):
    """Read-only. Event amounts are never aggregated across overlapping explanations."""
    if not isinstance(code, str) or not STOCK.fullmatch(code):
        return {}
    end = _asof(core)
    out = {}
    for kind, label, fields in (
        ("stock", "资金", dict(主力净流入="main", 大单净流入="big", 超大单净流入="super")),
        ("amount", "成交额", dict(成交额="amount")),
        (
            "margin",
            "两融",
            dict(融资余额="finance", 融券余额="short", 融资余额变化="df", 融券余额变化="ds"),
        ),
        ("dragon", "龙虎榜", dict(龙虎榜净买入="net")),
    ):
        rows = _series(core, kind, code, end)
        r = rows[0] if rows else {}
        out[label + "日期"] = r.get("day")
        out[label + "来源"] = r.get("source")
        for key, field in fields.items():
            out[key] = _unit(r.get(field))
        if kind == "stock":
            out["连续流入"] = (
                ("至少" if r.get("floor") else "") + str(r["streak"]) + "个交易日" if r else None
            )
        elif kind == "amount":
            out["成交额较前5日均值"] = _unit(r.get("ratio"), "倍")
        elif kind == "dragon" and len(rows) > 1 and r["day"] == rows[1]["day"]:
            out["龙虎榜净买入"] = None
    return out


def request(core, op, x):
    kind, code, day = _params(core, x)
    if op == "importFunds28":
        if core.mode != "live":
            raise ValueError("示例数据只显示合成示例，请在联网行情库导入")
        rows = _parse(kind, x.get("text"))
        n = _save(core.db.connection, rows, True)
        return dict(message=f"已保存 {n} 条资金数据", code=rows[0]["code"])
    if op != "funds28":
        raise ValueError("未知资金操作")
    rows = _series(core, kind, code, day)
    end = rows[0]["day"] if rows else day
    boards = _boards(core, end) if kind == "sector" else []
    return dict(
        kind=kind,
        code=code,
        day=day,
        rows=rows[:120],
        boards=boards,
        latest=_asof(core),
        demo=core.mode == "demo",
        header=",".join(_headers(kind)),
        verified=trading.verified(date.fromisoformat(end)),
    )


class Desk:
    def __init__(self, b):
        self.b = b
        self.owner = None
        self.progress = ""

    def request(self, op, x):
        b = self.b
        if op == "stopFunds28":
            if JOB in b.jobs:
                b.jobs[JOB].set()
            return dict(jobs=list(b.jobs))
        if op == "funds28":
            return dict(request(b.core, op, x), busy=JOB in b.jobs, progress=self.progress)
        if JOB in b.jobs:
            raise ValueError("请等待本次资金刷新完成")
        if op != "refreshFunds28":
            return request(b.core, op, x)
        if b.core.mode != "live":
            raise ValueError("示例数据仅使用本地合成示例")
        kind, code, day = _params(b.core, x)
        if kind == "shares" and not code.startswith("5"):
            raise ValueError("深市 ETF 份额请使用 CSV 导入")
        self.owner = b.core.db
        self.progress = "正在读取公开记录"
        return b.hub.run(JOB, lambda token, post: feed.fetch(kind, code, day, token, post))

    def receive(self, name, event, data, token):
        b = self.b
        if name != JOB or b.jobs.get(name) is not token:
            return
        if event == "progress":
            if not token.is_set():
                self.progress = str(data)
                b.send(fundsProgress28=self.progress)
            return
        del b.jobs[name]
        if token.is_set() or self.owner is not b.core.db:
            note = "已停止，本次读取未写入"
        elif event != "done":
            note = "更新失败，已保留原缓存"
        else:
            try:
                rows, issues = data
                n = _save(b.core.db.connection, rows, False)
                note = f"已更新 {n} 条" + (f" · 保留 CSV {len(rows) - n} 条" if n < len(rows) else "")
                if issues:
                    note += " · " + issues + " · 缺失项保留缓存，可导入 CSV"
            except Exception as exc:
                note = f"缓存写入失败 · {exc}"
        self.owner = None
        self.progress = ""
        b.send(fundsNote28=note, jobs=list(b.jobs))
