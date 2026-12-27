"""Offline contracts for the independent ETF and BSE browser."""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.base import timing
from radar.market import demo
from radar.market import etfs_and_bse as a
from radar.market import quotes as feeds
from radar.market.store import Store

CLOSE = "2026-03-27 15:30:02"


def quote(code="510300", stamp=CLOSE):
    return dict(
        code=code,
        name="样本",
        time=stamp,
        price=4.067,
        prev=4.061,
        open=4.060,
        high=4.075,
        low=4.025,
        volume=1400200,
        amount=5600800,
        source="腾讯证券",
    )


def packet(q, bars=None):
    c = q["code"]
    return dict(quotes={c: q}, bars=bars or [], count=1, focus=c)


class Assets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "assets.sqlite3"
        self.core = SimpleNamespace(db=Store(self.path), mode="live")
        self.addCleanup(lambda: self.core.db.close())
        a.setup(self.core.db)
        self.db = self.core.db.connection
        self.b = SimpleNamespace(core=self.core, jobs={}, hub=Mock(), send=Mock(), services=Mock())
        self.desk = a.Desk(self.b)
        self.ask = self.desk.request
        clock = patch("radar.base.timing.now", return_value=datetime(2026, 3, 28, 10))
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        provider_clock = patch("radar.market.quotes.now", return_value=self.clock())
        provider_clock.start()
        self.addCleanup(provider_clock.stop)
        opening = patch("radar.market.quotes.urlopen", side_effect=AssertionError("offline"))
        self.opening = opening.start()
        self.addCleanup(opening.stop)

    def tearDown(self):
        self.opening.assert_not_called()

    def view(self, **kwargs):
        return self.ask("assets25", kwargs)

    def test_symbols_old_codes_and_unlisted(self):
        for raw, target in (
            ("510300.SH", "sh510300"),
            ("sZ159915", "sz159915"),
            ("158001", "sz158001"),
            ("920000", "bj920000"),
            ("835185", "bj920185"),
            ("430047.BJ", "bj920047"),
            ("872808", "bj920808"),
            ("bj831111", "bj831111"),
        ):
            self.assertEqual(a.symbol(raw), target)
        for invalid in (
            "000001",
            "sh000300",
            "sh159915",
            "510300.SZ",
            "920001&x=1",
            "６００５１９",
            "600519",
            "999999",
            "sz920001",
            123123,
            None,
            True,
        ):
            with self.assertRaises(ValueError):
                a.symbol(invalid)
        unsaved = self.view(query="159997")["rows"][0]
        self.assertTrue(unsaved["unlisted"])
        with self.assertRaisesRegex(ValueError, "核验"):
            self.ask("assetAdd25", dict(code="159997"))
        a._save(self.db, packet(quote("159997")))
        self.ask("assetAdd25", dict(code="159997"))
        self.assertEqual(self.view(tab="watch")["focus"], "159997")

    def test_demo_price_precision_search_and_isolation(self):
        self.core.mode = "demo"
        view = self.view(query="创业板ETF")
        self.assertTrue(view["demo"])
        self.assertEqual(view["focus"], "159915")
        self.assertEqual(len(view["bars"]), 120)
        self.assertEqual(view["rows"][0]["quote"]["source"], "本地合成")
        self.assertEqual(view["rows"][0]["quote"]["time"], demo.AS_OF)
        self.assertEqual(view["rows"][0]["quote"]["price"], view["bars"][-1]["close"])
        for op in ("assetRefresh25", "assetCatalog25"):
            with self.assertRaisesRegex(ValueError, "示例"):
                self.ask(op, {})
        self.a_only_empty()
        self.assertFalse(self.b.hub.run.called)

    def a_only_empty(self):
        for table in ("watch", "bars", "quotes", "positions", "rules"):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

    def test_reopen_cache_alias_dedup_and_remove(self):
        for code in ("835185", "920185", "159915"):
            self.ask("assetAdd25", dict(code=code))
        a._save(self.db, packet(quote("920185")))
        self.core.db.close()
        self.core.db = Store(self.path)
        self.db = self.core.db.connection
        a.setup(self.db)
        self.assertEqual(self.view(tab="watch")["total"], 2)
        d = self.view(query="835185")
        self.assertEqual(d["focus"], "920185")
        self.assertEqual(d["rows"][0]["quote"]["quality"], timing.PREVIOUS)
        self.assertEqual(d["bars"][0]["date"], "2026-03-27")
        self.ask("assetRemove25", dict(code="835185"))
        self.assertEqual(self.view(tab="watch")["focus"], "159915")
        self.assertTrue(self.view(tab="bj")["bars"])
        self.a_only_empty()

    def test_weekend_holiday_and_future(self):
        for stamp in (
            "2026-03-27 14:59:59",
            "2026-03-28 09:45:00",
            "2026-03-30 15:01:01",
            "2026-03-26 15:00:00",
            "2026-02-17 15:03:10",
        ):
            self.assertFalse(a._usable(quote(stamp=stamp), self.clock()), stamp)
        self.clock.return_value = datetime(2026, 10, 7, 10)
        self.assertTrue(a._usable(quote(stamp="2026-09-30 15:34:59"), self.clock()))
        self.assertFalse(a._usable(quote(stamp="2026-10-06 15:34:59"), self.clock()))
        self.assertFalse(a._usable(dict(quote(stamp="2026-09-30 15:30:00"), volume=0), self.clock()))
        self.assertFalse(a._usable(dict(quote(stamp="2026-09-30 15:30:00"), amount=0), self.clock()))

    def test_intraday_does_not_turn_into_a_close(self):
        self.clock.return_value = datetime(2026, 3, 27, 14, 50)
        a._save(self.db, packet(quote(stamp="2026-03-27 14:49:59")))
        self.assertEqual(self.view()["rows"][0]["quote"]["quality"], timing.LIVE)
        self.assertFalse(self.view()["bars"])
        self.clock.return_value = datetime(2026, 3, 28, 10)
        self.assertIsNone(self.view()["rows"][0]["quote"])
        self.assertFalse(self.view()["bars"])

    def test_older_quote_never_replaces_newer_but_history_survives(self):
        a._save(self.db, packet(quote()))
        history = dict(
            date="2026-03-26", open=4.04, close=4.06, low=4.04, high=4.08, volume=100, source="新浪财经"
        )
        a._save(self.db, packet(dict(quote(stamp="2026-03-27 15:15:00"), price=4.05), [history]))
        self.assertEqual(self.view()["bars"][0], history)
        self.assertEqual(self.view()["bars"][-1]["close"], 4.067)
        self.assertEqual(self.view()["rows"][0]["quote"]["time"], CLOSE)
        self.clock.return_value = datetime(2026, 3, 30, 10)
        self.assertEqual(self.view()["rows"][0]["quote"]["quality"], timing.STALE)

    @patch("radar.market.quotes.get_text")
    def test_raw_quote_fallback_date_and_amount(self, get):
        fields = [""] * 38
        fields[1:7] = ["行情", "510300", "4.067", "4.04", "4.060", "18"]
        fields[30] = "20260327150102"
        fields[33:38] = ["4.075", "4.025", "4.067/18/7301.51", "18", "0.73"]
        tick = 'v_sh510300="' + "~".join(fields) + '";'
        sina = ["样本", "9.9", "9.8", "10", "11", "9", "", "", "18", "180.3"]
        sina += [""] * 20 + ["2026-03-27", "15:01:02"]
        raw = dict(
            day="2026-03-26", open="4.050", close="4.040", high="4.089", low="4.023", volume="2012"
        )
        get.side_effect = [
            tick,
            'var hq_str_bj920185="' + ",".join(sina) + '";',
            json.dumps({"data": {"sh510300": {"qfqday": []}}}),
            json.dumps([raw]),
        ]
        data = a._fetch(["510300", "920185"], "510300", Event(), Mock())
        self.assertEqual(data["quotes"]["510300"]["amount"], 7301.51)
        self.assertEqual(data["quotes"]["920185"]["source"], "新浪财经")
        self.assertEqual(get.call_args_list[1].args[0], "https://hq.sinajs.cn/list=bj920185")
        a._save(self.db, data)
        self.assertEqual(len(self.view()["bars"]), 2)
        self.assertEqual(self.view()["bars"][0]["volume"], 2012)
        self.assertEqual(self.view()["bars"][-1]["volume"], 1800)
        self.assertAlmostEqual(self.view()["rows"][0]["quote"]["pct"], 100 * (4.067 / 4.04 - 1))
        self.a_only_empty()

    @patch("radar.market.quotes.quote_page")
    def test_failure_cancel_and_late_result(self, page):
        page.return_value = {"sh510300": quote(stamp="2026-03-27 11:30:00")}
        with self.assertRaises(feeds.FeedError):
            a._fetch(["510300"], "510300", Event(), Mock())
        self.ask("assetRefresh25", dict(code="510300"))
        active = self.b.jobs[a.JOB] = Event()
        self.desk.receive(a.JOB, "done", packet(quote()), Event())
        self.assertIn(a.JOB, self.b.jobs)
        self.ask("assetStop25", {})
        self.desk.receive(a.JOB, "done", packet(quote()), active)
        self.assertFalse(self.b.jobs)
        self.assertIsNone(self.view()["rows"][0]["quote"])
        self.assertIn("停止", self.b.send.call_args.kwargs["assetNote25"])

    @patch("radar.market.quotes.market_page")
    def test_catalog_ignores_undated_quotes_and_wrong_exchange(self, page):
        page.return_value = [
            dict(symbol="sz159997", code="159997", name="样本ETF", ticktime="15:00:00", trade=13),
            dict(symbol="sh159996", code="159996", name="挂牌错误"),
            dict(symbol="bj920666", code="920666", name="错误市场"),
            dict(symbol="sh600519", code="600519", name="A股"),
        ]
        self.ask("assetCatalog25", dict(tab="etf"))
        name, work = self.b.hub.run.call_args.args
        token = self.b.jobs[name] = Event()
        data = work(token, Mock())
        self.assertEqual(data["catalog"], {"159997": "样本ETF"})
        self.desk.receive(name, "done", data, token)
        self.assertIsNone(self.view(query="样本ETF")["rows"][0]["quote"])
        self.assertIn("etf_hq_fund", page.call_args.args[0])
        page.return_value = []
        with self.assertRaises(feeds.FeedError):
            work(token, Mock())

    def test_pagination_and_input_limits(self):
        a._save(self.db, dict(catalog={f"159{i:03}": f"样本{i}" for i in range(65)}))
        self.assertEqual(self.view(page=1)["rows"][0]["code"], "159016")
        self.assertEqual(self.view(page=500)["page"], 2)
        self.assertEqual(self.view(query="样本")["total"], 65)
        for x in (dict(page=-1), dict(page=True), dict(tab="bogus"), dict(query="x" * 41)):
            with self.assertRaises(ValueError):
                self.view(**x)
        with self.assertRaises(ValueError):
            self.ask("assetRefresh25", dict(code="510300", codes=["159915"] * 31))
