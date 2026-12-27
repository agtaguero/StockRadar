"""六项短线规则。输入为截至报价时刻的同日快照与已合入报价的有效日线。"""

from math import ceil, fsum, isfinite

from radar.base import price_rules
from radar.base.symbols import STOCK as _STOCK

_TRIGGERS = {
    "放量突破": "现价突破前 20 日高，现价>MA5>MA20，位于日内上半区，量≥前 5 日均量 1.50 倍",
    "首板突破": "昨未收涨停，今日非一字涨停且突破前 20 日高",
    "强势股回调": "至峰值 10 日涨≥5%，至昨回撤 1.5%～8%，今日翻红且现价≥MA20、MA10>MA20，量≤前 5 日均量 1.30 倍",
    "缩量洗盘": "MA5>MA20，MA20 高于 5 日前，今日下跌≤3%且现价≥MA20，量≤前 5 日均量 0.75 倍",
    "板块龙头": "行业至少 3 只、涨≥0.5%，个股居首、涨≥2%且领先≥1 个百分点，现价≥MA5，量≥前 5 日均量",
    "竞价异动": "09:25 高开 2%～7%，竞价量≥前 5 日均量的 2%",
}


def _missing(name, message):
    return dict(
        strategy=name,
        technical=None,
        volumeScore=None,
        matched=False,
        available=False,
        trigger=_TRIGGERS[name],
        reasons=[],
        risks=[],
        anchor=None,
        stop=None,
        missing=message,
    )


