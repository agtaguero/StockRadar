"""Cross-check both official directories, fallback coverage, and pre-quote search."""

import io
import json
import ssl
import unittest
from threading import Event
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from zipfile import ZIP_DEFLATED, ZipFile

from radar.app import library_actions, workspace_jobs
from radar.base import quote_fields, symbols
from radar.market import breadth as mood
from radar.market import capital_flows as funds28
from radar.market import daily_csv, listings
from radar.market import quotes as feeds
from radar.market import sector_rotation as sectors
from radar.market import snapshots as market50
from radar.market import statements as statements28
from radar.strategy import session_factors as factors15
from tests.unit import test_daily50 as example
from tests.unit.test_daily50 import DATE, P, S, quote, snapshot

GROWTH = "302132"
CDR = "689009"
GROWTH_ROW = ("创业板", "示例股份有限公司", GROWTH, "示  例", "2010-08-27", "陕西", "C 制造业")


def xlsx(*rows, formula=False):
    xml = ['<worksheet xmlns="' + listings.NS[1:-1] + '"><dimension ref="A1"/><sheetData>']
    for i, row in enumerate((listings.FIELDS, *rows), 1):
        xml.append(f'<row r="{i}">')
        for j, value in enumerate(row):
            content = "<f>1+1</f>" if formula and i > 1 and not j else ""
            xml.append(f'<c r="{chr(65 + j)}{i}" t="inlineStr">{content}<is><t>{value}</t></is></c>')
        xml.append("</row>")
    xml.append("</sheetData></worksheet>")
    f = io.BytesIO()
    with ZipFile(f, "w", ZIP_DEFLATED) as z:
        z.writestr(listings.SHEET, "".join(xml))
    return f.getvalue()


def sse(*codes):
    return json.dumps(
        dict(
            sqlId=listings.SQL,
            pageHelp=dict(total=len(codes), pageCount=1, pageNo=1, pageSize=listings.ROWS),
            result=[
                dict(
                    A_STOCK_CODE=c,
                    COMPANY_CODE=c,
                    NUM=str(i),
                    STOCK_TYPE="8" if c.startswith("68") else "1",
                    SEC_NAME_CN="公司",
                    FULL_NAME="示例股份有限公司",
                    LIST_DATE="20160101",
                    AREA_NAME_DESC="上海",
                    CSRC_CODE_DESC="制造业",
                    DELIST_DATE="20190101" if c == "600001" else "-",
                )
                for i, c in enumerate(codes, 1)
            ],
        )
    )


def szse(day=DATE, count=1, code=GROWTH):
    return json.dumps(
        [
            dict(
                metadata=dict(
                    catalogid="1110",
                    tabkey="tab1",
                    pagesize=1,
                    name="A股列表",
                    recordcount=count,
                    subname=day,
                ),
                data=[dict(agdm=code, agssrq=GROWTH_ROW[4])],
            )
        ]
    )


