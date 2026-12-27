"""Accounting and local attribution from the frozen simulation ledger, independent of any LLM."""

from collections import defaultdict

from radar.backtest import execution_ledger

MODELS = {"blend": "机器学习 + 多因子", "ridge": "岭回归"}
POOLS = {"sample": "内置样本", "watch": "自选股", "manual": "指定代码"}


def money(cents):
    return f"{cents / 100:,.2f} 元"


def benchmark(state):
    idx = state["index"]
    return round((idx["mark"] / idx["start"] - 1) * 100, 4) if idx else None


def snapshot(state):
    capital = state["config"]["capital"] * 100
    return {k: execution_ledger.summary(state[k], capital) for k in execution_ledger.BOOKS}


def daily(state, day):
    books = snapshot(state)
    prev = state["daily"][-1] if state["daily"] else None
    cov = state["coverage"][day]
    for key, book in books.items():
        trades = [t for t in state[key]["trades"] if t["time"][:10] == day]
        book.update(
            change=book["pnl"] - (prev[key]["pnl"] if prev else 0),
            bought=sum(t["side"] == "买入" for t in trades),
            sold=sum(t["side"] == "卖出" for t in trades),
            costs=sum(t["fees"] for t in trades),
            old=sorted(set(state[key]["holdings"]) - set(cov["closes"])),
            positions=len(state[key]["holdings"]),
        )
    notes = []
    if not cov["ticks"]:
        notes.append("全天无有效盘中报价，未补单")
    elif len(cov["seen"]) < len(state["config"]["codes"]):
        notes.append(f"仅 {len(cov['seen'])} 只收到有效快照")
    partial = False
    if cov["ticks"] and not state["demo"]:
        if cov["first"][11:] > "09:33:00":
            notes.append(f"首次有效采样在 {cov['first'][11:]}，未覆盖开盘时段")
            partial = True
        if cov["last"][11:] < "14:54:00":
            notes.append(f"末次有效采样在 {cov['last'][11:]}，未覆盖连续竞价尾段")
            partial = True
    if cov["errors"] or cov["gaps"]:
        notes.append(f"行情请求失败 {cov['errors']} 次，盘中采样间断超过 3 分钟 {cov['gaps']} 次")
    for key, label in (("ai", "主组合"), ("factor", "对照")):
        books[key]["noExit"] = []
        if day == state["dates"][-1]:
            missed = sorted(set(state[key]["holdings"]) - set(cov["exitQuotes"]))
            books[key]["noExit"] = missed
            if missed:
                notes.append(f"{label} {len(missed)} 只持仓在 14:50–14:57 缺有效卖出报价")
        if books[key]["old"]:
            notes.append(f"{label} {len(books[key]['old'])} 只未确认收盘，沿用最后估值")
    if state["index"].get("asof", "") < day + " 15:00:00":
        notes.append("沪深 300 缺确认收盘")
    ai = books["ai"]
    narrative = f"当日盈亏 {money(ai['change'])}，买入 {ai['bought']} 笔，卖出 {ai['sold']} 笔，费用 {money(ai['costs'])}。"
    return dict(
        day=day,
        index=benchmark(state),
        indexTime=state["index"].get("asof", ""),
        seen=len(cov["seen"]),
        frames=cov["frames"],
        partial=partial,
        notes=notes,
        narrative=narrative,
        **books,
    )


def _attribution(book):
    groups = defaultdict(lambda: dict(count=0, pnl=0))
    for t in book["trades"]:
        if t["side"] == "卖出":
            reason = next(
                (s for s in ("止损", "止盈", "持有满", "第五日") if t["reason"].startswith(s)), "其他"
            )
            name = {"持有满": "持有期满", "第五日": "期末退出"}.get(reason, reason)
            groups[name]["count"] += 1
            groups[name]["pnl"] += t["pnl"]
    return [dict(reason=name, **values) for name, values in groups.items()]


