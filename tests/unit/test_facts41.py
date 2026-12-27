import csv
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from radar.app import core
from radar.market import minute_archive as archive25
from radar.market import security_status as f
from tests.unit import test_sim32 as previous

A = previous.A
D, E, F = previous.DAYS[:3]
STAMP = F + " 18:00:00"


def item(kind="listed", value="上市", day=D, published=D + " 09:20:00", **kw):
    return dict(
        code=A,
        day=day,
        kind=kind,
        value=value,
        slot=kw.get("slot", ""),
        source="临时档案",
        published=published,
    )


def put(db, x, seen=STAMP):
    row = f.normalize(x, seen)
    row["base"] = (f._latest(db, row) or {}).get("version", 0)
    with db:
        f._put(db, row, seen)


class Facts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / "mode").write_text("live")
        self.c = core.Core(self.home)
        self.addCleanup(lambda: self.c.db.close())
        self.db = self.c.db.connection
        self.desk = f.Desk(SimpleNamespace(core=self.c))
        self.now = patch("radar.base.timing.now", return_value=datetime.fromisoformat(STAMP))
        self.now.start()
        self.addCleanup(self.now.stop)

    def get(self, day=F, method="known"):
        return f.page(self.c, dict(code=A, day=day, method=method))["rows"][0]

    def test_strict_and_research(self):
        put(self.db, item())
        self.assertNotIn("listed", self.get(D))
        self.assertEqual(self.get(D, "published")["listed"], "上市")
        self.assertEqual(self.get(D, "published")["later"], 1)
        self.assertEqual(self.get()["listed"], "上市")
        self.assertFalse(self.get()["complete"])

    def test_future_effective_and_disclosure_precision(self):
        put(self.db, item("name", "旧称", published=D), D + " 19:30:00")
        put(self.db, item("name", "新称", day=F), E + " 11:00:00")
        self.assertNotIn("name", self.get(D))
        self.assertEqual(self.get(E)["name"], "旧称")
        self.assertEqual(self.get()["name"], "新称")
        self.assertEqual(f._time(D + "T01:30:00Z"), D + " 09:30:00")

    def test_multiple_memberships(self):
        for k in ("研究组", "观察组"):
            put(self.db, item("theme", "纳入", slot=k), D + " 17:00:00")
        put(self.db, item("theme", "移出", day=F, slot="观察组"))
        self.assertEqual(len(self.get(E)["themes"]), 2)
        self.assertEqual(self.get()["themes"], ["研究组"])
        self.assertEqual(self.get()["fields"], 1)

    def test_revisions_and_void(self):
        put(self.db, item("industry", "旧行业"), D + " 17:00:00")
        put(self.db, item("industry", "修订行业"))
        self.assertEqual(self.get(E)["industry"], "旧行业")
        self.assertEqual(self.get()["industry"], "修订行业")
        with self.assertRaises(ValueError):
            self.desk.request("voidFacts41", dict(id=1, confirm=True))
        with self.assertRaises(ValueError):
            self.desk.request("voidFacts41", dict(id=2))
        self.desk.request("voidFacts41", dict(id=2, confirm=True))
        self.assertEqual(self.get(E)["industry"], "旧行业")
        self.assertNotIn("industry", self.get())
        self.assertEqual(len(self.get()["details"]), 3)

    def test_csv_atomic_conflict_duplicate_stale(self):
        path = self.home / "样本.csv"
        with path.open("w", encoding="gb18030", newline="") as fp:
            writer = csv.writer(fp)
            writer.writerows(
                [
                    f.HEADER,
                    [A, D, "交易状态", "停牌", "", D, "公告甲"],
                    [A, D, "风险标记", "ST", "", D, "公告乙"],
                ]
            )
        p = self.desk.stage_csv(path)
        with self.assertRaises(ValueError):
            self.desk.request("writeFacts41", dict(token=p["token"], confirm=False))
        put(self.db, item("st", "正常"))
        with self.assertRaises(ValueError):
            self.desk.request("writeFacts41", dict(token=p["token"], confirm=True))
        self.assertNotIn("trade", self.get())
        p = self.desk.stage_csv(path)
        self.desk.request("writeFacts41", dict(token=p["token"], confirm=True))
        self.assertEqual(self.get()["trade"], "停牌")
        self.assertEqual(self.get()["st"], "ST")
        with self.assertRaisesRegex(ValueError, "重复"):
            self.desk.stage_csv(path)
        path.write_text("无效表头\n")
        with self.assertRaisesRegex(ValueError, "表头"):
            self.desk.stage_csv(path)

    def test_legacy_never_invents_old_observation(self):
        archive25.change_state(self.c, dict(code=A, day=D, kind="停牌", source="原始文件"))
        p = self.desk.request("legacyFacts41", dict(code=A))
        self.assertEqual(p["rows"][0]["published"], F)
        self.assertEqual(p["rows"][0]["kind"], "trade")

    def test_financial_archive_requires_actual_notice(self):
        with self.db:
            for ver, notice in enumerate(("", E), 1):
                self.db.execute(
                    "INSERT INTO history30 VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        A,
                        "report",
                        "2024-12-31",
                        "",
                        ver,
                        E + " 18:30:00",
                        None,
                        "模拟",
                        json.dumps(dict(notice=notice)),
                    ),
                )
        self.assertNotIn("report", self.get(E))
        self.assertEqual(self.get()["reportDay"], E)
        self.assertEqual(len(self.get()["details"]), 1)

    def test_bad_input(self):
        for invalid in (
            dict(code="123"),
            dict(day="1998-02-30"),
            dict(day="2049-07-09"),
            dict(published=""),
            dict(published=F + " 19:00:00"),
            dict(kind="unknown"),
            dict(source=""),
            dict(value="保留"),
            dict(kind="report"),
            dict(kind="theme", value="纳入"),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                f.normalize(dict(item(), **invalid), STAMP)
        with self.assertRaises(ValueError):
            self.desk.stage([(1, item()), (2, item())])

    def test_local_scope_keeps_blocked_and_disabled_boards_without_duplicates(self):
        store = self.c.db
        store.watch(A, "黑名单")
        store.save_quotes([dict(code=k, name="样例", time="") for k in (A, "688981", "sh000300")])
        for code in (A, previous.B):
            store.save_bars(code, [dict(date=D, close=10)])
        self.db.execute("PRAGMA query_only=ON")
        page = f.page(self.c, dict(scope="local"))
        self.assertEqual([row["code"] for row in page["rows"]], [A, previous.B, "688981"])

    def test_no_mixing(self):
        put(self.db, item("name", "当前记录"))
        self.c.switch("demo")
        self.assertNotIn("当前记录", str(f.page(self.c, dict(code=A))))
        self.c.switch("live")
        self.assertEqual(self.get()["name"], "当前记录")

    def test_strict_at_0925(self):
        for kind, val in [("st", "正常"), ("listed", "上市"), ("trade", "交易")]:
            put(self.db, item(kind, val), D + " 09:20:00")
        put(self.db, item("trade", "停牌", day=E, published=E + " 09:26:00"), E + " 09:27:00")
        rows = f.records(self.db, "live", A, STAMP)
        self.assertTrue(f.point(rows, E, STAMP, "strict", opening=True)[1]["passed"])
        self.assertFalse(f.point(rows, E, STAMP, "strict")[1]["passed"])
        self.assertFalse(f.point(rows, F, STAMP, "known")[1]["passed"])
        self.assertIsNone(f.restriction({}, "strict")[0])


class Integration(unittest.TestCase):
    def setUp(self):
        fixture = previous.Simulation()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.x = fixture
        fixture.store.watch(A, "自选")
        for i in range(3):
            fixture.bar(i, 10)
            fixture.flow(i)
            fixture.save_pool(i)

    def test_signal_and_next_open_are_distinct(self):
        self.assertEqual(self.x.compute(facts="strict")["summary"]["matched"], 0)
        self.assertEqual(self.x.compute(facts="known")["summary"]["matched"], 3)
        for kind, val in [("st", "正常"), ("listed", "上市"), ("trade", "交易"), ("name", "最初名称")]:
            put(self.x.db, item(kind, val), D + " 09:22:00")
        put(self.x.db, item("trade", "停牌", day=E, published=D + " 18:00:00"), E + " 09:22:00")
        r = self.x.compute(facts="strict", scale="wide")
        self.assertEqual(previous._sample(r, 0)["name"], "最初名称")
        self.assertEqual(r["summary"]["matched"], 1)
        self.assertEqual(r["summary"]["facts"]["complete"], 3)
        self.assertIn("停牌", r["run"]["orders"][0]["reason"])
        self.assertFalse(r["run"]["metrics"]["filled"])

    def test_research_warning_late_and_normal(self):
        put(self.x.db, item("st", "ST"))
        self.assertEqual(self.x.compute(facts="known")["summary"]["matched"], 2)
        r = self.x.compute(facts="published")
        self.assertFalse(r["summary"]["matched"])
        self.assertIn("事后重建", str(r["summary"]["warnings"]))
        self.assertTrue(self.x.compute()["summary"]["matched"])
        for bad in (dict(scale=0), dict(facts="anything")):
            with self.assertRaises(ValueError):
                self.x.compute(**bad)

    def test_expanded_mode_and_bounds(self):
        with self.x.db:
            self.x.db.executemany(
                "INSERT INTO watch VALUES(?,?,?)", [(f"60{i:04d}", "自选", "") for i in range(210)]
            )
        with self.assertRaisesRegex(ValueError, "200"):
            self.x.compute()
        self.assertEqual(self.x.compute(scale="wide")["summary"]["stockCount"], 211)
        with self.x.db:
            self.x.db.executemany(
                "INSERT INTO watch VALUES(?,?,?)", [(f"60{i:04d}", "自选", "") for i in range(210, 600)]
            )
        with self.assertRaisesRegex(ValueError, "600"):
            self.x.compute(scale="wide")
