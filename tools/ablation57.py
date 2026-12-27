"""Offline capacity check only. The one-split tree is never used by the application."""

import statistics
import tempfile

from radar.app import core
from radar.backtest import portfolio_book, ridge, walk_forward
from radar.market import dataset
from radar.strategy import factors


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
    p = walk_forward.normalize(x)
    data = dataset.Dataset(core.db.connection, core.mode, x)
    events, _ = portfolio_book.events_for(data)
    days = data.days
    rows = dict(portfolio_book.stream(data, walk_forward.PRICE, events))
    vectors = {k: walk_forward.encode(v, walk_forward.PRICE)[0] for k, v in rows.items()}
    stop = len(days) - p["holdout"]
    y = walk_forward.targets(data, rows, vectors, 1, events, stop)
    cutoff = stop - 2 - 5 - 2
    train = [
        (d, None, vectors[d][k], v / 50 - 1)
        for d in days[:cutoff]
        for k, v in factors.ranks(y[d]).items()
    ]
    beta = ridge._fit(train)
    models = {"ridge": lambda x: ridge._predict(beta, x), "one-split": stump(train)}
    for name, predict in models.items():
        checks = []
        for day in days[cutoff + 2 : stop - 2]:
            truth = factors.ranks(y[day])
            rank = factors.ranks({k: predict(vectors[day][k]) for k in truth})
            checks.append(walk_forward._rho([rank[k] for k in truth], list(truth.values())))
        print(name, len(train), len(checks), round(statistics.fmean(checks), 4))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as path:
        c = core.Core(path)
        try:
            evaluate(
                c,
                dict(
                    walk_forward.home(c)["form"],
                    start=dataset.previous("2025-12-17", 54),
                    end="2025-12-17",
                ),
            )
        finally:
            c.db.close()
