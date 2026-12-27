"""策略工坊。编辑器、收盘筛选、历史回测和提醒共用同一套结构化条件。"""

import json
from bisect import bisect_left, bisect_right
from contextlib import closing
from copy import deepcopy
from datetime import date
from functools import lru_cache
from math import fsum
from operator import itemgetter
from pathlib import Path
from weakref import ref

from radar.base import database, price_rules
from radar.base import sessions as trading
from radar.market.bar_inputs import valid_bar
from radar.strategy import indicators
from radar.strategy import rules as screen_rules
from radar.strategy import signals as strategy_signals

OPERATIONS = {"formula26", "saveFormula26", "deleteFormula26", "screen26"}
METRICS = indicators.METRICS
_PERIODS = {"D": "日", "W": "周", "M": "月"}
_MAX_BYTES = 65536


def _number(x, low, high, label):
    if type(x) not in (int, float) or not low <= x <= high:
        raise ValueError(f"{label}须为 {low} 至 {high} 的有限数字")
    return x


def _leaf(item):
    if not isinstance(item, dict) or item.keys() - {"metric", "days", "op", "value", "period", "streak"}:
        raise ValueError("条件字段无效，请使用策略编辑器")
    key, op = item.get("metric"), item.get("op")
    if (
        not isinstance(key, str)
        or key not in indicators.BY_KEY
        or not isinstance(op, str)
        or op not in screen_rules._COMPARE
    ):
        raise ValueError("指标或比较符无效")
    meta = indicators.BY_KEY[key]
    n, period, streak = item.get("days", 0), item.get("period", "D"), item.get("streak", 1)
    if type(n) is not int or not meta["minDays"] <= n <= meta["maxDays"]:
        raise ValueError(f"{meta['label']} 的参数须为 {meta['minDays']} 至 {meta['maxDays']} 的整数")
    if not isinstance(period, str) or period not in _PERIODS:
        raise ValueError("请选择日线、周线或月线")
    if type(streak) is not int or not 1 <= streak <= 20:
        raise ValueError("连续周期数须为 1 至 20 的整数")
    value = _number(item.get("value"), -1e12, 1e12, "条件阈值")
    return dict(metric=key, days=n, op=op, value=value, period=period, streak=streak)


def _group(root):
    count = 0

    def parse(group, depth):
        nonlocal count
        if depth > 4:
            raise ValueError("每侧最多嵌套 4 层条件组")
        if not isinstance(group, dict) or group.keys() - {"logic", "conditions"}:
            raise ValueError("条件组字段无效")
        logic, items = group.get("logic"), group.get("conditions")
        if logic not in ("all", "any") or not isinstance(items, list) or not 1 <= len(items) <= 20:
            raise ValueError("每组须选择全部或任一满足，包含 1 至 20 项")
        children = []
        for item in items:
            if isinstance(item, dict) and "conditions" in item:
                children.append(parse(item, depth + 1))
            else:
                count += 1
                if count > 20:
                    raise ValueError("买入、卖出各限 20 条指标条件")
                children.append(_leaf(item))
        return dict(logic=logic, conditions=children)

    return parse(root, 1)


def normalize(rule):
    """只认结构化字段，拒绝多余字段、表达式文本、布尔数值、非有限数与越界参数。"""
    if not isinstance(rule, dict) or rule.keys() - {
        "id",
        "name",
        "buy",
        "sell",
        "takeProfit",
        "stopLoss",
    }:
        raise ValueError("策略格式无效，请使用策略编辑器")
    name = rule.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 32 or not name.isprintable():
        raise ValueError("策略名称须为 1 至 32 个可见字符")
    result = dict(
        name=name.strip(),
        buy=_group(rule.get("buy")),
        sell=_group(rule["sell"]) if rule.get("sell") is not None else None,
        takeProfit=_number(rule.get("takeProfit", 0), 0, 1000, "止盈百分比"),
        stopLoss=_number(rule.get("stopLoss", 0), 0, 100, "止损百分比"),
    )
    if "id" in rule:
        result["id"] = screen_rules._id(rule["id"])
    return result


def _term(metric, op, value, days=0, period="D", streak=1):
    return dict(metric=metric, op=op, value=value, days=days, period=period, streak=streak)


def _join(logic, *terms):
    return dict(logic=logic, conditions=list(terms))