class Directory(unittest.TestCase):
    def test_single_symbol_definition(self):
        for exp in (
            daily_csv.STOCK,
            library_actions.STOCK,
            statements28.STOCK,
            funds28.STOCK,
            sectors._STOCK,
            factors15._STOCK,
            mood._STOCK,
        ):
            self.assertIs(exp, symbols.STOCK)
            for c in ("000001", "001001", "300999", "301000", GROWTH, S, "688010", CDR):
                self.assertTrue(exp.fullmatch(c))
            for c in ("302１２３", "123456", "920010", "510300", "00001", "3021321"):
                self.assertFalse(exp.fullmatch(c))
        self.assertFalse(symbols.mainland_share(CDR))
        self.assertEqual(market50.classify(GROWTH), "创业板")
        self.assertEqual(quote_fields.symbol(GROWTH), "sz" + GROWTH)

    def test_sse_history_cdr_and_broken_page(self):
        data = sse(S, "600001", "688001", CDR)
        with patch.object(listings, "_read", return_value=data):
            rows = listings._shanghai(DATE, Event())
            self.assertEqual(set(rows), {S, "688001"})
            self.assertEqual(rows[S]["listed"], "2016-01-01")
        for data in (
            sse(S, S),
            sse(P),
            sse(S).replace('"total": 1', '"total": 2'),
            sse(S).replace('"20160101"', '"20280101"'),
        ):
            with (
                patch.object(listings, "_read", return_value=data),
                self.assertRaises(listings.Unavailable),
            ):
                listings._shanghai(DATE, Event())

    def test_szse_sheet_ignores_declared_A1_dimension_checks_count_date_and_codes(self):
        sheet = xlsx(GROWTH_ROW)
        with patch.object(listings, "_read", side_effect=[szse(), sheet]):
            stamp, rows = listings._shenzhen(DATE, Event())
        self.assertEqual(stamp, DATE)
        self.assertEqual(rows[GROWTH]["full"], "示例股份有限公司")
        for info, book in (
            (szse("2026-12-11"), sheet),
            (szse("2026-12-15"), sheet),
            (szse(count=2), sheet),
            (szse(code=P), sheet),
            (szse(count=2), xlsx(GROWTH_ROW, GROWTH_ROW)),
            (szse(), xlsx(GROWTH_ROW, formula=True)),
            (szse(), xlsx(("主板", *GROWTH_ROW[1:]))),
        ):
            with (
                patch.object(listings, "_read", side_effect=[info, book]),
                self.assertRaises(listings.Unavailable),
            ):
                listings._shenzhen(DATE, Event())

    def test_szse_accepts_previous_session_only_for_price_browser_at_rest(self):
        sheet = xlsx(GROWTH_ROW)
        for day, close, allowed in (
            (DATE, True, True),
            ("2026-12-11", True, True),
            ("2026-12-11", False, False),
            ("2026-12-10", True, False),
            ("2026-12-15", True, False),
        ):
            with (
                self.subTest(day, close=close),
                patch.object(listings, "_read", side_effect=[szse(day), sheet]),
            ):
                if allowed:
                    stamp, rows = listings._shenzhen(DATE, Event(), for_close=close)
                    self.assertEqual(stamp, day)
                    self.assertEqual(list(rows), [GROWTH])
                else:
                    with self.assertRaises(listings.Unavailable):
                        listings._shenzhen(DATE, Event(), for_close=close)

    def test_public_at_rest_checks_clock_and_preserves_actual_sheets(self):
        before = example.D.replace(hour=9, minute=10)
        published = "2026-12-11"
        sh = {str(n): dict(name="沪样本", listed="2022-09-30") for n in range(600000, 602320)}
        sz = {f"{n:06d}": dict(name="深样本", listed=published) for n in range(1, 2901)}
        sh[S] = dict(name="当日上市", listed=DATE)
        with (
            patch.object(listings, "_shanghai", return_value=sh),
            patch.object(listings, "_shenzhen", return_value=(published, sz)),
            patch.object(listings.timing, "now", return_value=before) as now,
        ):
            result = listings.public(DATE, Event(), for_close=True)
            self.assertEqual(result["day"], published)
            self.assertEqual(result["szseDay"], published)
            self.assertNotIn(S, result["names"])
            self.assertEqual(len(result["names"]), len(sh) + len(sz) - 1)
            now.return_value = example.D
            with self.assertRaises(listings.Unavailable):
                listings.public(DATE, Event(), for_close=True)
            with self.assertRaises(listings.Unavailable):
                listings.public(DATE, Event())

    def test_partial_invalid_cancelled_and_previous_day(self):
        def bad(url):
            return sse(S) if url.startswith(listings.SSE) else b"<html>unavailable</html>"

        with patch.object(listings, "_read", bad), self.assertRaises(listings.Unavailable):
            listings.public(DATE, Event())
        token = Event()
        token.set()
        with patch.object(listings, "_read") as get, self.assertRaises(InterruptedError):
            listings.public(DATE, token)
        get.assert_not_called()
        with (
            patch.object(listings, "_shanghai", return_value={}),
            patch.object(listings, "_shenzhen", return_value=(DATE, {})),
            self.assertRaises(listings.Unavailable),
        ):
            listings.public(DATE, Event())


