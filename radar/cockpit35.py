"""A local day view. No implicit scan, recomputed past positions or simulated brokerage trades."""

import json
import re
from collections import defaultdict

from . import attribution20, focus34, plan19, timing, trading
from .transactions import atomic

OPERATIONS = {"cockpit35", "pref35", "note35"}
PINS = ["star", "focus34", "plan19", "review20"]
QUICK = ["cockpit35", "star", "radar", "account37", "calendar38", "replay32"]
LAYOUT = dict(finder="k", nav="all", prioritize=False, quick=QUICK)
STALE = {timing.STALE, timing.UNDATED}
REVIEW_SECTIONS = {"market", "portfolio", "activity", "breadth", "notes", "plan", "data"}
CARDS = ("indices", "today", "mine", "activity", "cloud", "strategy", "practice", "links")


def workspace(x):
    """Validate a partial preference edit. Never store the assistant transcript or stock."""
    if not isinstance(x, dict):
        raise ValueError("请核对工作台设置")
    result = {}
    for k, value in x.items():
        ok = False
        if k in {"order", "hidden"}:
            ok = (
                isinstance(value, list)
                and all(isinstance(i, str) and i in CARDS for i in value)
                and len(set(value)) == len(value)
                and (k != "order" or len(value) == len(CARDS))
                and (k != "hidden" or len(value) < len(CARDS))
            )
        elif k in {"auto", "assistant", "showPins"}:
            ok = type(value) is bool
        elif k == "layout":
            ok = value in ("daily", "trade", "pilot", "research", "custom")
        elif k == "tabs":
            ok = (
                isinstance(value, dict)
                and value.get("mine") in (None, "watch", "position")
                and value.get("activity") in (None, "rule", "ideas")
                and set(value) <= {"mine", "activity"}
            )
        elif k == "box":
            ok = (
                isinstance(value, list)
                and len(value) == 4
                and all(type(v) is int and 0 <= v <= 32768 for v in value)
            )
        if not ok:
            raise ValueError("请检查工作台顺序、显示项目或悬浮窗设置")
        result[k] = value
    return result


def setup(db):
    with db:
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        for statement in (
            "CREATE TABLE IF NOT EXISTS pref35(id INTEGER PRIMARY KEY, data TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS change35(id INTEGER PRIMARY KEY, time TEXT,code TEXT,old INTEGER,qty INTEGER,cost REAL)",
            "CREATE INDEX IF NOT EXISTS change35_by_time ON change35(time,code)",
            "CREATE TABLE IF NOT EXISTS note35(day TEXT PRIMARY KEY,body TEXT)",
        ):
            db.execute(statement)


def start_layout(db):
    with db:
        db.execute("INSERT OR IGNORE INTO pref35 VALUES(1,?)", (json.dumps({"nav": "daily"}),))


def preferences(db):
    row = db.execute("SELECT data FROM pref35 WHERE id=1").fetchone()
    return dict(home="home", pins=PINS, compact=False, **LAYOUT) | (json.loads(row[0]) if row else {})


def save(db, x):
    p = preferences(db)
    if "reviewSections65" in x:
        sections = x["reviewSections65"]
        if (
            not isinstance(sections, list)
            or len(sections) > len(REVIEW_SECTIONS)
            or not all(isinstance(section, str) and section in REVIEW_SECTIONS for section in sections)
            or len(set(sections)) != len(sections)
        ):
            raise ValueError("请核对收盘复盘的展开项目")
        p["reviewSections65"] = sections
    if "workspace51" in x:
        saved = p.get("workspace51", {})
        changes = workspace(x["workspace51"])
        # A single card click is a delta. A full layout or an explicit empty
        # tabs object still replaces the choices, including on preset resets.
        if set(changes) == {"tabs"} and changes["tabs"]:
            changes["tabs"] = {**saved.get("tabs", {}), **changes["tabs"]}
        p["workspace51"] = {**saved, **changes}
    if "home" in x:
        if x["home"] not in ("home", "cockpit35"):
            raise ValueError("请选择首页")
        p["home"] = x["home"]
    if "pins" in x:
        pins = x["pins"]
        if (
            not isinstance(pins, list)
            or len(pins) > 8
            or not all(isinstance(k, str) and re.fullmatch("[A-Za-z][A-Za-z0-9]{0,25}", k) for k in pins)
        ):
            raise ValueError("最多固定 8 个页面")
        p["pins"] = list(dict.fromkeys(pins))
    if "guide41" in x:
        p["guide41"] = x["guide41"] is True
    if "hideBalance" in x:
        if type(x["hideBalance"]) is not bool:
            raise ValueError("请确认是否隐藏持仓金额")
        p["hideBalance"] = x["hideBalance"]
    if "compact" in x:
        p["compact"] = x["compact"] is True
    if "finder" in x:
        if x["finder"] not in ("k", "j", "g", "off"):
            raise ValueError("请选择查找功能的组合键")
        p["finder"] = x["finder"]
    if "nav" in x:
        if x["nav"] not in ("all", "pinned", "daily"):
            raise ValueError("请选择导航方式")
        p["nav"] = x["nav"]
    if "prioritize" in x:
        p["prioritize"] = x["prioritize"] is True
    if "quick" in x:
        quick = x["quick"]
        if (
            not isinstance(quick, list)
            or len(quick) != 6
            or not all(
                isinstance(k, str) and re.fullmatch("[A-Za-z][A-Za-z0-9]{0,25}|", k) for k in quick
            )
        ):
            raise ValueError("快捷页面无效")
        p["quick"] = quick
    with db:
        db.execute("INSERT OR REPLACE INTO pref35 VALUES(1,?)", (json.dumps(p),))
    return p


