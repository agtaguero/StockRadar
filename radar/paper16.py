"""本地模拟账户。收盘下单，次日开盘撮合。账本内部以分计，接口以元计。"""

import json
import unicodedata
from datetime import date, datetime, time
from decimal import Decimal

from . import execution16, mood, trading

_MONEY = ("price", "open", "amount", "commission", "stamp", "transfer", "fees", "slippage", "cashFlow")
_EMPTY = dict(cash=0, market=0, realized=0, fees=0, slippage=0, positions={})


def setup(db):
    """增量建表，不触碰自选、真实持仓、日线或旧复盘，也不提交调用者的事务。"""
    db.execute("""CREATE TABLE IF NOT EXISTS paper16_accounts (
        id INTEGER PRIMARY KEY, mode TEXT NOT NULL, name TEXT NOT NULL, name_key TEXT NOT NULL,
        start TEXT NOT NULL, day TEXT NOT NULL, capital INTEGER NOT NULL, costs TEXT NOT NULL,
        blocked TEXT, UNIQUE(mode, name_key))""")
    db.execute("""CREATE TABLE IF NOT EXISTS paper16_daily (
        account INTEGER NOT NULL REFERENCES paper16_accounts(id), day TEXT NOT NULL,
        cash INTEGER NOT NULL CHECK(cash >= 0), market INTEGER NOT NULL,
        realized INTEGER NOT NULL, fees INTEGER NOT NULL, slippage INTEGER NOT NULL,
        positions TEXT NOT NULL, missing TEXT NOT NULL, PRIMARY KEY(account, day))""")
    db.execute("""CREATE TABLE IF NOT EXISTS paper16_orders (
        id INTEGER PRIMARY KEY, account INTEGER NOT NULL REFERENCES paper16_accounts(id),
        day TEXT NOT NULL, target TEXT NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL,
        side TEXT NOT NULL CHECK(side IN ('buy','sell')), qty INTEGER NOT NULL CHECK(qty > 0),
        strategy TEXT NOT NULL, reserved INTEGER NOT NULL, previous TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('pending','cancelled','filled','rejected')),
        reason TEXT NOT NULL)""")
    db.execute("""CREATE INDEX IF NOT EXISTS paper16_by_account
        ON paper16_orders(account,status,id)""")
    db.execute("""CREATE TABLE IF NOT EXISTS paper16_trades (
        id INTEGER PRIMARY KEY REFERENCES paper16_orders(id),
        price INTEGER NOT NULL, open INTEGER NOT NULL, amount INTEGER NOT NULL,
        commission INTEGER NOT NULL, stamp INTEGER NOT NULL, transfer INTEGER NOT NULL,
        fees INTEGER NOT NULL, slippage INTEGER NOT NULL, cashFlow INTEGER NOT NULL,
        realized INTEGER NOT NULL)""")


