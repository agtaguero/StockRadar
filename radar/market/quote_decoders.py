"""Pure decoders for quote pages, order books, traded quantities and minutes."""

import re
from datetime import datetime

from radar.base.quote_fields import number, quote
from radar.base.sessions import is_session
from radar.base.symbols import INDICES
from radar.market import opening as opening461

PARSE_ERRORS = (
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    OverflowError,
    AttributeError,
    RecursionError,
)


class QuotePage(dict):
    """Validated ticks and display references have separate destinations."""

    def __init__(self):
        super().__init__()
        self.references = {}
        self.no_trades = {}
        self.books = {}
        self.conflicts = set()
        self.ref_conflicts = {}
        self._cutoff = {}
        self._seen = {}

    def _record(self, symbol, value, *, reference=False, empty=False, book=None):
        """A response may repeat a symbol. A contradicted timestamp cannot be restored by a repeat."""
        at = value["time"]
        cut = self.ref_conflicts if reference else self._cutoff
        current = (
            self.references.get(symbol) if reference else self.get(symbol) or self.no_trades.get(symbol)
        )
        key = (reference, symbol, at)
        first = self._seen.setdefault(key, value)
        if (
            first is not value
            and first != value
            and not reference
            and "price" in first
            and "price" in value
        ):
            # An extension may be missing on a repeated quote. Keep only agreed optional fields.
            for name in _HINTS:
                if first.get(name) != value.get(name):
                    first.pop(name, None)
                    value.pop(name, None)
        if first is not value and first != value:
            cut[symbol] = max(at, cut.get(symbol, ""))
            if not reference:
                self.conflicts.add((symbol, at))
                if self.references.get(symbol, {}).get("time") == at:
                    self.references.pop(symbol)
                    self.ref_conflicts[symbol] = max(at, self.ref_conflicts.get(symbol, ""))
            if current and current["time"] <= at:
                if reference:
                    self.references.pop(symbol, None)
                else:
                    self.pop(symbol, None)
                    self.no_trades.pop(symbol, None)
                    self.books.pop(symbol, None)
            return
        if at <= cut.get(symbol, "") or (current and current["time"] > at):
            return
        if reference:
            self.references[symbol] = value
            return
        if current and current["time"] == at:
            # Equivalent prices with two different books are usable only without depth.
            previous = self.books.get(symbol)
            if previous != book and (
                not previous or not book or order_book(*previous) != order_book(*book)
            ):
                self.books.pop(symbol, None)
            return
        self.books.pop(symbol, None)
        if empty:
            self.pop(symbol, None)
            self.no_trades[symbol] = value
        else:
            self.no_trades.pop(symbol, None)
            self[symbol] = value
            if book is not None and symbol not in INDICES:
                self.books[symbol] = book

    def read(
        self,
        symbol,
        name,
        price,
        prev,
        op,
        high,
        low,
        volume,
        amount,
        stamp,
        source,
        bid=None,
        ask=None,
        *,
        book=None,
        rounded=False,
    ):
        if stamp.time() < opening461.OPEN:
            code = symbol if symbol in INDICES else symbol[2:]
            if all(number(x) == 0 for x in (op, high, low, volume, amount)):
                ref = opening461.reference(code, name, source, stamp, prev, bid, ask)
                if ref:
                    self._record(symbol, ref, reference=True)
                return
            # Do not treat a feed's indicative last price as an execution.
            if stamp.time() < opening461.MATCH:
                return
        if (
            symbol not in INDICES
            and stamp.time() >= opening461.OPEN
            and number(volume) == number(amount) == 0
            and isinstance(name, str)
            and 0 < len(name.strip()) <= 32
            and number(prev) > 0
            and all(number(x) in (0, number(prev)) for x in (price, op, high, low))
        ):
            # A zero-volume response is evidence of no reported trades, never of a halt or price.
            self._record(symbol, dict(code=symbol[2:], time=str(stamp), source=source), empty=True)
            return
        row = quote(symbol, name, price, prev, op, high, low, volume, amount, str(stamp), source)
        if stamp.time() < opening461.OPEN:
            ref = opening461.reference(row["code"], name, source, stamp, prev, trade=row)
            if ref:
                self._record(symbol, ref, reference=True)
            if not row["volume"]:
                return
        if rounded:
            row["roundedAmount"] = True
        if book is not None and not book[1]:
            stock_fields(row, book[0])
        self._record(symbol, row, book=book)


def trade_unit(symbol, provider=0):
    """Shares per reported trade unit. Tencent STAR *turnover* is already in shares.

    This applies to traded quantities only. Tencent book levels are quoted in lots
    even on STAR. Sina's stock fields are read separately, directly in shares.
    """
    return 1 if provider == 0 and symbol.startswith(("sh688", "sh689")) else 100


