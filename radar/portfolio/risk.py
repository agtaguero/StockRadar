"""持仓和账户风控。现金与成交估算内部以分计，界面金额为元。"""

import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import combinations
from statistics import StatisticsError, correlation

from radar.backtest import daily_account as paper16
from radar.base import price_rules, timing
from radar.base import sessions as trading
from radar.market import execution as execution16
from radar.market import reference_adjustments as rights42
from radar.market import sector_rotation as sectors
from radar.market.bar_inputs import valid_bar

DEFAULTS = dict(
    equity=None,
    riskPct=1,
    maxStockPct=20,
    maxSectorPct=35,
    maxTotalPct=80,
    maxLosses=3,
    maxDailyLossPct=3,
    maxDrawdownPct=10,
    corrPct=80,
    trailPct=5,
    marketDropPct=2,
    enabled=False,
)


def cents(v, title, maximum=10**9):
    if type(v) in (float, int) and 0 < v <= maximum:
        n = Decimal(str(v)) * 100
        if n == int(n):
            return int(n)
    raise ValueError(f"{title}须大于零且不超过 {maximum}，最多两位小数")


def settings(raw, current):
    if not isinstance(raw, dict) or raw.keys() - DEFAULTS.keys():
        raise ValueError("风险设置字段无效")
    s = {**current, **raw}
    for key, value in s.items():
        if key == "enabled":
            if type(value) is not bool:
                raise ValueError("提醒开关无效")
        elif key == "maxLosses":
            if type(value) is not int or not 1 <= value <= 100:
                raise ValueError("连续亏损阈值须为 1 至 100 笔")
        elif key == "equity":
            if value is not None:
                cents(value, "总资产", 10**10)
        else:
            cents(value, "百分比", 100)
    return s


def _allow(fen, pct):
    return fen * round(pct * 100) // 10000


def _pct(part, total):
    return round(part * 100 / total, 6) if part is not None and total else None


def _amount(fen):
    return None if fen is None else fen / 100


def _trade(price, qty, costs, sell):
    slip = execution16._charge(price, costs["slippageBps"])
    gross = (price - slip if sell else price + slip) * qty
    fees = sum(execution16._fees(gross, sell, costs))
    return (gross - fees if sell else gross + fees), fees, slip * qty


def _bars(db, code, day, limit):
    result = {}
    for stamp, price, raw in db.execute(
        """SELECT date,close,data FROM bars WHERE code=? AND date<=? AND finalized=1
           ORDER BY date DESC LIMIT ?""",
        (code, day, limit),
    ):
        b = paper16._object(raw)
        if (
            b.get("date") == stamp
            and b.get("close") == price
            and not b.get("adjusted")
            and not b.get("exRight")
            and b.get("finalized", True) is True
            and valid_bar(b, code)
        ):
            result[stamp] = b
    return result


def _returns(db, code, day):
    bars = _bars(db, code, day, 61)
    d = date.fromisoformat(day)
    result = {}
    for _ in range(60):
        before = trading.previous_session(d)
        bar, prev = bars.get(str(d)), bars.get(str(before))
        if bar and prev and bar.get("prev", prev["close"]) == prev["close"]:
            close, last = price_rules.price_fen(bar["close"]), price_rules.price_fen(prev["close"])
            if close and last:
                upper, lower = price_rules.bounds(last, 20 if code.startswith(("30", "68")) else 10)
                if lower <= close <= upper:
                    result[str(d)] = close / last - 1
        d = before
    return result


def _pairs(db, codes, day):
    if len(codes) < 2 or not day:
        return []
    vectors = {c: _returns(db, c, day) for c in codes}
    pairs = []
    # 市值排序可能在盘中改变，股票对的身份不应随之变化。
    for a, b in combinations(sorted(vectors), 2):
        x, y = vectors[a], vectors[b]
        keys = sorted(x.keys() & y.keys())
        if len(keys) < 20:
            continue
        try:
            value = correlation([x[k] for k in keys], [y[k] for k in keys])
        except StatisticsError:
            continue
        pairs.append(dict(a=a, b=b, n=len(keys), corrPct=round(value * 100, 4)))
    return sorted(pairs, key=lambda p: -p["corrPct"])


def _manual_day(core, clock):
    if core.mode == "demo":
        return max((q.get("time", "")[:10] for q in core.q.values() if q.get("time")), default="")
    day = clock.date()
    if timing.phase(clock) == timing.PREVIOUS:
        day = trading.previous_session(day)
    return str(day)


