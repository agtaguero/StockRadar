"""收盘后的短线梯队和情绪周期。桌面与直接查询共用一个只读快照。"""

import json
from contextlib import closing
from datetime import date
from pathlib import Path

from radar.base import database as sqlite3
from radar.base import price_rules, symbols
from radar.base import sessions as trading
from radar.market import breadth as mood
from radar.market import demo
from radar.strategy import limit_ladder as ladder27
from radar.strategy import rules as rules21
from radar.strategy.limit_ladder import mean, ratio

OPERATIONS = {"cycle27"}
JOBS = {"cycle27"}
PHASES = ("冰点", "修复", "启动", "加速", "高潮", "分歧", "退潮")
_RISKS = {
    "冰点": "普跌时流动性可能收缩，观察跌停是否减少。",
    "修复": "反弹可能只延续一天，留意昨日涨停股的承接。",
    "启动": "热点尚未稳定，留意强势行业能否连续扩散。",
    "加速": "高位接力容易出现跳空回撤，留意晋级率变化。",
    "高潮": "情绪过热，留意高位断板和次日兑现压力。",
    "分歧": "强弱分化，留意冲高回落和热点切换。",
    "退潮": "短线承接转弱，留意跌停扩大和高位补跌。",
}


def _phase(score, prev, broken, touched, height):
    if score is None or prev is None:
        return None, "相邻两日均需至少 10 只有效样本，覆盖率须达 60%。"
    if score <= 25:
        return "冰点", "情绪分不高于 25。"
    if score >= 80:
        return "高潮", "情绪分达到 80。"
    if score <= 40 or (score < 55 and prev - score >= 15):
        return "退潮", "情绪分不高于 40，或回落至少 15 分且低于 55。"
    if prev - score >= 10 or (touched >= 3 and broken >= 40):
        return "分歧", "情绪回落至少 10 分，或至少 3 只触板且炸板率达 40%。"
    if prev <= 45 and score > prev:
        return "修复", "前一日不高于 45 分，今天回升。"
    if score >= 68 and (score > prev or height >= 2):
        return "加速", "情绪分达到 68，且继续走强或出现连板。"
    if score >= 55:
        return "启动", "情绪分达到 55，尚未触发加速或高潮条件。"
    if score > prev:
        return "修复", "情绪回升，仍低于 55 分。"
    return "分歧", "情绪低于 55 分且未回升。"


def _summary(day, rows, earlier, total, score_before):
    items = list(rows.values())
    count = len(items)
    coverage = ratio(count, total)
    valid = count >= 10 and count * 5 >= total * 3
    up = sum(r["change"] > 0 for r in items)
    flat = sum(r["change"] == 0 for r in items)
    pool = [r for r in items if r["streak"]]
    lower = sum(r["down"] for r in items)
    broken = sum(r["broken"] for r in items)
    touched = broken + len(pool)
    first = sum(r["streak"] == 1 and not r["floor"] for r in pool)
    uncertain = sum(r["streak"] == 1 and r["floor"] for r in pool)
    yesterday = [rows[c] for c, r in earlier.items() if r["streak"] and c in rows]
    mood_score, parts = mood.breadth_score(items, up, flat, len(pool), lower, touched, yesterday)
    score = mood_score if valid else None
    height = max((r["streak"] for r in pool), default=0)
    rate = ratio(broken, touched)
    phase, reason = _phase(score, score_before, rate, touched, height)
    trend = [r["trend"] for r in items if r["trend"] is not None]
    swing = round(mean(trend)) if valid and len(trend) >= max(10, count * 0.6) else None
    strong = sum(r["change"] >= 3 for r in items)
    activity = (
        round(
            0.6 * score
            + 0.25 * min(100, 500 * strong / count)
            + 0.15 * min(100, 2000 * len(pool) / count)
        )
        if valid
        else None
    )
    return dict(
        date=day,
        total=total,
        count=count,
        coverage=coverage,
        score=score,
        parts=parts,
        phase=phase,
        reason=reason,
        change=mean([r["change"] for r in items]),
        up=up,
        down=count - up - flat,
        height=height if count else None,
        heightFloor=any(r["floor"] for r in pool),
        first=first if count else None,
        uncertain=uncertain if count else None,
        consecutive=len(pool) - first - uncertain if count else None,
        limitUp=len(pool) if count else None,
        limitDown=lower if count else None,
        broken=broken if count else None,
        breakRate=rate,
        touched=touched if count else None,
        yesterdayAverage=mean([r["change"] for r in yesterday]),
        short=activity,
        strong=strong,
        swing=swing,
        trendCount=len(trend),
    )


