"""沪深个股盘中雷达。抓取、单股分析、同一时点评估分离，不写日线或提醒库。"""

import json
from collections import defaultdict
from datetime import date, datetime
from math import fsum

from radar.base import price_rules, quote_fields, symbols, timing
from radar.base import sessions as trading
from radar.market import demo, quote_decoders
from radar.market import feed_policy as sources17
from radar.market import minute_bars as metric18
from radar.market import quotes as feeds
from radar.market import sector_rotation as sectors

_SINA = "新浪财经"
_EAST = "东方财富"
_TRENDS = "https://push2his.eastmoney.com/api/qt/stock/trends2/get"
PERIODS = metric18.PERIODS


def _raw(code, provider):
    """只读取提供日期、开高低收及分钟成交量的接口。"""
    symbol = quote_fields.symbol(code)
    if provider == _SINA:
        url = f"{feeds.SINA_KLINE}?symbol={symbol}&scale=1&ma=no&datalen=240"
        rows = json.loads(feeds.get_text(url))
        if not isinstance(rows, list):
            raise ValueError("分钟格式异常")
        return rows, None, ""
    market = int(symbol.startswith("sh"))
    url = (
        f"{_TRENDS}?secid={market}.{code}&fields1=f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13"
        "&fields2=f51,f52,f53,f54,f55,f56,f57,f58&iscr=0&ndays=1"
    )
    data = json.loads(feeds.get_text(url))["data"]
    if data["code"] != code or data["market"] != market:
        raise ValueError("分钟代码或市场不匹配")
    rows = []
    for line in data["trends"]:
        day, op, close, high, low, lots, amount, *_ = line.split(",")
        rows.append(
            dict(
                day=day + ":00",
                open=op,
                high=high,
                low=low,
                close=close,
                volume=quote_fields.number(lots) * 100,
                amount=amount,
            )
        )
    name = data.get("name", "")
    if not isinstance(name, str) or len(name) > 32:
        raise ValueError("证券简称异常")
    return rows, price_rules.positive(data.get("preClose")), name.strip()


def _normalize(raw, clock):
    """截取单一交易日的已结束分钟。未完成分钟不落入缓存。"""
    points = {}
    for row in raw:
        stamp = datetime.fromisoformat(row["day"])
        if stamp.isoformat(" ") != row["day"] or stamp.tzinfo or stamp.second or stamp.microsecond:
            raise ValueError("非标准分钟时间")
        if (
            stamp.year < 1990
            or stamp > clock
            or not trading.is_session(stamp.date())
            or metric18.slot(row["day"]) is None
        ):
            continue
        op, high, low, close = quote_fields.ohlc(row["open"], row["high"], row["low"], row["close"])
        if high > 1e9 or not all(price_rules.price_fen(price) for price in (op, high, low, close)):
            raise ValueError("分钟价格不符合股票报价单位")
        volume = quote_fields.number(row["volume"])
        if not volume.is_integer() or stamp in points:
            raise ValueError("成交量或重复时间异常")
        amount = None
        if row.get("amount") not in (None, "", "-"):
            amount = quote_fields.number(row["amount"])
            if bool(volume) != bool(amount) or 0 < amount < 0.01:
                amount = None
        points[stamp] = dict(
            time=row["day"], open=op, high=high, low=low, close=close, volume=int(volume), amount=amount
        )
    if not points:
        raise ValueError("缺少可核验的分钟数据")
    day = max(points).date()
    rows = [points[t] for t in sorted(points) if t.date() == day]
    if metric18.slot(rows[0]["time"]) == 0:
        auction = rows.pop(0)
        if rows and metric18.slot(rows[0]["time"]) == 1:
            rows[0] = metric18.combine((auction, rows[0]))
    if not rows:
        raise ValueError("尚无完整分钟")
    return rows


def _demo(code):
    points = demo.intraday(code)
    if not points:
        raise feeds.FeedError(f"{code} 没有内置模拟分时")
    result = []
    for i, p in enumerate(points):
        close = p["price"]
        opening = points[max(i - 1, 0)]["price"]
        result.append(
            dict(
                day=demo.AS_OF[:11] + p["time"] + ":00",
                open=opening,
                high=max(opening, close),
                low=min(opening, close),
                close=close,
                volume=p["volume"],
                amount=p["volume"] * close,
            )
        )
    return _normalize(result, datetime.fromisoformat(demo.AS_OF))


