"""Validate daily bars fully before updating the current library."""

import csv
from datetime import datetime

from radar.base import sessions as trading
from radar.base.preferences import numeric
from radar.base.symbols import STOCK
from radar.base.timing import now


def read_csv(path, *, clock=now):
    """Parse completely before mutating the DB. Non-adjusted daily bars, volume in shares."""
    rows = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for i, r in enumerate(csv.DictReader(f), 2):
            try:
                code = r["code"].strip()
                day = datetime.strptime(r["date"], "%Y-%m-%d")
                name = r["name"].strip()
                if not trading.is_session(day.date()):
                    raise ValueError("非交易日")
                if not (
                    STOCK.fullmatch(code) and 1 <= len(name) <= 32 and day.replace(hour=15) <= clock()
                ):
                    raise ValueError()
                bar = {k: numeric(r[k], 1e14) for k in ("open", "high", "low", "close", "volume")}
                if not (
                    bar["low"]
                    <= min(bar["open"], bar["close"])
                    <= max(bar["open"], bar["close"])
                    <= bar["high"]
                ):
                    raise ValueError()
                bar.update(
                    date=day.strftime("%Y-%m-%d"),
                    amount=float(numeric(r["amount"], 1e16)) if r.get("amount") else 0,
                )
                row = rows.setdefault(code, (name, (r.get("sector") or "")[:32], {}))
                if name != row[0] or bar["date"] in row[2]:
                    raise ValueError()
                row[2][bar["date"]] = bar
                if i > 100001:
                    raise ValueError("单次最多 10 万行")
            except (ValueError, KeyError, AttributeError, TypeError) as exc:
                raise ValueError(f"CSV 第 {i} 行有误，请检查表头、日期、代码、价格和重复记录") from exc
    if not rows or any(len(r[2]) < 2 for r in rows.values()):
        raise ValueError("每只股票至少需要 2 个不同日期的日线数据")
    return rows
