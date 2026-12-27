"""Collect price tapes and frozen constituent lists for an offline recommendation study."""

import zlib
from datetime import date, datetime

from radar.base import historical_closures as history25
from radar.base import sessions as trading
from radar.market import bar_versions as bars32
from radar.market import corporate_actions as rights33
from radar.market import dataset as point52
from radar.market import demo
from radar.market import disclosures as history30
from radar.market import inputs as research50
from radar.market import security_status as facts41
from radar.market import snapshots as market50
from radar.market import universe_versions as pool32
from radar.research import follow_up as track50
from radar.research import price_tape as tape64
from radar.research import replay as replay64
from radar.research import selection as recommend50
from radar.research import selection_history as shortlist58

BASIS = dict(
    auto="优先当时股票池",
    market="当日全市场留档",
    local="当日本地股票池",
    rebuild="现有股票重建",
    published="当时保存的真实名单",
    demo="示例数据回放",
)
# A 5,000-stock, four-year run fits within this bound. One extra index is independent.
MAX_CELLS = 6_500_000
MAX_SESSIONS = 1200


def options(x):
    n = x.get("days", 250)
    end = x.get("end", "")
    basis = x.get("basis", "auto")
    if (
        type(n) is not int
        or not 3 <= n <= MAX_SESSIONS
        or not isinstance(end, str)
        or not isinstance(basis, str)
        or basis not in BASIS
        or basis == "demo"
    ):
        raise ValueError(f"请核对检验范围与截止日期，支持 3 至 {MAX_SESSIONS} 个交易日")
    return dict(days=n, end=end, basis=basis)


def _calendar(end, n, latest):
    try:
        d = date.fromisoformat(end)
        if str(d) != end or end > latest or not trading.is_session(d):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError(f"截止日须为已收盘的交易日，最晚 {latest}") from None
    result = []
    for _ in range(n + 20):
        if not trading.verified(d) and d.year not in history25.YEARS:
            raise ValueError(f"{d.year} 年交易日历有待核验，请先补充日历或缩短检验范围")
        result.append(str(d))
        d = trading.previous_session(d)
    return result[::-1]


def published(db, day, following):
    """Use the last edition actually saved before the next open, including its exact peers."""
    try:
        return _edition(db, day, following)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, RecursionError, zlib.error):
        return None, "当时逐股筛选记录不完整"


def _edition(db, day, following):
    rev, r, why = track50._as_published(db, day, following)
    if not r:
        return None, why
    if r.get("demo") or r.get("method") != recommend50.VERSION:
        return None, "非本版规则或示例名单"
    constituents = None
    picks = {}
    for kind in replay64.TERMS:
        part = r["groups"][kind]
        entry = db.execute(
            "SELECT digest,body FROM shortlist58 WHERE day=? AND revision=? AND kind=?", (day, rev, kind)
        ).fetchone()
        if not entry or entry[0] != part.get("audit", {}).get("digest"):
            return None, "缺同版合格股票记录"
        rows = shortlist58._decode(*entry)
        members = sorted(x[0] for x in rows if x[2] not in ("outside", "unpriced"))
        leaders = [p["code"] for p in part["picks"]]
        if (
            len(members) != r["coverage"]["eligible"]
            or len(set(members)) != len(members)
            or not all(map(market50.stock, members))
            or (constituents is not None and members != constituents)
            or leaders != [x[0] for x in rows if x[2] == "picked"]
            or len(leaders) > recommend50.CAP
        ):
            return None, "名单与逐股记录不一致"
        constituents = members
        picks[kind] = leaders
    return replay64.Signal(constituents, picks, 0, {}, rev), ""


def _add(book, code):
    if code not in book.stocks and (len(book.stocks) + 1) * len(book.days) > MAX_CELLS:
        raise ValueError("检验范围过大，请缩短日期。支持 5000 只股票同时检验 1200 日")
    return book.add(code)


def _members(book, codes):
    # Reuse the code strings between sessions, also when the directory changes daily.
    return tuple(_add(book, c).code for c in codes)


def _scopes(db, book, clock, token):
    days = book.days
    if book.basis == "published":
        for i in range(book.start, len(days) - 1):
            tape64.check(token)
            item, why = published(db, days[i], days[i + 1])
            if item:
                item.eligible = list(_members(book, item.eligible))
                book.publications[i] = item
            else:
                book.issues[why] += 1
        return
    if book.basis == "auto":
        # Do not splice changed membership policies between days of one study.
        def available(table):
            return db.execute(
                f"SELECT 1 FROM {table} WHERE day BETWEEN ? AND ? AND seen<=? LIMIT 1",
                (days[book.start], days[-3], clock),
            ).fetchone()

        book.basis = "market" if available("market52") else "local" if available("pool32") else "rebuild"
    if book.basis == "rebuild":
        current = pool32._current(db, "local", book.cfg["growth"], book.cfg["tech"])
        book.blocked = current["blocked"]
        _members(book, sorted(current["members"]))
        return
    # Local snapshots also carry the board switches and blacklist at the time.
    # Read in small batches. A missing historical scope stays missing.
    for pos in range(book.start, len(days), 20):
        shots = pool32.snapshots_db(
            db, "live", "local", days[pos : pos + 20], token, as_of=clock, max_codes=point52.LIMIT
        )
        for i in range(pos, min(pos + 20, len(days))):
            if snap := shots.get(days[i]):
                codes = _members(book, sorted(snap["members"])) if book.basis == "local" else ()
                book.scopes[i] = codes, dict(growth=snap["growth"], tech=snap["tech"]), snap["blocked"]


