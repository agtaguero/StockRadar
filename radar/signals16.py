"""回测输入。历史重算和首次归档分开取证，只读当前行情库。"""

import json
import zlib
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date
from itertools import groupby

from . import factors15, history15, journal15, mood, multi15, trading

_INDEX = "sh000300"
_WINDOW = 60
_MAX_BARS = 400_000
_MAX_SIGNALS = 100_000


@contextmanager
def _snapshot(db):
    # 不关闭调用方已有的事务。自己建立的快照只持有到读完数据，不跨历史重算。
    own = not db.in_transaction
    if own:
        db.execute("BEGIN")
    try:
        yield
    finally:
        if own and db.in_transaction:
            db.execute("ROLLBACK")


def _calendar(start, end):
    from .core import now

    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        if first.isoformat() != start or last.isoformat() != end or first > last:
            raise ValueError()
    except (ValueError, TypeError) as exc:
        raise ValueError("请按 YYYY-MM-DD 填写起止日期，开始日期不能晚于结束日期") from exc
    days = []
    try:
        d = first if trading.is_session(first) else trading.next_session(first)
        while d <= last:
            days.append(d.isoformat())
            if len(days) > 650:
                raise ValueError("回测区间最多 650 个交易日，请缩短日期范围")
            d = trading.next_session(d)
        if not days:
            raise ValueError("回测区间内没有交易日")
        if days[-1] + " 15:00:00" > now().isoformat(" "):
            raise ValueError("回测区间包含尚未收盘或未来的交易日")
        before = []
        d = date.fromisoformat(days[0])
        for _ in range(_WINDOW - 1):
            d = trading.previous_session(d)
            before.append(d.isoformat())
        return before[::-1], days
    except OverflowError as exc:
        raise ValueError("回测日期超出交易日历可计算范围") from exc


def _signal(row, day):
    # 保留交易与核对所需的原始值，长文本和评分明细仍在原档案中。
    return dict(
        date=day,
        time=row["time"],
        code=row["code"],
        name=row["name"],
        price=row["price"],
        strategy=row["strategy"],
        score=row["score"],
        status=row["status"],
        stop=row.get("stop"),
        picked=row["picked"],
    )


