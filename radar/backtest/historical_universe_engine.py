"""按信号日可见版本重放联合策略。两个后见对照只记录信号，不进入组合账户。"""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from radar.backtest import daily_portfolio as portfolio16
from radar.backtest import joint_engine as sim30
from radar.base import database as sqlite3
from radar.base import sessions as trading
from radar.market import bar_versions as bars32
from radar.market import corporate_actions as rights33
from radar.market import demo
from radar.market import disclosures as history30
from radar.market import security_status as facts41
from radar.market import universe_versions as pool32
from radar.strategy import formulas as formula26
from radar.strategy import indicators as indicators26
from radar.strategy import signals as signals16

_INDEX = "sh000300"
_MAX_ROWS = 30_000
_MAX_VERSIONS = 400_000
_COUNTS = (
    "total",
    "members",
    "available",
    "matched",
    "missing",
    "correctedMatched",
    "currentMatched",
    "memberChanged",
    "revised",
    "late",
    "signalChanged",
)
_STATE = {True: "满足", False: "未满足", None: "不可判定"}


def _start(strategy, first):
    lengths = [formula26._max_daily(strategy[k]) for k in ("buy", "sell") if strategy[k]]
    if None in lengths:
        return ""  # 递推指标从可见连续段起点预热，不能按当前库的最早日期裁剪。
    day = date.fromisoformat(first)
    for _ in range(max(lengths) - 1):
        day = trading.previous_session(day)
    return day.isoformat()


def _inputs(db, p, before, days, cancel, progress, check):
    pool, mode = p["pool"], p["mode"]
    clock = history30._clock(mode)
    if days[-1] > clock[1]:
        raise ValueError("结束日晚于当前行情库最近收盘日")
    progress("核对股票池快照和当时的过滤条件")
    check()
    current = pool32.current_db(db, pool, p["growth"], p["tech"])
    wide = p.get("scale") == "wide"
    max_codes, max_rows, max_versions = (
        (600, 120_000, 600_000) if wide else (200, _MAX_ROWS, _MAX_VERSIONS)
    )
    stream = p.get("scale") == "batch"
    if stream:
        max_codes, max_rows = 12_000, 240_000
    snapshots = pool32.snapshots_db(db, mode, pool, days, cancel, as_of=clock, max_codes=max_codes)
    check()
    codes = sorted(current.union(*(s["codes"] for s in snapshots.values())))
    if stream:
        if len(codes) > max_codes or len(codes) * len(days) > max_rows:
            raise ValueError(
                f"分批模式支持 12000 只、24 万个股票交易日。并集 {len(codes)} 只，"
                f"本次 {len(days)} 日，请缩短至 {max_rows // max(len(codes), 1)} 日以内"
            )
        index = bars32.versions(db, mode, _INDEX, days[-1], start=before[-20])
        return clock[0], snapshots, current, codes, {_INDEX: index}, {}
    if len(codes) > max_codes or len(codes) * len(days) > max_rows:
        raise ValueError(
            f"历史与当前合格成员并集 {len(codes)} 只，共 {len(days)} 个交易日。"
            + (
                "扩展模式最多 600 只，股票数乘交易日数最多 12 万，请缩短区间或换较小的股票池"
                if wide
                else "最多 200 只，股票数乘交易日数最多 3 万，请缩短区间、换较小的股票池或启用扩展模式"
            )
        )
    start = _start(p["strategy"], days[0])
    versions, count = {}, 0
    for n, code in enumerate([*codes, _INDEX]):
        if not n % 10:
            progress(f"读取日线版本 · {n} / {len(codes)} 只")
        check()
        versions[code] = bars32.versions(
            db, mode, code, days[-1], start=before[-20] if code == _INDEX else start
        )
        count += sum(map(len, versions[code].values()))
        if count > max_versions:
            raise ValueError(
                "含预热与沪深 300 的日线版本超过 "
                + ("60" if wide else "40")
                + " 万条，请缩短区间或换较小的股票池"
            )
    progress("核对资金、财报与估值的可用时间")
    check()
    keys = {c["metric"] for c in p["extra"]}
    window = True if "streak" in keys else 5 if "net5" in keys else False
    history = history30.snapshots_db(db, mode, codes, days, cancel, window=window, as_of=clock)
    check()
    return clock[0], snapshots, current, codes, versions, history