def _phase(clock):
    if not trading.is_session(clock.date()):
        return "休市"
    hm = clock.strftime("%H:%M")
    if hm < "09:30":
        return "开盘前"
    if "11:30" <= hm < "13:00":
        return "午休"
    if hm >= "15:00":
        return "已收盘"
    if hm >= "14:57":
        return "收盘竞价"
    return timing.LIVE


def _quality(last, clock):
    stamp = datetime.fromisoformat(last["time"])
    if stamp > clock:
        return timing.STALE
    phase = _phase(clock)
    if phase in ("休市", "开盘前"):
        if stamp.date() == trading.previous_session(clock.date()) and last["time"][11:16] == "15:00":
            return timing.PREVIOUS
        return timing.STALE
    if stamp.date() != clock.date():
        return timing.STALE
    if phase == "已收盘":
        return timing.CLOSED if last["time"][11:16] == "15:00" else timing.STALE
    if phase == "午休":
        return timing.NOON if last["time"][11:16] == "11:30" else timing.STALE
    if phase == "收盘竞价":
        return phase if stamp.hour == 14 and stamp.minute >= 57 else timing.STALE
    if (clock - stamp).total_seconds() >= 120 or not last["volume"]:
        return timing.STALE
    if not trading.verified(clock.date()):
        return "交易日待核"
    return timing.LIVE


def _load(code, provider, clock):
    raw, prev, name = _raw(code, provider)
    return _normalize(raw, clock), provider, prev, name


def _live(code, clock):
    errors = []
    older = None
    providers = (_SINA, _EAST) if sources17.enabled() else (_SINA,)
    for provider in providers:
        try:
            candidate = sources17.observe(
                sources17.NAMES.index(provider), "分钟K", lambda: _load(code, provider, clock)
            )
            if _quality(candidate[0][-1], clock) != timing.STALE:
                return candidate
            if not older or candidate[0][-1]["time"] > older[0][-1]["time"]:
                older = candidate
        except feeds.FeedError as exc:
            errors.append(f"{provider} {exc}")
        except quote_decoders.PARSE_ERRORS:
            errors.append(f"{provider} 分钟数据缺失或格式异常")
    if older:
        return older
    raise feeds.FeedError(f"{code} 无有效分钟行情。{'；'.join(errors)}")


def _volume_base(code, bars, day):
    """前五个相邻交易日的完整日均量，严禁用当日量或未来数据。"""
    history = {}
    for b in bars or ():
        d = b.get("date")
        if b.get("code", code) == code and b.get("finalized", True) and not b.get("suspended"):
            history[d] = price_rules.positive(b.get("volume")) if d not in history else None
    volumes = []
    for _ in range(5):
        day = trading.previous_session(day)
        v = history.get(day.isoformat())
        if not v or v < 1:
            return None
        volumes.append(v)
    return fsum(volumes) / 5


def fetch(code, q, bars, mode, clock=None):
    """可缓存原始包。缺日线时量比不可用，缺同日昨收时停用涉及昨收的判据。"""
    if not isinstance(code, str) or not symbols.STOCK.fullmatch(code) or mode not in ("live", "demo"):
        raise ValueError("分钟雷达仅支持沪深 A 股和有效行情模式")
    clock = clock or timing.now()
    if mode == "demo":
        rows, source, prev, name = _demo(code), demo.SOURCE, None, ""
        q = next(x for x in demo.quotes() if x["code"] == code)
        bars = demo.history(code)
    else:
        rows, source, prev, name = _live(code, clock)
    q = q or {}
    if q.get("code", code) != code:
        q = {}
    stamp = rows[-1]["time"]
    try:
        ts = datetime.fromisoformat(q["time"])
        same_day = (
            ts.isoformat(" ") == q["time"]
            and ts.tzinfo is None
            and ts <= clock
            and q["time"][:10] == stamp[:10]
        )
    except (TypeError, KeyError, ValueError):
        same_day = False
    if mode == "demo" or (same_day and q.get("source") not in ("本地 CSV", demo.SOURCE)):
        prev = prev or price_rules.positive(q.get("prev"))
    if not price_rules.price_fen(prev):
        prev = None
    name = name or q.get("name") or ""
    industry, _ = sectors.classify(code, name, q.get("sector", ""))
    return dict(
        code=code,
        name=name or code,
        sector=industry,
        rows=rows,
        source=source,
        time=stamp,
        prev=prev,
        mode=mode,
        avgVolume=_volume_base(code, bars, date.fromisoformat(stamp[:10])),
    )


