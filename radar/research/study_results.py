"""Paired, day-weighted evidence for fixed holding periods. Returns use percent."""

import math
import random
from collections import Counter, defaultdict
from statistics import fmean

from radar.market import execution as execution16
from radar.research import benchmark_comparison as comparison64
from radar.research import price_tape as tape64
from radar.research import replay as replay64
from radar.research import selection as recommend50
from radar.research import study_inputs as history64

MIN_DAYS = 60
MIN_DISJOINT = 20
DRAWS = 3000


def limits():
    """Theoretical lower bounds with a signal every day, no gaps and no delays.

    After the first close each holding uses H + 1 opens including both legs.
    Entry on a previous exit day is not a new disjoint observation.
    """
    return dict(
        signals=MIN_DAYS,
        intervals=MIN_DISJOINT,
        sessions=history64.MAX_SESSIONS,
        minimum={
            str(h): max(MIN_DAYS + h + 1, 1 + MIN_DISJOINT * (h + 1))
            for periods in replay64.TERMS.values()
            for h in periods
        },
    )


def _interval(values, block, token):
    """Circular moving-block bootstrap. Preserve serial dependence across adjacent entries."""
    n = len(values)
    if n < 2 * block:
        return None, None
    rng = random.Random(64000 + block - replay64.DELAY - 1)
    # Prefix sums keep the resampling cost independent of block width.
    prefix = [0.0]
    for v in values + values[:block]:
        prefix.append(prefix[-1] + v)
    totals = [prefix[i + block] - prefix[i] for i in range(n)]
    chunks, rest = divmod(n, block)
    means = []
    for b in range(DRAWS):
        if not b % 100:
            tape64.check(token)
        total = sum(totals[rng.randrange(n)] for _ in range(chunks))
        if rest:
            i = rng.randrange(n)
            total += prefix[i + rest] - prefix[i]
        means.append(total / n)
    means.sort()
    return means[math.ceil(0.025 * DRAWS) - 1], means[math.ceil(0.975 * DRAWS) - 1]


def _disjoint(rows):
    """No overlapping entry or exit day, including forced sales delayed by a halt."""
    independent = 0
    peak = equity = 1.0
    end = -1
    drawdown = 0.0
    for row in rows:
        if row["begin"] <= end:
            continue
        independent += 1
        end = row["end"]
        equity *= 1 + row["net"] / 100
        peak = max(peak, equity)
        drawdown = max(drawdown, 100 * (1 - equity / peak))
    return independent, drawdown if independent else None


def _metrics(rows):
    independent, drawdown = _disjoint(rows)
    worst = min(rows, key=lambda r: r["net"], default=None)
    metrics = {
        k: fmean(row[k] for row in rows) if rows else None
        for k in ("net", "gross", "peer", "peerGross", "excess", "index")
    }
    return dict(
        metrics,
        n=len(rows),
        independent=independent,
        drawdown=drawdown,
        worst=worst["net"] if worst else None,
        worstDay=worst["day"] if worst else "",
        indexExcess=metrics["net"] - metrics["index"] if rows else None,
    )


def _counts(rows, group):
    counts = Counter(comparison64.Basket(0).counts())
    for row in rows:
        counts.update(row[group])
    return dict(counts)


def summarize(rows, h, token=None):
    paired = [r for r in rows if r["status"] == "ok"]
    s = _metrics(paired)
    # Counts on all dates include diagnostic failures, even on paired exclusions.
    selected = _counts(rows, "selected")
    peers = _counts(rows, "peers")
    orders = sum(r["selected"]["orders"] for r in paired)
    filled = sum(r["selected"]["filled"] for r in paired)
    by_year = defaultdict(list)
    refusals = Counter()
    for r in rows:
        refusals.update(r["refused"])
        bucket = by_year[r["day"][:4]]
        if r["status"] == "ok":
            bucket.append(r)
    years = [dict(_metrics(bucket), year=y) for y, bucket in sorted(by_year.items())]
    skips = Counter(r["status"] for r in rows if r["status"] != "ok")
    block = h + replay64.DELAY + 1
    lo, hi = _interval([r["excess"] for r in paired], block, token)
    if s["n"] < MIN_DAYS or s["independent"] < MIN_DISJOINT or not filled or lo is None:
        verdict = "证据不足"
    elif hi < 0:
        verdict = "历史上落后"
    elif lo > 0:
        verdict = "历史上领先"
    else:
        verdict = "未证明有效"
    return dict(
        s,
        h=h,
        orders=orders,
        filled=filled,
        fillPct=100 * filled / orders if orders else None,
        selected=selected,
        peers=peers,
        refused=dict(refusals),
        low=lo,
        high=hi,
        block=block,
        skips=dict(skips),
        signals=len(rows),
        years=years,
        verdict=verdict,
    )


def evaluate(book, costs, token, post):
    fees = execution16.validate_costs(costs)
    issues = book.issues.copy()
    by_duration = defaultdict(list)
    for row in comparison64.compare(book, fees, token, post, issues):
        by_duration[row["h"]].append(row)
    post("汇总逐日对照与区块抽样区间")
    groups = {}
    details = {}
    for kind, terms in replay64.TERMS.items():
        if kind == "long" and book.basis != "published":
            continue
        groups[kind] = []
        for h in terms:
            tape64.check(token)
            rows = by_duration[h]
            result = summarize(rows, h, token)
            groups[kind].append(result)
            details[str(h)] = list(reversed(rows))
    warning = {
        "rebuild": "未含已退市股票，结果可能偏高。现有范围重建，可能含事后补录的原始价格。",
        "demo": "全部为示例数据，结论仅用于学习如何读表。",
        "market": "按当日沪深留档。缺失日期不补入今天的股票。",
        "local": "限当日本地股票池，不能代表全市场。",
        "published": "仅限次日开盘前已有同版筛选依据的真实名单。与历史回放分开统计。",
    }[book.basis]
    tape64.check(token)
    return dict(
        basis=book.basis,
        label=history64.BASIS[book.basis],
        warning=warning,
        first=book.days[book.start],
        through=book.days[-1],
        sessions=len(book.days) - book.start,
        stocks=len(book.stocks),
        version=recommend50.VERSION,
        calibration=dict(book.calibration),
        budget=replay64.BUDGET,
        costs=fees,
        groups=groups,
        details=details,
        issues={k: v for k, v in issues.items() if v},
    )
