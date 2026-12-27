"""按当时可见的版本统计交易日覆盖。只读本地资料，不计算信号。"""

import re
from calendar import monthrange
from contextlib import closing
from datetime import date
from itertools import islice
from pathlib import Path

from radar.base import database as sqlite3
from radar.base import sessions as trading
from radar.market import disclosures as history30
from radar.market import flow_reports as flowfeeds28
from radar.market import statements as statements28
from radar.market import watchlist_quality as quality30
from radar.market.bar_inputs import signal_bar
from radar.strategy.metric_catalog import BACKTEST_METRICS

JOB = "calendar31"
JOBS = {JOB}
OPERATIONS = {JOB, "runCalendar31", "stopCalendar31", "pageCalendar31"}
_FIRST = "1990-01"
_PAGE = 20
_BATCH = 8
_FIELDS = {
    "stock": flowfeeds28.FIELDS["stock"],
    "value": tuple(statements28.FIELDS["value"]),
    "report": tuple(statements28.FIELDS["report"]),
}
_KINDS = ("bars", *_FIELDS)
_ABSENT = 255


def options(core):
    clock, latest = history30._clock(core.mode)
    codes, watch, held, _ = quality30._members(core, "all")
    return dict(
        demo=core.mode == "demo",
        today=clock[:10],
        latest=latest,
        firstMonth=_FIRST,
        lastMonth=clock[:7],
        counts=dict(
            all=len(codes), watch=len(watch.keys() & codes), positions=len(held.intersection(codes))
        ),
        defaults=dict(scope="all", code="600519", month=latest[:7], window=20),
    )


def prepare(core, x):
    if not isinstance(x, dict):
        raise ValueError("请检查历史覆盖参数")
    clock, latest = history30._clock(core.mode)
    month = x.get("month", latest[:7])
    if (
        not isinstance(month, str)
        or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month)
        or not _FIRST <= month <= clock[:7]
    ):
        raise ValueError(f"请选择 {_FIRST} 至 {clock[:7]} 的月份")
    window = x.get("window", 20)
    if type(window) is not int or window not in (20, 60, 120):
        raise ValueError("请选择 20、60 或 120 个交易日")
    scope, code = x.get("scope", "all"), ""
    if scope == "single":
        code = statements28.code_of(x.get("code"))
        if core.db.connection.execute(
            "SELECT 1 FROM watch WHERE code=? AND group_name='黑名单'", (code,)
        ).fetchone():
            raise ValueError("该股票在黑名单中，请更换代码")
        codes = [code]
    else:
        codes = quality30.pool(core, scope)
    return dict(
        scope=scope,
        code=code,
        month=month,
        window=window,
        mode=core.mode,
        codes=codes,
        checked=clock,
        latest=latest,
    )


def _dates(p):
    first = date.fromisoformat(p["month"] + "-01")
    days = []
    for i in range(1, monthrange(first.year, first.month)[1] + 1):
        info = trading.describe(first.replace(day=i))
        day = info["date"]
        label = info["label"]
        closed = info["session"] and day <= p["latest"]
        if info["session"] and not closed:
            label = "未收盘" if day == p["checked"][:10] else "尚未到期"
        days.append(
            dict(
                date=day, session=info["session"], closed=closed, label=label, verified=info["verified"]
            )
        )

    # 月初尚无收盘时，趋势仍截至前一月的最后收盘日，不虚构本月分母。
    end = date.fromisoformat(min(p["latest"], days[-1]["date"]))
    if not trading.is_session(end):
        end = trading.previous_session(end)
    trend = []
    while end.year >= 1990 and len(trend) < p["window"]:
        trend.append(end.isoformat())
        end = trading.previous_session(end)
    return days, trend[::-1]