def order_book(fields, sina):
    """Extract a five-level quote only for a requested symbol. Never use display depth for fills."""
    sides = []
    try:
        for side in range(2):
            orders = []
            for rank in range(5):
                offset = side * 10 + rank * 2
                if sina:
                    price, qty = number(fields[11 + offset]), number(fields[10 + offset])
                else:
                    price, qty = number(fields[9 + offset]), 100 * number(fields[10 + offset])
                if not price and not qty:
                    break
                if price <= 0 or qty <= 0 or not float(qty).is_integer() or qty > 1e12:
                    return None
                if orders and (
                    (side == 0 and price >= orders[-1]["price"])
                    or (side == 1 and price <= orders[-1]["price"])
                ):
                    return None
                orders.append(dict(price=price, qty=int(qty)))
            sides.append(orders)
    except (IndexError, TypeError, ValueError, OverflowError):
        return None
    bids, asks = sides
    if not (bids or asks) or (bids and asks and bids[0]["price"] >= asks[0]["price"]):
        return None
    return dict(bids=bids, asks=asks)


_HINTS = ("turnoverPct", "peHint", "floatCapYi", "capYi", "pbHint", "limitUp", "limitDown")


def stock_fields(row, fields):
    """Optional quote fields. Missing or changed extensions never invalidate a price."""
    if not row or len(fields) < 49 or row["code"] in INDICES:
        return
    for key, position, low, high in (
        ("turnoverPct", 38, 0, 500),
        ("peHint", 39, -1e6, 1e6),
        ("floatCapYi", 44, 0.0001, 1e7),
        ("capYi", 45, 0.0001, 1e7),
        ("pbHint", 46, -1e6, 1e6),
        ("limitUp", 47, row["prev"], 2 * row["prev"]),
        ("limitDown", 48, 0.01, row["prev"]),
    ):
        try:
            n = float(fields[position])
        except (ValueError, TypeError):
            continue
        if low <= n <= high and (n or key == "turnoverPct"):
            row[key] = n


def parse_quotes(text, symbols, sina):
    rows = QuotePage()
    pattern = ("hq_str_" if sina else "v_") + r'([a-z]{2}[0-9]{6})="([^"\n]*)"'
    for symbol, body in re.findall(pattern, text):
        if symbol not in symbols or not body:
            continue
        try:
            if sina:
                f = body.split(",")
                stamp = datetime.strptime(f[30] + " " + f[31], "%Y-%m-%d %H:%M:%S")
                # Sina's Shanghai index quote uses lots, unlike its Shenzhen index and stocks.
                volume = number(f[8]) * (100 if symbol in INDICES and symbol.startswith("sh") else 1)
                rows.read(
                    symbol,
                    f[0],
                    f[3],
                    f[2],
                    f[1],
                    f[4],
                    f[5],
                    volume,
                    f[9],
                    stamp,
                    "新浪财经",
                    f[6],
                    f[7],
                    book=(f, sina),
                )
            else:
                f = body.split("~")
                if f[2] != symbol[2:] or len(f[30]) != 14:
                    continue
                stamp = datetime.strptime(f[30], "%Y%m%d%H%M%S")
                trade = f[35].split("/")
                # Field 35 carries turnover in yuan. Field 37 is rounded to 10,000 yuan.
                exact = len(trade) == 3 and bool(trade[2])
                amount = trade[2] if exact else number(f[37]) * 10000
                rows.read(
                    symbol,
                    f[1],
                    f[3],
                    f[4],
                    f[5],
                    f[33],
                    f[34],
                    number(f[6]) * trade_unit(symbol),
                    amount,
                    stamp,
                    "腾讯证券",
                    f[9],
                    f[19],
                    book=(f, sina),
                    rounded=not exact,
                )
        except PARSE_ERRORS:
            continue
    return rows


def tencent_minutes(data, symbol):
    if not data or symbol not in data or not data[symbol]["data"]:
        return []
    points = {}
    unit = trade_unit(symbol)
    for item in data[symbol]["data"]["data"]:
        clock, price, total = item.split()[:3]
        if len(clock) != 4:
            raise ValueError("时间无效")
        clock = datetime.strptime(clock, "%H%M").strftime("%H:%M")
        price = number(price)
        if price:
            points[clock] = (price, int(number(total) * unit))
    result, previous = [], 0
    for clock, (price, total) in sorted(points.items()):
        if total < previous:
            raise ValueError("累计量倒退")
        result.append(dict(time=clock, price=price, volume=total - previous))
        previous = total
    return result


def sina_minutes(rows):
    if not isinstance(rows, list):
        raise ValueError("分时格式异常")
    # One-minute bars are per-period shares and can span several sessions.
    points = {}
    for item in rows:
        stamp = datetime.strptime(item["day"], "%Y-%m-%d %H:%M:%S")
        price = number(item["close"])
        if not price or not is_session(stamp.date()):
            raise ValueError("分时价格或日期异常")
        points[stamp] = dict(
            time=stamp.strftime("%H:%M"), price=price, volume=int(number(item["volume"]))
        )
    if not points:
        return []
    last = max(points).date()
    return [points[stamp] for stamp in sorted(points) if stamp.date() == last]
