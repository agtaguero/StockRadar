"""Read-only public A-share feeds. Prices/turnover are in CNY, volume in shares."""

import json
import re
import ssl
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from . import clockcheck, opening461, sources17
from .timing import CST, STALE, now, quality
from .trading import is_session, previous_session

_INDICES = {"sh000001", "sz399001", "sz399006", "sh000300"}
_TENCENT = "https://web.ifzq.gtimg.cn/appstock/app/"
_SINA_LIST = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
_SINA_KLINE = "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
_SINA_RANGE_LIMIT = 1970
_QUOTES = ("https://qt.gtimg.cn/q=", "https://hq.sinajs.cn/list=")
_NAMES = sources17.NAMES
_EAST = "https://push2.eastmoney.com/api/qt/"
_EAST_HISTORY = "https://push2his.eastmoney.com/api/qt/stock/kline/get?"
_PAGE_SIZE = 80
# Only for complete-market Tencent/Sina requests. Below 1,850 URL characters with exchange prefixes.
WIDE_PAGE = 200
_MAX_BYTES = 1024 * 1024
_BAD_DATA = (ValueError, KeyError, IndexError, TypeError, OverflowError, AttributeError, RecursionError)
_RETRY_AFTER = 90
_prefer_sina_until: dict[str, float] = {}


class FeedError(RuntimeError):
    """A provider is unavailable or has supplied unusable data."""


def _symbol(code: str) -> str:
    value = str(code).strip().lower()
    if value in _INDICES:
        return value
    match = re.fullmatch(r"(sh|sz|bj)?([0-9]{6})", value)
    if match:
        prefix, digits = match.groups()
        for market, starts in (("sh", ("60", "68")), ("sz", ("00", "30")), ("bj", ("4", "8", "92"))):
            if prefix in (None, market) and digits.startswith(starts):
                return market + digits
    raise ValueError(f"不支持的 A 股代码或指数：{code}")


def _get(url: str) -> str:
    request = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) StockRadar/2.5",
            "Referer": "https://quote.eastmoney.com/"
            if "eastmoney" in url
            else "https://finance.sina.com.cn/"
            if "sina" in url
            else "https://gu.qq.com/",
        },
    )
    host = request.host  # urllib may replace this with a proxy host during the request.
    started = clockcheck.begin()
    try:
        with urlopen(request, timeout=6) as response:
            clockcheck.observe(host, getattr(response, "headers", None), started)
            if hasattr(response, "geturl") and not response.geturl().startswith("https://"):
                raise FeedError("行情接口未使用 HTTPS")
            raw = response.read(_MAX_BYTES + 1)
        if not raw or len(raw) > _MAX_BYTES:
            raise FeedError(f"{host} 返回空数据或响应过大")
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return raw.decode("gb18030")
    except HTTPError as exc:
        raise FeedError(f"{host} HTTP {exc.code}") from exc
    except FileNotFoundError as exc:
        raise FeedError("本机缺少网络连接所需文件，请核对程序安装和证书配置") from exc
    except (OSError, HTTPException, UnicodeError) as exc:
        cause = getattr(exc, "reason", exc)
        if isinstance(cause, ssl.SSLCertVerificationError):
            raise FeedError(f"{host} HTTPS 证书验证失败，请检查系统时间和证书配置") from exc
        # Low-level exception messages can contain proxy credentials or the requested codes.
        reason = (
            "超时"
            if isinstance(cause, TimeoutError)
            else "响应编码异常"
            if isinstance(cause, UnicodeError)
            else "网络或连接异常"
        )
        raise FeedError(f"{host} 获取行情失败（{reason}）") from exc


def _number(value) -> float:
    n = float(value)
    # Reject nonfinite values and quantities outside the storage range.
    if isinstance(value, bool) or not 0 <= n <= 1e16:
        raise ValueError("数值无效")
    return n


