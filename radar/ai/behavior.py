"""Source-isolated, read-only post-trade diagnostics. No signal or raw notes are exported."""

from collections import Counter, defaultdict
from datetime import date
from types import SimpleNamespace

from radar.ai import audit as audit50
from radar.ai import historical_trials as experiment55
from radar.ai import quant_controller as quant47
from radar.backtest import daily_account as paper16
from radar.backtest import execution_ledger as ledger47
from radar.backtest import portfolio_book as book54
from radar.backtest import run_history as log54
from radar.backtest import walk_forward as learning57
from radar.base import database as sql41
from radar.base import sessions as trading
from radar.base.data_access import ReadAccess
from radar.market import dataset as point52
from radar.market import inputs as research50
from radar.portfolio import attribution as attribution20
from radar.portfolio import execution_review as profile40

SOURCES = {
    "personal": "已确认交割单",
    "manual": "手工交易日志",
    "paper": "模拟交易账户",
    "local": "本机自动模拟",
    "cloud": "云端实时模拟",
    "custom": "我的策略账本",
    "history": "历史操盘与同场对照",
    "learning": "机器学习组合",
}
ROUTES = {
    "personal": "profile40",
    "manual": "diary20",
    "paper": "paper16",
    "local": "quant47",
    "cloud": "cloud50",
    "custom": "strategy54",
    "history": "lab55",
    "learning": "learn57",
}
SIZE = 16


def menu(db, mode):
    choices = {name: [] for name in SOURCES}

    def add(k, i, title):
        choices[k].append(dict(id=i, name=title))

    add("personal", 0, "全部有效批次")
    add("manual", 0, "全部手工日志")
    for i, name in db.execute(
        "SELECT id,name FROM paper16_accounts WHERE mode=? ORDER BY id DESC", (mode,)
    ):
        add("paper", i, name)
    for k, q in [
        ("local", "SELECT id,first,last FROM simulations47 ORDER BY id DESC LIMIT 120"),
        ("cloud", "SELECT id,first,last FROM experiments50 ORDER BY id DESC LIMIT 120"),
    ]:
        for i, first, last in db.execute(q):
            add(k, i, f"#{i} · {first} 至 {last}")
    for v in log54.recent(db):
        add("custom", v["id"], f"#{v['id']} · {v['name']} · {v['last']}")
    for v in experiment55.recent(db, 200):
        if v["state"] == "done":
            add("history", v["id"], f"#{v['id']} · {v['name']} · {v['first']}")
    for v in learning57.recent(db):
        add("learning", v["id"], f"#{v['id']} · {v['style']} · {v['last']}")
    return dict(labels=SOURCES, routes=ROUTES, choices=choices, mode=mode)


def pause(rows):
    """Event-time cash alternative. A loss can only block openings strictly after its exit.

    Only fully matched, uncomplicated pairs qualify. We deliberately do not
    recycle proceeds, add leverage or suppress signals because of future prices.
    """
    included = [r for r in rows if r.get("independent") and r.get("end") and r["start"] < r["end"]]
    timeline = defaultdict(list)
    for i, r in enumerate(included):
        timeline[r["start"]].append(("buy", i))
        timeline[r["end"]].append(("sell", i))
    days = set()
    skipped = set()
    for day in sorted(timeline):
        for side, i in timeline[day]:
            if side == "buy" and day in days:
                skipped.add(i)
            if side == "sell" and i not in skipped and included[i]["pnl"] < 0:
                d = trading.next_session(date.fromisoformat(day))
                if trading.automatic(d):
                    days.add(str(d))
    affected = [r for i, r in enumerate(included) if i in skipped]
    actual = round(sum(r["pnl"] for r in included), 2)
    gap = round(-sum(r["pnl"] for r in affected), 2)
    return dict(
        pairs=len(included),
        count=len(skipped),
        actual=actual if included else None,
        gap=gap if affected else None,
        instead=round(actual + gap, 2) if affected else None,
        examples=[
            dict(code=r["code"], entry=r["start"], exit=r["end"], pnl=r["pnl"]) for r in affected[-6:]
        ],
    )


