"""Same-session screening factors and timestamped Shanghai/Shenzhen opening auctions."""

import csv
import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from itertools import groupby
from math import floor, fsum

from radar.base import sessions as trading
from radar.base.symbols import STOCK as _STOCK
from radar.base.timing import STALE, UNDATED
from radar.market import breadth as mood
from radar.market import sector_rotation as sectors

_CST = timezone(timedelta(hours=8))
_BENCHMARK = "sh000300"
_MIN_MOOD = 20
_PROVIDERS = ("腾讯证券", "新浪财经")
_CSV = "竞价 CSV"
_COLUMNS = ("code", "date", "time", "price", "volume")


def _clock(t=None):
    value = t or datetime.now(_CST)
    return value.astimezone(_CST).replace(tzinfo=None) if value.tzinfo else value


def _tick(value):
    if not isinstance(value, str) or len(value) != 19:
        return None
    try:
        tick = datetime.fromisoformat(value)
    except ValueError:
        return None
    return tick if tick.isoformat(" ") == value and trading.is_session(tick.date()) else None


def _positive(value):
    return type(value) in (float, int) and 0 < value <= 1e16


def _trade(price, volume):
    return (
        _positive(price)
        and 0.01 <= price <= 1e9
        and abs(round(price * 100) - price * 100) < 1e-6
        and _positive(volume)
        and volume <= 1e14
        and int(volume) == volume
    )


def auction_window(t):
    """Whether a live opening match may still be observed, in Beijing time."""
    t = _clock(t)
    return time(9, 25) <= t.time() < time(9, 30) and trading.is_session(t.date())