def _gaps(row, fields):
    # 每类每样本仅存一个字节。0 为齐全，255 为没有可用版本，其他值逐位标明缺项。
    if not row:
        return _ABSENT
    gaps = 0
    for i, field in enumerate(fields):
        v = row.get(field)
        if field == "industry":
            valid = isinstance(v, str) and v.strip() not in ("", "-", "--")
        else:
            valid = type(v) in (int, float) and -1e17 <= v <= 1e17
        if not valid:
            gaps |= 1 << i
    return gaps


def _read(db, p, details, check, cancel, progress):
    codes, dates = p["codes"], list(details)
    # 默认 SQLite 回滚日志模式下，长读事务会阻塞桌面写入。分批短读，
    # 并核对同一只读连接上的 data_version，任何跨批次提交都会弃掉整次结果。
    version = db.execute("PRAGMA data_version").fetchone()
    as_of = p["checked"], p["latest"]
    for offset in range(0, len(codes), _BATCH):
        chunk = codes[offset : offset + _BATCH]
        if offset % 40 == 0:
            progress(f"核对收盘和历史版本 · {offset} / {len(codes)} 只")
        check()
        marks = ",".join("?" for _ in chunk)
        rows = db.execute(
            f"""SELECT code,date,close,data,finalized FROM bars
                WHERE code IN ({marks}) AND date BETWEEN ? AND ?""",
            (*chunk, dates[0], dates[-1]),
        ).fetchall()
        bars = {}
        for code, day, close, raw, final in rows:
            if day in details:
                bars[code, day] = 2 if final != 1 else int(not signal_bar(code, day, close, raw))
        snap = history30.snapshots_db(db, p["mode"], chunk, dates, cancel, window=False, as_of=as_of)
        check()
        if db.execute("PRAGMA data_version").fetchone() != version:
            raise ValueError("统计期间行情库有更新，请稍后重新统计")
        for code in chunk:
            check()
            for day, states in details.items():
                states["bars"].append(bars.get((code, day), _ABSENT))
                row = snap[code][day]
                for kind, fields in _FIELDS.items():
                    states[kind].append(_gaps(row[kind], fields))


def _stats(groups):
    counts = dict.fromkeys(_KINDS, 0)
    total = complete = 0
    for group in groups:
        total += len(group["bars"])
        complete += sum(not any(row) for row in zip(*group.values(), strict=True))
        for kind, states in group.items():
            counts[kind] += states.count(0)
    return dict(
        total=total,
        complete=complete,
        missing=total - complete,
        pct=round(100 * complete / total, 4) if total else None,
        **counts,
    )


def compute(path, p, cancel=None, progress=lambda msg: None):
    def check():
        if cancel is not None and cancel.is_set():
            raise InterruptedError("已取消覆盖统计")

    check()
    days, trend = _dates(p)
    month = [d["date"] for d in days if d["closed"]]
    dates = sorted(set(month).union(trend))
    details = {day: {kind: bytearray() for kind in _KINDS} for day in dates}
    if dates and p["codes"]:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
            _read(db, p, details, check, cancel, progress)
    check()
    stats = {d: _stats([group]) for d, group in details.items()}
    for row in days:
        if row["closed"]:
            row.update(stats[row["date"]])
    result = dict(
        scope=p["scope"],
        code=p["code"],
        month=p["month"],
        window=p["window"],
        demo=p["mode"] == "demo",
        latest=p["latest"],
        checked=p["checked"][:19],
        stockCount=len(p["codes"]),
        sessionCount=len(month),
        summary=_stats(details[d] for d in month),
        days=days,
        trend=[dict(date=d, **stats[d]) for d in trend],
        estimated=any(not d["verified"] for d in days)
        or any(not trading.verified(date.fromisoformat(d)) for d in trend),
    )
    check()
    return result, details