def _pct(price, base):
    return round((price / base - 1) * 100, 6) if base else None


def _direction(value):
    return (value > 0) - (value < 0)


def _event(stock, row, kind, label, detail, direction):
    return dict(
        code=stock["code"],
        name=stock["name"],
        sector=stock["sector"],
        source=stock["source"],
        time=row["time"],
        price=row["close"],
        kind=kind,
        label=label,
        detail=detail,
        direction=direction,
        eligible=stock["eligible"] and stock["time"] == row["time"],
    )


def _limits(packet):
    code, name = packet["code"], packet["name"]
    prev = price_rules.price_fen(packet["prev"])
    if not prev or name == code or price_rules.name_warning(name):
        return None
    upper, lower = price_rules.bounds(prev, 20 if code.startswith(("30", "68")) else 10)
    return (upper / 100, lower / 100)


def _speeds(rows, i, slot):
    """按真正的分钟端点比较，同一半日，不以 n 根替代 n 分钟。"""
    speed = {}
    for n in (1, 3, 5):
        base = slot - n
        value = None
        if base > (120 if slot > 120 else 0):
            # 收盘集合竞价常仅给 15:00 成交，不借用 14:57 充作 14:59。
            j = i - n
            if slot == 240 and n >= 3 and i and metric18.slot(rows[i - 1]["time"]) == 237:
                j += 2
            if j >= 0 and metric18.slot(rows[j]["time"]) == base:
                value = _pct(rows[i]["close"], rows[j]["close"])
        speed[n] = value
    return speed


def _spike(prior, row, key):
    values = [b[key] for b in prior]
    if row[key] is None or None in values or not sum(values):
        return None
    return row[key] * len(values) / fsum(values)


