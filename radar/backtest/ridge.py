"""Local pooled ridge regression. Features use day d's close, target uses opens d+1 and d+2."""

from datetime import date
from hashlib import sha256
from math import fsum, isfinite, sqrt, tanh

from radar.base import price_rules
from radar.base import sessions as trading

VERSION = "Ridge 1.0"
FEATURES = ("单日动量", "五日动量", "二十日动量", "均线偏离", "波动率", "量能", "距近期高点")
MIN_BARS = 75
LOOKBACK = 150
HOLDOUT = 20


def _valid(row):
    if not isinstance(row, dict) or not row.get("finalized", True) or row.get("suspended"):
        return False
    if row.get("adjusted") or row.get("adjustment") not in (None, "", "raw", "不复权"):
        return False
    if not price_rules.positive(row.get("volume")):
        return False
    op, high, low, close = (price_rules.price_fen(row.get(k)) for k in ("open", "high", "low", "close"))
    return bool(op and high and low and close and low <= min(op, close) <= max(op, close) <= high)


def history(code, rows, cutoff):
    """Select the last uninterrupted, unadjusted segment. Never bridge a missing session."""
    found = {}
    for row in rows:
        stamp = row.get("date") if isinstance(row, dict) else None
        if isinstance(stamp, str) and stamp <= cutoff:
            found[stamp] = row if stamp not in found else None
    day = date.fromisoformat(cutoff)
    segment = []
    while trading.automatic(day) and len(segment) < LOOKBACK:
        row = found.get(str(day))
        if not _valid(row) or row.get("code", code) != code or row.get("exRight"):
            break
        if segment:
            upper, lower = price_rules.bounds(
                price_rules.price_fen(row["close"]), 20 if code.startswith(("30", "68")) else 10
            )
            following = segment[-1]
            if not price_rules.valid_range(
                following, price_rules.price_fen(following["close"]), upper, lower
            ):
                break
        segment.append(row)
        day = trading.previous_session(day)
    return segment[::-1]


def _mean(xs):
    return fsum(xs) / len(xs)


def _features(rows, i):
    """Bound outliers with fixed transforms. No full-sample normalization."""
    prices = [r["close"] for r in rows[i - 20 : i + 1]]
    returns = [(b / a - 1) * 100 for a, b in zip(prices, prices[1:])]
    mean = _mean(returns)
    sigma = sqrt(_mean([(v - mean) ** 2 for v in returns]))
    ratio = rows[i]["volume"] / _mean([r["volume"] for r in rows[i - 5 : i]])
    return (
        tanh(returns[-1] / 3),
        tanh((prices[-1] / prices[-6] - 1) * 16),
        tanh((prices[-1] / prices[0] - 1) * 8),
        tanh((prices[-1] / _mean(prices[-10:]) - 1) * 20),
        tanh((sigma - 2) / 2),
        tanh(ratio - 1),
        tanh((prices[-1] / max(prices) - 1) * 10),
    )


def _fit(samples):
    # Small positive-definite normal equations, unpenalized intercept. Inputs are bounded.
    if not samples or not 1 <= len(samples[0][2]) <= 32:
        raise ValueError("岭回归需要有效的样本和 1 至 32 项特征")
    size = len(samples[0][2]) + 1
    a = [[0.0] * (size + 1) for _ in range(size)]
    for _, _, values, target in samples:
        if len(values) != size - 1:
            raise ValueError("训练样本的特征维度不一致")
        x = (1.0, *values, target)
        for j in range(size):
            for k in range(j, size + 1):
                a[j][k] += x[j] * x[k]
    for j in range(1, size):
        a[j][j] += 0.03 * len(samples)
        for k in range(j):
            a[j][k] = a[k][j]
    for j in range(size):
        for k in range(j + 1, size):
            scale = a[k][j] / a[j][j]
            for m in range(j + 1, size + 1):
                a[k][m] -= scale * a[j][m]
    beta = [0.0] * size
    for j in reversed(range(size)):
        beta[j] = (a[j][-1] - fsum(a[j][k] * beta[k] for k in range(j + 1, size))) / a[j][j]
    if not all(map(isfinite, beta)):
        raise ValueError("模型参数异常")
    return beta


def _predict(beta, x):
    return beta[0] + fsum(b * v for b, v in zip(beta[1:], x, strict=True))


def _validation(samples):
    # Embargo labels overlapping the holdout, even when data availability differs by symbol.
    split = sorted({s[0] for s in samples})[-HOLDOUT]
    train = [s for s in samples if s[1] < split]
    test = [s for s in samples if s[0] >= split]
    beta = _fit(train)
    pairs = [(_predict(beta, x), y) for _, _, x, y in test]
    return dict(
        training=len(train),
        validation=len(test),
        labelEnd=max(s[1] for s in train),
        split=split,
        hit=round(_mean([(p > 0) == (y > 0) for p, y in pairs]) * 100, 2),
        mae=round(_mean([abs(p - y) for p, y in pairs]), 4),
        baseline=round(_mean([abs(y) for _, y in pairs]), 4),
    )


def train(histories, day, strategy="blend"):
    """One frozen fit per session. All labels must be public by the previous close."""
    cutoff = str(trading.previous_session(date.fromisoformat(day)))
    samples, eligible, excluded = [], {}, {}
    fingerprint = sha256()
    for code, rows in sorted(histories.items()):
        segment = history(code, rows, cutoff)
        if len(segment) < MIN_BARS:
            excluded[code] = f"截至 {cutoff} 连续有效日线 {len(segment)}/{MIN_BARS} 根"
            continue
        eligible[code] = segment
        for r in segment:
            fingerprint.update(f"{code}|{r['date']}|{r['open']}|{r['close']}|{r['volume']}\n".encode())
        for i in range(20, len(segment) - 2):
            later = segment[i + 2]
            y = 100 * (later["open"] / segment[i + 1]["open"] - 1)
            samples.append((segment[i]["date"], later["date"], _features(segment, i), y))
    result = dict(
        version=VERSION,
        day=day,
        cutoff=cutoff,
        signals={},
        excluded=excluded,
        size=len(samples),
        digest=fingerprint.hexdigest(),
        features=list(FEATURES),
    )
    if not samples:
        return result
    beta = _fit(samples)
    result.update(stats=_validation(samples), coefficients=[round(b, 8) for b in beta])
    for code, rows in eligible.items():
        x = _features(rows, len(rows) - 1)
        prediction = _predict(beta, x)
        ml = 50 + 50 * tanh(prediction / 0.75)
        # Fixed weights are independent of the regression and of its validation results.
        factor = 50 + 50 * (0.30 * x[1] + 0.30 * x[2] + 0.15 * x[3] - 0.15 * x[4] + 0.10 * x[5])
        score = ml if strategy == "ridge" else 0.65 * ml + 0.35 * factor
        impacts = [round(v * b, 6) for v, b in zip(x, beta[1:], strict=True)]
        key = max(range(len(x)), key=lambda i: abs(impacts[i]))
        result["signals"][code] = dict(
            score=round(score, 2),
            ml=round(ml, 2),
            factor=round(factor, 2),
            prediction=round(prediction, 4),
            impact=impacts,
            values=[round(v, 6) for v in x],
            why=f"{FEATURES[key]}贡献 {impacts[key]:+.3f} 个百分点",
            factorWhy=f"五日涨幅 {(rows[-1]['close'] / rows[-6]['close'] - 1) * 100:+.2f}%",
            prev=rows[-1]["close"],
            bars=len(rows),
            source=rows[-1].get("source", "本地日线"),
        )
    return result
