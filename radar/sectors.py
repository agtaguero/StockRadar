"""Local equal-weight sector rotation, plus optional dated Eastmoney snapshots."""

import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException
from math import fsum, isfinite
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .feeds import FeedError
from .trading import is_session, previous_session, verified

_STOCK = re.compile(r"(?:00[0123]|30[01]|60[0135]|68[89])[0-9]{3}")
_WINDOW = 20
_CST = timezone(timedelta(hours=8))

# Local subject tags for a subset of stocks. Never infer a business from a ticker prefix.
# Each code has one default industry and can belong to multiple themes.
_LOCAL = {
    "食品饮料": {
        "白酒": "600519 000858 000568 600809 600702 000596 002304 603369 000799 600779 603198 603589",
        "啤酒": "600600 000729 600132 002461 600573",
        "乳制品": "600887 600597 002946 002732 605388",
        "调味品": "603288 600872 603027 603317 603755",
        "休闲食品": "002557 300783 002847 603517 603719",
    },
    "银行": {
        "股份制银行": "600036 000001 600000 601166 600016 601998 600015 601818 601916",
        "国有大行": "601398 601288 601988 601939 601328 601658",
        "城商行": "601009 601169 002142 600919 601229 600926 601838 601577 002936 601187",
        "农商行": "601128 601077 002966 601860 601528 603323 002839",
    },
    "非银金融": {
        "券商": "600030 300059 601688 000776 600999 601211 600958 601881 601066 600109 601901 601377 002736 601108 601990 601198 600061 600918",
        "保险": "601318 601601 601628 601336 601319",
    },
    "通信设备": {
        "光通信": "300308 300502 300394 002281 300548 600487 600522 300570 300620 300913 688498",
        "5G 设备": "000063 600498 002465 002792 002194",
    },
    "通信服务": {"电信运营商": "600941 601728 600050"},
    "电子元件": {
        "PCB": "002463 002916 300476 002938 603228 600183 002384 300657 002636 300852",
        "消费电子": "002475 002241 300433 688036 002600 002456 002273 300115 002055",
        "服务器": "601138",
        "显示面板": "000725 000100 688538 000050 600707",
    },
    "计算机设备": {"服务器": "000977 603019 000938 000066"},
    "半导体": {
        "晶圆制造": "688981 688347 600460",
        "半导体设备": "002371 688012 688072 688120 688082 300604 688200",
        "存储芯片": "603986 688008 300223 688525 688110",
        "芯片设计": "688256 688041 688047 603501 603893 688521 688099 688220 603160 688608 300661",
        "封装测试": "600584 002156 002185 688372",
        "功率半导体": "603290 688396 600171 300373 688711",
    },
    "软件服务": {
        "办公软件": "688111 688095",
        "金融科技": "300033 600570 300377 300085 300468 600446",
        "人工智能": "002230 688088 300418 300496 688327 688787",
        "企业软件": "600588 300170 600845 002410 600536",
        "网络安全": "688561 002439 300454 300369 601360",
    },
    "电力设备": {
        "锂电池": "300750 300014 002074 300207 688567 688063 300438 300073 300037 002812 002709 300450 603659",
        "光伏": "601012 300274 600438 688599 688223 002459 300763 002129 300724 600732 688390 688516",
        "风电": "002202 601615 300772 601016 300129 688349",
        "发电设备": "600875 601727",
        "电机": "600580 002249 603728 002196",
        "智能电网": "600406 000400 600089 601179 600550 600312 002028",
    },
    "汽车整车": {
        "新能源车": "002594 600104 000625 601633 601127 601238 600418 000800 600733 600006",
        "商用车": "600066 000951 600166 000957",
    },
    "汽车零部件": {
        "汽车电子": "002920 002405 600699 601799 002906",
        "汽车配件": "601689 600660 603179 000338 603305 600741 002050",
    },
    "有色金属": {
        "黄金": "601899 600547 600489 600988 000975 002155",
        "铜矿": "603993 600362 000878 000630 601168",
        "铝业": "601600 000807 002532 600219 000933",
        "稀土": "600111 000831 600392 600259 000970 300748",
        "锂矿": "002466 002460",
        "电池金属": "603799 300618 002738 002340 600549",
    },
    "医药生物": {
        "创新药": "600276 688235 688180 002422 600196 300558 688266",
        "医药外包": "603259 300347 300759 002821 300363 688202",
        "医疗器械": "300760 688271 002223 300003 300595 688161",
        "中药": "000538 600085 002603 600436 000999 600332 600129 600750 600062",
        "医疗服务": "300015 600763 603882 300244",
        "疫苗": "300122 300142 300601 002007 688185",
    },
    "公用事业": {
        "水电": "600900 600025 600886 600674 600236",
        "核电": "601985 003816",
        "火电": "600011 600795 600027 600021 600863 600023 000539",
        "绿色电力": "001289 600905 600956 000591 600483",
    },
    "家用电器": {
        "白色家电": "000333 000651 600690 000921 000521",
        "小家电": "002032 002242 603486 688169 002959",
    },
    "能源": {
        "石油石化": "601857 600028 600938 601808 600871 600346 002493",
        "煤炭": "601088 601225 600188 601898 600985 601699 000983 600123",
    },
    "交通运输": {
        "航空机场": "601111 600115 600029 601021 600009 600004 603885",
        "航运港口": "601919 600026 601872 600018 601000 601018 001872",
        "快递物流": "002352 600233 002120 002468 601598",
        "铁路": "601816 601006 601333",
    },
    "工程机械": {"工程装备": "600031 601100 000425 000157 000528 600761 601717"},
    "建筑装饰": {"基建": "601668 601390 601186 601800 601669 601868 601618 601117"},
    "建筑材料": {"水泥": "600585 600801 000877 000401", "装修建材": "002271 000786 600176 603737"},
    "房地产": {"地产开发": "600048 000002 001979 600383 600895 600606 600325"},
    "传媒": {"游戏": "002555 002602 002624 002517 603444", "影视": "300251 300027 601595 600977 002739"},
    "农林牧渔": {"生猪养殖": "002714 300498 000876 002100", "种业": "000998 002041 600313"},
    "基础化工": {"化工材料": "600309 002601 600426 600989 002648 600486 002064"},
    "钢铁": {"钢铁冶炼": "600019 000932 000708 600010 600282 000898 600808"},
}
_EXTRA = {
    "新能源车": "300750 300014 002074 600580 002050 601689 002920 002405",
    "储能": "300750 300274 300014 688390 002594 688063",
    "核电": "600875 601727",
    "人工智能": "688111 688256 688041 688047 000977 603019 300033 601360",
    "算力基础设施": "300308 300502 300394 002463 002916 601138 000977 603019 000063 688256 688041",
    "消费电子": "601138 002938 000725 000100",
    "芯片设计": "603986 688008",
    "绿色电力": "600900 600025 601985 003816 600674 600886",
    "铜矿": "601899",
    "金融科技": "300059 601318 600036 000001",
    "品牌消费": "600519 000858 000568 600887 600600 000333 000651 600690",
}
_INDUSTRIES = {}
_TAGS = defaultdict(list)
for _industry, _groups in _LOCAL.items():
    for _theme, _codes in _groups.items():
        for _code in _codes.split():
            _INDUSTRIES[_code] = _industry
            _TAGS[_code].append(_theme)