def _batches(versions, days, clock, actions=()):
    # 只有旧日的日线在后来的某天补齐、修订或撤销，才需重建已预热的指标。
    # 每段用段末的可见版本单向计算，段内的各日只查到自身为止的完整周期。
    cuts = {0, len(days)}
    cuts.update(bisect_left(days, d) for d in actions)
    for day, records in versions.items():
        for r in records:
            arrival = r["available"][:10]
            if day < arrival and days[0] < arrival <= days[-1]:
                cuts.add(bisect_left(days, arrival))
    start = 0
    for end in sorted(cuts)[1:]:
        yield days[start:end], bars32.as_of(versions, history30._cutoff(days[end - 1], clock))
        start = end


def _locations(records, strategy, days):
    series = formula26.prepare_series([r["bar"] for _, r in sorted(records.items()) if r["bar"]])
    # 让工坊预先缓存递推量，逐日解释时不重复计算整段指标。
    series.signals(strategy, days[0], days[-1])
    return {
        bar["date"]: (segment, i)
        for segment in series.segments
        for i, bar in enumerate(segment.bars)
        if days[0] <= bar["date"] <= days[-1]
    }


def _explain(locations, day, strategy):
    segment, i = locations.get(day, (formula26._Segment([]), -1))
    first = day
    sides = {}
    for side in ("buy", "sell"):
        if not strategy[side]:
            sides[side] = dict(flag=None, checks=[])
            continue
        report = segment.explain(strategy[side], i, day)
        report["flag"] = report["matched"] if report["available"] else None
        sides[side] = report
        for item in report["checks"]:
            if i < 0:
                continue
            # 确定实际使用的预热起点。周、月周期从上一个完整周期结束后开始。
            frame = segment.frame(item["period"])
            n = indicators26.required(item["metric"], item["days"]) + item["streak"] - 1
            pos = frame.positions[i] + 1 - n
            start = 0
            if pos > 0 and item["metric"] not in indicators26.RECURSIVE:
                start = bisect_left(frame.positions, pos - 1) + 1
            first = min(first, segment.bars[start]["date"])
    return dict(first=first, **sides)


def _describe(record):
    if not record:
        return "无可核验版本"
    text = f"第 {record['version']} 版（{record['label']}）· {record['source']} · 首见 {record['seen']}"
    if not (b := record["bar"]):
        return text + " · 已失效或量价无效"
    return text + f" · 开 {b['open']} 高 {b['high']} 低 {b['low']} 收 {b['close']} 量 {b['volume']}"


def _differences(first, day, old, latest, changes):
    notes = []
    flags = {}
    for key, stamps in changes.items():
        left, right = bisect_left(stamps, first), bisect_right(stamps, day)
        flags[key] = left < right
        if left == right:
            continue
        label = "迟到补录" if key == "late" else "后续修订或撤销"
        count = right - left
        span = stamps[left] if count == 1 else f"{stamps[left]} 至 {stamps[right - 1]}"
        notes.append(f"{label}共 {count} 日，{span}。")
        # 当日版本在正文中单列。大量旧库补录给出范围和示例，避免重复存入整段历史。
        right -= stamps[right - 1] == day
        if right - left > 2:
            notes.append(f"以下列出其中首尾两条预热日线，其余 {right - left - 2} 条可按日期查询。")
            prior = [stamps[left], stamps[right - 1]]
        else:
            prior = stamps[left:right]
        for stamp in prior:
            notes.append(
                f"{stamp} 当时 {_describe(old.get(stamp))}\n{stamp} 最新 {_describe(latest[stamp])}"
            )
    return flags, notes


def _condition(item):
    if item["reason"]:
        text = item["reason"]
    else:
        text = ("至少 " if item.get("floor") else "") + str(item["actual"]) + item["unit"]
    if item.get("streak", 1) > 1:
        text += " · 连续值 " + "、".join("缺" if v is None else str(v) for v in item["values"])
    line = (
        f"{item['path']} · {item['label']} {item['op']} {item['value']} · "
        f"{text} · {_STATE[item['passed']]}"
    )
    if item.get("asOf"):
        line += f" · {item['asOf']}"
    if item.get("version"):
        line += f" 第 {item['version']} 版 · {item['source']} · 首见 {item['seen']} · 可用 {item['available']}"
    if window := item.get("window"):
        line += f" · 资金窗口 {window[-1]['day']} 至 {window[0]['day']}（{len(window)} 日）"
    return line