class Account:
    """一个账户的一次只读估值。手动持仓仅记下实际观察到的最高价。"""

    def __init__(self, core, key, db):
        self.core, self.db = core, db
        self.key, self.clock = key, timing.now()
        if type(key) is not int or not 0 <= key < 2**63:
            raise ValueError("请选择有效账户")
        self.paper = paper16._account(self.db, core.mode, key) if key else None
        self.day = self.paper["day"] if key else _manual_day(core, self.clock)
        self.costs = execution16.validate_costs(json.loads(self.paper["costs"]) if key else None)
        base = dict(DEFAULTS, equity=500000 if not key and core.mode == "demo" else None)
        row = self.db.execute("SELECT data FROM risk19 WHERE account=?", (key,)).fetchone()
        self.settings = settings(json.loads(row[0]) if row else {}, base)
        self.notes = []
        self.events = []
        self.positions = {}
        self.pending = {}
        self.equity = self.cash = self.market = None
        self.losses = self.daily = self.drawdown = self.maximum = None
        self.before = self.high = None
        self.partial = False

    def quote(self, code):
        if self.paper:
            bars = _bars(self.db, code, self.day, 2)
            b = bars.get(self.day)
            if b:
                yesterday = str(trading.previous_session(date.fromisoformat(self.day)))
                prev = bars.get(yesterday, {}).get("close")
                if b.get("prev", prev) != prev:
                    prev = None
                return dict(
                    b,
                    code=code,
                    price=b["close"],
                    prev=prev,
                    time=self.day + " 15:00:00",
                    name=b.get("name") or self.core.q.get(code, {}).get("name") or code,
                )
            return {}
        q = self.core.q.get(code, {})
        if (
            (q.get("time") or "")[:10] == self.day
            and not q.get("suspended")
            and price_rules.positive(q.get("volume"))
            and price_rules.positive(q.get("price"))
            and timing.quality(q, self.clock, self.core.mode) not in (timing.STALE, timing.UNDATED)
        ):
            return q
        return {}

    def industry(self, code):
        q = self.core.q.get(code, {})
        market = self.core.market_info if self.core.market_info.get("day") == self.day else None
        label = sectors.classify(code, q.get("name"), q.get("sector"), market)[0]
        if label in ("-", "--", "—", "未知", "未分类", "未归类"):
            return ""
        return label

    def _manual(self):
        total = 0
        peaks = dict(self.db.execute("SELECT code,price FROM peaks19"))
        for code, qty, cost in self.db.execute("SELECT code,qty,cost FROM positions ORDER BY code"):
            q = self.quote(code)
            price = price_rules.price_fen(q.get("price"))
            peak = peaks.get(code)
            if price and self.core.mode == "live":
                peak = price_rules.price_fen(
                    rights42.peak(self.db, "position:" + code, q, _amount(peak))
                )
            if price and (price > (peak or 0) or peak != peaks.get(code)):
                peak = max(price, peak or 0)
                rights42.save_position_peak(self.db, code, peak)
            if price is None:
                self.notes.append(f"{code} 缺有效同日报价，暂停合计市值及可用资金测算")
                total = None
            elif total is not None:
                total += price * qty
            self.positions[code] = dict(
                code=code,
                name=self.core.q.get(code, {}).get("name") or code,
                qty=qty,
                cost=cost,
                price=_amount(price),
                peak=_amount(peak),
            )
        self.market = total
        equity = self.settings["equity"]
        self.equity = round(equity * 100) if equity is not None else None
        if self.equity is None:
            self.notes.append("请在风险设置中填写含持仓的总资产，才能计算仓位和预算")
        elif total is not None:
            self.cash = max(0, self.equity - total)
            if total > self.equity:
                self.warn("equity", "手动持仓市值大于所填总资产，请核对总资产")
        self.notes.append(
            "手动总资产按录入值固定，可用资金按总资产减市值估算。缺少成交和权益历史，连亏、当日亏损与回撤不可核算。"
        )
        self.notes.append("手动持仓峰值始于首次有效观察，修改数量或成本后重新记录。")

    def _simulated(self):
        book = paper16._book(self.db, self.paper)
        self.pending = defaultdict(int)
        for o in paper16._pending(self.db, self.key):
            if o["side"] == "buy":
                self.pending[o["code"]] += o["reserved"]
        self.cash = book["cash"] - sum(self.pending.values())
        self.market = book["market"]
        self.equity = book["cash"] + self.market
        if self.pending:
            self.notes.append("可用资金已减去待买委托冻结额，试算时该金额也占用仓位上限。")
        self.losses = 0
        for (pnl,) in self.db.execute(
            """SELECT t.realized FROM paper16_trades t JOIN paper16_orders o ON o.id=t.id
               WHERE o.account=? AND o.side='sell' AND o.target<=? ORDER BY o.target DESC,o.id DESC""",
            (self.key, self.day),
        ):
            if pnl >= 0:
                break
            self.losses += 1
        # 同一开盘可以先清仓再买回。仅凭日终两个快照无法识别峰值起点。
        sold = {
            (d, c): qty
            for d, c, qty in self.db.execute(
                """SELECT target,code,SUM(qty) FROM paper16_orders WHERE account=?
                   AND side='sell' AND status='filled' AND target<=? GROUP BY target,code""",
                (self.key, self.day),
            )
        }
        high, max_dd, last, gaps, peaks, prior = 0, 0, None, False, {}, {}
        for day, equity, missing, raw in self.db.execute(
            """SELECT day,cash+market,missing,positions FROM paper16_daily
               WHERE account=? AND day<=? ORDER BY day""",
            (self.key, self.day),
        ):
            pos = json.loads(raw)
            peaks = {
                c: max(peaks[c], p["price"])
                if c in prior and sold.get((day, c), 0) < prior[c]["qty"]
                else p["price"]
                for c, p in pos.items()
            }
            prior = pos
            if json.loads(missing) and any(p["day"] != day for p in pos.values()):
                gaps = True
                last = None
                continue
            high = max(high, equity)
            max_dd = max(max_dd, _pct(high - equity, high) or 0)
            if day == self.day:
                self.before = last
            last = equity
        self.daily = _pct(max(0, self.before - self.equity), self.before) if self.before else None
        if not gaps:
            self.high = high
            self.drawdown = _pct(high - self.equity, high)
            self.maximum = max_dd
        else:
            self.notes.append("历史持仓曾沿用旧价，暂停最大回撤和受影响交易日的亏损测算。")
        for code, p in book["positions"].items():
            price = p["price"] / 100 if p["day"] == self.day else None
            if price is None:
                self.notes.append(f"{code} 缺当日收盘价，暂停账户及持仓估值")
                self.market = self.equity = None
            self.positions[code] = dict(
                code=code,
                name=p["name"],
                qty=p["qty"],
                cost=round(p["basis"] / p["qty"] / 100, 4),
                price=price,
                peak=_amount(peaks[code]),
            )
        self.notes.append(
            "按模拟账户日终账本估值，连亏按连续净亏损卖出笔数统计，峰值取连续持仓期间的最高有效收盘价。行业按本地可用分类。"
        )

    def warn(self, key, text, code=""):
        self.events.append((key, text, code))

    def _limits(self, plans):
        s = self.settings
        by_sector = defaultdict(int)
        missing_sectors = set()
        stops = {}
        for plan in plans:
            if plan["status"] == "持有中":
                code = plan["code"]
                value = cents(plan["stop"], "失效价")
                stops[code] = min(stops.get(code, value), value)
        exposure = 0
        uncovered = 0
        for code, p in self.positions.items():
            price = price_rules.price_fen(p["price"])
            peak = price_rules.price_fen(p["peak"])
            level = _allow(peak, 100 - s["trailPct"]) if peak else 0
            level = level if level > p["cost"] * 100 else None
            sector = self.industry(code)
            value = price * p["qty"] if price else None
            p.update(
                sector=sector or "未分类",
                weightPct=_pct(value, self.equity),
                trail=_amount(level),
                marketValue=_amount(value),
                returnPct=round((p["price"] / p["cost"] - 1) * 100, 4) if price else None,
            )
            if not sector:
                self.notes.append(f"{code} 缺行业分类，未计入行业合计")
            elif value is not None:
                by_sector[sector] += value
            else:
                missing_sectors.add(sector)
                by_sector.setdefault(sector, 0)
            if not price:
                uncovered += 1
                continue
            if level and price <= level:
                self.warn(
                    "trail/" + code,
                    f"{code} 触及移动止盈线 {level / 100:.2f} 元，峰值 {peak / 100:.2f} 元",
                    code,
                )
            weight = p["weightPct"]
            if weight is not None and weight >= s["maxStockPct"]:
                self.warn(
                    "stock/" + code,
                    f"{code} 单股仓位 {weight:.2f}% 达到上限 {s['maxStockPct']:g}%",
                    code,
                )
            if code not in stops:
                uncovered += 1
            else:
                proceeds = _trade(min(price, stops[code]), p["qty"], self.costs, True)[0]
                exposure += value - max(0, proceeds)
        self.partial = bool(uncovered or not self.paper or self.before is None or self.high is None)
        if uncovered:
            self.notes.append(
                f"{uncovered} 只持仓缺有效价格或持有中计划，未扣其失效风险。剩余预算仅为上界。"
            )
        if not self.paper or self.before is None or self.high is None:
            self.notes.append("缺历史的额度按配置上限估算，实际可承受风险可能更低。")
        self.by_sector = by_sector
        self.sector_rows = []
        for name, value in sorted(by_sector.items(), key=lambda x: -x[1]):
            weight = _pct(value, self.equity) if name not in missing_sectors else None
            self.sector_rows.append(
                dict(
                    name=name,
                    weightPct=weight,
                    marketValue=_amount(value) if weight is not None else None,
                )
            )
            if weight is not None and weight >= s["maxSectorPct"]:
                code = next(c for c, p in self.positions.items() if p["sector"] == name)
                self.warn(
                    "sector/" + name,
                    f"{name} 行业仓位 {weight:.2f}% 达到上限 {s['maxSectorPct']:g}%",
                    code,
                )
        self.exposure = exposure
        self.remaining = self.budget = None
        if self.equity:
            day_base, peak_base = self.before or self.equity, self.high or self.equity
            day_room = _allow(day_base, s["maxDailyLossPct"]) - max(0, day_base - self.equity)
            peak_room = _allow(peak_base, s["maxDrawdownPct"]) - max(0, peak_base - self.equity)
            self.remaining = max(0, min(day_room, peak_room) - exposure)
            self.budget = _allow(self.equity, s["riskPct"])
            if self.remaining == 0:
                self.warn("risk", "剩余风险预算已用尽，请核对持仓失效风险和亏损限额")

    def evaluate(self, plans, *, detailed=True):
        if self.paper:
            self._simulated()
        else:
            self._manual()
        s = self.settings
        self._limits(plans)
        index = self.quote("sh000300")
        market = (
            _pct(index["price"] - index["prev"], index["prev"])
            if price_rules.positive(index.get("prev"))
            else None
        )
        if market is None:
            self.notes.append("缺少同日沪深300或相邻昨收，无法判断大盘风险")
        elif market <= -s["marketDropPct"]:
            self.warn("index", f"沪深300下跌 {-market:.2f}%，达到大盘跌幅阈值 {s['marketDropPct']:g}%")
        total = _pct(self.market, self.equity)
        for label, value, key in (
            ("总仓位", total, "maxTotalPct"),
            ("单日亏损", self.daily, "maxDailyLossPct"),
            ("距峰值回撤", self.drawdown, "maxDrawdownPct"),
        ):
            if value is not None and value >= s[key]:
                self.warn(key, f"{label} {value:.2f}% 达到上限 {s[key]:g}%")
        if self.losses is not None and self.losses >= s["maxLosses"]:
            self.warn("streak", f"连续亏损 {self.losses} 笔，达到上限 {s['maxLosses']} 笔")
        if (
            self.maximum is not None
            and self.maximum >= s["maxDrawdownPct"]
            and self.drawdown < s["maxDrawdownPct"]
        ):
            self.notes.append(f"历史最大回撤 {self.maximum:.2f}% 曾达到阈值，目前已恢复至阈值内。")
        pairs = []
        if detailed:
            codes = sorted(self.positions, key=lambda c: -(self.positions[c]["marketValue"] or 0))[:50]
            if len(codes) < len(self.positions):
                self.notes.append("相关性仅覆盖市值最高的 50 只持仓")
            day = self.day
            if (
                not self.paper
                and self.core.mode == "live"
                and timing.phase(self.clock) in (timing.LIVE, timing.NOON)
            ):
                day = str(trading.previous_session(date.fromisoformat(day)))
            pairs = _pairs(self.db, codes, day)
            if len(pairs) < len(codes) * (len(codes) - 1) // 2:
                self.notes.append(
                    "部分股票对近 60 个交易日内有效共同日收益不足 20 对，或收益无波动，已跳过。"
                )
            for p in pairs:
                if p["corrPct"] >= s["corrPct"]:
                    self.warn(
                        "pair/" + p["a"] + "/" + p["b"],
                        f"{p['a']} 与 {p['b']} 持仓正相关 {p['corrPct']:.1f}%（{p['n']} 对）",
                        p["a"],
                    )
        for plan in plans:
            if plan["status"] == "已结束":
                continue
            c = plan["code"]
            price = self.quote(c).get("price")
            if not price:
                continue
            if price <= plan["stop"]:
                event = "触及失效价"
            elif price >= plan["target"]:
                event = "触及目标价"
            elif plan["status"] == "观察中" and plan["zoneLow"] <= price <= plan["zoneHigh"]:
                event = "进入关注区间，须另核确认条件"
            else:
                continue
            self.warn(
                f"plan/{plan['id']}/{event}", f"{c} {plan['strategy']} {event}，现价 {price:.2f} 元", c
            )
        return dict(
            day=self.day,
            equity=_amount(self.equity),
            cash=_amount(self.cash),
            marketValue=_amount(self.market),
            totalPct=total,
            dailyLossPct=self.daily,
            drawdownPct=self.drawdown,
            maxDrawdownPct=self.maximum,
            losses=self.losses,
            marketPct=market,
            positions=list(self.positions.values()),
            sectors=self.sector_rows,
            pairs=pairs,
            warnings=[e[1] for e in self.events],
            notes=self.notes,
            budget=_amount(self.budget),
            remaining=_amount(self.remaining),
            exposure=_amount(self.exposure),
        )

    def size(self, x, plans):
        code = x.get("code")
        lot, step = execution16.minimum(code), execution16.step(code)
        entry, stop, target = [
            cents(x.get(k), title)
            for k, title in (("entry", "计划价"), ("stop", "失效价"), ("target", "目标价"))
        ]
        if not stop < entry < target:
            raise ValueError("须满足失效价 < 计划价 < 目标价")
        overrides = {k: x[k] for k in ("riskPct", "equity") if k in x and x[k] is not None}
        self.settings = settings(overrides, self.settings)
        risk = self.evaluate(plans, detailed=False)
        if not self.equity or self.cash is None or self.market is None:
            raise ValueError("请先填写总资产并补齐同日持仓报价")
        s = self.settings
        budget = min(self.remaining, self.budget)
        stock = round(self.positions.get(code, {}).get("marketValue", 0) * 100)
        sector = self.industry(code)
        pending = sum(self.pending.values())
        limits = {
            "可用资金": self.cash,
            "总仓位": _allow(self.equity, s["maxTotalPct"]) - self.market - pending,
            "单股仓位": _allow(self.equity, s["maxStockPct"]) - stock - self.pending.get(code, 0),
        }
        warnings = risk["warnings"]
        if sector:
            held = sum(v for c, v in self.pending.items() if self.industry(c) == sector)
            limits["行业仓位"] = _allow(self.equity, s["maxSectorPct"]) - self.by_sector[sector] - held
        if not sector or any(p["sector"] == "未分类" for p in self.positions.values()):
            warnings.append("行业信息不完整，仅约束已知行业敞口")
        if self.partial:
            warnings.append("部分持仓失效风险或历史损失未知，预算为估算上界")

        def estimate(n):
            buy, fee, slip = _trade(entry, n, self.costs, False)
            exit_, fee2, slip2 = _trade(stop, n, self.costs, True)
            return buy, buy - exit_, fee + fee2, slip + slip2

        def blocked(n):
            buy, loss, _, _ = estimate(n)
            reasons = [k for k, v in limits.items() if buy > v]
            if loss > budget:
                reasons.append("账户剩余风险" if self.remaining < self.budget else "单笔风险")
            return reasons

        lo, hi = 0, max(0, min(limits.values()) // entry // step)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if blocked(mid * step):
                hi = mid - 1
            else:
                lo = mid
        qty = lo * step if lo * step >= lot else 0
        if qty:
            buy, loss, fees, slip = estimate(qty)
            if loss >= buy:
                raise ValueError("失效卖出不足以支付税费，无法估算")
            profit = _trade(target, qty, self.costs, True)[0] - buy
            if profit <= 0:
                warnings.append("到达目标价仍不足以覆盖往返交易成本")
        else:
            buy = loss = fees = slip = profit = 0
            warnings.append(f"当前额度不足以买入最少 {lot} 股")
        return dict(
            qty=qty,
            amount=buy / 100,
            fees=fees / 100,
            slippage=slip / 100,
            loss=loss / 100,
            profit=profit / 100,
            rr=round(profit / loss, 2) if loss else None,
            budget=budget / 100,
            remaining=self.remaining / 100,
            weightPct=_pct(buy, self.equity),
            minimum=lot,
            step=step,
            limits=blocked(max(lot, qty + step)),
            warnings=warnings,
            equity=self.equity / 100,
            cash=self.cash / 100,
        )