def weekly(state):
    books = snapshot(state)
    ai = books["ai"]
    idx = benchmark(state)
    index = state["index"]
    finished = state["status"] == "finished"
    days = state["daily"]
    active = sum(bool(c["frames"]) for c in state["coverage"].values())
    gaps = sum(c["gaps"] for c in state["coverage"].values())
    partial = sum(d["partial"] for d in days)
    unconfirmed = sum(bool(d["ai"]["old"] or d["factor"]["old"]) for d in days)
    models = [m["stats"] for m in state["models"].values() if m.get("stats")]
    weak = sum(v["mae"] >= v["baseline"] for v in models)
    lead = round(ai["rate"] - books["factor"]["rate"], 4)
    notes = []
    findings = []
    if not finished:
        notes.append("提前结束，按最后可用报价估值，未模拟期末平仓。")
    if active < len(days) or gaps:
        notes.append(
            f"{active} 天收到盘中报价，采样间断超过 3 分钟 {gaps} 次。未观察的时段不补单，先核对网络和托盘运行时间。"
        )
    if unconfirmed:
        notes.append(f"{unconfirmed} 天有持仓未获确认收盘，收益含旧估值。")
    if partial:
        notes.append(f"{partial} 天缺少开盘或连续竞价尾段采样，详见逐日复盘。")
    if finished and days and (days[-1]["ai"]["noExit"] or days[-1]["factor"]["noExit"]):
        notes.append("期末有持仓在卖出窗口缺少有效报价，收盘价只用于估值。")
    if state["frozen"]:
        notes.append("遇到疑似公司行为，部分持仓冻结。需核对除权、派息与数量变化。")
    if state["ai"]["holdings"] or state["factor"]["holdings"]:
        notes.append(
            f"主组合剩余 {len(state['ai']['holdings'])} 只，对照剩余 {len(state['factor']['holdings'])} 只。浮盈亏未扣未来退出成本，归档后不再交易。"
        )
    if not index:
        notes.append("缺少沪深 300 盘中起点，未计算指数收益。")
    elif index["since"][:10] != state["dates"][0] or (
        finished and index["asof"] < state["dates"][-1] + " 15:00:00"
    ):
        notes.append("指数区间不完整，只列可用区间涨跌，不计算相对指数的超额收益。")
    aligned = bool(
        index
        and finished
        and index["since"][:10] == state["dates"][0]
        and index["asof"] >= state["dates"][-1] + " 15:00:00"
    )
    if not ai["count"]:
        findings.append("主组合没有成交。核对有效日线、报价覆盖、评分门槛及每个仓位能否买足最低股数。")
    else:
        findings.append(
            f"与同额多因子组合相比，主组合收益相差 {lead:+.2f} 个百分点。"
            + (
                "下一轮重点比较选股次序与交易成本。"
                if lead < 0
                else "建议保持参数不变，跨周检验差异是否稳定。"
            )
        )
        cost = ai["fees"] + ai["slippage"]
        findings.append(
            f"双边费用与估算滑点共 {money(cost)}，已计入盈亏。"
            + (
                "毛收益未覆盖成本，可在对照实验中降低换手。"
                if -cost < ai["pnl"] <= 0
                else "按逐笔记录核查交易频次。"
            )
        )
    if ai["wins"] and ai["losses"]:
        line = f"盈利 {ai['wins']} 笔合计 {money(ai['positive'])}，亏损 {ai['losses']} 笔合计 {money(-ai['negative'])}。"
        if ai["winRate"] > 50 and ai["realized"] < 0:
            line += "虽然超过半数平仓盈利，但盈利总额未覆盖亏损。下一轮检验单笔风险和止损延迟。"
        findings.append(line)
    groups = _attribution(state["ai"])
    if groups:
        worst = min(groups, key=lambda r: r["pnl"])
        if worst["pnl"] < 0:
            findings.append(
                f"净亏最多的退出原因是{worst['reason']}，{worst['count']} 笔合计 {money(worst['pnl'])}。回看买入时的评分和实际退出时点。"
            )
    if not models:
        notes.append("没有完成有效训练，不能评价模型。")
    elif weak:
        findings.append(
            f"{len(models)} 次滚动验证中有 {weak} 次平均绝对误差未优于零涨跌基线。先扩大独立样本，不据一周结果加仓。"
        )
    else:
        findings.append("本轮滚动验证的误差低于零涨跌基线。各窗口会重叠，仍需独立时段验证。")
    return dict(
        title="五日策略复盘" if finished else "提前结束复盘",
        index=idx,
        lead=lead,
        excess=round(ai["rate"] - idx, 4) if aligned else None,
        active=active,
        notes=notes,
        findings=findings,
        groups=groups,
        **books,
    )


