"""Forward-only first publications. Never backdate a pick from a present-day rerun."""

import hashlib
import json
import math
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from statistics import fmean

from . import bars32, cockpit35, demo, journal15, rights33, rights42, timing, trading
from . import execution16 as market
from . import sql41 as sqlite3

ORIGINS = {"daily": "关注行情收盘", "sweep": "全市场首轮", "multi": "多策略首轮"}
HORIZONS = (1, 3, 5, 10, 20)
INDEX = "sh000300"
JOB = "measure36"
OPERATIONS = {"forward36", JOB, "stop36"}
JOBS = {JOB}


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS forward36(
        day TEXT,origin TEXT,stamp TEXT,payload TEXT,digest TEXT,PRIMARY KEY(day,origin))""")


def _payload(day, picks, quotes, params, *, legacy=False):
    sample = [
        r
        for r in quotes.values()
        if r.get("time", "")[:10] == day
        and r.get("time", "")[11:] >= "15:00:00"
        and not r.get("suspended")
        and r.get("volume", 0) > 0
    ]
    brief = cockpit35.market(sample)
    members = defaultdict(list)
    for q in sample:
        if q.get("sector") and len(q["code"]) == 6:
            members[q["sector"]].append(q["code"])
    locked = []
    for s in picks:
        code = s["code"]
        q = quotes.get(code, {})
        sector = q.get("sector", "")
        peers = sorted(c for c in members[sector] if c != code)
        locked.append(
            dict(
                code=code,
                name=s.get("name") or q.get("name", code),
                sector=sector,
                peers=peers[:40],
                peerCount=len(peers),
                score=s["score"],
                style=s["style"],
                strategy=s["strategy"],
                signal=s,
                source=q.get("source", ""),
                price=s.get("price", q.get("price")),
                time=q.get("time") or s.get("time", ""),
            )
        )
    return dict(
        rows=locked,
        params=params,
        regime=brief["state"] if not legacy else "未归档",
        breadth=brief["ratio"],
        count=brief["total"],
        costs=market.validate_costs(),
        budget=20000,
    )


def freeze(db, day, origin, picks, quotes, params, mode, clock):
    """Called inside the first publication transaction on live data only."""
    if (
        mode != "live"
        or origin not in ORIGINS
        or str(clock.date()) != day
        or clock.hour < 15
        or not trading.is_session(clock.date())
        or not quotes
    ):
        return False
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='forward36'").fetchone():
        return False
    if db.execute("SELECT 1 FROM forward36 WHERE day=? AND origin=?", (day, origin)).fetchone():
        return False
    valid = {
        c: q
        for c, q in quotes.items()
        if q.get("source") not in ("本地 CSV", "模拟") and timing.confirmed(q, clock)
    }
    if not valid or any(p["code"] not in valid for p in picks):
        return False
    payload = _payload(day, picks, valid, params)
    raw = json.dumps(payload, sort_keys=True, allow_nan=False, ensure_ascii=False, separators=(",", ":"))
    stamp = clock.isoformat(" ", timespec="microseconds")
    digest = hashlib.sha256((day + origin + stamp + raw).encode()).hexdigest()
    return bool(
        db.execute(
            "INSERT OR IGNORE INTO forward36 VALUES(?,?,?,?,?)", (day, origin, stamp, raw, digest)
        ).rowcount
    )


def _example(day, picks):
    quotes = {q["code"]: q for q in demo.quotes()}
    for c, q in quotes.items():
        history = demo.history(c)
        ix = next((i for i, b in enumerate(history) if b["date"] == day), None)
        if ix:
            b = history[ix]
            quotes[c] = dict(
                q,
                price=b["close"],
                prev=history[ix - 1]["close"],
                volume=b["volume"],
                time=day + " 15:00:00",
            )
    return _payload(day, picks, quotes, dict(illustrative=True, minScore=75))


def _load(db, mode, origin, group, limit, until):
    if mode == "live" and group == "forward":
        for day, stamp, raw, digest in db.execute(
            "SELECT day,stamp,payload,digest FROM forward36 WHERE origin=? AND day<=? ORDER BY day DESC LIMIT ?",
            (origin, until, limit),
        ):
            if digest != hashlib.sha256((day + origin + stamp + raw).encode()).hexdigest():
                raise ValueError(day + " 推荐锁定摘要不一致，请核对备份")
            yield dict(day=day, stamp=stamp, digest=digest, **json.loads(raw))
        return
    if origin == "daily":
        days = db.execute(
            "SELECT DISTINCT date FROM records WHERE date<=? ORDER BY date DESC LIMIT ?", (until, limit)
        )
        for (day,) in days:
            picks = [
                dict(json.loads(s), name=name, price=price, code=code)
                for code, name, price, s in db.execute(
                    "SELECT code,name,price,signal FROM records WHERE date=? ORDER BY rowid", (day,)
                )
            ]
            payload = (
                _example(day, picks)
                if mode == "demo"
                else _payload(day, picks, {}, dict(legacy=True), legacy=True)
            )
            yield dict(day=day, stamp="", digest="", **payload)
    elif origin == "sweep":
        for day, raw in db.execute(
            "SELECT day,result FROM reports WHERE day<=? ORDER BY day DESC LIMIT ?", (until, limit)
        ):
            r = json.loads(raw)
            yield dict(
                day=day,
                stamp="",
                digest="",
                **_payload(day, r["picks"], {}, dict(minScore=r.get("minScore")), legacy=True),
            )
    elif origin == "multi":
        for key, day, raw, size in db.execute(
            "SELECT id,day,metadata,block_size FROM journal15_days WHERE day<=? ORDER BY day DESC LIMIT ?",
            (until, limit),
        ):
            seq = [
                r[0]
                for r in db.execute(
                    "SELECT seq FROM journal15_signals WHERE day_id=? AND picked=1 ORDER BY seq", (key,)
                )
            ]
            items = journal15._evidence(db, key, size, seq)
            meta = json.loads(raw)
            yield dict(
                day=day,
                stamp="",
                digest="",
                **_payload(
                    day,
                    items,
                    {},
                    dict(weights=meta.get("weights"), minScore=meta.get("minScore")),
                    legacy=True,
                ),
            )


def sessions(day):
    d = date.fromisoformat(day)
    result = [day]
    for _ in range(20):
        d = trading.next_session(d)
        result.append(str(d))
    return result


def _pct(a, b):
    return round((a / b - 1) * 100, 5) if b else None


def _relative(r, b):
    return round(r - b, 5) if r is not None and b is not None else None


def _compare(series, days, h):
    first, last = series.get(days[1]), series.get(days[h])
    if not first or not last or first.get("volume", 0) <= 0 or last.get("volume", 0) <= 0:
        return None
    return _pct(last["close"], first["open"])


def outcomes(pick, cohort, bars, days, asof, actions=None, *, schedules=None, uncertain=None):
    """Buy at next open only. Mark D1 and value later exits at the chosen day's closing auction."""
    actions = actions or {}
    schedules = schedules or {}
    uncertain = uncertain or {}
    code = pick["code"]
    costs = cohort["costs"]
    series = bars(code)
    labels = {str(h): dict(day=days[h], state="未到期", net=None) for h in HORIZONS}
    row = dict(entry=None, reason="", buyDate=days[1], horizons=labels)
    if days[1] > asof:
        return row
    before = series.get(days[0])
    # Use the originally locked signal close to validate subsequent revisions.
    if before and pick["price"] and round(before["close"] * 100) != round(pick["price"] * 100):
        row["reason"] = "推荐日价格已发生修订，需核对版本"
        for r in labels.values():
            r["state"] = "日线待核"
        return row
    if days[1] in uncertain.get(code, ()):
        row["reason"] = "开盘前未取得有效权益方案"
        for r in labels.values():
            r["state"] = "权益待核"
        return row
    try:
        entryRef = (
            rights33.reference(before["close"], actions[days[1]])
            if before and days[1] in actions
            else None
        )
    except (ValueError, ArithmeticError, KeyError):
        row["reason"] = "开盘除权参考价无效，请核对方案"
        for r in labels.values():
            r["state"] = "权益待核"
        return row
    entry = market.match(
        code,
        "buy",
        days[1],
        series.get(days[1]),
        before,
        costs=costs,
        budget=cohort["budget"],
        name=pick["name"],
        reference=entryRef,
    )
    if not entry["ok"]:
        unknown = any(t in entry["reason"] for t in ("缺失", "无效", "不符", "未确认", "异常", "复权"))
        row.update(reason=entry["reason"], entry=None if unknown else False)
        for item in labels.values():
            item["state"] = "日线待核" if unknown else "未买入"
        return row
    row.update(entry=True, buy=entry)
    paid = -entry["cashFlow"]
    qty = entry["qty"]
    benefit = 0.0
    frozen = ""
    peak = trough = None
    for i, day in enumerate(days[1:], 1):
        if day > asof:
            break
        b = series.get(day)
        previous = series.get(days[i - 1])
        ref = None
        if i > 1 and (
            day in uncertain.get(code, ())
            or (b and previous and not rights42.comparable(code, b, previous, actions.get(day)))
        ):
            for h in HORIZONS:
                if h >= i and days[h] <= asof:
                    labels[str(h)].update(state="权益待核", reason=day + " 缺少可比权益或价格越界")
            break
        if i > 1 and day in actions and previous:
            a = actions[day]
            ref = rights33.reference(previous["close"], a)
            benefit += round(qty * a["cash"] / 10, 2)
            extra = int(qty * rights33.ratio(a))
            qty += extra
            if extra:
                frozen = max(frozen, a["listed"])
        reason = ""
        try:
            market._check_bar(code, b, day, "观察日")
            if "prev" in b and round(b["prev"] * 100) not in {
                round(previous["close"] * 100),
                round((ref or previous["close"]) * 100),
            }:
                raise ValueError("昨收不符")
        except (ValueError, KeyError, TypeError) as err:
            reason = str(err)
        if reason:
            for h in HORIZONS:
                if h >= i and days[h] <= asof:
                    labels[str(h)].update(state="缺口", reason=day + " " + reason)
            break
        high = _pct(qty * b["high"] + benefit, paid)
        low = _pct(qty * b["low"] + benefit, paid)
        peak = max(peak, high) if peak is not None else high
        trough = min(trough, low) if trough is not None else low
        if i not in HORIZONS:
            continue
        r = labels[str(i)]
        r.update(
            peak=peak,
            trough=trough,
            mark=_pct(qty * b["close"] + benefit, paid),
            benefit=benefit,
            qty=qty,
        )
        if i == 1:
            r.update(net=r["mark"], state="T+1 估值", fees=entry["fees"])
        else:
            if frozen > day:
                r.update(state="送转冻结", reason="尚有股份未解冻")
                continue
            fill = market.match(
                code,
                "sell",
                day,
                dict(b, open=b["close"]),
                previous,
                costs=costs,
                qty=qty,
                available=qty,
                name=pick["name"],
                reference=ref,
            )
            if not fill["ok"]:
                r.update(state="退出受限", reason=fill["reason"].replace("开盘", "收盘"))
                continue
            r.update(
                state="模拟卖出",
                net=_pct(fill["cashFlow"] + benefit, paid),
                exitPrice=fill["price"],
                fees=round(entry["fees"] + fill["fees"], 2),
            )
        idx = _compare(bars(INDEX), days, i)
        peers = [
            v
            for c in pick["peers"]
            if (
                v := rights42.peer_return(
                    c, bars(c), days, i, schedules.get(c, {}), uncertain.get(c, ())
                )
            )
            is not None
        ]
        sector = round(fmean(peers), 5) if peers else None
        r.update(
            index=idx,
            sector=sector,
            peerN=len(peers),
            peerSkipped=len(pick["peers"]) - len(peers),
            alpha=_relative(r["net"], idx),
            sectorAlpha=_relative(r["net"], sector),
        )
    return row


