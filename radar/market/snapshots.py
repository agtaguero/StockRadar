"""Dated A-share snapshots. Listing pages establish membership, never trade prices."""

import json
import math
import time
import unicodedata
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import lru_cache

from radar.base import name_initials, price_rules, symbols, timing
from radar.base import sessions as trading
from radar.market import feed_policy, listings, volume_units
from radar.market import quotes as feeds

INDEX = "sh000300"
BENCHMARKS = (INDEX, "sh000001", "sz399001", "sz399006")
MIN_LIST = 5000
MAX_LIST = 12000
RECHECK = 960
BACKUP_LIST = "新浪全 A 清单"
MISSING_INDUSTRIES = "备用清单不含行业分类，稍后可点「更新全市场」重新核对。"
LIVE_FIELDS = (
    "code",
    "name",
    "price",
    "prev",
    "open",
    "high",
    "low",
    "volume",
    "amount",
    "roundedAmount",
    "time",
    "source",
    "suspended",
    "adjusted",
    "exRight",
    "peHint",
    "pbHint",
    "turnoverPct",
    "floatCapYi",
    "capYi",
    "limitUp",
    "limitDown",
)


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS market50(
          kind TEXT PRIMARY KEY, observed TEXT NOT NULL, body TEXT NOT NULL)""")


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def stamp(t):
    return t.isoformat(" ", timespec="seconds")


def asof(t):
    d = t.date()
    return str(d if t.hour >= 15 and trading.is_session(d) else trading.previous_session(d))


def stored(db, kind):
    row = db.execute("SELECT body FROM market50 WHERE kind=?", (kind,)).fetchone()
    if row:
        return json.loads(row[0])
    return {}


def write_payload(db, kind, observed, body):
    """Write a pre-encoded snapshot inside the caller's transaction."""
    db.execute("INSERT OR REPLACE INTO market50 VALUES(?,?,?)", (kind, observed, body))


def save(db, kind, value):
    with db:
        write_payload(db, kind, stamp(timing.now()), dump(value))


def check(cancel):
    if cancel.is_set():
        raise InterruptedError("本次更新已取消")


def pct(q):
    return round((q["price"] / q["prev"] - 1) * 100, 3)


def classify(code):
    return (
        "科创板"
        if code.startswith("68")
        else "创业板"
        if code.startswith("30")
        else "沪市主板"
        if code.startswith("60")
        else "深市主板"
    )


def stock(code):
    return isinstance(code, str) and bool(symbols.STOCK.fullmatch(code))


def valid(q):
    if not isinstance(q, dict) or not (stock(q.get("code")) or q.get("code") in BENCHMARKS):
        return False
    if not isinstance(q.get("name"), str) or not 0 < len(q["name"].strip()) <= 32:
        return False
    if not all(
        price_rules.positive(q.get(k))
        for k in ("open", "high", "low", "price", "prev", "volume", "amount")
    ):
        return False
    return q["low"] <= min(q["price"], q["open"]) <= max(q["price"], q["open"]) <= q[
        "high"
    ] and not q.get("suspended")


def current(q, t):
    if not valid(q) or q.get("source") not in feed_policy.NAMES or q.get("adjusted"):
        return False
    try:
        tick = datetime.fromisoformat(q["time"])
        return (
            tick.tzinfo is None
            and tick <= t
            and timing.quality(q, t, "live") not in (timing.STALE, timing.UNDATED)
        )
    except (TypeError, KeyError, ValueError):
        return False


def _reusable(directory, today, cutoff):
    return (
        directory.get("day") in (today, cutoff)
        and directory.get("complete") is True
        and isinstance(directory.get("names"), dict)
        and len(directory["names"]) >= MIN_LIST
    )


def _restore_profiles(previous, t, token, progress):
    """Recheck a cached backup roster on an explicit refresh. Never join unrelated lists."""
    check(token)
    today = str(t.date())
    for_close = timing.phase(t) == timing.PREVIOUS
    day = asof(t) if for_close else today
    progress("重新核对交易所名录与行业分类")
    try:
        official = listings.public(today, token, for_close=for_close)
    except listings.Unavailable:
        official = None
    check(token)
    if phase_key(t) != phase_key(timing.now()):
        raise ValueError("清单核对跨越开盘或换日，请重新获取")
    if (
        official
        and official.get("day") == day
        and official.get("complete") is True
        and official.get("source") == listings.SOURCE
        and isinstance(official.get("profiles"), dict)
        and isinstance(official.get("names"), dict)
        and official["names"].keys() == official["profiles"].keys() == previous["names"].keys()
    ):
        progress(f"已核实名录及行业 · {len(official['names']):,} 只")
        return official
    progress("行业名录暂未通过核对，继续获取报价")
    return dict(previous, warning=MISSING_INDUSTRIES)


