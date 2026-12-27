"""Persistent, date-keyed one-minute observations and non-destructive daily coverage."""

import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from radar.base import quote_fields, timing
from radar.base import sessions as trading
from radar.base.quote_fields import tick_bar
from radar.base.symbols import STOCK
from radar.market import chart_adjustments as adjust17
from radar.market import data_center as center17
from radar.market import demo
from radar.market import feed_policy as sources17
from radar.market import intraday as minute18
from radar.market import minute_bars as metric18
from radar.market import quotes as feeds
from radar.market.bar_inputs import valid_bar
from radar.market.trading_events import STATES


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS minute25 (
          code TEXT,day TEXT NOT NULL,stamp TEXT,high REAL NOT NULL,close REAL NOT NULL,open REAL NOT NULL,
          low REAL NOT NULL,volume INTEGER NOT NULL,amount REAL,source TEXT NOT NULL,PRIMARY KEY(code,stamp))""")
        db.execute("CREATE INDEX IF NOT EXISTS minute25_day ON minute25(code,day)")
        db.execute("""CREATE TABLE IF NOT EXISTS states25(
          id INTEGER PRIMARY KEY AUTOINCREMENT,code TEXT NOT NULL,day TEXT NOT NULL,kind TEXT NOT NULL,
          source TEXT NOT NULL, UNIQUE(code,day))""")


def ticker(value):
    if not isinstance(value, str) or not value.isascii() or not STOCK.fullmatch(value):
        raise ValueError("请填写沪深 A 股六位代码")
    return value


def import_minutes(db, rows):
    """A confirmed CSV may fill gaps, never replace an observation already on file."""
    before = db.total_changes
    with db:
        db.executemany("INSERT OR IGNORE INTO minute25 VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
    return db.total_changes - before


def record_minutes(core, packets):
    cutoff = timing.now() if core.mode == "live" else datetime.fromisoformat(demo.AS_OF)
    values = []
    for packet in packets:
        c = ticker(packet["code"])
        if packet.get("mode") != core.mode:
            raise ValueError("分钟数据与当前行情库不符")
        source = packet["source"]
        if not source or len(source) > 64:
            raise ValueError("分钟来源无效")
        # Recheck the packet at commit time, irrespective of its transport.
        for item in minute18._normalize([dict(r, day=r["time"]) for r in packet["rows"]], cutoff):
            t = item["time"]
            values.append(
                (
                    c,
                    t[:10],
                    t,
                    item["high"],
                    item["close"],
                    item["open"],
                    item["low"],
                    item["volume"],
                    item["amount"],
                    source,
                )
            )
    with core.db.session() as db:
        before = db.total_changes
        with db:
            db.executemany(
                """INSERT INTO minute25 VALUES(?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(code,stamp) DO UPDATE SET high=excluded.high,close=excluded.close,
                open=excluded.open,low=excluded.low,volume=excluded.volume,amount=excluded.amount,source=excluded.source
                WHERE minute25.source=excluded.source AND
                  (minute25.high,minute25.close,minute25.open,minute25.low,minute25.volume,minute25.amount)
                  IS NOT (excluded.high,excluded.close,excluded.open,excluded.low,excluded.volume,excluded.amount)""",
                values,
            )
        return db.total_changes - before


def fetch_minutes(code):
    symbol = quote_fields.symbol(ticker(code))
    url = f"{feeds.SINA_KLINE}?symbol={symbol}&scale=1&ma=no&datalen=1970"

    def collect():
        data = json.loads(feeds.get_text(url))
        if not isinstance(data, list) or len(data) > 3000:
            raise ValueError("分钟源格式异常")
        grouped = defaultdict(list)
        for r in data:
            grouped[r["day"][:10]].append(r)
        packets = []
        clock = timing.now()
        for day in sorted(grouped):
            try:
                rows = minute18._normalize(grouped[day], clock)
            except (KeyError, ValueError, TypeError):
                continue
            packets.append(dict(code=code, mode="live", source="新浪财经", rows=rows))
        if not packets:
            raise ValueError("没有可归档的分钟数据")
        return packets

    try:
        return sources17.observe(1, "分钟归档", collect, retry=True)
    except (OSError, ValueError, feeds.FeedError, TypeError, KeyError, IndexError, OverflowError):
        pass
    return [minute18.fetch(code, {}, [], "live")]


def minutes(core, x):
    c = ticker(x.get("code"))
    period = x.get("period", 5)
    if type(period) is not int or period not in metric18.PERIODS:
        raise ValueError("不支持的分钟周期")
    with core.db.reading() as db:
        dates = [
            dict(row)
            for row in db.execute(
                "SELECT day,count(*) AS n FROM minute25 WHERE code=? GROUP BY day ORDER BY day DESC",
                (c,),
            )
        ]
        if x.get("day") and (
            not isinstance(x["day"], str) or not re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", x["day"])
        ):
            raise ValueError("归档日应为 YYYY-MM-DD")
        day = x.get("day") or (dates[0]["day"] if dates else "")
        rows = [
            dict(r)
            for r in db.execute(
                """SELECT stamp AS time,open,high,low,close,volume,amount,source
            FROM minute25 WHERE code=? AND day=? ORDER BY stamp""",
                (c, day),
            )
        ]
    sources = sorted({r["source"] for r in rows})
    if (
        not rows
        and core.mode == "demo"
        and core.q.get(c, {}).get("source") == demo.SOURCE
        and day in ("", demo.AS_OF[:10])
    ):
        p = minute18.fetch(c, {}, [], "demo")
        rows = p["rows"]
        day = demo.AS_OF[:10]
        sources = [p["source"]]
        dates = [dict(day=day, n=len(rows))]
    return dict(
        code=c,
        day=day,
        dates=dates,
        sources=sources,
        count=len(rows),
        period=period,
        rows=metric18.chart(rows, period),
    )


def states(db, c):
    old = adjust17.records(db, c)
    records = []
    for item in old["events"]:
        if item["kind"] not in STATES:
            continue
        records.append(dict(day=item["date"], kind=item["kind"], source=item.get("source", "已有记录")))
        if item.get("resume"):
            records.append(dict(day=item["resume"], kind="复牌", source=item["source"]))
    records.extend(dict(r) for r in db.execute("SELECT * FROM states25 WHERE code=? ORDER BY day", (c,)))
    return sorted(records, key=lambda v: v["day"]), old


def change_state(core, x):
    code = ticker(x.get("code"))
    with core.db.writing() as db:
        key = x.get("remove")
        if key is not None:
            if (
                type(key) is not int
                or not 0 < key < 2**53
                or not db.execute("DELETE FROM states25 WHERE id=? AND code=?", (key, code)).rowcount
            ):
                raise ValueError("状态记录已不存在，请刷新")
            return dict(message="已移除手动状态")
        source = x.get("source")
        kind = x.get("kind")
        day = x.get("day")
        if (
            not isinstance(source, str)
            or not 1 <= len(source.strip()) <= 100
            or not source.isprintable()
            or kind not in STATES
        ):
            raise ValueError("请选择事件并注明来源，限 100 字")
        if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
            raise ValueError("请填写事件生效日期")
        d = date.fromisoformat(day)
        if d.year < 1990 or d > (
            timing.now().date() if core.mode == "live" else date.fromisoformat(demo.AS_OF[:10])
        ):
            raise ValueError("记录日期超出当前行情库的有效范围")
        if db.execute("SELECT 1 FROM states25 WHERE code=? AND day=?", (code, day)).fetchone():
            raise ValueError("当日已有记录，若需更正请先移除")
        db.execute(
            "INSERT INTO states25(code,day,kind,source) VALUES (?,?,?,?)",
            (code, day, kind, source.strip()),
        )
    return dict(message="已保存状态，后续补缺将参考此记录")


def bounds(core, years):
    if type(years) is not int or years not in (1, 3, 5, 10):
        raise ValueError("请选择 1、3、5 或 10 年")
    end = date.fromisoformat(demo.AS_OF[:10] if core.mode == "demo" else center17.latest(timing.now()))
    try:
        start = end.replace(year=end.year - years)
    except ValueError:
        start = end.replace(year=end.year - years, day=28)
    return start + timedelta(days=1), end


def calendar(start, end):
    return [
        d.isoformat()
        for i in range((end - start).days + 1)
        if trading.is_session(d := start + timedelta(days=i))
    ]


def coverage(core, c, days, deep=False):
    events, old = core.db.read(states, c)
    first = min((r["day"] for r in events if r["kind"] == "上市"), default="")
    if core.mode == "demo":
        first = max(first, core.db.one("SELECT min(date) FROM bars WHERE code=?", (c,))[0] or "")
    valid = set()
    blocked = set()
    state = "正常区间"
    cursor = 0
    for d in days:
        while cursor < len(events) and events[cursor]["day"] <= d:
            state = events[cursor]["kind"]
            cursor += 1
        if d >= first and state not in ("停牌", "退市"):
            valid.add(d)
        else:
            blocked.add(d)
    with core.db.reading() as db:
        actual = {
            r[0]
            for r in db.execute(
                "SELECT date FROM bars WHERE code=? AND finalized=1 AND date BETWEEN ? AND ?",
                (c, days[0], days[-1]),
            )
        }
    missing = sorted(valid - actual)
    q = core.q.get(c, {})
    if state == "正常区间":
        state = "未登记"
    if q.get("suspended") and state not in ("退市", "停牌"):
        state = "报价提示停牌"
    row = dict(
        code=c,
        name=q.get("name", c),
        expected=len(valid),
        excluded=len(blocked),
        present=len(valid & actual),
        missing=len(missing),
        first=missing[0] if missing else "",
        last=missing[-1] if missing else "",
        state=state,
        actionAt=max(old["fetched"].values(), default=""),
        latest=max(actual, default=""),
    )
    if deep:
        row.update(
            events=events[::-1],
            gaps=missing,
            bonuses=[e for e in old["events"] if e["kind"] == "分红送转"][:12],
        )
    return row, missing


def verified_history(code, missing, q, clock, token=None):
    if not missing:
        return []
    if q.get("code") != code or q.get("suspended"):
        q = {}
    wanted = set(missing)
    data = feeds.fetch_history_range(code, min(wanted), max(wanted), cancel=token, include_source=True)
    if not isinstance(data, list):
        raise ValueError("历史数据格式异常")
    usable = [b for b in data if valid_bar(b, code) and b["date"] in wanted and not b.get("adjusted")]
    clean = {r["date"]: r for r in timing.finalize_series(usable, q, clock) if r["finalized"]}
    if timing.confirmed(q, clock, today=False) and q.get("code") == code and q["time"][:10] in wanted:
        bar = tick_bar(q)
        if valid_bar(bar, code):
            clean[bar["date"]] = dict(bar, finalized=True, source=q.get("source") or "收盘报价")
    return [clean[d] for d in sorted(clean)]