def wilson(wins, n):
    if not n:
        return [None, None]
    z = 1.959963984540054
    p = wins / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / den
    return [round(max(0, mid - half) * 100, 2), round(min(1, mid + half) * 100, 2)]


def summary(rows, h):
    has = [r for r in rows if r["entry"] is not None]
    success = sum(bool(r["entry"]) for r in has)
    observations = [r["horizons"][str(h)] for r in rows]
    valid = [r for r in observations if r["net"] is not None]
    wins = sum(r["net"] > 0 for r in valid)

    def mean(k):
        nums = [r[k] for r in valid if r.get(k) is not None]
        return round(fmean(nums), 4) if nums else None

    return dict(
        total=len(rows),
        known=len(has),
        filled=success,
        available=round(100 * success / len(has), 2) if has else None,
        mature=len(valid),
        wins=wins,
        winPct=round(100 * wins / len(valid), 2) if valid else None,
        interval=wilson(wins, len(valid)),
        pending=sum(r["state"] == "未到期" for r in observations),
        calendarPending=sum(r["state"] == "日历待核" for r in observations),
        net=mean("net"),
        peak=mean("peak"),
        trough=mean("trough"),
        alpha=mean("alpha"),
        alphaN=sum(r.get("alpha") is not None for r in valid),
        sectorAlpha=mean("sectorAlpha"),
        sectorN=sum(r.get("sectorAlpha") is not None for r in valid),
    )