def for_quotes(previous, local, token, progress, *, retry_profiles=False):
    """Only price browsing at rest may reuse the preceding trading day's listing."""
    t = timing.now()
    close = timing.phase(t) == timing.PREVIOUS
    today = str(t.date())
    if (
        retry_profiles
        and previous.get("source") == BACKUP_LIST
        and _reusable(previous, today, asof(t) if close else today)
    ):
        directory = _restore_profiles(previous, t, token, progress)
    elif close:
        directory = discover(previous, local, token, progress, for_close=True)
    else:
        return discover(previous, local, token, progress)
    if not close:
        return directory
    if phase_key(t) != phase_key(timing.now()):
        raise ValueError("清单核对跨越开盘或换日，请重新获取")
    # A directory acquired for the new trading day may include IPOs without a prior close.
    cutoff = asof(t)
    profiles = directory.get("profiles", {})
    new = {c for c, p in profiles.items() if p.get("listed", "") > cutoff}
    if new:
        names = {c: n for c, n in directory["names"].items() if c not in new}
        directory = dict(
            directory,
            profiles={c: p for c, p in profiles.items() if c not in new},
            names=names,
            day=cutoff,
            warning="已排除上次收盘后上市的股票，盘中会重新核对当天清单",
            complete=bool(directory.get("complete") and len(names) >= MIN_LIST),
        )
    if directory.get("day") == cutoff:
        return dict(directory, closeOnly=cutoff)
    return directory


def discover(previous, local, token, progress, *, force=False, for_close=False):
    """Last known directory is retained when paging fails or stops suspiciously early."""
    check(token)
    now = timing.now()
    today = str(now.date())
    if for_close and timing.phase(now) != timing.PREVIOUS:
        raise ValueError("已进入新的行情时段，请重新获取")
    previous_day = asof(now) if for_close else today
    if not force and _reusable(previous, today, previous_day):
        if for_close and previous.get("day") != today:
            return dict(previous, warning="沿用上次收盘清单，盘中会重新核对当天清单")
        return previous
    progress("正在核对上交所与深交所上市名录")
    try:
        result = (
            listings.public(today, token, for_close=True) if for_close else listings.public(today, token)
        )
        check(token)
        if len(result["names"]) >= MIN_LIST:
            progress(f"已核实沪深名录 · {len(result['names']):,} 只")
            return result
    except listings.Unavailable:
        check(token)
    progress("交易所名录暂不完整，正在核对新浪全 A 清单")
    names = {}
    failure = ""
    try:
        for chunk in feeds.iter_market(listing_only=True):
            check(token)
            for item in chunk:
                c = item.get("code")
                if symbols.mainland_share(c) and item.get("name"):
                    names[c] = item["name"]
            progress(f"更新沪深清单 · {len(names):,} 只")
            if len(names) > MAX_LIST:
                raise ValueError("沪深清单长度异常")
        if len(names) < MIN_LIST:
            failure = f"仅取得 {len(names):,} 个代码"
    except (feeds.FeedError, ValueError):
        failure = "清单请求未完成"
    check(token)
    if str(timing.now().date()) != today:
        raise ValueError("跨日取得的名录无法核实，请重新更新全市场")
    if not failure:
        return dict(
            names=names, day=today, complete=True, source=BACKUP_LIST, warning=MISSING_INDUSTRIES
        )
    if previous.get("complete") and len(previous.get("names", {})) >= MIN_LIST:
        return dict(previous, warning=f"{failure}，沿用 {previous['day']} 的清单")
    # A subset can still serve a price browser and a labelled local close report.
    names.update({c: q["name"] for c, q in local.items() if stock(c) and q.get("name")})
    if not names:
        raise ValueError(f"{failure}，暂无本地股票。请检查网络后重试。")
    return dict(
        names=names,
        day=today,
        complete=False,
        source="部分清单与本地股票",
        warning=failure + "，覆盖不完整",
    )


