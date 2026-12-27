"""本地回测的股票范围、参数检查、独立组合和可复查的结果快照。"""

import csv
import io
import json
import math
import os
import re
import tempfile
import zlib
from contextlib import closing
from datetime import date
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from radar.backtest import daily_portfolio as portfolio16
from radar.base import database as sqlite3
from radar.base import sessions as trading
from radar.base.symbols import STOCK
from radar.base.timing import now
from radar.market import execution as execution16
from radar.strategy import multi_strategy as multi15
from radar.strategy import signals as signals16
from radar.strategy.classic import _excluded

VERSION = "sr-1.6"
_POOL_NAMES = {"local": "本地股票", "watch": "自选股票", "custom": "指定股票", "archive": "全部归档股票"}
_DEFAULT = dict(
    capital=100000,
    maxPositions=5,
    holdingDays=5,
    stopLoss=5,
    takeProfit=10,
    minScore=75,
    source="history",
    split=True,
    pickedOnly=True,
)


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS lab16_runs (
        id INTEGER PRIMARY KEY, created TEXT NOT NULL, title TEXT NOT NULL, params TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS lab16_results (
        id INTEGER PRIMARY KEY, run INTEGER NOT NULL REFERENCES lab16_runs(id),
        overview TEXT NOT NULL, payload BLOB NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS lab16_batch ON lab16_results(run,id)")


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _day(value):
    try:
        d = date.fromisoformat(value)
        if d.isoformat() == value and d.year >= 1990:
            return d
    except (ValueError, TypeError):
        pass
    raise ValueError("请输入有效的回测日期")


def _last_close():
    t = now()
    return (
        t.date() if t.hour >= 15 and trading.is_session(t.date()) else trading.previous_session(t.date())
    )


def _universe(core):
    watch = dict(core.db.connection.execute("SELECT code,group_name FROM watch"))

    def active(code):
        return (
            STOCK.fullmatch(code)
            and code in core.q
            and not _excluded(core.q[code])
            and watch.get(code) != "黑名单"
            and (core.config["growth"] or not code.startswith("30"))
            and (core.config["tech"] or not code.startswith("68"))
        )

    local = sorted(c for c in core.bars_available if active(c))
    return dict(local=local, watch=[c for c in local if c in watch])


def _bounds(core):
    row = core.db.connection.execute(
        """SELECT MIN(date),MAX(date) FROM bars
        WHERE finalized=1 AND length(code)=6 AND date<=?""",
        (_last_close().isoformat(),),
    ).fetchone()
    return row[0] or "", row[1] or ""


def options(core):
    db = core.db.connection
    pools = _universe(core)
    first, last = _bounds(core)
    start = ""
    if first:
        warm = _day(first)
        for _ in range(59):
            warm = trading.next_session(warm)
        recent = _day(last)
        for _ in range(119):
            recent = trading.previous_session(recent)
        start = str(max(recent, warm)) if str(warm) < last else max(first, str(recent))
    archive = db.execute("SELECT MIN(day),MAX(day),COUNT(*) FROM journal15_days").fetchone()
    default = dict(
        _DEFAULT,
        strategies=list(multi15.STRATEGIES),
        pool="local" if len(pools["local"]) <= 200 else "watch",
        start=start,
        end=last,
        codes=[],
        costs=execution16.DEFAULT_COSTS,
        minScore=max(75, core.config["minScore"]),
    )
    return dict(
        defaults=default,
        allStrategies=list(multi15.STRATEGIES),
        first=first,
        last=last,
        poolCounts={k: len(v) for k, v in pools.items()},
        weights=core.weights15,
        archive=dict(first=archive[0], last=archive[1], count=archive[2]),
        runs=recent_runs(db),
        growth=core.config["growth"],
        tech=core.config["tech"],
    )


def _number(v, lo, hi, title, *, integer=False):
    if (
        type(v) not in (int, float)
        or not lo <= v <= hi
        or not math.isfinite(v)
        or (integer and v != int(v))
    ):
        raise ValueError(f"{title}须在 {lo} 至 {hi} 之间" + ("，且为整数" if integer else ""))
    return int(v) if integer else v


def _custom(raw):
    if isinstance(raw, str):
        raw = re.split(r"[\s,，、;；]+", raw.strip())
    if (
        not isinstance(raw, list)
        or not raw
        or any(not isinstance(v, str) or not STOCK.fullmatch(v) for v in raw)
    ):
        raise ValueError("请输入沪深 A 股六位代码，多个代码可用空格或逗号分隔")
    return list(dict.fromkeys(raw))


def parameters(core, x):
    p = {**_DEFAULT, **x}
    start, end = _day(p.get("start")), _day(p.get("end"))
    first, last = _bounds(core)
    if not last:
        raise ValueError("没有已收盘日线，请先刷新或导入")
    if not first <= str(start) < str(end) <= last:
        raise ValueError(f"回测起止日须在 {first} 至 {last} 内，结束日晚于开始日")
    if not all(map(trading.is_session, (start, end))):
        raise ValueError("起止日须为交易日")
    if (
        p["source"] not in ("history", "journal")
        or type(p["split"]) is not bool
        or type(p["pickedOnly"]) is not bool
    ):
        raise ValueError("信号来源或回测方式无效")
    journal = p["source"] == "journal"
    if (
        journal
        and not core.db.connection.execute(
            "SELECT 1 FROM journal15_days WHERE day BETWEEN ? AND ?", (str(start), str(end))
        ).fetchone()
    ):
        raise ValueError("区间内没有多策略档案，可改用历史重算或先完成盘后扫描")
    names = p.get("strategies")
    if not isinstance(names, list) or not names or any(s not in multi15.STRATEGIES for s in names):
        raise ValueError("请至少选择一项有效策略")
    pool = p.get("pool", "archive" if journal else "local")
    if pool == "custom":
        codes = _custom(p.get("codes"))
        if not journal:
            blocked = {
                r[0]
                for r in core.db.connection.execute("SELECT code FROM watch WHERE group_name='黑名单'")
            }
            missing = [
                c
                for c in codes
                if c not in core.bars_available
                or c not in core.q
                or c in blocked
                or _excluded(core.q[c])
            ]
            if missing:
                raise ValueError(
                    "指定代码未加载日线、已列入黑名单或不符合范围 · " + "、".join(missing[:5])
                )
    elif journal and pool == "archive":
        codes = []
    elif not journal and pool in ("local", "watch"):
        codes = _universe(core)[pool]
        if not codes:
            raise ValueError("股票池为空，请先添加自选或加载个股日线")
    else:
        raise ValueError("股票池与信号来源不匹配")
    if not journal and len(codes) > 200:
        raise ValueError("历史重算每次最多 200 只，请选择自选或指定股票")
    sessions = 1
    d = start
    while d < end:
        d = trading.next_session(d)
        sessions += 1
        if sessions > 650:
            raise ValueError("单次最多回测 650 个交易日")
    if not journal and sessions * len(codes) > 50000:
        raise ValueError("股票数与交易日数相乘超出 50,000，请缩短区间或减少股票")
    capital = _number(p["capital"], 100, 100000000, "初始资金")
    if round(capital, 2) != capital:
        raise ValueError("初始资金最多保留两位小数")
    return dict(
        version=VERSION,
        mode=core.mode,
        source=p["source"],
        pool=pool,
        poolName=_POOL_NAMES[pool],
        codes=codes,
        strategies=[s for s in multi15.STRATEGIES if s in names],
        split=p["split"],
        start=str(start),
        end=str(end),
        capital=capital,
        maxPositions=_number(p["maxPositions"], 1, 50, "最多持仓数", integer=True),
        holdingDays=_number(p["holdingDays"], 1, 650, "持有交易日", integer=True),
        stopLoss=_number(p["stopLoss"], 0, 100, "止损幅度"),
        takeProfit=_number(p["takeProfit"], 0, 1000, "止盈幅度"),
        minScore=_number(p["minScore"], 75, 100, "信号最低分", integer=True),
        weights=core.weights15.copy() if not journal else {},
        pickedOnly=journal and p["pickedOnly"],
        costs=execution16.validate_costs(p.get("costs")),
    )


def label(p):
    names = p["strategies"]
    if len(names) == 1:
        return names[0]
    return f"{len(names)} 项策略" + ("独立对比" if p["split"] else "合并组合")


def compute(path, p, cancel, progress):
    def check():
        if cancel.is_set():
            raise InterruptedError("已取消回测")

    check()
    url = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(url, uri=True, timeout=8)) as db:
        db.row_factory = sqlite3.Row
        data, signals, info = signals16.prepare(db, p, cancel=cancel, progress=progress)
    check()
    groups = [[s] for s in p["strategies"]] if p["split"] else [p["strategies"]]
    results = []
    for index, names in enumerate(groups, 1):
        check()
        curr = dict(p, strategies=names)
        title = label(curr)
        progress(f"撮合与统计 · {index} / {len(groups)} · {title}")
        selected = {day: [r for r in rows if r["strategy"] in names] for day, rows in signals.items()}
        count = sum(map(len, selected.values()))
        available = info.get("available") or {}
        eligible = sum(available.get(s, 0) for s in names) if available else None
        details = dict(
            info,
            signalCount=count,
            signalDays=sum(bool(rows) for rows in selected.values()),
            warnings=list(info.get("warnings", [])),
        )
        if eligible == 0:
            details["warnings"].insert(0, "所选策略缺少可评分记录。请检查日线、竞价、行业或归档覆盖。")
        elif not count:
            details["warnings"].insert(0, "区间内没有达到筛选条件的交易信号。")
        elif count == len(selected.get(p["end"], [])):
            details["warnings"].insert(
                0, "所有信号都在区间末日，需补充下一交易日的收盘日线并延长回测区间。"
            )
        if p["source"] == "journal":
            details["symbolCount"] = len({r["code"] for rows in selected.values() for r in rows})
            details["warnings"].append("仅在有原始归档的日期筛选，归档日期之外不补造信号。")
        report = portfolio16.run(data, selected, curr, cancel=cancel)
        check()
        curve = report["curve"]
        summary = dict(
            title=title,
            metrics=report["metrics"],
            signalCount=count,
            available=eligible,
            symbolCount=details["symbolCount"],
            tradingDays=len(curve),
            filled=sum(o["ok"] for o in report["orders"]),
            openCount=len(report["positions"]),
            rejects=sum(not o["ok"] for o in report["orders"]),
            line=[row["returnPct"] for row in curve],
        )
        payload = dict(report, title=title, params=curr, info=details)
        results.append((_json(summary), zlib.compress(_json(payload).encode(), 3)))
    check()
    return results


def save(db, p, results):
    expected = len(p["strategies"]) if p["split"] else 1
    if len(results) != expected:
        raise ValueError("回测未全部完成，未保存部分报告")
    with db:
        key = db.execute(
            "INSERT INTO lab16_runs(created,title,params) VALUES(?,?,?)",
            (now().isoformat(" ", timespec="seconds"), label(p), _json(p)),
        ).lastrowid
        db.executemany(
            "INSERT INTO lab16_results(run,overview,payload) VALUES(?,?,?)",
            ((key, overview, payload) for overview, payload in results),
        )
    return key


def recent_runs(db, before=None):
    return [
        dict(
            id=k,
            created=stamp,
            title=title,
            start=p["start"],
            end=p["end"],
            source=p["source"],
            poolName=p["poolName"],
            capital=p["capital"],
        )
        for k, stamp, title, params in db.execute(
            "SELECT id,created,title,params FROM lab16_runs WHERE id<? ORDER BY id DESC LIMIT 25",
            (int(before) if before else 2**63 - 1,),
        )
        for p in [json.loads(params)]
    ]


def batch(db, key):
    row = db.execute("SELECT created,title,params FROM lab16_runs WHERE id=?", (int(key),)).fetchone()
    if not row:
        raise ValueError("当前行情库没有此回测")
    items = [
        dict(json.loads(data), id=i)
        for i, data in db.execute(
            "SELECT id,overview FROM lab16_results WHERE run=? ORDER BY id", (int(key),)
        )
    ]
    return dict(id=int(key), created=row[0], title=row[1], params=json.loads(row[2]), items=items)


def report(db, key):
    row = db.execute(
        """SELECT r.created,t.run,t.payload FROM lab16_results t JOIN lab16_runs r ON r.id=t.run
                      WHERE t.id=?""",
        (int(key),),
    ).fetchone()
    if not row:
        raise ValueError("当前行情库没有此报告")
    return dict(json.loads(zlib.decompress(row[2])), id=int(key), created=row[0], run=row[1])


def _csv(rows, columns):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(columns.values())
    for row in rows:
        values = []
        for key in columns:
            v = row.get(key)
            if key == "side":
                v = {"buy": "买入", "sell": "卖出"}.get(v, v)
            if type(v) is bool:
                v = "是" if v else "否"
            # Spreadsheet cells supplied by a quote server or a CSV must stay plain text.
            if isinstance(v, str) and (
                v.lstrip().startswith(("=", "+", "-", "@")) or v.startswith(("\r", "\n", "\t"))
            ):
                v = "'" + v
            values.append(v)
        writer.writerow(values)
    return stream.getvalue().encode("utf-8-sig")


def export_zip(db, keys, path):
    """按选择导出回测报告，原始 JSON 保留代码前导零及完整精度。"""
    if not isinstance(keys, list) or not 1 <= len(keys) <= 48 or any(type(k) is not int for k in keys):
        raise ValueError("请选择要导出的回测报告")
    path = Path(path)
    if path.suffix.lower() != ".zip":
        raise ValueError("请使用 .zip 文件名")
    temp = None
    summary = []
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as dest:
            temp = Path(dest.name)
            with ZipFile(dest, "w", compression=ZIP_DEFLATED) as out:
                for key in dict.fromkeys(keys):
                    data = report(db, key)
                    prefix = f"{key:04d}/"
                    params = data["params"]
                    summary.append(
                        dict(
                            id=key,
                            title=data["title"],
                            source="历史重算" if params["source"] == "history" else "收盘档案",
                            start=params["start"],
                            end=params["end"],
                            signals=data["info"]["signalCount"],
                            **data["metrics"],
                        )
                    )
                    out.writestr(prefix + "完整报告.json", _json(data).encode())
                    out.writestr(
                        prefix + "每日净值.csv",
                        _csv(
                            data["curve"],
                            dict(
                                date="日期",
                                equity="净资产（元）",
                                cash="现金（元）",
                                marketValue="持仓市值（元）",
                                positions="持仓数",
                                returnPct="累计收益率（%）",
                                benchmarkPct="沪深300（%）",
                                drawdown="回撤（%）",
                            ),
                        ),
                    )
                    out.writestr(
                        prefix + "委托.csv",
                        _csv(
                            data["orders"],
                            dict(
                                signalDate="信号日",
                                date="执行日",
                                code="代码",
                                name="名称",
                                strategy="策略",
                                side="方向",
                                ok="是否成交",
                                qty="股数",
                                price="成交价",
                                cashFlow="现金变动（元）",
                                commission="佣金（元）",
                                stamp="印花税（元）",
                                transfer="过户费（元）",
                                fees="费用（元）",
                                slippage="滑点（元）",
                                reason="说明",
                            ),
                        ),
                    )
                    out.writestr(
                        prefix + "已平仓.csv",
                        _csv(
                            data["trades"],
                            dict(
                                code="代码",
                                name="名称",
                                strategy="策略",
                                entryDate="买入日",
                                exitDate="卖出日",
                                entryPrice="买入价",
                                exitPrice="卖出价",
                                qty="股数",
                                pnl="净盈亏（元）",
                                returnPct="收益率（%）",
                                reason="卖出原因",
                            ),
                        ),
                    )
                    out.writestr(
                        prefix + "期末持仓.csv",
                        _csv(
                            data["positions"],
                            dict(
                                code="代码",
                                name="名称",
                                strategy="策略",
                                entryDate="买入日",
                                qty="股数",
                                entryPrice="买入成交价",
                                cost="买入总成本（元）",
                                price="估值价",
                                marketValue="市值（元）",
                                pnl="浮动盈亏（元）",
                                returnPct="收益率（%）",
                            ),
                        ),
                    )
                out.writestr(
                    "汇总.csv",
                    _csv(
                        summary,
                        dict(
                            id="报告编号",
                            title="策略",
                            source="信号来源",
                            start="开始",
                            end="结束",
                            signals="信号数",
                            initial="初始资金（元）",
                            final="期末净资产（元）",
                            totalReturn="收益率（%）",
                            benchmarkReturn="沪深300（%）",
                            excessReturn="超额（百分点）",
                            maxDrawdown="最大回撤（%）",
                            winRate="已平仓胜率（%）",
                            trades="平仓数",
                            fees="费用（元）",
                            slippage="滑点（元）",
                        ),
                    ),
                )
        os.replace(temp, path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