def _frames(db, book, clock, token):
    for i, day in enumerate(book.days):
        tape64.check(token)
        cutoff = min(clock, day + " 23:59:59.999999")
        archive = point52._archive(db, day, cutoff)
        if book.basis == "market" and i >= book.start:
            _, cfg, blocked = book.scopes.pop(i, (None, dict(growth=False, tech=False), set()))
            if archive:
                book.scopes[i] = _members(book, sorted(archive[2])), cfg, blocked
        if not archive:
            continue
        version, seen, names, frame = archive
        # Avoid retaining the several kilobytes per stock in each complete snapshot.
        for j, (c, q) in enumerate(frame.get("quotes", {}).items()):
            if not j % 128:
                tape64.check(token)
            if c != tape64.INDEX and (
                c not in names or (book.basis != "market" and c not in book.stocks)
            ):
                continue
            line = _add(book, c)
            special = bool(q.get("exRight"))
            # Preserve the raw ex-date price for settlement only. A verified
            # rights schedule is still required, and it can never be a signal.
            raw = dict(q, exRight=False) if special else q
            item = point52._close(c, day, raw, version, seen, cutoff)
            if item:
                line.put(i, dict(item["bar"], exRight=special))
            elif special:
                line.special[i] = 1
        for c, q in frame.get("noTrades", {}).items():
            if (
                c in book.stocks
                and q.get("time", "")[:10] == day
                and q.get("suspended") is True
                and not book.stocks[c].state[i]
            ):
                book.stocks[c].halt(i)


def _bars(db, line, book, offset, clock):
    history = bars32.versions(db, "live", line.code, book.days[-1], start=book.days[0])
    for day, versions in history.items():
        if day not in offset:
            continue
        i = offset[day]
        if line.state[i]:
            continue
        row = point52._visible(versions, min(clock, day + " 23:59:59.999999"))
        if row is None and book.basis in ("rebuild", "published"):
            # A downloaded history may first appear years later. Use its first
            # recorded print only, never a later edit or a withdrawn observation.
            initial = versions[0]
            latest = point52._visible(versions, clock)
            if initial["bar"] and latest and latest["bar"]:
                row = initial
                book.issues["事后补录日线"] += 1
        if not row or not row["bar"]:
            continue
        bar = row["bar"]
        if line.special[i]:
            bar = dict(bar, exRight=True)
        line.put(i, bar)


def _status(db, line, book, clock):
    facts = facts41.records(db, "live", line.code, clock, execution=True)
    if not facts:
        return
    for i, day in enumerate(book.days):
        at = min(clock, day + " 23:59:59.999999")
        known = facts41.active(facts, day, at)
        if not line.names[i] and "name" in known:
            line.names[i] = known["name"]["value"]
        if known.get("trade", {}).get("value") == "停牌":
            if line.state[i] == tape64.PRICE:
                line.state[i] = tape64.INVALID
                book.issues["停牌与行情冲突"] += 1
            else:
                line.halt(i)
        elif facts41.restriction(known, "known")[0] is False:
            line.state[i] = tape64.INVALID


def _prices(db, book, clock, token, post):
    offset = {d: i for i, d in enumerate(book.days)}
    actions, skipped = rights33.schedule(
        db, "live", book.stocks, book.days[0], book.days[-1], clock, "known"
    )
    uncertain = {}
    for a in skipped:
        if not a["void"] and a["ex"] not in actions.get(a["code"], {}) and a["ex"] in offset:
            uncertain.setdefault(a["code"], set()).add(offset[a["ex"]])
    _bars(db, book.benchmark, book, offset, clock)
    for j, (code, line) in enumerate(book.stocks.items()):
        tape64.check(token)
        if not j % 50:
            post(f"读取确认日线 · {j + 1} / {len(book.stocks)} 只")
        _bars(db, line, book, offset, clock)
        _status(db, line, book, clock)
        events = {offset[d]: a for d, a in actions.get(code, {}).items() if d in offset}
        line.prepare(events, uncertain.get(code, ()))


def _demo(book, token):
    book.basis = "demo"
    offset = {d: i for i, d in enumerate(book.days)}
    for q in demo.quotes():
        tape64.check(token)
        code = q["code"]
        if not market50.stock(code) and code != tape64.INDEX:
            continue
        line = book.add(code)
        for b in demo.history(code):
            if b["date"] in offset:
                line.put(offset[b["date"]], b, q["name"])
        if code != tape64.INDEX:
            line.prepare()


def load(path, mode, cfg, x, token, post):
    tape64.check(token)
    params = options(x)
    now, latest = history30._clock(mode)
    clock = datetime.fromisoformat(now).isoformat(" ", timespec="microseconds")
    book = tape64.Book(_calendar(params["end"] or latest, params["days"], latest))
    book.start = 20
    book.basis = params["basis"]
    book.cfg = dict(growth=bool(cfg["growth"]), tech=bool(cfg["tech"]))
    if mode == "demo":
        if book.basis == "published":
            raise ValueError("示例库没有真实名单，请在联网库查看本机实际积累")
        _demo(book, token)
        return book
    post("核对历史成员与当时可见的收盘记录")
    # Read each archive or ticker independently under the same upper time
    # bound. Never hold a database transaction during the matching phase.
    try:
        with research50.read(path) as db:
            _scopes(db, book, clock, token)
            _frames(db, book, clock, token)
            _prices(db, book, clock, token, post)
        tape64.check(token)
        return book
    except BaseException:
        book.release()
        raise