def _pool_label(snapshot, code):
    if not snapshot:
        return "当日没有股票池快照"
    if code in snapshot["codes"]:
        return "当日合格"
    if code in snapshot["blocked"]:
        return "当日黑名单排除"
    if code not in snapshot["members"]:
        return "当日不在池中"
    if code.startswith("30") and not snapshot["growth"]:
        return "当日未开创业板"
    if code.startswith("68") and not snapshot["tech"]:
        return "当日未开科创板"
    return "当日不合格"


def _decision(member, technical, extra):
    if not member:
        return member  # 无快照为未知，明确不合格为否。
    results = [technical, *(item["passed"] for item in extra)]
    return None if None in results else all(results)


def _row(day, code, name, snapshot, current_member, old, latest, changes, strict, comparison, extra):
    member = code in snapshot["codes"] if snapshot else None
    changed = member is not None and member != current_member
    buy, sell = strict["buy"]["flag"], strict["sell"]["flag"]
    corrected_buy = comparison["buy"]["flag"]
    matched = _decision(member, buy, extra)
    corrected = _decision(member, corrected_buy, extra)
    current = _decision(current_member, corrected_buy, extra)
    states = {matched, corrected, current}
    signal_changed = True in states and False in states
    record, recent = old.get(day, {}), latest.get(day, {})
    first = min(strict["first"], comparison["first"])
    flags, notes = _differences(first, day, old, latest, changes)
    label = _pool_label(snapshot, code)
    version = snapshot["version"] if snapshot else None
    seen = snapshot["seen"] if snapshot else ""
    reasons = [] if member else [label]
    if changed:
        reasons.append("当前已移出或失去资格" if member else "当前已入池")
    if flags["revised"]:
        reasons.append("日线修订或撤销")
    if flags["late"]:
        reasons.append("日线迟到")
    if member and matched is None:
        if buy is None:
            reasons.append(strict["buy"]["reason"])
        reasons.extend(item["reason"] for item in extra if item["reason"])
    if signal_changed:
        if None not in (matched, corrected) and matched != corrected:
            reasons.append("日线改变买入信号")
        if None not in (corrected, current) and corrected != current:
            reasons.append("成员改变买入信号")
        if corrected is None:
            reasons.append("买入信号变化，中间对照缺项")
    if snapshot:
        label += f" · 快照第 {version} 版 · {seen} · {snapshot['source']}"
    lines = [
        label + (" · 当前合格" if current_member else " · 当前不合格"),
        f"当日日线 · {_describe(record)}",
        f"最新日线 · {_describe(recent)}",
        f"技术窗口 · 当时自 {strict['first']} 起，最新自 {comparison['first']} 起，均截至 {day}",
        *notes,
    ]
    if strict["first"] < day:
        previous = trading.previous_session(date.fromisoformat(day)).isoformat()
        if old.get(previous) == latest.get(previous):
            lines.append(f"{previous} 预热日线 · {_describe(old.get(previous))}")
    for side, title in (("buy", "买入"), ("sell", "卖出")):
        if strict[side]["checks"]:
            lines.extend(f"当时{title} · {_condition(c)}" for c in strict[side]["checks"])
    if strict["buy"]["checks"] != comparison["buy"]["checks"]:
        lines.extend(f"最新买入 · {_condition(c)}" for c in comparison["buy"]["checks"])
    else:
        lines.append("最新日线的买入技术条件与当时相同。")
    lines.extend(_condition(item) for item in extra)
    return dict(
        day=day,
        code=code,
        name=name,
        snapshotId=version,
        seen=seen,
        member=member,
        currentMember=current_member,
        memberChanged=changed,
        matched=matched,
        corrected=corrected,
        current=current,
        technical=buy,
        sellTechnical=sell,
        latestTechnical=corrected_buy,
        signalChanged=signal_changed,
        missing=member is True and matched is None,
        close=strict["buy"]["close"],
        latestClose=comparison["buy"]["close"],
        version=record.get("version"),
        latestVersion=recent.get("version"),
        reason=" · ".join(reasons) or ("发出买入信号" if matched else "未满足买入条件"),
        details="\n".join(lines),
        **flags,
    )


