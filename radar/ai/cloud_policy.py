"""Clock, coverage and evidence rules for one authorized simulation. No network requests."""

from datetime import datetime, time, timedelta

from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import price_checks as levels50
from radar.ai import selection_review as score50
from radar.backtest import five_sessions as session47
from radar.base import usage as usage50
from radar.market import snapshots as market50
from radar.market import trading_events, worker_scope
from radar.market.snapshots import INDEX, stamp
from radar.portfolio import trade_impact as impact50
from radar.research import company_profile as dossier50


def elapsed(t, stamp):
    return (t - datetime.fromisoformat(stamp)).total_seconds() if stamp else float("inf")


def ceil_second(t):
    """Whole-second deadlines must never shorten a mandatory wait."""
    return t + timedelta(microseconds=1_000_000 - t.microsecond) if t.microsecond else t


def model_identity(snapshot):
    return {k: snapshot[k] for k in ("provider", "providerName", "model", "endpoint")}


def price_conflict(core, c, at, price):
    return core.db.read(_price_conflict, core.q, c, at, price)


def _price_conflict(db, quotes, c, at, price):
    seen = quotes.get(c, {})
    return bool(seen.get("time") == at and seen.get("price") != price) or dossier50.price_conflict(
        db, c, at
    )


def account_quotes(core, s, rows, t):
    """A late contradiction of the decision sample invalidates even an otherwise fresh fill."""
    return core.db.read(_account_quotes, core.q, s, rows, t)


def _account_quotes(db, quotes, s, rows, t):
    def conflict(c, at, price):
        return _price_conflict(db, quotes, c, at, price)

    reported = getattr(rows, "disputed", ())
    rows = [
        q
        for q in rows
        if isinstance(q, dict) and (market50.stock(q.get("code")) or q.get("code") == INDEX)
    ]
    codes = [q["code"] for q in rows]
    halted = trading_events.trading_halts(db, codes, t)
    blocked = worker_scope.blocked(db)
    conflicts = {
        (q["code"], q["time"])
        for q in rows
        if isinstance(q.get("time"), str) and conflict(q["code"], q["time"], q.get("price"))
    }
    conflicts.update(reported)
    for o in s["pending"]:
        if conflict(o["code"], o["sample"], o["proposal"]):
            conflicts.add((o["code"], o["sample"]))
    levels = s.get("watchLevels", {})
    for i, row in enumerate(levels.get("items", [])):
        c = row["code"]
        if conflict(c, row["at"], row["base"]):
            conflicts.add((c, row["at"]))
        hit = levels.get("hits", {}).get(str(i))
        if hit and conflict(c, hit["at"], hit["value"]):
            conflicts.add((c, hit["at"]))
    if session47.window(t) == "close":
        for trade in impact50.trades(s):
            c = trade["code"]
            for at, value in (
                (trade["sample"], trade["proposal"]),
                (trade["time"], trade["quote"] / 100),
            ):
                if conflict(c, at, value):
                    conflicts.add((c, at))
        for c in impact50.needs(s) | set(s["book"]["holdings"]):
            row = s["observations"].get(c)
            if row and c in s["today"]["closes"] and conflict(c, row["time"], row["price"]):
                conflicts.add((c, row["time"]))
        for c, row in s.get("sample", {}).get("rows", {}).items():
            if (c, row["at"]) in conflicts or conflict(c, row["at"], row["start"]):
                row["issue"] = "判断前报价存在同秒冲突"
    valid = paper50.mark(s, t, rows, halted=halted, conflicts=conflicts, blocked=blocked)
    return valid, conflicts


def missing_close(s):
    required = set(s["book"]["holdings"]) | {INDEX} | score50.needs(s) | impact50.needs(s)
    return required - set(s["today"]["closes"])


def scan_incomplete(scan):
    return bool(scan and not scan.get("abandoned") and scan["index"] < scan["parts"])


def cancel_scan(s, t):
    scan = s["scan"]
    if scan_incomplete(scan):
        scan["abandoned"] = True
        paper50.event(
            s,
            t,
            "expire",
            f"本批初选已中断，仅完成 {scan['index']}/{scan['parts']} 批，不据此下单",
            scan=scan.copy(),
        )


def room_for_scan(s, t, minutes, *, before_final=False):
    """No request for further scans beyond consent, known costs or the afternoon cut-off."""
    remaining = s["today"]["callsLeft"] - int(before_final)
    scans = s["today"]["scans"] + int(before_final)
    batches = s["scan"]["parts"]
    if scans >= s["config"]["scans"] or remaining < batches + 1 or usage50.stop(s):
        return False
    due = t + timedelta(minutes=minutes)
    end = datetime.combine(t.date(), session47.CUTOFF)
    return due + timedelta(seconds=batches * pilot50.gap(s["config"])) < end


