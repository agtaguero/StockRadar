"""本地交易日志。只读模拟成交，独立保存手工交易、复盘标注和事后关联计划。"""

import csv
import json
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

from radar.backtest import daily_account as paper16
from radar.base import sessions as trading
from radar.base import timing
from radar.base.transactions import atomic
from radar.market import execution as execution16
from radar.portfolio import attribution as attribution20
from radar.portfolio import risk as risk19
from radar.strategy import multi_strategy as multi15

_FIELDS = {"diary20": set(), "saveDiary20": {"entry"}, "deleteDiary20": {"id"}}
OPERATIONS = set(_FIELDS)
_DEVIATIONS = (
    "按计划执行",
    "未按计划入场",
    "追涨",
    "过早卖出",
    "止损不及时",
    "仓位过重",
    "频繁交易",
    "无计划交易",
    "其他偏差",
)
_NOTES = {"id", "planId", "deviation", "tags", "note"}
_TRADE = {
    "code",
    "name",
    "buyDate",
    "sellDate",
    "buyPrice",
    "sellPrice",
    "qty",
    "buyFees",
    "sellFees",
    "strategy",
}
_FILTERS = {"query", "month", "strategy", "planId", "holding", "tag", "deviation"}


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS diary20_manual (
        id INTEGER PRIMARY KEY AUTOINCREMENT, mode TEXT NOT NULL, data TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS diary20_notes (
        mode TEXT NOT NULL, account INTEGER NOT NULL REFERENCES paper16_accounts(id),
        trade INTEGER NOT NULL REFERENCES paper16_trades(id), data TEXT NOT NULL,
        PRIMARY KEY (mode,account,trade))""")


def _account(core, key):
    if core.mode not in ("live", "demo") or type(key) is not int or not 0 <= key < 2**63:
        raise ValueError("请选择有效的日志账户")
    return paper16._account(core.db.connection, core.mode, key) if key else None


def _rows(core, account):
    db = core.db.connection
    if account:
        return attribution20.paper(db, core.mode, account)
    return attribution20.manual(db, core.mode)


def summary(core, account=0):
    """首页概览。只读当前账户，所有比率均基于已卖出交易。"""
    with atomic(core.db.connection):
        rows = _rows(core, _account(core, account))
        return attribution20.analyze(rows, details=False)[0]


def _text(value, size, title, *, multiline=False):
    extra = "\r\n\t　" if multiline else "　"
    if (
        not isinstance(value, str)
        or len(value) > size
        or any(not c.isprintable() and c not in extra for c in value)
    ):
        raise ValueError(f"{title}请填写有效文本，最多 {size} 字")
    return value.strip()


def _annotations(entry, old, plans, code, clock):
    deviation = entry.get("deviation", old.get("deviation", ""))
    if deviation not in ("", *_DEVIATIONS):
        raise ValueError("请选择有效的执行偏差")
    tags = entry.get("tags", old.get("tags", []))
    if not isinstance(tags, list) or len(tags) > 10:
        raise ValueError("最多填写 10 个标签")
    tags = list(dict.fromkeys(_text(t, 20, "标签") for t in tags))
    if "" in tags:
        raise ValueError("标签不能为空")
    note = _text(entry.get("note", old.get("note", "")), 2000, "笔记", multiline=True)
    snapshot = old.get("plan")
    original = snapshot and snapshot["id"]
    ref = entry.get("planId", original)
    if ref is None:
        snapshot = None
    elif paper16._id(ref, "交易计划") != original:
        plan = next((p for p in plans if p["id"] == ref), None)
        if not plan:
            raise ValueError("当前账户中没有此计划")
        snapshot = dict(plan, linkedAt=clock.isoformat(" ", timespec="seconds"), linkType="事后关联")
    # 保留关联时的原版本。即使计划已编辑、删除，改笔记也不会更换快照。
    if snapshot and snapshot["code"] != code:
        raise ValueError("只能关联同一股票的计划，修改股票前请先解除关联")
    return dict(deviation=deviation, tags=tags, note=note, plan=snapshot)


def _manual(entry, clock):
    code = entry.get("code")
    execution16.minimum(code)
    qty = entry.get("qty")
    if type(qty) is not int or not 1 <= qty <= 10**9:
        raise ValueError("股数须为 1 至 10 亿的整数")
    start, end = entry.get("buyDate"), entry.get("sellDate")
    if not paper16._valid_session(start) or not paper16._valid_session(end):
        raise ValueError("买卖日期须为 YYYY-MM-DD 格式的沪深交易日")
    if not start < end <= str(clock.date()):
        raise ValueError("卖出日须晚于买入日（T+1），且不能晚于今天")
    buy = risk19.cents(entry.get("buyPrice"), "买入价")
    sell = risk19.cents(entry.get("sellPrice"), "卖出价")
    fees = []
    for key, title in (("buyFees", "买入费用"), ("sellFees", "卖出费用")):
        value = entry.get(key, 0)
        fees.append(0 if type(value) in (int, float) and value == 0 else risk19.cents(value, title))
    if sell * qty <= fees[1]:
        raise ValueError("卖出金额须大于卖出费用")
    if max(buy * qty + fees[0], sell * qty) > 10**15:
        raise ValueError("单笔金额超出支持范围")
    return dict(
        code=code,
        name=_text(entry.get("name", ""), 32, "股票名称"),
        buyDate=start,
        sellDate=end,
        qty=qty,
        buyPrice=buy,
        sellPrice=sell,
        buyFees=fees[0],
        sellFees=fees[1],
        strategy=_text(entry.get("strategy", ""), 30, "策略"),
    )


def _save(core, account, entry, plans, clock):
    if not isinstance(entry, dict) or entry.keys() - (_NOTES if account else _NOTES | _TRADE):
        raise ValueError("日志字段无效，模拟记录仅可编辑复盘标注和计划关联")
    db, mode, key = core.db.connection, core.mode, entry.get("id")
    if account:
        owner = account["id"]
        trade = db.execute(
            """SELECT o.code,n.data FROM paper16_orders o JOIN paper16_trades t ON t.id=o.id
               LEFT JOIN diary20_notes n ON n.trade=t.id AND n.account=o.account AND n.mode=?
               WHERE o.account=? AND o.id=? AND o.status='filled' AND o.target<=?""",
            (mode, owner, paper16._id(key, "模拟成交"), account["day"]),
        ).fetchone()
        if not trade:
            raise ValueError("当前账户中没有此笔成交")
        notes = _annotations(entry, json.loads(trade[1] or "{}"), plans, trade[0], clock)
        db.execute(
            """INSERT INTO diary20_notes(mode,account,trade,data) VALUES(?,?,?,?)
               ON CONFLICT(mode,account,trade) DO UPDATE SET data=excluded.data""",
            (mode, owner, key, paper16._dump(notes)),
        )
        return key
    data, old = _manual(entry, clock), {}
    if key is not None:
        row = db.execute(
            "SELECT data FROM diary20_manual WHERE mode=? AND id=?",
            (mode, paper16._id(key, "手工日志")),
        ).fetchone()
        if not row:
            raise ValueError("当前账户中没有此笔手工日志")
        old = json.loads(row[0])
    data.update(_annotations(entry, old, plans, data["code"], clock))
    raw = paper16._dump(data)
    if key is None:
        return db.execute("INSERT INTO diary20_manual(mode,data) VALUES(?,?)", (mode, raw)).lastrowid
    db.execute("UPDATE diary20_manual SET data=? WHERE mode=? AND id=?", (raw, mode, key))
    return key


def _filters(raw):
    if not isinstance(raw, dict) or raw.keys() - _FILTERS:
        raise ValueError("日志筛选字段无效")
    f = {k: _text(v, 100, "筛选条件") for k, v in raw.items() if k != "planId" and v is not None}
    if raw.get("planId") not in (None, ""):
        f["planId"] = paper16._id(raw["planId"], "交易计划")
    if f.get("month"):
        try:
            d = date.fromisoformat(f["month"] + "-01")
            if d.isoformat()[:7] != f["month"]:
                raise ValueError()
        except ValueError:
            raise ValueError("月份须为 YYYY-MM 格式") from None
    if f.get("holding") and f["holding"] not in attribution20.HOLDING:
        raise ValueError("持有天数筛选无效")
    if f.get("deviation") and f["deviation"] not in ("未标注", *_DEVIATIONS):
        raise ValueError("执行偏差筛选无效")
    return {k: v for k, v in f.items() if v}


def _matches(row, filters):
    for key, value in filters.items():
        if key == "query":
            text = [row[k] for k in ("code", "name", "deviation", "strategy", "note")]
            if value.casefold() not in "\n".join(text + row["tags"]).casefold():
                return False
        elif key == "tag":
            if value not in row["tags"]:
                return False
        elif key == "strategy":
            if value != (row[key] or "未分类"):
                return False
        elif key == "deviation":
            if value != (row[key] or "未标注"):
                return False
        elif row[key] != value:
            return False
    return True


def request(core, op, x):
    if not isinstance(op, str) or op not in OPERATIONS or not isinstance(x, dict):
        raise ValueError("未知的交易日志操作或参数无效")
    if x.keys() - {"account", "mode", "filters"} - _FIELDS[op]:
        raise ValueError("交易日志请求字段无效")
    if x.get("mode", core.mode) != core.mode:
        raise ValueError("行情模式已切换，请重新打开交易日志")
    db, clock = core.db.connection, timing.now()
    filters = _filters(x.get("filters", {}))
    key = x.get("account", 0)
    with atomic(db):
        account = _account(core, key)
        plans = [
            dict(json.loads(raw), id=i)
            for i, raw in db.execute(
                "SELECT id,data FROM plans19 WHERE account=? ORDER BY id DESC", (key,)
            )
        ]
        message, saved = "", None
        if op == "saveDiary20":
            saved = _save(core, account, x.get("entry"), plans, clock)
            message = "已保存模拟成交标注" if account else "已保存手工交易"
        elif op == "deleteDiary20":
            if account:
                raise ValueError("模拟成交只读，不可删除")
            if not db.execute(
                "DELETE FROM diary20_manual WHERE mode=? AND id=?",
                (core.mode, paper16._id(x.get("id"), "手工日志")),
            ).rowcount:
                raise ValueError("当前账户中没有此笔手工日志")
            message = "已删除手工交易"
        day = clock.date()
        if not trading.is_session(day):
            day = trading.previous_session(day)
        accounts = [dict(id=0, name="手工日志", day=str(day))]
        accounts.extend(
            dict(r)
            for r in db.execute(
                "SELECT id,name,day FROM paper16_accounts WHERE mode=? ORDER BY id DESC", (core.mode,)
            )
        )
        rows = _rows(core, account)
        selected = [r for r in rows if _matches(r, filters)]
        stats, groups = attribution20.analyze(selected)
        strategies = sorted({r["strategy"] or "未分类" for r in rows})
        return dict(
            mode=core.mode,
            account=key,
            accounts=accounts,
            plans=plans,
            today=str(clock.date()),
            day=str(day),
            prevDay=str(trading.previous_session(day)),
            entries=[attribution20.display(r) for r in reversed(selected)],
            summary=stats,
            groups=groups,
            deviations=list(_DEVIATIONS),
            strategies=strategies,
            allStrategies=list(dict.fromkeys([*multi15.STRATEGIES, *strategies])),
            months=sorted({r["month"] for r in rows}, reverse=True),
            message=message,
            savedId=saved,
        )


_COLUMNS = {
    "mode": "行情模式",
    "account": "账户",
    "source": "来源",
    "id": "记录编号",
    "side": "类型",
    "code": "股票代码",
    "name": "股票名称",
    "strategy": "归因策略",
    "orderStrategy": "原委托策略",
    "buyDate": "买入日（模拟卖出取本轮首日）",
    "sellDate": "卖出日",
    "days": "持有自然日",
    "qty": "股数",
    "buyPrice": "买入均价",
    "sellPrice": "卖出价",
    "buyFees": "买费（卖出取分摊额）",
    "sellFees": "卖费",
    "paidFees": "本次实际税费",
    "cost": "含费买入成本",
    "proceeds": "卖出净收入",
    "pnl": "已实现净盈亏",
    "returnPct": "成本收益率(%)",
    "commission": "本次模拟佣金",
    "stamp": "本次模拟印花税",
    "transfer": "本次模拟过户费",
    "slippage": "本次模拟滑点（已含于价格）",
    "deviation": "执行情况",
    "tags": "标签",
    "note": "复盘笔记",
    "planId": "事后关联计划编号",
    "linkedAt": "事后关联时间",
    "plan": "事后关联计划快照(JSON)",
}


def _cell(v):
    # 防止外部行情、用户笔记或账户名被电子表格识别为公式，保留数值列的负号。
    if isinstance(v, str) and (
        unicodedata.normalize("NFKC", v).lstrip().startswith(("=", "+", "-", "@"))
        or v.startswith(("\r", "\n", "\t"))
    ):
        return "'" + v
    return v


def export_csv(core, x, path):
    """仅由原生文件对话框传入路径。成功落盘后再替换目标，返回实际导出行数。"""
    path = Path(path)
    if path.suffix.lower() != ".csv":
        raise ValueError("请使用 .csv 文件名")
    data = request(core, "diary20", x)
    rows = data["entries"]
    if not rows:
        raise ValueError("当前筛选下没有可导出的交易日志")
    name = next(a["name"] for a in data["accounts"] if a["id"] == data["account"])
    mode = "演示" if core.mode == "demo" else "联网"
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", dir=path.parent, delete=False, encoding="utf-8-sig", newline=""
        ) as out:
            temp = Path(out.name)
            writer = csv.writer(out)
            writer.writerow(_COLUMNS.values())
            for row in rows:
                plan = row["plan"]
                row.update(
                    mode=mode,
                    account=name,
                    source="模拟成交" if data["account"] else "手工交易",
                    side="买入" if row["side"] == "buy" else "卖出",
                    tags="、".join(row["tags"]),
                    linkedAt=plan["linkedAt"] if plan else "",
                    plan=paper16._dump(plan) if plan else "",
                )
                writer.writerow([_cell(row.get(k)) for k in _COLUMNS])
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return len(rows)
