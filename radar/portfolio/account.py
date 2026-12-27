"""One private, unleveraged A-share cash ledger per library. Immutable batches and plan snapshots."""

import csv
import json
import secrets
from collections import Counter
from datetime import date, datetime, time
from pathlib import Path

from radar.base import sessions as trading
from radar.base import timing
from radar.market import demo
from radar.market.bar_inputs import signal_bar
from radar.portfolio import broker_statements as fmt
from radar.portfolio import cash_ledger as ledger37
from radar.portfolio import held_symbols as coverage43
from radar.portfolio import risk as risk19

OPERATIONS = {
    "account37",
    "manual37",
    "sample37",
    "commit37",
    "cancel37",
    "undo37",
    "lock37",
    "release37",
}
JOBS = set()
DEFAULT_HEADER = "成交日期 成交时间 业务名称 证券代码 证券名称 成交数量 成交价格 成交金额 发生金额 佣金 印花税 过户费 其他费 成交编号 策略".split()


def setup(db):
    with db:
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        for statement in (
            "CREATE TABLE IF NOT EXISTS batches37(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT,added TEXT,count INTEGER,undone TEXT DEFAULT '')",
            "CREATE TABLE IF NOT EXISTS fills37(id INTEGER PRIMARY KEY AUTOINCREMENT,batch INTEGER REFERENCES batches37(id),signature TEXT,body TEXT,active INTEGER DEFAULT 1)",
            "CREATE UNIQUE INDEX IF NOT EXISTS active37 ON fills37(signature) WHERE active=1",
            "CREATE TABLE IF NOT EXISTS locks37(id INTEGER PRIMARY KEY AUTOINCREMENT,code TEXT,locked TEXT,body TEXT,ended TEXT DEFAULT '')",
            "CREATE TABLE IF NOT EXISTS holdings43(code TEXT PRIMARY KEY) WITHOUT ROWID",
            "CREATE INDEX IF NOT EXISTS locks37_by_code ON locks37(code,locked)",
        ):
            db.execute(statement)
        coverage43.update(db, codes(db))


def clock(c):
    if c.mode == "live":
        return timing.now()
    return datetime.combine(date.fromisoformat(demo.history("600036")[-1]["date"]), time(18))


def dump(row):
    return json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def sample():
    rows = [DEFAULT_HEADER]
    rows.append(["2025-10-30", "", "入金", "", "", "", "", "", "150000", "", "", "", "", "DEMO-0", ""])

    def trade(code, back, side, qty, strategy):
        bar = demo.history(code)[-back]
        name = next(q["name"] for q in demo.quotes() if q["code"] == code)
        rows.append(
            [
                bar["date"],
                "10:30:00",
                side,
                code,
                name,
                qty,
                bar["open"],
                "",
                "",
                "5",
                round(bar["open"] * qty * 0.0005, 2) if side == "卖出" else 0,
                "0.1",
                "0",
                "DEMO-" + str(len(rows)),
                strategy,
            ]
        )

    trade("600036", 30, "买入", 400, "回踩观察")
    trade("600036", 27, "买入", 200, "回踩观察")
    trade("600036", 25, "卖出", 300, "回踩观察")
    trade("600036", 20, "卖出", 300, "回踩观察")
    trade("002475", 19, "买入", 300, "趋势观察")
    trade("002475", 16, "卖出", 300, "趋势观察")
    trade("600036", 15, "买入", 200, "回踩观察")
    trade("600036", 9, "卖出", 200, "回踩观察")
    trade("002463", 7, "买入", 200, "趋势观察")
    return rows


def template(home, path):
    p = Path(path)
    if p.suffix.lower() != ".csv" or p.resolve().is_relative_to(home.resolve()):
        raise ValueError("请选择应用目录之外的 CSV 文件")
    try:
        with p.open("x", encoding="utf-8-sig", newline="") as out:
            csv.writer(out).writerows(sample())
    except FileExistsError:
        raise ValueError("文件已存在，请另选名称") from None
    return dict(saved=True)