def report(state, *, detailed=False):
    """The assistant receives only aggregate evidence. The offline export also includes individual fills."""
    cfg = state["config"]
    week = state.get("weekly")
    day = state["clock"][:10]
    facts, sections = [], []

    def section(title):
        sections.append(dict(title=title, items=[]))

    def item(label, value, source="独立虚拟账本", stamp=day, note=""):
        ref = f"E{len(facts) + 1}"
        facts.append(dict(id=ref, label=label, value=str(value), source=source, day=stamp))
        sections[-1]["items"].append(dict(label=label, value=str(value), note=note, ref=ref))

    section("模拟设置")
    item(
        "运行计划",
        f"{state['dates'][0]} 至 {state['dates'][-1]} · {MODELS[cfg['strategy']]} · {POOLS[cfg['pool']]} {len(cfg['codes'])} 只",
    )
    item(
        "持仓约束",
        f"本金 {cfg['capital']} 元，最多 {cfg['slots']} 只，持有 {cfg['hold']} 日，止损 {cfg['stop']}%，止盈 {cfg['take']}%",
    )
    section("收益与风险")
    for key, label in (("ai", "主组合"), ("factor", "多因子对照")):
        book = execution_ledger.summary(state[key], cfg["capital"] * 100)
        item(
            label,
            f"权益 {money(book['equity'])}，净盈亏 {money(book['pnl'])}，收益率 {book['rate']:+.2f}%，最大回撤 {book['drawdown']:.2f}%",
        )
        item(
            label + "明细",
            f"已实现 {money(book['realized'])}，浮动 {money(book['floating'])}，费用 {money(book['fees'])}，滑点 {money(book['slippage'])}，平仓 {book['exits']} 笔，盈利 {book['wins']} 笔",
        )
    if idx := state["index"]:
        item("沪深 300", f"{idx['since']} 至 {idx['asof']}，{benchmark(state):+.2f}%", idx["source"])
    if week:
        section("归因与复盘")
        for key, label in (("meanWin", "平均盈利"), ("meanLoss", "平均亏损"), ("worst", "最大单笔亏损")):
            value = week["ai"][key]
            item(label, money(value) if value is not None else "无对应平仓记录")
        for group in week["groups"]:
            item(group["reason"], f"{group['count']} 笔，净盈亏 {money(group['pnl'])}")
        for line in week["findings"]:
            item("观察与建议", line)
    section("逐日核对")
    for d in state["daily"]:
        item(
            d["day"],
            d["narrative"]
            + f"权益 {money(d['ai']['equity'])}，盘中 {d['frames']} 次有效采样。"
            + "；".join(d["notes"]),
            stamp=d["day"],
        )
    section("滚动验证")
    for dt, m in state["models"].items():
        if stats := m.get("stats"):
            item(
                m["version"],
                f"截至 {m['cutoff']}，共 {m['size']} 条，验证 {stats['validation']} 条，方向命中 {stats['hit']}%，平均绝对误差 {stats['mae']} 个百分点，零涨跌基线 {stats['baseline']} 个百分点",
                "历史未复权日线",
                dt,
            )
    if detailed:
        section("股票池与状态")
        item("代码", " ".join(cfg["codes"]))
        for e in state["events"]:
            item(e["time"], e["text"])
        for key, label in (("ai", "主组合"), ("factor", "多因子对照")):
            section(label + " · 逐笔模拟成交")
            for t in state[key]["trades"]:
                pnl = "" if t["pnl"] is None else "，净盈亏 " + money(t["pnl"])
                item(
                    t["time"] + " " + t["code"] + " " + t["side"],
                    f"{t['qty']} 股 × {t['price'] / 100:.2f}，报价 {t['quote'] / 100:.2f}，佣金 {t['commission'] / 100:.2f}，过户费 {t['transfer'] / 100:.2f}，印花税 {t['stamp'] / 100:.2f}，滑点 {t['slippage'] / 100:.2f}，余额 {money(t['cash'])}{pnl}",
                    t["source"],
                    t["time"][:10],
                    t["reason"],
                )
            for p in state[key]["holdings"].values():
                item(
                    "未平仓 " + p["code"],
                    f"{p['qty']} 股，浮动 {money(p['qty'] * p['mark'] - p['cost'])}，估值时间 {p['asof']} "
                    + p.get("trigger", ""),
                )
            for b in state[key]["blocks"].values():
                item("当日最近受限 " + b["code"], b["time"] + " " + b["reason"])
    warnings = [
        "虚拟资金，未发送真实订单。模拟结果不代表未来表现。",
        "未模拟盘口排队与分红送转，回撤按有效采样估计。",
    ]
    if state["demo"]:
        warnings.insert(0, "合成演示数据，不代表真实行情。")
    return dict(
        title="AI 自动交易 · " + (week["title"] if week else "阶段报告"),
        kind="diary",
        day=day,
        subtitle="独立模拟账户 · 北京时间",
        created=state["clock"],
        mode="demo" if state["demo"] else "live",
        sections=sections,
        facts=facts,
        warnings=warnings + (week["notes"] if week else ["尚未结束，仅供阶段核对。"]),
    )