def _ohlc(op, high, low, close):
    op, high, low, close = map(_number, (op, high, low, close))
    if not (0 < low <= min(op, close) <= max(op, close) <= high):
        raise ValueError("开高低收价格异常")
    return op, high, low, close


def _quote(symbol, name, price, prev, op, high, low, volume, amount, stamp, source):
    op, high, low, price = _ohlc(op, high, low, price)
    prev = _number(prev)
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 32 or not prev:
        raise ValueError("缺少名称或昨收")
    return dict(
        code=symbol if symbol in _INDICES else symbol[2:],
        name=name.strip(),
        price=price,
        prev=prev,
        open=op,
        high=high,
        low=low,
        volume=int(_number(volume)),
        amount=_number(amount),
        time=stamp,
        source=source,
    )


class _Page(dict):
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
            if previous != book and (not previous or not book or _book(*previous) != _book(*book)):
                self.books.pop(symbol, None)
            return
        self.books.pop(symbol, None)
        if empty:
            self.pop(symbol, None)
            self.no_trades[symbol] = value
        else:
            self.no_trades.pop(symbol, None)
            self[symbol] = value
            if book is not None and symbol not in _INDICES:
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
            code = symbol if symbol in _INDICES else symbol[2:]
            if all(_number(x) == 0 for x in (op, high, low, volume, amount)):
                ref = opening461.reference(code, name, source, stamp, prev, bid, ask)
                if ref:
                    self._record(symbol, ref, reference=True)
                return
            # Do not treat a feed's indicative last price as an execution.
            if stamp.time() < opening461.MATCH:
                return
        if (
            symbol not in _INDICES
            and stamp.time() >= opening461.OPEN
            and _number(volume) == _number(amount) == 0
            and isinstance(name, str)
            and 0 < len(name.strip()) <= 32
            and _number(prev) > 0
            and all(_number(x) in (0, _number(prev)) for x in (price, op, high, low))
        ):
            # A zero-volume response is evidence of no reported trades, never of a halt or price.
            self._record(symbol, dict(code=symbol[2:], time=str(stamp), source=source), empty=True)
            return
        row = _quote(symbol, name, price, prev, op, high, low, volume, amount, str(stamp), source)
        if stamp.time() < opening461.OPEN:
            ref = opening461.reference(row["code"], name, source, stamp, prev, trade=row)
            if ref:
                self._record(symbol, ref, reference=True)
            if not row["volume"]:
                return
        if rounded:
            row["roundedAmount"] = True
        if book is not None and not book[1]:
            _stock_fields(row, book[0])
        self._record(symbol, row, book=book)


def _trade_unit(symbol, provider=0):
    """Shares per reported trade unit. Tencent STAR *turnover* is already in shares.

    This applies to traded quantities only. Tencent book levels are quoted in lots
    even on STAR. Sina's stock fields are read separately, directly in shares.
    """
    return 1 if provider == 0 and symbol.startswith(("sh688", "sh689")) else 100


def _book(fields, sina):
    """Extract a five-level quote only for a requested symbol. Never use display depth for fills."""
    sides = []
    try:
        for side in range(2):
            orders = []
            for rank in range(5):
                offset = side * 10 + rank * 2
                if sina:
                    price, qty = _number(fields[11 + offset]), _number(fields[10 + offset])
                else:
                    price, qty = _number(fields[9 + offset]), 100 * _number(fields[10 + offset])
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


def _stock_fields(row, fields):
    """Optional quote fields. Missing or changed extensions never invalidate a price."""
    if not row or len(fields) < 49 or row["code"] in _INDICES:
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


