"""Build bounded, timestamped model inputs from public observations and a paper book."""

import hashlib
import math
import re
import unicodedata
from datetime import datetime

from radar.ai import capabilities as modelprofile50
from radar.ai import decision_protocol
from radar.ai import order_feedback as feedback50
from radar.ai import position_evidence as thesis50
from radar.backtest import five_sessions as session47
from radar.backtest import lots as lots50
from radar.backtest import order_book as depth50
from radar.base import price_rules, timing
from radar.market import execution as execution16
from radar.market import industry_groups as sector50
from radar.market import inputs as research50
from radar.market import snapshots as market
from radar.market import volume_units as volume50
from radar.market.snapshots import dump
from radar.research.screen_inputs import (
    BATCH_SIZE,
    COLUMNS,
    EXTENDED_COLUMNS,
    MAX_RESEARCH,
    SHORTLIST,
    STALE_SECONDS,
    features,
)

DEFAULTS = dict(
    capital=100000,
    slots=5,
    maxPct=30,
    batch=600,
    requests=36,
    scans=1,
    tokenLimit=0,
    outputLimit=2048,
    requestGap=11,
    strictCoverage=0,
    liveFlow=0,
    priceReview=0,
    rebalance=0,
)
BOUNDS = {
    "capital": (10000, 10000000),
    "slots": (1, 10),
    "maxPct": (5, 100),
    "batch": BATCH_SIZE,
    "requests": (4, 120),
    "scans": (1, 3),
    "tokenLimit": (0, 100_000_000),
    "outputLimit": (2048, 8192),
    "requestGap": (11, 90),
    "strictCoverage": (0, 1),
    "liveFlow": (0, 1),
    "priceReview": (0, 1),
    "rebalance": (0, 1),
}
BATCH_LIFE = 3600
# These are the only validation hints that can accompany a later scheduled request.
# A failed answer or service error must never become a subsequent model instruction.
REMINDERS = {
    "proof": "请重新判断。每个标的仅引用该行实际有值的2到4个不同数字字段。理由解释这些字段的含义，勿抄数字或补充消息。",
    "short": "上次回答没有正常结束。仅返回一个完整 JSON，文字精简，保留规定的理由、风险和依据。",
    "shape": "请按给定格式独立重新判断。仅返回一个完整 JSON，不得重名、多写或漏写字段，核对代码、类型、数量及取值范围。",
}


def reminder(size, error):
    if "截断" in error:
        return "short"
    if not size:
        return ""
    return "proof" if any(word in error for word in ("证据", "个股理由", "字段依据")) else "shape"


SERIES = ("pct5", "pct20", "ma20", "volRatio", "drawdown60")
PEERS = ("pePeerCount", "pePeerMedian", "pePercentile", "pbPeerCount", "pbPeerMedian", "pbPercentile")
EXTRA = (
    *SERIES,
    *PEERS,
    *research50.DISCLOSURE_UNITS,
    "flowWan",
    "roe",
    "profitGrowth",
    "debt",
    "revenueGrowth",
    "operatingCashYi",
    "margin",
    "pe",
    "pb",
    "pnlPct",
    "capYi",
)


def configuration(raw):
    if not isinstance(raw, dict) or raw.keys() - DEFAULTS.keys():
        raise ValueError("请核对本轮云端模拟参数")
    cfg = {**DEFAULTS, **raw}
    for k, (a, b) in BOUNDS.items():
        if type(cfg[k]) is not int or not a <= cfg[k] <= b:
            raise ValueError(f"模拟参数超出范围，请填写 {a} 至 {b} 的整数")
    return cfg


def session_end(t):
    if t.hour < 12:
        return t.replace(hour=11, minute=30, second=0, microsecond=0)
    return datetime.combine(t.date(), session47.CUTOFF)


