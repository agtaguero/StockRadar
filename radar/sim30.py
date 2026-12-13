"""在同一只读事务内对齐行情和时点版本，逐日记录入场依据，再交由组合引擎撮合。"""

import zlib
from collections import defaultdict
from contextlib import closing
from datetime import date
from math import isfinite
from pathlib import Path

from . import (
    demo,
    formula26,
    history30,
    lab16,
    parse29,
    portfolio16,
    range31,
    rules21,
    signals16,
    trading,
)
from . import sql41 as sqlite3

BLOCK_SIZE = 32
_FIELDS = {
    "stock": ("main", "big", "super", "net5", "streak"),
    "report": ("roe", "revenueGrowth", "profitGrowth", "debt", "cashflow", "margin"),
    "value": ("pe", "pb", "industry"),
}
_LABELS = dict(parse29.EXTRA, net5=("近 5 日主力净流入", "元"))
METRICS = {
    key: dict(key=key, label=_LABELS[key][0], unit=_LABELS[key][1], kind=kind)
    for kind, keys in _FIELDS.items()
    for key in keys
}


def normalize(extra):
    if not isinstance(extra, list) or not 1 <= len(extra) <= 10:
        raise ValueError("请添加 1 至 10 条历史资金或基本面条件")
    result = []
    for i, item in enumerate(extra, 1):
        if not isinstance(item, dict) or item.keys() != {"metric", "op", "value"}:
            raise ValueError(f"第 {i} 条附加条件格式无效")
        key, op, value = item["metric"], item["op"], item["value"]
        if not isinstance(key, str) or key not in METRICS:
            raise ValueError(f"第 {i} 条附加指标没有可验证的历史版本")
        if not isinstance(op, str) or op not in rules21._COMPARE:
            raise ValueError(f"第 {i} 条附加条件比较符无效")
        if key == "industry":
            if (
                op != "="
                or not isinstance(value, str)
                or not 1 <= len(value.strip()) <= 40
                or not value.isprintable()
            ):
                raise ValueError("行业只支持等于，请输入 1 至 40 个可见字符")
            value = value.strip().upper()
        elif type(value) not in (float, int) or not -1e16 <= value <= 1e16:
            raise ValueError(f"第 {i} 条附加条件阈值无效")
        result.append(dict(metric=key, op=op, value=value))
    return result


def _compare(value, item, floor):
    if value is None:
        return None
    op, limit = item["op"], item["value"]
    passed = rules21._COMPARE[op](value, limit)
    # 连续流入前有缺日时只知道下限。所有更长的连续期都同意，才能给出结论。
    if floor:
        if op in (">", ">="):
            return True if passed else None
        if op == "=":
            return False if value > limit else None
        return None if passed else False
    return passed


def _factor(item, snapshot):
    key = item["metric"]
    meta = METRICS[key]
    kind, label = meta["kind"], meta["label"]
    row = snapshot.get(kind) or {}
    value = row.get(key)
    if key == "industry":
        value = value.strip().upper() if isinstance(value, str) and value.strip() else None
    elif type(value) not in (int, float) or not isfinite(value):
        value = None
    floor = key == "streak" and bool(row.get("floor"))
    passed = _compare(value, item, floor)
    reason = ""
    if not row:
        reason = {
            "stock": "当日无已公开且本机已见的资金记录",
            "report": "截至信号日无披露时间可核验且本机已见的财报",
            "value": "当日无已公开且本机已见的估值记录",
        }[kind]
    elif value is None:
        reason = "近 5 个交易日资金数据不完整" if key == "net5" else f"已知版本缺少{label}"
    elif passed is None:
        reason = f"连续流入至少 {value} 日，之前资料不足，无法判定"
    check = dict(
        item,
        kind=kind,
        label=label,
        unit=meta["unit"],
        actual=value,
        floor=floor,
        passed=passed,
        reason=reason,
        path="附加条件 · 全部",
        asOf=row.get("period") or row.get("day") or "",
        source=row.get("source") or "",
        origin=row.get("origin") or "",
        version=row.get("version"),
        seen=row.get("seen"),
        available=row.get("available"),
        notice=row.get("notice"),
        noticeAt=row.get("noticeAt"),
    )
    if key in ("net5", "streak"):
        size = 5 if key == "net5" else (value or 0) + int(not floor)
        check["window"] = row.get("window", [])[: int(size)]
        # 条件可能用到一条在今天更晚才补采或修订的旧记录。
        if check["window"]:
            check["available"] = max(r["available"] for r in check["window"])
    return check