def _parse_quotes(text, symbols, sina):
    rows = _Page()
    pattern = ("hq_str_" if sina else "v_") + r'([a-z]{2}[0-9]{6})="([^"\n]*)"'
    for symbol, body in re.findall(pattern, text):
        if symbol not in symbols or not body:
            continue
        try:
            if sina:
                f = body.split(",")
                stamp = datetime.strptime(f[30] + " " + f[31], "%Y-%m-%d %H:%M:%S")
                # Sina's Shanghai index quote uses lots, unlike its Shenzhen index and stocks.
                volume = _number(f[8]) * (100 if symbol in _INDICES and symbol.startswith("sh") else 1)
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
                amount = trade[2] if exact else _number(f[37]) * 10000
                rows.read(
                    symbol,
                    f[1],
                    f[3],
                    f[4],
                    f[5],
                    f[33],
                    f[34],
                    _number(f[6]) * _trade_unit(symbol),
                    amount,
                    stamp,
                    "腾讯证券",
                    f[9],
                    f[19],
                    book=(f, sina),
                    rounded=not exact,
                )
        except _BAD_DATA:
            continue
    return rows


def _providers(kind):
    """Temporarily reverse priority after a transport failure and a successful fallback."""
    prefer_sina = _prefer_sina_until.get(kind, 0) > time.monotonic()
    if kind == "报价":
        return sources17.quote_order(now().date(), prefer_sina)
    order = (int(prefer_sina), int(not prefer_sina))
    if kind == "日线" and sources17.enabled():
        return (*order, 2)
    return order


def _recovered(kind, sina):
    if sina == 2:
        return
    if sina:
        _prefer_sina_until[kind] = time.monotonic() + _RETRY_AFTER
    else:
        _prefer_sina_until.pop(kind, None)


def _batches(codes, *, wide=False):
    symbols = list(dict.fromkeys(map(_symbol, codes)))
    size = WIDE_PAGE if wide else _PAGE_SIZE
    for offset in range(0, len(symbols), size):
        if offset:
            time.sleep(0.5)
        yield symbols[offset : offset + size]


def _secid(symbol):
    return ("1." if symbol.startswith("sh") else "0.") + symbol[2:]


def _east_data(payload):
    if payload.get("rc", 0) != 0 or not isinstance(payload["data"], dict):
        raise ValueError("东方财富未返回数据")
    return payload["data"]


def _east_quotes(symbols, *, batch=False):
    ids = {_secid(s): s for s in symbols}
    if len(ids) == 1 and not batch:
        key = next(iter(ids))
        url = _EAST + f"stock/get?secid={key}&fltt=2&fields=f43,f44,f45,f46,f47,f48,f57,f58,f60,f86"
        data = _east_data(json.loads(_get(url)))
        if data["f57"] != key[2:]:
            raise ValueError("证券代码不匹配")
        items = [
            dict(
                f12=data["f57"],
                f13=key[0],
                f14=data["f58"],
                f2=data["f43"],
                f15=data["f44"],
                f16=data["f45"],
                f17=data["f46"],
                f18=data["f60"],
                f5=data["f47"],
                f6=data["f48"],
                f124=data["f86"],
            )
        ]
    else:
        url = _EAST + "ulist.np/get?fltt=2&secids=" + ",".join(ids)
        payload = json.loads(_get(url + "&fields=f2,f3,f4,f5,f6,f12,f13,f14,f15,f16,f17,f18,f124"))
        items = _east_data(payload)["diff"]
        if isinstance(items, dict):
            items = items.values()
    result = _Page()
    for row in items:
        try:
            symbol = ids[f"{row['f13']}.{row['f12']}"]
            epoch = row["f124"]
            if type(epoch) is not int or not 1_000_000_000 <= epoch < 10_000_000_000:
                continue
            stamp = datetime.fromtimestamp(epoch, CST).replace(tzinfo=None)
            result.read(
                symbol,
                row["f14"],
                row["f2"],
                row["f18"],
                row["f17"],
                row["f15"],
                row["f16"],
                _number(row["f5"]) * 100,
                row["f6"],
                stamp,
                _NAMES[2],
            )
        except _BAD_DATA:
            continue
    return result


