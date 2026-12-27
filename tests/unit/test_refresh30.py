"""Offline integration of the manual updater, public adapters, SQLite and worker hub."""

import json
import sqlite3
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from queue import Queue
from threading import Event, get_ident
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch
from urllib.parse import unquote_plus

from radar.app import data_hub
from radar.app.core import Core
from radar.base import timing
from radar.market import (
    capital_flows,
    feed_policy,
    flow_reports,
    minute_archive,
    statements,
    watchlist_refresh,
)
from radar.market import quotes as feeds

CODE = "600519"
DAYS = [f"2026-03-{i}" for i in range(23, 28)]
DAY = DAYS[-1]
NOW = datetime(2026, 3, 28, 10)


def quote(code=CODE, **changes):
    return dict(
        dict(
            code=code,
            name="样例",
            time=DAY + " 15:00:02",
            price=10,
            prev=9,
            open=9,
            high=11,
            low=9,
            volume=400,
            amount=4000,
            source="腾讯证券",
        ),
        **changes,
    )


def bar(day, **changes):
    return dict(
        dict(date=day, open=9, high=11, low=9, close=10, volume=400, source="腾讯证券"), **changes
    )


def finance(kind, code=CODE):
    return statements._record(
        kind,
        code,
        "样例",
        DAY if kind == "value" else "2025-09-30",
        None if kind == "value" else "2025-10-24 18:06:00",
        "东方财富",
        timing.now().isoformat(" "),
        {k: 2 for k in statements.FIELDS[kind] if k != "industry"},
    )


def sample(code, kind, target, token):
    if kind == "quote":
        return [quote(code)]
    if kind == "bars":
        return [bar(day) for day in DAYS]
    if kind == "stock":
        return [
            flow_reports.record(kind, code, "样例", day, [30, 20, 10], "东方财富")
            for day in DAYS
            if day <= target
        ]
    return [finance(kind, code)]


