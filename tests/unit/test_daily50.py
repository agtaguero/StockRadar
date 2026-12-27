"""Dated close evidence, degraded feeds, public data boundaries, and workstation lifecycle."""

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import ANY, Mock, patch

from radar.app import core, workspace_jobs, workspace_results
from radar.app import market_desk as work50
from radar.base import sessions as trading
from radar.base import timing
from radar.market import capital_flows as funds28
from radar.market import close_series as observations50
from radar.market import demo, quote_decoders
from radar.market import fundamentals as finance28
from radar.market import inputs as research50
from radar.market import listings as listings50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.market.snapshots import INDEX, dump, stamp
from radar.portfolio import broker_statements as broker37
from radar.research import close_review as daily50
from radar.research import company_profile as dossier50
from radar.research import market_recap as recap50
from radar.research import selection as recommend50

DATE = "2026-12-14"
D = datetime.fromisoformat(DATE + " 15:05:00")
S = "600519"
P = "000001"


def quote(c=S, price=10.30, t=D, **extras):
    return dict(
        dict(
            code=c,
            name="示例股票",
            open=10,
            prev=10,
            price=price,
            high=max(10.36, price),
            low=min(9.90, price),
            volume=80_000_000,
            amount=800_000_000,
            time=stamp(t),
            source="腾讯证券",
            peHint=16.8,
            pbHint=1.6,
            turnoverPct=4.2,
        ),
        **extras,
    )


def snapshot(*qs):
    return dict(
        quotes={q["code"]: q for q in qs},
        listed=len(qs),
        date=DATE,
        source="新浪全 A 清单",
        observed=stamp(D),
        started=stamp(D - timedelta(minutes=1)),
        phase=timing.CLOSED,
        complete=False,
        warning="",
    )


def series(c=S, n=61):
    day = D.date()
    rows = []
    for i in range(n):
        val = 10.30 if not i else max(8, 10.05 - i * 0.05)
        rows.append(
            dict(
                date=str(day),
                close=round(val, 2),
                high=val + 0.2,
                low=val - 0.2,
                open=val,
                volume=90000000,
                source="腾讯证券",
                finalized=True,
            )
        )
        day = trading.previous_session(day)
    return rows[::-1]


def report(c=S, **overrides):
    return dict(
        dict(
            code=c,
            name="示例股票",
            kind="report",
            period="2026-09-30",
            source="东方财富",
            notice="2026-10-21",
            noticeAt=None,
            observed=DATE + " 11:22:33",
            roe=16.3,
            profitGrowth=20.1,
            revenueGrowth=7.5,
            debt=30.3,
            margin=50,
            cashflow=8e8,
        ),
        **overrides,
    )


def flow(c=S, **overrides):
    return dict(
        dict(
            code=c,
            name="示例股票",
            day=DATE,
            source="东方财富",
            reason="",
            kind="stock",
            main=6000000,
            big=-1000000,
            super=7000000,
        ),
        **overrides,
    )


