"""Independent check of recommendation summaries using published daily detail fields.

Used by tests/integration/history_sample64.py --verify. This checks the arithmetic from
orders and daily peer returns onward. It does not reselect the stocks, price
the individual trades, or validate the data provider.
"""

from collections import Counter
from math import ceil, fsum, isclose
from random import Random


def _expect(actual, expected, field):
    if expected is None:
        assert actual is None, (field, actual)
    else:
        assert isclose(actual, expected, abs_tol=1e-9, rel_tol=0), (field, actual, expected)


def _interval(values, h):
    # Deliberately sample individual dates, without using cumulative sums.
    n = len(values)
    width = h + 6
    if n < width * 2:
        return None, None
    rng = Random(64000 + h)
    doubled = values * 2
    means = []
    for _ in range(3000):
        resampled = []
        while len(resampled) < n:
            offset = rng.randrange(n)
            resampled.extend(doubled[offset : offset + width])
        means.append(fsum(resampled[:n]) / n)
    means.sort()
    return tuple(means[ceil(3000 * p) - 1] for p in (0.025, 0.975))


def _period(rows, stats):
    assert stats["n"] == len(rows)
    for field in ("net", "gross", "peer", "peerGross", "index", "excess", "indexExcess"):
        average = fsum(row[field] for row in rows) / len(rows) if rows else None
        _expect(stats[field], average, field)
    chosen = []
    assets = [1.0]
    losses = []
    for row in rows:
        if not chosen or row["buyDay"] > chosen[-1]["settled"]:
            chosen.append(row)
            assets.append(assets[-1] * (100 + row["net"]) / 100)
            losses.append(100 * (max(assets) - assets[-1]) / max(assets))
    assert stats["independent"] == len(chosen)
    _expect(stats["drawdown"], max(losses, default=None), "drawdown")
    lowest = min(rows, key=lambda r: r["net"], default={})
    _expect(stats["worst"], lowest.get("net"), "worst")
    assert stats["worstDay"] == lowest.get("day", "")


def _recount(book, dates, row, h):
    i = dates[row["day"]]
    buy, due = i + 1, i + 1 + h
    assert row["buyDay"] == book.days[buy] and row["due"] == book.days[due]
    assert due <= dates[row["settled"]] <= due + 5
    orders = row["orders"]
    assert len({o["code"] for o in orders}) == len(orders) == row["selected"]["orders"] > 0
    assert row["selected"]["filled"] == sum(o["qty"] > 0 for o in orders)
    for order in orders:
        if order["state"] == "rejected":
            assert order["qty"] == order["net"] == order["gross"] == 0
        else:
            assert order["state"] in ("closed", "marked") and order["qty"] > 0
            assert row["due"] <= order["exit"] <= row["settled"]
    # Per-name budget CNY 20,000. Order P/L is integer fen. Include unspent cash.
    net, gross = (sum(o[k] for o in orders) / (20000 * len(orders)) for k in ("net", "gross"))
    prices = book.benchmark.open
    index = (prices[due] - prices[buy]) * 100 / prices[buy]
    actual = dict(net=net, gross=gross, index=index, excess=net - row["peer"], indexExcess=net - index)
    for field in ("net", "gross", "index", "excess"):
        _expect(row[field], actual[field], field)
    return dict(row, **actual)


def verify(book, report):
    """Check every term, including short samples, annual breakdowns and confidence limits."""
    if not __debug__:
        raise RuntimeError("Run without -O for verification")
    assert report["budget"] == 20000
    expected = {"short": [1, 3, 5], "swing": [10, 20, 30]}
    if book.basis == "published":
        expected["long"] = [120, 250]
    assert {k: [s["h"] for s in v] for k, v in report["groups"].items()} == expected
    assert set(report["details"]) == {str(h) for horizons in expected.values() for h in horizons}
    dates = {d: i for i, d in enumerate(book.days)}
    for kind, terms in report["groups"].items():
        for stats in terms:
            h = stats["h"]
            details = report["details"][str(h)]
            assert stats["block"] == h + 6
            assert all(r["kind"] == kind and r["h"] == h for r in details)
            days = [row["day"] for row in details]
            assert days == sorted(set(days), reverse=True)
            assert len(days) == stats["signals"]
            assert Counter(r["status"] for r in details if r["status"] != "ok") == stats["skips"]
            rows = [_recount(book, dates, r, h) for r in reversed(details) if r["status"] == "ok"]
            _period(rows, stats)
            years = sorted({d[:4] for d in days})
            assert [y["year"] for y in stats["years"]] == years
            for year in stats["years"]:
                _period([r for r in rows if r["day"].startswith(year["year"])], year)
            orders = [o for row in rows for o in row["orders"]]
            filled = sum(o["qty"] > 0 for o in orders)
            assert (stats["orders"], stats["filled"]) == (len(orders), filled)
            _expect(stats["fillPct"], 100 * filled / len(orders) if orders else None, "fillPct")
            lo, hi = _interval([r["excess"] for r in rows], h)
            _expect(stats["low"], lo, "low")
            _expect(stats["high"], hi, "high")
            verdict = "证据不足"
            if filled and len(rows) >= 60 and stats["independent"] >= 20 and lo is not None:
                verdict = "历史上领先" if lo > 0 else "历史上落后" if hi < 0 else "未证明有效"
            assert stats["verdict"] == verdict, (h, stats["verdict"], verdict)