def _stock(
    code, name, versions, history, days, clock, snapshots, current, p, check, actions=None, facts=None
):
    strategy = p["strategy"]
    latest = bars32.as_of(versions, clock)
    actions = actions or {}
    baseline = _locations(latest, strategy, days)
    for batch, visible in _batches(versions, days, clock, actions):
        check()
        changes = dict(late=[], revised=[])
        for stamp, recent in sorted(latest.items()):
            if stamp > batch[-1]:
                break
            if stamp not in visible:
                changes["late"].append(stamp)
            elif visible[stamp]["version"] != recent["version"]:
                changes["revised"].append(stamp)
        raw = _locations(visible, strategy, batch) if any(changes.values()) else baseline
        strict, comparison = raw, baseline
        effective = [a for a in actions.values() if a["ex"] <= batch[0]]
        if effective:
            strict = _locations(rights33.project(visible, actions, batch[-1]), strategy, batch)
            comparison = (
                strict
                if raw is baseline
                else _locations(rights33.project(latest, actions, batch[-1]), strategy, batch)
            )
        for day in batch:
            check()
            bar = visible.get(day, {}).get("bar")
            original = _explain(strict, day, strategy)
            revised = original if strict is comparison else _explain(comparison, day, strategy)
            extra = [sim30._factor(item, history.get(day, {})) for item in p["extra"]]
            display = (bar or {}).get("name") or name
            if facts is not None:
                selected, condition = facts41.point(facts, day, clock, p["facts"])
                extra.append(condition)
                if "name" in selected:
                    display = selected["name"]["value"]
            row = _row(
                day,
                code,
                display,
                snapshots.get(day),
                code in current,
                visible,
                latest,
                changes,
                original,
                revised,
                extra,
            )
            if facts is not None:
                row["statusComplete"] = all(k in selected for k in facts41.REQUIRED)
                row["statusBlocked"] = condition["passed"] is False
                if row["statusBlocked"]:
                    row["reason"] = condition["reason"] + " · " + row["reason"]
            if p.get("rights", "off") != "off":
                original_raw = _explain(raw, day, strategy) if raw is not strict else original
                row["rawMatched"] = _decision(
                    row["member"],
                    original_raw["buy"]["flag"],
                    extra,
                )
                row["rawSell"] = original_raw["sell"]["flag"]
                for a in effective:
                    if a["ex"] >= min(original["first"], original_raw["first"]):
                        row["details"] += (
                            f"\n前复权 · {a['ex']} 每 10 股派 {a['cash']} 元，送转 {a['bonus'] + a['transfer']:g} 股 · 第 {a['version']} 版 · {a['source']}"
                        )
                if row["rawMatched"] != row["matched"]:
                    row["details"] += "\n不复权买入判断 · " + _STATE[row["rawMatched"]]
            yield row, bar


def _daily(days, snapshots, index, clock):
    results, benchmark, evidence = {}, {}, {}
    # 演示时钟精确到秒，日线版本精确到微秒。整秒相等时应包含该版。
    clock = datetime.fromisoformat(clock).isoformat(" ", timespec="microseconds")
    for day, records in index.items():
        cutoff = history30._cutoff(day, clock)
        r = next((r for r in reversed(records) if r["available"] <= cutoff), None)
        if r:
            evidence[day] = r
            if r["bar"]:
                benchmark[day] = r["bar"]
    for day in days:
        snapshot = snapshots.get(day, {})
        results[day] = dict(
            day=day,
            snapshotId=snapshot.get("version"),
            seen=snapshot.get("seen", ""),
            benchmarkClose=benchmark.get(day, {}).get("close"),
            benchmarkVersion=evidence.get(day, {}).get("version"),
            benchmarkSeen=evidence.get(day, {}).get("seen"),
            **dict.fromkeys(_COUNTS, 0),
        )
    return results, benchmark


def _count(totals, row):
    totals["total"] += 1
    totals["members"] += row["member"] is True
    totals["available"] += row["member"] is True and not row["missing"]
    totals["currentMatched"] += row["current"] is True
    totals["correctedMatched"] += row["corrected"] is True
    for k in ("matched", "missing", "memberChanged", "revised", "late", "signalChanged"):
        totals[k] += row[k] is True