class PublicRetry(unittest.TestCase):
    def test_only_interrupted_page_retried(self):
        token = Event()
        urls = []

        def read(url):
            urls.append(url)
            if len(urls) == 1:
                return szse()
            if len(urls) == 2:
                raise listings._Transient()
            return xlsx(GROWTH_ROW)

        with (
            patch.object(listings, "_read", read),
            patch.object(token, "wait", return_value=False) as pause,
        ):
            stamp, result = listings._shenzhen(DATE, token)
        self.assertEqual(stamp, DATE)
        self.assertIn(GROWTH, result)
        self.assertEqual(len(urls), 3)
        self.assertNotEqual(urls[0], urls[1])
        self.assertEqual(urls[1], urls[2])
        pause.assert_called_once()

    def test_cancellation_no_retry_on_certificate_http_auth_throttling_or_protocol_error(self):
        url = listings.SZSE
        token = Event()
        for exc, calls in [
            (URLError(TimeoutError()), 2),
            (URLError(ConnectionResetError()), 2),
            (URLError(ssl.SSLCertVerificationError()), 1),
            (HTTPError(url, 502, "", {}, None), 2),
            (HTTPError(url, 302, "", {}, None), 1),
            (HTTPError(url, 403, "", {}, None), 1),
            (HTTPError(url, 429, "", {}, None), 1),
            (HTTPError(url, 503, "", {"Retry-After": "60"}, None), 1),
            (listings.Unavailable(), 1),
        ]:
            with (
                self.subTest(exc=exc),
                patch.object(listings, "build_opener") as opener,
                patch.object(token, "wait", return_value=False),
            ):
                opener.return_value.open.side_effect = exc
                with self.assertRaises(listings.Unavailable):
                    listings._document(url, token)
                self.assertEqual(opener.return_value.open.call_count, calls)
        with (
            patch.object(listings, "_read", side_effect=listings._Transient) as request,
            patch.object(token, "wait", return_value=True),
        ):
            with self.assertRaises(InterruptedError):
                listings._document(url, token)
            request.assert_called_once()


class EarlyDocument(unittest.TestCase):
    setUp = example.App.setUp
    launch = example.App.launch
    finish = example.App.finish

    def test_fallback_sina_preserves302_and_keeps_689_out(self):
        records = [dict(code=f"{i:06d}", name="样本") for i in range(1, 4000)]
        records.extend(dict(code=str(i), name="样本") for i in range(600000, 601111))
        records.extend(dict(code=c, name="样本") for c in [GROWTH, CDR])
        with (
            patch.object(listings, "public", side_effect=listings.Unavailable),
            patch.object(feeds, "iter_market", return_value=[records]),
        ):
            result = market50.discover({}, {}, Event(), lambda msg: None)
        self.assertEqual(result["source"], "新浪全 A 清单")
        self.assertTrue(result["complete"])
        self.assertIn(GROWTH, result["names"])
        self.assertNotIn(CDR, result["names"])
        with patch.object(listings, "public") as network:
            self.assertIs(market50.discover(result, {}, Event(), lambda msg: None), result)
            network.assert_not_called()

    def test_company_name_can_be_searched_while_prices_are_pending(self):
        profiles = listings._sheet(xlsx(GROWTH_ROW), DATE, 1, Event())
        directory = dict(
            names={GROWTH: "示例"}, day=DATE, profiles=profiles, source=listings.SOURCE, complete=True
        )

        def sweep(*args):
            got = self.d.request("market50", dict(term="示例股份有限"))
            self.assertEqual(got["total"], 1)
            self.assertEqual(got["badge"]["scope"]["listed"], 1)
            self.assertEqual(got["rows"][0]["quality"], "无报价")
            return snapshot(quote(GROWTH, name="示例"))

        self.d.request("updateMarket50", {})
        with (
            patch.object(market50, "discover", return_value=directory),
            patch.object(market50, "fetch", side_effect=sweep),
        ):
            self.finish(workspace_jobs.WIDE)
        got = self.d.request("profile50", dict(code=GROWTH))
        self.assertEqual(got["company"]["source"], "深交所")
        self.assertEqual(got["company"]["listed"], "2010-08-27")
        self.assertEqual(got["industry"], "C 制造业")
        self.assertEqual(got["quote"]["price"], 10.3)
        self.assertEqual(market50.stored(self.db, "directory"), directory)
        self.d.request("adopt50", dict(code=GROWTH))
        self.core.db.watch(GROWTH, "自选", "私有")
        self.core.db.position(GROWTH, 10, 100)
        for scope in ("watch", "held"):
            rows = self.d.request("market50", dict(term="SL", scope=scope))["rows"]
            self.assertEqual(rows[0]["code"], GROWTH)