def _entry(code, start, end, pnl, *, state="", independent=False):
    return dict(code=code, start=start, end=end, pnl=pnl, state=state, independent=independent)


class Analysis:
    def __init__(self, source):
        self.source = source
        self.fills = []
        self.rounds = []
        self.tags = Counter()
        self.messages = []
        self.open = None
        self.exposure = None
        self.plan = None
        self.floating = None
        self.slip = None
        self.unknown = 0
        self.failed = None
        self.ending = None

    def trade(self, c, day, side, gross, fee):
        if side not in ("buy", "sell"):
            return
        self.fills.append(dict(code=c, day=day, side=side, amount=round(gross, 2), fee=round(fee, 2)))

    def exposure_of(self, values):
        total = sum(values.values())
        if total > 0:
            code = max(values, key=values.get)
            self.exposure = dict(code=code, weight=round(values[code] / total * 100, 2))

    def result(self):
        turns = self.rounds
        closed = sorted([r for r in turns if r["end"]], key=lambda r: (r["end"], r["code"]))
        events = self.fills
        by_code = Counter()
        by_day = Counter()
        fees = sum(r["fee"] for r in events)
        for t in events:
            by_code[t["code"]] += t["amount"]
            by_day[t["day"]] += 1
        volume = sum(by_code.values())
        largest = by_code.most_common(5)
        weights = [
            dict(code=c, amount=round(v, 2), weight=round(v / volume * 100, 2))
            for c, v in largest
            if volume
        ]
        losses = [r for r in closed if r["pnl"] < 0]
        wins = [r for r in closed if r["pnl"] > 0]
        years = defaultdict(list)
        for r in closed:
            years[r["end"][:7]].append(r)
        months = [
            dict(
                month=k,
                n=len(g),
                wins=sum(x["pnl"] > 0 for x in g),
                pnl=round(sum(x["pnl"] for x in g), 2),
            )
            for k, g in sorted(years.items(), reverse=True)
        ]
        net = round(sum(x["pnl"] for x in closed), 2)
        messages = self.messages
        if len(closed) < 10:
            messages.append("可复查的平仓样本不足 10 笔，只看个案，不据此评价长期能力。")
        if self.unknown:
            messages.append(f"有 {self.unknown} 笔成交的费用不全，账本按零暂估。")
        if self.open:
            messages.append("未平仓的浮动盈亏单列，不计入已结算胜负。")
        if weights and weights[0]["weight"] >= 50 and len(events) >= 4:
            messages.append("单只股票占成交金额至少一半，请结合持仓价值和行业风险核对集中度。")
        if self.failed:
            messages.append(f"有 {self.failed} 次未成交，核对涨跌停、仓位、资金或停牌限制。")
        if not events:
            messages.append("当前来源还没有有效买卖。请先核对账户和日期。")
        busiest = max(by_day.items(), key=lambda v: (v[1], v[0]), default=None)
        return dict(
            source=self.source,
            rows=sorted(turns, key=lambda r: r["end"] or "9999", reverse=True),
            fills=len(events),
            days=len(by_day),
            start=min(by_day, default=""),
            last=max(by_day, default=""),
            buys=sum(r["side"] == "buy" for r in events),
            sells=sum(r["side"] == "sell" for r in events),
            total=round(volume, 2),
            fees=round(fees, 2),
            feePct=book54.percent(fees, volume),
            slippage=self.slip,
            unknownFees=self.unknown,
            open=self.open,
            exposure=self.exposure,
            floating=self.floating,
            failed=self.failed,
            ending=self.ending,
            closed=len(closed),
            wins=len(wins),
            losses=len(losses),
            avgWin=round(sum(x["pnl"] for x in wins) / len(wins), 2) if wins else None,
            avgLoss=round(sum(x["pnl"] for x in losses) / len(losses), 2) if losses else None,
            net=net if closed else None,
            weights=weights,
            months=months,
            busiest=busiest,
            messages=messages,
            signals=[dict(title=k, count=n) for k, n in self.tags.most_common(12)],
            plan=self.plan,
            alternative=pause(closed),
        )


