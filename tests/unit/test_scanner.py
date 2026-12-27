"""盘后扫描离线验收。网络入口、一切日期与请求间隔均由本文件控制。"""

import sqlite3
import threading
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

from radar.base import sessions as trading
from radar.market import demo, market_scan
from radar.market import quotes as feeds
from tests.support.file_permissions45 import assert_private

DAY = "2026-12-11"


def quote(code, day=DAY, **kwargs):
    return {
        **dict(
            code=code,
            name="测试",
            time=day + " 15:00:00",
            price=11,
            open=10,
            low=9,
            high=12,
            prev=10,
            volume=500,
            amount=5500,
        ),
        **kwargs,
    }


def candles(last=DAY, n=150):
    current = datetime.fromisoformat(last)
    rows = []
    while len(rows) < n:
        if trading.is_session(current.date()):
            rows.append(
                dict(date=current.date().isoformat(), open=9, low=8, high=11, close=10, volume=200)
            )
        current -= timedelta(days=1)
    return rows[::-1]


class ScannerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "tasks" / "scan.sqlite3"

        def mock(module, attr, *args, **kwargs):
            p = patch.object(module, attr, *args, **kwargs)
            self.addCleanup(p.stop)
            return p.start()

        mock(market_scan, "_INTERVAL", 0)
        mock(market_scan, "_DEMO_INTERVAL", 0)
        mock(feeds, "urlopen", side_effect=AssertionError("禁止联网"))
        self.clock = mock(market_scan, "now", return_value=datetime(2026, 12, 11, 16))
        self.market = mock(feeds, "iter_market", return_value=[[quote("600001", time="")]])
        self.quotes = mock(feeds, "fetch_quotes", side_effect=lambda codes: [quote(c) for c in codes])
        self.history = mock(feeds, "fetch_history", return_value=candles())
        self.commit = Mock(side_effect=lambda batch: {q["code"]: True for q, _ in batch})
        self.cancel = threading.Event()
        self.progress = []

    def scan(self, **kwargs):
        params = dict(
            config=dict(growth=False, tech=False, minScore=75),
            excluded=set(),
            history_info={},
            cancel=self.cancel,
            progress=self.progress.append,
            commit=self.commit,
        )
        result = market_scan.run(self.path, **{**params, **kwargs})
        self.assertEqual(result, market_scan.summary(self.path))
        self.assertEqual(
            result["done"], sum(result[k] for k in ("scored", "excluded", "suspended", "failed"))
        )
        return result

    def test_cold_start_and_exclusions(self):
        self.assertEqual(market_scan.summary(self.path)["status"], "idle")
        self.assertEqual(market_scan.completed_codes(self.path), set())
        self.assertEqual(market_scan.universe(self.path), {})
        self.assertFalse(self.path.exists())
        eligible = quote("600001", time="", price=42)
        self.quotes.side_effect = lambda codes: [quote(code, source="收盘来源") for code in codes]
        self.history.return_value = [dict(bar, source="历史来源") for bar in candles()]
        self.market.return_value = [
            [eligible, quote("600002", name="*ＳＴ样本"), quote("000001", name="退市样本")],
            [
                eligible,
                quote("300001"),
                quote("688001"),
                quote("600003"),
                quote("920001"),
                quote("sh000001"),
            ],
        ]
        result = self.scan(excluded={"600003"})
        self.assertEqual(result["status"], "complete")
        self.assertTrue(result["listed"])
        self.assertEqual((result["total"], result["excluded"], result["scored"]), (6, 5, 1))
        self.assertEqual(result["date"], DAY)
        assert_private(self, self.path)
        self.assertEqual(market_scan.completed_codes(self.path), {"600001"})
        self.assertEqual(
            market_scan.universe(self.path),
            {
                code: "scored" if code == "600001" else "excluded"
                for code in ("600001", "600002", "000001", "300001", "688001", "600003")
            },
        )
        self.assertEqual(self.quotes.call_args_list, [call(["sh000001"]), call(["600001"])])
        self.history.assert_called_once_with("600001", limit=150, include_source=True)
        q, bars = self.commit.call_args.args[0][0]
        self.assertEqual((bars[0]["source"], bars[-1]["source"]), ("历史来源", "收盘来源"))
        self.assertEqual(
            (q["price"], len(bars), bars[-1]["close"], bars[-1]["date"]), (11, 150, 11, DAY)
        )
        self.assertFalse(any(p["done"] for p in self.progress if not p["listed"]))

    def test_index_time_and_weekend(self):
        for time in ("", "2026-12-11 14:59:59", "2026-12-11 16:00:01", "2026-12-10 15:00:00"):
            with self.subTest(time=time):
                self.quotes.side_effect = lambda codes: [quote(c, time=time) for c in codes]
                self.assertEqual(self.scan()["status"], "error")
        self.clock.return_value = datetime(2026, 12, 11, 11)
        self.assertEqual(self.scan()["status"], "error")
        self.clock.return_value = datetime(2026, 12, 12, 10)
        self.quotes.side_effect = lambda codes: [quote(c, "2026-11-27") for c in codes]
        self.assertEqual(self.scan()["status"], "error")
        self.market.assert_not_called()
        self.quotes.side_effect = lambda codes: [quote(c) for c in codes]
        self.assertEqual(self.scan()["date"], DAY)
        self.assertEqual(market_scan.summary(self.path)["status"], "complete")

    def test_holiday_uses_only_immediately_previous_close(self):
        # 2026 春节休市至 2 月 23 日，不能采信周五 20 日或过早的 12 日行情。
        self.clock.return_value = datetime(2026, 2, 23, 16)
        for stamp in ("2026-02-20", "2026-02-12"):
            self.quotes.side_effect = lambda codes: [quote(c, stamp) for c in codes]
            self.assertEqual(self.scan()["status"], "error")
        self.market.assert_not_called()
        self.quotes.side_effect = lambda codes: [quote(c, "2026-02-13") for c in codes]
        info = self.scan(history_info={"600001": (60, "2026-02-13")})
        self.assertEqual((info["status"], info["date"]), ("complete", "2026-02-13"))
        self.clock.return_value = datetime(2026, 2, 24, 16)
        self.assertEqual(self.scan()["status"], "error")
        self.quotes.side_effect = lambda codes: [quote(c, "2026-02-24") for c in codes]
        info = self.scan(history_info={"600001": (59, "2026-02-13")})
        self.assertEqual((info["status"], info["date"]), ("complete", "2026-02-24"))
        self.history.assert_not_called()

    def test_incomplete_universe_never_published(self):
        def broken():
            yield [quote("600001")]
            raise feeds.FeedError("第 2 页中断")

        self.market.side_effect = broken
        info = self.scan()
        self.assertEqual(self.market.call_count, 2)
        self.assertFalse(info["listed"])
        self.assertEqual(market_scan.universe(self.path), {})
        self.assertEqual((info["status"], info["total"]), ("error", 0))
        self.assertIn("第 2 页", info["message"])
        self.market.side_effect = list
        self.assertEqual(self.scan()["status"], "error")
        self.commit.assert_not_called()
        self.market.side_effect = None
        self.assertEqual(self.scan()["status"], "complete")

    def test_retry_only_missing_and_manual_resume(self):
        self.market.return_value = [[quote(c) for c in ("600001", "600002", "600003", "600004")]]
        self.quotes.side_effect = [
            [quote("sh000001")],
            [quote("600003", time=""), quote("600001"), quote("600002", "2026-12-10")],
            [quote("600003", time="2026-12-11 14:59:59"), quote("600004"), quote("600002")],
        ]
        self.history.side_effect = [
            TimeoutError("超时"),
            candles(),
            candles(),
            feeds.FeedError("缺失"),
            candles(n=2, last="2026-12-08"),
        ]
        result = self.scan()
        self.assertEqual(self.quotes.call_args, call(["600002", "600003", "600004"]))
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["failedCodes"], ["600003", "600004"])
        self.assertEqual(self.progress[-2]["failedCodes"], result["failedCodes"])
        self.assertEqual(market_scan.completed_codes(self.path), {"600001", "600002"})
        self.quotes.side_effect = lambda codes: [quote(c) for c in codes]
        self.history.side_effect = None
        self.assertEqual(self.scan()["scored"], 4)
        self.assertEqual(self.quotes.call_args, call(["600003", "600004"]))
        self.assertEqual(self.scan()["status"], "complete")
        self.assertEqual(self.quotes.call_args, call(["sh000001"]))
        self.market.assert_called_once()

    def test_terminal_page_error_does_not_repeat_entire_market(self):
        def broken():
            yield [quote("600001")]
            raise feeds.FeedError("第 2 页获取失败") from feeds.FeedError("HTTP 429")

        self.market.side_effect = broken
        result = self.scan()
        self.assertEqual((result["status"], result["listed"]), ("error", False))
        self.market.assert_called_once()
        self.commit.assert_not_called()

    def test_pause_after_commit_then_restart_process(self):
        codes = [f"600{i:03d}" for i in range(51)]
        self.market.return_value = [[quote(c) for c in codes]]
        observed = []

        def commit(batch):
            observed.append(market_scan.summary(self.path))
            self.cancel.set()
            return {q["code"]: True for q, _ in batch}

        info = self.scan(commit=commit)
        self.assertEqual((observed[0]["status"], observed[0]["done"]), ("running", 0))
        self.assertEqual((info["status"], info["done"]), ("paused", 8))
        self.assertEqual(
            market_scan.universe(self.path),
            {c: "scored" if c in codes[:8] else "pending" for c in codes},
        )
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE scan_job SET status='running'")
        self.assertEqual(market_scan.summary(self.path)["status"], "paused")
        self.cancel.clear()
        self.assertEqual(self.scan()["done"], 51)
        self.assertEqual(self.quotes.call_args_list[-2:], [call(codes[8:48]), call(codes[48:])])
        self.assertEqual(self.history.call_count, len(codes))
        self.market.assert_called_once()

    def test_unacknowledged_batch_never_scored(self):
        for exc, status in [(InterruptedError(), "paused"), (RuntimeError("磁盘无法写入"), "error")]:
            self.commit.side_effect = exc
            info = self.scan()
            self.assertEqual((info["status"], info["done"]), (status, 0))
        self.assertEqual(self.scan(commit=lambda batch: {})["failedCodes"], ["600001"])
        self.assertFalse(market_scan.completed_codes(self.path))
        self.assertEqual(self.scan(commit=lambda batch: {"600001": True})["scored"], 1)

    def test_incremental_and_counts(self):
        codes = [f"60000{i}" for i in range(1, 7)]
        self.market.return_value = [[quote(c) for c in codes]]
        self.quotes.side_effect = [
            [quote("sh000001")],
            [quote(c) for c in codes[:4]] + [quote(codes[4], volume=0), quote(codes[5], name="ST股")],
        ]
        self.history.side_effect = [candles(n=6), candles(n=12)]
        self.commit.side_effect = lambda batch: {q["code"]: i < 2 for i, (q, _) in enumerate(batch)}
        info = self.scan(
            history_info={
                codes[0]: (150, DAY),
                codes[1]: (149, "2026-12-10"),
                codes[2]: (160, "2026-12-07"),
            }
        )
        self.assertEqual(
            self.history.call_args_list,
            [
                call(codes[2], limit=6, include_source=True),
                call(codes[3], limit=150, include_source=True),
            ],
        )
        self.assertEqual([len(bars) for _, bars in self.commit.call_args.args[0]], [1, 1, 4, 12])
        self.assertEqual(self.commit.call_args.args[0][2][1][0]["date"], "2026-12-08")
        self.assertEqual(
            (info["downloaded"], info["ready"], info["scored"], info["short"]), (4, 3, 2, 1)
        )
        self.assertEqual((info["excluded"], info["suspended"], info["failed"]), (3, 1, 0))

    def test_changed_universe_and_explicit_restart(self):
        self.market.return_value = [[quote("300001"), quote("688001"), quote("600001")]]
        self.assertEqual(self.scan()["scored"], 1)
        self.assertEqual(self.scan(config={"growth": True, "tech": True})["scored"], 3)
        self.assertEqual(
            self.scan(config={"growth": True, "tech": True}, excluded={"300001"})["scored"], 2
        )
        self.assertEqual(
            self.scan(config={"growth": True, "tech": True}, excluded={"300001"}, restart=True)[
                "scored"
            ],
            2,
        )
        self.assertEqual(self.market.call_count, 4)

    def test_bad_data_isolated_by_stock(self):
        codes = ["600001", "600002", "600003", "600004"]
        self.market.return_value = [[quote(c) for c in codes]]
        self.quotes.side_effect = [
            [quote("sh000001")],
            [quote(codes[0], price=999), quote(codes[1], volume=-1), quote(codes[2]), quote(codes[3])],
            [quote(codes[0], name=""), quote(codes[1], amount=float("inf"))],
        ]
        info = self.scan(history_info={codes[2]: (60, "坏日期"), codes[3]: (60, DAY)})
        self.assertEqual(info["status"], "partial")
        self.assertEqual(info["failedCodes"], codes[:3])
        self.assertEqual(self.quotes.call_args, call(codes[:2]))
        self.history.assert_not_called()
        self.assertEqual(market_scan.completed_codes(self.path), {codes[3]})
        self.assertEqual(market_scan.universe(self.path)[codes[2]], "failed")

    def test_history_excludes_closed_days_bad_bars_and_duplicates(self):
        bar = candles(n=1)[0]
        self.history.return_value = [
            dict(bar, date="2026-10-07"),  # 国庆节
            dict(bar, date="2026-12-06"),
            dict(bar, date="2026-12-04", suspended=True),
            dict(bar, date="2026-12-07", volume=0),
            dict(bar, date="2026-12-08", high=7),
            dict(bar, date="2026-12-09", finalized=False),
            dict(bar, date="2026-12-10"),
            dict(bar, date="2026-12-10"),
            dict(bar, date="2026-12-14"),
            dict(bar, date="2026-12-03", code="600002"),
        ]
        info = self.scan()
        self.assertEqual(info["status"], "complete")
        self.assertEqual([b["date"] for b in self.commit.call_args.args[0][0][1]], ["2026-12-10", DAY])

    def test_incremental_5000_reuses_confirmed_bars_and_reports_committed_counts(self):
        codes = [f"{p}{i:03d}" for p in ("000", "001", "002", "600", "603") for i in range(1000)]
        self.market.return_value = [[quote(c) for c in codes]]
        history = {c: (59, "2026-12-10") if i % 2 else (60, DAY) for i, c in enumerate(codes)}
        info = self.scan(history_info=history)
        self.assertEqual((info["status"], info["scored"]), ("complete", 5000))
        self.assertEqual(len(market_scan.universe(self.path)), 5000)
        self.assertEqual(self.quotes.call_count, 126)
        self.history.assert_not_called()
        self.assertEqual(self.commit.call_count, 625)
        counts = [p["done"] for p in self.progress if p["stage"] == "更新日线与评分"]
        self.assertEqual(counts, list(range(8, 5001, 8)))

    def test_rollover_pauses_and_next_session_starts_new_list(self):
        def rollover(batch):
            self.clock.return_value = datetime(2026, 12, 12, 0, 0)
            return {"600001": True}

        self.assertEqual(self.scan(commit=rollover)["status"], "paused")
        self.clock.return_value = datetime(2026, 12, 14, 15, 0)
        self.quotes.side_effect = lambda codes: [quote(c, "2026-12-14") for c in codes]
        self.history.reset_mock()
        info = self.scan(history_info={"600001": (151, DAY)})
        self.assertEqual((info["date"], info["status"]), ("2026-12-14", "complete"))
        self.assertEqual(self.market.call_count, 2)
        self.history.assert_not_called()

    def test_demo_uses_fixed_local_data(self):
        info = self.scan(simulate=True, config={"growth": True, "tech": True})
        self.assertEqual((info["date"], info["total"], info["scored"]), (demo.AS_OF[:10], 48, 48))
        for mock in (self.clock, self.market, self.quotes, self.history):
            mock.assert_not_called()
        self.assertTrue(
            all(
                q["source"] == demo.SOURCE and len(bars) == 150
                for (batch,), _ in self.commit.call_args_list
                for q, bars in batch
            )
        )

    def test_pause_during_market_requires_complete_listing_on_resume(self):
        def stop_after_first_page():
            self.cancel.set()
            yield [quote("600001")]

        self.market.side_effect = stop_after_first_page
        info = self.scan()
        self.assertEqual((info["status"], info["listed"], info["total"]), ("paused", False, 0))
        self.commit.assert_not_called()
        self.cancel.clear()
        self.market.side_effect = None
        self.market.return_value = [[quote("600001")], [quote("600002")]]
        self.assertEqual(self.scan()["scored"], 2)
        self.assertEqual(self.market.call_count, 2)

    def test_pause_during_last_timeout_takes_precedence(self):
        def timeout(codes):
            if self.quotes.call_count == 2:
                self.cancel.set()
            raise feeds.FeedError("超时")

        self.quotes.side_effect = timeout
        self.assertEqual(self.scan()["status"], "paused")
        self.assertEqual(self.quotes.call_count, 2)
        self.market.assert_not_called()

    def test_stale_run_cannot_replace_newer_close(self):
        self.assertEqual(self.scan()["status"], "complete")
        self.clock.return_value = datetime(2026, 12, 12, 11)
        self.quotes.side_effect = lambda codes: [quote(c, "2026-12-10") for c in codes]
        info = self.scan(restart=True)
        self.assertEqual((info["status"], info["date"]), ("error", DAY))
        self.market.assert_called_once()
        self.commit.assert_called_once()

    def test_no_concurrent_writer(self):
        results = []

        def progress(info):
            if not results:
                results.append(
                    market_scan.run(
                        self.path,
                        config={},
                        excluded=set(),
                        history_info={},
                        cancel=self.cancel,
                        progress=self.progress.append,
                        commit=self.commit,
                    )
                )

        self.assertEqual(self.scan(progress=progress)["status"], "complete")
        self.assertEqual(results[0]["status"], "error")
        self.market.assert_called_once()