def empty_answer(s, t, answer):
    day = s["today"]
    day["waits"] += 1
    day["decisions"] += 1
    note = "各批均未入围，本次保持空仓。"
    minutes = answer.get("revisit", 0)
    if minutes and room_for_scan(s, t, minutes):
        s.update(rescan=True, decisionDue=stamp(t + timedelta(minutes=minutes)))
        note += f"模型安排 {minutes} 分钟后重新扫描，限连续交易时段"
    elif minutes:
        note += "剩余时段或用量不足，无法执行重选"
    else:
        note += "今天继续跟踪指数，不再调用模型"
    paper50.event(s, t, "empty", note, number=s["serial"])


def next_check(retry):
    due = datetime.fromisoformat(retry).time()
    if due >= session47.CUTOFF:
        return "今天只跟踪估值"
    if time(11, 30) <= due < time(13):
        return "13:00 后再检查"
    return f"{retry[11:]} 后再检查"


def caption(s, t, throttle=0):
    if s["status"] != "running":
        return s["message"]
    day = s["today"]
    if stamp(t) < s["clock"]:
        return "本机时间倒退，已停止发送与成交"
    if day["day"] != str(t.date()):
        return f"等待 {day['day']} 开市"
    if not session47.window(t):
        return (
            "等待收盘报价"
            if t.hour >= 14
            else "午休，13:00 后继续"
            if t.time() >= time(11, 30)
            else "等待 09:30 开盘"
        )
    if session47.window(t) == "close":
        pending = len(missing_close(s))
        if pending == 0:
            return "收盘价已核实，正在结算"
        return f"还有 {pending} 项收盘待核实，15:05 起或当天唤醒后最多再核对 45 秒"
    if s["pending"]:
        return f"{len(s['pending'])} 笔模拟委托等待决策后的新报价"
    if issue := usage50.stop(s):
        return issue + "，继续跟踪持仓估值"
    if day.get("modelStop"):
        return day["modelStop"]
    if not day["callsLeft"]:
        return "今日请求已用完，继续跟踪持仓估值"
    if s.get("serviceWait", "") > stamp(t):
        return "按服务要求等待至 " + s["serviceWait"][11:] + "，继续跟踪持仓估值"
    if s["retry"] > stamp(t):
        if s["scan"].get("shortfall"):
            return f"仅 {s['scan']['valid']:,} 只符合要求，未调用模型 · " + next_check(s["retry"])
        if s["retry"][11:] == "13:00:00" and s["scan"].get("abandoned"):
            return "上午时段不足以完成分批初选，13:00 后重新取价"
        if s["retry"][11:] == "15:00:00" and s["scan"].get("abandoned"):
            return "今天剩余时段不足以完成初选，继续跟踪持仓"
        return f"等待 {s['retry'][11:]} 重试"
    scan = s["scan"]
    if scan_incomplete(scan):
        caption = f"云端初选已完成 {scan['index']} / {scan['parts']} 批"
        if throttle:
            return caption + f" · 本机每分钟请求已满，约 {throttle} 秒后再检查"
        if elapsed(t, s["lastCall"]) < pilot50.gap(s["config"]):
            ready = datetime.fromisoformat(s["lastCall"]) + timedelta(seconds=pilot50.gap(s["config"]))
            caption += " · 下一批最早 " + ceil_second(ready).strftime("%H:%M:%S")
        return caption
    if levels50.requested(s, t):
        return "观察价位已触及，等待下一笔行情确认"
    if s.get("watchLevels"):
        return f"正在跟踪 {len(s['watchLevels']['items'])} 个观察价位 · {s['watchLevels']['stop'][11:]} 到期"
    if s["decisionDue"] > stamp(t):
        due = datetime.fromisoformat(s["decisionDue"]).time()
        if time(11, 30) <= due < time(13):
            return "模型安排的复查落在午休，13:00 后重新核价"
        if due >= session47.CUTOFF:
            return "模型安排的复查已过委托截止时间，今天仅跟踪估值"
        return f"模型安排 {s['decisionDue'][11:]} 后复查，限连续交易时段"
    if scan.get("completed") and not s["candidates"] and not s["book"]["holdings"]:
        return "等待空仓重新扫描" if s["rescan"] else "整轮未入围，今天只跟踪指数"
    if throttle:
        return f"本机每分钟请求已满，约 {throttle} 秒后再检查"
    return "等待本次行情或模型判断"