def _usable(q, clock):
    stamp = datetime.fromisoformat(q["time"])
    if stamp > clock or not is_session(stamp.date()):
        return False
    if is_session(clock.date()) and (9, 15) <= (clock.hour, clock.minute) < (9, 30):
        return stamp.date() == clock.date() and stamp.time() >= opening461.MATCH and q["volume"] > 0
    return q["volume"] > 0 and quality(q, clock, "live") != STALE


def _fallback_rank(q, clock):
    # While waiting for today's auction, a valid previous close outranks a pre-auction placeholder.
    return quality(q, clock, "live") != STALE and q["volume"] > 0, q["time"]


def _settle(rows, cancel=None):
    """A local clock a few seconds behind must not silently discard the newest trades."""
    stamps = []
    for group in (rows, getattr(rows, "references", {}), getattr(rows, "no_trades", {})):
        for item in group.values():
            try:
                stamps.append(datetime.fromisoformat(item["time"]))
            except (KeyError, TypeError, ValueError):
                continue
    clockcheck.settle(stamps, now, cancel)


def _page(symbols, provider, *, clock=None, cancel=None):
    batch = False

    def load():
        nonlocal batch
        if provider == 2:
            try:
                return _east_quotes(symbols, batch=batch)
            except FeedError as exc:
                # Reuse the one bounded transient retry. Retain TLS, rate limits and symbol checks.
                batch = len(symbols) == 1 and getattr(exc.__cause__, "code", 0) in (500, 502, 504)
                raise
            except _BAD_DATA as exc:
                raise FeedError("报价缺失或格式异常") from exc
        body = _get(_QUOTES[provider] + ",".join(symbols))
        return _parse_quotes(body, symbols, provider)

    def usable(rows):
        _settle(rows, cancel)
        received = now()
        if any(_usable(q, received) for q in rows.values()):
            return True
        if opening461.stage(received) and (
            any(opening461.visible(item, received) for item in rows.references.values())
            or any(quality(q, received, "live") != STALE for q in rows.values())
        ):
            return "盘前参考"
        if rows or rows.references or getattr(rows, "no_trades", None):
            return "时效不符"
        return False

    return sources17.observe(
        provider,
        "报价",
        load,
        retry=clock is not None or provider == 2,
        quote_day=clock.date() if clock else None,
        valid=usable,
        cancel=cancel,
    )


