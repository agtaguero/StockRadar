"""Manual dual-feed comparison. No cache, alert, database or order side effects."""

import ssl
import time
from collections import Counter
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations

from radar.base import timing
from radar.base.timing import now
from radar.market import feed_policy as sources17
from radar.market import opening as opening461
from radar.market import quotes as feeds

_MAX_SKEW = 15


def _price(quote):
    # Tencent publishes indices to two decimals. Sina can publish up to four.
    return Decimal(str(quote["price"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _compare(left, right, clock):
    if not left or not right:
        missing = "腾讯证券、新浪财经" if not left and not right else "新浪财经" if left else "腾讯证券"
        return "缺失", f"{missing}未返回有效报价"
    first, second = (datetime.fromisoformat(q["time"]) for q in (left, right))
    if first.date() != second.date():
        return "日期冲突", "两源报价日期不同，未比较价格"
    if max(first, second) > clock:
        return "过期", "报价时间晚于北京时间，请检查系统时钟"
    if min(left["volume"], right["volume"]) <= 0:
        return "过期", "缺少有效成交量，请核对停牌状态"
    labels = [timing.quality(q, clock, "live") for q in (left, right)]
    if labels == [timing.STALE, timing.STALE]:
        return "过期", "两源均非当前时段的有效报价"
    # Post-close provider publication times often differ by tens of minutes.
    closed = min(first.hour, second.hour) >= 15
    gap = int(abs((first - second).total_seconds()))
    if not closed and max(first.hour, second.hour) >= 15:
        return "时间差", "仅一源已更新收盘价，请稍后重试"
    if not closed and gap > _MAX_SKEW:
        return "时间差", f"报价相差 {gap} 秒，超过 {_MAX_SKEW} 秒，请稍后重试"
    if timing.STALE in labels:
        source = left["source"] if labels[0] == timing.STALE else right["source"]
        return "过期", f"{source}报价不符合当前时段的时效要求"
    if _price(left) != _price(right):
        return "价格冲突", "同日收盘价不同，请核实" if closed else f"价格不同，采样相差 {gap} 秒"
    return "一致", "同日收盘价一致" if closed else f"价格一致，采样相差 {gap} 秒"


def check(codes: list[str]) -> dict:
    """Collect both sources independently, retaining every requested symbol once."""
    rows, errors = feeds.fetch_quote_pairs(codes)
    clock = now()
    counts = Counter()
    for row in rows:
        refs = {
            key: item
            for key, raw in row.get("references", {}).items()
            if (item := opening461.visible(raw, clock))
        }
        row["references"] = refs
        if refs:
            row["name"] = next(iter(refs.values()))["name"]
            status, reason = "盘前参考", "竞价数据仅供查看，09:30 后再核对实时报价"
            for key, source in (("tencent", "腾讯证券"), ("sina", "新浪财经")):
                if key not in refs and not row[key]:
                    status, reason = "缺失", f"{source}未返回有效报价，另一路仅有盘前数据"
        else:
            status, reason = _compare(row["tencent"], row["sina"], clock)
        row.update(status=status, reason=reason)
        counts[status] += 1
    return dict(
        checked=clock.isoformat(" ", timespec="seconds"),
        total=len(rows),
        matched=counts["一致"],
        conflicts=counts["日期冲突"] + counts["价格冲突"],
        missing=counts["缺失"],
        delayed=counts["时间差"] + counts["过期"],
        preopen=counts["盘前参考"],
        rows=rows,
        errors=errors,
    )


def diagnose() -> str:
    """Check system trust and each provider independently, using only the SSE Composite."""
    symbol = "sh000001"
    lines = ["公开样本 · 上证指数（sh000001）"]
    try:
        context = ssl.create_default_context()
        count = context.cert_store_stats()["x509_ca"]
        lines.append(f"系统 HTTPS 信任库已加载 {count} 张 CA 证书，按系统设置校验证书与主机名。")
    except (OSError, ValueError):
        lines.append("系统证书库加载失败，请检查程序安装和本机证书。")
    quotes = {}
    for i, name in enumerate(sources17.NAMES):
        start = time.monotonic()
        try:
            page = feeds.quote_page([symbol], i)
            q = page.get(symbol)
        except feeds.FeedError as exc:
            lines.append(f"{name} · 检查失败 · {exc}")
            continue
        elapsed = round(1000 * (time.monotonic() - start))
        detail = "已响应，缺少有效报价"
        clock = timing.now()
        ref = opening461.visible(getattr(page, "references", {}).get(symbol), clock)
        if ref:
            status = f"已撮合 {ref['matched']:.2f} 点" if "matched" in ref else "尚无开盘成交"
            detail = (
                f"{opening461.stage(clock)} · {status} · 昨收参考 {ref['prev']:.2f} 点 · {ref['time']}"
            )
        elif q:
            quotes[name] = q
            detail = f"{q['price']:.2f} 点 · {q['time']} · {timing.quality(q, timing.now(), 'live')}"
        lines.append(f"{name} · HTTPS 证书验证通过 · {elapsed} ms · {detail}")
    clock = timing.now()
    if opening461.stage(clock) and len(quotes) < 2:
        lines.append("盘前参考不参与实时报价一致性核对。")
    elif len(quotes) < 2:
        lines.append("可用报价不足两份，无法判断一致性。")
    for a, b in combinations(quotes, 2):
        label, reason = _compare(quotes[a], quotes[b], clock)
        # Different ticks during continuous trading need not have the same price.
        # Keep the stricter crosscheck policy unchanged outside this connectivity report.
        if (
            label == "价格冲突"
            and timing.phase(clock) == timing.LIVE
            and quotes[a]["time"] != quotes[b]["time"]
        ):
            label = "采样时点不同"
            reason += "，请以同一时刻的价格核对"
        lines.append(f"{a} / {b} · {label} · {reason}")
    lines.append(f"北京时间 {clock:%Y-%m-%d %H:%M:%S} · 仅供诊断，不更新行情或监测。")
    return "\n".join(lines)