def setup(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS auctions15 (
            code TEXT NOT NULL, date TEXT NOT NULL, time TEXT NOT NULL,
            price REAL NOT NULL CHECK(price > 0), volume INTEGER NOT NULL CHECK(volume > 0),
            source TEXT NOT NULL, PRIMARY KEY (date, code))"""
    )
    db.execute("CREATE INDEX IF NOT EXISTS auctions15_history ON auctions15(code, date)")


def _record(code, stamp, price, volume, source, cutoff):
    tick = _tick(stamp)
    if (
        not isinstance(code, str)
        or not _STOCK.fullmatch(code)
        or not tick
        or not auction_window(tick)
        or tick > cutoff
        or not _trade(price, volume)
        or source not in (*_PROVIDERS, _CSV)
    ):
        return None
    return code, stamp[:10], stamp, price, int(volume), source


def _save(db, records):
    if not records:
        return 0
    setup(db)
    # A fresh snapshot may advance a provider timestamp. Never overwrite an explicit import.
    with db:
        return db.executemany(
            """INSERT INTO auctions15(code,date,time,price,volume,source) VALUES(?,?,?,?,?,?)
               ON CONFLICT(date,code) DO UPDATE SET time=excluded.time, price=excluded.price,
               volume=excluded.volume, source=excluded.source
               WHERE (excluded.source = '竞价 CSV' OR
                      (auctions15.source <> '竞价 CSV' AND excluded.time > auctions15.time))
                 AND (excluded.time, excluded.price, excluded.volume, excluded.source) <>
                     (auctions15.time, auctions15.price, auctions15.volume, auctions15.source)""",
            records,
        ).rowcount


def capture_auctions(db, quotes, t):
    """Save only actual, single-price provider trades before continuous trading starts."""
    t = _clock(t)
    if not auction_window(t):
        return 0
    rows = {}
    for q in quotes:
        if (
            not isinstance(q, dict)
            or q.get("suspended")
            or q.get("source") not in _PROVIDERS
            or q.get("quality") in (STALE, UNDATED)
        ):
            continue
        row = _record(q.get("code"), q.get("time"), q.get("price"), q.get("volume"), q["source"], t)
        if not row or row[1] != t.date().isoformat():
            continue
        if not _positive(q.get("amount")) or any(q.get(k) != row[3] for k in ("open", "high", "low")):
            continue
        if row[0] not in rows or row[2] > rows[row[0]][2]:
            rows[row[0]] = row
    return _save(db, rows.values())


def import_auctions(db, path, t=None):
    """Parse an entire UTF-8 auction CSV before committing any changes."""
    cutoff = _clock(t)
    rows = {}
    try:
        with open(path, encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if sorted(reader.fieldnames or []) != sorted(_COLUMNS):
                raise ValueError("竞价 CSV 表头应为 code,date,time,price,volume")
            for r in reader:
                if len(rows) >= 100_000:
                    raise ValueError("竞价 CSV 单次最多 10 万行")
                try:
                    code, day, clock, price, volume = (r[k].strip() for k in _COLUMNS)
                    if (
                        None in r
                        or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2}0*)?", price)
                        or not re.fullmatch(r"[0-9]+", volume)
                        or (code, day) in rows
                    ):
                        raise ValueError()
                    row = _record(code, day + " " + clock, float(price), int(volume), _CSV, cutoff)
                    if not row:
                        raise ValueError()
                    rows[code, day] = row
                except (ValueError, AttributeError, OverflowError) as exc:
                    raise ValueError(
                        f"竞价 CSV 第 {reader.line_num} 行有误，请核对代码、交易日、"
                        "09:25:00 至 09:29:59 成交时间、成交价、股数及重复记录"
                    ) from exc
    except (UnicodeError, csv.Error) as exc:
        raise ValueError("请使用格式正确的 UTF-8 竞价 CSV") from exc
    if not rows:
        raise ValueError("竞价 CSV 缺少成交记录")
    return _save(db, rows.values())


def _read(db, field, value):
    # Read-only analysis of databases from 1.4 must also work before the first capture.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='auctions15'").fetchone():
        return {}
    cutoff = _clock()
    result = {}
    query = f"SELECT code,date,time,price,volume,source FROM auctions15 WHERE {field}=?"
    for code, day, stamp, price, volume, source in db.execute(query, (value,)):
        if _record(code, stamp, price, volume, source, cutoff) and day == stamp[:10]:
            result[code if field == "date" else day] = dict(
                date=day, time=stamp, price=price, volume=volume, source=source
            )
    return result


def load_auctions(db, day):
    """Return one day's provider/CSV evidence keyed by symbol."""
    return _read(db, "date", day)


def auction_history(db, code):
    """Return one symbol's recorded matches keyed by trading day."""
    return _read(db, "code", code)


def auction_for(q, entry, *, allow_summary=False):
    """Validate a supplied opening match against the quote, without reconstructing missing trades."""
    if not isinstance(q, dict) or not isinstance(entry, dict):
        return None
    tick = _tick(q.get("time"))
    price, volume = entry.get("price"), entry.get("volume")
    if (
        not isinstance(q.get("code"), str)
        or not _STOCK.fullmatch(q["code"])
        or not tick
        or tick > _clock()
        or tick.time() < time(9, 25)
        or q.get("suspended")
        or q.get("quality") in (STALE, UNDATED)
        or entry.get("date") != tick.date().isoformat()
        or entry.get("code", q.get("code")) != q.get("code")
        or ("source" in entry and entry["source"] not in (*_PROVIDERS, _CSV))
        or not _trade(price, volume)
        or not _positive(q.get("open"))
        or price != q.get("open")
        or not _positive(q.get("volume"))
        or volume > q["volume"]
    ):
        return None
    # Only the in-memory contexts API accepts a prevalidated compact record. Storage and replay
    # always require the provider or CSV timestamp.
    if "time" not in entry:
        if not allow_summary or entry.keys() != {"date", "price", "volume"}:
            return None
    else:
        stamp = entry["time"]
        if isinstance(stamp, str) and len(stamp) == 8:
            stamp = entry["date"] + " " + stamp
        match = _tick(stamp)
        if not match or not auction_window(match) or match.date() != tick.date() or match > tick:
            return None
    return entry.copy()


def _closed(bar):
    return (
        bar.get("finalized", True) is True
        and not bar.get("suspended")
        and _positive(bar.get("close"))
        and _positive(bar.get("volume"))
    )


def benchmark20(benchmark, bars):
    """CSI 300 change in percent from the close exactly 20 sessions before the quote."""
    if not isinstance(benchmark, dict) or benchmark.get("code") != _BENCHMARK:
        return None
    tick = _tick(benchmark.get("time"))
    if (
        not tick
        or tick > _clock()
        or tick.time() < time(9, 30)
        or benchmark.get("suspended")
        or benchmark.get("quality") in (STALE, UNDATED)
        or not _positive(benchmark.get("price"))
        or not _positive(benchmark.get("volume"))
    ):
        return None
    expected = set()
    day = tick.date()
    for _ in range(20):
        day = trading.previous_session(day)
        expected.add(day.isoformat())
    closes = {}
    for bar in bars or ():
        stamp = bar.get("date") if isinstance(bar, dict) else None
        if not isinstance(stamp, str) or stamp not in expected:
            continue
        if stamp in closes or bar.get("code", _BENCHMARK) != _BENCHMARK or not _closed(bar):
            return None
        closes[stamp] = bar["close"]
    if len(closes) != 20 or closes[day.isoformat()] < 0.0001:
        return None
    return round(100 * (benchmark["price"] / closes[day.isoformat()] - 1), 8)


def _standings(changes):
    """Competition ranks (1,1,3) and midrank percentiles. A singleton has no peers."""
    size = len(changes)
    result = {}
    if size < 2:
        return result
    order = sorted(changes, key=changes.get, reverse=True)
    rank = 1
    for _, group in groupby(order, key=changes.get):
        tied = list(group)
        midrank = rank + (len(tied) - 1) / 2
        score = floor(100 * (size - midrank) / (size - 1) + 0.5)
        for key in tied:
            result[key] = rank, score
        rank += len(tied)
    return result


def _snapshot(quotes, history):
    # Use the existing market-breadth sample rules, including cent prices and deduplication.
    cutoff = _clock().isoformat(" ", timespec="seconds")
    day, sample = mood.daily_sample(
        q
        for q in quotes
        if isinstance(q, dict)
        and isinstance(q.get("time"), str)
        and q["time"] <= cutoff
        and q["time"][11:] >= "09:30:00"
    )
    if not day:
        return "", {}, {}
    previous = trading.previous_session(date.fromisoformat(day)).isoformat()
    stocks, csv_bars = {}, {}
    for q in sample:
        code = q["code"]
        if q.get("source") == "本地 CSV":
            # Daily CSV prev comes from the preceding file row, possibly months earlier.
            bars = history(code)
            yesterday = [b for b in bars if isinstance(b, dict) and b.get("date") == previous]
            if len(yesterday) != 1 or not _closed(yesterday[0]) or yesterday[0]["close"] != q["prev"]:
                continue
            csv_bars[code] = bars
        stocks[code] = q
    return day, stocks, csv_bars


def contexts(quotes, history, *, benchmark=None, auctions=None, market=None):
    """Compute evidence once per already freshness-checked cross section. Never infer missing matches."""

    def bars(code):
        return (history(code) or ()) if history else ()

    day, stocks, csv_bars = _snapshot(quotes, bars)
    if not stocks:
        return {}
    if not market or market.get("day") != day:
        market = None
    pulse = mood.summarize(list(stocks.values()), lambda c: csv_bars[c] if c in csv_bars else bars(c))
    mood_score = pulse["score"] if pulse["count"] >= _MIN_MOOD else None

    # Same equal-weight snapshot as sectors.summarize; no rotation or theme histories are needed.
    labels, groups = {}, defaultdict(dict)
    for row in pulse["rows"]:
        code = row["code"]
        label, _ = sectors.classify(code, row["name"], stocks[code].get("sector"), market)
        labels[code] = (
            label if label and label not in ("-", "--", "—", "未知", "未分类", "未归类") else ""
        )
        if labels[code]:
            groups[label][code] = round(row["change"], 8)
    averages = {
        name: round(fsum(changes.values()) / len(changes), 6)
        for name, changes in groups.items()
        if len(changes) >= 2
    }
    industries = _standings(averages)
    members = {name: _standings(groups[name]) for name in averages}

    index_change = None
    if (
        isinstance(benchmark, dict)
        and benchmark.get("code") == _BENCHMARK
        and isinstance(benchmark.get("time"), str)
        and benchmark["time"][:10] == day
    ):
        index_change = benchmark20(benchmark, bars(_BENCHMARK))
    result = {}
    for code, q in stocks.items():
        sector = labels[code]
        industry_rank, score = industries.get(sector, (0, None))
        rank, _ = members.get(sector, {}).get(code, (0, None))
        # Closing updates may carry different publication times. Do not join a later intraday price.
        relative = index_change
        if relative is not None:
            if q["time"][11:] >= "15:00:00":
                if benchmark["time"][11:] < "15:00:00":
                    relative = None
            else:
                lag = datetime.fromisoformat(q["time"]) - datetime.fromisoformat(benchmark["time"])
                if not 0 <= lag.total_seconds() <= 120:
                    relative = None
        result[code] = dict(
            sector=sector,
            sectorCount=len(groups.get(sector, ())),
            sectorRank=rank,
            sectorChange=averages.get(sector),
            sectorScore=score,
            industryCount=len(averages),
            industryRank=industry_rank,
            moodScore=mood_score,
            moodCount=pulse["count"],
            benchmark20=relative,
            auction=auction_for(q, (auctions or {}).get(code), allow_summary=True),
        )
    return result