def fetch_quotes(
    codes: list[str], *, preview=None, book=None, no_trades=None, conflicts=None, wide=False, cancel=None
) -> list[dict]:
    """Prefer valid snapshots in each session, retaining older ticks only for browsing."""
    result, errors = [], []
    for batch in _batches(codes, wide=wide):
        clock = now()
        found, older, covered = {}, {}, set()
        cutoffs, ref_cutoffs = {}, {}
        failed = False
        providers = _providers("报价")
        if not providers:
            errors.append("报价服务商均已暂停请求，请在限流结束后再试")
            break
        for provider in providers:
            if cancel is not None and cancel.is_set():
                raise InterruptedError("行情请求已停止")
            missing = [s for s in batch if s not in found and s not in covered]
            if not missing:
                break
            if provider == 2 and len(missing) > _PAGE_SIZE:
                # Eastmoney has a different query/response limit. Remaining gaps go to the small pass.
                continue
            try:
                rows = _page(missing, provider, clock=clock, cancel=cancel)
            except FeedError as exc:
                failed = True
                errors.append(f"{_NAMES[provider]}：{exc}")
                continue
            recovered = False
            clock = now()
            for symbol, at in getattr(rows, "conflicts", ()):
                if symbol not in missing or at > str(clock):
                    continue
                code = symbol if symbol in _INDICES else symbol[2:]
                cutoffs[symbol] = max(cutoffs.get(symbol, ""), at)
                if conflicts is not None:
                    conflicts.add((code, at))
                if older.get(symbol, {}).get("time", "") <= at:
                    older.pop(symbol, None)
                if no_trades is not None and no_trades.get(code, {}).get("time", "") <= at:
                    no_trades.pop(code, None)
            if no_trades is not None:
                for symbol, item in getattr(rows, "no_trades", {}).items():
                    if (
                        symbol in missing
                        and cutoffs.get(symbol, "") < item["time"] <= str(clock)
                        and item["time"] > no_trades.get(item["code"], {}).get("time", "")
                    ):
                        no_trades[item["code"]] = item
            if preview is not None:
                for symbol, at in getattr(rows, "ref_conflicts", {}).items():
                    if symbol in missing and str(clock.date()) == at[:10] and at <= str(clock):
                        ref_cutoffs[symbol] = max(at, ref_cutoffs.get(symbol, ""))
                        code = symbol if symbol in _INDICES else symbol[2:]
                        if preview.get(code, {}).get("time", "") <= at:
                            preview.pop(code, None)
                for symbol, item in getattr(rows, "references", {}).items():
                    if item["time"] <= ref_cutoffs.get(symbol, ""):
                        continue
                    ref = opening461.visible(item, clock)
                    if not ref:
                        continue
                    opening461.merge(preview, ref, clock)
                    period = opening461.stage(clock)
                    if (
                        period == opening461.BEFORE
                        or "matched" in ref
                        or "indicative" in ref
                        or period == opening461.CALL
                        and symbol in _INDICES
                    ):
                        covered.add(symbol)
                        recovered = True
            for symbol, q in rows.items():
                if q["time"] <= cutoffs.get(symbol, ""):
                    continue
                stamp = datetime.fromisoformat(q["time"])
                if stamp > clock or not is_session(stamp.date()):
                    continue
                # A desktop preview can only return confirmed previous closes to the quote store.
                if preview is not None and opening461.stage(clock):
                    if quality(q, clock, "live") == STALE:
                        continue
                elif stamp.time() < opening461.OPEN and not opening461.stage(clock):
                    continue
                wants_depth = q["code"] in book if isinstance(book, frozenset) else q["code"] == book
                if wants_depth and symbol in getattr(rows, "books", {}):
                    depth = _book(*rows.books[symbol])
                    if depth:
                        q["depth"] = depth
                if not _usable(q, clock):
                    if symbol not in older or _fallback_rank(q, clock) > _fallback_rank(
                        older[symbol], clock
                    ):
                        older[symbol] = q
                    continue
                found[symbol] = q
                recovered = True
            if failed and recovered:
                _recovered("报价", provider)
        if cutoffs and cutoffs.keys() - found.keys() - older.keys():
            errors.append("同一时刻的报价互相矛盾，已排除，请等待新报价")
        for symbol, row in older.items():
            found.setdefault(symbol, row)
        result.extend(found[s] for s in batch if s in found)
    if codes and not result and not preview and not no_trades and not conflicts:
        if errors:
            raise FeedError("未能取得有效报价。" + "；".join(errors[: len(_NAMES)]))
        if period := opening461.stage(now()):
            raise FeedError(f"{period} · 暂无可用报价，请在开盘后再试或检查行情源。")
        raise FeedError("行情源已响应，但未返回有效报价。请核对代码、报价日期或数据完整性。")
    return result


def fetch_quote_pairs(codes: list[str]) -> tuple[list[dict], list[str]]:
    """Explicit read-only check. Neither provider can substitute for the other."""
    result, errors = [], []
    for index, batch in enumerate(_batches(codes), 1):
        pages = []
        for sina in (False, True):
            try:
                page = _page(batch, sina)
            except FeedError as exc:
                errors.append(f"{_NAMES[sina]}第 {index} 批：{exc}")
                page = {}
            pages.append(page)
        for symbol in batch:
            tencent_row, sina_row = (page.get(symbol) for page in pages)
            references = {
                key: item
                for key, page in zip(("tencent", "sina"), pages, strict=True)
                if (item := opening461.visible(getattr(page, "references", {}).get(symbol), now()))
            }
            result.append(
                dict(
                    code=symbol if symbol in _INDICES else symbol[2:],
                    name=(tencent_row or sina_row or {}).get("name", ""),
                    tencent=tencent_row,
                    sina=sina_row,
                    references=references,
                )
            )
    return result, errors