def _signal(name, technical, volume_score, matched, reasons, anchor, risks, detail=""):
    # 关注价按分进位，避免把尚未达到门槛的价格显示为确认价。失效参考下浮 3%。
    cents = ceil(round(anchor * 100, 8))
    return dict(
        strategy=name,
        technical=technical,
        volumeScore=volume_score,
        matched=matched,
        available=True,
        trigger=_TRIGGERS[name] + detail,
        reasons=reasons,
        risks=risks,
        anchor=cents / 100,
        stop=max(1, min(cents - 1, (cents * 97 + 50) // 100)) / 100,
        missing="",
    )


def _pct(price, base):
    return round(100 * (price / base - 1), 6)


def _expansion(ratio):
    for threshold, score in ((2, 100), (1.5, 90), (1.2, 75), (1, 60), (0.8, 35)):
        if ratio >= threshold:
            return score
    return 10


def _first_board(bars, rate, upper, peak, ratio, volume_text):
    name = "首板突破"
    before, yesterday, today = bars[-3:]
    if yesterday["date"] != price_rules.previous_session_iso(today["date"]) or before[
        "date"
    ] != price_rules.previous_session_iso(yesterday["date"]):
        return _missing(name, "缺少相邻的前两个交易日，不能排除连板")
    base, last = price_rules.price_fen(before["close"]), price_rules.price_fen(yesterday["close"])
    if (
        not base
        or not before.get("finalized", True)
        or not yesterday.get("finalized", True)
        or (yesterday.get("name") and price_rules.name_warning(str(yesterday["name"])))
        or ("prev" in yesterday and price_rules.price_fen(yesterday["prev"]) != base)
    ):
        return _missing(name, "近两日收盘或昨日限价依据不可核验，不能排除连板")
    prior_upper, prior_lower = price_rules.bounds(base, rate)
    if prior_lower <= 0 or not price_rules.valid_range(yesterday, last, prior_upper, prior_lower):
        return _missing(name, "昨日价格超出估算范围，需核实除权或特殊交易")

    first, at_limit, breakout = (
        last < prior_upper,
        price_rules.price_fen(today["close"]) == upper,
        today["close"] > peak,
    )
    risks = []
    if not first:
        risks.append("昨日已收在估算涨停价，今日再涨停属于连板")
    if at_limit:
        risks.append("现价处于估算涨停价，可能无法成交，也可能开板回落")
    elif price_rules.price_fen(today["high"]) == upper:
        risks.append("盘中触及估算涨停价后回落，当前未封板")
    return _signal(
        name,
        25 * first + 50 * at_limit + 25 * breakout,
        _expansion(ratio),
        first and at_limit and breakout,
        [
            f"按 {rate}% 估算，昨收 {last / 100:.2f} 元，昨日涨停价 {prior_upper / 100:.2f} 元",
            f"今日最高 {today['high']:.2f} 元，现价 {today['close']:.2f} 元，估算涨停价 {upper / 100:.2f} 元",
            f"前 20 日高 {peak:.2f} 元",
            volume_text,
        ],
        upper / 100,
        risks,
        f"（估算涨停价 {upper / 100:.2f} 元）",
    )


def _pullback(bars, ma10, ma20, ratio, volume_text):
    # 峰值与涨幅均在回调日（昨日）之前固定，今日的最高价不参与。
    pivot = max(range(-7, -2), key=lambda i: (bars[i]["close"], i))
    top = bars[pivot]["close"]
    gain = _pct(top, bars[pivot - 10]["close"])
    yesterday, price = bars[-2]["close"], bars[-1]["close"]
    drop = -_pct(yesterday, top)
    strong, retraced, rebound = gain >= 5, 1.5 <= drop <= 8, price > yesterday
    trend = price >= ma20 and ma10 > ma20
    risks = []
    if drop > 8:
        risks.append(f"昨收已从峰值回撤 {drop:.2f}%，可能已转弱")
    if price < ma20:
        risks.append("现价低于 MA20，反弹支撑不足")
    if ratio > 1.3:
        risks.append("成交量超过前 5 日均量的 1.30 倍，回调后分歧较大")
    return _signal(
        "强势股回调",
        30 * strong + 30 * retraced + 20 * trend + 20 * rebound,
        100 if 0.8 <= ratio <= 1.1 else 80 if ratio <= 1.3 else 35,
        strong and retraced and rebound and trend and ratio <= 1.3,
        [
            f"昨日前 5 日最高收盘 {top:.2f} 元（{bars[pivot]['date']}），较 10 日前 {gain:+.2f}%",
            f"昨收 {yesterday:.2f} 元，较峰值 {-drop:+.2f}%，今日 {_pct(price, yesterday):+.2f}%",
            f"现价 {price:.2f} 元，MA10 {ma10:.2f} 元，MA20 {ma20:.2f} 元",
            volume_text,
        ],
        max(ma20, yesterday + 0.01),
        risks,
    )


def _leader(ctx, prev, price, ma5, ratio, volume_text):
    name = "板块龙头"
    sector = str(ctx.get("sector") or "").strip()
    count, rank, average = ctx.get("sectorCount"), ctx.get("sectorRank"), ctx.get("sectorChange")
    if sector in ("", "-", "--", "—", "未知", "未分类", "未归类"):
        return _missing(name, "缺少个股行业，无法比较同业排名")
    if not isinstance(count, int) or count < 3:
        return _missing(name, f"{sector}同日有效样本不足 3 只")
    if type(rank) is not int or not 1 <= rank <= count:
        return _missing(name, "缺少有效的行业内个股涨幅排名")
    if type(average) not in (int, float) or not isfinite(average):
        return _missing(name, "缺少同日行业平均涨跌幅")
    change = _pct(price, prev)
    lead = round(change - average, 6)
    top, rising, ahead, strong = rank == 1, average >= 0.5, lead >= 1, change >= 2 and price >= ma5
    risks = [f"仅比较{sector}同日有效的 {count} 只股票，样本变化可能影响排名"]
    if not rising:
        risks.append("行业整体涨幅不足 0.50%，个股领先可能缺少同业支持")
    return _signal(
        name,
        35 * top + 20 * rising + 20 * ahead + 25 * strong,
        _expansion(ratio),
        top and rising and ahead and strong and ratio >= 1,
        [
            f"{sector}平均 {average:+.2f}%，个股 {change:+.2f}%，排名 {rank}/{count}",
            f"相对行业 {lead:+.2f} 个百分点，现价 {price:.2f} 元，MA5 {ma5:.2f} 元",
            volume_text,
        ],
        max(ma5, prev * (1 + max(2, average + 1) / 100)),
        risks,
    )


def _auction(entry, today, prev, mean_volume, stamp):
    name = "竞价异动"
    if stamp and stamp[11:16] < "09:25":
        return _missing(name, "报价早于 09:25 开盘集合竞价成交时点")
    if not isinstance(entry, dict) or entry.get("date") != today["date"]:
        return _missing(name, "缺少当日 09:25 集合竞价成交价量，不能用日线推算")
    price, volume = price_rules.price_fen(entry.get("price")), entry.get("volume")
    if not price or price != price_rules.price_fen(today["open"]):
        return _missing(name, "竞价成交价无效或与当日开盘价不符")
    if type(volume) not in (int, float) or not 0 < volume <= today["volume"] or volume != int(volume):
        return _missing(name, "竞价成交量缺失、非整股或超过当日累计成交量")

    # 仅用竞价成交、昨收和历史量计算。不能用当日后续涨跌、全天量确认竞价信号。
    gap = _pct(price / 100, prev)
    share = volume * 100 / mean_volume
    score = 100 if share >= 3 else 85 if share >= 2 else 55 if share >= 1 else 15
    risks = ["竞价只反映开盘撮合，连续交易后可能回落"]
    if gap > 7:
        risks.append("竞价高开超过 7%，跳空幅度过大")
    return _signal(
        name,
        100 if 2 <= gap <= 7 else 50 if gap > 0 else 0,
        score,
        2 <= gap <= 7 and share >= 2,
        [
            f"竞价成交价 {price / 100:.2f} 元，昨收 {prev:.2f} 元，涨跌幅 {gap:+.2f}%",
            f"竞价成交 {volume:,.0f} 股，前 5 日均量 {mean_volume:,.1f} 股，占比 {share:.2f}%",
            f"达到 2% 需至少 {ceil(mean_volume / 50):,} 股",
        ],
        price / 100,
        risks,
    )


def evaluate(q: dict, bars: list[dict], ctx: dict) -> list[dict]:
    """只读取报价日及之前的日线。不可判断时保留相应策略和缺失原因。"""
    stamp = str(q.get("time") or "")
    if bars and stamp and bars[-1]["date"] > stamp[:10]:
        bars = [bar for bar in bars if bar["date"] <= stamp[:10]]
    if len(bars) < 60 or (stamp and bars[-1]["date"] != stamp[:10]):
        return [_missing(name, "缺少截至报价日的 60 根日线") for name in _TRIGGERS]
    today = bars[-1]
    code = str(q.get("code") or "")
    problem = price_rules.name_warning(str(q.get("name") or ""))
    prev_fen, price_fen = price_rules.price_fen(q.get("prev")), price_rules.price_fen(today["close"])
    rate = 20 if code.startswith(("30", "68")) else 10
    if not _STOCK.fullmatch(code):
        problem = "缺少有效沪深 A 股代码"
    elif not prev_fen or prev_fen != price_rules.price_fen(bars[-2]["close"]):
        problem = "昨收缺失或与上根日线不符，需核实除权及日线缺口"
    elif not problem:
        upper, lower = price_rules.bounds(prev_fen, rate)
        if not price_fen or lower <= 0 or not price_rules.valid_range(today, price_fen, upper, lower):
            problem = "价格无效或超过估算涨跌停范围，需核实除权及特殊交易"
        elif price_rules.price_fen(today["high"]) == price_rules.price_fen(
            today["low"]
        ) and price_fen in (upper, lower):
            problem = "一字涨跌停，成交受限"
    if problem:
        return [_missing(name, problem) for name in _TRIGGERS]

    def ma(n, ago=0):
        return round(fsum(b["close"] for b in bars[-n - ago : -ago or None]) / n, 8)

    prev, price = prev_fen / 100, price_fen / 100
    ma5, ma10, ma20, old20 = ma(5), ma(10), ma(20), ma(20, 5)
    change = _pct(price, prev)
    peak = max(b["high"] for b in bars[-21:-1])
    span = today["high"] - today["low"]
    position = round((price - today["low"]) / span, 8) if span else 0.5
    mean_volume = fsum(b["volume"] for b in bars[-6:-1]) / 5
    ratio = today["volume"] / mean_volume
    live = not today.get("finalized", True) or (stamp and stamp[11:16] < "15:00")
    volume_text = (
        f"{'盘中累计量' if live else '当日成交量'} {today['volume']:,.0f} 股，"
        f"为前 5 日均量 {mean_volume:,.1f} 股的 {ratio:.2f} 倍"
    )

    risks = []
    if today["high"] > peak >= price:
        risks.append("盘中越过前高后回落，现价未站稳")
    if ratio < 1.5:
        risks.append("成交量不足前 5 日均量的 1.50 倍，突破缺少量能确认")
    if position < 0.5:
        risks.append("现价位于日内下半区，冲高回落风险较大")
    breakout = _signal(
        "放量突破",
        40 * (price > peak) + 20 * (price > ma5) + 20 * (ma5 > ma20) + round(20 * position),
        _expansion(ratio),
        price > peak and price > ma5 > ma20 and position >= 0.5 and ratio >= 1.5,
        [
            f"现价 {price:.2f} 元，较前 20 日高点 {peak:.2f} 元 {_pct(price, peak):+.2f}%",
            f"MA5 {ma5:.2f} 元，MA20 {ma20:.2f} 元，日内位置 {position:.0%}",
            volume_text,
        ],
        peak + 0.01,
        risks,
        f"（前高 {peak:.2f} 元）",
    )

    uptrend, rising = ma5 > ma20, ma20 > old20
    held, down = price >= ma20, -3 <= change < 0
    risks = []
    if change < -3 or not held:
        risks.append("跌幅过大或跌破 MA20，可能已转弱")
    if ratio > 0.75:
        risks.append("成交量超过前 5 日均量的 0.75 倍，缩量不足")
    if down and ratio <= 0.75:
        risks.append("缩量下跌也可能是承接不足，量价不能证实洗盘意图")
    wash = _signal(
        "缩量洗盘",
        30 * uptrend + 20 * rising + 25 * held + 25 * down,
        100 if ratio <= 0.6 else 85 if ratio <= 0.75 else 50 if ratio <= 1 else 15,
        uptrend and rising and held and down and ratio <= 0.75,
        [
            f"MA5 {ma5:.2f} 元，MA20 {ma20:.2f} 元，5 日前 MA20 {old20:.2f} 元",
            f"现价 {price:.2f} 元，当日 {change:+.2f}%，距 MA20 {_pct(price, ma20):+.2f}%",
            volume_text,
        ],
        ma20,
        risks,
    )
    rows = [
        breakout,
        _first_board(bars, rate, upper, peak, ratio, volume_text),
        _pullback(bars, ma10, ma20, ratio, volume_text),
        wash,
        _leader(ctx, prev, price, ma5, ratio, volume_text),
        _auction(ctx.get("auction"), today, prev, mean_volume, stamp),
    ]
    if live and ratio < 1:
        for row in rows[2:4]:
            row["risks"].append("盘中累计量与完整日量比较，可能过早判断缩量")
    return rows
