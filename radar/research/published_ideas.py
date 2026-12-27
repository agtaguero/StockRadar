"""Next-session prices and practice links for an immutable published edition."""

from datetime import date

from radar.base import price_rules, timing
from radar.base import sessions as trading
from radar.market import close_series as observations50
from radar.market import demo
from radar.market import inputs as research50
from radar.market import snapshots as market50
from radar.portfolio.practice_origin import _contested, _publication, edition
from radar.research import company_profile as dossier50


def _exercise(start, cutoff):
    # Return the length of the closed prefix only. This says nothing about the availability of bars.
    day = date.fromisoformat(start)
    days = 0
    while str(day) <= cutoff and days < 120 and trading.automatic(day):
        days += 1
        day = trading.next_session(day)
    return days


def _quote(desk, p, t, day):
    code = p["code"]
    q = desk.quote(code)
    row = dict(code=code, selected=p["price"])
    if not isinstance(q.get("time", ""), str):
        return dict(row, issue="报价时间无效")
    tick = dossier50.ticker(desk.b.core, code, q, t)
    desk.with_activity(tick, t)
    info = tick["quote"]
    if tick.get("noTrade"):
        no = tick["noTrade"]
        return dict(row, issue="无成交", time=no["time"], source=no["source"])
    if q.get("priceConflict") or info.get("quality") == "报价冲突":
        return dict(row, issue="同秒报价冲突")
    if not info.get("time") or info["time"][:10] != day:
        return dict(row, issue="等候当日报价")
    if len(info["time"]) != 19 or not market50.current(q, t):
        return dict(row, issue="报价过期或无效")
    proof = dict(time=q["time"], source=q["source"])
    if tick["priceFlags"]:
        return dict(row, **proof, issue=tick["priceFlags"][0])
    prev = price_rules.price_fen(p["price"])
    if price_rules.price_fen(q["prev"]) != prev:
        return dict(row, **proof, issue="昨收与入选价不符")
    actual = price_rules.price_fen(q["price"])
    rate = 20 if code.startswith(("30", "68")) else 10
    if not actual or not price_rules.valid_range(q, actual, *price_rules.bounds(prev, rate)):
        return dict(row, **proof, issue="超出量价范围")
    return dict(
        row,
        **proof,
        price=q["price"],
        change=round((actual - prev) * 100 / prev, 4),
        quality=info["quality"],
        amount=q["amount"],
        vwap=info.get("vwap"),
        gap=info.get("vwapGapPct"),
    )


def reminder(desk, ref, code, t):
    """Offer the exact displayed level only for the last closing edition and matching quote."""
    created, picks = edition(desk.db, ref)
    pick = next((p for p in picks if p["code"] == code), None)
    if not pick:
        raise ValueError("请选择本版名单中的股票")
    kind, day = ref["kind"], ref["day"]
    if kind == "long":
        return dict(issue="长线依据是财务和估值，请自行填写观察价。")
    latest = desk.db.execute(
        "SELECT day,revision FROM closes50 ORDER BY day DESC,revision DESC LIMIT 1"
    ).fetchone()
    stale = dict(issue="这份名单已不是最近收盘的最新版本，请自行填写观察价。")
    invalid = dict(issue="入选价与当前资料无法核对，请自行填写观察价。")
    if not latest or tuple(latest) != (day, ref["revision"]):
        return stale
    q = desk.quote(code)
    tick = q.get("time")
    if not isinstance(tick, str) or len(tick) != 19 or not market50.valid(q):
        return invalid
    if not desk.simulated:
        first, issue = _publication(day, created)
        if issue or created > market50.stamp(t) or day > str(t.date()):
            return invalid
        if str(t.date()) > first or str(t.date()) == first and timing.phase(t) == timing.CLOSED:
            return stale
        if str(t.date()) == first and timing.phase(t) != timing.PREVIOUS:
            if _quote(desk, pick, t, first).get("issue"):
                return invalid
        elif tick[:10] != day or not timing.confirmed(q, t, today=False):
            return invalid
    if (
        _contested(desk.db, [pick], day, day)
        or q.get("adjusted")
        or q.get("priceConflict")
        or (tick[:10] == day and price_rules.price_fen(q["price"]) != price_rules.price_fen(pick["price"]))
    ):
        return invalid
    level = pick.get("threshold")
    if not research50.number(level) or not 0.01 <= level <= 1e6:
        return invalid
    return dict(
        label="当日高低价中点" if kind == "short" else "当日 20 日均线",
        day=day,
        value=f"{level:.2f}",
    )


def page(desk, ref, t):
    """Read five prices at most. Neither quote packets nor relative changes enter the archive."""
    created, picks = edition(desk.db, ref)
    first, issue = _publication(ref["day"], created)
    base = dict(first=first, issue=issue, days=0, rows=[], watch=False, codes=[p["code"] for p in picks])
    if issue:
        return base
    if issue := _contested(desk.db, picks, ref["day"], ref["day"]):
        return dict(base, issue=issue)
    if desk.simulated:
        return dict(base, days=_exercise(first, demo.AS_OF[:10]))
    if created > market50.stamp(t):
        return dict(base, issue="版本生成时间晚于当前时钟")
    phase = timing.phase(t)
    today = str(t.date())
    cutoff = today if phase == timing.CLOSED else str(trading.previous_session(t.date()))
    base["days"] = _exercise(first, cutoff)
    if today < first or today == first and phase == timing.PREVIOUS:
        return dict(base, waiting=True)
    # At the next open the archived return takes over. Do not mix another session into this row.
    if first != today and (phase != timing.PREVIOUS or cutoff != first):
        return base
    bad = set(observations50.disputed(desk.db, first)) if first <= cutoff else set()
    rows = [
        dict(code=p["code"], selected=p["price"], issue="次日收盘记录冲突")
        if p["code"] in bad
        else _quote(desk, p, t, first)
        for p in picks
    ]
    valid = [r["change"] for r in rows if "change" in r]
    return dict(
        base,
        rows=rows,
        phase=phase,
        watch=today == first and phase == timing.LIVE,
        count=len(valid),
        average=round(sum(valid) / len(picks), 4) if len(valid) == len(picks) else None,
    )