def entries(db):
    return [
        dict(json.loads(raw), id=k, batch=batch, signature=s)
        for k, batch, s, raw in db.execute(
            "SELECT id,batch,signature,body FROM fills37 WHERE active=1 ORDER BY id"
        )
    ]


def locks(db):
    return [
        dict(json.loads(raw), lockId=k, locked=stamp, ended=end)
        for k, raw, stamp, end in db.execute("SELECT id,body,locked,ended FROM locks37 ORDER BY id DESC")
    ]


def plans(db):
    return [
        dict(json.loads(raw), id=k)
        for k, raw in db.execute("SELECT id,data FROM plans19 WHERE account=0 ORDER BY id DESC")
        if json.loads(raw).get("status") != "已结束"
    ]


def seal(c, x, release=False):
    db = c.db.connection
    key = x.get("id")
    if type(key) is not int:
        raise ValueError("请选择已有计划")
    stamp = clock(c).isoformat(" ", timespec="microseconds")
    if release:
        with db:
            if not db.execute(
                "UPDATE locks37 SET ended=? WHERE id=? AND ended='' AND locked<=?", (stamp, key, stamp)
            ).rowcount:
                raise ValueError("该锁定版本已结束或系统时间异常")
        return
    item = next((p for p in plans(db) if p["id"] == key), None)
    if not item:
        raise ValueError("当前手工计划已修改或删除，请刷新")
    if x.get("digest") != fmt.digest(item):
        raise ValueError("计划内容已变化，请先核对最新版本")
    code = item["code"]
    if c.mode == "live" and item.get("updated", "") > stamp:
        raise ValueError("计划更新时间异常，请检查系统时间")
    with db:
        if db.execute(
            "SELECT 1 FROM locks37 WHERE code=? AND (locked>? OR ended>?)", (code, stamp, stamp)
        ).fetchone():
            raise ValueError("系统时钟早于已锁定版本")
        db.execute("UPDATE locks37 SET ended=? WHERE code=? AND ended=''", (stamp, code))
        db.execute("INSERT INTO locks37(code,locked,body) VALUES(?,?,?)", (code, stamp, dump(item)))


def _version(db):
    return tuple(
        db.execute("""SELECT (SELECT max(id) FROM batches37),
        (SELECT count(*) FROM batches37 WHERE undone=''),(SELECT max(id) FROM locks37),
        (SELECT count(*) FROM locks37 WHERE ended='')""").fetchone()
    )


def _link(item, history):
    if item["side"] not in ("buy", "sell"):
        return None
    when = item["date"] + " " + item["time"]
    return next(
        (
            p
            for p in history
            if p["code"] == item["code"] and p["locked"] < when and (not p["ended"] or p["ended"] > when)
        ),
        None,
    )


def sample_plan(code, strategy, day):
    """Strictly an illustrative scenario, only for built-in demo statements."""
    old = str(trading.previous_session(date.fromisoformat(day)))
    q = next((b for b in demo.history(code) if b["date"] == old), None)
    if not q:
        return None
    price = q["close"]
    return dict(
        lockId="演示-" + day,
        locked=old + " 18:00:00",
        code=code,
        strategy=strategy,
        entry=price,
        zoneLow=round(price * 0.99, 2),
        zoneHigh=round(price * 1.01, 2),
        stop=round(price * 0.98, 2),
        target=round(price * 1.03, 2),
        days=4,
        confirm="合成样例，仅按价格区间",
        risks="合成资料，不是个人事前记录",
        demo=True,
    )