class Screens(unittest.TestCase):
    def test_distinct_criteria_dates_and_grade(self):
        q = quote()
        tech = research50.chart_data(series(), DATE)
        result = recommend50.select({S: q}, {S: tech}, {S: dict(report=report())}, {S: flow()})
        for k in recommend50.METHODS:
            self.assertEqual(result[k]["total"], 1, k)
            p = result[k]["picks"][0]
            self.assertGreaterEqual(p["grade"], 55)
            self.assertTrue(p["risk"] and p["points"] and p["watch"])
            self.assertEqual(p["flowWan"], 600)
        for fields in (
            dict(roe=None),
            dict(profitGrowth=-1),
            dict(debt=80, cashflow=-3),
            dict(notice=None),
            dict(notice="2026-12-30"),
            dict(period="2026-03-31"),
        ):
            self.assertIsNone(recommend50.long(q, dict(report=report(**fields))))
        self.assertIsNone(recommend50.long(quote(peHint=-1), dict(report=report())))
        self.assertIsNone(recommend50.swing(q, dict(tech, seriesDay="2026-12-11")))
        self.assertIsNone(recommend50.short(quote(price=9.55)))

    def test_quotations_alone_never_stand_in_for_reports_or_histories(self):
        result = recommend50.select({S: quote()}, {}, {}, {})
        self.assertEqual(result["long"]["picks"], [])
        self.assertEqual(result["swing"]["picks"], [])
        self.assertIsNotNone(result["short"]["picks"][0])
        rows = series()
        self.assertIn("pct20", research50.chart_data(rows, DATE))
        self.assertNotIn("pct20", research50.chart_data(rows[:-5] + rows[-3:], DATE))
        self.assertNotIn("pct20", research50.chart_data(rows[:-1], DATE))
        rows[-1]["finalized"] = False
        self.assertFalse(research50.chart_data(rows, DATE))

    def test_universe_safety_rules_are_explicit(self):
        cfg = dict(tech=False, growth=False)
        data = {
            q["code"]: q
            for q in (
                quote(),
                quote(P),
                quote("600001", name="*ST示例"),
                quote("300750"),
                quote("688888"),
                quote("600002", amount=233),
                quote("600003"),
                quote("600004", price=11.0),
            )
        }
        eligible, reason = recommend50.universe(data, cfg, {P}, {"600003": "停牌"})
        self.assertEqual(list(eligible), [S])
        self.assertEqual(sum(reason.values()), 7)
        self.assertEqual(reason["已关闭的板块"], 2)

    def test_book_is_optional_checked_and_in_shares(self):
        tx = ["0"] * 49
        sn = ["0"] * 32
        tx[9:13] = ["10", "2", "9.89", "5"]
        tx[19:21] = ["10.02", "3"]
        sn[10:14] = ["200", "10", "500", "9.89"]
        sn[20:22] = ["300", "10.02"]
        self.assertEqual(quote_decoders.order_book(tx, False), quote_decoders.order_book(sn, True))
        self.assertEqual(quote_decoders.order_book(tx, False)["bids"][0]["qty"], 200)
        tx[19] = "9.7"
        self.assertIsNone(quote_decoders.order_book(tx, False))
        self.assertIsNone(quote_decoders.order_book(["1"], False))
        q = quote()
        tx[39] = "nan"
        tx[46] = "not a number"
        tx[45] = "11"
        tx[47] = "200"
        q.pop("peHint")
        q.pop("pbHint")
        quote_decoders.stock_fields(q, tx)
        self.assertEqual(q["capYi"], 11)
        self.assertFalse({"pbHint", "peHint", "limitUp"}.intersection(q))
        self.assertEqual(q["price"], 10.3)

    def test_announcement_and_company_identity(self):
        raw = dict(
            art_code="AN202612123456789123",
            codes=[{"stock_code": S}],
            title_ch="示例公告",
            notice_date="2026-12-12 00:00:00",
            display_time="2026-12-11 15:15:01:123",
        )
        data = dict(
            data=dict(
                list=[
                    raw,
                    dict(raw, codes=[dict(stock_code=P)], art_code="AN202612123456789124"),
                    dict(raw, display_time="2030-05-01 09:00:00", art_code="AN202612123456789125"),
                ]
            )
        )
        with (
            patch.object(timing, "now", return_value=D),
            patch.object(feeds, "get_text", return_value=dump(data)),
        ):
            news = dossier50.announcements(S)
        self.assertEqual(len(news["rows"]), 1)
        self.assertEqual(news["rows"][0]["date"], "2026-12-12")
        company = dict(
            SECURITY_CODE=S,
            SECUCODE=S + ".SH",
            ORG_NAME="示例",
            MAIN_BUSINESS="测试",
            LISTING_DATE="2005-08-01 00:00:00",
        )
        with patch.object(
            feeds, "get_text", return_value=dump(dict(success=True, result=dict(data=[company])))
        ):
            self.assertEqual(dossier50.company(S)["business"], "测试")
            with self.assertRaises(ValueError):
                dossier50.company(P)

    def test_empty_delayed_market_and_preopen_directory(self):
        row = {"code": S, "symbol": "sh" + S, "name": "示例股票", "open": 0}
        with patch.object(feeds, "market_page", return_value=[row]):
            self.assertEqual(next(feeds.iter_market(listing_only=True)), [dict(code=S, name="示例股票")])
        on = Event()
        old = dict(complete=True, day="2026-12-11", names={f"{i:06d}": "股票" for i in range(5200)})
        with (
            patch.object(listings50, "public", side_effect=listings50.Unavailable),
            patch.object(feeds, "iter_market", side_effect=feeds.FeedError("offline")),
        ):
            result = market50.discover(old, {}, on, lambda x: None)
            self.assertIn("沿用", result["warning"])
            self.assertEqual(result["day"], old["day"])
            partial = market50.discover({}, {S: quote()}, on, lambda x: None)
            self.assertFalse(partial["complete"])
        with patch.object(feeds, "fetch_quotes", return_value=[]), self.assertRaises(ValueError):
            market50.fetch(old, on, spacing=0)
        on.set()
        with self.assertRaises(InterruptedError):
            market50.fetch(old, on, spacing=0)