for _theme, _codes in _EXTRA.items():
    for _code in _codes.split():
        _TAGS[_code].append(_theme)


def classify(code, name, sector, market=None):
    """Never guess from a display name. Full queries use the provider's taxonomy first."""
    extra = (market or {}).get("classifications", {}).get(code, {})
    industry = str(sector or "").strip() or _INDUSTRIES.get(code) or extra.get("sector", "")
    if market and market.get("all"):
        industry = extra.get("sector") or industry
    themes = dict.fromkeys([*_TAGS.get(code, []), *extra.get("themes", [])])
    return industry, list(themes)


def _positive(value):
    return type(value) in (float, int) and 0 < value <= 1e16


def _sample(quotes):
    selected = {}
    for q in quotes:
        code, stamp = q.get("code"), q.get("time")
        if not isinstance(code, str) or not _STOCK.fullmatch(code) or not isinstance(stamp, str):
            continue
        try:
            tick = datetime.fromisoformat(stamp)
        except ValueError:
            continue
        if (
            tick.isoformat(" ") != stamp
            or not is_session(tick.date())
            or not _positive(q.get("volume"))
            or not _positive(q.get("prev"))
            or not _positive(q.get("price"))
            or q.get("suspended")
        ):
            continue
        if code not in selected or stamp >= selected[code]["time"]:
            selected[code] = q
    day = max((q["time"][:10] for q in selected.values()), default="")
    return day, [q for q in selected.values() if q["time"][:10] == day]