TEMPLATES = [
    normalize(
        dict(
            name="放量突破与趋势确认",
            buy=_join(
                "all",
                _term("change", ">", 0, 1),
                _term("volumeRatio", ">=", 1.1, 5),
                _join("any", _term("breakout", ">", 0, 10), _term("rsi", ">=", 55, 14)),
            ),
            sell=_join("any", _term("bias", "<", 0, 10), _term("macdDeath", "=", 1)),
            takeProfit=12,
            stopLoss=6,
        )
    ),
    normalize(
        dict(
            name="日周月趋势共振",
            buy=_join(
                "all",
                _term("bias", ">", 0, 5, streak=2),
                _term("change", ">", 0, 2, "W"),
                _term("change", ">", 0, 1, "M"),
            ),
            sell=_join("any", _term("bias", "<", 0, 5, streak=2), _term("change", "<", 0, 1, "W")),
            takeProfit=20,
            stopLoss=8,
        )
    ),
    normalize(
        dict(
            name="震荡回落观察",
            buy=_join(
                "any",
                _join("all", _term("bollPercent", "<", 25, 20), _term("rsi", "<", 45, 14)),
                _join("all", _term("kdjJ", "<", 20, 9), _term("wr", ">", 75, 14)),
            ),
            sell=_join("any", _term("bollPercent", ">=", 75, 20), _term("kdjJ", ">", 90, 9)),
            takeProfit=8,
            stopLoss=5,
        )
    ),
]


def export_json(rule):
    data = normalize(rule)
    data.pop("id", None)
    return json.dumps(
        dict(format="StockRadar.formula26", version=1, rule=data),
        ensure_ascii=False,
        allow_nan=False,
        indent=2,
    )


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("JSON 字段重复")
    return obj


def import_json(raw):
    """导入只创建无编号草稿，不写库、不按文件中的编号覆盖本地记录。"""
    if not isinstance(raw, (str, bytes)) or len(raw) > _MAX_BYTES:
        raise ValueError("只可导入不超过 64 KiB 的策略 JSON")
    try:
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        if len(raw) > _MAX_BYTES:
            raise ValueError()
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("请使用不超过 64 KiB、无重复字段的 UTF-8 策略 JSON") from exc
    if (
        not isinstance(payload, dict)
        or payload.keys() != {"format", "version", "rule"}
        or payload["format"] != "StockRadar.formula26"
        or type(payload["version"]) is not int
        or payload["version"] != 1
    ):
        raise ValueError("策略文件格式或版本无效")
    result = normalize(payload["rule"])
    result.pop("id", None)
    return result


def _aggregate(bars):
    return dict(
        date=bars[-1]["date"],
        open=bars[0]["open"],
        close=bars[-1]["close"],
        high=max(b["high"] for b in bars),
        low=min(b["low"] for b in bars),
        volume=fsum(b["volume"] for b in bars),
        amount=fsum(b["amount"] for b in bars) if all(b.get("amount") for b in bars) else 0,
    )


@lru_cache(maxsize=16384)
def _calendar_info(calendar, stamp):
    # 日期边界只看交易日历，绝不以数据库中下一根行情的日期推断周末、月末。
    day = date.fromisoformat(stamp)
    prev = trading.previous_session(day)
    following = trading.next_session(day)
    week = day.isocalendar()[:2]
    return (
        prev.isoformat(),
        (prev.isocalendar()[:2] != week, following.isocalendar()[:2] != week),
        (prev.month != day.month, following.month != day.month),
    )


