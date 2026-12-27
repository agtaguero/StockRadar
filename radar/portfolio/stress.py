"""只读持仓情景分析。金额计算用分，冲击用基点，接口返回元与百分数。"""

from datetime import date, datetime
from decimal import Decimal
from statistics import StatisticsError, correlation

from radar.backtest import daily_account as paper16
from radar.base import price_rules
from radar.base import sessions as trading
from radar.market import sector_rotation as sectors
from radar.portfolio import risk as risk19
from radar.portfolio.risk import _amount, _pct

OPERATIONS = {"stress24"}
_WINDOWS = (20, 60, 120)
_MINIMUM = 20
_LIMIT = 50


def _shock(raw):
    if type(raw) in (int, float) and -100 <= raw <= 100:
        bp = Decimal(str(raw)) * 100
        if bp == int(bp):
            return int(bp)
    raise ValueError("冲击须在 -100% 至 +100% 之间，最多两位小数")


def _overrides(raw, targets):
    if not isinstance(raw, dict) or raw.keys() - targets:
        raise ValueError("请仅指定当前持仓或已分类行业，持仓变更后请重置情景")
    return {k: _shock(v) for k, v in raw.items()}


def _manual_price(a, code):
    q = a.quote(code)
    if q.get("code") != code or q.get("adjusted"):
        return None
    try:
        stamp = datetime.fromisoformat(q["time"])
    except (KeyError, TypeError, ValueError):
        return None
    if stamp.isoformat(" ") != q["time"] or not trading.is_session(stamp.date()):
        return None
    return price_rules.price_fen(q.get("price"))


def _holdings(a, notes):
    # Account.evaluate 会更新手动持仓的峰值，仅读取账户设置和有效报价。
    rows = []
    cash = equity = None
    if a.paper:
        book = paper16._book(a.db, a.paper)
        cash = book["cash"]
        for code, p in sorted(book["positions"].items()):
            # 不用最新报价、名称、板块快照或后来补齐的收盘价替换历史账本。
            price = p["price"] if p["day"] == a.day else None
            sector = sectors.classify(code, p["name"], None)[0]
            rows.append(dict(code=code, name=p["name"], sector=sector, qty=p["qty"], price=price))
        if any(p["price"] is None for p in rows):
            notes.append("模拟账本有沿用旧价的持仓，暂停账户合计，缺价行显示为 —。")
        elif sum(p["qty"] * p["price"] for p in rows) != book["market"]:
            raise ValueError("模拟账本的持仓市值与合计不符，请检查备份")
        else:
            equity = cash + book["market"]
    else:
        for code, qty in a.db.execute("SELECT code,qty FROM positions ORDER BY code"):
            rows.append(
                dict(
                    code=code,
                    name=a.core.q.get(code, {}).get("name") or code,
                    sector=a.industry(code),
                    qty=qty,
                    price=_manual_price(a, code),
                )
            )
        if any(p["price"] is None for p in rows):
            notes.append("部分持仓缺有效同日报价，暂停账户合计。请刷新行情并核对停牌或过期报价。")
        configured = a.settings["equity"]
        if configured is None:
            notes.append(
                "在「计划与风控」的风控设置中填写含持仓的总资产，才能估算现金、仓位和账户收益率。"
            )
        elif all(p["price"] is not None for p in rows):
            total = sum(p["qty"] * p["price"] for p in rows)
            amount = risk19.cents(configured, "总资产", 10**10)
            if amount < total:
                notes.append("总资产小于持仓市值，请核对风控设置。暂停估算现金、仓位和账户收益率。")
            else:
                cash, equity = amount - total, amount
    if any(not p["sector"] for p in rows):
        notes.append("未分类持仓仅应用市场或个股冲击，行业情景覆盖不完整。")
    rows.sort(key=lambda p: -(p["price"] or 0) * p["qty"])
    return rows, cash, equity


def _scenario(x, rows, cash, equity):
    market = _shock(x.get("marketPct", -5))
    sector = _overrides(x.get("sectorShocks", {}), {p["sector"] for p in rows if p["sector"]})
    stock = _overrides(x.get("stockShocks", {}), {p["code"] for p in rows})
    complete = all(p["price"] is not None for p in rows)
    total = delta = loss = 0
    for p in rows:
        code, label = p["code"], p["sector"]
        bp = stock.get(code, sector.get(label, market))
        source = "个股" if code in stock else "行业" if label in sector else "市场"
        price = p["price"]
        value = change = after = None
        if price is not None:
            value = p["qty"] * price
            change = (value * abs(bp) + 5000) // 10000 * (-1 if bp < 0 else 1)
            after = value + change
            total += value
            delta += change
            loss += max(0, -change)
        p.update(
            price=_amount(price),
            marketValue=_amount(value),
            weightPct=_pct(value, equity),
            shockPct=bp / 100,
            source=source,
            pnl=change,
            afterValue=after,
            contributionPct=_pct(change, equity),
        )
    end = equity + delta if equity is not None else None
    for p in rows:
        change = p["pnl"]
        p.update(
            lossSharePct=_pct(max(0, -change), loss) if complete else None,
            afterWeightPct=_pct(p["afterValue"], end),
            pnl=_amount(change),
            afterValue=_amount(p["afterValue"]),
        )
    return dict(
        positions=rows,
        cash=_amount(cash),
        equity=_amount(equity),
        totalPct=_pct(total, equity),
        marketValue=_amount(total) if complete else None,
        pnl=_amount(delta) if complete else None,
        returnPct=_pct(delta, equity),
        grossLoss=_amount(loss) if complete else None,
        afterEquity=_amount(end),
        afterPct=_pct(total + delta, end),
        afterValue=_amount(total + delta) if complete else None,
    )


