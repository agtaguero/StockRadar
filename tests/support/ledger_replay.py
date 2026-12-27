"""按 6.6.2 的合成输入回放，记录成交、持仓、权益、拒单和排名。

输入保留各接口的原单位。输出金额按整数分记录，unitCostYuan 和 flowWan 分别保留元和万元。
沿用各引擎的撮合方法，记录成交前后的余额和持仓，略去随机会话标识及创建时间。
"""

import json
import sqlite3
from contextlib import closing
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.backtest import daily_account as paper16
from radar.backtest import daily_portfolio as portfolio16
from radar.backtest import execution_ledger as ledger47
from radar.backtest import five_sessions as session47
from radar.backtest import lots as lots50
from radar.backtest import minute_engine as engine39
from radar.backtest import portfolio_book as book54
from radar.market import execution as execution16
from radar.market import inputs as research50
from radar.market.store import Store
from radar.portfolio import cash_ledger as ledger37
from radar.research import selection as recommend50
from radar.strategy import factors as factors53


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def canonical_json(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def keep(row, names):
    return {key: row[key] for key in names.split()}


def fen(yuan):
    value = Decimal(str(yuan)) * 100
    require(value == value.to_integral(), f"{yuan} 元不能精确转换成整数分")
    return int(value)


def selected_fen(row, keys, *, raw=False):
    out = {}
    for k in keys.split():
        if row.get(k) is None:
            continue
        if raw:
            require(type(row[k]) is int, f"{k} 应为整数分，实际 {row[k]!r}")
        out[k] = row[k] if raw else fen(row[k])
    return out


def receipt(side, order, *, raw=False):
    """逐项核对费用和现金流。滑点已反映在实际成交价中。"""
    money = selected_fen(
        order, "price open quote amount commission stamp transfer fees slippage cashFlow", raw=raw
    )
    qty = order["qty"]
    if not order.get("ok", True):
        require(not qty and not any(money.values()), "拒单后存在成交股数或金额")
        return dict(ok=False, reason=order["reason"], side=side, qty=qty, **money)
    require(type(qty) is int and qty > 0 and side in {"buy", "sell"}, "成交数量或方向有误")
    expected = dict(
        fees=money["commission"] + money["stamp"] + money["transfer"],
        amount=money["price"] * qty,
        cashFlow=(1 if side == "sell" else -1) * money["amount"] - money["fees"],
        slippage=abs(money["price"] - money.get("open", money.get("quote"))) * qty,
    )
    for field, amount in expected.items():
        require(
            money[field] == amount, f"{side} {qty} 股 {field} 预期 {amount} 分，实际 {money[field]} 分"
        )
    return dict(ok=True, qty=qty, side=side, **money)


def match_orders(inputs):
    """核对逐项手续费、整手与零股限制，以及一分钱的预算差异。"""
    rows = [receipt(x["side"], execution16.match(**x)) for x in inputs]
    require(
        rows[0]["cashFlow"] == -100601 and rows[1]["cashFlow"] == 99349, "首笔买卖的净现金流发生变化"
    )
    require([x["qty"] for x in rows[3:6]] == [100, 200, 0], "相差一分钱的预算没有按原规则限制股数")
    require(rows[-1]["fees"] == 3, "三项费用分别按半分向上取整后应合计 3 分")
    return dict(defaults=execution16.validate_costs(), orders=rows)


def reserved_orders(inputs):
    """在临时资料库中预约、撤单、成交，重开两次并核对冻结资金和每笔入账。"""
    fills = []
    states = []
    expected = inputs["rejected_indexes"]
    real = paper16._fill

    def observe(db, book, order, result):
        before = book["cash"]
        real(db, book, order, result)
        fill = receipt(order["side"], result)
        require(before + fill["cashFlow"] == book["cash"], "预约成交后的现金与成交净额不符")
        pos = book["positions"].get(order["code"], {})
        fills.append(
            dict(
                **fill,
                id=order["id"],
                code=order["code"],
                day=order["target"],
                cash=book["cash"],
                realized=book["realized"],
                held=pos.get("qty", 0),
                sameDay=pos.get("todayQty", 0),
                basis=pos.get("basis", 0),
            )
        )

    with TemporaryDirectory() as temp, patch.object(paper16, "_fill", observe):
        path = Path(temp) / "synthetic.sqlite3"
        db = Store(path)
        try:
            paper16.setup(db.connection)
            for code, rows in inputs["bars"].items():
                db.save_bars(code, rows)
            for i, (action, payload) in enumerate(inputs["actions"]):
                op = action
                if op == "reopen":
                    db.close()
                    db = Store(path)
                    paper16.setup(db.connection)
                    op = "paper16"
                error = ""
                try:
                    r = paper16.request(
                        db.connection, inputs["mode"], op, payload, today=inputs["today"]
                    )
                except ValueError as exc:
                    if i not in expected or "T+1" not in str(exc):
                        raise
                    error = str(exc)
                    r = paper16.request(
                        db.connection, inputs["mode"], "paper16", {}, today=inputs["today"]
                    )
                require((i in expected) == bool(error), "预约拒单与预期不符")
                s = r["summary"]
                money = selected_fen(
                    s, "cash available frozen marketValue equity pnl realized unrealized fees slippage"
                )
                require(
                    money["cash"] == money["available"] + money["frozen"],
                    "可用资金与冻结资金之和不等于现金余额",
                )
                require(
                    money["equity"] == money["cash"] + money["marketValue"],
                    "预约账本权益不等于现金与持仓市值之和",
                )
                require(
                    money["pnl"] == money["realized"] + money["unrealized"],
                    "预约账本总盈亏与已实现、未实现盈亏之和不符",
                )
                state = dict(
                    action=action,
                    day=s["day"],
                    error=error,
                    **money,
                    pending=s["pending"],
                    positions=[
                        dict(
                            **keep(p, "code qty available frozen todayQty"),
                            unitCostYuan=p["cost"],
                            **selected_fen(p, "price pnl marketValue"),
                        )
                        for p in r["positions"]
                    ],
                )
                states.append(state)
                if action == "reopen":
                    require(
                        dict(state, action=states[-2]["action"], error=states[-2]["error"])
                        == states[-2],
                        "重开资料库后预约账本有变化",
                    )
            orders = [
                dict(**keep(o, "id code day target qty status side"), reserved=fen(o["reserved"]))
                for o in r["orders"][::-1]
            ]
            require(len(fills) == len(r["trades"]) == 4, "预约成交应有 4 笔且与存储记录一致")
            for row in r["trades"]:
                recorded = next(f for f in fills if row["id"] == f["id"])
                details = receipt(row["side"], row)
                require(
                    all(recorded[k] == v for k, v in details.items()), "持久化成交与当时的成交明细不符"
                )
            require(
                not db.connection.execute("PRAGMA foreign_key_check").fetchall(), "预约账本存在外键异常"
            )
            require(
                db.connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "预约资料库完整性检查失败",
            )
        finally:
            db.close()
    require([f["side"] for f in fills] == ["buy", "sell", "buy", "sell"], "开盘同批预约未先卖后买")
    require(fills[1]["realized"] == -919, "部分卖出后累计已实现盈亏应为 -919 分")
    return dict(states=states, orders=orders, fills=fills)


def daily_portfolio(inputs):
    """按订单顺序重建现金和持股，独立核对每日收盘权益。"""
    result = portfolio16.run(**inputs)
    cash = fen(inputs["params"]["capital"])
    held = {}
    fills = []
    curve = []
    for mark in result["curve"]:
        day = mark["date"]
        for order in result["orders"]:
            if order["date"] != day:
                continue
            code = order["code"]
            info = receipt(order["side"], order)
            cash += info["cashFlow"]
            if info["ok"]:
                if info["side"] == "buy":
                    require(code not in held, "日线换仓时意外加仓")
                    held[code] = [day, info["qty"]]
                else:
                    opened, qty = held.pop(code)
                    require(day > opened and qty == info["qty"], "日线持仓未在后续交易日整仓卖出")
            require(cash >= 0, "可用现金不足")
            fills.append(
                dict(
                    **info,
                    **keep(order, "date code signalDate score trigger"),
                    cash=cash,
                    held=held.get(code, [None, 0])[1],
                )
            )
        total = sum(fen(inputs["data"]["bars"][k][day]["close"]) * v[1] for k, v in held.items())
        require(
            fen(mark["cash"]) == cash and fen(mark["equity"]) == cash + total,
            "逐日重建的现金或权益与日曲线不符",
        )
        require(mark["positions"] == len(held), "日曲线中的持仓数不符")
        curve.append(
            dict(day=day, cash=cash, equity=cash + total, positions={c: v[1] for c, v in held.items()})
        )
    metrics = result["metrics"]
    require(sum(r["fees"] for r in fills) == fen(metrics["fees"]), "组合费用与逐笔合计不符")
    require(fen(result["trades"][0]["pnl"]) == 46455, "首轮组合交易盈亏应为 46455 分")
    trades = [
        dict(
            **keep(t, "code entryDate exitDate qty holdingDays"),
            **selected_fen(t, "cost pnl entryPrice exitPrice fees slippage"),
        )
        for t in result["trades"]
    ]
    return dict(
        orders=fills,
        trades=trades,
        curve=curve,
        skipped=result["skipped"],
        metrics=selected_fen(metrics, "initial final fees slippage realizedPnl unrealizedPnl"),
    )


def account_statement(inputs):
    """保留交割单原始费用，逐笔核实总成本和当日可卖数量。"""
    invalid = ""
    if inputs.get("invalid"):
        try:
            ledger37.validate(inputs["rows"][:2] + [inputs["invalid"]])
        except ValueError as exc:
            invalid = str(exc)
        require("T+1" in invalid, "应因 T+1 拒绝同日卖出")
    r = ledger37.calculate(inputs["rows"], inputs["until"], inputs["prices"])
    account = ledger37.Ledger()
    entries = []
    for row in sorted(inputs["rows"], key=ledger37.sort_key):
        before = account.cash
        account.apply(row)
        state = account.entries[-1]
        require(before + fen(state["change"]) == account.cash, "逐笔交割后的余额不符")
        entries.append(
            dict(
                **keep(row, "date time code side qty fee gross"),
                **keep(state, "before after"),
                change=fen(state["change"]),
                pnl=fen(state["pnl"]),
                cash=account.cash,
                fees=account.fees,
                realized=account.realized,
                holdings={c: keep(h, "qty basis available") for c, h in account.open.items()},
            )
        )
    require(fen(r["summary"]["cash"]) == account.cash, "逐笔现金余额与交割单汇总不符")
    require(fen(r["summary"]["realized"]) == account.realized, "累计已实现盈亏与交割单汇总不符")
    return dict(
        invalid=invalid,
        entries=entries,
        curve=[dict(day=v["day"], **selected_fen(v, "cash equity fees pnl flow")) for v in r["curve"]],
        summary=selected_fen(r["summary"], "cash equity flow realized fees pnl"),
    )


def minute_orders(inputs):
    """记录每次实际尝试的可卖股数、成交上限、现金与收盘待办。"""
    engine = engine39.Engine(inputs["params"])
    fills = []
    close = []
    actual = engine.order

    def observe(row, i, prior):
        count = len(engine.orders)
        before = engine.cash
        actual(row, i, prior)
        if len(engine.orders) == count:
            return
        o = engine.orders[-1]
        out = receipt(o["side"], o)
        require(before + out["cashFlow"] == engine.cash, "分钟成交后的现金与成交净额不符")
        fills.append(
            dict(
                **out,
                **keep(o, "created time wanted partial"),
                capacity=o.get("capacity"),
                cash=engine.cash,
                held=engine.qty,
                available=engine.available,
            )
        )

    with patch.object(engine, "order", observe):
        for i, (day, rows, prior) in enumerate(inputs["days"]):
            engine.day(i, day, rows, prior)
            close.append(
                dict(
                    day=day,
                    held=engine.qty,
                    available=engine.available,
                    cash=engine.cash,
                    pending=(engine.pending or {}).get("side"),
                    frozen=engine.frozen,
                )
            )
    report = engine.report()
    require(len(fills) == len(report["orders"]), "分钟委托记录不完整")
    require(
        report["signals"][1]["deferred"] and fills[2]["partial"] and fills[2]["qty"] == 200,
        "延期止损后应分笔卖出，第一笔为 200 股",
    )
    require(fen(report["trades"][0]["pnl"]) == engine.cash - engine.start, "分钟交易盈亏与余额变动不符")
    return dict(
        signals=[keep(v, "created side deferred") for v in report["signals"]],
        orders=fills,
        closings=close,
        totals=selected_fen(report["totals"], "cash fees equity slippage"),
    )


def samples(rows):
    return {row["code"]: factors53.Sample(**row) for row in rows}


def strategy_book(inputs):
    """在真实成交前后取快照，分别记录送股冻结和股息应收。"""
    book = book54.Book(inputs["spec"], inputs["events"])
    fills = []
    states = []
    actual = book._fill

    def observe(day, row, req, sold):
        before = book.cash
        order = actual(day, row, req, sold)
        out = receipt(req["side"], order)
        require(before + out["cashFlow"] == book.cash, "策略成交后的现金与成交净额不符")
        lot = book.lots.get(req["code"])
        fills.append(
            dict(
                **out,
                day=day,
                code=req["code"],
                requested=req.get("qty"),
                signal=book.day,
                cash=book.cash,
                held=lot.quantity if lot else 0,
                cost=lot.cost if lot else 0,
                frozen=lot.frozen if lot else 0,
                available=lot.snapshot(day)["available"] if lot else 0,
            )
        )
        return order

    with patch.object(book, "_fill", observe):
        for row in inputs["days"]:
            day = row["day"]
            bars = samples(row["rows"])
            book.open(day, bars)
            book.close(day, bars)
            book.place(row["orders"])
            lots = [
                dict(
                    **keep(p, "code qty available frozen"),
                    **selected_fen(p, "price value pnl dividends"),
                )
                for p in book.snapshot()
            ]
            require(
                book.equity == book.cash + sum(p["value"] for p in lots) + book.rights.receivable,
                "策略权益与现金、市值及应收股息之和不符",
            )
            states.append(
                dict(
                    day=day,
                    cash=book.cash,
                    equity=book.equity,
                    positions=lots,
                    receivable=book.rights.receivable,
                )
            )
    r = book.result()
    require(len(r["orders"]) == len(fills), "策略委托记录不完整")
    metrics = r["metrics"]
    require(sum(x["fees"] for x in fills) == fen(metrics["fees"]), "策略费用与逐笔合计不符")
    return dict(
        orders=fills,
        curve=states,
        metrics=selected_fen(metrics, "capital ending pnl fees slippage"),
        trades=[dict(**keep(t, "entry exit code qty partial"), pnl=fen(t["pnl"])) for t in r["trades"]],
    )


def factor_ranking(inputs):
    result = factors53.rank(samples(inputs["rows"]), inputs["spec"], detail=True)
    require(sum(1 for q in result if q["picked"]) == 2, "因子排序应选出 2 只")
    return [keep(v, "code rank score coverage eligible missing picked reason parts") for v in result]


def recommendations(inputs):
    rejected = {}
    trace = {k: {} for k in recommend50.METHODS}
    pool, summary = recommend50.universe(
        {q["code"]: q for q in inputs["quotes"]},
        inputs["cfg"],
        set(inputs["blocked"]),
        inputs["halted"],
        declined=rejected,
    )
    tech = {c: research50.chart_data(series, inputs["day"]) for c, series in inputs["series"].items()}
    result = recommend50.select(pool, tech, inputs["finance"], inputs["flows"], trace=trace)
    require(
        set(result) == {"short", "swing", "long"} and all(v["total"] for v in result.values()),
        "短线、波段、长线三组均应有结果",
    )
    groups = {}
    for k, rows in result.items():
        picks = []
        for q in rows["picks"]:
            fields = keep(q, "code grade change breakdown time flowWan flowDay")
            fields["priceFen"] = fen(q["price"])
            for key in ("seriesDay", "depth", "reportDay", "notice"):
                if key in q:
                    fields[key] = q[key]
            picks.append(fields)
        groups[k] = dict(total=rows["total"], picks=picks)
    return dict(eligible=list(pool), declined=rejected, counts=summary, trace=trace, groups=groups)


def tick_record(row):
    fill = receipt({"买入": "buy", "卖出": "sell"}[row["side"]], row, raw=True)
    return dict(**fill, **keep(row, "code time cash pnl"))


def mark_book(book, capital):
    state = ledger47.summary(book, capital)
    account = keep(state, "cash equity market pnl realized floating fees slippage count exits")
    require(
        account["equity"] - capital == account["realized"] + account["floating"],
        "权益变化与已实现、浮动盈亏之和不符",
    )
    require(
        account["cash"] == capital + sum(t["cashFlow"] for t in book["trades"]),
        "现金余额与初始资金及净现金流之和不符",
    )
    require(account["fees"] == sum(t["fees"] for t in book["trades"]), "费用与逐笔合计不符")
    market = sum(p["qty"] * p["mark"] for p in book["holdings"].values())
    require(
        market == state["market"] == state["equity"] - state["cash"], "按报价计算的持仓市值与账本不符"
    )
    return account


def local_session(inputs):
    """按买入日推算可卖数量，核对两套独立排名账本的成交和拦截记录。"""
    s = session47.new(inputs["options"], inputs["codes"], datetime.fromisoformat(inputs["start"]))
    s["models"] = inputs["models"]
    capital = s["config"]["capital"] * 100
    records = {key: dict(ticks=[], trades=[]) for key in ledger47.BOOKS}
    for stamp, rows in inputs["observations"]:
        session47.observe(s, datetime.fromisoformat(stamp), rows)
        for key, out in records.items():
            book = s[key]
            point = mark_book(book, capital)
            holdings = {
                c: dict(
                    **keep(p, "qty mark cost entry opened"),
                    sellableByDate=p["qty"] if p["opened"][:10] < stamp[:10] else 0,
                )
                for c, p in book["holdings"].items()
            }
            blocked = [v for v in book["blocks"].values() if v["time"] == stamp]
            out["ticks"].append(dict(at=stamp, **point, holdings=holdings, blocked=blocked))
    for key, out in records.items():
        cash = capital
        qty = {}
        for t in s[key]["trades"]:
            r = tick_record(t)
            code = r["code"]
            cash += r["cashFlow"]
            require(cash == r["cash"] and cash >= 0, "盘中逐笔现金余额异常")
            if r["side"] == "buy":
                require(code not in qty, "盘中整仓交易出现加仓")
                qty[code] = [r["time"][:10], r["qty"]]
            else:
                day, number = qty.pop(code)
                require(number == r["qty"] and day < r["time"][:10], "盘中持仓未在后续交易日整仓卖出")
            out["trades"].append(
                dict(**r, signal=t["signal"], reason=t["reason"], held=qty.get(code, [None, 0])[1])
            )
        require(
            len(out["trades"]) == 3 and "T+1" in out["ticks"][1]["blocked"][0]["reason"],
            "本地账本应有 3 笔成交并触发 T+1 拦截",
        )
    return records


def staged_trade(trade, day):
    """卖出时按原批次独立核对分配费用、成本、盈亏和可卖日期。"""
    record = tick_record(trade)
    require(trade["time"] > trade["decided"] >= trade["sample"], "决策、采样与成交顺序异常")
    record.update(keep(trade, "decision decided sample beforeQty afterQty sellableAfter"))
    record["proposalFen"] = fen(trade["proposal"])
    if "allocations" in trade:
        parts = [keep(x, "decision opened qty cost fees pnl split") for x in trade["allocations"]]
        require(all(a["opened"][:10] < day for a in parts), "卖出了当日买入的批次")
        for field in ("fees", "pnl", "qty"):
            total = sum(a[field] for a in parts)
            require(
                total == trade[field],
                f"{trade['time']} {field} 各批次合计 {total}，成交记录 {trade[field]}",
            )
        require(sum(a["cost"] for a in parts) == trade["invested"], "各批次成本之和与卖出成本不符")
        record.update(invested=trade["invested"], allocations=parts)
    return record


def staged_position(position, day):
    available = lots50.available(position, day)
    batches = [keep(b, "decision qty cost opened") for b in position["lots"]]
    require(sum(b["qty"] for b in batches) == position["qty"], "各批次股数之和与持仓股数不符")
    require(sum(b["cost"] for b in batches) == position["cost"], "各批次成本之和与持仓成本不符")
    require(sum(b["qty"] for b in batches if b["opened"][:10] < day) == available, "可卖股数不符")
    return dict(**keep(position, "qty cost mark"), available=available, lots=batches)


def cloud_session(inputs):
    """仅使用固定的模型答复和后续报价。中途暂停，读回已保存的账本再继续。"""
    now = datetime.fromisoformat
    s = paper50.new(inputs["config"], {}, now(inputs["start"]))
    capital = s["config"]["capital"] * 100
    states = []
    fills = []
    refused = []
    closes = []
    with closing(sqlite3.connect(":memory:")) as db:
        audit50.setup(db)
        for step in inputs["actions"]:
            at = step["at"]
            t = now(at)
            before = len(s["book"]["trades"])
            action = step["kind"]
            if action == "decision":
                c = step["code"]
                p = pilot50.decision_message(s, {c: step["proposal"]}, t, {})
                plan = decision_protocol.parse(canonical_json(step["response"]), "decide", p)
                s["serial"] += 1
                paper50.accept(
                    s, plan, p, now(step["accepted"]), sources={c: step["proposal"]["source"]}
                )
                require(len(s["book"]["trades"]) == before, "决策时已提前成交")
                paper50.mark(s, now(step["at_mark"]), step["quotes"])
                require(not s["pending"], "后续报价到达后仍有未处理指令")
                if len(s["book"]["trades"]) == before:
                    rejected = [x for x in s.get("_events", []) if x["kind"] == "reject"][-1]
                    require(rejected["order"]["number"] == s["serial"], "拒单与决策编号不符")
                    refused.append(
                        dict(
                            number=s["serial"],
                            time=rejected["time"],
                            reason=rejected["text"],
                            qty=plan["orders"][0]["sellQty"],
                        )
                    )
                else:
                    fills.append(staged_trade(s["book"]["trades"][-1], at[:10]))
            elif action == "close":
                paper50.mark(s, t, step["quotes"])
                paper50.roll(s, t, confirmed=True)
                day = s["daily"][-1]
                require(
                    day["day"] == at[:10] and len(s["book"]["trades"]) == before,
                    "收盘日期不符或收盘估值时出现成交",
                )
                closes.append(
                    keep(day, "day change pnl cash held fees equity costs buys sells rejected")
                )
            elif action == "reload":
                paper50.control(s, "pause", t)
                audit50.save(db, s)
                book = deepcopy(s["book"])
                s = audit50.read(db, s["id"])
                require(s["book"] == book, "暂停并读回资料库后账本有变化")
                paper50.control(s, "resume", now(step["resume"]))
            else:
                raise ValueError(action)
            account = mark_book(s["book"], capital)
            pos = {c: staged_position(p, at[:10]) for c, p in s["book"]["holdings"].items()}
            when = step.get("at_mark", step.get("resume", at))
            states.append(dict(at=when, kind=action, **account, holdings=pos))
    require(
        len(fills) == 9 and len(closes) == 5 and len(refused) == 4,
        "五日账本应有 9 笔成交、4 次拒单和 5 次收盘",
    )
    require(
        [p["qty"] for p in fills[4]["allocations"]] == [700, 200], "合并卖出应分别结转 700 和 200 股"
    )
    require(s["status"] == "finished" and s["weekly"]["days"] == 5, "五日交易未按期结算")
    require(sum(v["change"] for v in closes) == states[-1]["pnl"], "每日权益变化之和与期末盈亏不符")
    require(
        sum(t["pnl"] for t in s["weekly"]["attribution"]) == states[-1]["pnl"],
        "个股盈亏之和与期末盈亏不符",
    )
    return dict(
        states=states,
        trades=fills,
        rejected=refused,
        daily=closes,
        week=keep(s["weekly"]["result"], "cash fees equity realized floating pnl exits"),
    )
