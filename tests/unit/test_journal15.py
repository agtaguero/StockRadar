"""Offline multi-strategy close-day publication, isolation and bounded reads."""

import json
import sqlite3
import tempfile
import unittest
import zlib
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from radar.strategy import classic_archive, ranking_archive

DAY = "2025-12-17"
STRATEGIES = [
    "放量突破",
    "首板突破",
    "强势股回调",
    "缩量洗盘",
    "板块龙头",
    "竞价异动",
    "MA20 回踩",
    "多头排列",
    "平台突破",
    "趋势反转",
    "周线趋势",
    "相对强度",
]


def metadata(codes):
    return dict(
        version="sr-1.5",
        complete=True,
        universe=dict.fromkeys(codes, "scored"),
        scored=len(codes),
        strategies=STRATEGIES.copy(),
        weights={"技术形态": 28, "量价关系": 22, "趋势强度": 22, "板块强度": 17, "市场情绪": 11},
        minScore=75,
        selection="按评分从高到低筛选",
        growth=True,
        tech=False,
        blocked=["600999"],
    )


def signals(meta, day=DAY):
    for code, state in meta["universe"].items():
        if state != "scored":
            continue
        n = int(code)
        price = 9 + n % 30000 / 100
        for i, strategy in enumerate(meta["strategies"]):
            score = (n + i * 19) % 101 if i != 5 else None
            status = ("条件满足", "等待确认", "风险升高", "持续观察")[i % 4] if i != 5 else "数据不足"
            yield dict(
                code=code,
                name=f"测试{code}",
                price=price,
                time=day + " 15:00:00",
                style="短线" if i < 6 else "波段",
                strategy=strategy,
                score=score,
                status=status,
                risk="—" if score is None else "中",
                available=score is not None,
                picked=status == "条件满足" and score >= meta["minScore"],
                matched=status == "条件满足",
                parts={
                    "技术形态": score,
                    "量价关系": score,
                    "趋势强度": 75,
                    "板块强度": None,
                    "市场情绪": 67,
                },
                weights=meta["weights"].copy(),
                coverage=83 if score is not None else 33,
                trigger=f"{strategy}突破前 20 日高点 {price:.2f} 元" if score is not None else "",
                reasons=[f"收盘价 {price:.2f} 元\n同日样本 {n % 5200} 只"] if score is not None else [],
                missing="缺少竞价成交价量" if score is None else "",
                risks=["当日样本较少"],
                sector="银行",
                sectorCount=2,
                sectorChange=None,
                moodCount=58,
                support=round(price * 0.95, 2),
                resistance=round(price * 1.04, 2),
                stop=round(price * 0.9, 2),
                rr=None,
                extra={"当日依据": [code, "<测试>", 0]},
            )


class JournalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "journal.db"
        self.db = self.connect()
        ranking_archive.setup(self.db)
        self.meta = metadata(["000001", "000002", "000201", "600001", "600102"])
        self.meta["universe"].update(
            {"600997": "suspended", "600998": "short", "600999": "excluded", "600996": "filtered"}
        )
        self.rows = list(signals(self.meta))

    def connect(self):
        db = sqlite3.connect(self.path, timeout=0.1)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        self.addCleanup(db.close)
        return db

    def freeze(self):
        return ranking_archive.freeze(self.db, DAY, iter(self.rows), self.meta)

    def query(self, **filters):
        return ranking_archive.query(self.db, filters)

    def test_preserves_all_signals_scope_and_frozen_rules(self):
        classic_archive.setup(self.db)
        self.assertEqual(self.query()["dates"], [])
        before = deepcopy(self.meta)
        self.assertTrue(self.freeze())
        self.assertEqual(before, self.meta)
        self.assertTrue(ranking_archive.exists(self.db, DAY))
        self.assertFalse(classic_archive.query(self.db)["dates"])
        page = self.query()
        day = page["day"]
        for field in self.meta.keys() - {"universe"}:
            self.assertEqual(self.meta[field], day[field])
        self.assertNotIn("universe", day)
        self.assertEqual(day["total"], sum(day["scope"].values()))
        self.assertEqual(day["total"], len(self.meta["universe"]))
        self.assertEqual(day["signals"], len(self.rows))
        self.assertEqual(day["picked"], sum(s["picked"] for s in self.rows))
        self.assertEqual(day["available"], sum(s["available"] for s in self.rows))
        self.assertEqual(day["states"]["数据不足"], self.meta["scored"])
        for code, state in self.meta["universe"].items():
            result = self.query(code=code)
            self.assertEqual(result["member"], state)
            self.assertEqual(result["total"], 12 if state == "scored" else 0)
        self.assertIsNone(self.query(code="999999")["member"])
        actual = [s for n in range(1, page["pages"] + 1) for s in self.query(page=n)["rows"]]
        expected = sorted(
            self.rows,
            key=lambda s: (
                not s["picked"],
                -(s["score"] if s["score"] is not None else -1),
                s["code"],
                STRATEGIES.index(s["strategy"]),
            ),
        )
        self.assertEqual(actual, expected)
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())
        json.dumps(page, allow_nan=False)

    def test_repeat_and_reopen_preserve_original_without_consuming_iterator(self):
        self.freeze()
        before = self.query()
        self.meta.update(minScore=0, blocked=[])
        self.meta["weights"].clear()
        self.rows[0]["price"] = 999
        unopened = iter(self.rows)
        self.assertFalse(ranking_archive.freeze(self.db, DAY, unopened, self.meta))
        self.assertEqual(next(unopened)["price"], 999)
        self.db.close()
        self.db = self.connect()
        ranking_archive.setup(self.db)
        self.assertEqual(self.query(), before)

    def test_legacy_day_neither_generates_nor_blocks_a_new_journal(self):
        classic_archive.setup(self.db)
        legacy = dict(date=DAY, picks=[], total=4, scored=0, minScore=80)
        with self.db:
            self.db.execute("INSERT INTO reports VALUES (?,?)", (DAY, json.dumps(legacy)))
        original = classic_archive.query(self.db)
        ranking_archive.setup(self.db)
        self.assertEqual(self.query()["dates"], [])
        self.assertTrue(self.freeze())
        self.assertEqual(classic_archive.query(self.db), original)
        self.assertEqual(self.query()["day"]["version"], self.meta["version"])

    def test_concurrent_publisher_claims_date_during_generation(self):
        other = self.connect()
        first = dict(self.meta, version="first")

        def delayed():
            yield self.rows[0]
            self.assertTrue(ranking_archive.freeze(other, DAY, self.rows, first))
            yield from self.rows[1:]

        self.assertFalse(ranking_archive.freeze(self.db, DAY, delayed(), self.meta))
        self.assertEqual(self.query()["day"]["version"], "first")
        self.assertEqual(self.query()["total"], len(self.rows))

    def test_failed_publication_rolls_back_only_this_savepoint(self):
        self.db.execute("""CREATE TRIGGER interrupt BEFORE INSERT ON journal15_signals
            WHEN NEW.seq=38 BEGIN SELECT RAISE(ABORT, 'write failed'); END""")
        self.db.execute("CREATE TABLE other_work (value INTEGER)")
        self.db.execute("INSERT INTO other_work VALUES (1)")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "write failed"):
            self.freeze()
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.db.execute("SELECT value FROM other_work").fetchone()[0], 1)
        for table in ("days", "members", "blocks", "signals"):
            self.assertIsNone(self.db.execute(f"SELECT 1 FROM journal15_{table}").fetchone())
        self.db.execute("DROP TRIGGER interrupt")
        self.assertTrue(self.freeze())
        self.db.rollback()
        self.assertFalse(ranking_archive.exists(self.db, DAY))
        self.db.execute("DROP TRIGGER interrupt")
        self.assertTrue(self.freeze())

    def test_rejects_partial_or_inconsistent_scans(self):
        for changes in (
            {"complete": False},
            {"status": "partial"},
            {"failed": 1},
            {"done": 1},
            {"listed": False},
            {"date": "2025-12-18"},
            {"scored": 1},
            {"universe": {**self.meta["universe"], "600999": "pending"}},
            {"strategies": STRATEGIES + [STRATEGIES[0]]},
            {"weights": {"技术形态": 100}},
        ):
            with (
                self.subTest(changes=changes),
                patch.dict(self.meta, changes),
                self.assertRaises(ValueError),
            ):
                self.freeze()
        for day in ("2025-12-20", "2025-10-01", "2025-12-18"):
            with self.subTest(day=day), self.assertRaises(ValueError):
                ranking_archive.freeze(self.db, day, self.rows, self.meta)
        for changes in (
            {"score": 101},
            {"score": True},
            {"score": None},
            {"price": 0},
            {"price": float("nan")},
            {"time": DAY + " 14:59:59"},
            {"time": DAY + " 15:00:00+08:00"},
            {"strategy": "未知"},
            {"code": "600999"},
            {"status": "数据不足"},
            {"parts": {}},
            {"coverage": 42},
            {"trigger": None},
            {"threshold": 76},
            {"picked": "false"},
            {"rr": float("inf")},
        ):
            with (
                self.subTest(changes=changes),
                patch.dict(self.rows[0], changes),
                self.assertRaises(ValueError),
            ):
                self.freeze()
        with patch.dict(self.rows[5], {"picked": True}), self.assertRaises(ValueError):
            self.freeze()
        with patch.dict(self.rows[1], {"price": 990}), self.assertRaises(ValueError):
            self.freeze()
        for rows in (self.rows[:-1], self.rows[:-1] + self.rows[:1]):
            with self.assertRaises(ValueError):
                ranking_archive.freeze(self.db, DAY, rows, self.meta)
        self.assertFalse(ranking_archive.exists(self.db, DAY))

    def test_newest_date_zero_scored_and_empty_results(self):
        self.freeze()
        day = "2025-12-18"
        empty = dict(self.meta, scored=0, universe={"600997": "suspended"})
        self.assertTrue(ranking_archive.freeze(self.db, day, [], empty))
        page = self.query(page=8)
        self.assertEqual(page["dates"], [day, DAY])
        self.assertEqual(page["day"]["date"], day)
        self.assertEqual(page["total"], 0)
        self.assertEqual(page["filters"]["page"], 1)
        self.assertEqual(self.query(code="600997")["member"], "suspended")
        self.assertEqual(self.query(date=DAY)["total"], len(self.rows))
        self.assertIsNone(self.query(date="2025-12-10")["day"])

    def test_filter_combinations_and_input_limits(self):
        self.freeze()
        self.assertEqual(self.query(code="0000")["total"], 24)
        self.assertEqual(self.query(code="6")["total"], 24)
        self.assertEqual(self.query(strategy="竞价异动", picked=False)["total"], self.meta["scored"])
        self.assertEqual(self.query(status="数据不足", picked=True)["total"], 0)
        selected = next(s for s in self.rows if s["picked"])
        params = {k: selected[k] for k in ("strategy", "status", "code", "picked")}
        self.assertEqual(self.query(**params)["rows"], [selected])
        self.assertFalse(self.query(strategy="x' OR 1=1--")["rows"])
        self.assertFalse(self.query(status="未知")["rows"])
        self.assertEqual(self.query(pageSize=500)["filters"]["pageSize"], 50)
        self.assertEqual(self.query(page=1000)["filters"]["page"], 3)
        for filters in ({"code": "600%"}, {"code": "0000001"}, {"picked": "yes"}):
            with self.assertRaises(ValueError):
                self.query(**filters)

    def test_large_scan_bounds_page_reads_and_disk_growth(self):
        codes = [
            f"{prefix}{n:03d}"
            for prefix in ("000", "001", "002", "003", "600", "601", "603", "605")
            for n in range(1, 651)
        ]
        meta = metadata(codes)
        self.assertTrue(ranking_archive.freeze(self.db, DAY, signals(meta), meta))
        self.assertLess(self.path.stat().st_size, 16 * 1024**2)
        with (
            patch("radar.strategy.ranking_archive.json.loads", wraps=json.loads) as loads,
            patch("radar.strategy.ranking_archive.zlib.decompress", wraps=zlib.decompress) as unpack,
        ):
            last = self.query(page=100000)
        self.assertEqual(last["pages"], 2496)
        self.assertEqual(last["total"], 62400)
        self.assertEqual(len(last["rows"]), 25)
        self.assertEqual(loads.call_count, 26)
        self.assertLessEqual(unpack.call_count, 25)
        self.assertTrue(all(s["score"] is None for s in last["rows"]))
        self.assertEqual(self.query(code="600", strategy="放量突破")["total"], 650)
        self.assertEqual(self.query(code="000001")["total"], 12)


if __name__ == "__main__":
    unittest.main()
