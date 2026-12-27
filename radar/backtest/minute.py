"""Minute archive inspection, deterministic demo paths, read-only computation and frozen reports."""

import hashlib
import json
import math
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from random import Random

from radar.backtest import minute_engine as engine39
from radar.base import database as sqlite3
from radar.base import import_files, timing
from radar.base import sessions as trading
from radar.market import corporate_actions as rights33
from radar.market import demo
from radar.market import execution as market
from radar.market import intraday as minute18
from radar.market import minute_archive as archive25
from radar.market import minute_bars as metric18
from radar.market.bar_inputs import signal_bar

JOB = "run39"
OPERATIONS = {JOB, "lab39", "inspect39", "stop39", "report39", "applyMinutes39"}
JOBS = {JOB}
DEFAULTS = dict(
    period=5,
    rule="opening",
    capital=100000,
    allocation=50,
    participation=5,
    stop=3,
    take=6,
    trail=2,
    hold=2,
)


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS runs39(id INTEGER PRIMARY KEY,stamp TEXT, code TEXT,rule TEXT,
          period INTEGER,start TEXT,end TEXT,net REAL,detail TEXT NOT NULL,digest TEXT)""")


def days(start, end):
    try:
        a, b = date.fromisoformat(start), date.fromisoformat(end)
    except (TypeError, ValueError):
        raise ValueError("请填写起止日期") from None
    if b < a or a.year < 1990 or (b - a).days > 367:
        raise ValueError("单次区间请控制在一年内")
    result = []
    while a <= b:
        if trading.is_session(a):
            result.append(str(a))
        a += timedelta(days=1)
    if not 1 <= len(result) <= 120:
        raise ValueError("请选择 1 至 120 个交易日")
    return result


def available(c, code):
    if c.mode == "demo":
        history = demo.history(code)
        return [b["date"] for b in history[-30:]]
    return [
        r[0]
        for r in c.db.connection.execute(
            "SELECT DISTINCT day FROM minute25 WHERE code=? ORDER BY day", (code,)
        )
    ]


def options(c, x):
    db = c.db.connection
    default = db.execute("SELECT code FROM minute25 ORDER BY day DESC LIMIT 1").fetchone()
    code = archive25.ticker(
        x.get("code") or ("601899" if c.mode == "demo" or not default else default[0])
    )
    dates = available(c, code)
    history = [
        dict(r)
        for r in db.execute(
            "SELECT id,stamp,code,rule,period,start,end,net FROM runs39 ORDER BY id DESC LIMIT 100"
        )
    ]
    return dict(
        code=code,
        dates=dates,
        history=history,
        demo=c.mode == "demo",
        rules=engine39.RULES,
        defaults=dict(
            DEFAULTS,
            code=code,
            start=dates[-min(len(dates), 20)] if dates else "",
            end=dates[-1] if dates else "",
            **market.DEFAULT_COSTS,
        ),
    )


def parameters(c, x):
    code = archive25.ticker(x.get("code"))
    rule = x.get("rule")
    if not isinstance(rule, str) or rule not in engine39.RULES:
        raise ValueError("请选择分钟策略")
    bars = days(x.get("start"), x.get("end"))
    t = timing.now() if c.mode == "live" else datetime.fromisoformat(demo.AS_OF)
    if bars[-1] > str(t.date()):
        raise ValueError("结束日期尚未到达")

    def value(k, low, high, integer=False):
        try:
            v = float(x[k])
            if (
                isinstance(x[k], bool)
                or not math.isfinite(v)
                or not low <= v <= high
                or integer
                and not v.is_integer()
            ):
                raise ValueError
            return int(v) if integer else v
        except (TypeError, ValueError, KeyError):
            raise ValueError(
                f"参数 {k} 须在 {low} 至 {high} 之间" + ("且为整数" if integer else "")
            ) from None

    period = value("period", 1, 15, True)
    if period not in (1, 5, 15):
        raise ValueError("请选择 1、5 或 15 分钟")
    if c.mode == "demo" and not set(bars).issubset(available(c, code)):
        raise ValueError("请选择带有模拟分钟路径的日期和股票")
    return dict(
        code=code,
        mode=c.mode,
        rule=rule,
        period=period,
        start=bars[0],
        end=bars[-1],
        capital=value("capital", 1000, 100000000, True),
        allocation=value("allocation", 1, 100, True),
        participation=value("participation", 0.1, 30),
        stop=value("stop", 0.1, 50),
        take=value("take", 0.1, 100),
        trail=value("trail", 0.1, 50),
        hold=value("hold", 1, 60, True),
        costs=market.validate_costs({k: value(k, 0, 1000) for k in market.DEFAULT_COSTS}),
    )


def demo_minutes(code, daily):
    """Synthetic history is for testing only, and never appears in the online library."""
    day = daily["date"]
    if day == demo.AS_OF[:10]:
        return minute18._demo(code)
    rng = Random(code + ":" + day)
    early = rng.random() < 0.5
    anchors = [
        (0, daily["open"]),
        (rng.randint(17, 91), daily["high" if early else "low"]),
        (rng.randint(121, 182), daily["low" if early else "high"]),
        (237, daily["close"]),
        (240, daily["close"]),
    ]
    weights = [
        (1 + math.exp(-i / 20)) * rng.uniform(0.5, 1.5) if i not in (238, 239) else 0
        for i in range(1, 241)
    ]
    weights[rng.randint(16, 209)] *= 8
    vol = sum(weights)
    rows = []
    previous = daily["open"]
    for (lo, v), (hi, w) in zip(anchors, anchors[1:]):
        for i in range(lo + 1, hi + 1):
            price = round(v + (w - v) * (i - lo) / (hi - lo), 2)
            size = round(daily["volume"] * weights[i - 1] / vol)
            rows.append(
                dict(
                    time=day + " " + engine39.clock(i) + ":00",
                    open=previous,
                    high=max(price, previous),
                    low=min(price, previous),
                    close=price,
                    volume=size,
                    amount=round(size * (previous + price) / 2, 2),
                )
            )
            previous = price
    return rows


def load(db, p, t):
    code = p["code"]
    sessions = days(p["start"], p["end"])
    inputs = {}
    providers = defaultdict(set)
    marks = {}
    before = str(trading.previous_session(date.fromisoformat(sessions[0])))
    if p["mode"] == "demo":
        daily = {b["date"]: b for b in demo.history(code)}
        for d in sessions:
            inputs[d] = demo_minutes(code, daily[d])
            providers[d].add("合成分钟路径")
        marks = {d: b["close"] for d, b in daily.items()}
    else:
        groups = defaultdict(list)
        for day, stamp, opening, high, low, close, volume, amount, source in db.execute(
            """SELECT day,stamp,open,high,low,close,volume,amount,source FROM minute25
            WHERE code=? AND day BETWEEN ? AND ? AND stamp<=? ORDER BY stamp""",
            (code, before, p["end"], str(t)),
        ):
            if stamp[:10] != day:
                raise ValueError("分钟存档日期与时间戳不符")
            groups[day].append(
                dict(
                    day=stamp,
                    open=opening,
                    high=high,
                    low=low,
                    close=close,
                    volume=volume,
                    amount=amount,
                )
            )
            providers[day].add(source)
        for day, group in groups.items():
            rows = minute18._normalize(group, t)
            if day in sessions:
                inputs[day] = rows
            if rows[-1]["time"][11:16] == "15:00":
                marks[day] = rows[-1]["close"]
        for day, price, raw in db.execute(
            "SELECT date,close,data FROM bars WHERE code=? AND finalized=1 AND date>=? AND date<?",
            (code, before, p["end"]),
        ):
            if signal_bar(code, day, price, raw):
                # Conflicting prices cannot be silently used to decide a limit.
                marks[day] = price if marks.get(day, price) == price else None
    if not any(inputs.values()):
        raise ValueError("区间内没有分钟数据，请先归档或导入 1 分钟 CSV")
    actions, _ = rights33.schedule(db, p["mode"], [code], before, p["end"], str(t), "known")
    for i, day in enumerate(sessions):
        previous = marks.get(sessions[i - 1] if i else before)
        yield day, inputs.get(day, []), previous, actions.get(code, {}).get(day), sorted(providers[day])


def compute(path, p, token=None, inspect=False):
    t = timing.now()
    engine = engine39.Engine(p)
    evidence = []
    digest = hashlib.sha256()
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        for i, (day, rows, prev, action, sources) in enumerate(load(db, p, t)):
            if token and token.is_set():
                raise InterruptedError
            digest.update(json.dumps([day, rows, prev, action, sources], sort_keys=True).encode())
            grade = (
                engine39.grade(day, rows, p["period"], prev)
                if inspect
                else engine.day(i, day, rows, prev, action)
            )
            evidence.append(dict(grade, sources=sources))
    summary = dict(
        params=p,
        coverage=evidence,
        digest=digest.hexdigest(),
        stamp=str(t)[:19],
        missing=sum(r["missing"] for r in evidence),
        count=sum(r["raw"] for r in evidence),
    )
    return summary if inspect else dict(summary, **engine.report())


def save(db, result):
    payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    p = result["params"]
    with db:
        return db.execute(
            "INSERT INTO runs39(stamp,code,rule,period,start,end,net,detail,digest) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                result["stamp"],
                p["code"],
                p["rule"],
                p["period"],
                p["start"],
                p["end"],
                result["totals"]["net"],
                payload,
                hashlib.sha256(payload.encode()).hexdigest(),
            ),
        ).lastrowid


def report(db, key):
    if type(key) is not int:
        raise ValueError("请选择分钟报告")
    row = db.execute("SELECT detail,digest FROM runs39 WHERE id=?", (key,)).fetchone()
    if not row or hashlib.sha256(row[0].encode()).hexdigest() != row[1]:
        raise ValueError("报告不存在或校验不通过")
    return dict(json.loads(row[0]), id=key)


def read_csv(c, path):
    if c.mode != "live":
        raise ValueError("请切换到联网库后导入个人数据")
    p = Path(path)
    if (
        not p.is_file()
        or p.is_symlink()
        or p.suffix.lower() != ".csv"
        or p.stat().st_size > import_files.MAX_FILE
    ):
        raise ValueError("请使用不超过 12 MiB 的 CSV 文件")
    data = iter(import_files.csv_rows(p.read_bytes()))
    aliases = dict(
        证券代码="code",
        代码="code",
        时间="time",
        开盘="open",
        最高="high",
        最低="low",
        收盘="close",
        成交量="volume",
        成交额="amount",
    )
    keys = [aliases.get(k, k) for k in next(data, [])]
    if not {"code", "time", "open", "high", "low", "close", "volume"} <= set(keys) or len(keys) != len(
        set(keys)
    ):
        raise ValueError("分钟列名缺失或重复")
    groups = defaultdict(list)
    existing = defaultdict(set)
    t = timing.now()
    for line, row in enumerate(data, 2):
        if line > 50001:
            raise ValueError("每次最多导入 5 万条分钟线")
        x = {k: v.strip() for k, v in zip(keys, row)}
        try:
            code = archive25.ticker(x["code"])
            stamp = x["time"] + (":00" if len(x["time"]) == 16 else "")
            minute = datetime.fromisoformat(stamp)
            if not metric18.slot(stamp) or minute > t or not trading.is_session(minute.date()):
                raise ValueError
            x = dict(x, day=stamp)
            normalized = minute18._normalize([x], t)[0]
            if stamp in existing[code]:
                raise ValueError
            existing[code].add(stamp)
            groups[code].append(normalized)
        except (ValueError, IndexError, TypeError, KeyError):
            raise ValueError(f"第 {line} 行，代码、交易分钟、日期或量价无效，或时间重复") from None
    if not groups:
        raise ValueError("没有分钟数据")
    packets = []
    ignored = 0
    db = c.db.connection
    for code, rows in groups.items():
        have = {r[0] for r in db.execute("SELECT stamp FROM minute25 WHERE code=?", (code,))}
        for r in rows:
            if r["time"] in have:
                ignored += 1
                continue
            packets.append(
                (
                    code,
                    r["time"][:10],
                    r["time"],
                    r["high"],
                    r["close"],
                    r["open"],
                    r["low"],
                    r["volume"],
                    r["amount"],
                    "本地 1 分钟 CSV",
                )
            )
    return dict(
        codes=sorted(groups), count=len(packets), ignored=ignored, token=import_files.digest(packets)
    ), packets


class Desk:
    def __init__(self, b):
        self.b = b
        self.stage = None

    def stage_csv(self, path):
        self.stage = None
        preview, rows = read_csv(self.b.core, path)
        self.stage = (preview, rows)
        return preview

    def request(self, op, x):
        b = self.b
        c = b.core
        db = c.db.connection
        if op == "lab39":
            return dict(**options(c, x), busy=JOB in b.jobs)
        if op == "report39":
            return report(db, x.get("id"))
        if op == "stop39":
            if JOB in b.jobs:
                b.jobs[JOB].set()
            return dict(stopping=True)
        if op == "applyMinutes39":
            if (
                not self.stage
                or x.get("token") != self.stage[0]["token"]
                or not x.get("confirm")
                or c.mode != "live"
            ):
                raise ValueError("请重新预览后确认导入")
            count = archive25.import_minutes(db, self.stage[1])
            self.stage = None
            return dict(count=count)
        p = parameters(c, x)
        path = c.home / f"{c.mode}.sqlite3"
        b.hub.run(JOB, lambda token, post: compute(path, p, token, op == "inspect39"))
        return dict(busy=True)

    def receive(self, name, event, arg, token):
        b = self.b
        if name != JOB or b.jobs.get(name) is not token:
            return
        del b.jobs[JOB]
        if token.is_set():
            arg = dict(fault="计算已取消")
        elif event != "done":
            arg = dict(fault="分钟回测未完成 · " + str(arg))
        elif "totals" in arg:
            arg["id"] = save(b.core.db.connection, arg)
        b.send(jobs=list(b.jobs), result39=arg)