def day_of(c, t):
    return (
        str(t.date())
        if c.mode == "live"
        else max((q["time"][:10] for q in c.q.values() if q.get("time")), default=str(t.date()))
    )


def market(quotes):
    stocks = [
        q
        for q in quotes
        if q.get("quality") not in STALE
        and q.get("prev", 0) > 0
        and q.get("volume", 0) > 0
        and len(q["code"]) == 6
    ]
    groups = defaultdict(list)
    ups = downs = 0
    for q in stocks:
        pct = 100 * (q["price"] / q["prev"] - 1)
        ups += pct > 0
        downs += pct < 0
        if q.get("sector"):
            groups[q["sector"]].append(pct)
    hot = sorted(
        (dict(name=k, pct=round(sum(v) / len(v), 2), count=len(v)) for k, v in groups.items()),
        key=lambda r: (-r["pct"], r["name"]),
    )
    ratio = 100 * ups / len(stocks) if stocks else None
    state = (
        "样本不足" if len(stocks) < 5 else "偏强" if ratio >= 60 else "偏弱" if ratio <= 40 else "分化"
    )
    return dict(total=len(stocks), up=ups, down=downs, ratio=ratio, state=state, hot=hot[:4])


def period(t):
    if not trading.is_session(t.date()):
        return "after"
    if (t.hour, t.minute) < (9, 30):
        return "before"
    return "during" if t.hour < 15 else "after"


