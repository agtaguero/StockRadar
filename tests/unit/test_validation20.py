"""按交易日核对训练选优、独立资金、数据缺口和保存边界。"""

import csv
import tempfile
import threading
import unittest
from copy import deepcopy
from datetime import datetime
from unittest.mock import patch

from radar.app import core
from radar.backtest import daily as lab16
from radar.backtest import daily_portfolio as portfolio16
from radar.backtest import validation as validation20
from radar.market import execution as execution16
from radar.strategy import multi_strategy as multi15
from radar.strategy import ranking_archive as journal15
from radar.strategy import signals as signals16

A, B, C = "放量突破", "多头排列", "竞价异动"
CODES = ("000001", "600519")
DAYS = [
    "2025-08-11",
    "2025-08-12",
    "2025-08-13",
    "2025-08-14",
    "2025-08-15",
    "2025-08-18",
    "2025-08-19",
    "2025-08-20",
]


class Validation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.c = core.Core(folder.name)
        self.addCleanup(lambda: self.c.db.close())
        self.path = self.c.home / "demo.sqlite3"
        self.db = self.c.db.connection
        validation20.setup(self.db)
        self.defaults = dict(lab16.options(self.c)["defaults"], pool="custom", codes=["300308"])
        self.cancel = threading.Event()
        self.messages = []

    def params(self, **kw):
        return validation20.prepare(self.c, {**self.defaults, **kw})

    def compute(self, p):
        return validation20.compute(self.path, p, self.cancel, self.messages.append)

    def test_checks_preserve_lab_limits_and_always_use_independent_accounts(self):
        p = self.params(split=False)
        self.assertEqual((p["trainPct"], p["folds"], p["split"]), (60, 1, True))
        for changes in (
            dict(folds=0),
            dict(folds=4),
            dict(folds=1.5),
            dict(folds=True),
            dict(trainPct=49),
            dict(trainPct=81),
            dict(trainPct="60"),
            dict(start=DAYS[0], end=DAYS[3], folds=2),
            dict(start=DAYS[0], end=DAYS[2]),
            dict(start=DAYS[0], end="2025-08-16"),
            dict(capital=0),
            dict(costs={"stampBps": -1}),
            dict(strategies=["未知"]),
            dict(pool="archive"),
            dict(source="journal", pool="archive"),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.params(**changes)

    def test_three_expanding_windows_score_once_and_clip_bars_and_signals(self):
        p = self.params(folds=3)
        with (
            patch.object(signals16, "prepare", wraps=signals16.prepare) as prepare,
            patch.object(multi15, "evaluate", wraps=multi15.evaluate) as score,
            patch.object(portfolio16, "run", wraps=portfolio16.run) as run,
        ):
            result = self.compute(p)
        self.assertEqual(prepare.call_count, 1)
        self.assertEqual(score.call_count, 101)
        self.assertEqual(run.call_count, 3 * 2 * 12)
        days = signals16._calendar(p["start"], p["end"])[1]
        for call in run.call_args_list:
            book, signals, segment = call.args
            dates = book["days"]
            self.assertEqual(segment["costs"], p["costs"])
            self.assertEqual((segment["start"], segment["end"]), (dates[0], dates[-1]))
            self.assertTrue(set(signals).issubset(dates))
            for code, bars in book["bars"].items():
                self.assertTrue(all(d <= dates[-1] for d in bars))
                if code != "sh000300":
                    self.assertTrue(set(bars).issubset(dates))
        folds = result["folds"]
        self.assertEqual([f["train"]["days"] for f in folds], [60, 74, 88])
        self.assertEqual([f["test"]["days"] for f in folds], [14, 14, 13])
        history = days[:60]
        for f in folds:
            self.assertEqual(f["train"]["dates"], history)
            history.extend(f["test"]["dates"])
            for row in f["rows"]:
                for k in ("train", "test"):
                    m = row[k]
                    self.assertEqual(m["initial"], p["capital"])
                    self.assertEqual(len(m["line"]), f[k]["days"])
                    self.assertEqual((m["line"][0], m["benchmarkLine"][0]), (0, 0))
                    self.assertEqual(m["line"][-1], m["totalReturn"])
        self.assertEqual(history, days)
        self.assertIn("竞价异动", "".join(result["info"]["warnings"]))
        self.assertTrue(result["summary"]["insufficient"])
        self.assertTrue(any("第 3 / 3 轮" in msg for msg in self.messages))

    def freeze(self, i):
        day = DAYS[i]
        meta = dict(
            complete=True,
            version="test",
            strategies=[A, B],
            minScore=75,
            scored=2,
            weights={"形态": 100},
            growth=True,
            tech=True,
            universe=dict.fromkeys(CODES, "scored"),
        )
        rows = [
            dict(
                code=code,
                name=code,
                time=day + " 15:00:00",
                price=10,
                strategy=s,
                score=90,
                status="条件满足",
                available=True,
                picked=j == k,
                parts={"形态": 90},
                weights=meta["weights"],
                coverage=100,
                trigger="归档",
                reasons=[],
                risks=[],
            )
            for j, code in enumerate(CODES)
            for k, s in enumerate([A, B])
        ]
        self.assertTrue(journal15.freeze(self.db, day, rows, meta))

    def prices(self, future=0.5):
        for code, direction in zip(CODES, [1, -1]):
            prices = [10, 10, 10 + direction * 0.5, 10, 10, 10, 10 - direction * future, 10]
            self.c.db.save_bars(
                code,
                [
                    dict(date=d, open=v, high=v, low=v, close=v, volume=1_000_000)
                    for d, v in zip(DAYS, prices)
                ],
            )

    def journal_params(self):
        return self.params(
            source="journal",
            pool="archive",
            strategies=[B, C, A],
            trainPct=50,
            start=DAYS[0],
            end=DAYS[-1],
            maxPositions=1,
            holdingDays=1,
            capital=10000,
            costs=dict.fromkeys(execution16.DEFAULT_COSTS, 0),
        )

    def test_winner_and_rank_use_training_only_even_if_test_leader_changes(self):
        self.prices()
        for i in (0, 3, 4):
            self.freeze(i)
        p = self.journal_params()
        with patch.object(multi15, "evaluate", side_effect=AssertionError("不可重算归档")):
            result = self.compute(p)
        fold = result["folds"][0]
        self.assertEqual(fold["winner"], A)
        self.assertEqual([(r["strategy"], r["rank"]) for r in fold["rows"]], [(A, 1), (B, 2), (C, None)])
        a, b, _ = fold["rows"]
        self.assertEqual((a["train"]["totalReturn"], b["train"]["totalReturn"]), (5, -5))
        self.assertEqual((a["test"]["totalReturn"], b["test"]["totalReturn"]), (-5, 5))
        self.assertEqual((a["train"]["lastSignals"], a["test"]["filled"]), (1, 2))
        self.assertEqual(a["test"]["line"], [0, 0, -5, -5])
        summary = result["summary"]
        self.assertEqual(
            (summary["meanReturn"], summary["worstDrawdown"], summary["trades"]), (-5, 5, 1)
        )
        self.prices(future=-0.7)
        changed = self.compute(p)["folds"][0]
        self.assertEqual(changed["winner"], A)
        self.assertEqual([r["train"] for r in changed["rows"]], [r["train"] for r in fold["rows"]])
        self.assertEqual(changed["rows"][0]["test"]["totalReturn"], 7)

    def test_expansion_selects_again_only_after_preceding_closes(self):
        self.prices(future=0)
        for code, sign in zip(CODES, [-1, 1]):
            for i, move in ((5, 0.8), (7, 0.4)):
                close = 10 + move * sign
                self.c.db.save_bars(
                    code,
                    [
                        dict(
                            date=DAYS[i],
                            open=10,
                            high=max(10, close),
                            low=min(10, close),
                            close=close,
                            volume=1_000_000,
                        )
                    ],
                )
        self.freeze(4)
        self.freeze(6)
        p = dict(self.journal_params(), folds=2)
        # 首轮训练无任何档案，即使验证得分最高也不能倒选。
        r = self.compute(p)
        first, second = r["folds"]
        self.assertIsNone(first["winner"])
        self.assertTrue(all(row["rank"] is None for row in first["rows"]))
        self.assertIn("0 / 4 个交易日有档案", "".join(first["rows"][0]["train"]["warnings"]))
        self.assertEqual(second["winner"], B)
        self.assertEqual((r["summary"]["selectedFolds"], r["summary"]["meanReturn"]), (1, 4))
        # 补入首轮前段档案后，第一轮选甲。下一轮扩展到第六日收盘才改选乙。
        self.freeze(0)
        r = self.compute(p)
        first, second = r["folds"]
        self.assertEqual([first["winner"], second["winner"]], [A, B])
        self.assertEqual(first["rows"][0]["test"]["line"], [0, -8])
        self.assertEqual(second["rows"][0]["test"]["line"], [0, 4])
        self.assertEqual(second["rows"][0]["train"]["openCount"], 1)
        self.assertEqual(second["rows"][0]["test"]["filled"], 1)
        self.assertEqual((r["summary"]["meanReturn"], r["summary"]["positiveFolds"]), (-2, 1))
        self.assertEqual(r["summary"]["worstDrawdown"], 8)

    def test_today_is_admitted_at_close_only(self):
        values = dict(start=DAYS[0], end=DAYS[-1], strategies=[A])
        before = datetime(2025, 8, 20, 14, 59, 59)
        closed = datetime(2025, 8, 20, 15, 0, 0)
        with patch("radar.backtest.daily.now", return_value=before), self.assertRaises(ValueError):
            self.params(**values)
        with patch("radar.backtest.daily.now", return_value=closed), patch("radar.base.timing.now", return_value=closed):
            p = self.params(**values)
            self.assertEqual(self.compute(p)["folds"][-1]["test"]["end"], DAYS[-1])
        with (
            patch("radar.base.timing.now", return_value=before),
            self.assertRaisesRegex(ValueError, "尚未收盘"),
        ):
            self.compute(p)

    def test_no_carry_across_boundary_and_no_lookahead_when_no_training_fill(self):
        self.prices()
        self.freeze(3)
        self.freeze(4)
        result = self.compute(self.journal_params())
        fold = result["folds"][0]
        self.assertIsNone(fold["winner"])
        self.assertIsNone(result["summary"]["meanReturn"])
        self.assertIsNone(result["summary"]["worstDrawdown"])
        self.assertTrue(all(r["rank"] is None for r in fold["rows"]))
        self.assertIn("末日", fold["rows"][0]["train"]["warnings"][0])
        self.assertEqual(fold["rows"][0]["test"]["line"], [0, 0, -5, -5])
        self.assertTrue(result["summary"]["insufficient"])

    def test_missing_benchmark_and_execution_keep_cash_and_calendar(self):
        self.prices()
        self.freeze(0)
        self.freeze(4)
        with self.db:
            self.db.executemany(
                "DELETE FROM bars WHERE code=? AND date=?",
                [
                    ("sh000300", DAYS[4]),
                    (CODES[0], DAYS[5]),
                ],
            )
        r = self.compute(self.journal_params())
        m = r["folds"][0]["rows"][0]["test"]
        self.assertEqual((m["filled"], m["rejected"], m["totalReturn"]), (0, 1, 0))
        self.assertEqual(m["benchmarkLine"], [None] * 4)
        self.assertIn("缺失", m["warnings"][0])
        self.assertEqual(r["info"]["journalDays"], 2)
        self.assertEqual(r["info"]["missingBars"], 1)
        s = r["summary"]
        self.assertEqual((s["meanReturn"], s["meanExcess"], s["benchmarkFolds"]), (0, None, 0))
        self.assertEqual((s["activeFolds"], s["selectedFolds"]), (0, 1))

    def test_snapshot_csv_atomic_replace_and_mode_isolation(self):
        self.prices()
        for i in (0, 4):
            self.freeze(i)
        p = self.journal_params()
        r = self.compute(p)
        key = validation20.save(self.db, p, r)
        first = validation20.report(self.db, key)
        self.prices(future=-0.7)
        validation20.save(self.db, p, self.compute(p))
        self.assertEqual([x["meanReturn"] for x in validation20.recent(self.db)], [7, -5])
        self.assertEqual(validation20.report(self.db, key), first)
        for missing in (None, True, -1, 1.2, 2**63, "1x", 111):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                validation20.report(self.db, missing)
        self.assertEqual(lab16.recent_runs(self.db), [])
        path = self.path.with_name("样本外验证.csv")
        validation20.export_csv(self.db, key, path)
        with path.open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), 6)
        self.assertEqual([row["区间"] for row in rows[:2]], ["训练", "验证"])
        self.assertEqual([row["训练入选"] for row in rows[:3]], ["是", "是", "否"])
        self.assertEqual(float(rows[1]["收益率（%）"]), -5)
        old = path.read_bytes()
        with patch("radar.backtest.validation.os.replace", side_effect=OSError), self.assertRaises(OSError):
            validation20.export_csv(self.db, key, path)
        self.assertEqual(path.read_bytes(), old)
        with self.assertRaises(ValueError):
            validation20.export_csv(self.db, key, self.path)
        self.c.switch("live")
        validation20.setup(self.c.db.connection)
        self.assertEqual(validation20.recent(self.c.db.connection), [])
        with self.assertRaises(ValueError):
            validation20.report(self.c.db.connection, key)
        self.c.switch("demo")
        self.assertEqual(validation20.report(self.c.db.connection, key), first)

    def test_cancellation_and_partial_results_leave_no_history(self):
        p = self.params(folds=2, strategies=[A, B], start=DAYS[0], end=DAYS[-1], trainPct=50)
        for phase in ("逐日重算", "训练", "验证"):
            self.cancel.clear()
            with self.subTest(phase=phase), self.assertRaises(InterruptedError):
                validation20.compute(
                    self.path, p, self.cancel, lambda msg: self.cancel.set() if phase in msg else None
                )
        self.cancel.clear()
        result = self.compute(p)
        bad = deepcopy(result)
        bad["folds"][0]["rows"].pop()
        for partial in ({}, bad, dict(result, folds=result["folds"][:1])):
            with self.assertRaises(ValueError):
                validation20.save(self.db, p, partial)
        self.assertEqual(validation20.recent(self.db), [])


if __name__ == "__main__":
    unittest.main()
