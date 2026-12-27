"""Explicit, read-only queries to public daily reports. No SQLite access in workers."""

import json
import re
from datetime import date
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from radar.base import quote_fields, timing
from radar.base import sessions as trading
from radar.market import quote_decoders
from radar.market import quotes as feeds
from radar.market import statements as statements28

BOARDS = ("BK0420", "BK0428", "BK0438", "BK0475", "BK0478", "BK0737")
NAMES = dict(
    stock="个股资金",
    amount="成交额",
    sector="板块",
    dragon="龙虎榜",
    margin="两融",
    etf="ETF 交易",
    shares="ETF 份额",
)
FIELDS = dict(
    stock=("main", "big", "super"),
    amount=("amount",),
    sector=("main",),
    dragon=("buy", "sell"),
    margin=("finance", "short"),
    etf=("main", "big", "super"),
    shares=("shares", "nav"),
)
FLOW = "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"
CENTER = "https://datacenter-web.eastmoney.com/api/data/v1/get"
SSE = "https://query.sse.com.cn/commonQuery.do"
NAV = "https://api.fund.eastmoney.com/f10/lsjz"


def previous(day):
    return str(trading.previous_session(date.fromisoformat(day)))


def closed():
    t = timing.now()
    return str(t.date()) if trading.is_session(t.date()) and t.hour >= 15 else previous(str(t.date()))


def _label(value, limit):
    if (
        not isinstance(value, str)
        or not value.strip()
        or not value.isprintable()
        or len(value) > limit
        or value.strip() in ("-", "--")
    ):
        raise ValueError("名称或原因无效")
    return value.strip()


def number(value, positive=False):
    if isinstance(value, bool) or not re.fullmatch(r"[-+]?[0-9]+(?:\.[0-9]+)?", str(value)):
        raise ValueError("请使用十进制数字，不含千位符或单位")
    n = float(value)
    if abs(n) > 1e16 or (positive and n < 0):
        raise ValueError("数值超出范围")
    return n


def record(kind, code, name, day, values, source, reason="", *, notice=None):
    d = feeds.iso_day(day)
    if d.year < 1990 or not trading.is_session(d):
        raise ValueError("非交易日")
    fields = FIELDS[kind]
    if len(values) != len(fields):
        raise ValueError("字段不完整")
    numbers = {k: number(v, k not in ("main", "big", "super")) for k, v in zip(fields, values)}
    if any(numbers.get(k) == 0 for k in ("amount", "nav", "shares")):
        raise ValueError("成交额、净值和份额须大于零")
    if kind == "shares" and numbers["nav"] > 1e5:
        raise ValueError("请检查净值单位")
    if notice:
        disclosed, exact = statements28.disclosure(notice)
        if disclosed < day or (exact or disclosed) > timing.now().isoformat(" "):
            raise ValueError("请检查披露时间与统计日期")
        numbers.update(notice=disclosed, noticeAt=exact)
    return dict(
        kind=kind,
        code=code,
        name=_label(name, 40),
        day=day,
        source=source,
        reason=_label(reason, 200) if kind == "dragon" else "",
        **numbers,
    )


def _read(url, **params):
    address = url + "?" + urlencode(params, safe=",")
    if url not in (SSE, NAV):
        return json.loads(feeds.get_text(address))
    ref = "https://www.sse.com.cn/" if url == SSE else "https://fundf10.eastmoney.com/"
    request = Request(
        address, headers={"Referer": ref, "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) StockRadar/2.8"}
    )
    try:
        with urlopen(request, timeout=6) as response:
            if not response.geturl().startswith("https://"):
                raise feeds.FeedError("响应未使用 HTTPS")
            raw = response.read(1048577)
        if len(raw) > 1048576:
            raise feeds.FeedError("响应过大")
        return json.loads(raw)
    except HTTPError as exc:
        raise feeds.FeedError(f"HTTP {exc.code}") from exc
    except (OSError, HTTPException) as exc:
        raise feeds.FeedError("网络连接或证书异常") from exc


def _series(kind, code):
    market = 90 if kind == "sector" else int(code[0] in "56")
    amount = kind == "amount"
    payload = _read(
        feeds.EAST_HISTORY.rstrip("?") if amount else FLOW,
        secid=f"{market}.{code}",
        lmt=128,
        klt=101,
        fields1="f1,f2,f3,f4,f5,f6,f7",
        fields2=",".join(f"f{i}" for i in range(51, 62 if amount else 64)),
        **({"end": "20500101", "fqt": 0} if amount else {}),
    )
    data = payload["data"]
    if payload["rc"] != 0 or data["market"] != market or data["code"] != code:
        raise ValueError("证券不符")
    rows = []
    for line in data["klines"]:
        f = line.split(",")
        values = [f[6]] if amount else [f[1]] if kind == "sector" else [f[1], f[4], f[5]]
        if amount and f[6] in ("0", "0.0", "-"):
            continue
        rows.append(record(kind, code, data["name"], f[0], values, "东方财富"))
    return rows


