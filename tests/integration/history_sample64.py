"""Optional read-only replication of the published fixed-code historical check.

Use the local Parquet directory documented in docs/checks-6.6.md. DuckDB is
only needed for this research fixture. No downloads, personal data or orders.
"""

import argparse
import hashlib
import json
from collections import Counter
from datetime import date
from pathlib import Path
from threading import Event

from radar.base import sessions as trading
from radar.market import corporate_actions as rights33
from radar.market import execution as execution16
from radar.market import snapshots as market50
from radar.research import price_tape as tape64
from radar.research import study_results as evidence64

DIGESTS = {
    "daily": "2cb5bdafc18f7c690e1fdb1bcfcf4d342a6dbc73d5c42df64dd21e2ad5f4a363",
    "index_daily": "ce113c9efaddb8289411841d803ff81cab819ef9f707cf04d460fc3ac9091218",
    "valuation": "e94d2590d8d408d99b20cac2add32422325bd459cf553e192a9ba12bbc7c9e63",
    "adj_factor": "021a6c8ae9f044881f8ff0f70bad4a3f6464f23d04fc3df7aadae55963ef08b8",
    "dividends": "0e0e4bdcab3eb6a6109dc5fa5bef8bc77fb4c4e93983e988f3eb729c8daed73a",
}
CODES = [str(i) for i in range(600000, 600080)] + [
    f"{i:06d}" for i in (*range(1, 81), *range(2001, 2041))
]
EXTENDED_BOARDS = (dict(tech=True, growth=True), dict(tech=False, growth=False))


def sessions(*, extended):
    if extended:
        start = trading.next_session(date(2025, 12, 31))
        day = start
        for _ in range(20):
            day = trading.previous_session(day)
        end = date(2026, 12, 10)
    else:
        day, start, end = date(2022, 1, 4), date(2023, 1, 3), date(2025, 12, 31)
    days = []
    while day <= end:
        days.append(day.isoformat())
        day = trading.next_session(day)
    return days, days.index(start.isoformat())


def supported(codes):
    return sorted(code for code in codes if market50.stock(code))


def unique_rows(rows):
    previous = None
    for row in rows:
        pair = row[:2]
        if previous is not None and previous >= pair:
            raise ValueError(f"请检查股票与日期的顺序或重复记录 {pair}")
        previous = pair
        yield row


def batches(cursor):
    while chunk := cursor.fetchmany(8192):
        yield from chunk


def files(folder):
    for name, sha in DIGESTS.items():
        path = folder / (name + ".parquet")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while data := stream.read(1024 * 1024):
                digest.update(data)
        if digest.hexdigest() != sha:
            raise ValueError(f"{name} data revision does not match the audit")
        yield name, str(path)


def source(folder, *, extended=False):
    import duckdb

    con = duckdb.connect(config={"threads": 2, "memory_limit": "700MB"})
    for name, path in files(folder):
        con.read_parquet(path).create_view("raw_" + name)
    q = con.execute
    days, _ = sessions(extended=extended)
    span = [date.fromisoformat(x) for x in (days[0], days[-1])]
    codes = CODES
    if extended:
        codes = supported(row[0] for row in q("SELECT DISTINCT stock_code FROM raw_daily").fetchall())
    q("CREATE TEMP TABLE fixed AS SELECT unnest(?) AS stock_code", [codes])
    q(
        """CREATE TEMP TABLE featured AS
         SELECT b.stock_code,CAST(b.date AS DATE) AS day,b.open,b.high,b.low,b.close,b.volume,b.amount,v.is_st
         FROM raw_daily b JOIN fixed USING(stock_code)
         LEFT JOIN raw_valuation v USING(stock_code,date)
         WHERE b.date BETWEEN ? AND ?""",
        span,
    )
    q(
        """CREATE TEMP TABLE rights AS
         WITH factors AS (
           SELECT stock_code, CAST(ex_date AS DATE) d,
              lag(back_factor) OVER (PARTITION BY stock_code ORDER BY ex_date) / back_factor AS factor
           FROM raw_adj_factor JOIN fixed USING(stock_code)
         ), notices AS (
           SELECT DISTINCT stock_code, CAST(ex_date AS DATE) d, record_date, cash_dividend, bonus_shares, transfer_shares
           FROM raw_dividends JOIN fixed USING(stock_code)
           WHERE ann_date<ex_date AND progress='实施'
         )
         SELECT stock_code,d,factor,record_date,cash_dividend,bonus_shares,transfer_shares
         FROM factors FULL JOIN notices USING(stock_code,d)
         WHERE d BETWEEN ? AND ?""",
        span,
    )
    return con