class Refresh30(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name)
        (home / "mode").write_text("live")
        self.clock = Mock(return_value=NOW)
        for name in ("radar.base.timing.now", "radar.app.core.now", "radar.market.quotes.now"):
            self.replace(name, self.clock)
        self.network = self.replace(
            "radar.market.quotes.urlopen", Mock(side_effect=AssertionError("offline"))
        )
        self.replace("radar.market.watchlist_refresh.INTERVAL", 0)
        self.core = Core(home)
        self.addCleanup(lambda: self.core.db.close())
        self.db = self.core.db.connection
        self.bridge = SimpleNamespace(
            core=self.core,
            jobs={},
            hub=Mock(),
            send=Mock(),
            snapshot=self.core.state,
            services=SimpleNamespace(thread_map={}),
        )
        self.bridge.hub.run.side_effect = self.submit
        self.desk = watchlist_refresh.Desk(self.bridge)

    def replace(self, key, value):
        p = patch(key, value)
        self.addCleanup(p.stop)
        return p.start()

    def tearDown(self):
        self.network.assert_not_called()

    def submit(self, name, work):
        self.token = self.bridge.jobs[name] = Event()
        self.work = work

    def send(self, kind, arg):
        self.desk.receive(watchlist_refresh.JOB, kind, arg, self.token)

    def page(self, **args):
        return self.desk.request("quality30", args)

    def collect(self, fetch=sample, op="refresh30", **args):
        self.desk.request(op, args)
        with patch.object(watchlist_refresh, "_fetch", side_effect=fetch):
            self.work(self.token, self.send)
        self.send("done", None)
        return self.page()["run"]

    def test_offline_reads_empty_scope_and_busy_guards(self):
        self.assertIsNone(self.page()["run"])
        for scope in ("all", "positions", "watch", "local", None):
            with self.assertRaises(ValueError):
                self.desk.request("refresh30", dict(scope=scope))
        for key in (None, False, 1.0, -1, 2**53, 999):
            with self.assertRaises(ValueError):
                self.desk.request("retryRefresh30", dict(id=key))
        self.core.db.watch(CODE, "自选")
        for name in ("tick", "refresh30", "joint30", "history17", "financeFetch28", "fetchFunds28"):
            self.bridge.jobs[name] = Event()
            with self.assertRaises(ValueError):
                self.desk.request("refresh30", {})
            self.bridge.jobs.clear()
        self.core.switch("demo")
        self.assertTrue(self.page()["demo"])
        with self.assertRaises(ValueError):
            self.desk.request("refresh30", {})
        self.bridge.hub.run.assert_not_called()

    def test_summary_details_and_journal_only_load_the_requested_part(self):
        self.core.db.watch(CODE, "自选")
        with patch(
            "radar.market.watchlist_refresh._history", side_effect=AssertionError("unneeded history")
        ):
            summary = self.page(part="status")
            items = self.page(part="items")
        self.assertTrue({"rows", "runs", "run"}.isdisjoint(summary))
        self.assertEqual(items.pop("rows")[0]["code"], CODE)
        self.assertEqual(items, summary)
        self.assertEqual(summary["repairCount"], 5)
        complete = self.page()
        self.assertEqual(complete["repairPlan"], summary["repairPlan"])
        self.collect(op="repair63", confirm=True, plan=summary["repairPlan"])
        result = self.page()
        with patch(
            "radar.market.watchlist_quality.snapshot", side_effect=AssertionError("unneeded scan")
        ):
            log = self.page(part="log", id=result["run"]["id"])
        self.assertEqual(log["run"], result["run"])
        self.assertEqual(log["runs"], result["runs"])
        self.assertNotIn("rows", log)
        self.assertNotIn("repairPlan", log)
        with self.assertRaises(ValueError):
            self.page(part="unknown")

    def test_collapsed_large_watchlist_returns_only_statistics_and_the_same_plan(self):
        with self.db:
            self.db.executemany(
                "INSERT INTO watch VALUES (?, '自选', '')", ((f"600{i:03}",) for i in range(600))
            )
        full = self.page()
        compact = self.page(part="status")
        self.assertEqual(compact["total"], 600)
        self.assertEqual(compact["repairCount"], 3000)
        self.assertEqual(compact, {k: v for k, v in full.items() if k not in ("rows", "runs", "run")})
        encoded = json.dumps(compact, ensure_ascii=False, separators=(",", ":")).encode()
        self.assertLess(len(encoded), 1024)

    def test_repair_checks_scope_and_targets_only_the_shown_items(self):
        self.core.db.watch(CODE, "自选")
        view = self.page()
        self.assertEqual(view["repairCount"], 5)
        request = dict(scope="all", confirm=True, plan=view["repairPlan"])
        for changed in (dict(confirm=1), dict(plan=""), dict(scope="watch")):
            with self.assertRaises(ValueError):
                self.desk.request("repair63", request | changed)
        self.core.db.watch("000001", "自选")
        with self.assertRaisesRegex(ValueError, "项目已变化"):
            self.desk.request("repair63", request)
        self.bridge.hub.run.assert_not_called()
        self.assertIsNone(self.page()["run"])
        self.core.db.watch("000001", "黑名单")

        def partial(code, kind, target, token):
            return [] if kind == "stock" else sample(code, kind, target, token)

        first = self.collect(partial, op="repair63", **request)
        self.assertEqual(first["missing"], 1)
        view = self.page()
        self.assertEqual(view["repairCount"], 1)
        fetch = Mock(side_effect=sample)
        second = self.collect(fetch, op="repair63", **request)
        fetch.assert_called_once_with(CODE, "stock", DAY, self.token)
        self.assertEqual((len(second["items"]), second["ok"]), (1, 1))
        view = self.page()
        self.assertEqual(view["repairCount"], 0)
        with self.assertRaisesRegex(ValueError, "没有需要修复"):
            self.desk.request("repair63", dict(confirm=True, plan=view["repairPlan"]))
        self.core.switch("demo")
        with self.assertRaisesRegex(ValueError, "联网行情库"):
            self.desk.request("repair63", request)

    def test_intraday_repair_checks_the_actual_age_for_every_second_after_loading(self):
        start = datetime(2026, 12, 25, 10)
        self.clock.return_value = start
        codes = [f"60{i:04d}" for i in range(20)]
        for code in codes:
            self.core.db.watch(code, "自选")
        self.core.accept(
            [quote(k, time=str(start - timedelta(seconds=5 + 7 * i))) for i, k in enumerate(codes)],
            evaluate=False,
        )
        first = self.page(part="status")
        self.assertEqual(first["repairCount"], 83)
        request = dict(confirm=True, plan=first["repairPlan"])
        for wait in range(61):
            self.clock.return_value = start + timedelta(seconds=wait)
            state = self.desk.request("repair63", request)
            items = self.db.execute("SELECT code,kind FROM refresh30_items WHERE run=?", (state["id"],))
            expected = {(code, kind) for code in codes for kind in ("bars", "stock", "value", "report")}
            expected.update((k, "quote") for i, k in enumerate(codes) if 5 + 7 * i + wait > 120)
            self.assertEqual({tuple(x) for x in items}, expected)
            with self.assertRaisesRegex(ValueError, "等待"):
                self.desk.request("repair63", request)
            self.token.set()
            self.send("done", None)
        self.assertEqual(len(expected), 92)

    def test_repair_approval_is_scoped_bounded_and_cleared_before_switch(self):
        for code in (CODE, "000001", "000002"):
            self.core.db.watch(code, "自选")
        first = self.page()["repairPlan"]
        request = dict(confirm=True, plan=first)
        self.core.db.watch("000001", "")
        self.core.db.watch("000002", "黑名单")
        fetch = Mock(side_effect=sample)
        self.collect(fetch, op="repair63", **request)
        self.assertEqual([c.args[0] for c in fetch.call_args_list], [CODE] * 5)
        self.bridge.hub.run.reset_mock()
        for field in ("target", "reportTarget"):
            changed = self.page() | {field: "2027-03-31"}
            with (
                patch("radar.market.watchlist_quality.snapshot", return_value=changed),
                self.assertRaisesRegex(ValueError, "项目已变化"),
            ):
                self.desk.request("repair63", request)
        for i in range(12):
            self.core.db.watch(f"6001{i:02}", "自选")
            self.page(part="status")
        for i in range(12):
            self.core.db.watch(f"6001{i:02}", "")
        with self.assertRaisesRegex(ValueError, "项目已变化"):
            self.desk.request("repair63", request)
        request["plan"] = self.page()["repairPlan"]
        self.desk.detach()
        with self.assertRaisesRegex(ValueError, "项目已变化"):
            self.desk.request("repair63", request)
        current = self.page()["repairPlan"]
        self.assertNotEqual(current, request["plan"])
        self.core.switch("demo")
        self.core.switch("live")
        with self.assertRaisesRegex(ValueError, "项目已变化"):
            self.desk.request("repair63", dict(confirm=True, plan=current))
        self.bridge.hub.run.assert_not_called()

    def test_repair_excludes_suspensions_but_counts_partial_and_stale_separately(self):
        items = zip(("quote", "bars", "stock", "report"), ("stale", "suspended", "ok", "partial"))
        row = dict(code=CODE, items=[dict(kind=k, status=v) for k, v in items])
        view = dict(scope="watch", target=DAY, reportTarget="2025-09-30", rows=[row])
        tasks, key = watchlist_refresh._repair_plan(view)
        self.assertEqual(tasks, [(CODE, "quote"), (CODE, "report")])
        self.assertNotEqual(key, watchlist_refresh._repair_plan(view | dict(target="2026-03-30"))[1])

    def test_public_queries_real_parsers_owner_thread_and_archives(self):
        self.core.db.watch(CODE, "重点关注", "本地样例备注")
        self.core.db.position(CODE, 321.24, 875432)
        self.core.db.position("000001", 10, 500)
        self.core.db.watch("000001", "黑名单")
        self.core.db.watch("510300", "自选")
        self.core.db.watch("sh000001", "自选")
        self.core.save_bars(CODE, [bar(DAYS[0], close=9.5, amount=7600)])
        urls = []
        workers = set()

        def provider(url):
            urls.append(unquote_plus(url))
            workers.add(get_ident())
            if url.startswith(feeds._QUOTES[0]):
                f = [""] * 38
                f[1:7] = ["样例", CODE, "10", "9", "9", "4"]
                f[30] = "20260327150002"
                f[33:36] = ["11", "9", "10/400/4000"]
                return 'v_sh600519="' + "~".join(f) + '";'
            if "fqkline/get" in url:
                days = [[d, 9, 10, 11, 9, 4] for d in DAYS]
                return json.dumps({"data": {"sh600519": {"day": days}}})
            if "fflow/" in url:
                flows = [d + ",30,-4,-26,20,10" for d in DAYS]
                return json.dumps(dict(rc=0, data=dict(code=CODE, name="样例", market=1, klines=flows)))
            row = dict(SECURITY_CODE=CODE, SECURITY_NAME_ABBR="样例")
            if "VALUEANALYSIS" in url:
                result = [dict(row, TRADE_DATE=DAY, PE_TTM=12, PB_MRQ=2.1, BOARD_NAME="板块")]
            else:
                row.update(
                    REPORT_DATE="2025-09-30",
                    CURRENCY="CNY",
                    **{n: 1 for _, n in statements.FIELDS["report"].values()},
                )
                result = [
                    dict(row, NOTICE_DATE="2025-10-24 18:06:00", ROEJQ=12.0),
                    dict(row, NOTICE_DATE="2025-10-24 11:02:00"),
                    dict(row, NOTICE_DATE="2025-10-24"),
                    dict(row, SECURITY_CODE="000001"),
                ]
            return json.dumps(dict(success=True, result=dict(data=result)))

        queue = Queue()
        self.bridge.received = SimpleNamespace(emit=queue.put)
        self.bridge.hub = data_hub.Hub(self.bridge, [])
        with (
            patch.object(feeds, "get_text", side_effect=provider),
            patch.object(feeds, "providers", return_value=(0,)),
            patch.object(feed_policy, "_paused", {}),
            patch.object(feed_policy, "_health", {}),
        ):
            self.desk.request("refresh30", {})
            self.assertTrue(self.page()["busy"])
            while self.bridge.jobs:
                name, token, kind, data = queue.get(timeout=3)
                self.desk.receive(name, kind, data, token)
        self.assertEqual(len(workers), 1)
        self.assertNotIn(get_ident(), workers)
        self.assertEqual(len(urls), 5)
        for url in urls:
            self.assertTrue(url.startswith("https://"))
            self.assertIn(CODE, url)
            for forbidden in ("000001", "510300", "重点关注", "本地样例备注", "321.24", "875432"):
                self.assertNotIn(forbidden, url)
        page = self.page()
        self.assertEqual(page["counts"]["ok"], 5)
        self.assertEqual((page["total"], page["target"], page["run"]["ok"]), (1, DAY, 5))
        self.assertEqual(self.core.bars(CODE)[0]["amount"], 7600)
        self.assertEqual(self.core.bars(CODE)[-1]["source"], "腾讯证券")
        self.assertEqual(self.core.bars(CODE)[-1]["amount"], 4000)
        self.assertEqual(self.bridge.send.call_args.kwargs["state"]["quotes"][0]["price"], 10)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM history30").fetchone()[0], 8)
        versions = self.db.execute(
            "SELECT data,seen FROM history30 WHERE kind='report' ORDER BY version"
        ).fetchall()
        self.assertEqual(
            [json.loads(r[0])["noticeAt"] for r in versions],
            ["2025-10-24 11:02:00", "2025-10-24 18:06:00"],
        )
        self.assertTrue(all(r[1] == NOW.isoformat(" ") for r in versions))
        report = json.loads(
            self.db.execute("SELECT data FROM finance28 WHERE kind='report'").fetchone()[0]
        )
        self.assertEqual((report["noticeAt"], report["roe"]), ("2025-10-24 18:06:00", 12))
        self.assertTrue(all(x["date"] and x["source"] for x in page["run"]["items"]))

    def test_keep_cache_partial_failure_precise_retry_and_old_run(self):
        self.core.db.watch(CODE, "自选")
        self.assertEqual(self.collect()["ok"], 5)
        before = self.db.execute("SELECT * FROM funds28 ORDER BY day").fetchall()

        def partial(code, kind, target, token):
            if kind == "stock":
                raise feeds.FeedError("HTTP 429 with unsafe payload")
            if kind == "value":
                return []
            return sample(code, kind, target, token)

        run = self.collect(partial)
        self.assertEqual((run["ok"], run["failed"], run["missing"]), (3, 1, 1))
        self.assertNotIn("unsafe", str(run))
        self.assertEqual(before, self.db.execute("SELECT * FROM funds28 ORDER BY day").fetchall())
        self.core.db.watch("000001", "自选")
        retry = self.collect(op="retryRefresh30", id=run["id"])
        self.assertEqual([i["kind"] for i in retry["items"]], ["stock", "value"])
        self.assertEqual((retry["retry"], retry["ok"]), (run["id"], 2))
        self.assertEqual(self.page(id=run["id"])["run"], run)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM history30").fetchone()[0], 7)
        self.core.db.watch(CODE, "黑名单")
        with self.assertRaises(ValueError):
            self.desk.request("retryRefresh30", {"id": run["id"]})

    def test_stop_during_request_keeps_completed_item_and_skips_remainder(self):
        self.core.db.position(CODE, 10, 100)

        def stop(code, kind, target, token):
            if kind == "bars":
                self.desk.request("stopRefresh30", {})
            return sample(code, kind, target, token)

        run = self.collect(stop, scope="positions")
        self.assertEqual((run["state"], run["completed"], run["skipped"]), ("stopped", 1, 4))
        self.assertEqual(self.core.bars(CODE), [])
        self.core.switch("live")
        self.assertEqual(self.core.q[CODE]["price"], 10)
        self.assertEqual(self.page()["run"], run)
        retried = self.collect(op="retryRefresh30", id=run["id"])
        self.assertEqual((retried["scope"], retried["ok"]), ("positions", 4))

    def test_detach_stale_owner_and_unexpected_restart(self):
        self.core.db.watch(CODE, "自选")
        self.desk.request("refresh30", {})
        self.send("item", (CODE, "quote", [quote()], "", ""))
        self.token.set()
        self.desk.detach()
        self.bridge.jobs.clear()
        self.core.switch("demo")
        self.send("item", (CODE, "stock", sample(CODE, "stock", DAY, self.token), "", ""))
        self.assertIsNone(self.page()["run"])
        self.core.switch("live")
        self.assertEqual(self.page()["run"]["ok"], 1)
        self.desk.request("refresh30", {})
        self.core.switch("live")
        self.send("done", None)
        self.assertTrue(self.token.is_set())
        self.assertEqual(self.page()["run"]["skipped"], 5)
        self.assertEqual(self.page()["run"]["state"], "stopped")
        self.assertFalse(capital_flows.batch(self.core, [CODE]))

    def test_recheck_blacklist_before_request_and_commit(self):
        self.core.db.watch(CODE, "自选")
        self.core.db.watch("000001", "自选")

        def change(code, kind, target, token):
            self.core.db.watch(code, "黑名单")
            self.core.db.watch(CODE, "")
            return sample(code, kind, target, token)

        fetch = Mock(side_effect=change)
        result = self.collect(fetch, scope="watch")
        self.assertEqual((result["total"], result["skipped"]), (10, 10))
        fetch.assert_called_once()
        self.assertEqual(self.core.q, {})

    def test_intraday_close_halt_gaps_and_stale_quote(self):
        self.core.db.watch(CODE, "自选")
        self.clock.return_value = datetime(2026, 3, 27, 14)
        self.core.accept([quote(time=DAY + " 13:59:50")], evaluate=False)
        run = self.collect()
        self.assertEqual(run["target"], DAYS[-2])
        self.assertEqual(run["items"][0]["status"], "missing")
        self.assertEqual(self.core.q[CODE]["time"], DAY + " 13:59:50")
        self.assertEqual(self.core.bars(CODE)[-1]["date"], DAYS[-2])
        self.assertEqual(run["items"][1]["status"], "missing")
        self.clock.return_value = NOW
        minute_archive.change_state(self.core, dict(code=CODE, day=DAY, kind="停牌", source="样例"))
        run = self.collect()
        self.assertIn("停牌", run["items"][1]["reason"])
        self.assertEqual(self.core.bars(CODE)[-1]["date"], DAYS[-2])

    def test_today_requires_closing_tick_and_respects_imports(self):
        self.core.db.watch(CODE, "自选")
        self.clock.return_value = datetime(2026, 3, 27, 16)
        manual = flow_reports.record("stock", CODE, "样例", DAY, [1, 1, 0], "CSV · 样例")
        capital_flows._save(self.db, [manual], True)

        def stale(code, kind, target, token):
            if kind == "quote":
                return [quote(time=DAY + " 14:59:59")]
            return sample(code, kind, target, token)

        first = self.collect(stale)
        self.assertEqual([i["status"] for i in first["items"][:2]], ["missing", "missing"])
        self.assertEqual(self.core.bars(CODE)[-1]["date"], DAYS[-2])
        self.assertEqual(capital_flows.batch(self.core, [CODE])[CODE]["main"], 1)
        second = self.collect(
            lambda *args: [bar(DAY, close=9.5)] if args[1] == "bars" else sample(*args)
        )
        self.assertEqual(second["ok"], 5)
        close = self.core.bars(CODE)[-1]
        self.assertEqual(
            (close["date"], close["close"], close["amount"], close["finalized"]), (DAY, 10, 4000, True)
        )

    def test_partial_records_are_visible_without_inventing_a_disclosure_or_zero(self):
        self.core.db.watch(CODE, "自选")

        def incomplete(code, kind, target, token):
            if kind == "value":
                return [dict(finance(kind), pb=None)]
            if kind == "report":
                return [dict(finance(kind), notice=None, noticeAt=None)]
            return sample(code, kind, target, token)

        run = self.collect(incomplete)
        self.assertEqual((run["ok"], run["missing"]), (3, 2))
        self.assertIn("PB", run["items"][3]["reason"])
        self.assertIn("公告", run["items"][4]["reason"])
        self.assertIsNone(
            self.db.execute("SELECT available FROM history30 WHERE kind='report'").fetchone()[0]
        )
        value = json.loads(
            self.db.execute("SELECT data FROM finance28 WHERE kind='value'").fetchone()[0]
        )
        self.assertIsNone(value["pb"])

    def test_launch_error_and_recent_history_limit(self):
        self.core.db.watch(CODE, "自选")
        self.bridge.hub.run.side_effect = RuntimeError("thread")
        for _ in range(31):
            with self.assertRaises(RuntimeError):
                self.desk.request("refresh30", {})
        page = self.page()
        self.assertEqual([r["id"] for r in page["runs"]], list(range(31, 1, -1)))
        self.assertEqual((page["run"]["state"], page["run"]["skipped"]), ("failed", 5))
        self.assertFalse(page["busy"])
        with self.assertRaises(ValueError):
            self.page(id=1)

    def test_provider_backoff_and_throttle_continue_unaffected_items(self):
        self.core.db.watch(CODE, "自选")
        self.core.db.watch("000001", "自选")
        self.desk.request("refresh30", {})

        def fail(code, kind, target, token):
            if kind == "value":
                raise feeds.FeedError("HTTP 503")
            return sample(code, kind, target, token)

        with (
            patch.object(watchlist_refresh, "_fetch", side_effect=fail) as fetch,
            patch.object(watchlist_refresh, "INTERVAL", 0.65),
            patch.object(self.token, "wait", return_value=False) as wait,
        ):
            self.work(self.token, self.send)
        self.send("done", None)
        run = self.page()["run"]
        self.assertEqual((run["ok"], run["failed"], run["skipped"]), (6, 1, 3))
        self.assertEqual(fetch.call_count, 7)
        self.assertEqual(wait.call_args_list, [call(0.65)] * 6)
        self.assertIn("503", run["items"][-1]["reason"])

    def test_write_failure_restores_quote_and_does_not_abort_other_items(self):
        self.core.db.watch(CODE, "自选")
        with patch.object(self.core.db, "save_quotes", side_effect=sqlite3.OperationalError("disk")):
            run = self.collect()
        self.assertNotIn(CODE, self.core.q)
        self.assertEqual(self.core.db.quotes(), [])
        self.assertEqual((run["failed"], run["ok"]), (1, 4))

    def test_read_only_during_refresh_releases_worker_and_keeps_committed_items(self):
        self.core.db.watch(CODE, "自选")
        self.desk.request("refresh30", {})
        self.send("item", (CODE, "quote", [quote()], "", ""))
        self.db.execute("PRAGMA query_only=ON")
        self.send("item", (CODE, "bars", [bar(DAY)], "", ""))
        self.assertTrue(self.token.is_set())
        self.assertFalse(self.bridge.jobs)
        self.assertIn("写入权限", self.bridge.send.call_args.kwargs["refreshNote30"])
        self.core.switch("live")
        run = self.page()["run"]
        self.assertEqual((run["state"], run["ok"], run["skipped"]), ("stopped", 1, 4))
        self.assertIn(CODE, self.core.q)
        self.assertEqual(self.core.bars(CODE), [])