def request(c, op, x):
    db = c.db.connection
    if op == "pref35":
        return save(db, x)
    t = timing.now()
    day = day_of(c, t)
    if op == "note35":
        body = x.get("body")
        if x.get("day") != day:
            raise ValueError("日期已变化，请刷新驾驶舱后再保存")
        if not isinstance(body, str) or len(body) > 1500:
            raise ValueError("明日观察限 1500 字")
        with db:
            db.execute("INSERT OR REPLACE INTO note35 VALUES(?,?)", (day, body.strip()))
        return dict(saved=True)
    state = c.state()
    demo = c.mode == "demo"
    clock = timing.now()
    tab = "after" if demo else period(clock)
    rows = {r["code"]: r for r in state["quotes"]}
    flags = []

    def flag(level, title, text, target):
        flags.append(dict(level=level, title=title, text=text, target=target))

    if not state["quotes"]:
        flag(0, "首次使用", "尚无行情。联网刷新或导入日线后再查看候选。", "tools")
    elif state["stale"]:
        flag(1, "行情缺口", f"{state['stale']} 只报价过期或没有日期，已排除出市场统计。", "quality30")
    try:
        with atomic(db):
            from . import risk19

            account = risk19.Account(c, 0)
            plans = [p for p in plan19._plans(account) if p["status"] != "已结束"]
            risk = account.evaluate(plans, detailed=False)
        for text in risk["warnings"]:
            flag(1 if "等待" in text or "区间" in text else 0, "手工持仓与计划", text, "plan19")
        if not demo and risk.get("equity") is None and risk.get("positions"):
            flag(1, "风险预算", "请填写账户总权益以核对集中度。", "plan19")
    except (KeyError, ValueError, TypeError):
        plans = []
        risk = dict(positions=[])
        flag(0, "手工持仓", "暂不能完整估值，请核对持仓与价格。", "wallet")
    try:
        monitor = focus34.summary(c, t)
        if monitor["cfg"]["enabled"] and (
            not monitor["running"] or monitor["status"] in ("心跳延迟", "连接中断")
        ):
            flag(0, "重点监测", monitor["status"], "focus34")
        monitor = monitor["status"]
    except (ValueError, OSError):
        monitor = "检查配置"
        flag(1, "重点监测", "配置不可读，请检查本机权限。", "focus34")
    unread = [a for a in state["alerts"] if not a["read"] and a["time"][:10] == day]
    for a in unread:
        flag(
            0 if any(k in a["message"] for k in ("跌", "低于", "回撤", "失效")) else 2,
            "未读 " + a["time"][11:16],
            a["message"],
            "inbox",
        )
    upcoming = [
        dict(r) for r in db.execute("SELECT code,saved,title FROM events29 ORDER BY id DESC LIMIT 4")
    ]
    picks = [
        dict(s, name=rows[s["code"]]["name"], price=rows[s["code"]]["price"]) for s in state["picks"]
    ]
    if not picks and state["quotes"]:
        flag(2, "暂无候选", "请核对日线、时间和筛选条件。无需为了入选而降低标准。", "select")
    manual = []
    try:
        for row in attribution20.manual(db, c.mode):
            for key, label in (("buyDate", "买入"), ("sellDate", "卖出")):
                if row[key] == day:
                    manual.append(
                        dict(
                            code=row["code"],
                            side=label,
                            qty=row["qty"],
                            pnl=row["pnl"] / 100 if key == "sellDate" else None,
                        )
                    )
    except (TypeError, KeyError, ValueError):
        flag(2, "交易日志", "请检查日志记录。", "diary20")
    changes = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM change35 WHERE time BETWEEN ? AND ? ORDER BY id DESC",
            (day, day + " 23:59:59"),
        )
    ]
    notes = dict(
        db.execute("SELECT day,body FROM note35 WHERE day<=? ORDER BY day DESC LIMIT 2", (day,))
    )
    last = next((dict(day=k, body=v) for k, v in notes.items() if k < day), None)
    review = db.execute(
        "SELECT title FROM reviews20 WHERE day=? ORDER BY id DESC LIMIT 1", (day,)
    ).fetchone()
    result = dict(
        day=day,
        session=trading.is_session(t.date()) or demo,
        tab=tab,
        demo=demo,
        stamp=str(t)[:19],
        latest=state["latest"],
        phase=state["phase"],
        stale=state["stale"],
        brief=market(state["quotes"]),
        picks=picks,
        plans=plans,
        signals=len(state["signals"]),
        unread=len(unread),
        risk=risk,
        monitor=monitor,
        events=upcoming,
        changes=changes,
        manual=manual,
        review=review[0] if review else "",
        body=notes.get(day, ""),
        previous=last,
        prefs=preferences(db),
        extras=[],
    )
    latest = db.execute("SELECT day,origin FROM forward36 ORDER BY stamp DESC LIMIT 1").fetchone()
    result["extras"].append(
        dict(
            title="推荐跟踪",
            text=("最新锁定 " + latest[0])
            if latest
            else ("演示样本与向前观察分开统计" if demo else "等待当日收盘发布新名单"),
            key="forward36",
            link="核对效果",
        )
    )
    count = db.execute("SELECT count(*) FROM fills37 WHERE active=1").fetchone()[0]
    if count:
        result["extras"].append(
            dict(
                title="个人交易画像",
                text="按实际清仓轮次核查计划偏差与卖后表现",
                key="profile40",
                link="检查执行",
            )
        )
        today = db.execute(
            "SELECT count(*) FROM fills37 WHERE active=1 AND json_extract(body,'$.date')=?", (day,)
        ).fetchone()[0]
        result["extras"].insert(
            0,
            dict(
                title="交割单账本",
                text=f"当日 {today} 笔，累计 {count} 笔。账单与手工持仓分开估值。",
                key="account37",
                link="核对账单",
            ),
        )
    from datetime import date

    from . import calendar38

    alerts = calendar38.agenda(db, date.fromisoformat(day))
    for item in [r for r in alerts if r["near"] or (r["high"] and r["held"] and not r["seen"])][:6]:
        flag(
            0 if item["high"] and item["held"] else 1,
            "风险日历",
            item["code"] + " " + (item["event"] or "日期待查") + " · " + item["title"],
            "calendar38",
        )
    result["extras"].insert(
        0,
        dict(
            title="公告风险日历",
            text=f"7 日内 {sum(r['near'] for r in alerts)} 项，未读 {sum(not r['seen'] for r in alerts)} 项",
            key="calendar38",
            link="核对日期",
        ),
    )
    result["flags"] = sorted(flags, key=lambda r: r["level"])
    return result
