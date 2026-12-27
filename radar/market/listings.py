"""Public exchange directories. Never treat a company registration as a quoted security."""

import io
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from http.client import HTTPException, IncompleteRead
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from radar.base import sessions as trading
from radar.base import symbols, timing

SSE = "https://query.sse.com.cn/sseQuery/commonQuery.do?"
SZSE = "https://www.szse.cn/api/report/ShowReport"
SQL = "COMMON_SSE_CP_GPJCTPZ_GPLB_GP_L"
ROWS = 2000
MAX = 6000
BUDGET = 4 * 1024 * 1024
SHEET = "xl/worksheets/sheet1.xml"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
FIELDS = ("板块", "公司全称", "A股代码", "A股简称", "A股上市日期", "省份", "所属行业")
SOURCE = "上交所与深交所上市名录"


class Unavailable(ValueError):
    pass


class _Transient(Unavailable):
    pass


class _Direct(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _check(token):
    if token.is_set():
        raise InterruptedError


def _read(url):
    ref = (
        "https://www.sse.com.cn/assortment/stock/list/share/"
        if url.startswith(SSE)
        else "https://www.szse.cn/market/product/stock/list/index.html"
    )
    request = Request(
        url, headers={"Referer": ref, "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) StockRadar/5.0"}
    )
    try:
        with build_opener(_Direct).open(request, timeout=12) as response:
            if response.status != 200 or response.geturl() != url:
                raise Unavailable
            data = response.read(BUDGET + 1)
            if not data or len(data) > BUDGET:
                raise Unavailable
            return data
    except HTTPError as error:
        error.close()
        if error.code in (408, 502, 503, 504) and not (error.headers or {}).get("Retry-After"):
            raise _Transient from None
        raise Unavailable from None
    except (OSError, HTTPException) as error:
        reason = getattr(error, "reason", error)
        if isinstance(
            reason, (TimeoutError, ConnectionResetError, ConnectionAbortedError, IncompleteRead)
        ):
            raise _Transient from None
        raise Unavailable from None


def _document(url, token):
    """Retry only this resource, never earlier verified pages or a rejected response."""
    _check(token)
    try:
        return _read(url)
    except _Transient:
        if token.wait(1.2):
            raise InterruptedError from None
    _check(token)
    return _read(url)


def _label(value, n, *, required=True):
    if not isinstance(value, str) or not value.isprintable() or len(value) > n:
        raise Unavailable
    s = " ".join(value.split())
    if s in ("", "-", "--"):
        if required:
            raise Unavailable
        return ""
    return s


def _add(result, day, code, name, full, listed, province, industry):
    if not symbols.mainland_share(code) or code in result:
        raise Unavailable
    if not ("1989-01-01" <= listed <= day and date.fromisoformat(listed).isoformat() == listed):
        raise Unavailable
    result[code] = dict(
        name=_label(name, 32),
        full=_label(full, 140),
        listed=listed,
        province=_label(province, 40, required=False),
        industry=_label(industry, 80, required=False),
    )


def _positive(n):
    if type(n) is not int or not 0 < n <= MAX:
        raise Unavailable
    return n


def _shanghai(day, token):
    result = {}
    total = None
    seen = set()
    for i in range(1, MAX // ROWS + 1):
        _check(token)
        params = {
            "STOCK_TYPE": "1,8",
            "sqlId": SQL,
            "type": "inParams",
            "isPagination": "true",
            "pageHelp.cacheSize": 1,
            "pageHelp.pageSize": ROWS,
            "pageHelp.pageNo": i,
            "pageHelp.beginPage": i,
            "pageHelp.endPage": i,
            "REG_PROVINCE": "",
            "CSRC_CODE": "",
            "STOCK_CODE": "",
        }
        page = json.loads(_document(SSE + urlencode(params), token))
        _check(token)
        meta, rows = page["pageHelp"], page["result"]
        if total is None:
            total = _positive(meta["total"])
        if (
            page["sqlId"] != SQL
            or page.get("actionErrors")
            or page.get("fieldErrors")
            or meta["pageNo"] != i
            or meta["pageSize"] != ROWS
            or meta["total"] != total
            or meta["pageCount"] != math.ceil(total / ROWS)
            or not isinstance(rows, list)
            or len(rows) != min(ROWS, total - len(seen))
        ):
            raise Unavailable
        for row in rows:
            c = row["A_STOCK_CODE"]
            if (
                row["NUM"] != str(len(seen) + 1)
                or c in seen
                or c != row["COMPANY_CODE"]
                or row["STOCK_TYPE"] != ("1" if c.startswith("60") else "8")
                or not c.startswith(("60", "68"))
            ):
                raise Unavailable
            seen.add(c)
            # The public company list includes historical companies and 689 CDRs.
            if row["DELIST_DATE"] != "-":
                if not re.fullmatch(r"[0-9]{8}", row["DELIST_DATE"]):
                    raise Unavailable
                continue
            if c.startswith("689"):
                continue
            listed = datetime.strptime(row["LIST_DATE"], "%Y%m%d").date().isoformat()
            _add(
                result,
                day,
                c,
                row["SEC_NAME_CN"],
                row["FULL_NAME"],
                listed,
                row["AREA_NAME_DESC"],
                row["CSRC_CODE_DESC"],
            )
        if len(seen) == total:
            return result
    raise Unavailable


def _cells(row, i):
    # Only read literal inline strings. A worksheet may declare dimension A1 despite thousands of rows.
    if row.get("r") != str(i) or not len(row) or len(row) > 48:
        raise Unavailable
    record = {}
    for cell in row:
        ref = cell.get("r", "")
        if (
            cell.tag != NS + "c"
            or not re.fullmatch(r"[A-Z]{1,2}" + str(i), ref)
            or cell.get("t") != "inlineStr"
        ):
            raise Unavailable
        key = ref.rstrip("0123456789")
        if key in record or cell.find(NS + "f") is not None:
            raise Unavailable
        record[key] = cell.findtext(NS + "is/" + NS + "t", default="")
    return record


def _sheet(data, day, n, token):
    result = {}
    with ZipFile(io.BytesIO(data)) as z:
        files = z.infolist()
        if len(files) > 64 or sum(f.filename == SHEET for f in files) != 1:
            raise Unavailable
        info = z.getinfo(SHEET)
        if info.file_size > 10 * 1024**2 or info.flag_bits & 1 or info.compress_type not in (0, 8):
            raise Unavailable
        with z.open(info) as sheet:
            rows = ElementTree.iterparse(sheet, events=("end",), forbid_dtd=True)
            keys = []
            for _, row in rows:
                if row.tag != NS + "row":
                    continue
                if not keys:
                    labels = {re.sub(r"\s+", "", value): k for k, value in _cells(row, 1).items()}
                    keys = [labels[k] for k in FIELDS]
                else:
                    if len(result) >= n:
                        raise Unavailable
                    if len(result) % 100 == 0:
                        _check(token)
                    values = _cells(row, len(result) + 2)
                    board, full, c, name, listed, province, industry = (values[k] for k in keys)
                    if not c.startswith(("00", "30")) or board != (
                        "主板" if c.startswith("00") else "创业板"
                    ):
                        raise Unavailable
                    _add(result, day, c, name, full, listed, province, industry)
                row.clear()
    if len(result) != n:
        raise Unavailable
    return result


def _shenzhen(day, token, *, for_close=False):
    _check(token)
    table = json.loads(
        _document(SZSE + "/data?SHOWTYPE=JSON&CATALOGID=1110&TABKEY=tab1&PAGENO=1", token)
    )
    main = table[0]
    meta = main["metadata"]
    stamp = date.fromisoformat(meta["subname"].strip())
    current = date.fromisoformat(day)
    if (
        meta["catalogid"] != "1110"
        or meta["tabkey"] != "tab1"
        or meta["name"] != "A股列表"
        or stamp > current
        or stamp
        < (
            current
            if trading.is_session(current) and not for_close
            else trading.previous_session(current)
        )
    ):
        raise Unavailable
    n = _positive(meta["recordcount"])
    sample = main["data"]
    if not isinstance(sample, list) or len(sample) != min(_positive(meta["pagesize"]), n):
        raise Unavailable
    _check(token)
    data = _document(SZSE + "?SHOWTYPE=xlsx&CATALOGID=1110&TABKEY=tab1&PAGENO=1", token)
    _check(token)
    result = _sheet(data, day, n, token)
    if any(r["agdm"] not in result or result[r["agdm"]]["listed"] != r["agssrq"] for r in sample):
        raise Unavailable
    return stamp.isoformat(), result


def public(day, token, *, for_close=False):
    """Keep the date of the published SZSE sheet. Only a previous close may use an older one."""
    _check(token)
    try:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="sr-listed") as pool:
            sh_job = pool.submit(_shanghai, day, token)
            sz_job = pool.submit(_shenzhen, day, token, for_close=for_close)
            sh = sh_job.result()
            published, sz = sz_job.result()
        _check(token)
        t = timing.now()
        if day != str(t.date()) or (for_close and timing.phase(t) != timing.PREVIOUS):
            raise Unavailable
        if published < day and timing.phase(t) != timing.PREVIOUS:
            raise Unavailable
        if len(sh) < 2000 or len(sz) < 2500:
            raise Unavailable
        profiles = {**sh, **sz}
        if for_close:
            cutoff = str(trading.previous_session(t.date()))
            profiles = {c: p for c, p in profiles.items() if p["listed"] <= cutoff}
        return dict(
            names={c: p["name"] for c, p in profiles.items()},
            day=str(trading.previous_session(t.date())) if for_close else published,
            complete=True,
            source=SOURCE,
            szseDay=published,
            warning="仅供上次收盘参考，盘中会重新核对当天清单" if for_close else "",
            profiles=profiles,
            observed=t.isoformat(" ", timespec="seconds"),
        )
    except InterruptedError:
        raise
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        ArithmeticError,
        RecursionError,
        BadZipFile,
        ParseError,
        DefusedXmlException,
        ZlibError,
        RuntimeError,
        EOFError,
        OSError,
    ):
        _check(token)
        raise Unavailable("交易所名录未通过核对") from None
