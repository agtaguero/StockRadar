"""自选、持仓、峰值和变更记录共用调用方事务。全程只操作内存中的合成资料。"""

import unittest
from collections import Counter
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from radar.base import database as sql41
from radar.base import timing
from radar.market import store
from radar.portfolio import manual_entries as entries50
from radar.portfolio import plans as plan19
from radar.portfolio import risk as risk19
from radar.portfolio import workspace as cockpit35

A, B, OTHER = "600000", "600001", "000001"
NOW = datetime(2025, 3, 7, 10)
STAMP = str(NOW)
DAY = STAMP[:10]


class PositionWrites(unittest.TestCase):
    def setUp(self):
        self.library = store.Store(":memory:")
        self.addCleanup(self.library.close)
        self.db = self.library.connection
        cockpit35.setup(self.db)
        plan19.setup(self.db)
        self.core = SimpleNamespace(mode="live", db=self.library, q={}, market_info={}, revision15=0)
        self.desk = SimpleNamespace(
            db=self.db,
            b=SimpleNamespace(core=self.core),
            simulated=False,
            indexed={A: ("甲",), B: ("乙",)},
        )
        clock = patch.object(timing, "now", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)

    def peaks(self):
        return (
            dict(self.db.execute("SELECT code,price FROM peaks19")),
            dict(self.db.execute("SELECT owner,day FROM peak_days42")),
        )

    def observe(self):
        self.core.q[A] = dict(code=A, price=12, prev=11, time=STAMP, volume=100)
        with self.db:
            result = risk19.Account(self.core, 0, self.db).evaluate([], detailed=False)
        self.assertEqual(result["positions"][0]["peak"], 12)

    def insert(self, data, selected):
        batch = entries50.Batch()
        view = batch.preview(self.desk, data)
        verified = [r["code"] for r in view["rows"] if r["status"] == "verify"]
        return batch.insert(
            self.desk, dict(data, selected=selected, verified=verified, token=view["token"])
        )

    def test_edit_and_delete_only_reset_the_changed_lot(self):
        self.library.position(A, 9, 100, stamp=STAMP)
        self.observe()
        self.library.position(A, 9, 100, stamp=STAMP)
        with self.assertRaises(ValueError):
            self.library.position(A, -1, 100, stamp=STAMP)
        self.assertEqual(self.peaks(), ({A: 1200}, {"position:" + A: DAY}))
        for cost, qty in [(9.5, 100), (9.5, 200), (0, 0)]:
            self.library.position(A, cost, qty, stamp=STAMP)
            self.assertEqual(self.peaks(), ({}, {}))
            if qty:
                self.observe()
        self.assertEqual(
            list(map(tuple, self.db.execute("SELECT old,qty,cost FROM change35 ORDER BY id"))),
            [(0, 100, 9), (100, 100, 9.5), (100, 200, 9.5), (200, 0, 0)],
        )

    def test_selective_import_keeps_the_outer_rollback(self):
        self.library.watch(A, "自选", "原记录")
        self.library.position(A, 9, 100)
        self.observe()
        self.db.execute("BEGIN IMMEDIATE")
        writes = store.StagedWrites(self.db)
        store.write_watch(writes, A, "重点关注", "更新")
        store.write_position(writes, A, 10, 500, stamp=STAMP)
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.peaks(), ({}, {}))
        self.db.rollback()
        self.assertEqual(self.peaks(), ({A: 1200}, {"position:" + A: DAY}))
        self.assertEqual(self.db.execute("SELECT note FROM watch").fetchone()[0], "原记录")
        self.assertEqual(self.db.execute("SELECT cost,qty FROM positions").fetchone()[:], (9, 100))
        self.assertIsNone(self.db.execute("SELECT 1 FROM change35").fetchone())

    def test_rule_day_is_seeded_once_and_independent_of_the_position(self):
        self.library.position(A, 9, 100)
        self.observe()
        self.library.rule(A, "drawdown", 8, initial_price=12, initial_time=STAMP)
        rule = self.db.execute("SELECT id FROM rules").fetchone()[0]
        key = "rule:" + str(rule)
        later = "2025-03-10 10:00:00"
        self.library.rule(A, "drawdown", 7, initial_price=11, initial_time=later)
        self.assertEqual(self.peaks()[1][key], DAY)
        self.library.evaluate([dict(code=A, time=later, price=12, prev=12, volume=100)])
        self.assertEqual(self.peaks()[1][key], later[:10])
        self.library.rule(A, "above", 15, rule_id=rule)
        self.assertNotIn(key, self.peaks()[1])
        self.library.rule(A, "drawdown", 5, rule_id=rule, initial_price=11, initial_time=later)
        self.assertEqual(self.peaks()[1][key], later[:10])
        self.library.delete_rule(rule)
        self.assertEqual(self.peaks(), ({A: 1200}, {"position:" + A: DAY}))

    def test_batch_conflict_never_overwrites_and_rolls_back_the_first_row(self):
        cases = [
            ("watch", dict(kind="watch", group="自选", raw=f"{A} {B}"), f"'{B}','黑名单',''"),
            ("positions", dict(kind="position", raw=f"{A} 9 100\n{B} 10 200"), f"'{B}',8,300"),
        ]
        for table, data, values in cases:
            with self.subTest(table=table):
                self.db.execute(
                    f"""CREATE TEMP TRIGGER conflict_{table} AFTER INSERT ON {table} WHEN NEW.code='{A}'
                        BEGIN INSERT INTO {table} VALUES({values}); END"""
                )
                with self.assertRaises(sql41.IntegrityError):
                    self.insert(data, [B, A])
                self.assertFalse(self.db.in_transaction)
                self.assertIsNone(self.db.execute(f"SELECT 1 FROM {table}").fetchone())
        self.assertEqual(self.core.revision15, 0)
        self.assertIsNone(self.db.execute("SELECT 1 FROM change35").fetchone())

    def test_failed_batch_history_restores_peak_and_day(self):
        with self.db:
            self.db.execute("INSERT INTO peaks19 VALUES(?,1200)", (A,))
            self.db.execute("INSERT INTO peak_days42 VALUES(?,?)", ("position:" + A, DAY))
            self.db.execute(
                """CREATE TEMP TRIGGER fail_history BEFORE INSERT ON change35
                    BEGIN SELECT RAISE(ABORT,'history failed'); END"""
            )
        with self.assertRaisesRegex(sql41.DatabaseError, "history failed"):
            self.insert(dict(kind="position", raw=f"{A} 9 100"), [A])
        self.assertEqual(self.peaks(), ({A: 1200}, {"position:" + A: DAY}))
        self.assertIsNone(self.db.execute("SELECT 1 FROM positions").fetchone())

    def test_full_batch_keeps_source_order_and_only_resets_selected_peaks(self):
        codes = [f"{p}{n:03}" for p in ("600", "601", "603", "605", "300", "301") for n in range(1000)]
        with self.db:
            for code in (A, B, OTHER):
                self.db.execute("INSERT INTO peaks19 VALUES(?,1200)", (code,))
                self.db.execute("INSERT INTO peak_days42 VALUES(?,?)", ("position:" + code, DAY))
        counts = Counter()
        self.db.set_trace_callback(lambda sql: counts.update([sql.split()[0].upper()]))
        try:
            data = dict(kind="position", raw="\n".join(f"{c} 9.123456 100" for c in codes))
            self.assertEqual(self.insert(data, codes[::-1]), set(codes))
        finally:
            self.db.set_trace_callback(None)
        self.assertEqual(counts["COMMIT"], 1)
        self.assertLessEqual(counts["SELECT"], 4)
        self.assertEqual(self.peaks(), ({OTHER: 1200}, {"position:" + OTHER: DAY}))
        self.assertEqual(
            [r[0] for r in self.db.execute("SELECT code FROM positions ORDER BY rowid")], codes
        )
        self.assertEqual([r[0] for r in self.db.execute("SELECT code FROM change35 ORDER BY id")], codes)
        self.assertEqual(
            list(map(tuple, self.db.execute("SELECT DISTINCT time,old,qty,cost FROM change35"))),
            [(STAMP, 0, 100, 9.123456)],
        )
