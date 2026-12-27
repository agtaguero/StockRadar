"""Offline export of archived cloud experiments. No API settings, raw prompts or personal library."""

import json
import re
import unicodedata

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import decision_protocol
from radar.ai import equity_curve as trace50
from radar.ai import position_evidence as thesis50
from radar.ai import selection_review as score50
from radar.backtest.review import money
from radar.portfolio import trade_impact as impact50
from radar.research import screen_comparison as contrast50


def _clean(text):
    value = " ".join(str(text).split())
    value = "".join(c for c in value if not unicodedata.category(c).startswith("C"))
    value = re.sub(r"(?:https?://|sk-)[^\s]+", "〔已隐藏〕", value, flags=re.I)
    return value.translate(str.maketrans("<>[]\x60", "＜＞［］｀"))


def _pct(n, suffix="%"):
    return f"{n:+.2f}{suffix}" if n is not None else "缺数据"


def _proof(row):
    entries = []
    for e in row["evidence"]:
        line = f"{e['label']} {e['value']}"
        if at := e.get("asof"):
            line += " · " + at
        if reference := e.get("reference"):
            line += " · " + reference
        if published := e.get("published"):
            line += " 披露 " + published
        if peers := e.get("comparison"):
            line += f" · {peers['group']}另 {peers['count']} 只，中位数 {peers['median']}，{peers['below']} 只更低，{peers['equal']} 只相同"
        entries.append(line)
    return "；".join(entries)


def _compare(c):
    def label(k):
        g = c[k]
        return f"{g['count']}/{g['total']} 只，{_pct(g['rate']) if g['total'] else '无样本'}"

    diff = _pct(c["difference"], " 个百分点") if c["difference"] is not None else "不比较"
    return f"判断 #{c['number']} · 买入意向 {label('buy')}，未选 {label('other')}，差值 {diff}"


def _impact(section, item, days):
    section("当天操作与不交易对照")
    item("范围", impact50.RULE)

    def terms(r):
        return f"方向 {money(r['direction'])}，等待 {money(r['wait'])}，滑点 {money(r['slip'])}，费用 {money(r['expenses'])}"

    total = impact50.summarize(days)
    head = f"完成核对 {total['valid']} / {total['days']} 天，其中 {total['active']} 天有成交"
    if total["net"] is not None:
        item(
            head,
            f"逐日操作差额合计 {money(total['net'])}，其中 {total['improved']} 天改善",
            terms(total),
        )
    else:
        item(head, "没有成交或存在缺项，不给出合计")
    for day in days:
        d = day["day"]
        data = day.get("impact")
        if not data:
            item(d, "缺开盘账本，无法比较")
            continue
        if data["issue"]:
            item(d, "不计当日操作差额", data["issue"])
        else:
            status = "原持仓变动" + ("（期初含估值）" if data.get("estimate") else "")
            item(
                d + (" · 无成交" if not data["count"] else ""),
                f"不交易权益 {money(data['baseline'])}，实际权益 {money(day['equity'])}，操作差额 {money(data['net'])}",
                f"{status} {money(data['carry'])}，当日盈亏 {money(day['change'])}",
            )
        for r in data["rows"]:
            label = f"判断 #{r['decision']} · {r['code']} {r['name']} {r['side']} {r['qty']} 股"
            if r["issue"]:
                item(label, "不计差额", r["issue"])
                continue
            pnl = f"，卖出已实现盈亏 {money(r['pnl'])}" if r["pnl"] is not None else ""
            q = r["close"]
            item(label, f"当日操作差额 {money(r['net'])}{pnl}", terms(r))
            item(
                "决策样本",
                f"{r['sample']} · {money(r['proposal'])} {r['sampleSource']}",
                "收到判断 " + r["decided"],
            )
            item(
                "成交依据",
                f"{r['time']} · 报价 {money(r['quote'])}，成交价 {money(r['price'])}",
                r["source"],
            )
            item("收盘依据", f"{q['time']} · {money(q['price'])}", q["source"])