class _Frame:
    """连续日线片段内已完成的 K 线。位置 -1 表示本片段尚无已完成周期。"""

    def __init__(self, daily, period):
        self.cache = {}
        if period == "D":
            self.bars = daily
            self.positions = range(len(daily))
            return
        self.bars = []
        self.positions = []
        start = None
        for i, bar in enumerate(daily):
            first, last = _calendar_info(trading._calendar, bar["date"])[1 if period == "W" else 2]
            if first:
                start = i
            if last and start is not None:
                self.bars.append(_aggregate(daily[start : i + 1]))
                start = None
            self.positions.append(len(self.bars) - 1)

    def values(self, item):
        key = item["metric"], item["days"]
        if key not in self.cache:
            self.cache[key] = indicators.values(*key, self.bars)
        return self.cache[key]

    def flags(self, item, start, end):
        """按周期递增计算连续满足次数与最近缺项，避免反复扫描连续条件窗口。"""
        compare = screen_rules._COMPARE[item["op"]]
        threshold, streak = item["value"], item["streak"]
        positions = self.positions[start:end]
        if positions[-1] < 0:
            return [None] * len(positions)
        first = max(0, positions[0] - streak + 1)
        hits = valid = 0
        flags = []
        for actual in self.values(item)[first : positions[-1] + 1]:
            if actual is None:
                hits = valid = 0
            else:
                valid += 1
                hits = hits + 1 if compare(actual, threshold) else 0
            flags.append(hits >= streak if valid >= streak else None)
        return [flags[p - first] if p >= 0 else None for p in positions]

    def check(self, item, index, path):
        key, n, period, streak = item["metric"], item["days"], item["period"], item["streak"]
        unit = _PERIODS[period]
        meta = indicators.BY_KEY[key]
        count = self.positions[index] + 1 if index >= 0 else 0
        needed = indicators.required(key, n) + streak - 1
        # 单日筛选的滚动指标只需末尾窗口。递推指标从连续段起点预热。
        if (key, n) in self.cache:
            values = self.cache[key, n][max(0, count - streak) : count]
        else:
            first = 0 if key in indicators.RECURSIVE else max(0, count - needed)
            values = indicators.values(key, n, self.bars[first:count])[-streak:]
        values = [None] * (streak - len(values)) + values
        ok = None
        reason = ""
        if index < 0:
            reason = "当日缺少有效已确认收盘日线"
        elif count < needed:
            reason = f"需连续 {needed} 根完整{unit}线，现有 {count} 根"
        elif None in values:
            reason = f"{meta['label']}数据缺失或无效"
        else:
            ok = all(screen_rules._COMPARE[item["op"]](v, item["value"]) for v in values)
        label = meta["label"] + (f"（{n}{unit}）" if n else f"（{unit}线）")
        return dict(
            item,
            label=label,
            unit=meta["unit"],
            path=path,
            asOf=self.bars[count - 1]["date"] if count else "",
            actual=values[-1],
            values=values,
            passed=ok,
            reason=reason,
        )


def _combine(logic, flags):
    # 与条件选股一致，全部满足要求每项可判定，任一满足要求至少一项可判定。
    if logic == "all":
        return None if None in flags else all(flags)
    return any(flags) or (False if False in flags else None)


class _Segment:
    def __init__(self, bars):
        self.bars = bars
        self.frames = {}

    def frame(self, period):
        if period not in self.frames:
            self.frames[period] = _Frame(self.bars, period)
        return self.frames[period]

    def flags(self, node, start, end):
        if node is None:
            return [False] * (end - start)
        if "metric" in node:
            return self.frame(node["period"]).flags(node, start, end)
        items = [self.flags(child, start, end) for child in node["conditions"]]
        if len(items) == 1:
            return items[0]
        return [_combine(node["logic"], row) for row in zip(*items)]

    def explain(self, root, index, day):
        checks = []

        def walk(node, path):
            if "metric" in node:
                check = self.frame(node["period"]).check(node, index, path.rstrip(" /"))
                checks.append(check)
                return check["passed"]
            text = "全部" if node["logic"] == "all" else "任一"
            results = [
                walk(child, f"{path}{text} {i} / ") for i, child in enumerate(node["conditions"], 1)
            ]
            return _combine(node["logic"], results)

        flag = walk(root, "")
        bars = self.bars[max(0, index - 1) : index + 1]
        return dict(
            day=day,
            bars=index + 1,
            close=bars[-1]["close"] if bars else None,
            change=screen_rules._actual("change", 1, bars) if len(bars) == 2 else None,
            amount=screen_rules._actual("amount", 0, bars) if bars else None,
            passed=sum(c["passed"] is True for c in checks),
            missing=sum(c["passed"] is None for c in checks),
            matched=flag is True,
            available=flag is not None,
            reason=next((c["reason"] for c in checks if c["reason"]), ""),
            checks=checks,
        )


def _side(rule, side):
    if side not in ("buy", "sell") or not rule[side]:
        raise ValueError("请先设置待筛选的买入或卖出条件")
    return rule[side]


class Series:
    """单股连续片段的集合，可跨参数方案复用指标数列，不持有数据库。"""

    def __init__(self, segments, last):
        self.segments = segments
        self.last = last

    def signals(self, rule, start=None, end=None):
        """输出指定闭区间的信号，起点之前的有效历史仍用于预热。"""
        rule = normalize(rule)
        result = {}
        for segment in self.segments:
            bars = segment.bars
            left = bisect_left(bars, start, key=itemgetter("date")) if start is not None else 0
            right = bisect_right(bars, end, key=itemgetter("date")) if end is not None else len(bars)
            if left >= right:
                continue
            buy, sell = segment.flags(rule["buy"], left, right), segment.flags(rule["sell"], left, right)
            result.update((bar["date"], (b, s)) for bar, b, s in zip(bars[left:right], buy, sell))
        return result

    def evaluate(self, rule, day=None, side="buy"):
        root = _side(normalize(rule), side)
        day = self.last if day is None else day
        for segment in reversed(self.segments):
            if segment.bars[0]["date"] <= day <= segment.bars[-1]["date"]:
                for i, bar in enumerate(segment.bars):
                    if bar["date"] == day:
                        return segment.explain(root, i, day)
        return _Segment([]).explain(root, -1, day)