def group(rows, h):
    categories = {"strategy": "策略", "bucket": "评分区间", "regime": "入选日行情", "style": "风格"}
    groups = []
    for field, title in categories.items():
        labels = sorted({r[field] for r in rows})
        for label in labels:
            items = [r for r in rows if r[field] == label]
            good = [r for r in items if r["horizons"][str(h)]["net"] is not None]
            latest = summary(good[:20], h)["net"]
            before = summary(good[20:40], h)["net"]
            state = (
                "少于 40 条"
                if len(good) < 40
                else "近期转弱"
                if latest < 0 and before > 0 and before - latest >= 2
                else "未触发"
            )
            groups.append(
                dict(
                    field=field,
                    title=title,
                    name=label,
                    recent=latest,
                    prior=before,
                    state=state,
                    **summary(items, h),
                )
            )
    return groups


def options(x, mode):
    origin = x.get("origin", "daily")
    track = "demo" if mode == "demo" else x.get("track", "forward")
    if origin not in ORIGINS or track not in (("demo",) if mode == "demo" else ("forward", "archive")):
        raise ValueError("请选择有效的推荐来源")
    if str(x.get("h", 5)) not in set(map(str, HORIZONS)):
        raise ValueError("观察周期无效")
    day = x.get("until") or ("2025-12-17" if mode == "demo" else str(timing.now().date()))
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError("观察截止日无效")
    return dict(h=int(x.get("h", 5)), origin=origin, track=track, until=day, mode=mode)


