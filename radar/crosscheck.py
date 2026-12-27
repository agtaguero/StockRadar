"""Manual dual-feed comparison. No cache, alert, database or order side effects."""

from collections import Counter
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from . import feeds, opening461, timing
from .timing import now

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