def _window(day):
    if not day:
        return []
    dates = [date.fromisoformat(day)]
    for _ in range(_WINDOW):
        dates.append(previous_session(dates[-1]))
    return [d.isoformat() for d in reversed(dates)]


def _return(price, prev):
    if not price or not prev:
        return None
    value = 100 * (price - prev) / prev
    return round(value, 8) if isfinite(value) else None


def _series(q, history, dates):
    # Two adjacent confirmed closes are required. Do not bridge a suspension or fill a gap.
    closes = {
        b["date"]: b["close"]
        for b in history(q["code"])
        if b.get("date")
        and b.get("finalized", True)
        and not b.get("suspended")
        and _positive(b.get("volume", 1))
        and _positive(b.get("close"))
    }
    # For CSV, "prev" can refer to an arbitrary earlier row, even months ago.
    if q.get("source") == "本地 CSV" and closes.get(dates[-2]) != q["prev"]:
        return None
    changes = [_return(closes.get(d), closes.get(p)) for p, d in zip(dates, dates[1:-1])]
    changes.append(_return(q["price"], q["prev"]))
    return changes


def _point(values):
    valid = [x for x in values if x is not None]
    return dict(
        count=len(valid),
        up=sum(x > 0 for x in valid),
        change=round(fsum(valid) / len(valid), 6) if valid else None,
    )


def _streak(series, size):
    if size < 2:
        return None, False
    days = 0
    for point in reversed(series):
        if point["count"] != size:
            return days, True
        if point["change"] < 1 or 2 * point["up"] < size:
            return days, False
        days += 1
    return days, True


def _rank(groups, changes):
    result = []
    for name, codes in groups.items():
        members = sorted(codes, key=lambda code: (-changes[code][-1], code))
        rising = [code for code in members if changes[code][-1] > 0]
        series = [_point(day) for day in zip(*(changes[code] for code in members))]
        days, floor = _streak(series, len(members))
        result.append(
            dict(
                name=name,
                members=members,
                leader=rising[0] if rising else None,
                followers=rising[1:],
                series=series,
                streak=days,
                streakFloor=floor,
                **series[-1],
            )
        )
    result.sort(key=lambda r: (-r["change"], -r["up"] / r["count"], -r["count"], r["name"]))
    return result