def preview(c, mapping, items, kind):
    db = c.db.connection
    now = clock(c)
    before = entries(db)
    version = _version(db)
    known = {r["signature"]: r["facts"] for r in before}
    history = locks(db)
    example_plans = {}
    example_positions = Counter()
    touched = Counter()
    errors = []
    rows = []
    ignored = []
    top = db.execute("SELECT coalesce(max(id),0) FROM fills37").fetchone()[0]
    for line, x in items:
        try:
            row = fmt.normalize(x, now)
            if c.mode == "live" and row["ref"].startswith("DEMO-"):
                raise ValueError("不允许将软件演示流水写入个人联网账本")
            key, facts = fmt.fingerprint(row, touched)
            if key in known:
                if known[key] != facts:
                    raise ValueError("同日成交编号已存在，金额或数量不一致")
                ignored.append(line)
                continue
            known[key] = facts
            plan = _link(row, history)
            if c.mode == "demo" and kind == "演示样例" and row["side"] in ("buy", "sell"):
                if row["side"] == "buy" and row["code"] not in example_plans:
                    example_plans[row["code"]] = sample_plan(row["code"], row["strategy"], row["date"])
                plan = example_plans.get(row["code"])
                example_positions[row["code"]] += row["qty"] * (1 if row["side"] == "buy" else -1)
                if example_positions[row["code"]] == 0:
                    example_plans.pop(row["code"], None)
            row.update(line=line, signature=key, facts=facts, plan=plan)
            rows.append(row)
        except ValueError as exc:
            errors.append(dict(line=line, reason=str(exc)))
    summary = {}
    if not errors and rows:
        try:
            state = ledger37.validate(
                before + [dict(r, pending=True, id=top + i) for i, r in enumerate(rows, 1)]
            )
            summary = dict(cash=state.cash / 100, fees=state.fees / 100, held=len(state.open))
        except ValueError as exc:
            errors.append(dict(line="账本校验", reason=str(exc)))
    token = secrets.token_hex(16)
    page = dict(
        kind=kind,
        mapping={fmt.HEADERS[k].split()[0]: v for k, v in mapping.items()},
        total=len(items),
        ignored=ignored,
        errors=errors,
        rows=rows,
        summary=summary,
        token=token,
        unknown=sum(r["unknown"] for r in rows),
        noRef=sum(not r["ref"] for r in rows),
    )
    return page, dict(version=version, token=token, rows=rows, kind=kind, errors=errors)


def commit(c, stage, x):
    if not stage or not stage["rows"] or stage["errors"] or x.get("token") != stage["token"]:
        raise ValueError("预览已失效或存在错误，请重新读取")
    if x.get("confirm") is not True:
        raise ValueError("请先核对并确认入账")
    rows = stage["rows"]
    if any(r["unknown"] for r in rows) and x.get("acceptUnknown") is not True:
        raise ValueError("存在未知费用，须明确同意按零暂估")
    db = c.db.connection
    with db:
        db.execute("BEGIN IMMEDIATE")
        if _version(db) != stage["version"]:
            raise ValueError("账本或计划已变化，请重新预览")
        key = db.execute(
            "INSERT INTO batches37(kind,added,count) VALUES(?,?,?)",
            (stage["kind"], str(clock(c))[:19], len(rows)),
        ).lastrowid
        db.executemany(
            "INSERT INTO fills37(batch,signature,body) VALUES(?,?,?)",
            ((key, r["signature"], dump(r)) for r in rows),
        )
        coverage43.update(db, codes(db))
    return key


def undo(c, x):
    if x.get("confirm") is not True or type(x.get("id")) is not int:
        raise ValueError("请先确认要撤回的批次")
    db = c.db.connection
    with db:
        db.execute("BEGIN IMMEDIATE")
        key = db.execute("SELECT MAX(id) FROM batches37 WHERE undone=''").fetchone()[0]
        if x.get("id") != key:
            raise ValueError("只可按逆序撤回最新批次，请刷新账本")
        db.execute("UPDATE batches37 SET undone=? WHERE id=?", (str(clock(c))[:19], key))
        db.execute("UPDATE fills37 SET active=0 WHERE batch=?", (key,))
        coverage43.update(db, codes(db))


