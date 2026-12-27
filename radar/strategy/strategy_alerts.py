"""Frozen user strategies. Emit a local alert only on a verified closing transition."""

import json

from radar.base import timing
from radar.base.symbols import STOCK
from radar.market import alert_records
from radar.strategy import formulas as formula26
from radar.strategy import subscriptions as watch18

OPERATIONS = {"alerts26", "addAlert26", "toggleAlert26", "removeAlert26"}
SIDES = {"buy": "买入条件", "sell": "卖出条件"}
LIMIT = 40


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS alert_rules26(
          id INTEGER PRIMARY KEY AUTOINCREMENT,code TEXT NOT NULL,side TEXT NOT NULL,rule TEXT NOT NULL,
          enabled INTEGER NOT NULL DEFAULT 1,last TEXT NOT NULL DEFAULT '',matched INTEGER,
          note TEXT NOT NULL DEFAULT '',UNIQUE(code,side,rule))""")
        db.execute("""CREATE TABLE IF NOT EXISTS alert_events26(
          id INTEGER PRIMARY KEY AUTOINCREMENT,code TEXT NOT NULL,stamp TEXT NOT NULL,side TEXT NOT NULL,
          rule TEXT NOT NULL,detail TEXT NOT NULL)""")


def reset_blocked(db, code):
    """Invalidate the transition baseline in the same transaction as the watchlist change."""
    db.execute("UPDATE alert_rules26 SET matched=NULL,last='',note='' WHERE code=?", (code,))


def codes(core):
    with core.db.reading() as db:
        blocked = watch18._blocked(db)
        return [
            r[0]
            for r in db.execute("SELECT DISTINCT code FROM alert_rules26 WHERE enabled=1")
            if r[0] not in blocked
        ]


def panel(core):
    with core.db.reading() as db:
        blocked = watch18._blocked(db)
        rows = []
        for r in db.execute("SELECT * FROM alert_rules26 ORDER BY id DESC"):
            item = dict(r)
            code = r["code"]
            item.update(
                rule=json.loads(r["rule"]),
                blocked=code in blocked,
                name=core.q.get(code, {}).get("name", code),
            )
            rows.append(item)
        events = [
            dict(dict(r), rule=json.loads(r["rule"]), detail=json.loads(r["detail"]))
            for r in db.execute("SELECT * FROM alert_events26 ORDER BY id DESC LIMIT 80")
        ]
        return dict(
            rows=rows,
            events=events,
            rules=formula26.saved(db),
            templates=formula26.TEMPLATES,
            limit=LIMIT,
        )


def observe(core, wanted, baseline=None):
    clock = timing.now()
    blocked = core.db.read(watch18._blocked)
    output = []
    if not wanted:
        return []
    with core.db.savepoint() as db:
        for row in db.execute("SELECT * FROM alert_rules26 WHERE enabled=1").fetchall():
            c = row["code"]
            if c not in wanted or c in blocked or (baseline is not None and row["id"] != baseline):
                continue
            q = core.q.get(c)
            if not q or q.get("code") != c or watch18._qualified(q, clock, core.mode) is not True:
                continue
            day = q["time"][:10]
            if row["last"] >= day:
                continue
            bars = core.db.bars(c)
            if (
                not bars
                or bars[-1]["date"] != day
                or not bars[-1].get("finalized", True)
                or bars[-1]["close"] != q["price"]
            ):
                continue
            rule = json.loads(row["rule"])
            result = formula26.evaluate(rule, bars, day, row["side"])
            if not result["available"]:
                db.execute(
                    "UPDATE alert_rules26 SET note=? WHERE id=?",
                    (result["reason"] or "数据不足", row["id"]),
                )
                continue
            active = result["matched"]
            db.execute(
                "UPDATE alert_rules26 SET matched=?,last=?,note='' WHERE id=?",
                (int(active), day, row["id"]),
            )
            if core.mode != "live" or baseline is not None or not active or row["matched"] != 0:
                continue
            stamp = q["time"]
            message = f"{q.get('name', c)} {c} · {rule['name']} · {SIDES[row['side']]}首次满足，收盘 {q['price']:.2f} 元"
            alert_records.append(db, c, stamp, message)
            db.execute(
                "INSERT INTO alert_events26(code,stamp,side,rule,detail) VALUES(?,?,?,?,?)",
                (
                    c,
                    stamp,
                    row["side"],
                    row["rule"],
                    json.dumps(result, ensure_ascii=False, allow_nan=False),
                ),
            )
            output.append(dict(message=message))
    return output


def request(core, op, x):
    if op == "alerts26":
        return panel(core)
    with core.db.savepoint() as db:
        if op == "addAlert26":
            c = x.get("code")
            side = x.get("side")
            if (
                not isinstance(c, str)
                or not c.isascii()
                or not STOCK.fullmatch(c)
                or c not in core.q
                or c in watch18._blocked(db)
            ):
                raise ValueError("请先加载对应沪深 A 股报价，并核对黑名单")
            rule = formula26.normalize(x.get("rule"))
            rule.pop("id", None)
            if side not in ("buy", "sell") or not rule.get(side):
                raise ValueError("该策略未设置对应条件")
            if db.execute("SELECT count(*) FROM alert_rules26").fetchone()[0] >= LIMIT:
                raise ValueError(f"最多保留 {LIMIT} 条自定义提醒")
            cursor = db.execute(
                "INSERT OR IGNORE INTO alert_rules26(code,side,rule) VALUES(?,?,?)",
                (c, side, json.dumps(rule, sort_keys=True, ensure_ascii=False, allow_nan=False)),
            )
            if not cursor.rowcount:
                raise ValueError("已存在相同策略和方向的订阅")
            observe(core, {c}, cursor.lastrowid)
        elif op in ("removeAlert26", "toggleAlert26"):
            key = x.get("id")
            if type(key) is not int or not 0 < key < 2**53:
                raise ValueError("请选择有效订阅")
            row = db.execute("SELECT * FROM alert_rules26 WHERE id=?", (key,)).fetchone()
            if not row:
                raise ValueError("订阅已不存在")
            if op == "removeAlert26":
                db.execute("DELETE FROM alert_rules26 WHERE id=?", (key,))
            else:
                on = x.get("enabled")
                if type(on) is not bool:
                    raise ValueError("请选择启用或暂停")
                if on != bool(row["enabled"]):
                    db.execute(
                        "UPDATE alert_rules26 SET enabled=?,matched=NULL,last='',note='' WHERE id=?",
                        (on, key),
                    )
                    if on:
                        observe(core, {row["code"]}, key)
        else:
            raise ValueError("未知提醒操作")
    return dict(panel(core), message="已更新自定义策略提醒")
