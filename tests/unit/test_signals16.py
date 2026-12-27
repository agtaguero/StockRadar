"""离线核对信号日数据边界、首次归档与只读快照。"""

import json
import sqlite3
import threading
import unittest
from copy import deepcopy
from unittest.mock import patch

from radar.market import demo
from radar.market.store import Store
from radar.strategy import multi_strategy, ranking, ranking_archive, session_factors
from radar.strategy import signals as strategy_signals

STOCK = "300308"
INDEX = "sh000300"
DAY = demo.AS_OF[:10]


class BacktestSignals(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.db = self.store.connection
        self.quotes = {q["code"]: q for q in demo.quotes()}
        self.bars = demo.history(STOCK)
        self.days = [r["date"] for r in self.bars]
        self.store.save_quotes(self.quotes.values())
        for c in (STOCK, INDEX):
            self.store.save_bars(c, demo.history(c))
        self.params = dict(
            start=DAY,
            end=DAY,
            codes=[STOCK],
            source="history",
            strategies=list(multi_strategy.STRATEGIES),
            weights=multi_strategy.DEFAULT_WEIGHTS.copy(),
            minScore=0,
            pickedOnly=False,
        )

    def prepare(self, **kwargs):
        return strategy_signals.prepare(self.db, dict(self.params, **kwargs))

    def test_no_later_quotes_bars_or_index_can_reach_scoring(self):
        # 最新报价故意与历史收盘严重不符，只允许使用它的标签。
        self.store.save_quotes(
            [
                dict(
                    self.quotes[STOCK],
                    price=1,
                    prev=2,
                    volume=1,
                    time="2025-12-17 15:00:01",
                    moodScore=100,
                )
            ]
        )
        start, end = self.days[-5], self.days[-2]
        params = dict(self.params, start=start, end=end, codes=[STOCK, STOCK])
        before = deepcopy(params)
        states = []
        self.db.execute("PRAGMA query_only=1")
        with (
            patch.object(multi_strategy, "evaluate", wraps=multi_strategy.evaluate) as evaluate,
            patch.object(session_factors, "contexts", wraps=session_factors.contexts) as contexts,
        ):
            data, signals, info = strategy_signals.prepare(
                self.db, params, progress=lambda msg: states.append((msg, self.db.in_transaction))
            )
        self.assertEqual(params, before)
        self.assertEqual(data["days"], self.days[-5:-1])
        self.assertEqual(list(data["bars"][STOCK]), self.days[-64:-1])
        self.assertNotIn(DAY, data["bars"][INDEX])
        self.assertEqual((info["dayCount"], info["symbolCount"]), (4, 1))
        self.assertEqual((evaluate.call_count, contexts.call_count), (4, 4))
        for i, call in enumerate(evaluate.call_args_list):
            q, window, ctx = call.args
            day = data["days"][i]
            self.assertEqual([r["date"] for r in window], self.days[i - 64 : i - 4])
            self.assertEqual(q["time"], day + " 15:00:00")
            self.assertEqual(q["price"], self.bars[i - 5]["close"])
            self.assertEqual(q["prev"], self.bars[i - 6]["close"])
            self.assertEqual(q["volume"], self.bars[i - 5]["volume"])
            self.assertIsNone(ctx["moodScore"])
            self.assertIsNone(ctx["sectorScore"])
            history = contexts.call_args_list[i].args[1]
            self.assertEqual(history(INDEX)[-1]["date"], day)
            self.assertEqual(history(STOCK), window)
        self.assertTrue(any(in_tx for _, in_tx in states))
        self.assertFalse(states[-1][1])
        self.assertFalse(self.db.in_transaction)
        _, extended, _ = self.prepare(start=start)
        self.assertEqual(signals, {d: r for d, r in extended.items() if d <= end})

    def test_pool_and_threshold_match_one_shared_close_day_evaluation(self):
        stocks = [q for c, q in self.quotes.items() if len(c) == 6][:20]
        for q in stocks[1:]:
            self.store.save_bars(q["code"], demo.history(q["code"])[-3:])
        codes = [q["code"] for q in stocks]
        ctx = session_factors.contexts(stocks, demo.history, benchmark=self.quotes[INDEX])[STOCK]
        self.assertEqual((ctx["moodCount"], ctx["sectorCount"], ctx["sectorRank"]), (20, 4, 1))
        with patch.object(multi_strategy, "evaluate", wraps=multi_strategy.evaluate) as evaluate:
            _, signals, info = self.prepare(codes=codes, minScore=90)
        self.assertEqual(evaluate.call_count, 1)
        self.assertEqual(evaluate.call_args.args[2], ctx)
        expected = [
            r
            for r in multi_strategy.evaluate(self.quotes[STOCK], self.bars, ctx)
            if r["status"] == "条件满足" and r["score"] >= 90
        ]
        self.assertGreater(len(expected), 1)
        self.assertEqual(info["shortWindows"], 19)
        self.assertEqual(info["signalCount"], len(expected))
        for row, original in zip(signals[DAY], expected):
            self.assertEqual(row["date"], DAY)
            for key in row.keys() - {"date"}:
                self.assertEqual(row[key], original[key])
        self.assertIn("幸存者偏差", "".join(info["warnings"]))
        self.assertIn("分类偏差", "".join(info["warnings"]))
        _, filtered, info = self.prepare(codes=codes, strategies=["板块龙头"], minScore=94)
        self.assertFalse(filtered)
        self.assertEqual(info["available"], {"板块龙头": 1})
        _, filtered, info = self.prepare(strategies=["板块龙头"])
        self.assertFalse(filtered)
        self.assertEqual(info["available"], {"板块龙头": 0})

    def test_exact_session_gaps_and_unconfirmed_candles_break_the_window(self):
        with self.db:
            self.db.execute(
                "UPDATE bars SET finalized=0 WHERE code=? AND date=?", (STOCK, self.days[60])
            )
            self.db.execute("DELETE FROM bars WHERE code=? AND date=?", (STOCK, self.days[121]))
        with patch.object(multi_strategy, "evaluate", wraps=multi_strategy.evaluate) as evaluate:
            data, _, info = self.prepare(start=self.days[59])
        self.assertEqual(data["days"], self.days[59:])
        self.assertEqual(info["unconfirmedBars"], 1)
        self.assertEqual(info["missingBars"], 2)
        self.assertEqual(info["shortWindows"], len(data["days"]) - 2)
        self.assertEqual(
            [c.args[0]["time"][:10] for c in evaluate.call_args_list], [self.days[59], self.days[120]]
        )
        for i in (60, 121):
            self.assertNotIn(self.days[i], data["bars"][STOCK])

    def test_replay_uses_supplied_weights_and_preserves_confirmation_gate(self):
        weights = dict.fromkeys(multi_strategy.DEFAULT_WEIGHTS, 0)
        weights["技术形态"] = 100
        q = self.quotes[STOCK]
        ctx = session_factors.contexts([q], demo.history, benchmark=self.quotes[INDEX])[STOCK]
        expected = multi_strategy.evaluate(q, self.bars, ctx, weights)
        _, signals, _ = self.prepare(weights=weights, minScore=0)
        self.assertTrue(any(s["status"] != "条件满足" and s["available"] for s in expected))
        self.assertEqual(
            [(s["strategy"], s["score"]) for s in signals[DAY]],
            [(s["strategy"], s["parts"]["技术形态"]) for s in expected if s["status"] == "条件满足"],
        )

    def test_bad_rows_do_not_supply_prices_or_signals(self):
        for changes in (
            {"suspended": True},
            {"code": "600000"},
            {"adjusted": True},
            {"exRight": True},
            {"open": 0},
            {"volume": 0},
            {"high": 1},
            {"low": 0.001},
            {"finalized": False},
            {"close": 1},
        ):
            with self.subTest(changes=changes):
                self.db.execute(
                    "UPDATE bars SET data=? WHERE code=? AND date=?",
                    (json.dumps(dict(self.bars[-1], **changes)), STOCK, DAY),
                )
                data, signals, info = self.prepare()
                self.assertFalse(signals)
                self.assertNotIn(DAY, data["bars"][STOCK])
                self.assertEqual(info["invalidBars"], 1)
        self.db.execute("UPDATE bars SET data='invalid' WHERE code=? AND date=?", (STOCK, DAY))
        self.assertFalse(self.prepare()[1])
        self.store.save_bars(STOCK, [dict(self.bars[-1], prev=1)])
        self.assertFalse(self.prepare()[1])

    def test_benchmark_and_auction_need_aligned_evidence(self):
        strategies = ["竞价异动", "相对强度"]
        _, signals, info = self.prepare(strategies=strategies)
        self.assertEqual(info["available"], {"竞价异动": 0, "相对强度": 1})
        self.assertEqual([s["strategy"] for s in signals[DAY]], ["相对强度"])
        self.db.execute("UPDATE bars SET finalized=0 WHERE code=? AND date=?", (INDEX, self.days[-21]))
        session_factors.setup(self.db)
        opening = self.bars[-1]["open"]
        sql = "INSERT OR REPLACE INTO auctions15 VALUES(?,?,?,?,?,?)"
        for stamp, price, count in (
            (DAY + " 09:25:00", opening + 1, 0),
            (DAY + " 09:24:59", opening, 0),
            (self.days[-2] + " 09:25:00", opening, 0),
            (DAY + " 09:25:00", opening, 1),
        ):
            with self.subTest(stamp=stamp, price=price):
                self.db.execute(sql, (STOCK, DAY, stamp, price, 10000, "竞价 CSV"))
                _, _, info = self.prepare(strategies=strategies)
                self.assertEqual(info["available"], {"竞价异动": count, "相对强度": 0})

    def freeze(self, day, reverse=False, codes=None):
        ranking_archive.setup(self.db)
        codes = codes or ["000001", STOCK, "600519"]
        names = ["多头排列", "放量突破"]
        meta = dict(
            complete=True,
            version="original",
            universe=dict.fromkeys(codes, "scored"),
            strategies=names[::-1] if reverse else names,
            weights={"原始权重": 100},
            minScore=88,
            scored=len(codes),
            growth=True,
            tech=True,
        )
        rows = []
        for code in codes:
            for strategy in names:
                score = 84 if strategy == "放量突破" else 93
                status = "风险升高" if code == "600519" else "条件满足"
                rows.append(
                    dict(
                        code=code,
                        name="归档" + code,
                        time=day + " 15:00:10",
                        price=33.38,
                        stop=32.22,
                        strategy=strategy,
                        score=score,
                        status=status,
                        available=True,
                        matched=True,
                        picked=code == "000001" and score >= 88,
                        parts={"原始权重": score},
                        weights=meta["weights"],
                        coverage=100,
                        trigger="归档依据",
                        reasons=[],
                        risks=[],
                    )
                )
        return ranking_archive.freeze(self.db, day, rows, meta)

    def test_archive_uses_original_labels_picks_and_values_and_never_invents_dates(self):
        first = self.days[-3]
        self.assertTrue(self.freeze(first))
        self.assertFalse(self.freeze(first, reverse=True))
        self.assertTrue(self.freeze(DAY, reverse=True))
        self.store.save_bars("000001", demo.history("000001"))
        self.store.save_bars("600519", demo.history("600519"))
        self.db.execute("PRAGMA query_only=1")
        params = dict(
            source="journal",
            start=self.days[-10],
            strategies=["多头排列", "放量突破"],
            codes=[],
            weights={"不能用": 1},
            minScore=80,
        )
        sql = []
        self.db.set_trace_callback(sql.append)
        with (
            patch.object(multi_strategy, "evaluate", side_effect=AssertionError),
            patch.object(session_factors, "contexts", side_effect=AssertionError),
        ):
            data, signals, info = self.prepare(**params)
        self.db.set_trace_callback(None)
        self.assertEqual(list(signals), [first, DAY])
        self.assertEqual(data["days"], self.days[-10:])
        self.assertEqual(info["available"], {"多头排列": 6, "放量突破": 6})
        self.assertEqual((info["signalCount"], info["journalDays"], info["symbolCount"]), (8, 2, 2))
        self.assertEqual(list(data["bars"]["000001"]), self.days[-4:])
        self.assertNotIn("600519", data["bars"])
        self.assertFalse(any("FROM bars" in s and "600519" in s for s in sql))
        self.assertFalse(any("FROM quotes" in s for s in sql))
        self.assertEqual(
            signals[first][0],
            dict(
                code="000001",
                strategy="多头排列",
                date=first,
                name="归档000001",
                time=first + " 15:00:10",
                price=33.38,
                stop=32.22,
                status="条件满足",
                score=93,
                picked=True,
            ),
        )
        _, picked, _ = self.prepare(**params, pickedOnly=True)
        for day in (first, DAY):
            self.assertEqual(picked[day], [signals[day][0]])
        _, filtered, info = self.prepare(
            **dict(params, codes=[STOCK], minScore=93, strategies=["多头排列"])
        )
        self.assertEqual(info["available"], {"多头排列": 2})
        self.assertEqual(info["signalCount"], 2)
        self.assertEqual(filtered[DAY][0]["code"], STOCK)
        self.assertFalse(filtered[DAY][0]["picked"])

    def test_archive_missing_quotes_do_not_change_frozen_decisions(self):
        self.freeze(DAY)
        data, signals, info = self.prepare(source="journal", codes=["000001"])
        self.assertEqual(info["signalCount"], 2)
        self.assertEqual(info["missingBars"], 1)
        self.assertEqual(signals[DAY][0]["price"], 33.38)
        self.assertFalse(data["bars"]["000001"])

    def test_same_day_and_universe_reproduce_the_screened_demo_book(self):
        stocks = [q for c, q in self.quotes.items() if len(c) == 6]
        codes = [q["code"] for q in stocks]
        ctx = session_factors.contexts(stocks, demo.history, benchmark=self.quotes[INDEX])
        book = ranking.Book("demo", DAY, multi_strategy.DEFAULT_WEIGHTS, dict(minScore=75))
        for q in stocks:
            code = q["code"]
            series = demo.history(code)
            self.store.save_bars(code, series)
            book.add(q, multi_strategy.evaluate(q, series, ctx[code]))
        book.finish()
        ranking_archive.setup(self.db)
        meta = dict(
            version=multi_strategy.VERSION,
            complete=True,
            universe=dict.fromkeys(codes, "scored"),
            scored=len(codes),
            weights=book.weights,
            strategies=list(multi_strategy.STRATEGIES),
            minScore=book.threshold,
            growth=True,
            tech=True,
        )
        ranking_archive.freeze(self.db, DAY, book.all_signals(), meta)
        _, history, hi = self.prepare(codes=codes, minScore=75)
        _, archive, ai = self.prepare(source="journal", codes=[], minScore=75)
        self.assertEqual([dict(s, picked=False) for s in archive[DAY]], history[DAY])
        self.assertEqual(hi["available"], ai["available"])
        _, picks, _ = self.prepare(source="journal", codes=[], pickedOnly=True, minScore=75)
        self.assertEqual(len(picks[DAY]), len(book.picks))
        self.assertEqual(picks[DAY], [s for s in archive[DAY] if s["picked"]])

    def test_only_referenced_evidence_blocks_are_expanded_one_at_a_time(self):
        codes = [f"000{i + 1:03d}" for i in range(120)]
        self.freeze(DAY, codes=codes)
        with patch.object(ranking_archive, "_evidence", wraps=ranking_archive._evidence) as evidence:
            _, _, info = self.prepare(source="journal", codes=[], minScore=90)
            self.assertEqual(info["signalCount"], len(codes))
            self.assertGreater(evidence.call_count, 1)
            for call in evidence.call_args_list:
                _, _, size, positions = call.args
                self.assertEqual(len({p // size for p in positions}), 1)
            evidence.reset_mock()
            _, picked, _ = self.prepare(source="journal", codes=[], pickedOnly=True)
            self.assertEqual([s["code"] for s in picked[DAY]], ["000001"])
            self.assertEqual(evidence.call_count, 1)

    def test_absent_or_corrupt_journal_never_falls_back_to_history(self):
        _, signals, info = self.prepare(source="journal", codes=[])
        self.assertFalse(signals)
        self.assertEqual(info["journalDays"], 0)
        self.assertIn("没有多策略档案", "".join(info["warnings"]))
        self.freeze(DAY)
        with (
            patch.object(strategy_signals, "_MAX_SIGNALS", 1),
            self.assertRaisesRegex(ValueError, "档案信号"),
        ):
            self.prepare(source="journal", codes=[])
        self.db.execute("UPDATE journal15_blocks SET evidence=X'79'")
        with self.assertRaisesRegex(ValueError, "原始依据"):
            self.prepare(source="journal", codes=[])

    def test_cancellation_releases_only_the_snapshot_owned_by_prepare(self):
        event = threading.Event()
        for stage in ("收盘日线", "逐日重算"):
            event.clear()
            with self.assertRaises(InterruptedError):
                strategy_signals.prepare(
                    self.db,
                    self.params,
                    cancel=event,
                    progress=lambda msg: event.set() if stage in msg else None,
                )
            self.assertFalse(self.db.in_transaction)
        with self.assertRaises(InterruptedError):
            strategy_signals.prepare(self.db, self.params, cancel=event)
        self.db.execute("INSERT INTO watch VALUES ('000001','自选','未提交')")
        self.prepare()
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.db.execute("SELECT note FROM watch").fetchone()[0], "未提交")

    def test_validation_and_limits(self):
        for changes in (
            {"source": "unknown"},
            {"strategies": []},
            {"codes": []},
            {"codes": ["900000"]},
            {"minScore": True},
            {"minScore": 101},
            {"weights": {}},
            {"strategies": ["未知"]},
            {"start": "2025-12-18"},
            {"start": "2025-12-20", "end": "2025-12-21"},
            {"start": "2001-01-01"},
            {"end": "2100-01-01", "start": "2100-01-01"},
            {"codes": [f"600{i:03d}" for i in range(201)]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.prepare(**changes)
        with patch.object(strategy_signals, "_MAX_BARS", 2), self.assertRaisesRegex(ValueError, "日线"):
            self.prepare()
        empty = sqlite3.connect(":memory:")
        self.addCleanup(empty.close)
        with self.assertRaisesRegex(ValueError, "日线表"):
            strategy_signals.prepare(empty, self.params)
        self.assertFalse(empty.in_transaction)


if __name__ == "__main__":
    unittest.main()