def prices(db, mode, codes, first, last):
    out = {}
    for code in codes:
        if mode == "demo":
            out[code] = {b["date"]: b["close"] for b in demo.history(code) if first <= b["date"] <= last}
        else:
            out[code] = {
                d: close
                for d, close, raw in db.execute(
                    "SELECT date,close,data FROM bars WHERE code=? AND finalized=1 AND date BETWEEN ? AND ?",
                    (code, first, last),
                )
                if signal_bar(code, d, close, raw)
            }
    return out


def calculate(c):
    db = c.db.connection
    t = clock(c)
    rows = entries(db)
    first = min((r["date"] for r in rows), default=str(t.date()))
    first = str(trading.previous_session(date.fromisoformat(first)))
    last = str(
        t.date() if trading.is_session(t.date()) and t.hour >= 15 else trading.previous_session(t.date())
    )
    until = max(last, max((r["date"] for r in rows), default=last))
    quotes = prices(
        db, c.mode, {r["code"] for r in rows if r["side"] in ("buy", "opening")}, first, last
    )
    return ledger37.calculate(rows, until, quotes)


def summary(c):
    db = c.db.connection
    data = calculate(c)
    totals = data["summary"]
    stored = db.execute("SELECT data FROM risk19 WHERE account=0").fetchone()
    risk = {**risk19.DEFAULTS, **(json.loads(stored[0]) if stored else {})}
    alerts = []
    if totals["gaps"]:
        alerts.append(
            f"{totals['gaps']} 日缺少收盘估值，请更新不复权日线。缺口不按零填补，区间内有资金进出时重启净值计算，最大回撤仅含可见日期。"
        )
    if totals["unknown"]:
        alerts.append(f"{totals['unknown']} 笔费用暂按零，盈亏可能高估。")
    for p in data["positions"]:
        if p.get("weight") is not None and p["weight"] >= risk["maxStockPct"]:
            alerts.append(
                f"{p['code']} 占账本权益 {p['weight']:.2f}%，达到单股上限 {risk['maxStockPct']}%"
            )
    if totals["equity"] and 100 * (1 - totals["cash"] / totals["equity"]) >= risk["maxTotalPct"]:
        alerts.append("交割单账户持仓比例已达总仓位上限")
    if (totals["drawdown"] or 0) >= risk["maxDrawdownPct"]:
        alerts.append("交割单账户历史回撤已达风控上限")
    batches = [dict(r) for r in db.execute("SELECT * FROM batches37 ORDER BY id DESC")]
    data.update(
        locks=locks(db),
        plans=[dict(p, digest=fmt.digest(p)) for p in plans(db)],
        batches=batches,
        undo=next((r["id"] for r in batches if not r["undone"]), None),
        today=str(clock(c).date()),
        demo=c.mode == "demo",
        sides=fmt.SIDES,
        alerts=alerts,
        coverage=coverage43.ledger_view(c),
    )
    return data


def codes(db):
    positions = Counter()
    for r in entries(db):
        positions[r["code"]] += r["qty"] * (-1 if r["side"] == "sell" else 1)
    return {c for c, qty in positions.items() if c and qty > 0}


class Desk:
    def __init__(self, b):
        self.b = b
        self.stage = None

    def read(self, path):
        self.stage = None
        mapping, items = fmt.file_rows(path)
        return self.prepare(mapping, items, Path(path).suffix[1:].upper())

    def prepare(self, mapping, items, kind):
        p, self.stage = preview(self.b.core, mapping, items, kind)
        return p

    def request(self, op, x):
        c = self.b.core
        if op == "manual37":
            return self.prepare({}, [(1, x)], "手工登记")
        if op == "sample37":
            if c.mode != "demo":
                raise ValueError("合成样例仅可导入示例库")
            return self.prepare(*fmt.mapped(sample()), "演示样例")
        if op == "commit37":
            commit(c, self.stage, x)
        if op == "undo37":
            undo(c, x)
        if op in ("lock37", "release37"):
            seal(c, x, op == "release37")
        self.stage = None
        return summary(c)