def sample(con, *, extended=False):
    q = con.execute
    days, start = sessions(extended=extended)
    book = tape64.Book(days)
    offset = {d: i for i, d in enumerate(days)}
    book.start = start
    if extended:
        for (code,) in q("SELECT stock_code FROM fixed ORDER BY 1").fetchall():
            book.add(code)
    prices = q(
        """SELECT CAST(date AS DATE),open,high,low,close,volume,amount FROM raw_index_daily
        WHERE index_code='000300' AND date BETWEEN ? AND ? ORDER BY date""",
        [date.fromisoformat(days[0]), date.fromisoformat(days[-1])],
    ).fetchall()
    assert [str(x[0]) for x in prices] == days
    for i, (day, op, hi, lo, close, volume, amount) in enumerate(prices):
        book.benchmark.put(
            i, dict(date=str(day), open=op, high=hi, low=lo, close=close, volume=volume, amount=amount)
        )
    rows = batches(q("SELECT * FROM featured ORDER BY 1,2"))
    audit = read_bars(rows, book, offset, extended=extended)
    read_rights(book, q, offset, audit)
    data = dict(codes=len(book.stocks), days=len(days), calibration=tape64.CALIBRATION, audit=audit)
    if extended:
        counts = [
            sum(x.state[i] == tape64.PRICE for x in book.stocks.values())
            for i in range(start, len(days))
        ]
        data.update(
            start=days[start],
            end=days[-1],
            signals=len(counts),
            minimum=min(counts),
            maximum=max(counts),
        )
    print(json.dumps(data), flush=True)
    return book


def read_bars(rows, book, offset, *, extended):
    calibration = []
    audit = Counter()
    for c, d, op, hi, lo, close, volume, amount, st in unique_rows(rows):
        day = str(d)
        line = book.add(c)
        if not volume or not amount or st is None or volume < 0 or amount < 0:
            audit["empty"] += 1
            continue
        row = dict(
            date=day,
            open=op,
            high=hi,
            low=lo,
            close=close,
            volume=volume,
            amount=amount,
            name="ST 样本" if st else "样本",
        )
        if extended:
            audit["received"] += 1
        elif day < "2023-01-01":
            calibration.append(row)
        else:
            audit["threshold"] += int((amount >= 1e8) != (tape64.estimate(row) >= 1e8))
        line.put(offset[day], row)
    if not extended:
        assert dict(tape64.calibrate(calibration), through="2022-12-31") == tape64.CALIBRATION
    return audit


def read_rights(book, q, offset, audit):
    # Independently check that both published cash terms and the raw
    # ex-date adjustment imply the same reference price to one fen.
    for c, line in book.stocks.items():
        events = {}
        suspect = set()
        for d, factor, register, cash, bonus, transfer in q(
            "SELECT * EXCLUDE(stock_code) FROM rights WHERE stock_code=? ORDER BY d", [c]
        ).fetchall():
            i = offset[str(d)]
            if (
                not i
                or not factor
                or bonus != 0
                or transfer != 0
                or not cash
                or str(register) != book.days[i - 1]
                or i in events
                or not line.close[i - 1]
            ):
                suspect.add(i)
                continue
            event = dict(code=c, ex=str(d), cash=cash, bonus=0, transfer=0, listed="")
            if abs(rights33.reference(line.close[i - 1], event) - line.close[i - 1] * factor) > 0.010001:
                suspect.add(i)
                continue
            events[i] = event
        line.prepare(events, suspect)
        audit["matched"] += len(events.keys() - suspect)
        audit["unknown"] += len(suspect)


def evaluate(book, estimated, *, extended=False, verify=False):
    if estimated:
        for line in book.stocks.values():
            for i in range(book.start, len(book.days)):
                line.amount[i] = 0
    result = evidence64.evaluate(book, execution16.DEFAULT_COSTS, Event(), lambda _: None)
    if verify:
        from tests.integration.verify_summary64 import verify as check_summary

        check_summary(book, result)
    result.pop("details")
    result["estimated"] = estimated
    if extended:
        assert not result["issues"].get("估算成交额")
        result["boards"] = book.cfg
    print(json.dumps(result, ensure_ascii=False, allow_nan=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--extended", action="store_true", help="按冻结方案追加 2026 年的两组核对")
    parser.add_argument("--verify", action="store_true", help="从已生成的逐笔和逐日明细独立复算汇总")
    args = parser.parse_args()
    with source(args.folder, extended=args.extended) as conn:
        data = sample(conn, extended=args.extended)
    if args.extended:
        for boards in EXTENDED_BOARDS:
            data.cfg = dict(boards)
            evaluate(data, False, extended=True, verify=args.verify)
    else:
        for estimate in (False, True):
            evaluate(data, estimate, verify=args.verify)
