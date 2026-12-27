"""Integration checks for dated scores, local ranking, preferences and scheduled capture."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import core
from radar.backtest import screening_service
from radar.base import preferences
from radar.market import demo
from radar.market import quotes as feeds
from radar.strategy import multi_strategy, ranking, ranking_archive

NOW = datetime.fromisoformat(demo.AS_OF).replace(hour=16)
DAY = demo.AS_OF[:10]


class Scoring(unittest.TestCase):
    def setUp(self):
        self.q = next(q for q in demo.quotes() if q["code"] == "300308")
        self.bars = demo.history(self.q["code"])

    def test_catalogue_weights_and_levels(self):
        records = multi_strategy.evaluate(self.q, self.bars, {})
        self.assertEqual(tuple(r["strategy"] for r in records), multi_strategy.STRATEGIES)
        row = records[0]
        self.assertEqual(row["status"], "条件满足")
        self.assertEqual(row["coverage"], 72)
        self.assertIsNone(row["parts"]["板块强度"])
        self.assertEqual(row["score"], (99 * 28 + 90 * 22 + 100 * 22 + 36) // 72)
        self.assertLess(row["zoneLow"], row["zoneHigh"])
        self.assertLess(row["support"], row["price"])
        self.assertEqual(
            row["rr"], round((row["resistance"] - row["price"]) / (row["price"] - row["stop"]), 2)
        )
        self.assertIn("ATR", row["ratioSource"])
        self.assertEqual(
            [r["strategy"] for r in records if not r["available"]], ["板块龙头", "竞价异动", "相对强度"]
        )
        self.assertTrue(all(r["missing"] and r["score"] is None for r in records if not r["available"]))

    def test_true_zero_is_counted_and_order_is_fixed(self):
        weights = dict(reversed(list(multi_strategy.DEFAULT_WEIGHTS.items())))
        row = multi_strategy.evaluate(self.q, self.bars, dict(sectorScore=0, moodScore=0), weights)[0]
        self.assertEqual(row["coverage"], 100)
        self.assertEqual(row["score"], (99 * 28 + 90 * 22 + 100 * 22 + 50) // 100)
        self.assertEqual(row["status"], "等待确认")
        self.assertTrue(row["matched"])
        self.assertEqual(row["parts"]["技术形态"], 99)

    def test_reject_invalid_weights(self):
        for values in (
            (1, 2, 3, 4, 5),
            (0, 0, 0, 50, 50),
            (-1, 101, 0, 0, 0),
            (True, 99, 0, 0, 0),
            (100.0, 0, 0, 0, 0),
            (50, 50),
        ):
            with self.assertRaises(ValueError):
                multi_strategy.validated(dict(zip(multi_strategy.DEFAULT_WEIGHTS, values)))

    def test_exclusions_and_invalid_window(self):
        for q, history in (
            (dict(self.q, name="*ST样本"), self.bars),
            (dict(self.q, suspended=True), self.bars),
            (dict(self.q, prev=12), self.bars),
            (self.q, self.bars[:-10] + self.bars[-9:]),
            (self.q, self.bars[:-2] + [dict(self.bars[-2], finalized=False)]),
            (self.q, self.bars[:-2] + [dict(self.bars[-2], low=0)]),
            (self.q, self.bars[-59:]),
        ):
            signals = multi_strategy.evaluate(q, history, {})
            self.assertEqual(len(signals), 12)
            self.assertTrue(all(not s["available"] and s["status"] == "数据不足" for s in signals))

    def test_intraday_quote_replaces_close_and_future_data(self):
        q = dict(self.q, time=DAY + " 10:00:00", volume=self.q["volume"] // 2)
        records = multi_strategy.evaluate(q, self.bars[:-1], {})
        self.assertEqual(
            records, multi_strategy.evaluate(q, self.bars + [dict(self.bars[-1], date="2025-12-18")], {})
        )
        self.assertIn("盘中", "".join(records[0]["risks"]))

    def test_non_locked_first_board_risk_is_not_a_pick(self):
        price = round(self.q["prev"] * 1.2, 2)
        q = dict(self.q, price=price, high=price)
        records = multi_strategy.evaluate(q, self.bars, {})
        self.assertTrue(records[1]["matched"])
        self.assertTrue(all(r["risk"] == "高" for r in records if r["available"]))
        book = ranking.Book("demo", DAY, None, preferences.DEFAULTS)
        book.add(q, records)
        self.assertEqual(book.finish().page()["total"], 0)


class Screening(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = c = core.Core(tmp.name)
        self.addCleanup(lambda: c.db.close())
        self.path = Path(tmp.name) / "demo.sqlite3"
        self.bridge = SimpleNamespace(
            core=c, jobs={}, send=Mock(), received=Mock(), services=SimpleNamespace(thread_map={})
        )
        self.service = screening_service.Workbench(self.bridge)

    def build(self, *, quotes=None, mode="demo", clock=NOW, blocked=(), config=None, **kwargs):
        c = self.app
        return ranking.build(
            self.path,
            list(c.q.values()) if quotes is None else quotes,
            mode,
            config or c.config,
            set(blocked),
            c.weights15,
            {},
            clock,
            **kwargs,
        )

    def test_rank_and_paging(self):
        book = self.build()
        picked = book.page()
        self.assertEqual(picked["total"], 10)
        self.assertEqual(len({(r["style"], r["code"]) for r in picked["rows"]}), 10)
        self.assertTrue(
            all(
                r["matched"] and r["picked"] and r["score"] >= 75 and r["risk"] != "高"
                for r in picked["rows"]
            )
        )
        self.assertEqual(book.page(dict(picked="", code="中际旭创"))["total"], 12)
        self.assertEqual(book.page(dict(picked="", code="300308"))["total"], 12)
        missing = book.page(dict(picked="", strategy="竞价异动", page=500))
        self.assertEqual((missing["total"], missing["filters"]["page"]), (45, 2))
        self.assertTrue(all(r["status"] == "数据不足" for r in missing["rows"]))
        self.assertFalse(ranking_archive.exists(self.app.db.connection, DAY))
        self.assertEqual(self.build(quotes=list(reversed(list(self.app.q.values())))).page(), picked)

    def test_filters_and_freshness(self):
        c = self.app
        config = dict(c.config, growth=False, minScore=99)
        book = self.build(blocked={"601899"}, config=config)
        self.assertTrue(all(r["score"] >= 99 for r in book.page()["rows"]))
        self.assertFalse(any(code.startswith(("30", "68")) or code == "601899" for code in book.blocks))
        self.assertEqual(self.build(mode="live", clock=NOW + timedelta(days=1)).info["universe"], 0)
        self.assertEqual(
            self.build(mode="live", clock=NOW + timedelta(days=1, hours=-8)).info["universe"], 45
        )

    def test_no_partial_archive(self):
        cancel = Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            self.build(scope={"600519": "scored"}, day=DAY, cancel=cancel)
        with self.assertRaises(ValueError):
            self.build(scope={"600519": "scored", "600036": "failed"}, day=DAY)
        with self.assertRaises(ValueError):
            self.build(scope={"600519": "scored"}, day=DAY, quotes=[])
        self.assertFalse(ranking_archive.exists(self.app.db.connection, DAY))

    def test_matching_close_and_immutable_evidence(self):
        scope = {"600519": "scored", "300308": "scored", "600036": "excluded"}
        first = self.build(scope=scope, day=DAY)
        self.assertTrue(first.info["saved"])
        self.app.weights15 = dict(zip(multi_strategy.DEFAULT_WEIGHTS, (100, 0, 0, 0, 0)))
        second = self.build(scope=scope, day=DAY)
        self.assertFalse(second.info["saved"])
        snapshot = self.service.request("journal15", dict(code="300308"))
        self.assertEqual(snapshot["total"], 12)
        stored = {s["strategy"]: s for s in snapshot["rows"]}
        self.assertEqual(stored, {s["strategy"]: s for s in first._read("300308")})
        self.assertNotEqual(stored["放量突破"]["weights"], second.weights)
        self.assertFalse(self.app.last_report())

    def test_tuning_is_local_to_mode_and_persistent(self):
        c = self.app
        weights = dict(zip(multi_strategy.DEFAULT_WEIGHTS, (60, 10, 10, 10, 10)))
        self.bridge.jobs["sweep"] = Event()
        with self.assertRaises(ValueError):
            self.service.request("tune15", dict(weights=weights))
        self.bridge.jobs.clear()
        with self.assertRaises(ValueError):
            self.service.request("tune15", dict(weights=weights, auctionAuto=True))
        self.service.request("tune15", dict(weights=weights))
        c.mutate("settings", dict(minScore=87))
        c.switch("live")
        self.assertEqual(c.weights15, multi_strategy.DEFAULT_WEIGHTS)
        c.switch("demo")
        self.assertEqual(c.weights15, weights)
        self.assertEqual(c.config["minScore"], 87)

    def test_worker_readiness_and_no_unneeded_recalculation(self):
        b = self.bridge
        self.assertTrue(self.service.request("picks15", {})["busy"])
        b.services.thread_map["rank15"].join(5)
        name, token, event, arg = b.received.emit.call_args.args[0]
        self.assertEqual(event, "ready")
        self.assertIs(b.jobs[name], token)
        self.service.receive(name, event, arg)
        page = self.service.request("picks15", {"picked": "", "code": "300308"})
        json.dumps(page, allow_nan=False)
        self.assertEqual(page["total"], 12)
        self.assertFalse(b.jobs)

    def test_auction_capture_is_bounded_and_separate(self):
        self.app.switch("live")
        t = NOW.replace(hour=9, minute=26)
        scheduled = Mock()
        base = [f"{600000 + i}" for i in range(90)]
        with (
            patch.object(self.service, "_start", scheduled),
            patch.object(feeds, "fetch_quotes") as fetch,
        ):
            self.service.capture(t - timedelta(minutes=2), base)
            scheduled.assert_not_called()
            self.service.capture(t, base)
            self.service.capture(t + timedelta(seconds=20), base)
            scheduled.assert_called_once()
            scheduled.call_args.args[1]()
            fetch.assert_called_once_with(base[:80])
        self.assertFalse(self.app.q)

    def test_benchmark_must_match_sweep_date(self):
        index = self.app.q["sh000300"]
        with (
            patch.object(feeds, "fetch_quotes", return_value=[index]),
            patch.object(feeds, "fetch_history", return_value=self.app.bars("sh000300")) as history,
        ):
            with self.assertRaises(feeds.FeedError):
                screening_service.fetch_benchmark("2025-12-16")
            q, series = screening_service.fetch_benchmark(DAY)
            history.assert_called_once_with("sh000300", include_source=True)
            self.assertEqual(q, index)
            self.assertTrue(series[-1]["finalized"])
