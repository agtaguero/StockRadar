"""Versioned distributions, point-in-time price adjustment and settlement for historical replay."""

import json
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from radar.base import sessions as trading
from radar.base import timing
from radar.market import chart_adjustments as adjust17
from radar.market import demo
from radar.market.statements import STOCK

OPERATIONS = {"rights33", "saveRights33", "voidRights33"}
MODES = ("off", "known", "published")
D = Decimal
CENT = D("0.01")
_DEMO = [
    dict(
        code="600036",
        notice="2025-11-18",
        register="2025-11-25",
        ex="2025-11-26",
        paid="2025-12-02",
        listed="",
        cash=3,
        bonus=0,
        transfer=0,
        source="合成演示 · 派息",
    ),
    dict(
        code="002475",
        notice="2025-11-26",
        register="2025-12-04",
        ex="2025-12-05",
        paid="2025-12-09",
        listed="2025-12-08",
        cash=1,
        bonus=0.2,
        transfer=0.3,
        source="合成演示 · 分红送转",
    ),
]


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS rights33(
        code TEXT NOT NULL, ex TEXT NOT NULL, version INTEGER NOT NULL,
        seen TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(code,ex,version)) WITHOUT ROWID""")


def _day(value, label, session=False):
    try:
        d = date.fromisoformat(value)
        if str(d) != value or not 1990 <= d.year <= 2100:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError(f"请核对{label}日期") from None
    if session and not trading.is_session(d):
        raise ValueError(f"{label}须为交易日")
    return value


def _money(v):
    try:
        n = D(str(v if v != "" else 0))
        if n.is_finite() and 0 <= n <= 10000 and n == n.quantize(D("0.000001")):
            return float(n)
    except (InvalidOperation, ValueError):
        pass
    raise ValueError("请填写每 10 股分配额，须为非负数且最多六位小数")


def _code(value):
    if not isinstance(value, str) or not STOCK.fullmatch(value):
        raise ValueError("请填写六位沪深 A 股代码")
    return value


def normalize(row, today):
    x = dict(code=_code(row.get("code")), source=row.get("source"))
    if (
        not isinstance(x["source"], str)
        or not x["source"].strip()
        or len(x["source"]) > 100
        or not x["source"].isprintable()
    ):
        raise ValueError("请填写可核对的单行来源，最多 100 字")
    x["source"] = x["source"].strip()
    for k in ("cash", "bonus", "transfer"):
        x[k] = _money(row.get(k, 0))
    if not sum(x[k] for k in ("cash", "bonus", "transfer")):
        raise ValueError("派息、送股、转增至少填写一项")
    ex = x["ex"] = _day(row.get("ex"), "除权除息日", True)
    reg = x["register"] = _day(row.get("register"), "股权登记日", True)
    if str(trading.previous_session(date.fromisoformat(ex))) != reg:
        raise ValueError("只支持股权登记日为除权除息前一交易日的方案")
    x["notice"] = _day(row.get("notice"), "公告日")
    if x["notice"] > min(reg, today):
        raise ValueError("公告日不能晚于登记日或当前资料日期")
    for key, label, need in (
        ("paid", "派息到账日", x["cash"]),
        ("listed", "新增股份可用日", x["bonus"] + x["transfer"]),
    ):
        x[key] = _day(row.get(key), label, key == "listed") if need else ""
        if need and x[key] < ex:
            raise ValueError(f"{label}不能早于除权除息日")
    return x


def _demo():
    return [dict(r, version=1, seen=r["notice"] + " 18:00:00", void=False) for r in _DEMO]


def records(db, mode, code="", end="9999-12-31"):
    clauses = " WHERE ex<=?" + (" AND code=?" if code else "")
    args = (end, code) if code else (end,)
    result = []
    if mode == "demo":
        result = [r for r in _demo() if (not code or r["code"] == code) and r["ex"] <= end]
    for symbol, ex, version, seen, body in db.execute(
        "SELECT code,ex,version,seen,payload FROM rights33" + clauses, args
    ):
        result.append(dict(json.loads(body), code=symbol, ex=ex, version=version, seen=seen))
    return sorted(result, key=lambda r: (r["ex"], r["code"], r["version"]), reverse=True)


def _save(core, op, x):
    mode = core.mode
    db = core.db.connection
    stamp = demo.AS_OF if mode == "demo" else timing.now().isoformat(" ", timespec="microseconds")
    code, ex = _code(x.get("code")), _day(x.get("ex"), "除权除息日", True)
    with db:
        db.execute("BEGIN IMMEDIATE")
        last = next((r for r in records(db, mode, code, ex) if r["ex"] == ex), None)
        version = last["version"] if last else 0
        if last and last["seen"] > stamp:
            raise ValueError("系统时间早于上一版采集时间，请检查时钟")
        if op == "voidRights33":
            if not last or last["void"] or x.get("version") != version:
                raise ValueError("方案已变更，请刷新后再核对")
            item = {k: v for k, v in last.items() if k not in ("version", "seen")}
            item["void"] = True
        else:
            item = dict(normalize(x, stamp[:10]), void=False)
            if last and all(last[k] == v for k, v in item.items()):
                return "内容未变，已保留原版本"
            if last and x.get("version") != version:
                raise ValueError("此日已有方案。请先在下方选择最新版本后修订")
        db.execute(
            "INSERT INTO rights33 VALUES(?,?,?,?,?)",
            (code, ex, version + 1, stamp, json.dumps(item, ensure_ascii=False)),
        )
    return f"已保存 {code} 第 {version + 1} 版记录"


def request(core, op, x):
    if not isinstance(x, dict) or op not in OPERATIONS:
        raise ValueError("请检查公司行动参数")
    db = core.db.connection
    message = _save(core, op, x) if op != "rights33" else ""
    code = _code(x["code"]) if x.get("code") else ""
    drafts = []
    if code:
        for r in adjust17.records(db, code)["events"]:
            if r["kind"] == "分红送转":
                drafts.append(dict(r, ex=r["date"]))
    rows = records(db, core.mode, code)
    latest = {}
    for r in rows:
        r["latest"] = latest.setdefault((r["code"], r["ex"]), r["version"]) == r["version"]
        r["eligible"] = r["seen"] <= r["ex"] + " 09:25:00.000000"
        r["name"] = core.q.get(r["code"], {}).get("name", "")
    return dict(rows=rows, drafts=drafts, code=code, message=message, demo=core.mode == "demo")


def schedule(db, mode, codes, first, end, clock, policy):
    """Freeze each scheme at its own ex-date for all subsequent signal windows."""
    by_code = defaultdict(dict)
    skipped = []
    done = set()
    if policy not in MODES:
        raise ValueError("未知公司行动口径")
    if policy == "off":
        return {}, []
    symbols = set(codes)
    for r in records(db, mode, code=next(iter(symbols)) if len(symbols) == 1 else "", end=end):
        code, ex = r["code"], r["ex"]
        key = (code, ex)
        if code not in symbols or ex < first or key in done or r["seen"] > clock:
            continue
        if policy == "known" and r["seen"] > ex + " 09:25:00.000000":
            skipped.append(dict(r, reason="开盘集合竞价结束前未采集此版"))
            continue
        done.add(key)
        if r["void"]:
            skipped.append(dict(r, reason="该版已撤销"))
            continue
        by_code[code][ex] = r
    return dict(by_code), skipped


def ratio(action):
    return (D(str(action["bonus"])) + D(str(action["transfer"]))) / 10


def entitlement(qty, action):
    """按登记股数和每 10 股方案计算新增整股及应收股息（分）。上市和到账日期由账本处理。"""
    shares = int(D(qty) * ratio(action))
    cash = int((D(qty) * D(str(action["cash"])) * 10).to_integral_value(rounding=ROUND_HALF_UP))
    return shares, cash


def reference(price, action, *, cost=False):
    """Theoretical ex-price. Preserve full precision until converting to exchange cents."""
    adjusted = (D(str(price)) - D(str(action["cash"])) / 10) / (1 + ratio(action))
    if adjusted < CENT:
        if cost:
            # A dividend can exceed a long-held lot's entry price. Keep a positive
            # threshold for percentage checks only. Economic cost is reported separately.
            return 0.01
        raise ValueError(f"{action['code']} {action['ex']} 除权参考价无效，请核对派息和登记日价格")
    return float(adjusted.quantize(CENT, rounding=ROUND_HALF_UP))


def project(records, events, day):
    """Adjust only the technical window, using information available by the decision day."""
    if not events:
        return records
    active = {d: e for d, e in events.items() if d <= day}
    if not active:
        return records
    scale = D(1)
    out = {}
    for stamp, record in sorted(records.items(), reverse=True):
        if stamp > day:
            continue
        bar = record.get("bar")
        event = active.get(stamp)
        if bar:
            bar = dict(bar)
            if scale != 1:
                for field in ("open", "high", "low", "close", "prev"):
                    if field in bar:
                        bar[field] = float(
                            (D(str(bar[field])) * scale).quantize(CENT, rounding=ROUND_HALF_UP)
                        )
            out[stamp] = dict(record, bar=bar)
        else:
            out[stamp] = record
        if event:
            prev = records.get(event["register"], {}).get("bar")
            if not prev:
                # Never bridge a missing registration price.
                break
            ref = reference(prev["close"], event)
            if bar and "prev" in bar:
                prior = record["bar"]["prev"]
                if prior in (ref, prev["close"]):
                    bar["prev"] = float((D(str(ref)) * scale).quantize(CENT, rounding=ROUND_HALF_UP))
            scale *= D(str(ref)) / D(str(prev["close"]))
    return out


class Settlement:
    """Accrue on ex-date, release shares on listing and pay even after the lot is closed."""

    def __init__(self, schedules):
        self.schedules = schedules
        self.due = defaultdict(int)
        self.release = defaultdict(list)
        self.receivable = 0
        self.events = []

    def apply(self, book, day):
        for code, lot in sorted(book.lots.items()):
            action = self.schedules.get(code, {}).get(day)
            if not action:
                continue
            qty = lot.quantity
            added, cash = entitlement(qty, action)
            old = lot.price
            lot.price = reference(old, action)
            lot.basis = reference(lot.basis or lot.entry["price"], action, cost=True)
            lot.bonus += added
            lot.frozen += added
            lot.dividends += cash
            if added:
                self.release[action["listed"]].append((code, lot, added))
            if cash:
                self.due[action["paid"]] += cash
                self.receivable += cash
            self.events.append(
                dict(
                    action,
                    qty=qty,
                    added=added,
                    amount=cash / 100,
                    reference=lot.price,
                    prior=old,
                    basis=lot.basis,
                    unitCost=round((-lot.entry["cashFlow"] - lot.dividends / 100) / lot.quantity, 4),
                    fraction=float(D(qty) * ratio(action) - added),
                    stale=lot.price_date != action["register"],
                )
            )
        for when in sorted(d for d in self.release if d <= day):
            for code, lot, count in self.release.pop(when):
                lot.frozen -= count
        for when in sorted(d for d in self.due if d <= day):
            amount = self.due.pop(when)
            book.cash += amount
            self.receivable -= amount

    def price(self, code, day, previous):
        event = self.schedules.get(code, {}).get(day)
        if event and previous:
            return reference(previous["close"], event)
        return None

    def report(self, days, skipped, policy):
        return dict(
            policy=policy,
            events=self.events,
            receivable=self.receivable / 100,
            accrued=sum(round(e["amount"] * 100) for e in self.events) / 100,
            credited=sum(round(e["amount"] * 100) for e in self.events if e["paid"] <= days[-1]) / 100,
            added=sum(e["added"] for e in self.events),
            schemes=[e for es in self.schedules.values() for e in es.values()],
            skipped=skipped,
        )