def _summary(total, **fields):
    return dict(total=total, available=0, matched=0, **fields)


def _finish(stats):
    stats["missing"] = stats["total"] - stats["available"]
    stats["coveragePct"] = round(100 * stats["available"] / stats["total"], 4)


def _coverage(p):
    total = p["dayCount"] * len(p["codes"])
    factors = []
    for item in p["extra"]:
        meta = METRICS[item["metric"]]
        factors.append(
            dict(
                item,
                kind=meta["kind"],
                label=meta["label"],
                unit=meta["unit"],
                available=0,
                passed=0,
                total=total,
                first="",
                last="",
            )
        )
    return _summary(total, technical=0, technicalMatched=0, factors=factors, stocks=[])


def _bars(db, p, days, info, check, progress):
    # 从最早的有效历史开始预热递推指标。读取范围在结束日截断。
    first = date.fromisoformat(p["first"])
    day = date.fromisoformat(days[0])
    before = []
    while not before or day > first:
        day = trading.previous_session(day)
        before.append(day.isoformat())
    if not all(trading.verified(date.fromisoformat(d)) for d in days + before):
        info["warnings"].append("部分日期超出已核对的交易所日历，按工作日推算。")
    return signals16._load(db, p["codes"], {}, before[::-1], days, info, check, progress)


def _stock(code, name, bars, days, history, p, coverage, buys, sells, check, *, check_range):
    strategy = p["strategy"]
    series = formula26.prepare_series(list(bars.values()))
    flags = series.signals(strategy, days[0], days[-1])
    # 使用与 signals 同一组已计算的指标值。按日索引，长预热区间无需逐日重扫。
    if not check_range:
        locations = {
            bar["date"]: (segment, i)
            for segment in series.segments
            for i, bar in enumerate(segment.bars)
            if bar["date"] >= days[0]
        }
        absent = formula26._Segment([]), -1
    stats = _summary(len(days), code=code, name=name)
    states, blocks, rows = [], [], []
    for day in days:
        check()
        buy, sell = flags.get(day, (None, None))
        snapshot = history.get(day, {})
        extra = [_factor(item, snapshot) for item in p["extra"]]
        for item, factor in zip(extra, coverage["factors"], strict=True):
            if item["passed"] is not None:
                factor["available"] += 1
                factor["passed"] += item["passed"]
                factor["first"] = min(factor["first"] or day, day)
                factor["last"] = max(factor["last"], day)
        available = buy is not None and all(item["passed"] is not None for item in extra)
        matched = buy is True and all(item["passed"] is True for item in extra)
        coverage["technical"] += buy is not None
        coverage["technicalMatched"] += buy is True
        stats["available"] += available
        stats["matched"] += matched
        states.append("M" if matched else "U" if available else "X")
        # 区间检查与报告共用同一组判定和缺项标记，跳过委托、逐项证据及压缩。
        if check_range:
            continue
        segment, i = locations.get(day, absent)
        technical = segment.explain(strategy["buy"], i, day)
        sell_checks = []
        if strategy["sell"]:
            sell_checks = segment.explain(strategy["sell"], i, day)["checks"]
        for item in technical["checks"] + sell_checks:
            item["kind"] = "technical"
        label = bars.get(day, {}).get("name") or name
        if matched:
            buys[day].append(dict(date=day, code=code, name=label, strategy=strategy["name"], score=0))
        if sell:
            sells[day].append(code)
        reason = technical["reason"] if buy is None else ""
        if not reason:
            reason = next((c["reason"] for c in extra if c["reason"]), "")
        rows.append(
            dict(
                code=code,
                name=label,
                day=day,
                close=technical["close"],
                technical=buy,
                sellTechnical=sell if strategy["sell"] else None,
                sellChecks=sell_checks,
                available=available,
                matched=matched,
                reason=reason,
                checks=technical["checks"] + extra,
            )
        )
        # 按股分块压缩，保留全部缺项/未入选依据，不让桌面一次展开几十万行。
        if len(rows) == BLOCK_SIZE or day == days[-1]:
            blocks.append(zlib.compress(lab16._json(rows).encode(), 3))
            rows = []
    _finish(stats)
    coverage["stocks"].append(stats)
    coverage["matched"] += stats["matched"]
    coverage["available"] += stats["available"]
    return "".join(states), blocks