def prepare_series(bars, day=None):
    """只采纳升序且已收盘的有效日线。缺口、无效行和昨收矛盾均断开递推。"""
    limit = screen_rules._cutoff("live")
    if day is not None:
        if not screen_rules._session(day) or day > limit:
            raise ValueError("请选择已经收盘的交易日")
        limit = day
    segments = []
    current = []
    last = ""
    code = None
    for bar in bars:
        if not isinstance(bar, dict):
            continue
        stamp = bar.get("date")
        if not screen_rules._session(stamp) or stamp > limit or bar.get("finalized", True) is not True:
            continue
        if stamp <= last:
            raise ValueError("日线须按日期严格升序排列且不重复")
        last = stamp
        if "code" in bar:
            if code is not None and code != bar["code"]:
                raise ValueError("只能使用同一只股票的日线")
            code = bar["code"]
        if (
            not valid_bar(bar, code)
            or bar.get("adjusted")
            or bar.get("exRight")
            or not all(price_rules.price_fen(bar[k]) for k in ("open", "high", "low", "close"))
        ):
            current = []
            continue
        if (
            not current
            or current[-1]["date"] != _calendar_info(trading._calendar, stamp)[0]
            or bar.get("prev", current[-1]["close"]) != current[-1]["close"]
        ):
            current = []
            segments.append(_Segment(current))
        current.append(bar)
    return Series(segments, day or last)


