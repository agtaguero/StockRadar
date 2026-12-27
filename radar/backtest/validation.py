"""按交易日留出或扩展训练窗口。每轮先按训练结果选定策略，再独立回放验证段。"""

import json
import os
import tempfile
import zlib
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from statistics import mean

from radar.backtest import daily as lab16
from radar.backtest import daily_portfolio as portfolio16
from radar.base import database as sqlite3
from radar.base.timing import now
from radar.strategy import signals as signals16

_MIN_DAYS = 20
_MIN_TRADES = 5


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS validation20_runs (
        id INTEGER PRIMARY KEY, created TEXT NOT NULL, title TEXT NOT NULL,
        overview TEXT NOT NULL, payload BLOB NOT NULL
    )""")


def _windows(days, p):
    """先锁定日历边界，余数从第一轮开始各补一天，缺行情也不移动边界。"""
    first = len(days) * p["trainPct"] // 100
    width, extra = divmod(len(days) - first, p["folds"])
    if first < 2 or width < 2:
        raise ValueError("训练和每段验证至少各需 2 个交易日，请延长区间、降低训练占比或减少轮数")
    windows = []
    for i in range(p["folds"]):
        end = first + width + (i < extra)
        windows.append((days[:first], days[first:end]))
        first = end
    return windows


def prepare(core, x):
    if not isinstance(x, dict):
        raise ValueError("请填写样本外验证参数")
    p = lab16.parameters(core, x)
    p.update(
        version="sr-2.0",
        split=True,
        folds=lab16._number(x.get("folds", 1), 1, 3, "验证轮数", integer=True),
        trainPct=lab16._number(x.get("trainPct", 60), 50, 80, "首次训练占比", integer=True),
    )
    _, days = signals16._calendar(p["start"], p["end"])
    _windows(days, p)
    return p


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise InterruptedError("样本外验证已取消")


def _period(data, signals, days, p, cancel, archive):
    """只交付本段的量价与信号。指数另保留此前收盘，仅用于入场环境分组。"""
    start, end = days[0], days[-1]
    selected = {day: signals[day] for day in days if day in signals}
    codes = {s["code"] for rows in selected.values() for s in rows}
    index = signals16._INDEX
    bars = {index: {d: b for d, b in data["bars"].get(index, {}).items() if d <= end}}
    for code in codes:
        _check(cancel)
        bars[code] = {d: b for d, b in data["bars"].get(code, {}).items() if start <= d <= end}
    book = dict(days=days, bars=bars, names={c: data["names"].get(c, c) for c in codes})
    result = portfolio16.run(book, selected, dict(p, start=start, end=end), cancel=cancel)
    metrics, curve = result["metrics"], result["curve"]
    count = sum(map(len, selected.values()))
    warnings = []
    if not count:
        warnings.append("本段无达标信号，请核对数据覆盖和筛选条件。")
    elif count == len(selected.get(end, ())):
        warnings.append("信号均在本段末日，不跨段执行。")
    elif not metrics["filled"]:
        reasons = Counter(r["reason"] for r in result["orders"] if not r["ok"])
        warnings.append("本段未成交。" + "、".join(f"{k} {n} 次" for k, n in reasons.most_common(3)))
    if archive is not None:
        covered = sum(day in archive for day in days)
        if covered < len(days):
            warnings.append(f"本段仅 {covered} / {len(days)} 个交易日有档案，空缺日不补算信号。")
    insufficient = len(days) < _MIN_DAYS or metrics["trades"] < _MIN_TRADES
    if insufficient:
        warnings.append(f"样本不足 · 本段 {len(days)} 个交易日，平仓 {metrics['trades']} 笔。")
    return dict(
        metrics,
        signalCount=count,
        signalDays=len(selected),
        openCount=len(result["positions"]),
        lastSignals=len(selected.get(end, ())),
        line=[r["returnPct"] for r in curve],
        benchmarkLine=[r["benchmarkPct"] for r in curve],
        insufficient=insufficient,
        warnings=warnings + result["warnings"],
    )


def _rank(rows):
    # 输入是固定策略目录顺序。无成交不能以空仓的 0% 压过实际发生亏损的策略。
    def key(row):
        m = row["train"]
        return not m["filled"], -m["totalReturn"], m["maxDrawdown"], -m["trades"]

    rows.sort(key=key)
    for i, row in enumerate(rows, 1):
        row["rank"] = i if row["train"]["filled"] else None
    return rows[0]["strategy"] if rows[0]["rank"] else None


def _summary(folds):
    picked = [f["rows"][0] for f in folds if f["winner"]]
    tests = [r["test"] for r in picked]
    returns = [m["totalReturn"] for m in tests]
    excess = [m["excessReturn"] for m in tests if m["excessReturn"] is not None]
    return dict(
        selectedFolds=len(picked),
        activeFolds=sum(m["filled"] > 0 for m in tests),
        positiveFolds=sum(r > 0 for r in returns),
        benchmarkFolds=len(excess),
        beatFolds=sum(e > 0 for e in excess),
        meanReturn=round(mean(returns), 6) if returns else None,
        meanExcess=round(mean(excess), 6) if excess else None,
        worstDrawdown=max((m["maxDrawdown"] for m in tests), default=None),
        minReturn=min(returns, default=None),
        maxReturn=max(returns, default=None),
        trades=sum(m["trades"] for m in tests),
        filled=sum(m["filled"] for m in tests),
        insufficient=len(picked) < len(folds)
        or any(r["train"]["insufficient"] or r["test"]["insufficient"] for r in picked),
    )


def _bounds(days):
    return dict(start=days[0], end=days[-1], days=len(days), dates=days)


def compute(path, p, cancel, progress):
    _check(cancel)
    url = Path(path).resolve().as_uri() + "?mode=ro"
    archive = None
    with closing(sqlite3.connect(url, uri=True, timeout=8)) as db:
        db.row_factory = sqlite3.Row
        if p["source"] == "journal":
            # 档案覆盖率和信号使用同一读快照。历史重算仍让 signals16 在评分前释放快照。
            db.execute("BEGIN")
            archive = {
                day
                for (day,) in db.execute(
                    "SELECT day FROM journal15_days WHERE day BETWEEN ? AND ?", (p["start"], p["end"])
                )
            }
        data, signals, info = signals16.prepare(db, p, cancel=cancel, progress=progress)
    _check(cancel)
    by_strategy = {s: defaultdict(list) for s in p["strategies"]}
    for day, records in signals.items():
        _check(cancel)
        for row in records:
            by_strategy[row["strategy"]][day].append(row)

    folds = []
    for index, (train, test) in enumerate(_windows(data["days"], p), 1):

        def replay(strategy, days, label, number):
            _check(cancel)
            progress(
                f"第 {index} / {p['folds']} 轮 · {label} {number} / {len(by_strategy)} · {strategy}"
            )
            _check(cancel)
            return _period(
                data, by_strategy[strategy], days, dict(p, strategies=[strategy]), cancel, archive
            )

        rows = [
            dict(strategy=s, train=replay(s, train, "训练", n)) for n, s in enumerate(by_strategy, 1)
        ]
        winner = _rank(rows)
        for n, row in enumerate(rows, 1):
            row["test"] = replay(row["strategy"], test, "验证", n)
        folds.append(
            dict(index=index, train=_bounds(train), test=_bounds(test), winner=winner, rows=rows)
        )

    _check(cancel)
    summary = _summary(folds)
    missing = [s for s, count in info["available"].items() if not count]
    if missing:
        info["warnings"].append("全区间缺少可评分记录 · " + "、".join(missing))
    if summary["selectedFolds"] < p["folds"]:
        info["warnings"].append("训练无成交的轮次未选定策略，不计入验证汇总。")
    if summary["activeFolds"] < summary["selectedFolds"]:
        info["warnings"].append("入选策略在部分验证段未成交，该段按空仓 0% 计入均值。")
    short = [
        str(f["index"])
        for f in folds
        if f["winner"] and any(f["rows"][0][k]["insufficient"] for k in ("train", "test"))
    ]
    if short:
        info["warnings"].append(
            f"第 {'、'.join(short)} 轮样本不足 · 入选策略的训练或验证段少于 {_MIN_DAYS} 日或平仓不足 {_MIN_TRADES} 笔。"
        )
    return dict(params=p, info=info, folds=folds, summary=summary)


def save(db, p, result):
    """整份报告一次入库，独立于回测批次和可变的本地行情。"""
    if (
        not isinstance(result, dict)
        or result.get("params") != p
        or len(result.get("folds", [])) != p["folds"]
        or "summary" not in result
        or "info" not in result
        or any(
            sorted(r.get("strategy", "") for r in f.get("rows", []) if "train" in r and "test" in r)
            != sorted(p["strategies"])
            for f in result["folds"]
        )
    ):
        raise ValueError("验证未全部完成，未保存部分报告")
    summary = result["summary"]
    title = f"{len(p['strategies'])} 项策略 · " + (
        "单次留出" if p["folds"] == 1 else f"{p['folds']} 轮滚动验证"
    )
    overview = {k: p[k] for k in ("start", "end", "source", "poolName", "folds", "trainPct")}
    overview.update(meanReturn=summary["meanReturn"], insufficient=summary["insufficient"])
    payload = zlib.compress(lab16._json(result).encode(), 3)
    with db:
        return db.execute(
            "INSERT INTO validation20_runs(created,title,overview,payload) VALUES(?,?,?,?)",
            (now().isoformat(" ", timespec="seconds"), title, lab16._json(overview), payload),
        ).lastrowid


def recent(db):
    return [
        dict(json.loads(overview), id=key, created=created, title=title)
        for key, created, title, overview in db.execute(
            "SELECT id,created,title,overview FROM validation20_runs ORDER BY id DESC LIMIT 25"
        )
    ]


def report(db, key):
    if type(key) is str and key.isdecimal() and len(key) <= 19:
        key = int(key)
    if type(key) is not int or not 0 < key < 2**63:
        raise ValueError("验证报告编号无效")
    row = db.execute("SELECT created,title,payload FROM validation20_runs WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("当前行情库没有此验证报告")
    try:
        return dict(json.loads(zlib.decompress(row[2])), id=key, created=row[0], title=row[1])
    except (zlib.error, ValueError, TypeError) as exc:
        raise ValueError("验证报告损坏，无法读取") from exc


def export_csv(db, key, path):
    """一轮中每项策略分别列出训练、验证两行，排名始终来自训练段。"""
    path = Path(path)
    if path.suffix.lower() != ".csv":
        raise ValueError("请使用 .csv 文件名")
    result = report(db, key)
    p = result["params"]
    rows = []
    for fold in result["folds"]:
        for row in fold["rows"]:
            for period, label in (("train", "训练"), ("test", "验证")):
                metrics = row[period]
                rows.append(
                    dict(
                        metrics,
                        **fold[period],
                        **p["costs"],
                        id=result["id"],
                        created=result["created"],
                        mode="模拟" if p["mode"] == "demo" else "联网",
                        source="历史重算" if p["source"] == "history" else "档案回放",
                        pool=p["poolName"],
                        index=fold["index"],
                        rank=row["rank"],
                        strategy=row["strategy"],
                        chosen=fold["winner"] == row["strategy"],
                        period=label,
                        warnings=" / ".join(metrics["warnings"]),
                    )
                )
    columns = dict(
        id="报告编号",
        created="生成时间",
        mode="行情",
        source="信号来源",
        pool="股票池",
        index="轮次",
        rank="训练排名",
        strategy="策略",
        chosen="训练入选",
        period="区间",
        start="开始",
        end="结束",
        days="交易日数",
        signalCount="信号数",
        filled="成交委托数",
        rejected="拒单数",
        trades="平仓数",
        openCount="期末持仓数",
        initial="初始资金（元）",
        final="期末净资产（元）",
        totalReturn="收益率（%）",
        maxDrawdown="最大回撤（%）",
        benchmarkReturn="沪深300（%）",
        excessReturn="超额（百分点）",
        winRate="平仓胜率（%）",
        fees="费用（元）",
        slippage="滑点（元）",
        commissionBps="佣金（万分之）",
        minCommission="最低佣金（元）",
        stampBps="印花税（万分之）",
        transferBps="过户费（万分之）",
        slippageBps="单边滑点（万分之）",
        insufficient="样本不足",
        warnings="本段提示",
    )
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as dest:
            temp = Path(dest.name)
            dest.write(lab16._csv(rows, columns))
        os.replace(temp, path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