def remaining(t):
    """Continuous trading time only. The scheduled review delay is still wall time."""
    afternoon = t.replace(hour=13, minute=0, second=0, microsecond=0)
    start = t.replace(hour=9, minute=30, second=0, microsecond=0)
    periods = ((start, session_end(start)), (afternoon, session_end(afternoon)))
    seconds = sum(max(0, (b - max(t, a)).total_seconds()) for a, b in periods)
    return round(seconds / 60, 2)


def gap(config):
    return config.get("requestGap", DEFAULTS["requestGap"])


def cost_hint(config, listed):
    batches = math.ceil(max(listed, market.MIN_LIST) / config["batch"])
    return dict(
        batches=batches,
        daily=config["requests"],
        weekly=config["requests"] * 5,
        scans=config["scans"],
        minCalls=batches + 1,
        minSeconds=batches * gap(config),
        estimate=max(listed, market.MIN_LIST) * 106,
        chars=65536,
        outputTokens=modelprofile50.output_limit(config.get("outputLimit", 2048)),
        tokenLimit=config["tokenLimit"],
    )


def title(v):
    return re.sub(r"[^一-龥A-Za-z0-9*]", "", unicodedata.normalize("NFKC", str(v)))[:14]


def fact(q):
    return dict(code=q["code"], name=title(q["name"]), at=q["time"], **features(q))


def _safe_rows(rows):
    # The submitter can never pass through arbitrary watchlist fields, model text or article bodies.
    return [
        {
            k: v
            for k, v in row.items()
            if v is not None
            and (
                k in ("code", "at", "name")
                or k == "step"
                and type(v) is int
                and v in (1, 100)
                or k == "industry"
                and isinstance(v, str)
                and v in sector50.TITLES.values()
                or k in ("noticeAt", "scanAt", "liveFlowAt", "heldPeakAt", "heldTroughAt")
                and isinstance(v, str)
                and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:]{8}", v)
                or k in ("seriesDay", "flowDay", "reportDay", "reportPublished", "valuationDay")
                and isinstance(v, str)
                and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v)
                or k in decision_protocol.UNITS
                and type(v) in (int, float)
                and math.isfinite(v)
            )
        }
        for row in rows
    ]


def live_sample(frame, t):
    """Both the optional check and actual trading require a fresh, same-session receipt."""
    if not frame.get("complete") or frame["listed"] < market.MIN_LIST:
        raise ValueError("本轮要求完整的沪深清单（5000 只以上）。当前清单不足，未调用模型。")
    if (
        frame["date"] != str(t.date())
        or frame["phase"] != timing.LIVE
        or not session47.window(t) == "live"
    ):
        raise ValueError("等候本交易日的全市场盘中报价")
    start = datetime.fromisoformat(frame["started"])
    end = datetime.fromisoformat(frame["observed"])
    if (
        start > end
        or end > t
        or (t - end).total_seconds() > STALE_SECONDS
        or (t - start).total_seconds() > 300
    ):
        raise ValueError("全市场采集耗时过长，需重新获取")
    if session47.window(start) != "live" or start.hour < 12 <= t.hour:
        raise ValueError("采集跨越交易时段，请重新获取")
    return eligible(frame, t, "live")


def eligible(frame, t, period):
    rows = []
    excluded = {}
    for c, q in sorted(frame["quotes"].items()):
        if not market.stock(c):
            continue
        try:
            reason = session47._check(q, t, False, period)
        except (TypeError, ValueError, KeyError, OverflowError):
            reason = "异常数据"
        if reason:
            excluded[reason] = excluded.get(reason, 0) + 1
            continue
        if c == q["code"]:
            rows.append(fact(q))
        else:
            excluded["代码不符"] = excluded.get("代码不符", 0) + 1
    if len(rows) > frame["listed"]:
        raise ValueError("报价数量和清单不符")
    return rows, excluded


def population(frame, t):
    """A close sample must never become eligible for model requests."""
    rows, excluded = live_sample(frame, t)
    if len(rows) < frame["listed"] * 0.80:
        raise ValueError(f"可研究报价覆盖不足八成（{len(rows)} / {frame['listed']}），暂停本次初选")
    return rows, excluded


