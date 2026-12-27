"""Purged walk-forward ridge ranks with a final frozen, untouched test segment.

Dates are the split unit. Training outcomes end strictly before validation starts;
validation outcomes end strictly before the first decision of the next fold.
All learning happens in-process. Nothing here grants trading or model permission.
"""

import hashlib
import json
import statistics

from radar.backtest import portfolio_book as book54
from radar.backtest import ridge as learning47
from radar.backtest import run_history as log54
from radar.base import timing
from radar.market import dataset as point52
from radar.market import execution as execution16
from radar.strategy import factors as factors53
from radar.strategy import versions as strategy54

VERSION = "5.7.0"
BASE = ("ret20", "volatility", "amount")
PRICE = ("ret1", "ret5", "ret20", "ma10", "volumeRatio", "volatility", "draw", "amount")
BROAD = PRICE + ("inflow", "roe", "profitGrowth", "pe")
PACKS = {"price": "量价与风险", "broad": "量价、资金与基本面"}
STYLES = {"ridge": "机器学习排名", "adaptive": "环境自适应组合"}
FIT_MIN = 10
CHECK_DAYS = 5
MIN_PEERS = 6
DAILY_LIMIT = 512
# Use fixed, documented weights. None are selected using the final test interval.
REGIMES = {
    "多数走强": (55, 35, 10, 5),
    "涨跌分化": (45, 25, 30, 4),
    "弱势防守": (25, 10, 65, 2),
    "资料不足": (0, 0, 0, 5),
}


def normalize(x):
    if x.get("basis", "strict") != "strict":
        raise ValueError("机器学习验证只允许当时可见资料")
    pack = x.get("pack", "price")
    style = x.get("style", "ridge")
    if pack not in tuple(PACKS) or style not in tuple(STYLES):
        raise ValueError("请选择特征范围和组合方法")
    choices = {"horizon": (1, 3, 5), "holdout": (10, 5, 20), "lookback": (40, 20, 60, 120)}
    result = dict(pack=pack, style=style)
    for key, opts in choices.items():
        val = x.get(key, opts[0])
        if type(val) is not int or val not in opts:
            raise ValueError("请核对滚动窗口、预测周期和保留期参数")
        result[key] = val
    capital = x.get("capital", 100000)
    if type(capital) is not int or not 1000 <= capital <= 100000000:
        raise ValueError("初始虚拟资金应在一千至一亿元之间")
    result.update(capital=capital, costs=execution16.validate_costs(x.get("costs")))
    return result


def state(rows):
    ready = [
        s.features
        for s in rows.values()
        if s.member and not s.reason and "ret5" in s.features and "ret1" in s.features
    ]
    breadth = 100 * sum(x["ret1"] > 0 for x in ready) / len(ready) if ready else None
    median = statistics.median(x["ret5"] for x in ready) if ready else None
    label = "涨跌分化"
    if len(ready) < MIN_PEERS:
        label = "资料不足"
    elif breadth >= 60 and median > 0:
        label = "多数走强"
    elif breadth <= 35 or median <= -3:
        label = "弱势防守"
    a, b, c, limit = REGIMES[label]
    return dict(
        label=label,
        breadth=breadth,
        median=median,
        peers=len(ready),
        ml=a,
        trend=b,
        lowRisk=c,
        limit=limit,
    )


def encode(rows, keys):
    eligible = {c: s.features for c, s in rows.items() if s.member and not s.reason}
    columns = [
        factors53.ranks({c: f[k] for c, f in eligible.items() if factors53.valid_number(f.get(k))})
        for k in keys
    ]
    per_code = {}
    baseline = {}
    for c in eligible:

        def val(k):
            return columns[keys.index(k)].get(c)

        if all(val(k) is not None for k in BASE):
            baseline[c] = 0.6 * val("ret20") + 0.25 * (100 - val("volatility")) + 0.15 * val("amount")
        if all(c in col for col in columns):
            per_code[c] = tuple(col[c] / 50 - 1 for col in columns)
    return per_code, baseline


def future_label(c, days, j, rows, h, events):
    """Execution-feasible gross return. A missing open or ex-date never becomes a 0 label."""
    chain = days[j : j + h + 2]
    if len(chain) < h + 2 or any(d in events for d in chain[1:]):
        return
    before = rows[chain[0]].get(c)
    if not before or not before.bar:
        return
    opening = None
    for pos, d in enumerate(chain[1:]):
        s = rows[d].get(c)
        if not s or s.opening or not s.bar or not s.bar.get("volume"):
            return
        # Same tradability limits as the daily ledger. This check never affects
        # the candidate roster on d0. Avoid rounding a gross label to net P&L.
        if pos in (0, h):
            try:
                prior = book54.fen(before.bar["close"])
                price = book54.fen(s.bar["open"])
                if "prev" in s.bar and book54.fen(s.bar["prev"]) != prior:
                    return
                execution16._price(c, pos == h, price, prior, {"slippageBps": 0})
            except (KeyError, ValueError):
                return
            if not pos:
                opening = s.bar["open"]
        before = s
    return factors53.pct(before.bar["open"], opening)