def compute(path, p, cancel=None):
    t = timing.now()
    cutoff = (
        "2025-12-17"
        if p["mode"] == "demo"
        else str(
            t.date()
            if t.hour >= 15 and trading.is_session(t.date())
            else trading.previous_session(t.date())
        )
    )
    asof = min(cutoff, p["until"])
    known = min(t, datetime.fromisoformat(p["until"] + " 23:59:59.999999"))
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        cohorts = list(_load(db, p["mode"], p["origin"], p["track"], 60, asof))
        first = min((c["day"] for c in cohorts), default=asof)

        @lru_cache(maxsize=600)
        def bars(code):
            versions = bars32.versions(db, p["mode"], code, asof, start=first)
            # Lock the picks, evaluate outcomes using the best observed version to date.
            latest = bars32.as_of(versions, known)
            return {day: r["bar"] for day, r in latest.items() if r.get("bar")}

        schedules, skipped = rights33.schedule(
            db,
            p["mode"],
            {symbol for c in cohorts for s in c["rows"] for symbol in (s["code"], *s["peers"])},
            first,
            asof,
            str(known),
            "known",
        )
        uncertain = defaultdict(set)
        for event in skipped:
            if not event["void"] and event["ex"] not in schedules.get(event["code"], {}):
                uncertain[event["code"]].add(event["ex"])
        rows = []
        snapshots = {}
        for cohort in cohorts:
            if cancel and cancel.is_set():
                raise InterruptedError
            day = cohort["day"]
            dates = sessions(day)
            snapshots[day] = {k: v for k, v in cohort.items() if k != "rows"}
            snapshots[day]["countPicks"] = len(cohort["rows"])
            for pick in cohort["rows"]:
                code = pick["code"]
                bucket = (
                    "90–100"
                    if pick["score"] >= 90
                    else "80–89"
                    if pick["score"] >= 80
                    else "70–79"
                    if pick["score"] >= 70
                    else "低于 70"
                )
                result = outcomes(
                    pick,
                    cohort,
                    bars,
                    dates,
                    asof,
                    schedules.get(code),
                    schedules=schedules,
                    uncertain=uncertain,
                )
                if p["track"] == "forward":
                    for h in HORIZONS:
                        if not trading.verified(date.fromisoformat(dates[h])):
                            result["horizons"][str(h)] = dict(
                                day=dates[h], net=None, state="日历待核", reason="日期仅供推算"
                            )
                    if not trading.verified(date.fromisoformat(dates[1])):
                        result.pop("buy", None)
                        result.update(entry=None, reason="核验交易日历后再判断次日开盘")
                rows.append(dict(**pick, **result, day=day, bucket=bucket, regime=cohort["regime"]))
        totals = {str(h): summary(rows, h) for h in HORIZONS}
        return dict(
            **p,
            asof=asof,
            rows=rows,
            totals=totals,
            groups=group(rows, p["h"]),
            snapshots=snapshots,
            observed=str(t)[:19],
        )


def info(c):
    row = c.db.connection.execute(
        "SELECT day,origin,stamp FROM forward36 ORDER BY stamp DESC LIMIT 1"
    ).fetchone()
    return dict(
        origins=ORIGINS,
        demo=c.mode == "demo",
        latest=dict(row) if row else None,
        params=options({}, c.mode),
    )


class Desk:
    def __init__(self, b):
        self.b = b

    def request(self, op, x):
        b = self.b
        if op == "forward36":
            return dict(**info(b.core), busy=JOB in b.jobs)
        if op == "stop36":
            if JOB in b.jobs:
                b.jobs[JOB].set()
            return dict(stopping=True)
        params = options(x, b.core.mode)
        path = b.core.home / f"{b.core.mode}.sqlite3"
        b.hub.run(JOB, lambda token, post: compute(path, params, token))
        return dict(busy=True)

    def receive(self, name, event, arg, token):
        if name != JOB or token is not self.b.jobs.get(name) or event == "progress":
            return
        del self.b.jobs[name]
        self.b.send(
            jobs=list(self.b.jobs),
            result36=dict(cancelled=True)
            if token.is_set()
            else dict(fault=arg)
            if event == "error"
            else arg,
        )
