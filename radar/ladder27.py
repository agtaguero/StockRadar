"""逐股顺序判板，再按交易日汇总。金额使用元，涨跌和比率使用百分数。"""

from collections import defaultdict
from datetime import date, datetime
from math import fsum

from radar.base import price_rules
from radar.base import sessions as trading
from radar.market import minute_archive as archive25
from radar.market import minute_bars as metric18
from radar.market import sector_rotation as sectors
from radar.market.bar_inputs import paper_bar


def mean(xs):
    return round(fsum(xs) / len(xs), 4) if xs else None


def ratio(n, d):
    return round(n * 100 / d, 2) if d else None


def _label(value):
    return value.strip() if isinstance(value, str) and len(value) <= 32 and value.isprintable() else ""


def blocked_days(db, code, dates):
    """仅在事件生效后使用登记信息，分红当天也不跨日计算。"""
    events, actions = archive25.states(db, code)
    omitted = {
        r["date"] for r in actions["events"] if r["kind"] == "分红送转" and r["date"] <= dates[-1]
    }
    suspended = False
    index = 0
    for day in dates:
        while index < len(events) and events[index]["day"] <= day:
            event = events[index]
            suspended = event["kind"] in ("停牌", "退市")
            if event["kind"] == "上市":
                first = date.fromisoformat(event["day"])
                if not trading.is_session(first):
                    first = trading.next_session(first)
                for _ in range(5):
                    omitted.add(first.isoformat())
                    first = trading.next_session(first)
            index += 1
        if suspended:
            omitted.add(day)
    return omitted


def collect(db, code, dates, quote, output, omitted):
    """未确认、断档和昨收冲突都打断窗口。首板必须能排除昨日涨停。"""
    bars = {}
    for raw in db.execute(
        "SELECT code,date,close,data FROM bars WHERE code=? AND finalized=1 AND date BETWEEN ? AND ?",
        (code, dates[0], dates[-1]),
    ):
        bar = paper_bar(raw)
        if bar and not bar.get("exRight") and raw["date"] not in omitted:
            bars[raw["date"]] = bar
    rate = 20 if code.startswith(("30", "68")) else 10
    window = []
    prior = None
    for day in dates:
        b = bars.get(day)
        local = quote if quote.get("time", "")[:10] <= day else {}
        name = _label(b.get("name") if b else None) or _label(local.get("name"))
        if (
            not b
            or (name and price_rules.name_warning(name))
            or (
                local.get("time", "")[:10] == day
                and (
                    local.get("suspended") or (local.get("name") and price_rules.name_warning(str(local["name"])))
                )
            )
        ):
            window.clear()
            prior = None
            continue
        close = price_rules.price_fen(b["close"])
        if window:
            prev = window[-1]
            upper, lower = price_rules.bounds(prev, rate)
            if (
                lower <= 0
                or not price_rules.valid_range(b, close, upper, lower)
                or ("prev" in b and price_rules.price_fen(b["prev"]) != prev)
                or (
                    local.get("time", "")[:10] == day
                    and "prev" in local
                    and price_rules.price_fen(local["prev"]) != prev
                )
            ):
                window.clear()
                prior = None
        window.append(close)
        if len(window) < 2:
            continue
        limit = close == upper
        streak = (prior[0] if prior else 0) + 1 if limit else 0
        floor = limit and (prior is None or prior[1])
        prior = streak, floor
        if day not in output:
            continue
        trend = None
        if len(window) >= 20:
            total = sum(window[-20:])
            trend = 50 * (close * 20 > total) + 50 * (sum(window[-5:]) * 4 > total)
        industry, _ = sectors.classify(
            code, name, _label(b.get("sector")) or _label(local.get("sector"))
        )
        output[day][code] = dict(
            code=code,
            name=name or code,
            sector=industry,
            change=round(100 * (close - prev) / prev, 6),
            close=b["close"],
            amount=price_rules.positive(b.get("amount")),
            lower=lower / 100,
            upper=upper / 100,
            low=b["low"],
            streak=streak,
            floor=floor,
            broken=not limit and price_rules.price_fen(b["high"]) == upper,
            down=close == lower,
            locked=limit and price_rules.price_fen(b["low"]) == upper,
            trend=trend,
            prior5=round(100 * (prev / window[-7] - 1), 4) if len(window) >= 7 else None,
        )