def _dump(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _object(raw):
    try:
        value = json.loads(raw)
        if isinstance(value, dict):
            return value
    except (TypeError, ValueError, RecursionError):
        pass
    return {}


def follow_codes(db):
    """联网刷新只需当前持仓和待撮合股票代码，不携带账户、资金、方向或股数。"""
    codes = {
        row[0]
        for row in db.execute(
            """SELECT DISTINCT o.code FROM paper16_orders o
               JOIN paper16_accounts a ON a.id=o.account
               WHERE a.mode='live' AND o.status='pending'"""
        )
    }
    for (raw,) in db.execute(
        """SELECT d.positions FROM paper16_accounts a
           JOIN paper16_daily d ON d.account=a.id AND d.day=a.day
           WHERE a.mode='live'"""
    ):
        codes.update(_object(raw))
    return sorted(c for c in codes if isinstance(c, str) and mood._STOCK.fullmatch(c))


def _valid_session(day):
    try:
        d = date.fromisoformat(day)
        return 1990 <= d.year < 9999 and day == d.isoformat() and trading.is_session(d)
    except (ValueError, TypeError):
        return False


def _next(day):
    return trading.next_session(date.fromisoformat(day)).isoformat()


def _timestamp(today):
    # today 是测试时钟，仅由 Python 调用方提供，绝不从界面参数读取。
    from .core import CST, now

    if today is None:
        return now()
    if isinstance(today, str):
        today = date.fromisoformat(today) if len(today) == 10 else datetime.fromisoformat(today)
    if isinstance(today, datetime):
        return today.astimezone(CST).replace(tzinfo=None) if today.tzinfo else today
    return datetime.combine(today, time(15))


def _usable(row):
    from .quality import valid_bar

    code, day = row["code"], row["date"]
    bar = _object(row["data"])
    if (
        bar.get("date") == day
        and bar.get("close") == row["close"]
        and bar.get("finalized", True) is True
        and not bar.get("adjusted")
        and valid_bar(bar, code)
        and all(mood._fen(bar[k]) for k in ("open", "high", "low", "close"))
    ):
        return bar
    return None


class _Market:
    """只提供指定日期的已确认日线。最新报价仅用于取简称，永不作为执行或估值价格。"""

    def __init__(self, db, mode, at):
        self.db = db
        self.live = mode == "live"
        self.today = at.date().isoformat()
        self.before_close = self.live and trading.is_session(at.date()) and at.hour < 15
        self.last_close = (
            trading.previous_session(at.date())
            if self.before_close or not trading.is_session(at.date())
            else at.date()
        ).isoformat()
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        self.quotes = "quotes" in tables
        self.codes = set()
        self._symbols = {}
        days = set()
        if "bars" in tables:
            if self.live:
                # 按主键逐个跳到下一代码，只取截至最近收盘的末日。避免每次下单全扫多年日线。
                rows = db.execute(
                    """WITH RECURSIVE codes(code) AS (
                           SELECT MIN(code) FROM bars
                           UNION ALL SELECT (SELECT MIN(code) FROM bars WHERE code>codes.code)
                           FROM codes WHERE code IS NOT NULL)
                       SELECT code,(SELECT date FROM bars WHERE code=codes.code AND finalized=1
                           AND date<=? ORDER BY date DESC LIMIT 1)
                       FROM codes WHERE code IS NOT NULL""",
                    (self.last_close,),
                )
            else:
                # 回放只需知道哪些交易日可以选择，不能预先读出未来价格。
                rows = db.execute("SELECT code,date FROM bars WHERE finalized=1")
            for code, day in rows:
                if isinstance(code, str) and mood._STOCK.fullmatch(code) and _valid_session(day):
                    self.codes.add(code)
                    days.add(day)
        self.latest = max(days, default="")
        self.starts = [self.today] if self.live else sorted(days)
        self.default = self.starts[max(0, len(self.starts) - 41)] if self.starts else ""

    def bars(self, day, codes):
        if not codes or (self.live and day > self.last_close):
            return {}
        data = {}
        codes = list(codes)
        for offset in range(0, len(codes), 500):
            batch = codes[offset : offset + 500]
            marks = ",".join("?" for _ in batch)
            rows = self.db.execute(
                f"""SELECT code,date,data,close FROM bars
                    WHERE code IN ({marks}) AND date=? AND finalized=1""",
                (*batch, day),
            )
            for row in rows:
                if bar := _usable(row):
                    data[row["code"]] = bar
        return data

    def symbols(self, reference):
        if reference in self._symbols:
            return self._symbols[reference]
        bars = self.bars(reference, self.codes)
        names = {}
        if bars and self.quotes:
            for code, raw in self.db.execute("SELECT code,data FROM quotes"):
                if code in bars:
                    q = _object(raw)
                    if q.get("code") == code:
                        names[code] = q.get("name")
        symbols = {}
        for code in sorted(bars):
            bar = bars[code]
            name = bar.get("name") or names.get(code)
            name = name.strip()[:32] if isinstance(name, str) else ""
            if (name and mood._exception(name)) or bar.get("exRight"):
                continue
            symbols[code] = dict(
                code=code,
                name=name or code,
                price=bar["close"],
                day=reference,
                minimum=execution16.minimum(code),
                step=execution16.step(code),
            )
        self._symbols[reference] = symbols, bars
        return self._symbols[reference]


def _label(value, size, title, optional=False):
    if isinstance(value, str):
        value = value.strip()
        if (value or optional) and len(value) <= size and value.isprintable():
            return value
    raise ValueError(f"{title}请使用{'不超过' if optional else '1 至 '}{size} 个可见字符")


def _id(value, title):
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError(f"请选择有效的{title}")
    return value


def _snapshot(db, account, day, book, missing):
    market = sum(p["qty"] * p["price"] for p in book["positions"].values())
    if market + book["cash"] > 10**15:
        raise ValueError(f"{day} 账户总权益超出支持范围，请检查日线量价")
    db.execute(
        """INSERT INTO paper16_daily
           (account,day,cash,market,realized,fees,slippage,positions,missing)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            account,
            day,
            book["cash"],
            market,
            book["realized"],
            book["fees"],
            book["slippage"],
            _dump(book["positions"]),
            _dump(missing),
        ),
    )
    db.execute("UPDATE paper16_accounts SET day=?,blocked=NULL WHERE id=?", (day, account))


def _open(db, mode, x, market):
    name = _label(x.get("name"), 24, "账户名")
    key = unicodedata.normalize("NFKC", name).casefold()
    if db.execute("SELECT 1 FROM paper16_accounts WHERE mode=? AND name_key=?", (mode, key)).fetchone():
        raise ValueError("此名称已开户，请选择原账户或改用其他名称")
    capital = x.get("capital")
    if type(capital) not in (int, float) or not 100 <= capital <= 100_000_000:
        raise ValueError("初始资金须在 100 元至 1 亿元之间，最多两位小数")
    cents = Decimal(str(capital)) * 100
    if cents != int(cents):
        raise ValueError("初始资金最多两位小数")
    costs = execution16.validate_costs(x.get("costs"))
    start = x.get("start", market.default)
    if start not in market.starts:
        if market.live:
            raise ValueError("联网模拟账户只允许以北京时间今天开户")
        raise ValueError("请选择有已确认日线的模拟起点")
    amount = int(cents)
    cursor = db.execute(
        """INSERT INTO paper16_accounts (mode,name,name_key,start,day,capital,costs)
           VALUES (?,?,?,?,?,?,?)""",
        (mode, name, key, start, start, amount, _dump(costs)),
    )
    _snapshot(db, cursor.lastrowid, start, dict(_EMPTY, cash=amount), [])
    return cursor.lastrowid


def _account(db, mode, key):
    r = db.execute(
        "SELECT * FROM paper16_accounts WHERE id=? AND mode=?",
        (_id(key, "模拟账户"), mode),
    ).fetchone()
    if not r:
        raise ValueError("当前行情模式下没有该账户，请重新选择")
    return dict(r)


def _brief(a):
    return dict(id=a["id"], name=a["name"], start=a["start"], day=a["day"], capital=a["capital"] / 100)


def _book(db, a):
    r = dict(
        db.execute(
            "SELECT * FROM paper16_daily WHERE account=? AND day=?", (a["id"], a["day"])
        ).fetchone()
    )
    r["positions"] = json.loads(r["positions"])
    return r


def _pending(db, account):
    return db.execute(
        "SELECT * FROM paper16_orders WHERE account=? AND status='pending' ORDER BY id",
        (account,),
    ).fetchall()


def _clock(a, market):
    if not a:
        return dict(
            day="",
            next="",
            latest=market.latest,
            canOrder=False,
            canStep=False,
            warning="",
            reason="请先创建模拟账户" if market.starts else "暂无可用模拟日线",
        )
    day = a["day"]
    target = _next(day)
    reference = trading.previous_session(date.fromisoformat(target)).isoformat()
    warning = ""
    if not all(trading.verified(date.fromisoformat(d)) for d in (reference, target)):
        warning = "交易日历未覆盖该日期，按周一至周五推算，节假日可能有偏差。"
    reason = ""
    if a["blocked"]:
        reason = "缺少撮合或持仓日线，请补齐后重试或确认按缺失处理。"
    elif market.live:
        if market.before_close:
            reason = "交易日须等到北京时间 15:00 收盘后才能预约下一交易日。"
        elif target <= market.today and target > market.latest:
            reason = f"等待 {target} 的已确认日线，请刷新或补齐后推进，不能按历史日期下单。"
        elif day > market.today or target != _next(market.today):
            reason = "请先将账户推进到最近收盘日，不能按历史日期下单。"
        elif reference > market.latest:
            reason = f"等待 {reference} 的已确认日线，请先刷新或补齐数据。"
    elif target > market.latest:
        reason = "已到模拟日线末日，可另建账户从较早日期练习。"
    return dict(
        day=day,
        next=target,
        latest=market.latest,
        reference=reference,
        canOrder=not reason,
        canStep=target <= market.latest,
        reason=reason,
        warning=warning,
    )


def _cancelable(order, a, market):
    return (
        order["status"] == "pending"
        and not a["blocked"]
        and (not market.live or order["day"] <= market.today < order["target"])
    )


def _cancel(db, a, market, x):
    key = _id(x.get("id"), "委托")
    order = db.execute(
        "SELECT * FROM paper16_orders WHERE id=? AND account=?", (key, a["id"])
    ).fetchone()
    if not order or not _cancelable(order, a, market):
        raise ValueError("该委托不属于当前账户、已到撮合日或已处理，无法撤单")
    db.execute("UPDATE paper16_orders SET status='cancelled',reason='主动撤单' WHERE id=?", (key,))
    return "已撤单，冻结额度已释放。"


def _reserved(pending):
    frozen = {}
    for order in pending:
        if order["side"] == "sell":
            code = order["code"]
            frozen[code] = frozen.get(code, 0) + order["qty"]
    return sum(o["reserved"] for o in pending), frozen


def _order(db, a, market, x):
    clock = _clock(a, market)
    if not clock["canOrder"]:
        raise ValueError(clock["reason"])
    code, side, qty = x.get("code"), x.get("side"), x.get("qty")
    minimum, step = execution16.minimum(code), execution16.step(code)
    if side not in ("buy", "sell") or type(qty) is not int or not 0 < qty <= 10**15:
        raise ValueError("请选择买入或卖出，并输入正整数股数")
    strategy = _label(x.get("strategy", ""), 30, "策略标签", optional=True)
    symbols, bars = market.symbols(clock["reference"])
    if code not in symbols:
        raise ValueError(f"{code} 缺少 {clock['reference']} 有效收盘日线或为特殊股票，不能委托")
    name, previous = symbols[code]["name"], bars[code]
    book = _book(db, a)
    held_cash, held_qty = _reserved(_pending(db, a["id"]))
    reserved = 0
    if side == "buy":
        estimate = execution16.estimate_buy(
            code,
            previous,
            qty,
            costs=json.loads(a["costs"]),
            name=name,
            budget=(book["cash"] - held_cash) / 100,
        )
        if not estimate["ok"]:
            raise ValueError(estimate["reason"])
        reserved = -round(estimate["cashFlow"] * 100)
    else:
        available = book["positions"].get(code, {}).get("qty", 0) - held_qty.get(code, 0)
        if qty > available:
            raise ValueError(f"T+1 可预约卖出 {available} 股，不能卖空或重复占用")
        if qty != available and (qty < minimum or qty % step):
            raise ValueError(f"申报须至少 {minimum} 股，按 {step} 股递增，零股可一次卖清")
    decision = market.today if market.live else a["day"]
    db.execute(
        """INSERT INTO paper16_orders
           (account,day,target,code,name,side,qty,strategy,reserved,previous,status,reason)
           VALUES (?,?,?,?,?,?,?,?,?,?,'pending','')""",
        (a["id"], decision, clock["next"], code, name, side, qty, strategy, reserved, _dump(previous)),
    )
    return f"委托已登记，待 {clock['next']} 收盘数据确认后按当日开盘撮合。"


def _fill(db, book, order, result):
    """成交单不可改写。卖出按移动平均分摊买入成本，清仓时带走全部尾差。"""
    values = {key: round(result[key] * 100) for key in _MONEY}
    qty, code = order["qty"], order["code"]
    flow = values["cashFlow"]
    positions = book["positions"]
    realized = 0
    if order["side"] == "buy":
        p = positions.setdefault(code, dict(name=order["name"], qty=0, todayQty=0, basis=0))
        p["qty"] += qty
        p["todayQty"] += qty
        p["basis"] -= flow
    else:
        p = positions[code]
        cost = (p["basis"] * qty + p["qty"] // 2) // p["qty"]
        p["basis"] -= cost
        p["qty"] -= qty
        if not p["qty"]:
            del positions[code]
        realized = flow - cost
    book["cash"] += flow
    book["realized"] += realized
    book["fees"] += values["fees"]
    book["slippage"] += values["slippage"]
    db.execute(
        """INSERT INTO paper16_trades
           (id,price,open,amount,commission,stamp,transfer,fees,slippage,cashFlow,realized)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (order["id"], *values.values(), realized),
    )


def _execute(db, book, pending, bars, day, costs):
    # 先卖出开盘前已持有的股份，禁止同一开盘回转。各买单保留后续委托的冻结金额。
    held, _ = _reserved(pending)
    filled = 0
    for order in sorted(pending, key=lambda o: o["side"] == "buy"):
        if order["target"] != day:
            raise ValueError("委托到期日异常，请核对交易日历及账户数据")
        held -= order["reserved"]
        code = order["code"]
        p = book["positions"].get(code, {})
        result = execution16.match(
            code,
            order["side"],
            day,
            bars.get(code),
            json.loads(order["previous"]),
            costs=costs,
            qty=order["qty"],
            budget=(book["cash"] - held) / 100,
            available=p.get("qty", 0) - p.get("todayQty", 0),
            name=order["name"],
        )
        if result["ok"]:
            _fill(db, book, order, result)
            filled += 1
        db.execute(
            "UPDATE paper16_orders SET status=?,reason=? WHERE id=?",
            ("filled" if result["ok"] else "rejected", result["reason"], order["id"]),
        )
    return filled


def _advance(db, a, market, x):
    count = x.get("days")
    if type(count) is not int or count not in (1, 5, 20, 0):
        raise ValueError("请选择 1、5、20 个交易日或推进至最新")
    day = _next(a["day"])
    skip = x.get("skipMissing")
    blocked = json.loads(a["blocked"]) if a["blocked"] else None
    if skip is not None and (count != 1 or not blocked or blocked["day"] != skip or day != skip):
        raise ValueError("请先正常推进并核对缺失日期，只可确认本次待处理的交易日")
    if day > market.latest:
        if market.live:
            return f"等待 {day} 的已确认日线，请在收盘后刷新或补齐数据。"
        return "已到模拟日线末日。"

    book, costs = _book(db, a), json.loads(a["costs"])
    pending = _pending(db, a["id"])
    n = filled = rejected = 0
    while day <= market.latest and (not count or n < count):
        positions = book["positions"]
        required = set(positions) | {o["code"] for o in pending}
        bars = market.bars(day, required)
        missing = sorted(required - bars.keys())
        # 必须先向用户展示具体日期和代码。重试时重新读取，已补齐的一律正常撮合。
        if missing and (not skip or not set(missing).issubset(blocked["codes"])):
            reason = f"{day} 缺少 {len(missing)} 只股票的有效收盘日线。请补齐后重试，或确认缺失股票拒单、持仓沿用上次估值。"
            issue = dict(day=day, codes=missing, reason=reason)
            db.execute("UPDATE paper16_accounts SET blocked=? WHERE id=?", (_dump(issue), a["id"]))
            return reason
        for p in positions.values():
            p["todayQty"] = 0
        done = _execute(db, book, pending, bars, day, costs)
        filled += done
        rejected += len(pending) - done
        pending = []
        for code, p in positions.items():
            if code in bars:
                p.update(price=mood._fen(bars[code]["close"]), day=day)
        _snapshot(db, a["id"], day, book, missing)
        n += 1
        day = _next(day)
    message = f"已推进 {n} 个交易日，成交 {filled} 笔，拒单 {rejected} 笔。"
    if skip and missing:
        message += "缺失日线已记录，相关持仓沿用上次估值。"
    return message


def _point(row, capital):
    equity = row["cash"] + row["market"]
    return dict(
        day=row["day"],
        cash=row["cash"] / 100,
        marketValue=row["market"] / 100,
        equity=equity / 100,
        pnl=(equity - capital) / 100,
        returnPct=round(100 * (equity - capital) / capital, 4),
        missing=json.loads(row["missing"]),
    )


def _positions(book, frozen, reference):
    result = []
    for code, p in sorted(book["positions"].items()):
        qty = p["qty"]
        value = p["price"] * qty
        basis = p["basis"]
        held = frozen.get(code, 0)
        result.append(
            dict(
                code=code,
                name=p["name"],
                qty=qty,
                available=qty - held,
                frozen=held,
                todayQty=p["todayQty"],
                cost=round(basis / qty / 100, 4),
                price=p["price"] / 100,
                day=p["day"],
                stale=p["day"] != reference,
                marketValue=value / 100,
                pnl=(value - basis) / 100,
                returnPct=round(100 * (value - basis) / basis, 4),
            )
        )
    return result


def _state(db, mode, key, market, message):
    accounts = [
        _brief(r)
        for r in db.execute(
            "SELECT * FROM paper16_accounts WHERE mode=? ORDER BY id DESC",
            (mode,),
        )
    ]
    if key is None and accounts:
        key = accounts[0]["id"]
    a = _account(db, mode, key) if key is not None else None
    clock = _clock(a, market)
    costs = json.loads(a["costs"]) if a else execution16.validate_costs()
    summary = dict(
        cash=0,
        available=0,
        frozen=0,
        marketValue=0,
        equity=0,
        pnl=0,
        returnPct=0,
        realized=0,
        unrealized=0,
        fees=0,
        slippage=0,
        pending=0,
    )
    out = dict(
        mode=mode,
        today=market.today,
        starts=market.starts,
        defaultStart=market.default,
        defaultCosts=execution16.validate_costs(),
        costs=costs,
        accounts=accounts,
        account=_brief(a) if a else None,
        clock=clock,
        summary=summary,
        message=message,
        blocked=None,
        symbols=[],
        positions=[],
        curve=[],
        trades=[],
        orders=[],
    )
    if not a:
        return out
    book = _book(db, a)
    pending = _pending(db, key)
    cash, frozen = _reserved(pending)
    out["positions"] = _positions(book, frozen, clock["reference"])
    out["symbols"] = list(market.symbols(clock["reference"])[0].values())
    if not out["symbols"] and clock["canOrder"]:
        clock.update(
            canOrder=False, reason=f"缺少 {clock['reference']} 可委托的已收盘日线，请先补齐数据。"
        )
    if a["blocked"]:
        out["blocked"] = json.loads(a["blocked"])
    out["curve"] = [
        _point(r, a["capital"])
        for r in db.execute(
            "SELECT day,cash,market,missing FROM paper16_daily WHERE account=? ORDER BY day",
            (key,),
        )
    ]
    summary.update(out["curve"][-1])
    summary.update(
        available=(book["cash"] - cash) / 100,
        frozen=cash / 100,
        realized=book["realized"] / 100,
        unrealized=(book["cash"] + book["market"] - a["capital"] - book["realized"]) / 100,
        fees=book["fees"] / 100,
        slippage=book["slippage"] / 100,
        pending=len(pending),
    )
    for row in db.execute(
        """SELECT id,code,name,day,target,side,qty,strategy,status,reason,reserved
           FROM paper16_orders WHERE account=? ORDER BY id DESC""",
        (key,),
    ):
        out["orders"].append(
            dict(
                dict(row),
                reserved=row["reserved"] / 100,
                canCancel=_cancelable(row, a, market),
            )
        )
    for row in db.execute(
        """SELECT o.code,o.name,o.target AS day,o.side,o.qty,o.strategy,t.*
           FROM paper16_orders o JOIN paper16_trades t ON t.id=o.id
           WHERE o.account=? ORDER BY o.id DESC""",
        (key,),
    ):
        out["trades"].append(
            {k: row[k] / 100 if k in _MONEY or k == "realized" else row[k] for k in row.keys()}
        )
    return out


def request(db, mode, op, x, *, today=None):
    """在同一个 SQLite 快照内验证、执行和读回。外层若已有事务，交由其调用者提交。"""
    if mode not in ("live", "demo") or not isinstance(x, dict):
        raise ValueError("模拟账户模式或参数错误")
    db.execute("SAVEPOINT paper16_request")
    try:
        market = _Market(db, mode, _timestamp(today))
        key = x.get("account")
        message = ""
        if op == "openPaper16":
            key = _open(db, mode, x, market)
            message = "已创建独立模拟账户。"
        elif op in ("orderPaper16", "cancelPaper16", "stepPaper16"):
            a = _account(db, mode, key)
            if "day" in x and x["day"] != a["day"]:
                raise ValueError("账户日期已变化，请刷新后重试")
            if op == "orderPaper16":
                message = _order(db, a, market, x)
            elif op == "cancelPaper16":
                message = _cancel(db, a, market, x)
            else:
                message = _advance(db, a, market, x)
        elif op != "paper16":
            raise ValueError("未知的模拟账户操作")
        result = _state(db, mode, key, market, message)
        db.execute("RELEASE paper16_request")
        return result
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK TO paper16_request")
            db.execute("RELEASE paper16_request")
        raise