def _daily(rows, sina, *, unit=100):
    if not isinstance(rows, list) or not rows:
        raise ValueError("缺少日线")
    bars = {}
    clock = now()
    today = clock.date()
    for row in rows:
        if sina:
            day, op, high, low, close, volume = (
                row[key] for key in ("day", "open", "high", "low", "close", "volume")
            )
        else:
            day, op, close, high, low, volume = row[:6]
            volume = _number(volume) * unit
        day = _iso_day(day)
        if day.year < 1990 or day > today or not is_session(day):
            raise ValueError("日线日期无效")
        if (
            day == today
            and opening461.stage(clock)
            and all(_number(x) == 0 for x in (op, high, low, close, volume))
        ):
            # Some history sources append an empty current day before the first match.
            continue
        day = day.isoformat()
        if day in bars:
            raise ValueError("日线日期重复")
        op, high, low, close = _ohlc(op, high, low, close)
        bars[day] = dict(date=day, open=op, high=high, low=low, close=close, volume=int(_number(volume)))
    if not bars:
        raise ValueError("缺少已形成的日线")
    return [bars[d] for d in sorted(bars)]


def _series(code, kind, urls, parse):
    errors = []
    failed = empty = False
    for provider in _providers(kind):
        try:
            rows = sources17.observe(
                provider, kind, lambda: parse(json.loads(_get(urls[provider])), provider), retry=True
            )
            if not rows:
                empty = True
                continue
            if failed:
                _recovered(kind, provider)
            return rows
        except FeedError as exc:
            failed = True
            errors.append(f"{_NAMES[provider]}：{exc}")
        except _BAD_DATA:
            errors.append(f"{_NAMES[provider]}{kind}缺失或格式异常")
    if empty:
        return []
    raise FeedError(f"{code} 无有效{kind}。" + "；".join(errors))


def _raw_days(payload, provider, symbol):
    """Keep the market identity, raw prices and volume units coupled to the provider."""
    if provider == 2:
        data = _east_data(payload)
        if f"{data['market']}.{data['code']}" != _secid(symbol):
            raise ValueError("证券代码不匹配")
        return [row.split(",") for row in data["klines"]]
    if provider == 1:
        return payload
    if payload.get("code", 0) != 0:
        raise ValueError("腾讯日线请求异常")
    # Never substitute qfqday/hfqday for an unadjusted series.
    return payload["data"][symbol]["day"]


def fetch_history(code: str, limit: int = 150, *, include_source: bool = False) -> list[dict]:
    """Return up to limit unadjusted daily bars, oldest first."""
    symbol = _symbol(code)
    if type(limit) is not int or not 1 <= limit <= 640:
        raise ValueError("日线条数须为 1 到 640 的整数")
    urls = (
        f"{_TENCENT}fqkline/get?param={symbol},day,,,{limit},",
        f"{_SINA_KLINE}?symbol={symbol}&scale=240&ma=no&datalen={limit}",
        f"{_EAST_HISTORY}secid={_secid(symbol)}&klt=101&fqt=0&end=20500101&lmt={limit}"
        "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56",
    )

    def parse(payload, provider):
        raw = _raw_days(payload, provider, symbol)
        rows = _daily(raw, provider == 1, unit=_trade_unit(symbol, provider))[-limit:]
        if include_source:
            for row in rows:
                row["source"] = _NAMES[provider]
        return rows

    return _series(code, "日线", urls, parse)


def _iso_day(value):
    if type(value) is date:
        return value
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("日期须为 YYYY-MM-DD")
    return date.fromisoformat(value)