def _series(db, code, days):
    """Return on a session exists only when both adjacent market closes are usable."""
    bars = risk19._bars(db, code, days[0], len(days))
    rate = 20 if code.startswith(("30", "68")) else 10
    result = {}
    for day, previous in zip(days, days[1:]):
        b, prior = bars.get(day), bars.get(previous)
        if not b or not prior:
            continue
        last = price_rules.price_fen(prior["close"])
        close = price_rules.price_fen(b["close"])
        if not last or not close or price_rules.price_fen(b.get("prev", prior["close"])) != last:
            continue
        upper, lower = price_rules.bounds(last, rate)
        if price_rules.valid_range(b, close, upper, lower):
            result[day] = close / last - 1
    return result


def _pair(x, y):
    keys = sorted(x.keys() & y.keys())
    n = len(keys)
    if n < _MINIMUM:
        return dict(n=n, corr=None, reason="样本不足")
    try:
        value = correlation([x[k] for k in keys], [y[k] for k in keys])
    except StatisticsError:
        return dict(n=n, corr=None, reason="收益无波动")
    return dict(n=n, corr=round(value, 6), reason="")


def _matrix(a, rows, window, notes):
    days = []
    if a.day:
        d = date.fromisoformat(a.day)
        if a.core.mode == "live":
            d = min(d, a.clock.date())
        if not trading.is_session(d) or (
            a.core.mode == "live" and d == a.clock.date() and a.clock.hour < 15
        ):
            d = trading.previous_session(d)
        for _ in range(window + 1):
            days.append(str(d))
            d = trading.previous_session(d)
        if not all(trading.verified(date.fromisoformat(day)) for day in days):
            notes.append("相关性窗口含日历未核验年份，部分交易日按工作日推算。")
    codes = [p["code"] for p in rows[:_LIMIT]]
    if len(rows) > len(codes):
        notes.append(f"矩阵仅取市值靠前的 {_LIMIT} 只，缺价排后。情景仍按全部持仓计算。")
    series = [_series(a.db, c, days) if days else {} for c in codes]
    matrix = [[] for _ in codes]
    valid = partial = 0
    high = []
    threshold = a.settings["corrPct"]
    for i, x in enumerate(series):
        for j in range(i + 1):
            pair = _pair(x, series[j])
            matrix[i].append(pair)
            if i != j:
                matrix[j].append(pair)
                if pair["corr"] is not None:
                    valid += 1
                    partial += pair["n"] < window
                    if pair["corr"] >= threshold / 100:
                        high.append(dict(a=codes[j], b=codes[i], **pair))
    count = len(codes) * (len(codes) - 1) // 2
    if count and valid < count:
        notes.append(f"{count - valid} 对共同有效日收益不足 {_MINIMUM} 个或无波动，矩阵中以 — 标记。")
    if partial:
        notes.append(f"{partial} 对仅覆盖部分交易日，相关系数按各自有效的共同日期计算。")
    return dict(
        codes=codes,
        matrix=matrix,
        window=window,
        minimum=_MINIMUM,
        start=days[-2] if days else "",
        end=days[0] if days else "",
        count=count,
        valid=valid,
        thresholdPct=threshold,
        high=sorted(high, key=lambda p: -p["corr"]),
    )


def request(core, op, x):
    if (
        op != "stress24"
        or not isinstance(x, dict)
        or x.keys() - {"account", "marketPct", "sectorShocks", "stockShocks", "window"}
    ):
        raise ValueError("压力测试参数无效")
    window = x.get("window", 60)
    if type(window) is not int or window not in _WINDOWS:
        raise ValueError("相关性窗口须选择 20、60 或 120 个交易日")
    return core.db.read(_evaluate, core, x, window)


def _evaluate(db, core, x, window):
    a = risk19.Account(core, x.get("account", 0), db)
    notes = []
    accounts = [dict(id=0, name="手动持仓")]
    accounts.extend(
        dict(r)
        for r in a.db.execute(
            "SELECT id,name FROM paper16_accounts WHERE mode=? ORDER BY id DESC", (core.mode,)
        )
    )
    rows, cash, equity = _holdings(a, notes)
    scenario = _scenario(x, rows, cash, equity)
    matrix = _matrix(a, rows, window, notes)
    return dict(
        account=a.key,
        accounts=accounts,
        day=a.day,
        mode=core.mode,
        notes=notes,
        correlation=matrix,
        **scenario,
    )