def no_trade(record, code, t):
    """Confirm a session-specific zero-activity observation without manufacturing a quote."""
    if (
        not isinstance(record, dict)
        or record.get("code") != code
        or record.get("source") not in feed_policy.NAMES
        or not stock(code)
    ):
        return None
    try:
        tick = datetime.fromisoformat(record["time"])
        if (
            tick.tzinfo is not None
            or stamp(tick) != record["time"]
            or tick > t
            or not trading.is_session(tick.date())
        ):
            return None
        phase = timing.phase(t)
        if phase in (timing.CLOSED, timing.PREVIOUS):
            ok = tick.hour >= 15 and str(tick.date()) == asof(t)
        elif phase == timing.NOON:
            ok = timing.fresh(record, t.replace(hour=11, minute=30, second=59, microsecond=0))
        else:
            ok = timing.fresh(record, t)
        if ok:
            return {key: record[key] for key in ("code", "time", "source")}
    except (TypeError, KeyError, ValueError):
        pass
    return None


class _Batch(list):
    """Non-price evidence travels outside the list consumed by quote validation."""

    def __init__(self):
        super().__init__()
        self.empty_prints = {}
        self.disputed = set()


def _quotes(batch, cancel):
    result = _Batch()
    result.span = len(batch)
    wide = len(batch) > feeds.PAGE_SIZE
    try:
        check(cancel)
        result.extend(
            feeds.fetch_quotes(
                batch, no_trades=result.empty_prints, conflicts=result.disputed, wide=wide, cancel=cancel
            )
        )
    except feeds.FeedError:
        pass
    # Raw response coverage measures possible truncation, not eligibility or freshness.
    result.short = (
        wide and len({q["code"] for q in result} | result.empty_prints.keys()) < len(batch) * 0.95
    )
    return result


def _pages(codes, cancel, spacing):
    # Bound both request starts and outstanding calls. No worker writes to the live connection.
    pending = deque()
    # Start with a short page to display the indices and first codes early. The second pass
    # is always small. After a wide response falls short keep all remaining pages small.
    width = feeds.WIDE_PAGE if len(codes) >= MIN_LIST else feeds.PAGE_SIZE
    last = 0
    offset = 0
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="sr-quotes") as pool:
        while offset < len(codes) or pending:
            if len(pending) >= 2 or offset == len(codes):
                check(cancel)
                result = pending.popleft().result()
                check(cancel)
                if result.short:
                    width = feeds.PAGE_SIZE
                yield result
                continue
            check(cancel)
            delay = last + spacing - time.monotonic()
            if delay > 0 and cancel.wait(delay):
                raise InterruptedError("行情请求已停止")
            check(cancel)
            size = width if offset else feeds.PAGE_SIZE
            batch = codes[offset : offset + size]
            pending.append(pool.submit(_quotes, batch, cancel))
            offset += len(batch)
            last = time.monotonic()


def _capture(got, disputed, allowed, rows, clock):
    """Drop duplicate conflicting prints. Only a later timestamp can resolve a conflict."""
    accepted = 0
    for code, at in getattr(rows, "disputed", ()):
        if code in allowed and at <= stamp(clock):
            disputed[code] = max(at, disputed.get(code, ""))
            if got.get(code, {}).get("time", "") <= at:
                got.pop(code, None)
    for row in rows:
        if not current(row, clock) or row["code"] not in allowed:
            continue
        code, tick = row["code"], row["time"]
        old = got.get(code)
        if tick <= disputed.get(code, "") or old and old["time"] > tick:
            continue
        if old and old["time"] == tick and old["price"] != row["price"]:
            disputed[code] = tick
            del got[code]
            continue
        got[code] = {k: row[k] for k in LIVE_FIELDS if k in row}
        accepted += 1
    return accepted


def phase_key(t):
    key = timing.phase(t)
    return t.date(), key, key == timing.LIVE and t.hour >= 12


def _fresh(got, clock):
    return {c: q for c, q in got.items() if current(q, clock)}