def chunks(rows, n):
    """Balance board counts without ranking or looking at prices. Rotate the order every day."""
    if not rows:
        return []
    weighted = []
    columns = EXTENDED_COLUMNS if any("industryGap" in row for row in rows) else COLUMNS
    for row in rows:
        entry = [row.get(k) if k != "at" else row[k][11:] for k in columns]
        key = (row["at"][:10] + "/" + row["code"]).encode("ascii")
        digest = hashlib.blake2s(key, digest_size=16).digest()
        weighted.append((market.classify(row["code"]), digest, len(dump(entry)) + 1, entry))
    weighted.sort(key=lambda r: (r[0], r[1]))
    count = max(math.ceil(len(rows) / n), math.ceil(sum(r[2] for r in weighted) / 62000))
    while count <= MAX_RESEARCH:
        # Each board is one consecutive interval, distributed round-robin across all groups.
        groups = [weighted[i::count] for i in range(count)]
        if all(sum(r[2] for r in g) <= 62000 for g in groups):
            return [[r[3] for r in sorted(g, key=lambda r: r[1][8:])] for g in groups]
        count += 1
    raise ValueError("初选批次超出可用范围，已停止。请增大每批数量")


def distribution(parts):
    boards = {}
    for i, group in enumerate(parts):
        for row in group:
            key = market.classify(row[0])
            if key not in boards:
                boards[key] = [0] * len(parts)
            boards[key][i] += 1
    return dict(method="boards-v1", sizes=[len(g) for g in parts], boards=boards)


def _breadth(scan):
    # Copy only the figures computed by the scanner, never unstructured provider text.
    keys = ("up", "down", "flat", "medianPct")
    b = scan.get("breadth", {})
    if not all(type(b.get(k)) in (float, int) and math.isfinite(b[k]) for k in keys):
        return None
    return dict(
        started=scan["started"],
        observed=scan["observed"],
        valid=scan["valid"],
        **{k: b[k] for k in keys},
    )


def _industries(scan):
    # Only transmit standard labels and counts, never raw issuer records or private sector strings.
    out = {}
    for key, label in sector50.TITLES.items():
        row = scan.get("industries", {}).get(key)
        if (
            not isinstance(row, dict)
            or type(row.get("count")) is not int
            or not 4 <= row["count"] <= market.MAX_LIST
        ):
            continue
        first, last = row.get("first"), row.get("last")
        if (
            all(
                isinstance(at, str)
                and re.fullmatch(r"[0-9-]{10} [0-9]{2}:[0-9]{2}:[0-9]{2}", at)
                and at[:10] == scan["day"]
                for at in (first, last)
            )
            and first <= last
        ):
            out[key] = dict(label=label, count=row["count"], first=first[11:], last=last[11:])
    return out