def report(db, key):
    if key is None:
        raise ValueError("请先选择一轮模拟")
    s = audit50.read(db, key)
    if s["status"] not in ("finished", "ended") or not s["weekly"]:
        raise ValueError("请在实验结算或提前结束后导出")
    cfg, model, w = s["config"], s["model"], s["weekly"]
    r = paper50.summary(s)
    if w["result"] != r:
        raise ValueError("周报与账本不一致，请检查本地数据")
    sections = []
    facts = []

    def section(title):
        sections.append(dict(title=title, items=[]))

    def item(label, value, note=""):
        sections[-1]["items"].append(dict(label=_clean(label), value=_clean(value), note=_clean(note)))

    section("实验条件")
    item("云端模型", f"{model.get('providerName', '')} · {model.get('model', '')}")
    item(
        "计划", f"{s['dates'][0]} 至 {s['dates'][-1]}，实际已结算 {w['days']} 天，记录截止 {s['clock']}"
    )
    item(
        "模拟约束",
        f"起始 {cfg['capital']:,} 元，最多 {cfg['slots']} 只，单只上限 {cfg['maxPct']}%，当日买入次日方可卖出",
    )
    if cfg.get("rebalance"):
        item(
            "分批调仓",
            "可追加或减仓，按先买先卖分摊含费成本，单次卖出费用按股数分摊。胜率按卖出成交笔数统计。",
        )
    item(
        "每日上限",
        f"最多 {cfg['requests']} 次请求，{cfg['scans']} 轮全市场初选，单批最多 {cfg['batch']} 只，最短间隔 {cfg.get('requestGap', 11)} 秒",
    )
    item(
        "初选要求",
        "沪深清单至少 5,000 只，合格至少八成"
        + ("，且合格至少 5,000 只" if cfg.get("strictCoverage") else ""),
    )
    t = w["totals"]
    item(
        "审计",
        f"预留 {t['calls']} 次请求，{t['errors']} 次异常，{t['decisions']} 次决策，{t['waits']} 次观望，{t['orders']} 笔委托，{t['rejected']} 笔未执行",
    )
    if cfg.get("priceReview"):
        item(
            "观察价位",
            f"预留提前复查 {t.get('advanced', 0)} 次，已含在请求总数内",
            "只在连续两次有效报价满足后询问模型，观察价位不能直接成交",
        )
    item("申请输出上限", f"每次最多 {cfg.get('outputLimit', 2048):,} token，部分模型含推理用量")
    if cfg.get("tokenLimit"):
        item("每日用量停止线", f"{cfg['tokenLimit']:,} token，收到服务用量后检查，单次请求可能超出")
    if t.get("reports"):
        item(
            "服务商用量",
            f"输入 {t['inputTokens']:,}，输出 {t['outputTokens']:,} token，涵盖 {t['reports']} / {t['calls']} 次请求",
            "缺少用量的请求未计，实际以服务商账单为准",
        )
    elif t["calls"]:
        item("服务商用量", "未收到可核对的用量，请查看账号账单")
    section("收益与风险")
    item("模拟权益", f"{money(r['equity'])}，现金 {money(r['cash'])}，市值 {money(r['market'])}")
    item("净盈亏", f"{money(r['pnl'])}，已实现 {money(r['realized'])}，浮动 {money(r['floating'])}")
    item(
        "收益率",
        f"{_pct(r['rate'])}，最大回撤 {r['drawdown']:.2f}%，沪深 300 {_pct(r['benchmark'])}，超额 {_pct(r['excess'], ' 个百分点')}",
    )
    if worst := trace50.extrema(s):
        start = worst["start"] or ("初始资金" if worst["initial"] else "高点时刻未记录")
        item(
            "最大回撤区间",
            f"{start}（{money(worst['peakValue'])}）至 {worst['end']}（{money(worst['lowValue'])}），"
            f"减少 {money(worst['drop'])}，回撤 {worst['rate']:.4f}%",
            "按实际采样估值" + ("，端点包含沿用价格" if worst["carried"] else ""),
        )
    if idx := s["index"]:
        item(
            "基准区间",
            f"{idx['since']} 至 {idx['asof']}，{idx['start']} 至 {idx['mark']} 点",
            idx["source"],
        )
    item(
        "成交",
        f"{r['count']} 笔，卖出 {r['exits']} 笔，{r['wins']} 胜 {r['losses']} 负，费用 {money(r['fees'])}，滑点 {money(r['slippage'])}",
    )
    for note in w["notes"]:
        item("观察", note)
    if w.get("checks"):
        section("这个实验能说明什么")
        for check in w["checks"]:
            item(check["title"], check["answer"], check["detail"])
    section("逐日结算")
    if not s["daily"]:
        item("无结算", "本轮在首日结算前结束")
    for d in s["daily"]:
        item(
            d["day"],
            f"当日 {money(d['change'])}，权益 {money(d['equity'])}，累计 {_pct(d['rate'])}，沪深 300 累计 {_pct(d['benchmark'])}，买 {d['buys']} 卖 {d['sells']} 笔，费用 {money(d['costs'])}",
        )
        item(
            "盘中覆盖",
            f"{d['first'] or '无'} 至 {d['last'] or '无'}，{d['frames']} 次采样，最多完成 {d['maxSeen']} 只初选，{d['decisions']} 次决策",
            "。".join(d["notes"]),
        )
        if (scan := d.get("marketReview")) and "quoted" in scan:
            item(
                "最后一次全市场快照",
                f"清单 {scan['listed']:,} 只，实收 {scan['quoted']:,} 只，合格 {scan['valid']:,} 只，模型已答复 {scan['seen']:,} 只",
                "各板块均分，按日轮换" if scan.get("distribution") else "",
            )
        if d.get("choice"):
            item("首次判断", _compare(d["choice"]))
    if s["daily"]:
        _impact(section, item, s["daily"])
    if w["attribution"]:
        section("个股贡献")
        for row in w["attribution"]:
            item(
                row["code"] + " " + row["name"],
                f"贡献 {money(row['pnl'])}，已实现 {money(row['realized'])}，浮动 {money(row['floating'])}，费用 {money(row['fees'])}",
            )
        for p in s["book"]["holdings"].values():
            item(
                "期末持仓 " + p["code"],
                f"{p['qty']} 股，估值单价 {money(p['mark'])}，{p['source']} · {p['asof']}",
                s["frozen"].get(p["code"], ""),
            )
            for batch in p.get("lots", []):
                item(
                    f"买入判断 #{batch['decision']}",
                    f"{batch['opened']}，剩余 {batch['qty']} 股，含费成本 {money(batch['cost'])}",
                )
    if w.get("paths"):
        section("持仓过程与离场时机")
        item(
            "口径",
            "相对含费买入成本的估值变化，只含持有期间实际取得的报价。可卖样本按 T+1、交易时段、费用、滑点及流动性筛选。",
        )
        for row in w["paths"]:
            high, low = row["high"], row["low"]
            item(
                f"{row['code']} {row['name']} · 买入判断 #{row['number']}",
                f"{row['qty']} 股，{row['start']['time']} 至 {row['last']['time']}，共 {row['n']} 次采样，已实现或期末估值盈亏 {money(row['net'])}",
                f"最高 {_pct(high['change'])}（{high['time']}，{high['source']}），最低 {_pct(low['change'])}（{low['time']}，{low['source']}）",
            )
            if best := row["best"]:
                item(
                    "可卖采样",
                    f"{row['available']} 次，最佳 {best['time']} · {best['source']}，按该报价模拟卖出净盈亏 {money(best['pnl'])}",
                    f"判断 #{row['exit']}，与实际卖出差额 {money(row['gap'])}"
                    if row["gap"] is not None
                    else "本轮未卖出",
                )
            else:
                item(
                    "可卖采样",
                    "涉及拆分或合并批次，不比较最佳离场"
                    if row.get("split")
                    else "未取得可卖报价，不评估离场",
                )
    screening = contrast50.summary(db, key)
    if screening["rows"]:
        section("全市场初选对照")
        item("比较口径", screening["rule"])
        if screening["days"]:
            item(
                "逐日等权平均差",
                _pct(screening["average"], " 个百分点"),
                f"共有 {screening['days']} 个可比较日",
            )
        for row in screening["rows"]:
            label = f"{row['day']} · 收盘复盘第 {row['revision']} 版"
            coverage = f"核实 {row.get('matched', 0)}/{row.get('total', 0)} 只，入围 {row.get('selected', 0)} 只"
            if row["issue"]:
                item(label, row["issue"], coverage)
            else:
                item(
                    label,
                    f"入围 {_pct(row['picks'])}，同批对照 {_pct(row['benchmark'])}，差值 {_pct(row['difference'], ' 个百分点')}",
                    f"{coverage}，高于同批均值 {row['wins']} 只",
                )
    section("决策与执行明细")
    item("口径", score50.RULE)
    item(
        "个股理由",
        "模型观点仅供复核。数字来自当时的输入，同批对照只含此次请求中其他可比股票，不代表全市场或同行。",
    )
    # Read small event kinds, never full untrusted settings or the batches of ~5,000 input rows.
    for event, body in db.execute(
        """SELECT id,body FROM evidence50 WHERE owner=? AND
        kind IN ('scout','decision','empty','fill','reject','pause','resume','compare','error','gap','coverage','price') ORDER BY id""",
        (key,),
    ):
        e = json.loads(body)
        kind, when = e["kind"], e["time"]
        n = e.get("number")
        if kind == "scout":
            answer = e["answer"]
            item(f"{when} · #{n} 初选", answer["view"], f"入围 {len(answer['picks'])} 只")
            for pick in answer["picks"]:
                item(f"{pick['code']} {pick.get('name', '')}", pick["why"], _proof(pick))
        elif kind == "decision":
            answer = e["answer"]
            label = "委托" if answer["orders"] else "观望"
            item(
                f"{when} · #{n} {label}",
                answer["view"],
                f"风险 {answer['risk']}，建议 {answer['next']} 分钟后再看",
            )
            rows = {x["code"]: x for x in e["request"]["rows"]}
            # Limit the export to stocks with orders. The journal also covers hold decisions.
            selected = {order["code"] for order in answer["orders"]}
            for check in thesis50.compare(e["request"], decision_protocol.DECISION_UNITS):
                if check["code"] not in selected:
                    continue
                item(
                    f"{check['code']} · 回看买入判断 #{check['decision']}",
                    f"{check['opened']} 以 {check['fillYuan']:.2f} 元成交，该批在本次判断前剩余 {check['remaining']} 股",
                    f"当时有 {check['lotCount']} 批，回看最早与最近的剩余买入。只按原始时点对照，未补录。",
                )
                for pair in check["pairs"]:
                    old = f"{pair['value']}（{pair['asof']}）"
                    if pair.get("published"):
                        old += f" · 披露 {pair['published']}"
                    new = "本次缺项"
                    if "current" in pair:
                        new = f"{pair['current']}（{pair.get('when') or '日期不详'}）"
                        if pair.get("publication"):
                            new += f" · 披露 {pair['publication']}"
                    item(pair["label"], "买入时 " + old, "本次 " + new)
            if e.get("levelStatus"):
                item("价位安排", e["levelStatus"])
            for level in answer.get("levels", []):
                direction = "达到或高于" if level["direction"] == "above" else "达到或低于"
                item(f"{level['code']} {direction} {level['price']:.2f} 元", level["why"], _proof(level))
            for o in answer["orders"]:
                c = o["code"]
                if o["side"] == "buy":
                    op = f"买入预算 {o['amount']:,} 元"
                else:
                    op = f"卖出 {o['sellQty']:,} 股" if o.get("sellQty") else "卖出全部可用股数"
                row = rows[c]
                ref = f"J{event}-{c}"
                item(f"{c} {row['name']}", f"{op} · {o['why']}", f"个股风险 {o['risk']} · {ref}")
                facts.append(
                    dict(
                        id=ref,
                        label=c,
                        value=_clean(_proof(o)),
                        source=f"判断 #{n} 的实测字段",
                        day=row["at"],
                    )
                )
        elif kind == "price":
            item(when, e["text"])
            for r in e.get("priceTrigger", {}).get("matches", []):
                proof = e["levels"].get("proof", {}).get(r["code"], {})
                sources = "、".join(v["source"] for v in proof.values())
                item(
                    r["code"],
                    f"观察价 {r['price']:.2f} 元",
                    f"{r['sample']} 采样 {r['first']:.2f} 元，{r['confirmed']} 确认 {r['current']:.2f} 元 · {sources}",
                )
        elif kind == "fill":
            f = e["trade"]
            result = f"，本笔已实现盈亏 {money(f['pnl'])}" if f["pnl"] is not None else ""
            item(
                f"{f['time']} · #{f['decision']} {f['side']} {f['code']}",
                f"{f['qty']} 股，报价 {money(f['quote'])}，成交价 {money(f['price'])}，费用 {money(f['fees'])}，滑点 {money(f['slippage'])}{result}",
                f"{f['source']}，余额 {money(f['cash'])}",
            )
            if "afterQty" in f:
                item(
                    "持仓变化",
                    f"{f['beforeQty']} 股 → {f['afterQty']} 股，成交后按 T+1 可卖 {f['sellableAfter']} 股",
                )
            for entry in f.get("allocations", []):
                item(
                    f"本次分摊 · 买入判断 #{entry['decision']}",
                    f"{entry['qty']} 股，含费买入成本 {money(entry['cost'])}，卖出费用 {money(entry['fees'])}，已实现盈亏 {money(entry['pnl'])}",
                    entry["opened"],
                )
        elif kind == "reject":
            o = e["order"]
            item(f"{when} · #{o['number']} {o['code']} 未执行", e["text"])
        elif kind == "compare":
            for x in e["rows"]:
                label = "意向" if x["buy"] else "未选"
                item(
                    f"{e['choice']['day']} · #{n} {label} {x['code']}",
                    f"{x['at'][11:]} 的 {x['start']} 元至收盘 {x['close'] or '缺失'}，{_pct(x['rate'])}",
                    x["source"],
                )
        else:
            item(when, e["text"])
    title = "提前结束报告" if s["status"] == "ended" else "五日复盘"
    return dict(
        mode="live",
        title=f"云端 AI 模拟操盘 · 第 {s['id']} 轮 · {title}",
        subtitle="独立虚拟账本，未连接券商。时间为北京时间。",
        day=s["clock"][:10],
        created=s["clock"],
        sections=sections,
        facts=facts,
        warnings=[
            "依赖免费行情，可能延迟或缺失。成交不模拟盘口排队。未确认价格按各日说明处理。",
            "原始模型判断仅代表当时意见，可能有误。完整初选与逐笔依据可在本机决策记录核对。",
        ],
    )
