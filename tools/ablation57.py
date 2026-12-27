"""Offline capacity check only. The one-split tree is never used by the application."""

import statistics
import tempfile

from radar.app import core
from radar.backtest import portfolio_book as book54
from radar.backtest import ridge as learning47
from radar.backtest import walk_forward as learning57
from radar.market import dataset as point52
from radar.strategy import factors as factors53


def stump(rows):
    best = None
    for k in range(len(rows[0][2])):
        for t in (-0.5, 0, 0.5):
            groups = [[], []]
            for _, _, x, y in rows:
                groups[x[k] > t].append(y)
            if min(map(len, groups)) < 20:
                continue
            means = tuple(map(statistics.fmean, groups))
            mse = sum((means[x[k] > t] - y) ** 2 for _, _, x, y in rows)
            candidate = (mse, k, t, means)
            if best is None or candidate < best:
                best = candidate
    if best is None:
        raise ValueError("无有效划分")
    _, k, t, means = best
    return lambda v: means[v[k] > t]


def evaluate(core, x):
    p = learning57.normalize(x)
    data = point52.Dataset(core.db.connection, core.mode, x)
    events, _ = book54.events_for(data)
    days = data.days
    rows = dict(book54.stream(data, learning57.PRICE, events))
    vectors = {k: learning57.encode(v, learning57.PRICE)[0] for k, v in rows.items()}
    stop = len(days) - p["holdout"]
    y = learning57.targets(data, rows, vectors, 1, events, stop)
    cutoff = stop - 2 - 5 - 2
    train = [
        (d, None, vectors[d][k], v / 50 - 1)
        for d in days[:cutoff]
        for k, v in factors53.ranks(y[d]).items()
    ]
    beta = learning47._fit(train)
    models = {"ridge": lambda x: learning47._predict(beta, x), "one-split": stump(train)}
    for name, predict in models.items():
        checks = []
        for day in days[cutoff + 2 : stop - 2]:
            truth = factors53.ranks(y[day])
            rank = factors53.ranks({k: predict(vectors[day][k]) for k in truth})
            checks.append(learning57._rho([rank[k] for k in truth], list(truth.values())))
        print(name, len(train), len(checks), round(statistics.fmean(checks), 4))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as path:
        c = core.Core(path)
        try:
            evaluate(
                c,
                dict(
                    learning57.home(c)["form"],
                    start=point52.previous("2025-12-17", 54),
                    end="2025-12-17",
                ),
            )
        finally:
            c.db.close()
