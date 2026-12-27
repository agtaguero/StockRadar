"""Spreadsheet migration is an append-only operation, even if other work changes a row."""

import secrets
import unittest
from unittest.mock import patch

from radar.app import core
from radar.base import database
from radar.market import snapshots
from radar.portfolio import manual_entries
from tests.unit import test_daily50 as daily
from tests.unit.test_daily50 import D, P, S, quote, snapshot


class Parsing(unittest.TestCase):
    def test_watch_codes(self):
        rows, _ = manual_entries._table(
            "000001，600519\t600036\n300002;688001\n600011.SH 000010.SZ\nsh600123 sz.000012", False
        )
        self.assertEqual(
            [r["code"] for r in rows],
            [P, S, "600036", "300002", "688001", "600011", "000010", "600123", "000012"],
        )
        for c in [
            False,
            "6005190",
            "1",
            "00001",
            "sh000001",
            "600519.SZ",
            "sh600519.SH",
            "sh000300",
            "１１１１１１",
            "920001",
            "='600519'",
            "1E10",
            "6000O0",
            "600519\t12.08\t100",
            "000001\t未核对",
        ]:
            if c is False:
                with self.assertRaises(ValueError):
                    manual_entries._table(c, False)
            else:
                self.assertIn("error", manual_entries._table(c, False)[0][0], c)

    def test_lot_and_aliases(self):
        r, _ = manual_entries._table("000001\t1,002.5\t15,600", True)
        self.assertEqual(r[0], dict(line=1, code=P, cost=1002.5, qty=15600))
        r, _ = manual_entries._table('sh600519,123.456789,"1,000.00"\r\n000001,0.0001,1', True)
        self.assertEqual(
            r,
            [dict(line=1, code=S, cost=123.456789, qty=1000), dict(line=2, code=P, cost=0.0001, qty=1)],
        )
        for cost, qty in [
            ("-1", "20"),
            ("1E6", "20"),
            ("inf", "20"),
            ("NaN", "10"),
            ("1", "0"),
            ("1", "1,2,3"),
            ("1,2", "10"),
            ("1", "1.2"),
            ("1.24567899", "10"),
            ("1", "-10"),
            ("0", "10"),
            ("=4*100", "2"),
            ("1", "1000000001"),
        ]:
            self.assertIn("error", manual_entries._table(f"{P}\t{cost}\t{qty}", True)[0][0])

    def test_headers_separators_and_bounds(self):
        rows, n = manual_entries._table(
            '\ufeff持仓股数(股),证券简称,证券代码,可用数量,成本价（元/股）\r\n"2,000",贵州茅台,600519,600,1500.123\r\n',
            True,
        )
        self.assertEqual(rows, [dict(line=2, code=S, cost=1500.123, qty=2000, sourceName="贵州茅台")])
        self.assertEqual(n, 1)
        rows, n = manual_entries._table('代码,备注,每股成本\n600519,"a,b""c",13\n000001,"",20', False)
        self.assertEqual([r["note"] for r in rows], ['a,b"c', ""])
        self.assertEqual(n, 1)
        for t in [
            "持仓数量 证券代码 总成本\n200 600519 20000",
            "证券代码 数量 股数 成本\n000001 400 500 1",
            "",
            "代码,成本,数量",
            "代码\x00,成本,数量\n,,,,",
            "1" * 400001,
            "600519 " * 6001,
            "600519\n" * 6001,
        ]:
            with self.assertRaises(ValueError):
                manual_entries._table(t, True if not t.startswith("600519") else False)