def _regime(day):
    phase = day["phase"]
    if not phase:
        return dict(
            market="样本不足",
            risk="待核实",
            riskText="请补齐连续收盘日线后再判断市场风险。",
            strategies=[],
        )
    score, short, swing = day["score"], day["short"], day["swing"]
    market = (
        "强势上行"
        if score >= 70
        else "震荡偏强"
        if score >= 55
        else "横盘震荡"
        if score >= 45
        else "震荡偏弱"
        if score >= 30
        else "弱势下行"
    )
    high = phase in ("冰点", "退潮", "高潮") or (day["touched"] >= 3 and day["breakRate"] >= 50)
    risk = (
        "较高"
        if high
        else "中等"
        if phase in ("修复", "分歧", "加速") or swing is None or swing < 55 or day["count"] < 100
        else "较低"
    )
    fits = []
    if not high:
        if short >= 38 and phase in ("启动", "加速", "修复"):
            fits.append(dict(name="放量突破", reason=f"短线活跃度 {short} 分，情绪处在{phase}期。"))
        if swing is not None and swing >= 55:
            fits.append(dict(name="MA20 回踩", reason=f"波段趋势强度 {swing} 分，可复核趋势回踩。"))
        if short >= 60 and phase == "加速" and day["consecutive"]:
            fits.append(
                dict(
                    name="板块龙头",
                    reason=f"样本出现 {day['consecutive']} 只连板，短线活跃度达到 60 分。",
                )
            )
    return dict(market=market, risk=risk, riskText=_RISKS[phase], strategies=fits)


def _options(mode, op, x):
    if (
        op != "cycle27"
        or not isinstance(x, dict)
        or set(x) - {"date", "example"}
        or type(x.get("example", False)) is not bool
    ):
        raise ValueError("周期查询参数无效")
    day = x.get("date", "")
    cutoff = rules21._cutoff(mode)
    if day != "" and (not rules21._session(day) or day > cutoff):
        raise ValueError("请选择已收盘的沪深交易日")
    example = x.get("example", False)
    if example and mode != "demo":
        raise ValueError("教学样例仅限示例库")
    return dict(date=day, cutoff=cutoff, example=example, mode=mode)


def _bounds(db, end, blocked):
    # 按主键跳过长期历史，只读取每只股票的边界。
    rows = db.execute(
        """WITH RECURSIVE codes(code) AS (
           SELECT MIN(code) FROM bars UNION ALL SELECT (SELECT MIN(code) FROM bars WHERE code>codes.code)
           FROM codes WHERE code IS NOT NULL)
           SELECT code,(SELECT MIN(date) FROM bars WHERE code=codes.code AND date<=? AND finalized=1),
           (SELECT MAX(date) FROM bars WHERE code=codes.code AND date<=? AND finalized=1)
           FROM codes WHERE code IS NOT NULL""",
        (end, end),
    )
    starts = {}
    last = ""
    for code, first, latest in rows:
        if not isinstance(code, str) or not symbols.STOCK.fullmatch(code) or not first or code in blocked:
            continue
        if not rules21._session(first) or not rules21._session(latest):
            valid = [
                d
                for (d,) in db.execute(
                    "SELECT date FROM bars WHERE code=? AND date<=? AND finalized=1 ORDER BY date",
                    (code, end),
                )
                if rules21._session(d)
            ]
            if not valid:
                continue
            first, latest = valid[0], valid[-1]
        starts[code] = first
        last = max(last, latest)
    return starts, last


def _snapshot(db, p, blocked, cancel, progress):
    starts, last = _bounds(db, p["date"] or p["cutoff"], blocked)
    end = p["date"] or last
    if not end:
        return dict(**p, available=False, reason="没有可用的沪深收盘日线。请先在数据中心补齐日线。")
    dates = list(reversed(rules21._dates(end, 41)))
    quotes = {}
    for c, stamp, raw in db.execute(
        "SELECT code,time,data FROM quotes WHERE time<=?", (end + " 23:59:59",)
    ):
        if (
            not isinstance(c, str)
            or not symbols.STOCK.fullmatch(c)
            or c in blocked
            or not isinstance(stamp, str)
            or not rules21._session(stamp[:10])
        ):
            continue
        try:
            q = json.loads(raw)
        except (TypeError, ValueError, RecursionError):
            continue
        if isinstance(q, dict) and q.get("code") == c and q.get("time") == stamp:
            quotes[c] = q
            starts[c] = min(starts.get(c, stamp[:10]), stamp[:10])
    samples = {day: {} for day in dates[-22:]}
    registered = set()
    if not p["example"]:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if {"actions17", "adjust_online17", "states25"} <= tables:
            registered = {
                r[0]
                for r in db.execute(
                    """SELECT code FROM actions17 UNION
                SELECT code FROM adjust_online17 WHERE kind IN ('listing','bonus') UNION
                SELECT code FROM states25 WHERE day<=?""",
                    (end,),
                )
            }
    for i, code in enumerate(starts):
        if i % 100 == 0:
            if cancel and cancel.is_set():
                raise InterruptedError("已停止周期分析")
            progress(f"核对连续交易日 · {i} / {len(starts)} 只")
        omitted = ladder27.blocked_days(db, code, dates) if code in registered else set()
        ladder27.collect(db, code, dates, quotes.get(code, {}), samples, omitted)
    history = []
    prior = {}
    for day, rows in samples.items():
        total = sum(d <= day for d in starts.values())
        history.append(_summary(day, rows, prior, total, history[-1]["score"] if history else None))
        prior = rows
    today = history[-1]
    current = samples[end]
    stats = ladder27.ladder(current, samples[dates[-2]])
    times = ladder27.times(db, end, stats["pool"], stats["brokenPool"])
    groups = ladder27.leaders(list(samples.values())[-5:])
    warnings = []
    if not today["phase"]:
        warnings.append(today["reason"])
    if end < p["cutoff"] and not p["date"]:
        warnings.append(f"最近已收盘交易日为 {p['cutoff']}，本地日线仅到 {end}。")
    if not all(trading.verified(date.fromisoformat(d)) for d in dates):
        warnings.append("窗口内有未核对休市安排的日期，按工作日估算。")
    if today["heightFloor"]:
        warnings.append("部分连板之前缺少连续记录，≥ 表示已知的最少板数。")
    unknown = sum(r["name"] == r["code"] for r in current.values())
    if unknown:
        warnings.append(f"{unknown} 只缺少当日简称，无法排除历史风险警示及改名。")
    if today["swing"] is None:
        warnings.append("连续 20 日样本不足，暂不评估波段趋势。")
    return dict(
        **dict(p, date=end),
        available=True,
        firstDate=min(starts.values(), default=end),
        blocked=len(blocked),
        today=today,
        history=history[-20:],
        previous=history[-2],
        warnings=warnings,
        sectors=groups,
        sectorCount=sum(r["count"] for r in groups),
        times=times,
        **stats,
        **_regime(today),
    )