def _journal_rows(db, record, codes, params, available, check):
    key, day, metadata, size = record
    meta = json.loads(metadata)
    labels = meta["strategies"]
    if (
        meta["date"] != day
        or meta["complete"] is not True
        or meta.get("status", "complete") != "complete"
        or meta.get("failed")
        or not isinstance(labels, list)
        or not isinstance(meta["statuses"], list)
        or type(size) is not int
        or size <= 0
    ):
        raise ValueError()
    status = meta["statuses"].index("条件满足")
    strategies = [i for i, name in enumerate(labels) if name in available]
    if not strategies:
        return
    # 编号按各自归档日解释。分批绑定代码以兼容 SQLite 的参数个数限制。
    for offset in range(0, len(codes) or 1, 800):
        check()
        selected = codes[offset : offset + 800]
        where = "day_id=? AND strategy IN (" + ",".join("?" for _ in strategies) + ")"
        args = [key, *strategies]
        if selected:
            where += " AND code IN (" + ",".join("?" for _ in selected) + ")"
            args.extend(map(int, selected))
        counts = f"SELECT strategy,COUNT(score) FROM journal15_signals WHERE {where} GROUP BY strategy"
        for i, count in db.execute(counts, args):
            available[labels[i]] += count
        where += " AND status=? AND score>=?"
        if params.get("pickedOnly", False):
            where += " AND picked=1"
        sql = f"""SELECT code,strategy,score,picked,seq FROM journal15_signals
                  WHERE {where} ORDER BY seq"""
        rows = db.execute(sql, (*args, status, params["minScore"]))
        # 以证据块为单位读取。稀疏入选时也只在内存中展开一个块。
        for _, group in groupby(rows, key=lambda r: r[4] // size):
            check()
            batch = list(group)
            evidence = journal15._evidence(db, key, size, [r[4] for r in batch])
            for (code, strategy, score, picked, _), row in zip(batch, evidence):
                if not isinstance(row, dict):
                    raise ValueError()
                journal15._check_quote(day, row)
                if (
                    row["code"] != f"{code:06d}"
                    or row["strategy"] != labels[strategy]
                    or row["score"] != score
                    or row["status"] != "条件满足"
                    or row["picked"] is not bool(picked)
                    or row["available"] is not True
                ):
                    raise ValueError()
                yield _signal(row, day)


def _journal(db, tables, codes, params, days, info, check, progress):
    signals, names, first = {}, {}, {}
    if {"journal15_days", "journal15_signals", "journal15_blocks"} <= tables:
        sql = """SELECT id,day,metadata,block_size FROM journal15_days
                 WHERE day BETWEEN ? AND ? ORDER BY day"""
        sessions = set(days)
        count = 0
        for record in db.execute(sql, (days[0], days[-1])):
            day = record[1]
            if day not in sessions:
                continue
            progress(f"核对首次归档 · {day}")
            check()
            info["journalDays"] += 1
            try:
                for row in _journal_rows(db, record, codes, params, info["available"], check):
                    count += 1
                    if count > _MAX_SIGNALS:
                        break
                    code = row["code"]
                    first.setdefault(code, day)
                    names.setdefault(code, row["name"])
                    signals.setdefault(day, []).append(row)
            except (KeyError, IndexError, TypeError, ValueError, zlib.error, RecursionError) as exc:
                raise ValueError(f"{day} 的多策略档案缺失或与原始依据不符，请核对档案") from exc
            if count > _MAX_SIGNALS:
                raise ValueError("档案信号超过 10 万条，请选择仅入选、缩短区间或减少策略和股票")
    missing = len(days) - info["journalDays"]
    if missing:
        info["warnings"].append(f"{missing} 个交易日没有多策略档案，保留空档，不补算。")
    return signals, names, first


def _labels(db, tables, codes, info):
    names, sectors = {}, {}
    for code in codes:
        q = {}
        if "quotes" in tables:
            row = db.execute("SELECT data FROM quotes WHERE code=?", (code,)).fetchone()
            if row:
                try:
                    value = json.loads(row[0])
                    if isinstance(value, dict) and value.get("code") == code:
                        q = value
                except (TypeError, ValueError, RecursionError):
                    pass
        name, sector = q.get("name"), q.get("sector")
        names[code] = name.strip() if isinstance(name, str) and name.strip() else code
        sectors[code] = sector.strip() if isinstance(sector, str) else ""
    unknown = sum(code == name for code, name in names.items())
    if unknown:
        info["warnings"].append(f"{unknown} 只股票缺少当前简称，无法据此识别特殊处理状态。")
    return names, sectors


def _auctions(db, tables, codes, days, check):
    out = defaultdict(dict)
    if "auctions15" in tables:
        marks = ",".join("?" for _ in codes)
        sql = f"""SELECT code,date,time,price,volume,source FROM auctions15
                  WHERE code IN ({marks}) AND date BETWEEN ? AND ?"""
        for code, day, stamp, price, volume, source in db.execute(sql, (*codes, days[0], days[-1])):
            check()
            # 只传递有完整时间和来源的原始记录。信号日仍由 contexts 核验开盘价和成交量。
            if isinstance(stamp, str) and len(stamp) == 19 and stamp[:10] == day:
                out[day][code] = dict(date=day, time=stamp, price=price, volume=volume, source=source)
    return out


def _bar(code, day, close, raw):
    # 延迟导入，quality 也依赖 Core。
    from .quality import valid_bar

    try:
        b = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        return None
    if (
        not valid_bar(b, code)
        or b["date"] != day
        or b["close"] != close
        or b.get("finalized", True) is not True
        or b.get("adjusted")
        or b.get("exRight")
        or (code != _INDEX and not all(mood._fen(b[k]) for k in ("open", "high", "low", "close")))
    ):
        return None
    # 共享日期字符串和固定键，避免在大批日线中常驻重复的 JSON 字段名。
    result = dict(
        date=day,
        open=b["open"],
        high=b["high"],
        low=b["low"],
        close=close,
        volume=b["volume"],
        amount=b.get("amount", 0),
        finalized=True,
    )
    for key in ("name", "prev"):
        if key in b:
            result[key] = b[key]
    return result


def _load(db, codes, first, before, days, info, check, progress):
    dates = {d: d for d in before + days}
    positions = {d: i for i, d in enumerate(days)}
    sql = """SELECT date,close,data,finalized FROM bars
             WHERE code=? AND date BETWEEN ? AND ? ORDER BY date"""
    bars, counts = {}, Counter()
    for i, code in enumerate([*codes, _INDEX]):
        if i % 20 == 0:
            progress(f"核对收盘日线 · {i} / {len(codes)} 只")
        check()
        # 档案不需重建技术指标，首次信号之前只保留相邻昨收。
        start = before[0]
        offset = 0
        if code in first:
            offset = positions[first[code]]
            start = days[offset - 1] if offset else before[-1]
        series = bars[code] = {}
        for stamp, close, raw, final in db.execute(sql, (code, start, days[-1])):
            if final != 1:
                counts["pending"] += 1
                continue
            day = dates.get(stamp)
            if not day or not (bar := _bar(code, day, close, raw)):
                counts["invalid"] += 1
                continue
            if stamp in series:
                raise ValueError(f"{code} 在 {day} 有重复日线，请核对行情库")
            counts["loaded"] += 1
            if counts["loaded"] > _MAX_BARS:
                raise ValueError("回测需读取超过 40 万根日线，请缩短区间或减少股票")
            series[day] = bar
        covered = sum(d in positions and positions[d] >= offset for d in series)
        if code == _INDEX:
            info["benchmarkDays"] = covered
        else:
            info["missingBars"] += len(days) - offset - covered
    info.update(invalidBars=counts["invalid"], unconfirmedBars=counts["pending"])
    if info["missingBars"]:
        info["warnings"].append(f"区间内缺少 {info['missingBars']} 根有效个股日线，不用后续交易日替代。")
    if counts["pending"] or counts["invalid"]:
        info["warnings"].append(
            f"含预热和指数，跳过未确认日线 {counts['pending']} 根、无效日线 {counts['invalid']} 根。"
        )
    if info["benchmarkDays"] < len(days):
        info["warnings"].append(f"沪深300 区间内有效收盘 {info['benchmarkDays']} / {len(days)} 日。")
    return bars


def _history(data, before, sectors, auctions, weights, minimum, info, check, progress):
    days, bars, names = data["days"], data["bars"], data["names"]
    calendar = before + days
    signals = {}
    for i, day in enumerate(days):
        if i % max(1, len(days) // 50) == 0 or i + 1 == len(days):
            progress(f"逐日重算 · {i + 1} / {len(days)} · {day}")
        check()
        dates = calendar[i : i + _WINDOW]
        quotes, windows = [], {}
        for code, sector in sectors.items():
            series = bars[code]
            last, today = series.get(dates[-2]), series.get(day)
            if not last or not today or today.get("prev", last["close"]) != last["close"]:
                continue
            name = today.get("name") or names[code]
            quote = history15._quote(code, name, (last, today))
            quote["sector"] = sector
            quotes.append(quote)
            windows[code] = [series[d] for d in dates if d in series]
        # 行业、情绪可使用有当日及上一日收盘的同池股票。单股评分另需连续 60 日。
        eligible = [q for q in quotes if len(windows[q["code"]]) == _WINDOW]
        info["shortWindows"] += len(sectors) - len(eligible)
        if not eligible:
            continue
        index = None
        if point := bars[_INDEX].get(day):
            index = dict(
                code=_INDEX, time=day + " 15:00:00", price=point["close"], volume=point["volume"]
            )
            windows[_INDEX] = [bars[_INDEX][d] for d in dates if d in bars[_INDEX]]
        contexts = factors15.contexts(quotes, windows.get, benchmark=index, auctions=auctions.get(day))
        for q in eligible:
            check()
            code = q["code"]
            for s in multi15.evaluate(q, windows[code], contexts.get(code, {}), weights=weights):
                strategy = s["strategy"]
                if strategy not in info["available"] or not s["available"]:
                    continue
                info["available"][strategy] += 1
                if s["status"] == "条件满足" and s["score"] >= minimum:
                    signals.setdefault(day, []).append(_signal(s, day))
    if info["shortWindows"]:
        info["warnings"].append(
            f"{info['shortWindows']} 个股票交易日缺少连续 60 日有效量价或昨收不符，跳过评分。"
        )
    return signals


def prepare(db, params, *, cancel=None, progress=lambda msg: None):
    """从只读快照准备交易日、有效行情及逐日候选，不执行交易或改写历史档案。"""

    def check():
        if cancel is not None and cancel.is_set():
            raise InterruptedError("回测准备已取消")

    check()
    source = params.get("source")
    codes = params.get("codes", [])
    strategies = params.get("strategies")
    minimum = params.get("minScore")
    if source not in ("history", "journal"):
        raise ValueError("请选择历史重算或多策略档案")
    if not isinstance(codes, (list, tuple)) or any(
        not isinstance(c, str) or not mood._STOCK.fullmatch(c) for c in codes
    ):
        raise ValueError("请填写有效的六位沪深 A 股代码")
    codes = sorted(set(codes))
    if (
        not isinstance(strategies, (list, tuple))
        or not strategies
        or any(not isinstance(s, str) or not s.strip() for s in strategies)
    ):
        raise ValueError("请至少选择一种策略")
    if type(minimum) is not int or not 0 <= minimum <= 100:
        raise ValueError("最低评分须为 0 到 100 的整数")
    if type(params.get("pickedOnly", False)) is not bool:
        raise ValueError("仅入选选项须为布尔值")
    before, days = _calendar(params.get("start"), params.get("end"))
    warnings = []
    info = dict(
        warnings=warnings,
        available=dict.fromkeys(strategies, 0),
        dayCount=len(days),
        journalDays=0,
        shortWindows=0,
        missingBars=0,
    )
    if not all(trading.verified(date.fromisoformat(d)) for d in before + days):
        warnings.append("部分交易日超出已核对的休市安排，按工作日估算。")
    if source == "history":
        if not codes or len(codes) > 200 or len(codes) * len(days) > 50_000:
            raise ValueError("历史重算限 1 至 200 只股票，股票数乘交易日数不超过 5 万")
        if any(s not in multi15.STRATEGIES for s in strategies):
            raise ValueError("历史重算策略无效")
        weights = multi15.validated(params.get("weights"))
        warnings.append(
            "沿用当前简称和行业标签，在所选股票池内重算行业与情绪，存在幸存者偏差和分类偏差。"
        )
    with _snapshot(db):
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "bars" not in tables or not any(
            r[1] == "finalized" for r in db.execute("PRAGMA table_info(bars)")
        ):
            raise ValueError("缺少可核实收盘状态的日线表，请先打开对应行情库")
        if source == "history":
            first = {}
            names, sectors = _labels(db, tables, codes, info)
            auctions = _auctions(db, tables, codes, days, check) if "竞价异动" in strategies else {}
        else:
            signals, names, first = _journal(db, tables, codes, params, days, info, check, progress)
            codes = sorted(first)
        bars = _load(db, codes, first, before, days, info, check, progress)
    names[_INDEX] = "沪深300"
    data = dict(days=days, bars=bars, names=names)
    if source == "history":
        signals = _history(data, before, sectors, auctions, weights, minimum, info, check, progress)
    check()
    info.update(
        symbolCount=len(codes), signalCount=sum(map(len, signals.values())), signalDays=len(signals)
    )
    return data, signals, info