def summarize(quotes, history, market=None):
    """Compute both views in one pass over dated local quotes and daily bars."""
    day, sample = _sample(quotes)
    if not market or market.get("day") != day:
        market = None
    dates = _window(day)
    stocks, changes = {}, {}
    sectors, themes = defaultdict(list), defaultdict(list)
    for q in sample:
        code, name = q["code"], q.get("name") or q["code"]
        industry, labels = classify(code, name, q.get("sector"), market)
        change = _return(q["price"], q["prev"])
        if change is None:
            continue
        if industry or labels or q.get("source") == "本地 CSV":
            series = _series(q, history, dates)
            if not series:
                continue
            changes[code] = series
        stocks[code] = dict(
            code=code,
            name=name,
            sector=industry,
            themes=labels,
            price=q["price"],
            change=change,
            time=q["time"],
        )
        if industry:
            sectors[industry].append(code)
        for label in labels:
            themes[label].append(code)
    classified = sum(map(len, sectors.values()))
    return dict(
        day=day,
        dates=dates[1:],
        total=len(stocks),
        classified=classified,
        unclassified=len(stocks) - classified,
        themed=sum(bool(s["themes"]) for s in stocks.values()),
        skipped=len(quotes) - len(stocks),
        stocks=stocks,
        calendarVerified=bool(dates) and all(verified(date.fromisoformat(d)) for d in dates),
        sectors=_rank(sectors, changes),
        themes=_rank(themes, changes),
    )


# Fixed public industry sample. Eastmoney supplies each name, timestamp and net amount.
_BOARDS = tuple(
    "BK" + code
    for code in (
        "0420 0421 0422 0424 0427 0428 0429 0433 0436 0437 0438 0440 0447 0448 0450 0451 "
        "0454 0456 0457 0458 0459 0464 0465 0470 0471 0473 0474 0475 0478 0481 0538 0725 "
        "0726 0727 0728 0729 0730 0731 0732 0733 0734 0735 0736 0737 0738 0739 0740 1029 "
        "1030 1031 1032 1033 1034 1035 1036 1037 1038 1039 1040 1041 1042 1043 1044 1045 1046"
    ).split()
)
_URL = "https://push2delay.eastmoney.com/api/qt/ulist.np/get?fltt=2&fields=f12,f14,f62,f124,f184,f100,f103&secids="
_MAX_BYTES = 512 * 1024


def _field(value, maximum):
    if isinstance(value, bool):
        return None
    try:
        n = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return n if abs(n) <= maximum else None


def _label(value):
    if not isinstance(value, str):
        return ""
    text = value.strip()
    return text if text not in ("-", "--") and len(text) <= 32 and text.isprintable() else ""


def _parse_market(payload, day, codes, include_boards):
    rows = payload.get("data") if isinstance(payload, dict) and payload.get("rc") == 0 else None
    if not isinstance(rows, dict) or not isinstance(rows.get("diff"), list):
        raise FeedError("东方财富未返回有效的板块数据")
    boards, stocks, labels = {}, {}, {}
    now = datetime.now(_CST)
    for item in rows["diff"]:
        if not isinstance(item, dict):
            continue
        code, name = _label(item.get("f12")), _label(item.get("f14"))
        if not name or (code not in codes and (not include_boards or code not in _BOARDS)):
            continue
        stamp = _field(item.get("f124"), 10**10)
        if not stamp or stamp <= 0 or not stamp.is_integer():
            continue
        tick = datetime.fromtimestamp(stamp, _CST)
        if tick.date().isoformat() != day or tick > now or (tick.hour, tick.minute) < (9, 30):
            continue
        if code in codes:
            sector = _label(item.get("f100"))
            raw = item.get("f103")
            themes = [_label(s) for s in raw.split(",")] if isinstance(raw, str) else []
            themes = list(dict.fromkeys(t for t in themes if t))[:48]
            if sector or themes:
                labels[code] = dict(sector=sector, themes=themes)
        net = _field(item.get("f62"), 1e16)
        if net is None:
            continue
        flow = dict(
            name=name,
            code=code,
            time=tick.strftime("%Y-%m-%d %H:%M:%S"),
            net=net,
            ratio=_field(item.get("f184"), 100),
        )
        target = stocks if code in codes else boards
        if code not in target or flow["time"] > target[code]["time"]:
            target[code] = flow
    if not (boards or stocks or labels):
        raise FeedError(f"东方财富缺少 {day} 的有效资金与分类数据，可能延时或停更")
    return dict(
        day=day,
        source="东方财富（延时）",
        expected=len(_BOARDS),
        requested=len(codes),
        rows=sorted(boards.values(), key=lambda item: (-item["net"], item["code"])),
        stockFlows=stocks,
        classifications=labels,
    )