def _summary(days, daily, codes, clock, mode):
    result = {key: sum(d[key] for d in daily) for key in _COUNTS}
    saved = [d["day"] for d in daily if d["snapshotId"] is not None]
    usable = [d["day"] for d in daily if d["available"]]
    members = result["members"]
    warnings = []
    result.update(
        stockCount=len(codes),
        dayCount=len(days),
        start=days[0],
        end=days[-1],
        snapshotDays=len(saved),
        missingDays=len(days) - len(saved),
        firstSnapshot=saved[0] if saved else "",
        lastSnapshot=saved[-1] if saved else "",
        firstAvailable=usable[0] if usable else "",
        lastAvailable=usable[-1] if usable else "",
        coveragePct=round(100 * result["available"] / members, 4) if members else None,
        asOf=clock,
        warnings=warnings,
    )
    if len(saved) < len(days):
        warnings.append(
            f"{len(days) - len(saved)} 个交易日没有股票池快照，不能据此买入，未计入覆盖率分母。"
        )
    if not members:
        warnings.append("区间内没有可核验的历史合格成员，当前成员仅供对照。")
    elif result["missing"]:
        warnings.append(f"{result['missing']} 个历史成员样本缺少日线、预热或附加条件资料，未据此入场。")
    if usable:
        warnings.append(
            f"有可判定成员的交易日共 {len(usable)} 天，最早 {usable[0]}，最晚 {usable[-1]}。"
        )
    if not all(trading.verified(date.fromisoformat(day)) for day in days):
        warnings.append("部分日期超出已核验的交易日历，缺档不会用当前成员补齐。")
    warnings.extend(
        [
            "买单按信号日资格发出，下一交易日开盘撮合。移出后不再发出新买单，已有持仓仍按卖出规则退出。",
            "仅重放本机留档。未保存的成员及当时未见的资料不能还原。对照只更换日线或股票池，资金、财报仍按原时点。",
        ]
    )
    if mode == "demo":
        warnings.append("示例库使用合成历史，仅供演练。")
    else:
        warnings.append("不复权日线可能受除权影响，缺少历史简称时可能漏判特殊股票。")
    return result


def _load_batches(db, p, codes, days, clock, cancel, check, versions, history, facts):
    """Read versioned records at one cutoff in bounded groups of warm-up histories."""
    if p.get("scale") != "batch":
        yield codes
        return
    start = _start(p["strategy"], days[0])
    keys = {c["metric"] for c in p["extra"]}
    window = True if "streak" in keys else 5 if "net5" in keys else False
    for i in range(0, len(codes), 48):
        part = codes[i : i + 48]
        versions.clear()
        history.clear()
        facts.clear()
        for c in part:
            check()
            versions[c] = bars32.versions(db, p["mode"], c, days[-1], start=start)
            if p.get("facts", "off") != "off":
                facts[c] = facts41.records(db, p["mode"], c, clock, execution=True)
        if keys:
            history.update(
                history30.snapshots_db(
                    db, p["mode"], part, days, cancel, window=window, as_of=(clock, days[-1])
                )
            )
        check()
        yield part