def _reason(kind, n):
    if kind == "bars":
        return {1: "日线无效", 2: "日线未确认", _ABSENT: "缺收盘日线"}[n]
    label = quality30.KINDS[kind]
    if n == _ABSENT:
        return f"当时无可用{label}"
    fields = [BACKTEST_METRICS[k]["label"] for i, k in enumerate(_FIELDS[kind]) if n & (1 << i)]
    return f"{label}缺{'、'.join(fields)}"


def page(codes, details, x):
    day, number, mode = x.get("day"), x.get("page", 1), x.get("filter", "missing")
    if not isinstance(day, str) or day not in details:
        raise ValueError("请选择已统计的收盘交易日")
    if type(number) is not int or number < 1 or mode not in ("missing", "all"):
        raise ValueError("请核对页码及缺项筛选条件")
    group = details[day]
    total = len(codes) if mode == "all" else _stats([group])["missing"]
    pages = max(1, (total + _PAGE - 1) // _PAGE)
    number = min(number, pages)
    entries = zip(codes, zip(*group.values(), strict=True), strict=True)
    selected = ((code, row) for code, row in entries if mode == "all" or any(row))
    rows = []
    for code, row in islice(selected, (number - 1) * _PAGE, number * _PAGE):
        status = dict(zip(_KINDS, row, strict=True))
        missing = [_reason(k, n) for k, n in status.items() if n]
        rows.append(dict(code=code, missing=missing, **{k: not n for k, n in status.items()}))
    return dict(page=number, pages=pages, total=total, rows=rows)


class Desk:
    def __init__(self, bridge):
        self.b = bridge
        self.store = self.result = self.details = None
        self.progress = ""
        self.serial = 0

    def request(self, op, x):
        if not isinstance(x, dict):
            raise ValueError("请检查历史覆盖参数")
        b = self.b
        core = b.core
        if op == JOB:
            info = options(core)
            busy = JOB in b.jobs and core.db is self.store
            if self.result and (
                core.db is not self.store
                or self.calendar is not trading._calendar
                or self.changes != core.db.connection.total_changes
                or self.result["latest"] != info["latest"]
                or self.result["checked"][:10] != info["today"]
            ):
                self.result = self.details = None
            return dict(info, busy=busy, progress=self.progress if busy else "", result=self.result)
        if op == "stopCalendar31":
            if JOB in b.jobs:
                b.jobs[JOB].set()
            return dict(jobs=list(b.jobs))
        if op == "pageCalendar31":
            if (
                core.db is not self.store
                or not self.result
                or type(x.get("id")) is not int
                or x["id"] != self.serial
            ):
                raise ValueError("覆盖结果已失效，请重新统计")
            return page(self.params["codes"], self.details, x)
        if op != "runCalendar31":
            raise ValueError("未知历史覆盖操作")
        if JOB in b.jobs:
            raise ValueError("历史覆盖正在统计")
        params = prepare(core, x)
        path = core.home / f"{core.mode}.sqlite3"
        self.params, self.store, self.changes = params, core.db, core.db.connection.total_changes
        self.calendar = trading._calendar
        self.result = self.details = None
        self.progress = "正在核对交易日历"
        return b.hub.run(
            JOB, lambda cancel, post: compute(path, params, cancel, lambda text: post("progress", text))
        )

    def receive(self, name, event, data, token):
        b = self.b
        if name != JOB or token is None or b.jobs.get(name) is not token:
            return
        stale = token.is_set() or self.store is not b.core.db or self.params["mode"] != b.core.mode
        if event == "progress":
            if not stale:
                self.progress = str(data)
                b.send(calendarProgress31=self.progress)
            return
        del b.jobs[name]
        self.progress = ""
        reply = dict(jobs=list(b.jobs), calendarReady31=True)
        if stale:
            reply["calendarError31"] = "已取消覆盖统计"
        elif event != "done":
            reply["calendarError31"] = str(data)
            b.services.record_error(data)
        else:
            self.result, self.details = data
            self.serial += 1
            self.result["id"] = self.serial
            reply["calendarResult31"] = self.result
        b.send(**reply)