def _example(db):
    """独立的虚构行情，使用相同的校验与统计，不改动用户数据库。"""
    db.executescript("""CREATE TABLE bars(code,date,close,data,finalized,PRIMARY KEY(code,date));
        CREATE TABLE quotes(code,time,data);
        CREATE TABLE minute25(code,day,stamp,open,high,low,close,volume);""")
    dates = rules21._dates(demo.AS_OF[:10], 60)
    for i in range(30):
        code = f"6009{i:02d}"
        sector = ("光电", "储能", "材料", "软件", "交通")[i // 6]
        prev = 1000
        for ago in reversed(range(60)):
            day = dates[ago]
            upper, lower = price_rules.bounds(prev, 10)
            move = (i * 3 + ago * 5) % 9 - 4
            hit = (i < 4 and ago < 4 - i) or (i in (6, 7) and ago == 1) or (i in (8, 9) and ago == 0)
            close = upper if hit else round(prev * (100 + move) / 100)
            high = upper if (i in (6, 12) and not ago) or hit else max(prev, close)
            low = min(prev, close)
            b = dict(
                name=f"{sector}样本{i % 6 + 1}",
                sector=sector,
                date=day,
                open=prev / 100,
                high=high / 100,
                low=low / 100,
                close=close / 100,
                volume=100000,
                amount=1000 * close,
            )
            db.execute("INSERT INTO bars VALUES(?,?,?,?,1)", (code, day, b["close"], json.dumps(b)))
            if high == upper and i != 9:
                # 教学样例刻意只写一个观察点，覆盖缺口须在界面中可见。
                stamp = day + " " + ("09:47", "10:18", "13:22", "14:41")[i % 4] + ":00"
                db.execute(
                    "INSERT INTO minute25 VALUES(?,?,?,?,?,?,?,?)",
                    (code, day, stamp, prev / 100, high / 100, low / 100, close / 100, 100),
                )
            prev = close


def _compute(path, p, cancel=None, progress=lambda msg: None):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=8)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        blocked = {r[0] for r in db.execute("SELECT code FROM watch WHERE group_name='黑名单'")}
        if not p["example"]:
            return _snapshot(db, p, blocked, cancel, progress)
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        _example(db)
        return _snapshot(db, p, blocked, cancel, progress)


def request(core, op, x):
    return _compute(core.home / f"{core.mode}.sqlite3", _options(core.mode, op, x))


class Desk:
    def __init__(self, bridge):
        self.b = bridge

    def request(self, op, x):
        core = self.b.core
        p = _options(core.mode, op, x)
        path = core.home / f"{core.mode}.sqlite3"
        return self.b.hub.run(
            "cycle27", lambda token, post: _compute(path, p, token, lambda s: post("progress", s))
        )

    def receive(self, name, event, data, token):
        b = self.b
        if b.jobs.get(name) is not token:
            return
        if event == "progress":
            if not token.is_set():
                b.send(cycleProgress27=data)
            return
        del b.jobs[name]
        if token.is_set():
            b.send(cycleError27="已停止周期分析", jobs=list(b.jobs))
        elif event != "done":
            b.services.record_error(data)
            b.send(cycleError27=str(data), jobs=list(b.jobs))
        else:
            b.send(cycleReady27=data, jobs=list(b.jobs))
