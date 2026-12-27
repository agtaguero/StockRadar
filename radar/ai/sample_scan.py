"""A reproducible, entirely artificial scanner input. Never reads actual names or prices."""

from statistics import median

from radar.ai import decision_inputs
from radar.market import industry_groups
from radar.market.snapshots import dump

SIZE = 5300
DAY = "2026-12-14"


def _universe():
    # The evidence verifier requires syntactically valid symbols. Codes may coincide with
    # real listings. The labels, values and associations below have no connection to them.
    prefixes = ("001", "002", "600", "603", "300", "688")
    groups = {k: [] for k in industry_groups.TITLES}
    letters = tuple(groups)
    rows = []
    for i in range(SIZE):
        j, k = divmod(i, len(prefixes))
        c = prefixes[k] + f"{j:03d}"
        key = letters[(i * 7) % len(letters)]
        when = DAY + f" 09:59:{30 + (i * 17) % 30:02}"
        last = 400 + (i * 271) % 8400
        price = round(last * (1 + ((i * 67) % 1501 - 750) / 10000))
        opened = round(last * (1 + ((i * 59) % 801 - 400) / 10000))
        lo, hi = min(price, opened) - 6, max(price, opened) + 9
        row = dict(
            code=c,
            name=f"示例{i + 1:04}",
            at=when,
            industry=key,
            price=price / 100,
            pct=round((price / last - 1) * 100, 2),
            openPct=round((opened / last - 1) * 100, 2),
            rangePct=round((hi - lo) / last * 100, 2),
            location=round((price - lo) / (hi - lo) * 100, 1),
            amountYi=((i * 617) % 200000 + 1000) / 10000,
            turnoverPct=((i * 379) % 1000 + 12) / 100,
            peHint=((i * 941) % 5000 + 900) / 100,
            pbHint=((i * 89) % 600 + 49) / 100,
        )
        groups[key].append(row)
        rows.append(row)
    sectors = {}
    for key, group in groups.items():
        group.sort(key=lambda r: r["pct"])
        for i, row in enumerate(group):
            row["industryGap"] = round(row["pct"] - industry_groups._excluding(group, i), 4)
        stamps = [r["at"] for r in group]
        sectors[key] = dict(first=min(stamps), last=max(stamps), count=len(group))
    prices = [r["pct"] for r in rows]
    meta = dict(
        day=DAY,
        started=DAY + " 09:59:30",
        observed=DAY + " 10:00:00",
        valid=len(rows),
        breadth=dict(
            up=sum(p > 0 for p in prices),
            down=sum(p < 0 for p in prices),
            flat=prices.count(0),
            medianPct=median(prices),
        ),
        industries=sectors,
    )
    return rows, meta


def sample(size):
    """Exercise one of the longest input batches. Always use the production partitioner."""
    batch = decision_inputs.configuration({"batch": size})["batch"]
    rows, meta = _universe()
    parts = decision_inputs.chunks(rows, batch)
    i = max(range(len(parts)), key=lambda i: len(dump(parts[i])))
    part = decision_inputs.scout_message(dict(meta, index=i, parts=len(parts)), parts[i])
    return dict(
        sample="仅作批量格式测试。代码为占位符，名称、行情、行业分类和时间均为虚构，不能用于交易。",
        **part,
    )