def _personal(a, db, mode, token):
    desk = SimpleNamespace(mode=mode, db=ReadAccess(db), q={})
    data = profile40.request(desk, "profile40", {}, token=token)
    info = data["summary"]
    a.plan = {k: info[k] for k in ("planned", "deviations", "paired", "difference")}
    a.open = info["count"] - info["closed"]
    for r in data["rows"]:
        point52.check(token)
        actions = r["actions"]
        for t in actions:
            a.trade(t["code"], t["date"], t["side"], t["gross"] / 100, t["fee"] / 100)
            if t["side"] in ("buy", "sell"):
                a.unknown += int(t["unknown"])
        issues = {v["key"] for v in r["evidence"]}
        a.tags.update(profile40.LABELS[k] for k in sorted(issues))
        eligible = (
            r["closed"]
            and [v["side"] for v in actions] == ["buy", "sell"]
            and not any(v["unknown"] for v in actions)
        )
        row = _entry(
            r["code"],
            r["start"],
            r["finish"],
            r["pnl"] if r["closed"] else None,
            state="、".join(profile40.LABELS[k] for k in sorted(issues))
            or ("已核对事前计划" if r["plan"] else "没有事前计划"),
            independent=eligible,
        )
        row.update(
            replay=r["scenario"].get("difference"),
            check=r["scenario"].get("state"),
            proof=[v["text"] for v in r["evidence"][:4]],
        )
        a.rounds.append(row)
    a.messages.append("交割单从首次建仓到清仓计一轮。单列分红、资金往来和期初持仓不计成交额。")
    if not info["planned"]:
        a.messages.append("没有可核对的锁定计划，不能把事后笔记当作事前约束。")
    if data["extra"]:
        a.messages.append("存在未归入完整交易轮次的权益事项，总账户金额请到交割单账本核对。")


def _diary(a, db, mode, key):
    account = paper16._account(db, mode, key) if key else None
    rows = attribution20.paper(db, mode, account) if account else attribution20.manual(db, mode)
    counts = Counter()
    balance = Counter()
    for r in rows:
        if not account or r["side"] == "buy":
            a.trade(r["code"], r["buyDate"], "buy", (r["cost"] - r["buyFees"]) / 100, r["buyFees"] / 100)
            if account:
                balance[r["code"]] += r["qty"]
                counts[r["code"]] += 1
            if not r["sellDate"]:
                continue
        if account:
            balance[r["code"]] -= r["qty"]
        a.trade(
            r["code"], r["sellDate"], "sell", (r["proceeds"] + r["sellFees"]) / 100, r["sellFees"] / 100
        )
        if r["deviation"]:
            a.tags[r["deviation"]] += 1
        eligible = not account or (not balance[r["code"]] and counts[r["code"]] == 1)
        a.rounds.append(
            _entry(
                r["code"],
                r["buyDate"],
                r["sellDate"],
                r["pnl"] / 100,
                state=r["deviation"] or "未标注",
                independent=eligible,
            )
        )
        if account:
            if not balance[r["code"]]:
                counts[r["code"]] = 0
            else:
                counts[r["code"]] += 1
    a.open = sum(n > 0 for n in balance.values()) if account else None
    if account:
        a.slip = round(sum(v["slippage"] for v in rows) / 100, 2)
        a.failed = db.execute(
            "SELECT count(*) FROM paper16_orders WHERE account=? AND status='rejected'", (key,)
        ).fetchone()[0]
    a.messages.append("按卖出记录计数。执行偏差来自自己填写的复盘标签，不能证明事前已订计划。")
    if not account:
        a.messages.append("手工交易日志只含已登记的买卖对，无法由此判断当前持仓。")