def evaluate(rule, bars, day=None, side="buy"):
    return prepare_series(bars, day).evaluate(rule, day, side)


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS formulas26 (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE, data TEXT NOT NULL)""")


def saved(db):
    rules = []
    for key, name, data in db.execute("SELECT id,name,data FROM formulas26 ORDER BY id DESC"):
        try:
            rules.append(normalize(dict(json.loads(data), id=key, name=name)))
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError(f"策略 {key} 数据损坏，请检查本地数据库") from exc
    return rules


def _save(db, rule):
    data = normalize(rule)
    key = data.pop("id", None)
    name = data.pop("name")
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    try:
        with db:
            if key is None:
                return db.execute(
                    "INSERT INTO formulas26(name,data) VALUES (?,?)", (name, raw)
                ).lastrowid
            if not db.execute(
                "UPDATE formulas26 SET name=?,data=? WHERE id=?", (name, raw, key)
            ).rowcount:
                raise ValueError("要更新的策略已不存在")
            return key
    except database.IntegrityError as exc:
        raise ValueError("已有同名策略，请更换名称或编辑原策略") from exc


def _options(core):
    menu = screen_rules._options(core)
    legacy = [
        normalize(dict(name=r["name"], buy=dict(logic=r["logic"], conditions=r["conditions"])))
        for r in menu["rules"]
    ]
    return dict(
        menu,
        legacy=legacy,
        templates=deepcopy(TEMPLATES),
        rules=saved(core.db.connection),
        metrics=deepcopy(METRICS),
    )


def _max_daily(node):
    """有限窗口只读所需历史，周、月另留一个未结束周期。递推指标读取完整连续段。"""
    if "metric" in node:
        if node["metric"] in indicators.RECURSIVE:
            return None
        count = indicators.required(node["metric"], node["days"]) + node["streak"] - 1
        # 自然周、自然月分别最多 5、23 个工作日，节假日只会减少所需日线。
        return {"D": count, "W": 5 * (count + 1), "M": 23 * (count + 1)}[node["period"]]
    counts = [_max_daily(child) for child in node["conditions"]]
    return None if None in counts else max(counts)


def _task(core, x):
    if not isinstance(x, dict):
        raise ValueError("请检查筛选参数")
    rule = normalize(x.get("rule"))
    side = x.get("side", "buy")
    _side(rule, side)
    pool = x.get("pool", "local")
    day = x.get("day", "")
    if day == "":
        day = screen_rules._bounds(core)[1]
        if not day:
            raise ValueError("本地暂无确认收盘日线，请先加载或导入个股日线")
    elif not screen_rules._session(day) or day > screen_rules._cutoff(core.mode):
        raise ValueError("请选择已经收盘的交易日")
    sort, desc = x.get("sort", "change"), x.get("desc", True)
    show, page = x.get("filter", "matched"), x.get("page", 1)
    if sort not in ("change", "code", "close", "amount", "first", "passed") or type(desc) is not bool:
        raise ValueError("排序方式无效")
    if show not in ("matched", "all", "missing", "unmatched") or type(page) is not int or page < 1:
        raise ValueError("筛选状态或页码无效")
    codes, blocked, excluded = screen_rules._scope(core, pool, x.get("codes"))
    names = [(c, core.q.get(c, {}).get("name") or c) for c in codes]
    db = core.db.connection
    version = (
        core.mode,
        ref(core.db),
        db.total_changes,
        db.execute("PRAGMA data_version").fetchone()[0],
        trading._calendar,
        side,
    )
    args = dict(
        rule=rule,
        pool=pool,
        codes=deepcopy(x.get("codes")) if pool == "custom" else None,
        day=x.get("day", ""),
        side=side,
        sort=sort,
        desc=desc,
        filter=show,
        page=page,
    )
    return screen_rules._Task(args, version, rule, names, [day], blocked, excluded)


def _run(db, task, cancel=None, progress=lambda msg: None):
    rows = []
    day = task.dates[0]
    root = task.rule[task.args["side"]]
    count = _max_daily(root)
    for i, (code, name) in enumerate(task.names):
        if cancel is not None and cancel.is_set():
            raise InterruptedError("策略筛选已取消")
        if i % 100 == 0:
            progress(f"计算策略条件 · {i} / {len(task.names)} 只")
        records = db.execute(
            """SELECT date,close,data FROM bars WHERE code=? AND finalized=1
                            AND date BETWEEN '1990-01-01' AND ? ORDER BY date DESC""",
            (code, day),
        )
        bars = []
        expected = day
        for stamp, close, raw in records:
            if stamp != expected:
                break
            bar = strategy_signals._bar(code, stamp, close, raw)
            if not bar or (bars and bars[-1].get("prev", close) != close):
                break
            bars.append(bar)
            if count and len(bars) >= max(2, count):
                break
            expected = _calendar_info(trading._calendar, stamp)[0]
        bars.reverse()
        hit = _Segment(bars).explain(root, len(bars) - 1, day)
        rows.append(dict(hit, code=code, name=name))
    return rows


def screen(core, rule, day="", pool="local", codes=None, side="buy"):
    """提醒与批处理使用的全量结果，返回名单过滤后的每只股票和逐项依据。"""
    db = core.db.connection
    with strategy_signals._snapshot(db):
        task = _task(core, dict(rule=rule, day=day, pool=pool, codes=codes, side=side))
        return _run(db, task)


def _page(task, rows):
    return dict(screen_rules._page(task, rows), side=task.args["side"])


def prepare(core, x, *, background=True):
    db = core.db.connection
    cache = not db.in_transaction
    with strategy_signals._snapshot(db):
        task = _task(core, x)
        previous, rows = getattr(core, "_screen26", (None, None))
        if not cache or task.key() != previous:
            if cache and background and len(task.names) > 100:
                return None, task
            rows = _run(db, task)
            if cache:
                core._screen26 = task.key(), rows
        return _page(task, rows), None


def compute(path, task, cancel, progress):
    url = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(database.connect(url, uri=True, timeout=10)) as db, strategy_signals._snapshot(db):
        return _run(db, task, cancel, progress)


def finish(core, task, rows):
    db = core.db.connection
    if db.in_transaction:
        raise ValueError("行情库正在更新，请稍后重新筛选")
    with strategy_signals._snapshot(db):
        current = _task(core, task.args)
        if current.key() != task.key() or len(rows) != len(task.names):
            raise ValueError("行情库或筛选范围已更新，请重新运行筛选")
        core._screen26 = task.key(), rows
        return _page(current, rows)


def request(core, op, x):
    if not isinstance(x, dict):
        raise ValueError("策略参数无效")
    db = core.db.connection
    if op == "formula26":
        return _options(core)
    if op == "saveFormula26":
        key = _save(db, x.get("rule"))
        return dict(_options(core), saved=key, message="策略已保存")
    if op == "deleteFormula26":
        with db:
            if not db.execute(
                "DELETE FROM formulas26 WHERE id=?", (screen_rules._id(x.get("id")),)
            ).rowcount:
                raise ValueError("要删除的策略已不存在")
        return dict(_options(core), message="策略已删除")
    if op == "screen26":
        return prepare(core, x, background=False)[0]
    raise ValueError("未知的策略操作")