def fetch(directory, token, progress=lambda msg: None, preview=None, *, spacing=0.55):
    """Check the clock on receipt and at completion. Only revisit a bounded set of gaps once."""
    names = directory["names"]
    codes = [*BENCHMARKS, *sorted(names)]
    allowed = set(codes)
    start = timing.now()
    phase = phase_key(start)
    if directory.get("closeOnly") and (
        phase[1] != timing.PREVIOUS or directory["closeOnly"] != asof(start)
    ):
        raise ValueError("上次收盘清单已过期，请重新获取当日清单")
    got, disputed, empty_prints = {}, {}, {}

    def capture(page, scope, clock):
        count = _capture(got, disputed, scope, page, clock)
        for code, r in getattr(page, "empty_prints", {}).items():
            if code in scope and no_trade(r, code, clock):
                if r["time"] > empty_prints.get(code, {}).get("time", ""):
                    empty_prints[code] = r
        if preview:
            # Send only the changed page, including withdrawals for conflicting prints.
            touched = {
                q["code"]: got.get(q["code"])
                for q in page
                if isinstance(q, dict) and stock(q.get("code")) and q["code"] in scope
            }
            for code, _ in getattr(page, "disputed", ()):
                if code in scope:
                    touched[code] = got.get(code)
            if touched:
                preview(phase, touched)
        return count

    empty = batches = processed = 0
    reduced = False
    for page in _pages(codes, token, spacing):
        check(token)
        clock = timing.now()
        if phase_key(clock) != phase:
            raise ValueError("全市场报价跨越交易时段，请在新时段重新获取")
        batches += 1
        seen = capture(page, allowed, clock)
        processed += getattr(page, "span", len(page))
        reduced = reduced or getattr(page, "short", False)
        empty = 0 if seen else empty + 1
        progress(f"核对报价 · {min(processed, len(codes)):,} / {len(codes):,} · 有效 {len(got):,}")
        if empty >= 5:
            break
    check(token)
    checkpoint = timing.now()
    got = _fresh(got, checkpoint)
    first = set(got).intersection(names)
    holes = [c for c in codes if c not in got]
    # Avoid chasing a broad outage, parked securities after close or running down a slow live set.
    retry = []
    if (
        len(first) >= len(names) * 0.80
        and empty < 5
        and phase == phase_key(checkpoint)
        and (
            (phase[1] == timing.LIVE and (checkpoint - start).total_seconds() < 100)
            or (phase[1] != timing.LIVE and (len(holes) >= 60 or reduced))
        )
    ):
        retry = holes[:RECHECK]
    if retry:
        if spacing and token.wait(spacing):
            raise InterruptedError("行情请求已停止")
        retry_codes = set(retry)
        for i, page in enumerate(_pages(retry, token, spacing), 1):
            check(token)
            clock = timing.now()
            if phase_key(clock) != phase:
                break
            batches += 1
            capture(page, retry_codes, clock)
            progress(f"补查缺失报价 · {min(i * feeds.PAGE_SIZE, len(retry)):,} / {len(retry):,}")
    check(token)
    end = timing.now()
    if phase_key(end) != phase:
        raise ValueError("全市场报价跨越交易时段，请在新时段重新获取")
    got = _fresh(got, end)
    final = set(got).intersection(names)
    if not final:
        raise ValueError("未取得符合当前交易时段的报价，已保留上次快照。可检查行情源后重试。")
    return dict(
        started=stamp(start),
        observed=stamp(end),
        quotes=got,
        noTrades={
            c: r
            for c, r in empty_prints.items()
            if c not in got and c not in disputed and no_trade(r, c, end)
        },
        listed=len(names),
        date=directory["day"],
        complete=directory.get("complete", False),
        source=directory["source"],
        warning=directory.get("warning", ""),
        batches=batches,
        checkup=dict(
            initial=len(first),
            checked=len(set(retry).intersection(names)),
            recovered=len(final - first),
            expired=len(first - final),
            conflicts=len(set(disputed).intersection(names) - final),
            **({"smallBatches": True} if reduced else {}),
        ),
        phase=phase[1],
    )


def compact(frame):
    qs = frame.get("quotes", {})
    return {
        **{k: v for k, v in frame.items() if k not in ("quotes", "noTrades")},
        "zeroVolume": len(frame.get("noTrades", {})),
        "count": sum(stock(c) for c in qs),
        "providers": dict(Counter(q["source"] for c, q in qs.items() if stock(c))),
    }


def overview(frame):
    """Off-thread breadth of the last snapshot. Retain only a few public rows for home."""
    if not frame:
        return {}
    out = compact(frame)
    data = frame.get("quotes", {})
    stocks = [q for c, q in data.items() if stock(c) and valid(q)]
    if not stocks:
        return dict(out, count=0)

    def item(q):
        return {k: q[k] for k in ("code", "name", "price", "prev", "amount", "time", "source")}

    return dict(
        out,
        first=min(q["time"] for q in stocks),
        last=max(q["time"] for q in stocks),
        up=sum(q["price"] > q["prev"] for q in stocks),
        down=sum(q["price"] < q["prev"] for q in stocks),
        count=len(stocks),
        indices=[item(data[c]) for c in (*BENCHMARKS[1:], INDEX) if valid(data.get(c))],
        liquid=[item(q) for q in sorted(stocks, key=lambda q: (-q["amount"], q["code"]))[:5]],
    )


def headline(summary, t):
    if not summary.get("count"):
        return summary
    # Re-check both bounds after sleep, on startup and when crossing a trading session.
    limits = [timing.quality(dict(time=summary[key], volume=1), t, "live") for key in ("first", "last")]
    return dict(summary, quality=limits[0] if limits[0] == limits[1] else timing.STALE)