def _live(a, db, key):
    online = a.source == "cloud"
    s = audit50.read(db, key) if online else quant47._read(db, key)
    b = s["book" if online else "ai"]
    info = ledger47.summary(b, s["config"]["capital"] * 100)
    a.ending = info["equity"] / 100
    a.slip = info["slippage"] / 100
    a.open = len(b["holdings"])
    a.exposure_of({c: v["mark"] * v["qty"] for c, v in b["holdings"].items()})
    a.floating = info["floating"] / 100
    bought = {}
    for v in b["trades"]:
        side = "buy" if v["side"] == "买入" else "sell"
        c = v["code"]
        a.trade(c, v["time"][:10], side, v["amount"] / 100, v["fees"] / 100)
        if side == "buy":
            p = bought.setdefault(c, dict(start=v["time"][:10], qty=0, count=0))
            p["qty"] += v["qty"]
            p["count"] += 1
        else:
            item = bought.get(c)
            single = bool(item and item["count"] == 1 and item["qty"] == v["qty"])
            a.rounds.append(
                _entry(
                    c,
                    item["start"] if item else "",
                    v["time"][:10],
                    v["pnl"] / 100,
                    state="一次买卖" if single else "分笔交易",
                    independent=single,
                )
            )
            if item:
                item["qty"] -= v["qty"]
                item["count"] += 1
                if item["qty"] <= 0:
                    del bought[c]
    a.messages.append("只读虚拟账户的成交。卖出逐笔计数，费用和滑点已计入成交结果。")
    if s["status"] != "finished":
        a.messages.append("账户状态与行情时点请到原实验核对，本页只反映读取时已发生的成交。")


def _ledger(a, b):
    m = b["metrics"]
    a.open = m["held"]
    a.ending = m["ending"]
    a.slip = m["slippage"]
    a.floating = round(sum(v["pnl"] for v in b["holdings"]), 2)
    a.exposure_of({v["code"]: v["value"] for v in b["holdings"]})
    a.failed = m["failed"]
    for v in b["orders"]:
        if not v["ok"]:
            continue
        a.trade(v["code"], v["date"], v["side"], v["amount"], v["fees"])
    divided = {(r["code"], r["entry"]) for r in b["trades"] if r.get("partial")}
    actions = {r.get("code") for r in b.get("actions", [])}
    for v in b["trades"]:
        single = (v["code"], v["entry"]) not in divided and v["code"] not in actions
        a.rounds.append(
            _entry(
                v["code"],
                v["entry"],
                v["exit"],
                v["pnl"],
                state="分笔或权益事项" if not single else "一次买卖",
                independent=single,
            )
        )
    a.messages.append("卖出逐笔计数。信号、委托和未成交原因可在原实验查询。")
    if m["stale"]:
        a.messages.append("期末估值曾沿用旧报价，不能作为完整业绩比较。")


def analyze(db, mode, x, token=None):
    source = x.get("source")
    key = x.get("id", 0)
    if (
        source not in tuple(SOURCES)
        or type(key) is not int
        or not 0 <= key < 2**53
        or (key == 0) != (source in ("personal", "manual"))
    ):
        raise ValueError("请选择有效的独立账本")
    point52.check(token)
    a = Analysis(source)
    if source == "personal":
        _personal(a, db, mode, token)
    elif source in ("manual", "paper"):
        _diary(a, db, mode, key)
    elif source in ("cloud", "local"):
        _live(a, db, key)
    elif source == "history":
        saved = experiment55.archived(db, key)
        if saved["state"] != "done":
            raise ValueError("未完成的实验不能作为完整记录")
        _ledger(a, saved["ledger"])
    elif source == "learning":
        saved = learning57.restore(db, key)
        _ledger(a, saved["_books"][saved["params"]["style"]])
    else:
        _ledger(a, log54.load(db, key))
    point52.check(token)
    return dict(a.result(), id=key, mode=mode)


def worker(path, mode, x, token):
    with research50.read(path) as db:
        db.row_factory = sql41.Row
        db.execute("BEGIN")
        try:
            return analyze(db, mode, x, token)
        finally:
            db.rollback()


def page(data, x):
    off = x.get("page", 0)
    if type(off) is not int or off < 0:
        raise ValueError("页码无效")
    rows = data["rows"]
    pages = max(1, (len(rows) + SIZE - 1) // SIZE)
    off = min(off, pages - 1)
    return dict(
        data, rows=rows[off * SIZE : (off + 1) * SIZE], page=off, pages=pages, totalRows=len(rows)
    )
