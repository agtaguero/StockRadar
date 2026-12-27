"""Manual, single-stock CNINFO lookup. No PDF parsing or returned URLs."""

import json
import re
from datetime import datetime
from http.client import HTTPException
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from radar.base.timing import CST, now

_BASE = "https://www.cninfo.com.cn/new/"
_MAX_BYTES = 2 * 1024 * 1024
_directory = {}
_expires = 0


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _load(path, params=None):
    request = Request(
        _BASE + path,
        urlencode(params).encode() if params else None,
        headers={"User-Agent": "StockRadar/2.9", "Referer": _BASE + "disclosure"},
    )
    try:
        with build_opener(_NoRedirect).open(request, timeout=12) as response:
            raw = response.read(_MAX_BYTES + 1)
            if response.status != 200 or len(raw) > _MAX_BYTES:
                raise ValueError
        return json.loads(raw.decode("utf-8-sig"))
    except HTTPError as exc:
        exc.close()
        raise RuntimeError(f"巨潮资讯返回 HTTP {exc.code}，已停止，请稍后再试或手动粘贴") from None
    except (OSError, HTTPException):
        raise RuntimeError("巨潮资讯连接失败，请检查网络或粘贴材料进行本地分析") from None
    except (ValueError, RecursionError):
        raise RuntimeError("巨潮资讯响应异常，请手动粘贴材料") from None


def _org(code):
    global _directory, _expires
    if monotonic() >= _expires or not _directory:
        rows = _load("data/szse_stock.json")["stockList"]
        _directory = {
            r["code"]: r["orgId"]
            for r in rows
            if r.get("category") == "A股" and re.fullmatch(r"[\da-zA-Z]{6,24}", r.get("orgId", ""))
        }
        _expires = monotonic() + 21600
    if code not in _directory:
        raise RuntimeError("巨潮资讯名录未匹配到该沪深 A 股代码，请核对或手动粘贴")
    return _directory[code]


def _parse(rows, code, org):
    if not isinstance(rows, list) or len(rows) > 10:
        raise ValueError
    result = {}
    for row in rows:
        if row.get("secCode") != code or row.get("orgId") != org:
            continue
        number = row.get("announcementId")
        title, stamp, name = (
            row.get("announcementTitle"),
            row.get("announcementTime"),
            row.get("secName"),
        )
        if not (
            isinstance(number, str)
            and re.fullmatch(r"[0-9]{6,24}", number)
            and isinstance(title, str)
            and 1 <= len(title.strip()) <= 300
            and isinstance(name, str)
            and 1 <= len(name.strip()) <= 32
            and type(stamp) is int
            and 631123200000 <= stamp < 4102444800000
            and not re.search(r"[\x00-\x1f\ud800-\udfff\u202a-\u202e]", title + name)
        ):
            continue
        day = datetime.fromtimestamp(stamp / 1000, CST).date()
        result[number] = dict(
            kind="公告",
            title=title.strip(),
            code=code,
            date=str(day),
            source=f"巨潮资讯 · {name.strip()} · 公告 {number}",
            body="",
        )
    if rows and not result:
        raise ValueError
    return sorted(result.values(), key=lambda r: r["date"], reverse=True)


def lookup(code, cancel):
    if not isinstance(code, str) or not re.fullmatch(r"(?:60|68|00|30)[0-9]{4}", code):
        raise ValueError("请输入沪深 A 股六位代码")
    if cancel.is_set():
        return {}
    try:
        org = _org(code)
        if cancel.is_set():
            return {}
        data = _load(
            "hisAnnouncement/query",
            dict(
                stock=f"{code},{org}",
                tabName="fulltext",
                pageNum=1,
                pageSize=10,
                column="sse" if code.startswith("6") else "szse",
                category="",
                searchkey="",
                seDate="",
                isHLtitle="true",
            ),
        )
        rows = data["announcements"]
        if rows is None and data.get("totalRecordNum") == 0:
            rows = []
        return dict(code=code, rows=_parse(rows, code, org), time=now().strftime("%Y-%m-%d %H:%M"))
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise RuntimeError("巨潮资讯返回格式或证券标识异常，未使用该结果") from None