class Batch(unittest.TestCase):
    launch = daily.App.launch
    finish = daily.App.finish

    def setUp(self):
        daily.App.setUp(self)
        self.d.indexed = snapshots.index(dict(names={P: "平安银行", S: "贵州茅台"}), {})
        clock = patch.object(core, "now", return_value=D)
        clock.start()
        self.addCleanup(clock.stop)

    def preview(self, x):
        return self.d.request("previewPersonal50", x)

    def insert(self, x, data, selected, verified=None):
        return self.d.request(
            "insertPersonal50", dict(x, token=data["token"], selected=selected, verified=verified or [])
        )

    def test_watch(self):
        self.core.db.watch("600000", "黑名单", "例外")
        self.core.db.watch(P, "自选", "原记录")
        x = dict(
            kind="watch",
            group="等待回调",
            raw="证券代码\t股票名称\t我的笔记\n600000\t浦发银行\t-\n000001\t平安银行\t旧备注\n600519\t贵州茅台\t观察\n600036\t招商银行\t关注\n300001\t例\tA\n300001\t例\tB",
        )
        view = self.preview(x)
        self.assertEqual(
            [r["status"] for r in view["rows"]], ["skip", "skip", "ready", "verify", "skip", "skip"]
        )
        for group in ["黑名单", "", "forged"]:
            with self.assertRaises(ValueError):
                self.preview(dict(x, group=group))
        for sel in [[], [S, S], [P], ["600000"], ["300001"], ["600036"], ["600999"], [1], S, None]:
            with self.assertRaises(ValueError):
                self.insert(x, self.preview(x), sel)
        r = self.insert(x, self.preview(x), [S])
        self.assertEqual(r["added"], 1)
        self.assertFalse(self.core.q)
        self.assertFalse(self.b.jobs)
        self.assertEqual(
            set(map(tuple, self.db.execute("SELECT code,group_name,note FROM watch"))),
            {("600000", "黑名单", "例外"), (P, "自选", "原记录"), (S, "等待回调", "观察")},
        )
        self.assertEqual(self.preview(x)["rows"][2]["status"], "skip")

    def test_holdings(self):
        self.core.db.watch(P, "重点关注", "计划")
        self.core.db.watch("600011", "黑名单", "计划")
        self.core.db.position("600036", 12, 300)
        x = dict(
            kind="position",
            raw="代码,成本价,股数,名称\n000001,10.23,200,错误\n600519,99.3,500,贵州茅台\n600036,10,200,示例\n600011,50,100,示例\n600033,10,100,未知",
        )
        view = self.preview(x)
        self.assertEqual(
            [r["status"] for r in view["rows"]], ["verify", "ready", "skip", "skip", "verify"]
        )
        with self.assertRaises(ValueError):
            self.insert(x, view, [S, P])
        view = self.preview(x)
        self.d.frame = snapshot(quote(P, name="平安银行"), quote(S, name="贵州茅台"))
        out = self.insert(x, view, [S, P], [P])
        self.assertEqual(out["added"], 2)
        self.assertEqual(set(self.core.q), {P, S})
        self.assertEqual(
            set(map(tuple, self.db.execute("SELECT code,cost,qty FROM positions"))),
            {(S, 99.3, 500), (P, 10.23, 200), ("600036", 12, 300)},
        )
        self.assertEqual(
            set(map(tuple, self.db.execute("SELECT time,code,old,qty FROM change35"))),
            {(str(D), S, 0, 500), (str(D), P, 0, 200)},
        )
        self.assertEqual(
            self.db.execute("SELECT note FROM watch WHERE code=?", (P,)).fetchone()[0], "计划"
        )
        with self.assertRaises(ValueError):
            self.insert(x, view, [P], [P])
        self.assertFalse(self.b.jobs)

    def test_change_group_data_names_library_timeout_and_detach(self):
        x = dict(kind="watch", raw=P, group="自选")
        for altered in (dict(x, group="重点关注"), dict(x, raw=S)):
            with self.assertRaisesRegex(ValueError, "预览已失效"):
                self.insert(altered, self.preview(x), [P])
        view = self.preview(x)
        self.d.indexed[P] = ("名称变动", "", "")
        with self.assertRaisesRegex(ValueError, "预览已失效"):
            self.insert(x, view, [P])
        view = self.preview(x)
        self.d.detach()
        self.d.attach()
        with self.assertRaisesRegex(ValueError, "预览已失效"):
            self.insert(x, view, [P])
        view = self.preview(x)
        with (
            patch.object(manual_entries.time, "monotonic", return_value=1e15),
            self.assertRaisesRegex(ValueError, "预览已失效"),
        ):
            self.insert(x, view, [P])
        self.assertFalse(self.db.execute("SELECT * FROM watch").fetchall())
        view = self.preview(x)
        self.core.switch("demo")
        self.addCleanup(self.core.db.close)
        with self.assertRaisesRegex(ValueError, "预览已失效"):
            self.insert(x, view, [P])
        self.assertEqual(self.preview(dict(x, raw="600998"))["rows"][0]["status"], "skip")

    def test_concurrent_change_and_all_or_nothing(self):
        x = dict(kind="position", raw=f"{S} 88.1 500\n{P} 10.2 200")
        view = self.preview(x)
        self.core.db.position(P, 1, 22)
        with self.assertRaisesRegex(ValueError, "预览已失效"):
            self.insert(x, view, [P, S])
        self.assertEqual(
            list(map(tuple, self.db.execute("SELECT code,cost,qty FROM positions"))), [(P, 1, 22)]
        )
        self.core.db.position(P, 0, 0)
        with self.db:
            self.db.execute(
                "CREATE TEMP TRIGGER fail BEFORE INSERT ON change35 WHEN NEW.code='000001' BEGIN SELECT RAISE(ABORT,'simulated failure'); END"
            )
        with self.assertRaisesRegex(database.DatabaseError, "simulated failure"):
            self.insert(x, self.preview(x), [P, S])
        for table in ["positions", "change35"]:
            self.assertFalse(self.db.execute("SELECT * FROM " + table).fetchall())
        self.assertFalse(self.db.in_transaction)

    def test_many_marks_reuse_initials_and_filter_the_conflicting_tick(self):
        codes = [str(600000 + i) for i in range(50)]
        self.d.frame = snapshot(*(quote(c, name="示例股票") for c in codes))
        self.d.indexed = snapshots.index({}, self.d.frame["quotes"])
        with self.db:
            self.db.execute(
                "INSERT INTO conflicts42(code,stamp,kept,proposed,origin,alternative) VALUES(?,?,10,11,'a','b')",
                (codes[30], str(D)),
            )
        x = dict(kind="watch", group="自选", raw=" ".join(codes))
        statements = []
        self.db.set_trace_callback(statements.append)
        try:
            r = self.insert(x, self.preview(x), codes)
        finally:
            self.db.set_trace_callback(None)
        self.assertEqual(r["added"], 50)
        self.assertNotIn(codes[30], self.core.q)
        self.assertEqual(len(self.core.q), 49)
        self.assertEqual(self.core.q[codes[0]]["initials"], self.d.indexed[codes[0]][2])
        self.assertFalse(any("conflicts42 WHERE code=" in q for q in statements))

    def test_many_are_batched(self):
        x = dict(kind="watch", group="自选", raw="\n".join(f"{600000 + i:06}" for i in range(1000)))
        statements = []
        self.db.set_trace_callback(statements.append)
        try:
            data = self.preview(x)
            selected = [row["code"] for row in data["rows"]]
            verified = [row["code"] for row in data["rows"] if row["status"] == "verify"]
            added = self.d.entries.insert(
                self.d, dict(x, selected=selected, verified=verified, token=data["token"])
            )
        finally:
            self.db.set_trace_callback(None)
        self.assertEqual(len(added), 1000)
        self.assertLessEqual(sum(q.upper().startswith("SELECT") for q in statements), 3)
        self.assertEqual(sum(q == "COMMIT" for q in statements), 1)


class Encrypted(unittest.TestCase):
    launch = daily.App.launch
    finish = daily.App.finish

    def test_private_storage(self):
        database.activate(secrets.token_bytes(32))
        self.addCleanup(database.activate, None)
        daily.App.setUp(self)
        x = dict(kind="watch", group="自选", raw="代码,备注\n000001,只在本机")
        view = self.d.request("previewPersonal50", x)
        self.d.request("insertPersonal50", dict(x, token=view["token"], selected=[P], verified=[P]))
        self.assertEqual(self.db.execute("SELECT code FROM watch").fetchone()[0], P)
        self.assertNotIn(b"SQLite format", self.path.read_bytes())