class _RateLimited(FeedError):
    """A permission or quota error ends the whole job immediately."""


def _validated(day, codes):
    try:
        session = date.fromisoformat(day)
        if session.isoformat() != day or not is_session(session) or session > datetime.now(_CST).date():
            raise ValueError()
    except (TypeError, ValueError) as exc:
        raise FeedError("请先载入有交易日期的沪深行情") from exc
    return list(dict.fromkeys(c for c in codes if isinstance(c, str) and _STOCK.fullmatch(c)))


def _query(day, requested, include_boards):
    symbols = ["90." + code for code in _BOARDS] if include_boards else []
    symbols.extend(("1." if code.startswith("6") else "0.") + code for code in requested)
    request = Request(
        _URL + ",".join(symbols),
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) StockRadar/1.4",
            "Referer": "https://data.eastmoney.com/",
        },
    )
    try:
        with urlopen(request, timeout=5) as response:
            raw = response.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise FeedError("东方财富响应过大，已忽略")
        return _parse_market(json.loads(raw), day, set(requested), include_boards)
    except HTTPError as exc:
        if exc.code in (403, 429):
            raise _RateLimited(f"东方财富限制访问（HTTP {exc.code}），已停止查询") from exc
        raise FeedError(f"东方财富接口暂不可用（HTTP {exc.code}）") from exc
    except (OSError, HTTPException) as exc:
        raise FeedError("东方财富资金与分类接口暂不可用，请稍后重试") from exc
    except (ValueError, RecursionError) as exc:
        raise FeedError("东方财富返回的数据格式异常") from exc


def fetch_flows(day, codes=()):
    """One optional, user-initiated HTTPS request. Raises FeedError on unavailable data."""
    return _query(day, _validated(day, codes)[:80], True)


def fetch_all(day, codes, cancel, progress):
    """Query the entire chosen snapshot once, in disjoint cancellable batches."""
    targets = _validated(day, codes)
    if not targets:
        raise FeedError("没有可查询的沪深股票")
    result = dict(
        day=day,
        all=True,
        target=len(targets),
        requested=0,
        expected=len(_BOARDS),
        source="东方财富（延时）",
        rows=[],
        stockFlows={},
        classifications={},
        failedBatches=0,
        stoppedEarly=False,
        stopReason="",
    )
    failures = 0
    last_error = ""
    for start in range(0, len(targets), 80):
        if cancel.is_set() or (start and cancel.wait(0.6)):
            raise InterruptedError("已停止查询资金与分类")
        batch = targets[start : start + 80]
        result["requested"] += len(batch)
        try:
            snapshot = _query(day, batch, start == 0)
            if not start:
                result["rows"] = snapshot["rows"]
            if not (snapshot["stockFlows"] or snapshot["classifications"]):
                raise FeedError("东方财富未返回该批个股资金与分类")
            result["stockFlows"].update(snapshot["stockFlows"])
            result["classifications"].update(snapshot["classifications"])
            failures = 0
        except FeedError as exc:
            failures += 1
            last_error = str(exc)
            result["failedBatches"] += 1
            if isinstance(exc, _RateLimited) or failures >= 3:
                result["stoppedEarly"] = result["requested"] < len(targets)
                result["stopReason"] = (
                    last_error if isinstance(exc, _RateLimited) else "连续 3 批失败，已停止查询"
                )
        if cancel.is_set():
            raise InterruptedError("已停止查询资金与分类")
        progress(
            f"已查询 {result['requested']} / {len(targets)} 只　"
            f"资金 {len(result['stockFlows'])} 只　分类 {len(result['classifications'])} 只　"
            f"失败 {result['failedBatches']} 批"
        )
        if result["stopReason"]:
            break
    if not (result["rows"] or result["stockFlows"] or result["classifications"]):
        raise FeedError(f"{last_error}，未取得有效数据（失败 {result['failedBatches']} 批）")
    return result