def scout_message(scan, part):
    extended = part and len(part[0]) == len(EXTENDED_COLUMNS)
    return dict(
        day=scan["day"],
        part=scan["index"] + 1,
        snapshot=_breadth(scan),
        parts=scan["parts"],
        limit=min(SHORTLIST, MAX_RESEARCH // scan["parts"]),
        columns=EXTENDED_COLUMNS if extended else COLUMNS,
        **({"industries": _industries(scan)} if extended else {}),
        rows=part,
    )


def _execution_facts(row, q, state):
    """Give an attainable order size without making any stock selection or reserving money."""
    code = q["code"]
    qty = execution16.minimum(code)
    row["lot"] = qty
    staged = state["config"].get("rebalance")
    if staged:
        row["step"] = execution16.step(code)
    prev = state.get("lastPrices", {}).get(code)
    if prev and prev["time"] < q["time"] and prev["time"][:10] == q["time"][:10]:
        row["sinceLastPct"] = round(100 * (q["price"] / prev["price"] - 1), 3)
        row["elapsedMin"] = round(
            (datetime.fromisoformat(q["time"]) - datetime.fromisoformat(prev["time"])).total_seconds()
            / 60,
            2,
        )
    if (
        qty * 100 > q["volume"]
        or (not staged and code in state["book"]["holdings"])
        or q.get("limitUp")
        and q["price"] >= q["limitUp"]
    ):
        return
    try:
        estimated = execution16._fill(
            code,
            False,
            price_rules.price_fen(q["price"]),
            price_rules.price_fen(q["prev"]),
            state["config"]["costs"],
            qty,
            None,
            0,
        )
    except (TypeError, ValueError):
        return
    row["minBuy"] = math.ceil(-estimated["cashFlow"])


def _fit(packet):
    """Keep every candidate and every position. If necessary remove lower-priority columns uniformly."""
    for group in (
        tuple(research50.DISCLOSURE_UNITS),
        tuple(depth50.UNITS),
        ("entryChecks",),
        ("elapsedMin", "sinceLastPct", "drawdown60", "volRatio", "capYi"),
        ("vwap", "vwapGapPct", "volumeShares"),
        ("liveBigWan", "liveSuperWan"),
        ("notices7", "caution7", "earnings7", "noticeAt"),
        PEERS,
        ("revenueGrowth", "margin", "operatingCashYi", "pe", "pb", "valuationDay"),
        ("location", "turnoverPct", "openPct", "peHint", "pbHint", "rangePct"),
        ("industry", "scanAt", "scanPrice", "sinceScanPct"),
        ("liveFlowAt", "liveMainWan"),
    ):
        if len(dump(packet)) <= 65536:
            break
        if group == ("entryChecks",):
            if packet.pop("entryChecks", None):
                packet.setdefault("omitted", []).extend(group)
            continue
        if not any(k in row for k in group for row in packet["rows"]):
            continue
        packet.setdefault("omitted", []).extend(group)
        for row in packet["rows"]:
            for k in group:
                row.pop(k, None)
    return packet


def _since_scan(row, q, pick):
    """Use only the verified original quote in this day's shortlist, never its free text."""
    start = pick.get("origin")
    if not isinstance(start, dict):
        return
    when = start.get("at")
    value = start.get("price")
    current = row["at"]
    if not (
        isinstance(when, str)
        and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}", when)
        and when[:10] == current[:10]
        and when <= current
        and price_rules.price_fen(value)
        and (when < current or value == q["price"])
        and round((value / q["prev"] - 1) * 100, 3) == start.get("pct")
    ):
        return
    row.update(scanAt=when, scanPrice=value, sinceScanPct=round((q["price"] / value - 1) * 100, 3))
    key = start.get("industry")
    if isinstance(key, str) and key in sector50.TITLES:
        row["industry"] = sector50.TITLES[key]