def normal(v):
    return unicodedata.normalize("NFKC", str(v or "")).strip().upper()


@lru_cache(maxsize=12000)
def initials(name):
    return name_initials.letters(name).upper()


def index(directory, quotes):
    names = dict(directory.get("names", {}))
    names.update({c: q["name"] for c, q in quotes.items() if stock(c)})
    profiles = directory.get("profiles", {})
    return {c: entry(n, quotes.get(c), profile=profiles.get(c)) for c, n in names.items()}


def entry(name, q, initial=None, *, profile=None):
    # Price dictionaries are immutable snapshots. A replaced row invalidates only that symbol.
    change = pct(q) if valid(q) else None
    label = normal(name)
    if profile:
        alias = normal(profile.get("name")).replace(" ", "")
        label = "\n".join((label, alias, normal(profile.get("full"))))
    # Unit checks depend only on this snapshot. Run them in the indexing worker, not on every keystroke.
    wrong_unit = change is not None and volume_units.unit_conflict(q)
    # Directory workers build complete indexes. An explicit empty local hint defers
    # pronunciation until a search can actually use it.
    if initial is None:
        initial = initials(name).replace(" ", "")
    return (name, label, initial, q, change, wrong_unit)


def page(indexed, x, t, *, latest, demo=False):
    """Order and filter a single snapshot. Overlay the freshest available tick only after slicing."""
    term = normal(x.get("term"))
    by = x.get("by", "amount")
    side = x.get("side", "all")
    order = x.get("order", "asc" if by == "code" else "desc")
    if (
        len(term) > 48
        or by
        not in (
            "amount",
            "pct",
            "fall",
            "code",
            "turnoverPct",
            "capYi",
            "price",
            "open",
            "high",
            "low",
            "volume",
            "peHint",
            "pbHint",
        )
        or order not in ("asc", "desc")
        or side not in ("all", "up", "down", "unknown")
    ):
        raise ValueError("请检查行情筛选条件")
    # Sort existing code strings. Thousands of short-lived row tuples on each keypress
    # could trigger a full cyclic collection on the UI thread after loading a large directory.
    ranks = {}
    digits = term.isascii() and term.isdecimal()
    han = bool(term) and all("\u4e00" <= c <= "\u9fff" for c in term)
    for code, (name, label, initial, q, change, wrong_unit) in indexed.items():
        if term and term not in code and term not in label:
            if not initial:
                # Pinyin emits letters, never digits or new Han characters. Preserve
                # the old match for e.g. '12' in a mixed name containing '1 2'.
                if digits:
                    initial = name.replace(" ", "")
                elif han and term not in name.replace(" ", ""):
                    continue
                else:
                    initial = initials(name).replace(" ", "")
            if term not in initial:
                continue
        has = change is not None
        if (
            side == "unknown"
            and has
            or side == "up"
            and (not has or change <= 0)
            or side == "down"
            and (not has or change >= 0)
        ):
            continue
        if by == "code":
            ranks[code] = 0
            continue
        v = None
        if has and not q.get("priceConflict") and not (by == "volume" and not demo and wrong_unit):
            v = change if by == "pct" else -change if by == "fall" else q.get(by)
        ranks[code] = (
            (v if order == "asc" else -v) if type(v) in (int, float) and math.isfinite(v) else math.inf
        )
    rows = sorted(ranks, reverse=by == "code" and order == "desc")
    if by != "code":
        rows.sort(key=ranks.__getitem__)  # Stable ties by code, missing values always last.
    requested = x.get("page", 1)
    if type(requested) is not int or requested < 1:
        raise ValueError("页码无效")
    pages = max(1, (len(rows) + 29) // 30)
    at = min(pages, requested)
    out = []
    for c in rows[30 * (at - 1) : 30 * at]:
        q = latest(c)
        if not valid(q):
            q = {}
        original = indexed[c][3] or {}
        units = not demo and q and (indexed[c][5] if q is original else volume_units.unit_conflict(q))
        out.append(
            dict(
                {k: q[k] for k in LIVE_FIELDS if k in q},
                **({"volumeConflict": True} if units else {}),
                code=c,
                name=q.get("name") or indexed[c][0],
                rankedAt=original.get("time", ""),
                preview=q.get("preview") is True,
                change=pct(q) if q else None,
                board=classify(c),
                quality="报价冲突"
                if q.get("priceConflict")
                else timing.quality(q, t, "demo" if demo else "live")
                if q
                else "无报价",
            )
        )
    return dict(total=len(rows), page=at, pages=pages, rows=out)
