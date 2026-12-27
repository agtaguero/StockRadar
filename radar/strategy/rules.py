"""自定义条件选股。固定指标、比较符和两种组合逻辑，仅读取本地收盘日线。"""

import json
import operator
import re
from contextlib import closing
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from math import fsum, isfinite
from pathlib import Path
from weakref import ref

from radar.base import database as sqlite3
from radar.base import price_rules, symbols, timing
from radar.base import sessions as trading
from radar.market import demo
from radar.market.bar_inputs import valid_bar
from radar.strategy import classic as strategy
from radar.strategy import signals as signals16

OPERATIONS = {"rules21", "saveRule21", "deleteRule21", "screen21"}
_COMPARE = {">=": operator.ge, ">": operator.gt, "<=": operator.le, "<": operator.lt, "=": operator.eq}
_PAGE = 24
_POOL = ("local", "watch", "positions")


def _metric(key, label, unit, description, days=0, minimum=0, maximum=0):
    return dict(
        key=key,
        label=label,
        unit=unit,
        description=description,
        days=days,
        minDays=minimum,
        maxDays=maximum,
    )


METRICS = [
    _metric("change", "涨跌幅", "%", "收盘价相对 N 个交易日前收盘价的涨跌幅", 1, 1, 59),
    _metric("bias", "均线乖离", "%", "收盘价相对含当日的 N 日收盘均价的偏离", 20, 2, 60),
    _metric("volumeRatio", "量比", "倍", "当日成交量除以前 N 日平均成交量，不含当日", 5, 1, 59),
    _metric("breakout", "前高突破", "%", "收盘价相对前 N 日最高价的涨跌幅，不含当日", 20, 1, 59),
    _metric("ma", "移动均价", "元", "含当日的 N 日收盘价算术平均值", 20, 2, 60),
    _metric(
        "drawdown", "距最高收盘", "%", "收盘价相对含当日 N 日最高收盘价的涨跌幅，回撤为负", 20, 2, 60
    ),
    _metric("close", "收盘价", "元", "当日不复权收盘价"),
    _metric("amplitude", "振幅", "%", "当日最高价与最低价之差除以上一交易日收盘价"),
    _metric("amount", "成交额", "亿元", "当日成交额，数据源未提供时留空"),
    _metric("gap", "开盘缺口", "%", "开盘价相对上一交易日收盘价的涨跌幅"),
]
_METRICS = {m["key"]: m for m in METRICS}
TEMPLATES = [
    dict(
        name="短线放量突破",
        logic="all",
        conditions=[
            dict(metric="change", days=1, op=">=", value=2),
            dict(metric="volumeRatio", days=5, op=">=", value=1.5),
            dict(metric="breakout", days=10, op=">", value=0),
        ],
    ),
    dict(
        name="波段缩量回踩",
        logic="all",
        conditions=[
            dict(metric="change", days=20, op=">", value=0),
            dict(metric="bias", days=20, op=">=", value=-2),
            dict(metric="bias", days=20, op="<=", value=3),
            dict(metric="volumeRatio", days=5, op="<", value=1),
        ],
    ),
]


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS recipes21 (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE, data TEXT NOT NULL)""")


def _id(key):
    if type(key) is not int or not 0 < key < 2**53:
        raise ValueError("请选择已保存的自定义规则")
    return key


def normalize(rule):
    """仅接受编辑器协议的结构化数据。返回独立副本，供筛选和历史检验共用。"""
    if not isinstance(rule, dict) or rule.keys() - {"id", "name", "logic", "conditions"}:
        raise ValueError("规则格式无效，请使用条件编辑器")
    name, logic, items = rule.get("name"), rule.get("logic"), rule.get("conditions")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 32 or not name.isprintable():
        raise ValueError("规则名称须为 1 至 32 个可见字符")
    if logic not in ("all", "any"):
        raise ValueError("请选择全部满足或任一满足")
    if not isinstance(items, list) or not 1 <= len(items) <= 10:
        raise ValueError("请选择 1 至 10 条条件")
    result = dict(name=name.strip(), logic=logic, conditions=[])
    if "id" in rule:
        result["id"] = _id(rule["id"])
    for i, item in enumerate(items, 1):
        if not isinstance(item, dict) or item.keys() - {"metric", "days", "op", "value"}:
            raise ValueError(f"第 {i} 条条件格式无效")
        key, op, value = item.get("metric"), item.get("op"), item.get("value")
        if (
            not isinstance(key, str)
            or key not in _METRICS
            or not isinstance(op, str)
            or op not in _COMPARE
        ):
            raise ValueError(f"第 {i} 条条件的指标或比较符无效")
        m = _METRICS[key]
        days = item.get("days", 0)
        if type(days) is not int or not m["minDays"] <= days <= m["maxDays"]:
            if not m["days"]:
                raise ValueError(f"第 {i} 条条件无需设置周期")
            raise ValueError(f"第 {i} 条条件的周期须为 {m['minDays']} 至 {m['maxDays']} 的整数")
        if type(value) not in (int, float) or not -1e8 <= value <= 1e8:
            raise ValueError(f"第 {i} 条条件的阈值须为绝对值不超过一亿的有限数字")
        result["conditions"].append(dict(metric=key, days=days, op=op, value=value))
    return result


def _required(item):
    key, n = item["metric"], item["days"]
    if key in ("amplitude", "gap"):
        return 2
    return max(1, n + (key in ("change", "volumeRatio", "breakout")))


def lookback(rule):
    """规则所有指标的最大所需根数（含信号日）。"""
    return max(map(_required, normalize(rule)["conditions"]))


def _percent(value, base):
    return (value / base - 1) * 100


def _measure(key, n, bars):
    last = bars[-1]
    price = last["close"]
    if key == "close":
        return price
    if key == "amount":
        return last["amount"] / 1e8 if last.get("amount") else None
    if key == "change":
        return _percent(price, bars[-n - 1]["close"])
    if key in ("bias", "ma"):
        average = fsum(b["close"] for b in bars[-n:]) / n
        return average if key == "ma" else _percent(price, average)
    if key == "volumeRatio":
        return last["volume"] / (fsum(b["volume"] for b in bars[-n - 1 : -1]) / n)
    if key == "breakout":
        return _percent(price, max(b["high"] for b in bars[-n - 1 : -1]))
    if key == "drawdown":
        return _percent(price, max(b["close"] for b in bars[-n:]))
    if key == "amplitude":
        return (last["high"] - last["low"]) / bars[-2]["close"] * 100
    if key == "gap":
        return _percent(last["open"], bars[-2]["close"])
    raise ValueError("指标无效")


def _actual(key, n, bars):
    try:
        value = _measure(key, n, bars)
        if value is not None and isfinite(value):
            return round(value, 8)
    except (KeyError, TypeError, ZeroDivisionError, OverflowError):
        pass
    return None


def evaluate_window(rule, bars):
    """热路径。调用方保证规则已校验，窗口为截至信号日连续、已确认的有效日线。"""
    count = len(bars)
    checks = []
    passed = missing = 0
    for item in rule["conditions"]:
        key, n, op = item["metric"], item["days"], item["op"]
        meta = _METRICS[key]
        label = meta["label"] + (f"（{n}日）" if n else "")
        need = _required(item)
        actual = _actual(key, n, bars) if count >= need else None
        ok = None
        reason = ""
        if actual is None:
            missing += 1
            if not count:
                reason = "当日缺少有效已确认收盘日线"
            elif count < need:
                reason = f"需连续 {need} 根，现有 {count} 根"
            else:
                reason = f"{meta['label']}数据缺失或无效"
        else:
            ok = _COMPARE[op](actual, item["value"])
            passed += ok
        checks.append(
            dict(item, label=label, unit=meta["unit"], actual=actual, passed=ok, reason=reason)
        )
    every = rule["logic"] == "all"
    available = missing == 0 if every else missing < len(checks)
    matched = passed == len(checks) if every else passed > 0
    reason = ""
    if missing:
        reason = next(c["reason"] for c in checks if c["reason"])
    return dict(
        day=bars[-1]["date"] if count else "",
        bars=count,
        close=bars[-1]["close"] if count else None,
        change=_actual("change", 1, bars) if count >= 2 else None,
        amount=_actual("amount", 0, bars) if count else None,
        passed=passed,
        matched=matched,
        available=available,
        missing=missing,
        reason=reason,
        checks=checks,
    )


def _cutoff(mode):
    if mode == "demo":
        return demo.AS_OF[:10]
    clock = timing.now()
    d = clock.date()
    if clock.hour < 15 or not trading.is_session(d):
        d = trading.previous_session(d)
    return d.isoformat()


def _session(day):
    try:
        d = date.fromisoformat(day)
        return day == d.isoformat() and d.year >= 1990 and trading.is_session(d)
    except (TypeError, ValueError):
        return False


def _dates(day, size):
    if not _session(day):
        raise ValueError("请选择有效的交易日，日期格式为 YYYY-MM-DD")
    dates = [day]
    d = date.fromisoformat(day)
    for _ in range(size - 1):
        d = trading.previous_session(d)
        dates.append(d.isoformat())
    return dates


def _window(rows, dates):
    """按日历倒序拼接，遇缺口或昨收不符即停止，保留可计算的短周期条件。"""
    window = []
    for expected, (stamp, b) in zip(dates, rows):
        if stamp != expected or not b:
            break
        if window and window[-1].get("prev", b["close"]) != b["close"]:
            break
        window.append(b)
    window.reverse()
    return window


def evaluate(rule, bars, day=None):
    """按指定收盘日计算单股；未指定日期时使用该股最近已确认交易日。"""
    rule = normalize(rule)
    limit = _cutoff("live")
    if day is not None and (not _session(day) or day > limit):
        raise ValueError("请选择已经收盘的交易日")
    selected = []
    last = ""
    code = None
    for bar in bars:
        if not isinstance(bar, dict):
            continue
        stamp = bar.get("date")
        if not _session(stamp) or stamp > (day or limit) or bar.get("finalized", True) is not True:
            continue
        if stamp <= last:
            raise ValueError("日线须按日期严格升序排列且不重复")
        last = stamp
        if "code" in bar:
            if code is not None and code != bar["code"]:
                raise ValueError("只能使用同一只股票的日线")
            code = bar["code"]
        valid = (
            valid_bar(bar, code)
            and not bar.get("adjusted")
            and not bar.get("exRight")
            and all(price_rules.price_fen(bar[k]) for k in ("open", "high", "low", "close"))
        )
        selected.append((stamp, bar if valid else None))
    day = day or last
    dates = _dates(day, max(2, lookback(rule))) if day else []
    return dict(evaluate_window(rule, _window(reversed(selected), dates)), day=day)


def _custom(codes):
    if isinstance(codes, str):
        codes = re.split(r"[\s,，、;；]+", codes.strip())
    if (
        not isinstance(codes, list)
        or not codes
        or any(not isinstance(c, str) or not symbols.STOCK.fullmatch(c) for c in codes)
    ):
        raise ValueError("请输入沪深 A 股六位代码，多个代码用空格或逗号分隔")
    if len(set(codes)) > 500:
        raise ValueError("指定股票最多 500 只")
    return set(codes)


def _members(core):
    db = core.db.connection
    watch = dict(db.execute("SELECT code,group_name FROM watch"))
    positions = {r[0] for r in db.execute("SELECT code FROM positions WHERE qty>0")}
    local = set(core.q) | core.db.history_codes()
    blocked = {c for c in watch if watch[c] == "黑名单"}
    return dict(local=local, watch=set(watch), positions=positions), blocked


def _select(core, candidates, blocked):
    stocks = {c for c in candidates if isinstance(c, str) and symbols.STOCK.fullmatch(c)}
    denied = stocks & blocked
    codes = sorted(
        c
        for c in stocks - denied
        if (core.config["growth"] or not c.startswith("30"))
        and (core.config["tech"] or not c.startswith("68"))
        and not strategy._excluded(core.q.get(c, {}))
    )
    return codes, len(denied), len(stocks) - len(denied) - len(codes)


def _scope(core, pool, codes):
    if pool not in (*_POOL, "custom"):
        raise ValueError("请选择有效的选股范围")
    pools, blocked = _members(core)
    return _select(core, _custom(codes) if pool == "custom" else pools[pool], blocked)


def universe(core, pool="local", codes=None):
    return _scope(core, pool, codes)[0]


def _bounds(core):
    db = core.db.connection
    limit = _cutoff(core.mode)
    first = last = ""
    for code, start, end in db.execute(
        """SELECT codes.code,
                  (SELECT MIN(date) FROM bars WHERE code=codes.code AND finalized=1
                     AND date BETWEEN '1990-01-01' AND ?),
                  (SELECT MAX(date) FROM bars WHERE code=codes.code AND finalized=1
                     AND date BETWEEN '1990-01-01' AND ?)
           FROM (SELECT DISTINCT code FROM bars) AS codes""",
        (limit, limit),
    ):
        if not start or not isinstance(code, str) or not symbols.STOCK.fullmatch(code):
            continue
        if not _session(start) or not _session(end):
            # 若损坏的日期位于边界，仅重新读取这只股票的交易日期。
            valid = [
                d
                for (d,) in db.execute(
                    "SELECT date FROM bars WHERE code=? AND finalized=1 AND date<=? ORDER BY date",
                    (code, limit),
                )
                if _session(d)
            ]
            if not valid:
                continue
            start, end = valid[0], valid[-1]
        first = min(first or start, start)
        last = max(last, end)
    return first, last


def _options(core):
    pools, blocked = _members(core)
    counts = {k: len(_select(core, pools[k], blocked)[0]) for k in _POOL}
    first, last = _bounds(core)
    rules = []
    for key, name, raw in core.db.connection.execute(
        "SELECT id,name,data FROM recipes21 ORDER BY id DESC"
    ):
        try:
            rules.append(normalize(dict(json.loads(raw), id=key, name=name)))
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError(f"自定义规则 {key} 数据损坏，请检查本地数据库") from exc
    return dict(
        templates=deepcopy(TEMPLATES),
        rules=rules,
        metrics=deepcopy(METRICS),
        poolCounts=counts,
        first=first,
        last=last,
        growth=core.config["growth"],
        tech=core.config["tech"],
    )


def _save(db, rule):
    rule = normalize(rule)
    key = rule.pop("id", None)
    name = rule.pop("name")
    data = json.dumps(rule, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    try:
        with db:
            if key is None:
                return db.execute(
                    "INSERT INTO recipes21(name,data) VALUES (?,?)", (name, data)
                ).lastrowid
            if not db.execute(
                "UPDATE recipes21 SET name=?,data=? WHERE id=?", (name, data, key)
            ).rowcount:
                raise ValueError("要更新的规则已不存在")
            return key
    except sqlite3.IntegrityError as exc:
        raise ValueError("已有同名自定义规则，请更换名称或编辑原规则") from exc


@dataclass
class _Task:
    args: dict
    version: tuple
    rule: dict
    names: list
    dates: list
    blocked: int
    excluded: int

    def key(self):
        return self.version, self.rule, self.names, self.dates


def _task(core, x):
    if not isinstance(x, dict):
        raise ValueError("选股参数无效")
    db = core.db.connection
    rule = normalize(x.get("rule"))
    pool, day = x.get("pool", "local"), x.get("day", "")
    sort, desc = x.get("sort", "change"), x.get("desc", True)
    show, page = x.get("filter", "matched"), x.get("page", 1)
    if sort not in ("change", "code", "close", "amount", "first", "passed") or type(desc) is not bool:
        raise ValueError("排序方式无效")
    if show not in ("matched", "all", "missing", "unmatched") or type(page) is not int or page < 1:
        raise ValueError("筛选状态或页码无效")
    if day == "":
        day = _bounds(core)[1]
        if not day:
            raise ValueError("本地暂无确认收盘日线，请先加载或导入个股日线")
    elif not _session(day) or day > _cutoff(core.mode):
        raise ValueError("请选择已经收盘的交易日")
    codes, blocked, excluded = _scope(core, pool, x.get("codes"))
    dates = _dates(day, max(2, lookback(rule)))
    # 缓存仅限最近一次计算。连接内外写入、切库、日期、范围或简称变化均会失效。
    names = [(c, core.q.get(c, {}).get("name") or c) for c in codes]
    version = (
        core.mode,
        ref(core.db),
        db.total_changes,
        db.execute("PRAGMA data_version").fetchone()[0],
    )
    args = dict(
        rule=rule,
        pool=pool,
        day=x.get("day", ""),
        codes=deepcopy(x.get("codes")) if pool == "custom" else None,
        sort=sort,
        desc=desc,
        filter=show,
        page=page,
    )
    return _Task(args, version, rule, names, dates, blocked, excluded)


def _run(db, task, cancel=None, progress=lambda msg: None):
    rows = []
    dates = task.dates
    day = dates[0]
    for i, (code, name) in enumerate(task.names):
        if cancel is not None and cancel.is_set():
            raise InterruptedError("自定义选股已取消")
        if i % 200 == 0:
            progress(f"计算选股条件 · {i} / {len(task.names)} 只")
        records = db.execute(
            """SELECT date,close,data FROM bars WHERE code=? AND finalized=1
               AND date BETWEEN ? AND ? ORDER BY date DESC""",
            (code, dates[-1], day),
        )
        parsed = ((d, signals16._bar(code, d, price, raw)) for d, price, raw in records)
        bars = _window(parsed, dates)
        rows.append(dict(evaluate_window(task.rule, bars), code=code, name=name, day=day))
    return rows


def _page(task, rows):
    x = task.args
    show, page, sort, desc = x["filter"], x["page"], x["sort"], x["desc"]
    matched = sum(r["matched"] for r in rows)
    available = sum(r["available"] for r in rows)
    partial = sum(r["available"] and r["missing"] > 0 for r in rows)
    selected = [
        r
        for r in rows
        if show == "all"
        or (show == "matched" and r["matched"])
        or (show == "missing" and not r["available"])
        or (show == "unmatched" and r["available"] and not r["matched"])
    ]

    def field(r):
        return r["checks"][0]["actual"] if sort == "first" else r[sort]

    # 缺项无论升序或降序均置底，值相同的按代码升序。
    def order(row):
        value = field(row)
        return (value is not None if desc else value is None), value

    selected.sort(key=order, reverse=desc)
    pages = max(1, (len(selected) + _PAGE - 1) // _PAGE)
    page = min(page, pages)
    start = (page - 1) * _PAGE
    return dict(
        day=task.dates[0],
        pool=x["pool"],
        rule=deepcopy(task.rule),
        universe=len(rows),
        blocked=task.blocked,
        excluded=task.excluded,
        matched=matched,
        available=available,
        missing=len(rows) - available,
        partial=partial,
        total=len(selected),
        pages=pages,
        page=page,
        rows=deepcopy(selected[start : start + _PAGE]),
    )


def prepare(core, x, *, background=True):
    """主线程。小范围或已有缓存直接返回分页结果，大范围交给只读工作线程。"""
    db = core.db.connection
    cache = not db.in_transaction
    with signals16._snapshot(db):
        task = _task(core, x)
        previous, rows = getattr(core, "_screen21", (None, None))
        if not cache or task.key() != previous:
            if cache and background and len(task.names) > 250:
                return None, task
            rows = _run(db, task)
            if cache:
                core._screen21 = task.key(), rows
        return _page(task, rows), None


def compute(path, task, cancel, progress):
    """工作线程只使用独立只读连接和请求快照。"""
    url = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(url, uri=True, timeout=10)) as db, signals16._snapshot(db):
        return _run(db, task, cancel, progress)


def finish(core, task, rows):
    """主线程再次确认数据库、日期、名单和股票池，一致才接受并缓存。"""
    db = core.db.connection
    if db.in_transaction:
        raise ValueError("行情库正在更新，请稍后重新选股")
    with signals16._snapshot(db):
        current = _task(core, task.args)
        if current.key() != task.key() or len(rows) != len(task.names):
            raise ValueError("行情库或选股范围已更新，请重新运行选股")
        core._screen21 = task.key(), rows
        return _page(current, rows)


def request(core, op, x):
    if not isinstance(x, dict):
        raise ValueError("选股参数无效")
    db = core.db.connection
    if op == "screen21":
        return prepare(core, x, background=False)[0]
    if op == "rules21":
        return _options(core)
    if op == "saveRule21":
        key = _save(db, x.get("rule"))
        return dict(_options(core), saved=key, message="自定义规则已保存")
    if op == "deleteRule21":
        with db:
            if not db.execute("DELETE FROM recipes21 WHERE id=?", (_id(x.get("id")),)).rowcount:
                raise ValueError("要删除的规则已不存在")
        return dict(_options(core), message="自定义规则已删除")
    raise ValueError("未知的选股操作")
