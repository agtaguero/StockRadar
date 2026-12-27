"""自定义规则的收盘事件研究。先固定入选记录，再独立计算后续表现。"""

import json
import os
import tempfile
import zlib
from collections import defaultdict, deque
from contextlib import closing
from datetime import date
from math import fsum
from pathlib import Path
from statistics import median

from radar.backtest import daily as lab16
from radar.base import database as sqlite3
from radar.base import sessions as trading
from radar.base.timing import now
from radar.strategy import rules as rules21
from radar.strategy import signals as signals16

_PERIODS = (1, 3, 5, 10, 20)
_POOLS = dict(local="本地股票", watch="我的自选", positions="手动持仓", custom="指定代码")
_MAX_ROWS = 5000
_STATES = dict(ok="可用", pending="未到期", missing="缺失")


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS study22_runs (
        id INTEGER PRIMARY KEY, created TEXT NOT NULL, title TEXT NOT NULL,
        overview TEXT NOT NULL, payload BLOB NOT NULL
    )""")


def options(core):
    menu = rules21.request(core, "rules21", {})
    start = menu["last"]
    if start:
        day = date.fromisoformat(start)
        for _ in range(119):
            day = trading.previous_session(day)
        start = max(menu["first"], day.isoformat())
    defaults = dict(
        start=start,
        end=menu["last"],
        pool="watch" if menu["poolCounts"]["local"] > 200 else "local",
        codes=[],
        rule=menu["templates"][0],
        dedupe=True,
    )
    return dict(
        defaults=defaults,
        runs=recent(core.db.connection),
        **{k: menu[k] for k in ("templates", "rules", "metrics", "first", "last", "poolCounts")},
    )


def prepare(core, x):
    if not isinstance(x, dict):
        raise ValueError("请填写历史检验参数")
    rule = rules21.normalize(x.get("rule"))
    pool = x.get("pool", "local")
    dedupe = x.get("dedupe", True)
    if not isinstance(pool, str) or pool not in _POOLS or type(dedupe) is not bool:
        raise ValueError("股票池或剔除重叠信号选项无效")
    codes = rules21.universe(core, pool, x.get("codes"))
    if not codes or len(codes) > 200:
        raise ValueError("历史检验限 1 至 200 只股票，请检查股票池或指定代码")
    first, last = rules21._bounds(core)
    last = min(last, lab16._last_close().isoformat())
    if not last:
        raise ValueError("没有已收盘日线，请先刷新或导入")
    start, end = lab16._day(x.get("start")), lab16._day(x.get("end"))
    if not first <= str(start) <= str(end) <= last:
        raise ValueError(f"信号起止日须在 {first} 至 {last} 内，结束日不能早于开始日")
    if not trading.is_session(start) or not trading.is_session(end):
        raise ValueError("信号起止日须为交易日")
    _, days = signals16._calendar(str(start), str(end))
    if len(days) * len(codes) > 50000:
        raise ValueError("股票数乘信号交易日数不能超过 50,000，请缩短区间或减少股票")
    return dict(
        version="sr-2.2",
        mode=core.mode,
        rule=rule,
        start=str(start),
        end=str(end),
        asOf=last,
        pool=pool,
        poolName=_POOLS[pool],
        codes=codes,
        dedupe=dedupe,
    )


def _evidence(checks):
    reasons = []
    for item in checks:
        label, unit = item["label"], item["unit"]
        if item["passed"] is None:
            reasons.append(f"{label}缺失（{item['reason']}）")
            continue
        state = "满足" if item["passed"] else "未满足"
        reasons.append(f"{label} {item['actual']}{unit}（{item['op']} {item['value']}{unit}，{state}）")
    return " / ".join(reasons)


def _signals(p, before, days, bars, names, info, check, progress):
    """逐股向前推进。中断后只用其后的连续窗口，允许“任一满足”独立判断短周期。"""
    rows = []
    size = rules21.lookback(p["rule"])
    calendar = before + days
    for i, code in enumerate(p["codes"], 1):
        if i == 1 or i % 5 == 0 or i == len(p["codes"]):
            progress(f"逐日检验 · {i} / {len(p['codes'])} 只 · {code}")
        window = deque(maxlen=size)
        next_allowed = 0
        for j, day in enumerate(calendar):
            check()
            bar = bars[code].get(day)
            if not bar:
                window.clear()
                continue
            if window and bar.get("prev", window[-1]["close"]) != window[-1]["close"]:
                window.clear()
            window.append(bar)
            if j < len(before):
                continue
            hit = rules21.evaluate_window(p["rule"], list(window))
            if not hit["available"]:
                continue
            info["available"] += 1
            if not hit["matched"]:
                continue
            info["rawCount"] += 1
            if p["dedupe"] and j < next_allowed:
                continue
            next_allowed = j + _PERIODS[-1] + 1
            if len(rows) >= _MAX_ROWS:
                raise ValueError("入选信号超过 5,000 条，请剔除重叠信号、收紧条件或缩小检验范围")
            rows.append(
                dict(
                    date=day,
                    code=code,
                    name=names[code],
                    close=bar["close"],
                    reason=_evidence(hit["checks"]),
                )
            )
    # 同一天按股票代码升序，日期从新到旧。
    rows.sort(key=lambda row: row["date"], reverse=True)
    return rows


def _change(start, end):
    if start and end:
        return round((end["close"] / start["close"] - 1) * 100, 6)
    return None


def _measure(series, index, day, target, n, as_of):
    pending = target > as_of
    end = None if pending else series.get(target)
    change = _change(series[day], end)
    benchmark = None if pending else _change(index.get(day), index.get(target))
    return dict(
        days=n,
        date=target,
        status="pending" if pending else "missing" if end is None else "ok",
        close=end["close"] if end else None,
        change=change,
        benchmark=benchmark,
        excess=round(change - benchmark, 6) if change is not None and benchmark is not None else None,
    )


def _summary(rows):
    result = []
    for i, n in enumerate(_PERIODS):
        items = [r["forward"][i] for r in rows]
        values = [x["change"] for x in items if x["change"] is not None]
        excess = [x["excess"] for x in items if x["excess"] is not None]
        count = len(values)
        pending = sum(x["status"] == "pending" for x in items)
        bins = [
            sum(v < -5 for v in values),
            sum(-5 <= v < 0 for v in values),
            values.count(0),
            sum(0 < v <= 5 for v in values),
            sum(v > 5 for v in values),
        ]
        result.append(
            dict(
                days=n,
                available=count,
                missing=len(items) - count - pending,
                pending=pending,
                winRate=round(100 * (bins[3] + bins[4]) / count, 6) if count else None,
                mean=round(fsum(values) / count, 6) if count else None,
                median=round(median(values), 6) if count else None,
                min=min(values, default=None),
                max=max(values, default=None),
                bins=bins,
                paired=len(excess),
                excess=round(fsum(excess) / len(excess), 6) if excess else None,
            )
        )
    return result


def compute(path, params, cancel, progress):
    def check():
        if cancel is not None and cancel.is_set():
            raise InterruptedError("历史检验已取消")

    check()
    p = params
    before, days = signals16._calendar(p["start"], p["end"])
    before = before[-max(1, rules21.lookback(p["rule"]) - 1) :]
    dates = days.copy()
    for _ in range(_PERIODS[-1]):
        dates.append(trading.next_session(date.fromisoformat(dates[-1])).isoformat())
    as_of = min(p["asOf"], lab16._last_close().isoformat())
    if as_of < days[-1]:
        raise ValueError("数据截至日早于信号结束日，请重新选择已收盘区间")
    warnings = [
        "沿用当前股票池和简称，存在幸存者偏差。未复权收盘涨跌可能受除权影响，未计成交限制和费用，不能视为实际交易收益。"
    ]
    if not all(trading.verified(date.fromisoformat(day)) for day in before + dates):
        warnings.append("部分交易日超出已核对的休市安排，按工作日估算。")
    info = dict(
        warnings=warnings,
        dayCount=len(days),
        symbolCount=len(p["codes"]),
        asOf=as_of,
        available=0,
        rawCount=0,
        missingBars=0,
    )
    # 只读同一份行情快照，计算前释放读锁。观察期可延伸至信号结束日之后。
    url = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(url, uri=True, timeout=8)) as db:
        db.execute("BEGIN")
        names, _ = signals16._labels(db, {"quotes"}, p["codes"], info)
        bars = signals16._load(
            db, p["codes"], {}, before, [d for d in dates if d <= as_of], info, check, progress
        )
    rows = _signals(p, before, days, bars, names, info, check, progress)
    info.update(
        signalDays=len({r["date"] for r in rows}),
        signalCount=len(rows),
        skipped=info["rawCount"] - len(rows),
        missing=len(days) * len(p["codes"]) - info["available"],
    )
    if info["missing"]:
        warnings.append(f"{info['missing']} 个股票交易日缺少有效日线或规则所需数据，无法判断。")
    if not rows:
        warnings.append("没有入选信号，请核对日线覆盖、规则条件和股票池。")
    progress("统计收盘后表现与沪深300超额")
    check()
    positions = {d: i for i, d in enumerate(days)}
    groups = defaultdict(list)
    for row in rows:
        check()
        day = row["date"]
        row["forward"] = [
            _measure(bars[row["code"]], bars[signals16._INDEX], day, dates[positions[day] + n], n, as_of)
            for n in _PERIODS
        ]
        groups[day[:7]].append(row)
    months = [
        dict(month=m, count=len(groups[m]), summary=_summary(groups[m]))
        for m in sorted({d[:7] for d in days}, reverse=True)
    ]
    summary = _summary(rows)
    if rows and any(item["available"] < 20 for item in summary):
        warnings.append("部分周期可用信号不足 20 条，样本较少，请谨慎解读。")
    check()
    return dict(params=p, info=info, summary=summary, months=months, rows=rows, metrics=rules21.METRICS)


def _complete(result):
    def summary_ok(items, count):
        return tuple(x["days"] for x in items) == _PERIODS and all(
            x["available"] + x["missing"] + x["pending"] == count and sum(x["bins"]) == x["available"]
            for x in items
        )

    try:
        rows, months, info = result["rows"], result["months"], result["info"]
        return (
            bool(months and result["metrics"] and result["params"])
            and len(rows) == info["signalCount"] == info["rawCount"] - info["skipped"]
            and summary_ok(result["summary"], len(rows))
            and sum(m["count"] for m in months) == len(rows)
            and all(summary_ok(m["summary"], m["count"]) for m in months)
            and all(tuple(x["days"] for x in row["forward"]) == _PERIODS for row in rows)
        )
    except (KeyError, TypeError):
        return False


def save(db, params, result):
    """只收完整的一次性快照，后续修改原规则、行情或股票池不影响历史报告。"""
    if not _complete(result) or result["params"] != params:
        raise ValueError("检验尚未全部完成，未保存部分报告")
    overview = {k: params[k] for k in ("start", "end", "poolName", "dedupe")}
    overview["signalCount"] = len(result["rows"])
    payload = zlib.compress(lab16._json(result).encode(), 3)
    with db:
        return db.execute(
            "INSERT INTO study22_runs(created,title,overview,payload) VALUES(?,?,?,?)",
            (
                now().isoformat(" ", timespec="seconds"),
                params["rule"]["name"],
                lab16._json(overview),
                payload,
            ),
        ).lastrowid


def recent(db):
    return [
        dict(json.loads(overview), id=key, created=created, title=title)
        for key, created, title, overview in db.execute(
            "SELECT id,created,title,overview FROM study22_runs ORDER BY id DESC LIMIT 25"
        )
    ]


def report(db, key):
    if type(key) is str and key.isdecimal() and len(key) <= 19:
        key = int(key)
    if type(key) is not int or not 0 < key < 2**63:
        raise ValueError("检验报告编号无效")
    record = db.execute("SELECT created,title,payload FROM study22_runs WHERE id=?", (key,)).fetchone()
    if not record:
        raise ValueError("当前行情库没有此检验报告")
    try:
        result = json.loads(zlib.decompress(record[2]))
        if not _complete(result):
            raise ValueError()
        return dict(result, id=key, created=record[0], title=record[1])
    except (zlib.error, ValueError, TypeError) as exc:
        raise ValueError("检验报告损坏，无法读取") from exc


def export_csv(db, key, path):
    """每个信号一行，含各期的确切目标交易日与缺失状态。"""
    path = Path(path)
    if path.suffix.lower() != ".csv":
        raise ValueError("请使用 .csv 文件名")
    result = report(db, key)
    p = result["params"]
    columns = dict(
        id="报告编号",
        created="生成时间",
        mode="行情",
        title="规则",
        rule="规则快照",
        pool="股票池",
        start="信号起日",
        end="信号止日",
        asOf="数据截至",
        dedupe="剔除重叠",
        date="信号日",
        code="代码",
        name="简称",
        close="信号收盘",
        reason="入选依据",
    )
    for n in _PERIODS:
        for field, title in (
            ("date", "目标日"),
            ("status", "状态"),
            ("close", "收盘"),
            ("change", "涨跌幅（%）"),
            ("benchmark", "沪深300（%）"),
            ("excess", "超额（百分点）"),
        ):
            columns[f"{n}_{field}"] = f"{n}日{title}"

    def records():
        common = dict(
            id=result["id"],
            created=result["created"],
            mode="模拟" if p["mode"] == "demo" else "联网",
            title=result["title"],
            rule=lab16._json(p["rule"]),
            pool=p["poolName"],
            start=p["start"],
            end=p["end"],
            asOf=result["info"]["asOf"],
            dedupe=p["dedupe"],
        )
        for row in result["rows"]:
            record = dict(common, **row)
            for item in row["forward"]:
                for k, v in item.items():
                    record[f"{item['days']}_{k}"] = _STATES[v] if k == "status" else v
            yield record

    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as dest:
            temp = Path(dest.name)
            dest.write(lab16._csv(records(), columns))
        os.replace(temp, path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