class StartupBackup(unittest.TestCase):
    def setup_bridge(self, mode="demo"):
        from radar.app.services import DesktopServices

        b = Mock()
        b.jobs = {workspace_jobs.CLOSE: Event()}
        b.core.mode = mode
        b.core.config = dict(dailyBackup=True)
        b.services = DesktopServices(b)
        b.services.start = Mock()
        return b

    def test_demo_waits_for_completion_or_error_then_backs_up_only_once(self):
        from radar.app.web_bridge import Bridge

        for result in ("done", "error"):
            with self.subTest(result=result), patch("radar.app.web_bridge.now", return_value=D):
                b = self.setup_bridge()
                token = b.jobs[workspace_jobs.CLOSE]
                b.services.daily(D)
                Bridge.receive(b, (workspace_jobs.CLOSE, token, "progress", "生成中"))
                b.services.start.assert_not_called()
                b.plus.receive.side_effect = lambda *args: b.jobs.pop(workspace_jobs.CLOSE)
                Bridge.receive(b, (workspace_jobs.CLOSE, token, result, None))
                b.services.start.assert_called_once_with("backupLocal", {"daily": True})
                b.services.daily(D)
                b.services.start.assert_called_once()

    def test_cancelled_job_retries_on_poll_and_live_never_waits_for_download(self):
        b = self.setup_bridge()
        b.services.daily(D)
        self.assertFalse(b.services.backup_day)
        b.jobs.pop(workspace_jobs.CLOSE).set()
        b.services.daily(D)
        b.services.start.assert_called_once()
        b = self.setup_bridge("live")
        b.services.daily(D)
        b.services.start.assert_called_once()
        b = self.setup_bridge()
        b.jobs.clear()
        b.core.config["dailyBackup"] = False
        b.services.daily(D)
        b.services.start.assert_not_called()