def compute(path, params, cancel=None, progress=lambda msg: None, *, check_range=False):
    def check():
        if cancel is not None and cancel.is_set():
            raise InterruptedError("可用区间检查已取消" if check_range else "联合回测已取消")

    check()
    p = params
    _, days = signals16._calendar(p["start"], p["end"])
    if len(days) != p["dayCount"]:
        raise ValueError("交易日历已改变，请重新选择回测区间")
    warnings = [
        "使用当前股票池，存在幸存者偏差。仅按历史日线提供的简称识别特殊股票，可能漏判。"
        "联合回测采用当前不复权日线，除权、补录和更正会影响重算。核对当时的版本请用历史池回测。",
        "信号截至北京时间当日 23:59:59，资金、估值限当日。仅有披露日期的财报最早次日可用。"
        "附加条件仅限制买入，卖出条件和止盈止损独立生效。",
    ]
    if p["mode"] == "demo":
        warnings.append("模拟库的价格和历史版本为合成示例，结果仅供演练。")
    info = dict(missingBars=0, warnings=warnings)
    coverage = _coverage(p)
    buys, sells, evidence = defaultdict(list), defaultdict(list), {}
    # 联网库没有逐日简称时显示代码。当前报价、股名、行业一概不传给撮合和筛选。
    names = {s.code: s.name for s in demo._UNIVERSE} if p["mode"] == "demo" else {}
    codes = p["codes"]
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=8)) as db, signals16._snapshot(db):
        bars = _bars(db, p, days, info, check, progress)
        progress(f"核对披露和首次采集时间 · {len(codes)} 只")
        factors = {item["metric"] for item in p["extra"]}
        window = True if "streak" in factors else 5 if "net5" in factors else False
        snapshots = history30.snapshots_db(db, p["mode"], codes, days, cancel=cancel, window=window)
    # 立即释放 SQLite 读事务，避免指标计算、压缩和撮合期间阻塞主线程写入。
    for n, code in enumerate(codes, 1):
        check()
        progress(f"逐日核对信号 · {n} / {len(codes)} 只 · {code}")
        evidence[code] = _stock(
            code,
            names.get(code, code),
            bars[code],
            days,
            snapshots.pop(code, {}),
            p,
            coverage,
            buys,
            sells,
            check,
            check_range=check_range,
        )
    check()
    _finish(coverage)
    for factor in coverage["factors"]:
        _finish(factor)
    if coverage["missing"]:
        warnings.append(
            f"共 {coverage['missing']} 个股票交易日缺少可判定的联合条件，未据此入场。"
            "事后补采的资料不会追溯生效。"
        )
    if check_range:
        states = [evidence[code][0] for code in codes]
        return range31.summarize(p, info, coverage, days, states)
    progress("按下一交易日开盘价模拟成交")
    book = dict(
        p,
        holdingDays=len(days) + 1,
        takeProfit=p["strategy"]["takeProfit"],
        stopLoss=p["strategy"]["stopLoss"],
    )
    run = portfolio16.run(dict(bars=bars, days=days), buys, book, cancel=cancel, sell_signals=sells)
    run.update(start=days[0], end=days[-1], signals=coverage["matched"])
    if not run["metrics"]["filled"]:
        warnings.append("区间内没有成交，请检查历史覆盖、入场条件、可用资金和拒单原因。")
    elif run["metrics"]["trades"] < 20:
        warnings.append("已平仓不足 20 笔，样本较少，胜率不稳定。")
    check()
    return dict(
        params=p,
        info=info,
        coverage=coverage,
        run=run,
        metrics=formula26.METRICS,
        extraMetrics=list(METRICS.values()),
        evidence=evidence,
    )