def _range_page(symbol, provider, first, last):
    if provider == 0:
        url = f"{_TENCENT}fqkline/get?param={symbol},day,{first},{last},640,"
    elif provider == 1:
        # Sina can only return the most recent bars. Check coverage before slicing.
        count = min(_SINA_RANGE_LIMIT, max(5, (now().date() - first).days + 1))
        url = f"{_SINA_KLINE}?symbol={symbol}&scale=240&ma=no&datalen={count}"
    else:
        url = (
            f"{_EAST_HISTORY}secid={_secid(symbol)}&klt=101&fqt=0&beg={first:%Y%m%d}"
            f"&end={last:%Y%m%d}&lmt=640&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56"
        )
    raw = _raw_days(json.loads(_get(url)), provider, symbol)
    if raw == []:
        # A pre-listing window is explicitly empty. A missing series is a parse error.
        return []
    bars = _daily(raw, provider == 1, unit=_trade_unit(symbol, provider))
    left, right = first.isoformat(), last.isoformat()
    if provider == 1:
        if len(bars) >= count and previous_session(date.fromisoformat(bars[0]["date"])) >= first:
            raise ValueError("新浪近期日线未覆盖起始日期")
        return [bar for bar in bars if left <= bar["date"] <= right]
    if bars[0]["date"] < left or bars[-1]["date"] > right:
        raise ValueError("服务商返回了请求区间外的日线")
    return bars


def fetch_history_range(
    code: str, start, end, *, cancel=None, include_source: bool = False
) -> list[dict]:
    """Explicit inclusive historical download. Never merge pages from different sources."""
    symbol = _symbol(code)
    start, end = _iso_day(start), _iso_day(end)
    if start.year < 1990 or not start <= end <= now().date():
        raise ValueError("历史起止日顺序无效，或超过 1990 年至今天的范围")
    if not is_session(end) and previous_session(end) < start:
        return []
    errors = []
    for provider in (0, 1, 2) if sources17.enabled() else (0, 1):
        if cancel is not None and cancel.is_set():
            raise InterruptedError("历史下载已暂停")
        bars = []
        last = end
        try:
            while last >= start:
                # 730 calendar days include at most 522 weekdays, below the 640-row limit.
                first = start if provider == 1 else max(start, last - timedelta(days=729))
                if last != end:
                    if cancel is None:
                        time.sleep(0.5)
                    elif cancel.wait(0.5):
                        raise InterruptedError("历史下载已暂停")
                batch = sources17.observe(
                    provider,
                    "历史日线",
                    lambda: _range_page(symbol, provider, first, last),
                    retry=True,
                    cancel=cancel,
                )
                if cancel is not None and cancel.is_set():
                    raise InterruptedError("历史下载已暂停")
                bars.extend(batch)
                last = first - timedelta(days=1)
            if bars:
                if include_source:
                    for bar in bars:
                        bar["source"] = _NAMES[provider]
                return sorted(bars, key=lambda b: b["date"])
            errors.append(f"{_NAMES[provider]}无区间数据")
        except FeedError as exc:
            errors.append(f"{_NAMES[provider]}：{exc}")
        except _BAD_DATA:
            errors.append(f"{_NAMES[provider]}返回异常或未覆盖请求区间")
    raise FeedError("区间日线下载失败。" + "；".join(errors))


def _tencent_minutes(data, symbol):
    if not data or symbol not in data or not data[symbol]["data"]:
        return []
    points = {}
    unit = _trade_unit(symbol)
    for item in data[symbol]["data"]["data"]:
        clock, price, total = item.split()[:3]
        if len(clock) != 4:
            raise ValueError("时间无效")
        clock = datetime.strptime(clock, "%H%M").strftime("%H:%M")
        price = _number(price)
        if price:
            points[clock] = (price, int(_number(total) * unit))
    result, previous = [], 0
    for clock, (price, total) in sorted(points.items()):
        if total < previous:
            raise ValueError("累计量倒退")
        result.append(dict(time=clock, price=price, volume=total - previous))
        previous = total
    return result