class App(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name)
        (p / "mode").write_text("live")
        self.core = core.Core(p)
        self.core.db.configure({"dailyBackup": False})
        # Switching modes replaces the database. Release the active handle before Windows cleanup.
        self.addCleanup(lambda: self.core.db.close())
        self.path = p / "live.sqlite3"
        self.db = self.core.db.connection
        self.packets = []
        self.pending = {}
        self.b = SimpleNamespace(
            core=self.core,
            jobs={},
            send=lambda **kw: self.packets.append(kw),
            hub=SimpleNamespace(run=self.launch),
            services=SimpleNamespace(record_error=self.fail),
        )
        self.now = D
        ctx = patch.object(timing, "now", side_effect=lambda: self.now)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.d = work50.Desk(self.b)
        self.d.attach()

    def launch(self, name, fn):
        self.assertNotIn(name, self.b.jobs)
        self.pending[name] = fn
        self.b.jobs[name] = Event()

    def finish(self, name):
        token = self.b.jobs[name]
        result = self.pending[name](token, lambda kind, arg: self.d.receive(name, kind, arg, token))
        self.d.receive(name, "done", result, token)

    def seed(self):
        self.core.db.watch(S, "自选", "私人备注")
        self.core.db.position(S, 10, 100)
        self.core.db.position(P, 9.9, 200)
        self.core.db.save_bars(S, series())
        self.core.db.save_quotes([quote(), quote(INDEX)])
        finance28._save(self.db, [report()])
        funds28._save(self.db, [flow()], False)

    def calculate(self, frame=None):
        return daily50.calculate(
            self.path, frame or {}, self.core.config, self.now, False, False, Event(), lambda _: None
        )

    def test_board_and_exchange_categories_use_only_matching_day(self):
        quotes = [quote(), quote(P, 9.80), quote("302132", 10), quote("688001", 10.4), quote(INDEX)]
        directory = dict(
            day=DATE,
            complete=True,
            source=listings50.SOURCE,
            profiles={
                S: dict(industry="金融业", listed="2000-01-01"),
                P: dict(industry="J 金融业", listed=DATE),
                "688001": dict(industry="制造业", listed="2026-12-15"),
                "302132": dict(industry="另外口径", listed="2020-12-01"),
            },
        )
        market50.save(self.db, "directory", directory)
        r, got, _ = self.calculate(snapshot(*quotes))
        seg = r["segments"]
        self.assertEqual(seg["matched"], 2)
        self.assertEqual(len(seg["boards"]), 4)
        self.assertEqual(seg["boards"][0]["name"], "科创板")
        self.assertEqual(
            seg["sectors"],
            [dict(name="J 金融业", n=2, up=1, down=1, flat=0, ratio=50.0, median=0.5, amountYi=16.0)],
        )
        self.assertFalse(recap50.segments(self.db, got, DATE, True)["matched"])
        for extra in (
            dict(day="2026-12-15"),
            dict(day="2026-12-11"),
            dict(complete=False),
            dict(source="其他"),
        ):
            market50.save(self.db, "directory", dict(directory, **extra))
            self.assertFalse(recap50.segments(self.db, got, DATE, False)["sectors"])

    def test_statement_and_edits_are_isolated_and_signed_at_close(self):
        records = [
            dict(side="deposit", amount="15000"),
            dict(code=S, side="buy", price="10.10", qty=100, fee="5"),
            dict(code=S, side="buy", price="10.20", qty=200),
            dict(code=P, side="sell", price="10.32", qty=200, fee="6.2"),
            dict(code=P, side="buy", price=10, qty=300, date="2026-12-11", name=DATE),
            dict(code=S, side="buy", price=10, qty=1000),
        ]
        self.db.execute("INSERT INTO batches37 VALUES(1,'import',?,6,'')", (stamp(D),))
        for i, row in enumerate(records):
            x = broker37.normalize(
                dict(dict(date=DATE, time="11:00:00", ref="个人流水号", strategy="私人策略"), **row), D
            )
            self.db.execute(
                "INSERT INTO fills37(batch,signature,body,active) VALUES (1,?,?,?)",
                (str(i), dump(x), int(i != 5)),
            )
        self.core.db.position(S, 7.77, 1200, stamp=DATE + " 11:31:00")
        self.core.db.position(S, 7.71, 1400, stamp=DATE + " 14:12:00")
        frame = snapshot(quote(), quote(P))
        daily, bars, _ = self.calculate(frame)
        p = daily["personal"]
        self.assertIsNone(p["dayPnl"])
        a = p["activity"]
        self.assertEqual(
            [a[k] for k in ("trades", "other", "unknown", "buy", "sell", "fees")],
            [3, 1, 1, 3050, 2064, 11.2],
        )
        self.assertEqual([o["diff"] for o in a["rows"]], [40, 4])
        self.assertEqual(a["edits"]["rows"], [dict(code=S, time="14:12:00", old=0, qty=1400, count=2)])
        self.assertNotIn("私人策略", dump(daily))
        self.assertNotIn("个人流水号", dump(daily))
        daily50.record(self.db, daily, bars)
        self.db.execute("UPDATE fills37 SET active=0")
        self.db.commit()
        again, _, _ = self.calculate(frame)
        self.assertEqual(again["personal"]["activity"]["trades"], 0)
        self.assertEqual(daily50.page(self.db)["report"]["personal"]["activity"], a)

    def test_unobserved_trades_and_ex_dividend_are_not_scored(self):
        row = dict(time="09:25:00", hasTime=True, side="buy", gross=100000, price=10, qty=100)
        for q, trade in (
            (None, row),
            (quote(exRight=True), row),
            (quote(), dict(row, hasTime=False)),
            (quote(), dict(row, time="15:05:00")),
            (quote(), dict(row, time="12:30:00")),
            (quote(), dict(row, price=18)),
        ):
            self.assertIsInstance(recap50._gap(q, trade), str)
        self.assertEqual(recap50._gap(quote(), row), 3000)
        self.assertEqual(recap50._gap(quote(), dict(row, side="sell")), -3000)

    def test_async_tracking_only_caches_current_library_version(self):
        with self.assertRaisesRegex(ValueError, "复盘"):
            self.d.request("track50", dict(n=5))
        self.seed()
        report, bars, _ = self.calculate()
        daily50.record(self.db, report, bars)
        self.assertIsNone(self.d.request("track50", dict(n=5))["ready"])
        token = self.b.jobs["track50"]
        self.d.request("track50", dict(n=1))
        self.assertTrue(token.is_set())
        self.finish("track50")
        result = self.packets[-1]["past50"]
        self.assertEqual(result["n"], 1)
        self.assertEqual(self.d.request("track50", dict(n=1))["ready"], result)
        self.assertNotIn("track50", self.b.jobs)
        self.d.request("track50", dict(n=5))
        self.d.request("stopWork50", dict(name="track50"))
        self.assertNotIn("track50", self.b.jobs)
        daily50.record(self.db, dict(report, method=report["method"] + 1), bars)
        self.assertIsNone(self.d.request("track50", dict(n=1))["ready"])
        self.d.detach()
        self.assertFalse(self.d.tracking)
        self.assertNotIn("track50", self.b.jobs)

    def test_daily_automatic_at_close_no_duplicate_and_after_reopen(self):
        self.seed()
        self.now = D - timedelta(seconds=1)
        self.d.poll(self.now)
        self.assertEqual(self.b.jobs, {})
        self.now = D
        self.d.poll(self.now)
        self.finish(workspace_jobs.CLOSE)
        self.d.poll(self.now + timedelta(minutes=10))
        self.assertEqual(self.b.jobs, {})
        data = self.d.request("review50", {})
        r = data["report"]
        self.assertEqual(r["day"], DATE)
        self.assertEqual(r["revision"], 1)
        self.assertEqual(r["market"]["n"], 1)
        self.assertEqual(r["personal"]["dayPnl"], 30)
        self.assertEqual(r["personal"]["missing"], [P])
        self.assertNotIn("私人备注", dump(data))
        self.assertEqual(r["coverage"]["reports"], 1)
        self.assertEqual(r["groups"]["long"]["picks"][0]["source"], "腾讯证券")
        self.assertEqual(self.d.badge()["close"]["counts"]["swing"], 1)
        self.d.detach()
        self.d = work50.Desk(self.b)
        self.d.attach()
        self.now = datetime.fromisoformat("2026-12-15 08:39:00")
        self.d.poll(self.now)
        self.assertEqual(self.b.jobs, {})
        self.assertEqual(self.d.badge()["close"]["day"], DATE)
        self.assertEqual(daily50.due(datetime.fromisoformat("2026-12-19 08:00:00")), "2026-12-18")

    def test_no_unconfirmed_close_no_made_up_pnl_and_no_future_statements(self):
        self.seed()
        self.db.execute("DELETE FROM quotes")
        self.db.commit()
        self.core.db.save_quotes(
            [quote(t=D - timedelta(minutes=6)), quote(P, t=D + timedelta(seconds=30))]
        )
        r, q, _ = self.calculate()
        self.assertEqual(r["market"]["n"], 0)
        self.assertEqual(q, {})
        self.assertIsNone(r["personal"]["dayPnl"])
        self.assertIsNone(r["personal"]["floating"])
        self.core.db.save_quotes([quote()])
        self.now = D + timedelta(days=1)
        finance28._save(self.db, [report(observed="2026-12-15 10:09:00", roe=999)])
        self.now = D
        r, _, _ = self.calculate()
        self.assertEqual(r["coverage"]["reports"], 0)
        self.assertIsNone(r["personal"]["moves"][0].get("cost"))
        self.assertEqual(r["groups"]["long"]["picks"], [])

    def test_current_position_changes_and_blacklist(self):
        self.seed()
        self.core.db.position(S, 9.95, 500, stamp=DATE + " 11:11:00")
        self.core.db.watch(S, "黑名单")
        r, q, _ = self.calculate()
        self.assertIsNone(r["personal"]["dayPnl"])
        self.assertEqual(r["personal"]["dayCount"], 0)
        self.assertEqual(r["coverage"]["excluded"], {"黑名单": 1})
        self.assertEqual(r["personal"]["watchN"], 0)
        self.assertIn(S, q)
        self.assertEqual(r["personal"]["holdings"][0]["qty"], 500)

    def test_records_are_append_only_and_references_are_subsequent_prices(self):
        self.seed()
        r, q, _ = self.calculate()
        first, _ = daily50.record(self.db, r, q)
        repeat, _ = daily50.record(self.db, dict(r, created=stamp(D + timedelta(seconds=15))), q)
        self.assertEqual(first["revision"], repeat["revision"])
        changed = self.calculate(snapshot(quote(P)))
        second, _ = daily50.record(self.db, *changed[:2])
        self.assertEqual(second["revision"], 2)
        self.assertEqual(daily50.record(self.db, r, q)[0]["revision"], 2)
        orig = daily50.page(self.db, dict(day=DATE, revision=1))["report"]
        self.assertEqual(orig["market"]["n"], 1)
        self.now = D + timedelta(days=1)
        r2, q2, _ = self.calculate(
            snapshot(
                quote(price=10.5, t=self.now, prev=10.30),
                quote(INDEX, price=10.1, t=self.now, prev=10.30),
            )
        )
        daily50.record(self.db, r2, q2)
        old = daily50.page(self.db, dict(day=DATE, revision=1))["report"]
        follow = old["groups"]["short"]["picks"][0]["follow"]
        self.assertAlmostEqual(follow["change"], 1.94, places=2)
        self.assertEqual(follow["day"], "2026-12-15")
        self.assertEqual(old["groups"]["short"]["picks"][0]["price"], 10.3)

    def test_back_of_market_corrections_outside_the_visible_leaders_are_detected(self):
        def batch(flip):
            return [
                quote(
                    str(600011 + i),
                    10.2 if i < 9 else 10.11 + int(i in (12, 14) and ((i == 12) ^ flip)) * 0.01,
                    amount=80_000_000,
                    volume=8_000_000,
                )
                for i in range(37)
            ]

        first = self.calculate(snapshot(*batch(False)))
        workspace_results.received_close(self.d, first)
        before = first[0]
        self.assertEqual(before["market"], daily50.breadth(snapshot(*batch(True))["quotes"]))
        same = self.calculate(snapshot(*reversed(batch(False))))
        self.assertIn("内容没有变化", workspace_results.received_close(self.d, same))
        revised = self.calculate(snapshot(*batch(True)))
        r = revised[0]
        codes = ["600023", "600025"]
        self.assertEqual(r["coverage"]["disputes"], codes)
        self.assertEqual(r["coverage"]["received"], 37)
        self.assertEqual(r["market"]["n"], 35)
        self.assertNotEqual(r["coverage"]["priceDigest"], before["coverage"]["priceDigest"])
        self.assertEqual(set(first[1]) - set(revised[1]), set(codes))
        self.assertIn("第 2 版", workspace_results.received_close(self.d, revised))
        self.assertEqual(observations50.disputed(self.db, DATE), codes)
        older = daily50.page(self.db, {"day": DATE, "revision": 1})["report"]
        self.assertEqual(older["disputesNow"], codes)
        self.assertEqual(older["market"]["n"], 37)
        self.assertFalse(older["coverage"]["disputes"])
        self.assertEqual(
            self.db.execute("SELECT price FROM observations50 WHERE code=?", (codes[0],)).fetchone()[0],
            10.12,
        )
        self.assertIn("内容没有变化", workspace_results.received_close(self.d, self.calculate(snapshot(*batch(True)))))
        self.assertEqual(self.calculate(snapshot(*batch(False)))[0]["market"]["n"], 35)

    def test_crossed_closes_never_enter_new_positions_picks_and_estimates(self):
        self.core.db.position(S, 9.95, 500, stamp=DATE + " 10:01:00")
        workspace_results.received_close(self.d, self.calculate(snapshot(quote(), quote(P))))
        for updates in (
            dict(prev=10.1),
            dict(exRight=True),
            dict(priceConflict=True),
            dict(price=10.28),
        ):
            with self.subTest(updates=updates):
                r, q, _ = self.calculate(snapshot(quote(**updates), quote(P)))
                self.assertEqual(r["coverage"]["disputes"], [S])
                self.assertEqual(r["coverage"]["received"], 2)
                self.assertEqual(r["market"]["n"], 1)
                self.assertEqual(r["personal"]["missingN"], 1)
                self.assertNotIn(S, q)
                self.assertNotIn(S, [p["code"] for g in r["groups"].values() for p in g["picks"]])
        self.assertFalse(observations50.disputed(self.db, DATE))

    def test_limited_recheck_invalidates_price_history_not_the_archived_report(self):
        workspace_results.received_close(self.d, self.calculate(snapshot(quote(), quote(P))))
        before = self.db.execute("SELECT * FROM closes50").fetchone()
        self.assertEqual(len(research50.history(self.db, S, DATE)), 1)
        self.d.tracking[(1, 1)] = {"stale": True}
        pending = self.b.jobs[workspace_jobs.TRACK] = Event()
        note = workspace_results.received_close(self.d, self.calculate(snapshot(quote(price=10.2))))
        self.assertIn("较早记录覆盖更多", note)
        self.assertTrue(pending.is_set())
        self.assertFalse(self.d.tracking)
        self.assertEqual(self.db.execute("SELECT * FROM closes50").fetchall(), [before])
        self.assertFalse(research50.history(self.db, S, DATE))
        self.assertEqual(observations50.disputed(self.db, DATE), [S])
        self.assertEqual(daily50.page(self.db)["report"]["disputesNow"], [S])
        d = dossier50.page(self.core, S, quote(price=10.2), {})
        self.assertEqual(d["quote"]["quality"], "报价冲突")
        self.assertIn("首次记录 10.30 元（腾讯证券）", dump(d["flags"]))
        self.assertNotIn("vwap", d["quote"])
        self.now = D.replace(hour=10) + timedelta(days=1)
        current = dossier50.page(self.core, S, quote(t=self.now), {})
        self.assertEqual(current["quote"]["quality"], timing.LIVE)
        self.assertIn("收盘记录冲突", dump(current["infoFlags"]))

    def test_changed_constituent_with_equal_breadth_and_transaction_rollback(self):
        first = [quote(str(600120 + i), 10, amount=80_000_000, volume=8_000_000) for i in range(22)]
        workspace_results.received_close(self.d, self.calculate(snapshot(*first)))
        alt = [*first[:-1], dict(first[-1], code="600299")]
        second = self.calculate(snapshot(*alt))
        self.assertEqual(second[0]["coverage"]["disputes"], [])
        self.assertIn("第 2 版", workspace_results.received_close(self.d, second))
        changed = self.calculate(snapshot(*first[:-1], dict(alt[-1], price=10.2)))
        with patch.object(observations50, "store", side_effect=RuntimeError("save failed")):
            with self.assertRaises(RuntimeError):
                workspace_results.received_close(self.d, changed)
        self.assertFalse(observations50.disputed(self.db, DATE))
        self.assertEqual(daily50.page(self.db)["report"]["revision"], 2)

    def test_explicit_network_and_cancellation_does_not_silently_restart(self):
        self.seed()
        self.d.request("schedule50", dict(network=True, enabled=True))
        self.d.poll(D)
        self.finish(workspace_jobs.CLOSE)
        self.d.poll(D)
        self.assertIn(workspace_jobs.WIDE, self.b.jobs)
        token = self.b.jobs[workspace_jobs.WIDE]
        self.d.request("stopWork50", dict(name=workspace_jobs.WIDE))
        self.assertTrue(token.is_set())
        self.d.receive(workspace_jobs.WIDE, "done", None, token)
        self.d.poll(D + timedelta(minutes=1))
        self.assertEqual(self.b.jobs, {})
        self.assertEqual(self.d.card["n"], 1)
        self.d.request("schedule50", dict(enabled=False, network=True))
        self.assertFalse(self.d.cfg["network"])

    def test_home_snapshot_keeps_prices_dated_without_pushing_every_row(self):
        f = snapshot(quote(S, 10.0), quote(P, 9.8), quote("600000", 10.1), quote(INDEX))
        overview = market50.overview(f)
        self.assertNotIn("quotes", overview)
        self.assertEqual((overview["count"], overview["up"], overview["down"]), (3, 1, 1))
        self.assertEqual(overview["indices"][0]["code"], INDEX)
        self.assertEqual(market50.headline(overview, D)["quality"], timing.CLOSED)
        self.assertEqual(
            market50.headline(overview, D + timedelta(hours=16))["quality"], timing.PREVIOUS
        )
        self.assertEqual(market50.headline(overview, D + timedelta(hours=20))["quality"], timing.STALE)
        self.assertNotIn("quality", overview)
        self.d.start_review(False)
        with self.assertRaises(ValueError):
            self.d.refresh_market(review=True)

    def test_cached_frame_paging_and_isolated_adoption(self):
        many = {
            f"{i:06d}": quote(f"{i:06d}", name="示例" + str(i), price=10 + i % 9 / 10)
            for i in range(1, 130)
        }
        many[S] = quote(name="贵州茅台", price=10.9)
        f = snapshot(*many.values())
        d = dict(names={c: v["name"] for c, v in many.items()})
        self.d.offer(d, f)
        self.finish(workspace_jobs.CACHE)
        self.assertFalse(self.core.q)
        self.assertEqual(self.d.request("market50", dict(by="pct"))["rows"][0]["code"], S)
        self.assertEqual(self.d.request("market50", dict(term="gzmt"))["total"], 1)
        self.assertEqual(len(self.d.request("market50", dict(page=55))["rows"]), 10)
        self.assertEqual(market50.stored(self.db, "closing")["quotes"][S]["price"], 10.9)
        self.d.request("adopt50", dict(code=S))
        self.assertEqual(list(self.core.q), [S])
        self.core.mutate("watch", dict(code=S, group="自选"))
        self.core.mutate("position", dict(code=S, cost=9.8, qty=200))
        self.assertEqual(
            self.db.execute("SELECT qty FROM positions WHERE code=?", (S,)).fetchone()[0], 200
        )
        for x in (dict(page=-1), dict(side="oops"), dict(term="a" * 50)):
            with self.assertRaises(ValueError):
                self.d.request("market50", x)

    def test_existing_personal_rows_can_be_removed_while_quote_is_missing(self):
        self.core.db.watch(P, "自选")
        self.core.db.position(P, 12.1, 300)
        self.assertNotIn(P, self.core.q)
        self.core.mutate("watch", dict(code=P, group=""))
        self.core.mutate("position", dict(code=P, cost=1, qty=0))
        self.assertFalse(self.db.execute("SELECT * FROM watch").fetchall())
        self.assertFalse(self.db.execute("SELECT * FROM positions").fetchall())
        with self.assertRaisesRegex(ValueError, "请先选择"):
            self.core.mutate("position", dict(code=P, cost=1, qty=0))
        with self.assertRaisesRegex(ValueError, "请先选择"):
            self.core.mutate("watch", dict(code=P, group="自选"))

    def test_live_view_only_fetches_visible_set_and_does_not_expand_core(self):
        self.now = at = datetime.fromisoformat(DATE + " 10:00:00")
        self.d.cfg["enabled"] = False
        self.d.request("watchQuotes50", dict(codes=[S], detail=True))
        self.d.poll(at)
        with patch.object(feeds, "fetch_quotes", return_value=[quote(t=at)]) as fetch:
            self.finish(workspace_jobs.VIEW)
        fetch.assert_called_once_with([S], book=S, cancel=ANY)
        self.assertEqual(self.d.quote(S)["time"], stamp(at))
        self.assertEqual(self.core.q, {})
        self.d.request("watchQuotes50", dict(codes=[]))
        self.d.poll(at + timedelta(seconds=31))
        self.assertFalse(self.b.jobs)

    def test_real_public_cloud_cache_excludes_manual_finance_and_flows(self):
        self.seed()
        before = research50.cloud_inputs(self.path, [S], D, Event())[S]
        self.assertEqual(before["flowWan"], 600)
        self.assertEqual(before["roe"], 16.3)
        self.assertEqual(before["revenueGrowth"], 7.5)
        self.assertEqual(before["operatingCashYi"], 8.0)
        self.assertEqual(before["reportPublished"], "2026-10-21")
        self.assertEqual(before["margin"], 50)
        self.assertEqual(before["seriesClose"], 10.30)
        self.assertIn("ma20", before)
        finance28._save(self.db, [report(roe=76, source="CSV · 私人")])
        funds28._save(self.db, [flow(source="个人", main=88)], True)
        current = research50.cloud_inputs(self.path, [S], D, Event())[S]
        self.assertNotIn("roe", current)
        self.assertNotIn("flowWan", current)

    def test_independent_sections_protect_older_data_on_failure_and_cancel(self):
        self.d.request("updateProfile50", dict(code=S))
        token = self.b.jobs[workspace_jobs.DETAIL]

        def push(key, item, error=""):
            self.d.receive(workspace_jobs.DETAIL, "section", (key, item, error), token)

        push("bars", series())
        push("quote", quote())
        push("finance", dict(rows=[report()], partial=[]))
        push("company", dict(code=S, full="本地缓存"))
        push("company", None, "超时")
        push("stock", [flow()])
        push("news", dict(code=S, rows=[dict(code=S, title="示例公告", date=DATE)]))
        res = self.d.request("profile50", dict(code=S))
        self.assertEqual(res["quote"]["code"], S)
        self.assertEqual(res["sections"]["company"], "超时")
        self.assertEqual(res["company"]["full"], "本地缓存")
        self.assertEqual(res["finance"]["metrics"]["roe"], 16.3)
        self.assertEqual(res["flows"]["stock"][0]["main"], 6000000)
        self.assertEqual(res["news"]["rows"][0]["date"], DATE)
        self.assertEqual(res["tech"]["seriesDay"], DATE)
        self.d.request("stopWork50", dict(name=workspace_jobs.DETAIL))
        push("company", dict(code=S, full="晚到资料"))
        self.assertNotIn("晚到资料", dump(self.d.request("profile50", dict(code=S))))

    def test_simulated_profile_and_schedule_do_not_issue_network(self):
        self.d.detach()
        self.core.switch("demo")
        self.d = work50.Desk(self.b)
        self.d.attach()
        self.finish(workspace_jobs.CLOSE)
        self.assertEqual(self.d.card["day"], demo.AS_OF[:10])
        self.assertTrue(all(n > 0 for n in self.d.card["counts"].values()))
        self.assertTrue(self.d.request("profile50", dict(code=S))["demo"])
        with self.assertRaises(ValueError):
            self.d.request("updateProfile50", dict(code=S))
        self.assertFalse(self.b.jobs)