def amount_quote(q, code, day):
    """Only a fully dated closing quote can supplement the daily turnover history."""
    if (
        not q
        or q.get("code") != code
        or q.get("suspended")
        or not q.get("amount")
        or not timing.confirmed(q, timing.now(), today=False)
        or q["time"][:10] > day
    ):
        return None
    return record(
        "amount", code, q["name"], q["time"][:10], [q["amount"]], q.get("source") or "本地收盘报价"
    )


def _reports(kind, code, day):
    margin = kind == "margin"
    ticker, dt, name, fields, report = (
        ("SCODE", "DATE", "SECNAME", ["RZYE", "RQYE"], "RPTA_WEB_RZRQ_GGMX")
        if margin
        else (
            "SECURITY_CODE",
            "TRADE_DATE",
            "SECURITY_NAME_ABBR",
            ["BILLBOARD_BUY_AMT", "BILLBOARD_SELL_AMT"],
            "RPT_DAILYBILLBOARD_DETAILSNEW",
        )
    )
    data = _read(
        CENTER,
        reportName=report,
        columns="ALL",
        sortColumns=dt,
        sortTypes=-1,
        pageSize=128,
        filter=f"""({ticker}="{code}")({dt}<='{day}')""",
    )
    if data.get("success") is not True or not data.get("result"):
        raise feeds.FeedError("未返回公开记录")
    rows = []
    for item in data["result"]["data"]:
        if item[ticker] != code:
            raise ValueError("证券不符")
        rows.append(
            record(
                kind,
                code,
                item[name],
                item[dt][:10],
                [item[f] for f in fields],
                "东方财富数据中心",
                item.get("EXPLANATION", ""),
                notice=statements28.announcement(item),
            )
        )
    return rows


def _shares(code, day, token, post):
    if not code.startswith("5"):
        raise feeds.FeedError("深市 ETF 份额请用 CSV 导入")
    payload = _read(NAV, fundCode=code, pageIndex=1, pageSize=20, endDate=day)
    if payload["ErrCode"] != 0:
        raise ValueError("净值异常")
    nav = {row["FSRQ"]: row["DWJZ"] for row in payload["Data"]["LSJZList"]}
    rows = []
    for _ in range(5):
        if token.wait(0.65):
            return []
        post("progress", f"上交所 · {code} · 正在核对 {day} 的份额与净值")
        if day in nav:
            payload = _read(
                SSE,
                sqlId="COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L",
                isPagination="true",
                STAT_DATE=day,
                **{"pageHelp.pageSize": "1200", "pageHelp.cacheSize": "1"},
            )
            for r in payload["result"]:
                if r["SEC_CODE"] == code and r["STAT_DATE"] == day:
                    rows.append(
                        record(
                            "shares",
                            code,
                            r["SEC_NAME"],
                            day,
                            [round(number(r["TOT_VOL"], True) * 10000, 2), nav[day]],
                            "上交所 / 天天基金",
                        )
                    )
                    break
        day = previous(day)
    return rows


def fetch(kind, code, day, token, post):
    targets = list(dict.fromkeys([code, *BOARDS])) if kind == "sector" else [code]
    rows, issues = [], []
    for i, c in enumerate(targets):
        if token.is_set() or (i and token.wait(0.65)):
            return [], "已停止"
        post("progress", f"{NAMES[kind]} · {c} · {i + 1} / {len(targets)}")
        try:
            if kind in ("margin", "dragon"):
                data = _reports(kind, c, day)
            elif kind == "shares":
                data = _shares(c, day, token, post)
            else:
                try:
                    data = _series(kind, c)
                except feeds.FeedError as exc:
                    if kind != "amount" or "HTTP 503" not in str(exc) or token.is_set():
                        raise
                    post("progress", f"腾讯证券 · {c} · 正在检查最近收盘成交额")
                    symbol = quote_fields.symbol(c)
                    tick = amount_quote(feeds.quote_page([symbol], 0).get(symbol), c, day)
                    if not tick:
                        raise
                    issues.append(f"{c} · 东方财富 HTTP 503，仅取得腾讯收盘成交额")
                    data = [tick]
            accepted = [r for r in data if r["day"] <= day]
            if not accepted:
                raise feeds.FeedError("所选日期前没有可用收盘记录")
            if len({(r["day"], r["reason"]) for r in accepted}) != len(accepted):
                raise ValueError("重复记录")
            rows.extend(accepted)
        except (feeds.FeedError, *quote_decoders.PARSE_ERRORS) as exc:
            msg = str(exc) if isinstance(exc, feeds.FeedError) else "公开记录缺失或格式不符"
            issues.append(f"{c} · {msg}")
            if any(x in msg for x in ("HTTP 401", "HTTP 403", "HTTP 429")) or len(issues) >= 2:
                break
    return rows, " / ".join(issues)