def _sina_minutes(rows):
    if not isinstance(rows, list):
        raise ValueError("分时格式异常")
    # One-minute bars are per-period shares and can span several sessions.
    points = {}
    for item in rows:
        stamp = datetime.strptime(item["day"], "%Y-%m-%d %H:%M:%S")
        price = _number(item["close"])
        if not price or not is_session(stamp.date()):
            raise ValueError("分时价格或日期异常")
        points[stamp] = dict(
            time=stamp.strftime("%H:%M"), price=price, volume=int(_number(item["volume"]))
        )
    if not points:
        return []
    last = max(points).date()
    return [points[stamp] for stamp in sorted(points) if stamp.date() == last]


def fetch_intraday(code: str) -> list[dict]:
    """Latest available session from one feed only. Never splice providers' minutes."""
    symbol = _symbol(code)
    urls = (
        f"{_TENCENT}minute/query?code={symbol}",
        f"{_SINA_KLINE}?symbol={symbol}&scale=1&ma=no&datalen=240",
    )

    def parse(payload, sina):
        return _sina_minutes(payload) if sina else _tencent_minutes(payload["data"], symbol)

    return _series(code, "分时", urls, parse)


def _market_page(url, page):
    """Retry a transient failure in place, before yielding any rows from this page."""
    for attempt in range(2):
        try:
            return json.loads(_get(url))
        except (FeedError, ValueError) as exc:
            cause = exc.__cause__
            retryable = not isinstance(cause, HTTPError) or cause.code == 408 or 500 <= cause.code < 600
            if attempt or not retryable:
                raise FeedError(f"新浪全 A 第 {page} 页获取失败（{exc}）") from exc
            time.sleep(1.5)


def iter_market(*, listing_only=False) -> Iterator[list[dict]]:
    """Directory reads must not discard suspended stocks or names without a trade yet."""
    seen = set()
    page_size = 100 if listing_only else _PAGE_SIZE
    for page in range(1, 201):
        if page > 1:
            time.sleep(0.5)
        url = (
            f"{_SINA_LIST}Market_Center.getHQNodeData?page={page}&num={page_size}"
            "&sort=symbol&asc=1&node=hs_a&symbol=&_s_r_a=page"
        )
        rows = _market_page(url, page)
        if not isinstance(rows, list) or (not rows and not seen):
            raise FeedError(f"新浪全 A 第 {page} 页数据异常")
        if not rows:
            return
        batch = []
        for item in rows:
            try:
                symbol = _symbol(item["code"])
                if symbol in seen or symbol != item["symbol"] or symbol in _INDICES:
                    continue
                if listing_only:
                    name = item["name"]
                    if not isinstance(name, str) or not 0 < len(name.strip()) <= 32:
                        continue
                    batch.append(dict(code=symbol[2:], name=name.strip()))
                    seen.add(symbol)
                    continue
                row = _quote(
                    symbol,
                    item["name"],
                    item["trade"],
                    item["settlement"],
                    item["open"],
                    item["high"],
                    item["low"],
                    item["volume"],
                    item["amount"],
                    "",
                    "新浪财经",
                )
                clock = str(item.get("ticktime", ""))
                row["ticktime"] = (
                    clock if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d", clock) else ""
                )
                batch.append(row)
                seen.add(symbol)
            except _BAD_DATA:
                continue
        if not batch:
            if period := opening461.stage(now()):
                raise FeedError(f"{period} · 沪深列表尚无完整成交报价，请先查看盘前行情，开盘后再试")
            raise FeedError(f"新浪全 A 第 {page} 页无有效新报价")
        yield batch
        if len(rows) < page_size:
            return
    raise FeedError("新浪全 A 页数异常，已停止获取")