def ladder(today, yesterday):
    pool = [r for r in today.values() if r["streak"]]
    broken = [r for r in today.values() if r["broken"]]
    previous = [r for r in yesterday.values() if r["streak"]]
    paired = [
        dict(today[r["code"]], priorHeight=r["streak"], priorFloor=r["floor"])
        for r in previous
        if r["code"] in today
    ]
    promoted = sum(bool(r["streak"]) for r in paired)
    tiers = defaultdict(list)
    for r in pool:
        tiers[r["streak"], r["floor"]].append(r)
    former = defaultdict(list)
    for r in previous:
        former[r["streak"], r["floor"]].append(r["code"])
    steps = []
    for (height, floor), codes in sorted(former.items(), reverse=True):
        comparable = [today[c] for c in codes if c in today]
        count = sum(bool(r["streak"]) for r in comparable)
        steps.append(
            dict(
                height=height,
                floor=floor,
                total=len(codes),
                paired=len(comparable),
                promoted=count,
                failed=len(comparable) - count,
                rate=ratio(count, len(comparable)),
            )
        )

    def by_rank(r):
        return -r["streak"], -(r["amount"] or 0), r["code"]

    return dict(
        steps=steps,
        pool=sorted(pool, key=by_rank),
        brokenPool=sorted(broken, key=by_rank),
        ladder=[
            dict(height=h, floor=f, count=len(group))
            for (h, f), group in sorted(tiers.items(), reverse=True)
        ],
        yesterdayPool=sorted(paired, key=lambda r: (-r["priorHeight"], -r["change"], r["code"])),
        yesterday=dict(
            total=len(previous) if yesterday else None,
            paired=len(paired),
            promoted=promoted,
            failed=len(paired) - promoted,
            promotionRate=ratio(promoted, len(paired)),
            failureRate=ratio(len(paired) - promoted, len(paired)),
            average=mean([r["change"] for r in paired]),
            upRate=ratio(sum(r["change"] > 0 for r in paired), len(paired)),
        ),
    )


def _member(r):
    return {k: r[k] for k in ("code", "name", "streak", "floor", "change", "prior5")}


def leaders(series):
    """行业热度用过去五个交易日逐日的横截面，缺样本不延续。"""
    tape = defaultdict(lambda: [None] * 5)
    for i, rows in enumerate(series):
        groups = defaultdict(list)
        for row in rows.values():
            if row["sector"]:
                groups[row["sector"]].append(row)
        for name, items in groups.items():
            if len(items) < 2:
                continue
            avg = mean([r["change"] for r in items])
            count = sum(bool(r["streak"]) for r in items)
            up = sum(r["change"] > 0 for r in items)
            tape[name][i] = dict(
                change=avg, hot=(avg >= 1 and up * 2 >= len(items)) or (avg > 0 and count > 0)
            )
    result = []
    for name, items in groups.items():
        days = tape[name]
        if days[-1] is None:
            continue
        avg = days[-1]["change"]
        streak = 0
        for pt in reversed(days):
            if not pt or not pt["hot"]:
                break
            streak += 1
        # 不把封死的一字板标成可参与的龙头或补涨。
        candidates = [r for r in items if r["change"] > 0 and not r["locked"]]
        leader = min(
            candidates,
            key=lambda r: (-r["streak"], -r["change"], -(r["amount"] or 0), r["code"]),
            default=None,
        )
        catch = None
        if streak and leader and leader["prior5"] is not None:
            catch = min(
                (
                    r
                    for r in candidates
                    if r["streak"] <= 1
                    and not r["floor"]
                    and r["prior5"] is not None
                    and r["prior5"] < leader["prior5"]
                    and r["change"] >= 2
                    and r["change"] >= avg
                ),
                key=lambda r: (-r["change"], r["prior5"], r["code"]),
                default=None,
            )
        result.append(
            dict(
                sector=name,
                count=len(items),
                change=avg,
                days=days,
                streak=streak,
                hotDays=sum(1 for d in days if d and d["hot"]),
                available=sum(d is not None for d in days),
                limitUp=sum(bool(r["streak"]) for r in items),
                leader=_member(leader) if leader else None,
                catchUp=_member(catch) if catch else None,
            )
        )
    return sorted(result, key=lambda r: (-r["streak"], -r["change"], r["sector"]))


def times(db, day, pool, broken):
    """只认当日有效分钟。分钟内首次触及的精确秒数及盘口封单均不可知。"""
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='minute25' AND type='table'").fetchone()
    bins = [0] * 4
    complete = 0
    for row in pool + broken:
        first = None
        slots = []
        points = (
            db.execute(
                """SELECT stamp,open,high,low,close,volume FROM minute25
              WHERE code=? AND day=? AND stamp BETWEEN ? AND ? ORDER BY stamp""",
                (row["code"], day, day + " 09:31:00", day + " 15:00:00"),
            )
            if exists
            else []
        )
        for stamp, opening, high, low, close, volume in points:
            try:
                dt = datetime.fromisoformat(stamp)
                slot = metric18.slot(stamp)
            except (ValueError, TypeError):
                continue
            if (
                not slot
                or dt.isoformat(" ") != stamp
                or dt.second
                or dt.date().isoformat() != day
                or not all(price_rules.price_fen(v) for v in (opening, high, low, close))
                or not (
                    row["low"]
                    <= low
                    <= min(opening, close)
                    <= max(opening, close)
                    <= high
                    <= row["upper"]
                )
                or (slot == 240 and close != row["close"])
                or type(volume) is not int
                or volume < 0
            ):
                continue
            slots.append(slot)
            if not first and volume and high == row["upper"]:
                first = stamp[11:16]
        full = bool(
            slots
            and slots[0] == 1
            and slots[-1] == 240
            and metric18.contiguous(1, 240, len(slots), slots[-2])
        )
        row.update(firstTouch=first, minutes=len(slots), complete=full)
        if first and row["streak"]:
            bins[int(first > "10:00") + int(first > "11:30") + int(first > "14:00")] += 1
            complete += int(full)
    return dict(bins=bins, observed=sum(bins), complete=complete, total=len(pool))