def compute(path, params, cancel=None, progress=lambda msg: None, *, collector=None):
    def check():
        if cancel is not None and cancel.is_set():
            raise InterruptedError("历史重放已取消")

    check()
    p = params
    before, days = signals16._calendar(p["start"], p["end"])
    if len(days) != p["dayCount"] or days[0] != p["start"] or days[-1] != p["end"]:
        raise ValueError("交易日历已改变，请重新选择回测区间")
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=8)) as db, signals16._snapshot(db):
        clock, snapshots, current, codes, versions, history = _inputs(
            db, p, before, days, cancel, progress, check
        )
        policy = p.get("rights", "off")
        actions, skipped = rights33.schedule(
            db, p["mode"], codes, _start(p["strategy"], days[0]), days[-1], clock, policy
        )
        method = p.get("facts", "off")
        facts = {}
        if method != "off" and p.get("scale") != "batch":
            progress("核对证券沿革披露时间和采集版本")
            for code in codes:
                check()
                facts[code] = facts41.records(db, p["mode"], code, clock, execution=True)
        # Freeze members and rights once. Version reads below apply the captured
        # cutoff and must not hold a read lock during expensive signal evaluation.
        db.rollback()
        daily, benchmark = _daily(days, snapshots, versions.pop(_INDEX), clock)
        names = {s.code: s.name for s in demo._UNIVERSE} if p["mode"] == "demo" else {}
        bars, buys, sells, rows = {_INDEX: benchmark}, defaultdict(list), defaultdict(list), []
        raw_buys, raw_sells = defaultdict(list), defaultdict(list)
        unavailable = {}
        strategy = p["strategy"]
        if collector is not None:
            rows = collector
        n = complete = blocked = changed = 0
        for batch in _load_batches(db, p, codes, days, clock, cancel, check, versions, history, facts):
            for code in batch:
                n += 1
                if n == 1 or n == len(codes) or n % 32 == 0:
                    progress(f"重放历史信号并核对版本 · {n} / {len(codes)} 只 · {code}")
                check()
                series = bars[code] = {}
                for row, bar in _stock(
                    code,
                    names.get(code, code),
                    versions.pop(code),
                    history.pop(code, {}),
                    days,
                    clock,
                    snapshots,
                    current,
                    p,
                    check,
                    actions.get(code),
                    facts.get(code),
                ):
                    day = row["day"]
                    if code in facts:
                        cutoff = min(clock, day + " 09:25:00")
                        opening = facts41.active(facts[code], day, cutoff, method)
                        eligible, why = facts41.restriction(opening, method)
                        if not eligible:
                            unavailable[code, day] = why
                            row["details"] += "\n当日开盘限制 · 09:25 · " + why
                    rows.append(row)
                    complete += bool(row.get("statusComplete"))
                    blocked += bool(row.get("statusBlocked"))
                    changed += row.get("rawMatched", row["matched"]) != row["matched"]
                    _count(daily[day], row)
                    # 每个交易日自己的日线只写一次，之后的修订不能倒改开盘撮合、持仓估值或基准。
                    if bar:
                        series[day] = bar
                    if row["matched"]:
                        buys[day].append(
                            dict(
                                date=day, code=code, name=row["name"], strategy=strategy["name"], score=0
                            )
                        )
                    if row["sellTechnical"]:
                        sells[day].append(code)
                    if row.get("rawMatched"):
                        raw_buys[day].append(
                            dict(
                                date=day, code=code, name=row["name"], strategy=strategy["name"], score=0
                            )
                        )
                    if row.get("rawSell"):
                        raw_sells[day].append(code)
    progress("按下一交易日开盘价模拟成交")
    check()
    book = dict(
        p, holdingDays=len(days) + 1, takeProfit=strategy["takeProfit"], stopLoss=strategy["stopLoss"]
    )
    settlement = rights33.Settlement(actions) if policy != "off" else None
    run = portfolio16.run(
        dict(days=days, bars=bars, rights=settlement, unavailable=unavailable),
        buys,
        book,
        cancel=cancel,
        sell_signals=sells,
    )
    summary = _summary(days, list(daily.values()), codes, clock, p["mode"])
    if method != "off":
        summary["facts"] = dict(
            mode=facts41.MODES[method],
            complete=complete,
            blocked=blocked,
            openings=len(unavailable),
        )
        if method == "published":
            summary["warnings"].insert(0, "证券沿革按对外披露日事后重建，包含后来采集的版本。")
        if summary["facts"]["complete"] < len(rows):
            summary["warnings"].append(
                "部分上市、ST 或交易状态无可用证据。三项齐全模式跳过缺项，其余口径仅排除已知限制。"
            )
    if settlement:
        raw = portfolio16.run(
            dict(days=days, bars=bars, unavailable=unavailable),
            raw_buys,
            book,
            cancel=cancel,
            sell_signals=raw_sells,
        )
        run["rights"] = dict(
            settlement.report(days, skipped, policy),
            rawMetrics=raw["metrics"],
            rawSignals=sum(map(len, raw_buys.values())),
            changed=changed,
        )
        if policy == "published":
            summary["warnings"].insert(0, "按公告重建可能使用后来补录或更正的权益记录，仅供事后研究。")
        if skipped or not actions:
            summary["warnings"].append("存在未纳入的权益版本或区间内没有可用方案，请检查公司行动。")
    run.update(start=days[0], end=days[-1], signals=summary["matched"])
    if not run["metrics"]["filled"]:
        summary["warnings"].append("区间内没有成交，请先核对历史资料、入场条件和拒单原因。")
    elif run["metrics"]["trades"] < 20:
        summary["warnings"].append("已平仓不足 20 笔，胜率样本较少。")
    check()
    if collector is None:
        rows.sort(key=lambda r: r["day"], reverse=True)
    return dict(params=p, run=run, summary=summary, days=list(daily.values()), rows=rows)