def targets(data, rows, vectors, h, events, until):
    out = {}
    days = data.days
    for j, d in enumerate(days):
        point52.check(data.token)
        if j + h + 1 >= until:
            break
        samples = {}
        for i, c in enumerate(vectors[d]):
            if i % 256 == 0:
                point52.check(data.token)
            v = future_label(c, days, j, rows, h, events.get(c, {}))
            if v is not None:
                samples[c] = v
        if len(samples) >= MIN_PEERS:
            out[d] = samples
    return out


def _rho(x, y):
    if len(x) < 2:
        return
    try:
        return statistics.correlation(x, y)
    except statistics.StatisticsError:
        return


def _mean_top(scores, truth):
    keys = sorted(scores, key=lambda c: (-scores[c], c))[: max(1, len(scores) // 5)]
    return statistics.fmean(truth[k] for k in keys)


def validate(beta, days, vectors, baseline, labels):
    result = []
    for d in days:
        truth = labels.get(d)
        if not truth:
            continue
        score = {c: learning47._predict(beta, vectors[d][c]) for c in truth}
        a, b = factors53.ranks(score), factors53.ranks(truth)
        rho = _rho([a[c] for c in truth], [b[c] for c in truth])
        if rho is None:
            continue
        simple = {c: baseline[d][c] for c in truth}
        advantage = _mean_top(score, truth) - _mean_top(simple, truth)
        result.append(
            dict(day=d, peers=len(truth), correlation=round(rho, 6), advantage=round(advantage, 6))
        )
    return result


def fold(days, first, stop, vectors, baseline, labels, params, token=None):
    horizon = params["horizon"]
    gap = horizon + 1
    end = max(0, first - gap)
    check_start = max(0, end - CHECK_DAYS)
    fit_end = max(0, check_start - gap)
    train_start = max(0, fit_end - params["lookback"])
    train = days[train_start:fit_end]
    validation = days[check_start:end]
    available = [d for d in train if labels.get(d)]
    summary = dict(
        first=days[first],
        last=days[stop - 1],
        trainDays=len(available),
        trainStart=available[0] if available else "",
        labelEnd=days[days.index(available[-1]) + gap] if available else "",
        validationStart=validation[0] if validation else "",
        validationEnd=days[end - 1 + gap] if validation else "",
        training=0,
        check=[],
        used=False,
        reason="",
        coefficients=[],
        correlation=None,
        advantage=None,
        positive=0,
    )
    if len(available) < FIT_MIN:
        summary["reason"] = f"训练期有效日期 {len(available)} / {FIT_MIN}，证据不足"
        return summary, None
    samples = []
    for d in available:
        point52.check(token)
        actual = factors53.ranks(labels[d])
        # Deterministic date-specific subsampling bounds CPU, without preferring the best outcomes.
        keys = sorted(actual, key=lambda c: hashlib.sha256((d + c).encode()).digest())[:DAILY_LIMIT]
        samples.extend((d, days[days.index(d) + gap], vectors[d][c], actual[c] / 50 - 1) for c in keys)
    beta = learning47._fit(samples)
    check = validate(beta, validation, vectors, baseline, labels)
    summary.update(training=len(samples), check=check, coefficients=[round(b, 8) for b in beta])
    if len(check) < CHECK_DAYS:
        summary["reason"] = "独立验证缺少可比较样本或信号无变化"
        return summary, None
    rho = statistics.fmean(v["correlation"] for v in check)
    avg = statistics.fmean(v["advantage"] for v in check)
    pos = sum(v["advantage"] > 0 for v in check)
    summary.update(correlation=round(rho, 6), advantage=round(avg, 6), positive=pos)
    if rho <= 0 or avg <= 0 or pos < 3:
        summary["reason"] = "排序相关或相对简单基准的领先天数不足"
        return summary, None
    summary["used"] = True
    return summary, beta


def select(style, base, vectors, beta, env, info):
    """Two transparent layers. First determine usable ML ranks, then the portfolio."""
    model = (
        factors53.ranks({c: learning47._predict(beta, x) for c, x in vectors.items()}) if beta else {}
    )
    reliable = bool(model) and len(model) >= MIN_PEERS and env["label"] != "资料不足"
    # A model covering too few tradable names cannot control the portfolio.
    if len(model) * 2 < len(base):
        reliable = False
    rank = {}
    limit = 5
    for c, v in base.items():
        if not reliable or c not in model:
            rank[c] = v
        elif style == "adaptive":
            limit = env["limit"]
            x = vectors[c]
            trend = (x[2] + 1) * 50
            risk = (1 - x[5]) * 50
            rank[c] = (env["ml"] * model[c] + env["trend"] * trend + env["lowRisk"] * risk) / 100
        else:
            rank[c] = model[c]
    reason = info["reason"] if not beta else "当日完整特征不足，退回简单基准"
    return dict(
        rank=rank,
        model=model if reliable else {},
        limit=limit,
        fallback=not reliable,
        why="" if reliable else reason,
    )


def orders(book, day, scores, limit, reason, rebalance):
    ordered = sorted(scores, key=lambda c: (-round(scores[c], 8), c))
    selected = ordered[:limit]
    pending = []
    if rebalance and scores:
        for code in sorted(book.lots):
            if code not in selected:
                pending.append(book54.order(code, "sell", "调仓日不再入围 · " + reason))
        for i, code in enumerate(selected):
            if code not in book.lots:
                pending.append(
                    book54.order(code, "buy", f"{reason} · 第 {i + 1} · 相对分 {scores[code]:.2f}")
                )
    book.place(
        pending,
        note="" if pending else "非调仓日或无需调整" if scores else "连续行情不足，保留原仓",
        rebalance=rebalance,
        picks=selected,
    )
    return ordered


def _position_scores(day, row, keys, selected, vectors, base, env, betas, style, at):
    ordered = sorted(selected["rank"], key=lambda c: (-round(selected["rank"][c], 8), c))
    indices = {k: i + 1 for i, k in enumerate(ordered)}
    trial = (
        factors53.ranks({c: learning47._predict(betas, v) for c, v in vectors.items()}) if betas else {}
    )
    output = []
    for c, s in row.items():
        if not s.member:
            continue
        position = indices.get(c)
        score = selected["rank"].get(c)
        model = selected["model"].get(c)
        values = vectors.get(c)
        parts = []
        for j, key in enumerate(keys):
            parts.append(
                dict(
                    key=key,
                    value=s.features.get(key),
                    rank=(values[j] + 1) * 50 if values else None,
                    contribution=betas[j + 1] * values[j] if betas and values else None,
                )
            )
        why = s.reason or (
            "简单基准也缺少必要日线或可比成员"
            if not position
            else selected["why"]
            if selected["fallback"]
            else "该股特征不完整，使用简单基准"
            if model is None
            else ""
        )
        mix = None
        if model is not None and style == "adaptive":
            mix = dict(
                ml=env["ml"] * model / 100,
                trend=env["trend"] * (values[2] + 1) / 2,
                risk=env["lowRisk"] * (1 - values[5]) / 2,
            )
        output.append(
            dict(
                code=c,
                name=s.name,
                industry=s.industry,
                eligible=bool(position),
                picked=bool(position and position <= selected["limit"]),
                rank=position,
                missing=values is None,
                score=score,
                model=model,
                trial=trial.get(c),
                baseline=base.get(c),
                reason=why,
                parts=parts,
                asof=at,
                intercept=betas[0] if values and betas else None,
                mix=mix,
            )
        )
    return sorted(output, key=lambda v: (v["rank"] or 1000000, v["code"]))


def compute(data, params):
    p = normalize(params)
    days = data.days
    if not data.strict or len(days) < 2 or len(days) <= p["holdout"]:
        raise ValueError("结束前需要独立保留期，请增加交易日或缩短保留期")
    if data.missing:
        raise ValueError(f"{data.missing[0]} 起存在 {len(data.missing)} 个成员缺档，先选连续留档区间")
    if not data.codes:
        raise ValueError("没有可用的当时成员，请检查股票池和时段")
    keys = PRICE if p["pack"] == "price" else BROAD
    events, _ = book54.events_for(data)
    test = len(days) - p["holdout"]
    # Include only the requested slice and causal warm-up; no post-period reads.
    index = data.benchmark()
    rows = dict(book54.stream(data, keys, events, materialize=True))
    vectors = {}
    baseline = {}
    counts = []
    evidence = hashlib.sha256()
    for count, (d, row) in enumerate(rows.items(), 1):
        point52.check(data.token)
        if count == 1 or count % 5 == 0:
            data.progress(f"计算同日百分位与样本摘要 · {count} / {len(rows)}")
        vectors[d], baseline[d] = encode(row, keys)
        counts.append(dict(day=d, eligible=len(baseline[d]), complete=len(vectors[d])))
        evidence.update(
            strategy54.canonical(
                [
                    d,
                    [
                        (k, s.features, s.bar, s.opening, s.reason, s.member, s.industry)
                        for k, s in row.items()
                        if s.member
                    ],
                ]
            ).encode()
        )
    data.progress("按交易日隔离训练、验证与保留期")
    labels = targets(data, rows, vectors, p["horizon"], events, test)
    # Fit successive five-session windows, then freeze the entire final holdout.
    starts = list(range(test - 5, max(-1, test - 21), -5))[::-1] + [test]
    starts = [x for x in starts if x >= 0]
    spec = dict(capital=p["capital"], costs=p["costs"], maxPositions=5, maxWeight=20, industryCap=40)
    folds = []
    output = []
    checks = []
    books = {}
    for step, (start, stop) in enumerate(zip(starts, starts[1:] + [len(days)])):
        data.progress(f"滚动验证 · 第 {step + 1} / {len(starts)} 段")
        info, beta = fold(days, start, stop, vectors, baseline, labels, p, data.token)
        info["heldOut"] = start == test
        folds.append(info)
        books = {k: book54.Book(spec, events) for k in ("base", "ridge", "adaptive")}
        for i in range(start, stop):
            point52.check(data.token)
            d = days[i]
            row = rows[d]
            env = state(row)
            selected = {k: select(k, baseline[d], vectors[d], beta, env, info) for k in STYLES}
            cadence = (i - start) % p["horizon"] == 0 and i < stop - 1
            for k, book in books.items():
                book.open(d, row)
                book.close(d, row, index.get(d))
                a = selected.get(k)
                name = "简单基准" if not a or a["fallback"] else STYLES[k]
                orders(book, d, a["rank"] if a else baseline[d], a["limit"] if a else 5, name, cadence)
            pick = selected[p["style"]]
            if start == test:
                checks.append(
                    dict(
                        day=d,
                        env=env,
                        fallback=pick["fallback"],
                        why=pick["why"],
                        limit=pick["limit"],
                        issued=cadence,
                        count=len(pick["rank"]),
                        candidates=books[p["style"]].decisions[-1]["picks"],
                    )
                )
            if i == len(days) - 1:
                output = _position_scores(
                    d,
                    row,
                    keys,
                    pick,
                    vectors[d],
                    baseline[d],
                    env,
                    beta or info["coefficients"],
                    p["style"],
                    data.at[d],
                )
        info["outcomes"] = {k: b.curve[-1]["returnPct"] for k, b in books.items()}
    final = folds[-1]
    ledgers = {k: v.result() for k, v in books.items()}
    no_base = not any(d["eligible"] for d in counts[test:-1])
    return dict(
        meta=data.metadata,
        version=VERSION,
        params=p,
        style=STYLES[p["style"]],
        pack=PACKS[p["pack"]],
        fields={k: list(factors53.FIELDS[k]) for k in keys},
        keys=list(keys),
        fingerprint=evidence.hexdigest(),
        holdStart=days[test],
        daily=checks,
        coverage=counts,
        final=final,
        folds=folds,
        rows=output,
        comparable=not no_base and not any(v["metrics"]["stale"] for v in ledgers.values()),
        noBase=no_base,
        metrics={k: v["metrics"] for k, v in ledgers.items()},
        curve=ledgers[p["style"]]["curve"],
        _books=ledgers,
    )


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS runs57(
        id INTEGER PRIMARY KEY,created TEXT NOT NULL,summary TEXT NOT NULL,body BLOB NOT NULL)""")


def recent(db):
    return [
        dict(json.loads(raw), id=i, created=t)
        for i, t, raw in db.execute("SELECT id,created,summary FROM runs57 ORDER BY id DESC LIMIT 40")
    ]


def restore(db, k):
    if type(k) is int:
        r = db.execute("SELECT body FROM runs57 WHERE id=?", (k,)).fetchone()
        if r:
            return dict(log54.unpack(r[0]), runId=k)
    raise ValueError("未找到这次滚动验证")


def research(data, x):
    r = compute(data, x)
    r["_blob"] = log54.pack(r)
    return r


def save(db, v):
    meta = v["meta"]
    selected = v["params"]["style"]
    summary = dict(
        style=v["style"],
        pack=v["pack"],
        first=meta["first"],
        last=meta["last"],
        scope=meta["scope"],
        fingerprint=v["fingerprint"],
        fallback=v["daily"][-1]["fallback"],
        comparable=v["comparable"],
        returnPct=v["metrics"][selected]["returnPct"],
    )
    with db:
        key = db.execute(
            "INSERT INTO runs57(created,summary,body) VALUES(?,?,?)",
            (
                timing.now().isoformat(" ", timespec="seconds"),
                strategy54.canonical(summary),
                v.pop("_blob"),
            ),
        ).lastrowid
    v["runId"] = key


def home(core):
    d = point52.defaults(core)
    p = d["form"]
    p["start"] = max(d["bounds"][p["pool"]]["first"], point52.previous(p["end"], 54))
    p.update(pack="price", style="ridge", capital=100000, horizon=1, holdout=10, lookback=40)
    return dict(
        d,
        styles=STYLES,
        packs=PACKS,
        costs=execution16.validate_costs(),
        recent=recent(core.db.connection),
    )
