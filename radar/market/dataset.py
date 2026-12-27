"""Point-in-time universe and prices for research.

The strict path never constructs past members from an up-to-date directory. The
separate latest-vintage study deliberately rebuilds history and is labelled as such.
A missing session, an empty pool and an unusable security are three distinct states.
"""

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime

from radar.base import sessions as trading
from radar.base import timing
from radar.market import bar_inputs
from radar.market import bar_versions as bars32
from radar.market import disclosures as history30
from radar.market import security_status as facts41
from radar.market import snapshots as market50
from radar.market import universe_versions as pool32

POOLS = {"market": "沪深全市场留档", "local": "本地股票", "watch": "我的自选", "positions": "手动持仓"}
BASES = {"strict": "当时可见", "latest": "当前资料重建"}
INDEX = market50.INDEX
LIMIT = 12_000
MAX_CELLS = 360_000


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS market52(
        day TEXT NOT NULL,version INTEGER NOT NULL,seen TEXT NOT NULL,
        digest TEXT NOT NULL,names TEXT NOT NULL,frame TEXT NOT NULL,
        PRIMARY KEY(day,version)) WITHOUT ROWID""")


def capture(db, directory, frame, body):
    """Only a contemporaneous post-close directory can prove the day's universe.

    Called inside the same transaction as the displayed quote snapshot. Do not
    backdate a weekend refresh, incomplete feed or data restored from a cache.
    """
    seen = frame.get("observed", "")
    names = directory.get("names", {})
    day = seen[:10]
    if (
        frame.get("phase") != timing.CLOSED
        or not frame.get("complete")
        or not directory.get("complete")
        or day != directory.get("day")
        or not market50.MIN_LIST <= len(names) <= LIMIT
        or frame.get("listed") != len(names)
        or not body
    ):
        return False
    at = datetime.fromisoformat(seen)
    if pool32._unavailable("live", at) or at > timing.now() or not all(map(market50.stock, names)):
        return False
    listing = market50.dump(names)
    # Repeated identical closes need only one revision, even if the fetch stamp changed.
    h = hashlib.sha256(listing.encode())
    h.update(market50.dump(frame.get("quotes", {})).encode())
    h.update(market50.dump(frame.get("noTrades", {})).encode())
    digest = h.hexdigest()
    prior = db.execute(
        "SELECT version,seen,digest FROM market52 WHERE day=? ORDER BY version DESC LIMIT 1", (day,)
    ).fetchone()
    if prior and (prior[1] > seen or prior[2] == digest):
        return False
    db.execute(
        "INSERT INTO market52 VALUES(?,?,?,?,?,?)",
        (day, prior[0] + 1 if prior else 1, seen, digest, listing, body),
    )
    return True


def check(token):
    if token is not None and token.is_set():
        raise InterruptedError("已停止研究，本次未完成的结果不替换之前的结果")


def span(start, end, latest):
    for value in (start, end):
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("请选择完整的起止日期")
    if end > latest:
        raise ValueError("结束日晚于当前资料库最后可确认收盘日")
    _, days = bar_inputs.calendar(start, end)
    if days[0] != start or days[-1] != end:
        raise ValueError("开始和结束日期都应是交易日")
    return days


def previous(day, n):
    d = date.fromisoformat(day)
    for _ in range(n):
        d = trading.previous_session(d)
    return str(d)


def defaults(core):
    db = core.db.connection
    _, last = history30._clock(core.mode)
    bounds = pool32.bounds(core)
    if core.mode == "demo":
        bounds["market"] = bounds["local"]
    else:
        n, a, b = db.execute(
            "SELECT count(DISTINCT day),min(day),max(day) FROM market52 WHERE day<=?", (last,)
        ).fetchone()
        bounds["market"] = dict(days=n, first=a or "", last=b or "")
    pool = "market" if bounds["market"]["days"] else "local"
    end = bounds[pool]["last"] or last
    start = max(bounds[pool]["first"], previous(end, 4))
    return dict(
        bounds=bounds,
        pools=POOLS,
        bases=BASES,
        last=last,
        mode=core.mode,
        form=dict(pool=pool, basis="strict", start=start, end=end, cutoff="23:59", status="known"),
    )


def _latest(day, time, clock):
    return min(clock, day + " " + time + ":59.999999")


def _visible(records, at):
    return next((v for v in reversed(records) if v["available"] <= at), None)


def _archive(db, day, at):
    rec = db.execute(
        """SELECT version,seen,names,frame FROM market52
        WHERE day=? AND seen<=? ORDER BY version DESC LIMIT 1""",
        (day, at),
    ).fetchone()
    if not rec:
        return None
    v, seen, names, body = rec
    frame = json.loads(body)
    if not pool32._visible(day, seen, at) or frame["observed"] != seen:
        raise ValueError("历史行情时间不一致，请核对该日档案")
    return v, seen, json.loads(names), frame


def _close(c, day, q, version, seen, at):
    if not q or q.get("code") != c or not market50.valid(q) or q.get("adjusted") or q.get("exRight"):
        return None
    if not day + " 15:00:00" <= q.get("time", "") <= min(seen, at) or q["time"][:10] != day:
        return None
    bar = {k: q[k] for k in ("open", "high", "low", "volume", "amount", "name", "prev")}
    bar.update(date=day, close=q["price"], finalized=True)
    return dict(
        bar=bar,
        available=seen,
        seen=seen,
        source=q.get("source", "沪深收盘"),
        version=version,
        day=day,
        code=c,
        label="全市场留档",
        kind="frame",
        reason="",
    )


@dataclass(slots=True)
class Point:
    code: str
    day: str
    at: str
    name: str
    industry: str
    member: bool
    allowed: bool
    reason: str
    status: str
    security: dict
    price: dict
    info: dict
    bars: list
    opening: str = ""

    @property
    def usable(self):
        return self.member and self.allowed and not self.reason

    def evidence(self):
        def source(r):
            return {
                k: r.get(k)
                for k in ("source", "version", "seen", "available", "period", "day")
                if r.get(k)
            }

        return dict(
            code=self.code,
            day=self.day,
            asof=self.at,
            name=self.name,
            industry=self.industry,
            member=self.member,
            eligible=self.usable,
            reason=self.reason,
            status=self.status,
            contiguous=len(self.bars),
            price=source(self.price),
            close=(self.price.get("bar") or {}).get("close"),
            **{k: source(self.info.get(k, {})) for k in ("stock", "report", "value")},
        )


class Dataset:
    """One clock and one membership policy. All later reads use versioned records."""

    def __init__(self, db, mode, x, token=None, progress=lambda text: None):
        self.db, self.mode, self.token, self.progress = db, mode, token, progress
        self.clock, last = history30._clock(mode)
        self.clock = datetime.fromisoformat(self.clock).isoformat(" ", timespec="microseconds")
        self.days = span(x.get("start"), x.get("end"), last)
        self.pool, self.basis = x.get("pool", "local"), x.get("basis", "strict")
        self.method, self.cutoff = x.get("status", "known"), x.get("cutoff", "23:59")
        if (
            not isinstance(self.pool, str)
            or self.pool not in POOLS
            or not isinstance(self.basis, str)
            or self.basis not in BASES
            or self.method not in ("known", "strict")
        ):
            raise ValueError("请核对资料范围、状态和版本口径")
        if not isinstance(self.cutoff, str) or not re.fullmatch(
            r"(?:1[5-9]|2[0-3]):[0-5]\d", self.cutoff
        ):
            raise ValueError("收盘查询时间为北京时间 15:00 到 23:59")
        self.strict = self.basis == "strict"
        self.at = {
            d: _latest(d, self.cutoff, self.clock) if self.strict else self.clock for d in self.days
        }
        if x.get("forward") and self.strict:
            for d in self.days:
                pin = x.get("stamps", {}).get(d)
                if not isinstance(pin, str) or not d + " 15:00:00" <= pin <= self.at[d]:
                    raise ValueError("收盘跟踪的历史时点无效")
                self.at[d] = pin
        self.snapshots, self.frames, self.names = {}, {}, {}
        self.halts = set()
        self._pool()
        self.codes = sorted(set().union(*(r["members"] for r in self.snapshots.values())))
        self._limit(len(self.codes))
        self.missing = [d for d in self.days if d not in self.snapshots]
        self.metadata = dict(
            pool=self.pool,
            basis=self.basis,
            cutoff=self.cutoff,
            status=self.method,
            mode=mode,
            clock=self.clock,
            first=self.days[0],
            last=self.days[-1],
            codes=len(self.codes),
            days=len(self.days),
            missing=self.missing,
            scope=POOLS[self.pool],
            vintage=BASES[self.basis],
        )
        if x.get("forward"):
            self.metadata["received"]=self.at.copy()

    def _limit(self, n):
        if n > LIMIT or n * len(self.days) > MAX_CELLS:
            raise ValueError(
                f"共 {n} 只、{len(self.days)} 日，单次最多 12000 只及 36 万个股票交易日，请缩短日期"
            )

    def _pool(self):
        mode, db = self.mode, self.db
        key = "local" if self.pool == "market" and mode == "demo" else self.pool
        check(self.token)
        if key == "market":
            current = None
            if not self.strict:
                directory = market50.stored(db, "directory")
                current = directory.get("names", {})
                if not current or not directory.get("complete"):
                    raise ValueError("请先刷新沪深全市场清单，当前没有可重建的完整名单")
            for day in self.days:
                check(self.token)
                item = _archive(db, day, self.at[day])
                codes = set(current or (item[2] if item else {}))
                self._limit(len(codes))
                if item:
                    version, seen, names, frame = item
                    rows = self.frames[day] = {}
                    for c, q in frame["quotes"].items():
                        if c in codes or c == INDEX:
                            close = _close(c, day, q, version, seen, self.at[day])
                            if close:
                                rows[c] = close
                    self.halts.update((c, day) for c in frame.get("noTrades", {}))
                if item or current:
                    self.names[day] = current or names
                    self.snapshots[day] = dict(
                        members=codes,
                        codes=codes,
                        seen=self.clock if current else seen,
                        version=0 if current else version,
                    )
        elif self.strict:
            for day in self.days:
                check(self.token)
                shot = pool32.snapshots_db(
                    db, mode, key, [day], self.token, as_of=self.at[day], max_codes=LIMIT
                )
                self.snapshots.update(shot)
                if shot:
                    self._limit(len(shot[day]["members"]))
        else:
            # Current holdings and current exclusion lists belong only to a clearly labelled reconstruction.
            snapshot = pool32._current(db, key, True, True)
            snapshot.update(seen=self.clock, version=0)
            self._limit(len(snapshot["members"]))
            self.snapshots = {day: snapshot for day in self.days}

    def bar_at(self, history, c, d, at):
        rec = _visible(history.get(d, ()), at)
        q = self.frames.get(d, {}).get(c)
        if (
            rec
            and q
            and rec["bar"]
            and any(abs(rec["bar"][k] - q["bar"][k]) > 0.0001 for k in ("open", "high", "low", "close"))
        ):
            return dict(rec, bar=None, reason="日线与当时收盘快照冲突")
        return rec or q or {}

    def benchmark(self):
        hist = bars32.versions(self.db, self.mode, INDEX, self.days[-1], start=self.days[0])
        return {
            d: (self.bar_at(hist, INDEX, d, self.at[d]).get("bar") or {}).get("close") for d in self.days
        }

    def _prior_frames(self, earlier, codes):
        """Earlier quote archives can warm a one-day screen, never supply members.

        Keep only numerical bars for the requested symbols. Stream through the
        archives once rather than decoding every directory for every stock.
        """
        if self.pool != "market" or self.mode == "demo" or not codes:
            return {}
        dates = {
            v[0]
            for v in self.db.execute(
                "SELECT DISTINCT day FROM market52 WHERE day>=? AND day<?",
                (earlier[-1], self.days[0]),
            )
        }
        wanted = set(codes)
        result = {}
        for day in earlier:
            check(self.token)
            if day not in dates:
                continue
            at = self.at[self.days[0]]
            item = _archive(self.db, day, at)
            if not item:
                continue
            version, seen, _, frame = item
            for c, q in frame["quotes"].items():
                if c in wanted and c not in frame.get("noTrades", {}):
                    rec = _close(c, day, q, version, seen, at)
                    if rec:
                        result.setdefault(c, {})[day] = rec["bar"]
        return result

    def points(self, warmup=1, *, flow_window=False, selected=None, execution=False):
        """Yield per security in chronological order. Each point has only a contiguous trailing window."""
        db, days, mode = self.db, self.days, self.mode
        codes = self.codes if selected is None else sorted(set(selected).intersection(self.codes))
        start = previous(days[0], max(warmup - 1, 1))
        # Warm-up is not part of the user-selected date limit.
        earlier, session = [], date.fromisoformat(days[0])
        for _ in range(max(warmup - 1, 1)):
            session = trading.previous_session(session)
            earlier.append(str(session))
        all_days = earlier[::-1] + days
        offsets = {d: i for i, d in enumerate(all_days)}
        prior = self._prior_frames(earlier, codes) if warmup > 1 else {}
        for i, c in enumerate(codes):
            check(self.token)
            if i % 64 == 0 or i + 1 == len(codes):
                self.progress(f"按时点核对成员与资料 · {i + 1} / {len(codes)} 只")
            hist = bars32.versions(db, mode, c, days[-1], start=start)
            older = prior.pop(c, {})
            securities = facts41.records(db, mode, c, self.clock, execution=True)
            data = self._history(c, flow_window)
            for day in days:
                check(self.token)
                at = self.at[day]
                snapshot = self.snapshots.get(day, {})
                member = c in snapshot.get("members", ())
                allowed = c in snapshot.get("codes", ())
                known = facts41.active(securities, day, at)
                ok, why = facts41.restriction(known, self.method)
                rec = self.bar_at(hist, c, day, at)
                price = rec.get("bar") or {}
                info = data.get(day, {})
                name = (
                    known.get("name", {}).get("value")
                    or self.names.get(day, {}).get(c)
                    or price.get("name")
                    or c
                )
                industry = (
                    known.get("industry", {}).get("value") or info.get("value", {}).get("industry") or ""
                )
                reason = ""
                if not snapshot:
                    reason = "成员缺档"
                elif not member:
                    reason = "当日不在池"
                elif not allowed:
                    reason = "当时范围或黑名单排除"
                elif not ok:
                    reason = why
                elif (c, day) in self.halts:
                    reason = "未成交或停牌"
                elif not price:
                    reason = rec.get("reason") or "缺当时日线"
                elif price.get("volume", 0) <= 0:
                    reason = "无成交量"
                bars = []
                if price:
                    end = offsets[day] + 1
                    for d in reversed(all_days[max(0, end - warmup) : end]):
                        window_rec = self.bar_at(hist, c, d, at)
                        b = window_rec.get("bar") if window_rec else older.get(d)
                        if not b or b.get("volume", 0) <= 0 or (c, d) in self.halts:
                            break
                        if (
                            d in older
                            and window_rec
                            and any(
                                abs(b[k] - older[d][k]) > 0.0001
                                for k in ("open", "high", "low", "close")
                            )
                        ):
                            break
                        bars.append(b)
                    bars.reverse()
                opening = ""
                if execution:
                    morning = facts41.active(securities, day, min(at, day + " 09:25:00.000000"))
                    can, problem = facts41.restriction(morning, self.method)
                    if not can:
                        opening = problem
                    elif (c, day) in self.halts:
                        opening = "停牌或无成交"
                yield Point(
                    c,
                    day,
                    at,
                    name,
                    industry,
                    member,
                    allowed,
                    reason,
                    why,
                    known,
                    rec,
                    info,
                    bars,
                    opening,
                )

    def _history(self, code, window):
        clock = (self.clock, self.days[-1])
        return history30.snapshots_db(
            self.db,
            self.mode,
            [code],
            self.days,
            self.token,
            window=window,
            as_of=clock,
            cutoffs=self.at,
        ).get(code, {})


def coverage(data, params):
    needed = params.get("warmup", 1)
    if type(needed) is not int or not 1 <= needed <= 251:
        raise ValueError("连续日线要求为 1 至 251 根")
    query = params.get("code", "")
    if query and not market50.stock(query):
        raise ValueError("请输入六位沪深 A 股代码")
    daily = {}
    for day in data.days:
        shot = data.snapshots.get(day, {})
        daily[day] = dict(
            day=day,
            snapshot=shot.get("version"),
            seen=shot.get("seen", ""),
            members=len(shot.get("members", ())),
            permitted=len(shot.get("codes", ())),
            priced=0,
            ready=0,
            report=0,
            valuation=0,
            flow=0,
            industry=0,
            complete=0,
        )
    counts = Counter()
    rows = {}
    for p in data.points(needed):
        d = daily[p.day]
        reason = p.reason or ("连续日线不足" if len(p.bars) < needed else "")
        if p.member:
            d["priced"] += int(p.usable)
            d["ready"] += int(not reason)
            d["report"] += bool(p.info.get("report"))
            d["valuation"] += bool(p.info.get("value"))
            d["flow"] += bool(p.info.get("stock"))
            d["industry"] += bool(p.industry)
            d["complete"] += int(not reason and all(p.info.get(k) for k in ("report", "value", "stock")))
            if reason:
                counts[reason.split(" · ")[0]] += 1
        if query and p.code != query:
            continue
        if query or p.day == data.days[-1]:
            rows[p.code, p.day] = dict(p.evidence(), reason=reason, eligible=not reason)
    ready = [v["day"] for v in daily.values() if v["ready"]]
    return dict(
        meta=data.metadata,
        daily=list(daily.values()),
        warmup=needed,
        reasons=dict(counts),
        usable=len(ready),
        first=ready[0] if ready else "",
        last=ready[-1] if ready else "",
        rows=list(rows.values()),
        code=query,
    )