def _scan(packet, mode, clock, groups):
    rows = packet["rows"]
    last = rows[-1]
    quality = timing.DEMO if mode == "demo" else _quality(last, clock)
    stock = {key: packet[key] for key in ("code", "name", "sector", "source")}
    prev, avg = packet["prev"], packet["avgVolume"]
    stock.update(
        time=last["time"],
        price=last["close"],
        quality=quality,
        count=len(rows),
        eligible=quality == timing.LIVE,
        change=_pct(last["close"], prev),
    )
    events = []
    limits = _limits(packet)
    prior_slot, high, total = 0, 0, 0
    run = 0
    was_fading = hit_limit = at_limit = False
    previous_ratio = previous_ma = None

    def emit(kind, label, detail, direction):
        events.append(_event(stock, row, kind, label, detail, direction))

    for i, row in enumerate(rows):
        slot = metric18.slot(row["time"])
        if slot != prior_slot + 1 or slot == 121:
            run = 0
            previous_ma = None
        run += 1
        price = row["close"]
        speeds = _speeds(rows, i, slot)
        total += row["volume"]
        continuous = metric18.contiguous(1, slot, i + 1, prior_slot)
        prior_slot = slot
        ratio = total * 240 / slot / avg if avg and continuous else None
        volume = amount = None
        if run >= 11:
            prior = rows[i - 10 : i]
            volume, amount = _spike(prior, row, "volume"), _spike(prior, row, "amount")
        if i == len(rows) - 1:
            stock.update(
                speed1=speeds[1],
                speed3=speeds[3],
                speed5=speeds[5],
                ratio=ratio,
                volumeSpike=volume,
                amountSpike=amount,
            )
        if not row["volume"]:
            continue
        for n, threshold in ((1, 0.3), (3, 0.5), (5, 0.8)):
            value = speeds[n]
            if value is not None and abs(value) >= threshold:
                emit(
                    f"speed{n}",
                    f"{n}分钟{'急涨' if value > 0 else '急跌'}",
                    f"{n} 分钟涨跌幅 {value:+.2f}% · 阈值 ±{threshold:.1f}%",
                    _direction(value),
                )
        if volume is not None and volume >= 2.5:
            emit("volume", "突然放量", f"成交量为前 10 分钟均量的 {volume:.2f} 倍", 0)
        if amount is not None and amount >= 2.5:
            emit("amount", "成交额异常", f"成交额为前 10 分钟均额的 {amount:.2f} 倍", 0)
        if ratio is not None and slot >= 5:
            if ratio >= 2 and (previous_ratio is None or previous_ratio < 2):
                emit("ratio", "量比异动", f"量比 {ratio:.2f} · 累计每分钟均量对比前 5 日", 0)
            previous_ratio = ratio
        if continuous and slot > 10 and high and price >= high * 1.001:
            emit("high", "突破前高", f"收价 {price:.2f} 高于此前日内高点 {high:.2f} 至少 0.1%", 1)
        if run >= 20:
            ma = fsum(b["close"] for b in rows[i - 19 : i + 1]) / 20
            if previous_ma is not None:
                window = rows[i - 20 : i]
                top, bottom = max(b["high"] for b in window), min(b["low"] for b in window)
                if top <= bottom * 1.012 and price >= top * 1.001:
                    emit("platform", "突破平台", f"突破前 20 分钟窄幅区间 {bottom:.2f}–{top:.2f}", 1)
                if rows[i - 1]["close"] >= previous_ma and price < ma:
                    emit("ma20", "跌破均线", f"收价 {price:.2f} 下穿分钟 MA20 {ma:.2f}", -1)
            previous_ma = ma
        high = max(high, row["high"])
        if prev and continuous:
            fading = high >= prev * 1.02 and price <= high * 0.99
            if fading and not was_fading:
                emit("fade", "冲高回落", f"日高 {high:.2f} · 从高点回落 {-_pct(price, high):.2f}%", -1)
            was_fading = fading
        late = speeds[5]
        if slot >= 210 and late is not None and abs(late) >= 0.6:
            emit(
                "late",
                "尾盘拉升" if late > 0 else "尾盘跳水",
                f"尾盘 5 分钟 {late:+.2f}%",
                _direction(late),
            )
        if limits and (row["high"] > limits[0] or row["low"] < limits[1]):
            limits = None
        if limits and continuous:
            upper = limits[0]
            if price == upper and not at_limit:
                emit(
                    "reseal" if hit_limit else "limit",
                    "涨停回封" if hit_limit else "触及涨停",
                    f"分钟收价达到估算涨停价 {upper:.2f} · 封单待核",
                    1,
                )
            elif price < upper and (at_limit or row["high"] == upper):
                emit("open", "涨停开板", f"触及估算涨停价 {upper:.2f} 后收于 {price:.2f}", -1)
            hit_limit |= row["high"] == upper
            at_limit = price == upper
        sector = stock["sector"]
        if (
            sector
            and sector not in ("未知", "未分类", "未归类", "其他", "暂无", "—", "-", "--")
            and abs(speeds[5] or 0) >= 0.4
        ):
            groups[sector, row["time"], _direction(speeds[5])].append((stock, row))
    return stock, events


def analyze(packets, period=1, code="", mode="live", clock=None):
    """同一批、同一分钟、同一行业内判定联动。切换周期不请求网络，不改变异动依据。"""
    if mode not in ("live", "demo"):
        raise ValueError("无效行情模式")
    clock = clock or timing.now()
    stocks, events, groups = [], [], defaultdict(list)
    available = {}
    for packet in packets:
        if packet.get("mode") != mode or not packet.get("rows"):
            continue
        if mode == "live" and (
            packet["source"] not in (_SINA, _EAST) or packet["time"] > clock.isoformat(" ")
        ):
            continue
        ticker = packet["code"]
        if ticker not in available or packet["time"] > available[ticker]["time"]:
            available[ticker] = packet
    for packet in available.values():
        stock, hits = _scan(packet, mode, clock, groups)
        stocks.append(stock)
        events.extend(hits)
    for (sector, stamp, direction), members in groups.items():
        if len(members) < 3:
            continue
        names = "、".join(s["name"] for s, _ in members[:6])
        detail = f"{sector} · 样本中 {len(members)} 只 5 分钟同向{'上涨' if direction > 0 else '下跌'} ≥0.4% · {names}"
        for stock, row in members:
            events.append(_event(stock, row, "sector", "板块集体异动", detail, direction))
    events.sort(key=lambda event: event["time"], reverse=True)
    if not code:
        code = next(iter(available), "")
    rows = metric18.chart(available.get(code, {}).get("rows", []), period)
    return dict(
        period=period,
        code=code,
        rows=rows,
        stocks=stocks,
        events=events,
        time=max((s["time"] for s in stocks), default=""),
        phase="模拟回放" if mode == "demo" else _phase(clock),
    )