def decision_message(state, quotes, t, extras, *, trigger=None, flows=None):
    """Construct a new outbound allowlist each time. No free text from any previous call."""
    book = state["book"]
    positions = {}
    for c, h in book["holdings"].items():
        positions[c] = dict(
            qty=h["qty"],
            costYuan=round(h["cost"] / 100 / h["qty"], 3),
            mark=h["mark"] / 100,
            asof=h["asof"],
            opened=h["opened"],
            frozen=c in state["frozen"],
            quoted=c in quotes,
            sellable=c in quotes and h["opened"][:10] < str(t.date()) and c not in state["frozen"],
        )
        if state["config"].get("rebalance"):
            fresh = c in quotes and c not in state["frozen"]
            qty = lots50.available(h, str(t.date())) if fresh else 0
            positions[c].update(
                sellable=bool(qty),
                sellableQty=qty,
                extraYuan=lots50.capacity(state["config"], h, price_rules.price_fen(quotes[c]["price"])) // 100
                if fresh
                else 0,
            )
    picks = {p["code"]: p for p in state.get("candidates", []) if isinstance(p, dict) and "code" in p}
    rows = []
    for code, q in sorted(quotes.items()):
        if not market.stock(code):
            continue
        row = fact(q)
        _since_scan(row, q, picks.get(code, {}))
        row["capYi"] = q.get("capYi")
        _execution_facts(row, q, state)
        row.update(depth50.current(q, t))
        if avg := volume50.average(q):
            # Preserve the numerator to cents for independent verification after the request.
            row.update(avg, amountYi=round(q["amount"] / 1e8, 10), volumeShares=q["volume"])
        if state["config"].get("liveFlow") and flows is not None:
            row.update(flows.get(code, q, t))
        extra = extras.get(code, {})
        matches = (
            extra.get("seriesDay") == market.asof(t)
            and price_rules.price_fen(q["prev"])
            and price_rules.price_fen(extra.get("seriesClose")) == price_rules.price_fen(q["prev"])
        )
        for k in (*EXTRA, "seriesDay", "flowDay", "reportDay", "reportPublished", "valuationDay"):
            if k in (*PEERS, "pe", "pb", "valuationDay") and extra.get("valuationDay") != market.asof(t):
                continue
            if k in (*SERIES, "seriesDay") and not matches:
                continue
            if k in ("flowDay", "flowWan") and (
                extra.get("flowDay") != market.asof(t) or not research50.number(extra.get("flowWan"))
            ):
                continue
            if k in extra:
                row[k] = extra[k]
        if stamp := extra.get("noticeAt"):
            try:
                captured = datetime.fromisoformat(stamp)
                counts = [extra.get(k) for k in ("notices7", "caution7", "earnings7")]
                if (
                    not captured.tzinfo
                    and market.stamp(captured) == stamp
                    and 0 <= (t - captured).total_seconds() <= 14400
                    and all(type(val) is int and 0 <= val <= 10 for val in counts)
                    and counts[0] >= max(counts[1:])
                ):
                    row.update(
                        noticeAt=stamp, notices7=counts[0], caution7=counts[1], earnings7=counts[2]
                    )
            except (TypeError, ValueError):
                pass
        if code in positions:
            row["pnlPct"] = round(
                (q["price"] * 100 * book["holdings"][code]["qty"] / book["holdings"][code]["cost"] - 1)
                * 100,
                2,
            )
        rows.append(row)
    cfg = state["config"]
    idx = quotes.get(market.INDEX)
    checks = thesis50.attach(state, rows, decision_protocol.DECISION_UNITS, t, STALE_SECONDS)
    return _fit(
        dict(
            now=market.stamp(t),
            snapshot=_breadth(state["scan"]),
            remainingScans=max(0, cfg["scans"] - state["today"]["scans"]),
            day=state["dates"].index(str(t.date())) + 1,
            days=5,
            ending=state["dates"][-1],
            initial=cfg["capital"],
            cash=book["cash"] / 100,
            positions=positions,
            **({"entryChecks": checks} if checks else {}),
            account=feedback50.account(state, quotes),
            previous=feedback50.previous(state, t),
            maxStocks=cfg["slots"],
            perStock=int(cfg["capital"] * cfg["maxPct"] / 100),
            costs=cfg["costs"],
            index300=dict(at=idx["time"], pct=market.pct(idx)) if idx else None,
            remainingCalls=max(0, state["today"]["callsLeft"] - 1),
            remainingTradingMin=remaining(t),
            sessionEnds=session_end(t).strftime("%H:%M"),
            callsUsedBeforeThis=state["today"]["calls"],
            lastScanBatches=state["scan"].get("parts", 0),
            **({"priceReview": True} if cfg.get("priceReview") else {}),
            **({"rebalance": True} if cfg.get("rebalance") else {}),
            **({"priceTrigger": trigger} if trigger and cfg.get("priceReview") else {}),
            rows=_safe_rows(rows),
            activity=[
                dict(
                    code=r["code"],
                    time=r["time"],
                    action="buy" if r["side"] == "买入" else "sell",
                    qty=r["qty"],
                    price=r["price"] / 100,
                    fees=r["fees"] / 100,
                    netPnl=r["pnl"] / 100 if r["pnl"] is not None else None,
                )
                for r in book["trades"][-10:]
            ],
        )
    )
