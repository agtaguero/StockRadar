"""Point-in-time archive and replay tests using only fabricated, dated fixtures."""

import json
import sqlite3
import unittest
from datetime import datetime
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from radar.base import timing
from radar.market import capital_flows as funds28
from radar.market import demo, history_versions
from radar.market import disclosures as history30
from radar.market import flow_reports as flowfeeds28
from radar.market import fundamentals as finance28
from radar.market import statements as statements28
from radar.market.store import Store

CODE = "600519"
OTHER = "000001"


def flow(day, main, reason="", code=CODE):
    kind, values = ("dragon", [main, 1]) if reason else ("stock", [main, main, 0])
    return flowfeeds28.record(kind, code, "示例", day, values, "示例来源", reason)


def report(notice="2025-04-23", roe=4, *, period="2025-03-31", code=CODE):
    return statements28._record(
        "report",
        code,
        "示例",
        period,
        notice,
        "示例来源",
        timing.now().isoformat(" ", timespec="seconds"),
        {"roe": roe, "margin": None},
    )


class Archive(unittest.TestCase):
    def setUp(self):
        self.core = SimpleNamespace(mode="live", db=Store(":memory:"), q={})
        self.addCleanup(self.core.db.close)
        self.db = self.core.db.connection
        finance28.setup(self.db)
        funds28.setup(self.db)
        clock = patch("radar.base.timing.now", return_value=datetime(2025, 12, 17, 18))
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        offline = patch("radar.market.quotes.urlopen", side_effect=AssertionError("network"))
        offline.start()
        self.addCleanup(offline.stop)

    def at(self, stamp):
        self.clock.return_value = datetime.fromisoformat(stamp)

    def view(self, kind="report", **kwargs):
        return history30.request(self.core, "history30", dict(kind=kind, **kwargs))

    def snap(self, *days, code=CODE):
        return history30.snapshots(self.core, [code], days)[code]

    def test_migration_is_append_only_and_conservative(self):
        f = dict(report(), observed="2025-04-23 18:20:00")
        del f["noticeAt"]
        raw = json.dumps(f)
        with self.db:
            self.db.execute(
                "INSERT INTO finance28 VALUES (?,?,?,?,?,?)",
                (CODE, "report", f["period"], f["notice"], f["observed"], raw),
            )
            self.db.execute(
                "INSERT INTO finance28 VALUES ('000001','report','2025-03-31',NULL,NULL,'[]')"
            )
            self.db.execute(
                "INSERT INTO funds28 VALUES (?,?,?,?,?,?,?)",
                ("stock", CODE, "2025-04-23", "", 0, json.dumps(flow("2025-04-23", 1)), f["observed"]),
            )
        self.at("2025-08-05 16:00:00")
        history_versions.setup(self.db)
        self.at("2025-08-06 18:00:00")
        history_versions.setup(self.db)
        self.assertEqual(
            self.db.execute("SELECT data FROM finance28 WHERE code=?", (CODE,)).fetchone()[0], raw
        )
        self.assertEqual(self.view(code=OTHER)["total"], 0)
        seen = self.snap("2025-04-23", "2025-08-04", "2025-08-05")
        self.assertFalse(seen["2025-04-23"]["stock"])
        self.assertFalse(seen["2025-08-04"]["report"])
        self.assertEqual(seen["2025-08-05"]["report"]["origin"], "升级存档")
        finance28._save(self.db, [dict(f, observed="2025-08-06 16:00:00", noticeAt=None)])
        funds28._save(self.db, [flow("2025-04-23", 1)], False)
        for kind in ("stock", "report"):
            page = self.view(kind)
            self.assertEqual((page["total"], page["rows"][0]["seen"]), (1, "2025-08-05 16:00:00"))
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_unknown_and_date_only_disclosures(self):
        self.at("2025-04-23 17:00:00")
        finance28._save(
            self.db, [dict(report(), observed="2025-04-23 16:30:00"), report(None, code=OTHER)]
        )
        self.assertEqual(self.view()["rows"][0]["status"], "次日起可用")
        self.at("2025-04-24 18:00:00")
        rows = self.snap("2025-04-23", "2025-04-24")
        self.assertFalse(rows["2025-04-23"]["report"])
        row = rows["2025-04-24"]["report"]
        self.assertIsNone(row["noticeAt"])
        self.assertEqual((row["available"], row["seen"]), ("2025-04-24 00:00:00", "2025-04-23 17:00:00"))
        self.assertIsNone(row["margin"])
        self.assertFalse(self.snap("2025-04-24", code=OTHER)["2025-04-24"]["report"])
        unknown = self.view(code=OTHER)["rows"][0]
        self.assertEqual((unknown["status"], unknown["available"]), ("披露未知", None))

    def test_csv_exact_time_and_duplicate_or_earlier_notice(self):
        def put(stamp, value):
            text = ",".join(statements28.header("report")) + "\n"
            text += f"600519,示例,2025-03-31,{stamp},季报,{value},,,,,"
            return finance28.request(self.core, "financeImport28", dict(kind="report", csv=text))

        self.at("2025-04-23 19:00:00")
        put("2025-04-23 18:02:11", 3)
        put("2025-04-23 17:45:00", 9)
        with self.assertRaisesRegex(ValueError, "第 2 行"):
            put("2025-04-23 19:01:00", 7)
        self.at("2025-04-24 17:10:00")
        put("2025-04-23T10:02:11Z", 3)
        self.assertEqual(self.view()["total"], 1)
        self.at("2025-04-25 19:00:00")
        put("2025-04-23 18:02:11", 5)
        self.at("2025-04-28 18:00:00")
        put("2025-04-23 18:02:11", 3)
        rows = self.snap("2025-04-25", "2025-04-23", "2025-04-28")
        first = rows["2025-04-23"]["report"]
        self.assertEqual(
            (first["seen"], first["noticeAt"]), ("2025-04-23 19:00:00", "2025-04-23 18:02:11")
        )
        self.assertEqual(first["origin"], "CSV 导入")
        self.assertEqual(
            [(v["report"]["version"], v["report"]["roe"]) for v in rows.values()],
            [(1, 3), (2, 5), (3, 3)],
        )
        page = self.view(day="2025-04-25")
        self.assertEqual([r["status"] for r in page["rows"]], ["尚未采集", "当时可用", "已被修订"])
        self.assertEqual([r["signal"] for r in page["rows"]], [False, True, False])

    def test_public_precision_and_absent_dates(self):
        def parse(**fields):
            r = dict(
                SECURITY_CODE=CODE,
                SECURITY_NAME_ABBR="公司",
                REPORT_DATE="2025-03-31",
                CURRENCY="CNY",
                ROEJQ=4,
                UPDATE_DATE="2025-04-25 13:00:01",
                **fields,
            )
            return statements28._public("report", r, "2025-04-26 10:00:00")

        self.assertIsNone(parse()["notice"])
        padded = parse(NOTICE_DATE="2025-04-23 00:00:00.000")
        self.assertEqual((padded["notice"], padded["noticeAt"]), ("2025-04-23", None))
        stamp = parse(NOTICE_DATE="2025-04-23T10:20:01.987Z")
        self.assertEqual(stamp["noticeAt"], "2025-04-23 18:20:01.987000")
        self.assertEqual(
            parse(NOTICE_DATE="2025-04-23", NOTICE_TIME="19:15:19")["noticeAt"], "2025-04-23 19:15:19"
        )
        for value in ("2025-01-01 09:00:00", "2025-04-23 27:23:00", "2025-04-23:12:00", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse(NOTICE_DATE=value)

    def test_one_response_preserves_distinct_announcements_without_inventing_dates(self):
        batch = [
            report("2025-04-23 18:26:00", 6),
            report(None),
            report("2025-04-23", 6),
            report("2025-04-23 11:18:00", 5),
            report("2025-04-23 11:18:00", 5),
            report("2025-04-20", 4),
        ]
        ordered = statements28.versions(batch)
        self.assertEqual([r["roe"] for r in ordered], [4, 5, 6])
        self.assertEqual(finance28._save(self.db, ordered), 3)
        self.assertEqual(finance28._save(self.db, ordered), 1)
        page = self.view()
        self.assertEqual((page["total"], page["usable"]), (3, 1))
        self.assertEqual(len({r["seen"] for r in page["rows"]}), 1)
        self.assertEqual(self.snap("2025-12-17")["2025-12-17"]["report"]["roe"], 6)
        earlier = self.snap("2025-04-23")["2025-04-23"]
        self.assertFalse(earlier["report"])
        parts = [dict(batch[0], kind="forecast", forecast=t) for t in ("一", "一", "二")]
        self.assertEqual(statements28.versions(parts)[0]["forecast"], "一 二")

    def test_clock_rollback_does_not_overwrite_or_backdate(self):
        original = report()
        day = "2025-12-16"
        funds28._save(self.db, [flow(day, 3)], False)
        self.at(day + " 18:30:00")
        with self.assertRaisesRegex(ValueError, "时钟"):
            funds28._save(self.db, [flow(day, 7)], False)
        with self.assertRaisesRegex(ValueError, "时钟"):
            finance28._save(self.db, [original])
        self.assertEqual(self.view("stock")["rows"][0]["main"], 3)
        self.assertEqual(self.view()["total"], 0)

    def test_late_reports_and_later_corrections_are_not_backdated(self):
        self.at("2025-08-22 16:00:00")
        base = dict(report(), observed="2025-04-23 17:00:00")
        finance28._save(self.db, [base])
        self.assertFalse(self.snap("2025-08-21")["2025-08-21"]["report"])
        before = self.snap("2025-08-22")
        self.at("2025-08-25 18:00:00")
        current = report("2025-08-25 17:10:00", 12, period="2025-06-30")
        finance28._save(self.db, [current, dict(base, roe=5)])
        self.at("2025-08-26 17:00:00")
        finance28._save(self.db, [dict(current, notice="2025-08-26", noticeAt=None, roe=6)])
        self.at("2025-08-27 16:00:00")
        self.assertEqual(before, self.snap("2025-08-22"))
        out = self.snap("2025-08-22", "2025-08-25", "2025-08-26", "2025-08-27")
        self.assertEqual([d["report"]["roe"] for d in out.values()], [4, 12, 12, 6])
        page = self.view(day="2025-08-26", filter="active")
        self.assertEqual((page["total"], page["matched"], page["usable"]), (4, 2, 2))
        self.assertEqual([r["signal"] for r in page["rows"]], [True, False])

    def test_holiday_gap_late_fill_and_revised_streak(self):
        days = [
            "2025-09-26",
            "2025-09-29",
            "2025-09-30",
            "2025-10-09",
            "2025-10-10",
            "2025-10-13",
            "2025-10-14",
            "2025-10-15",
        ]
        for day, main in zip(days[:6], (0, 2, 3, None, 4, 5), strict=True):
            self.at(day + " 16:00:00")
            if main is not None:
                funds28._save(self.db, [flow(day, main)], False)
        before = self.snap(days[5])[days[5]]["stock"]
        self.assertEqual((before["streak"], before["floor"], before["net5"]), (2, True, None))
        self.at(days[6] + " 16:00:00")
        funds28._save(self.db, [flow(days[3], 7), flow(days[6], 6)], False)
        self.at(days[7] + " 16:00:00")
        funds28._save(self.db, [flow(days[3], -1), flow(days[7], 8)], False)
        out = self.snap(*days)
        self.assertFalse(out[days[3]]["stock"])
        self.assertEqual(out[days[5]]["stock"], before)
        a, b = (out[day]["stock"] for day in days[6:])
        self.assertEqual((a["streak"], a["floor"], a["net5"]), (6, False, 25))
        self.assertEqual((b["streak"], b["floor"], b["net5"]), (4, False, 22))
        self.assertEqual((a["window"][3]["version"], b["window"][4]["version"]), (1, 2))
        self.assertEqual(self.view("stock", day=days[5])["usable"], 5)
        short = history30.snapshots(self.core, [CODE], days[6:], window=5)[CODE][days[6]]["stock"]
        self.assertEqual((short["net5"], short["window"]), (a["net5"], a["window"][:5]))
        daily = history30.snapshots(self.core, [CODE], days[6:], window=False)[CODE][days[6]]["stock"]
        self.assertNotIn("window", daily)
        self.assertEqual(daily["main"], a["main"])

    def test_weekend_and_first_seen_are_independent_of_statistics(self):
        self.at("2025-12-12 15:05:00")
        value = statements28._record(
            "value", CODE, "示例", "2025-12-12", None, "源", "2025-12-12 15:04:00", {"pe": 0}
        )
        finance28._save(self.db, [value])
        self.at("2025-12-13 16:00:00")
        funds28._save(self.db, [dict(flow("2025-12-12", 0), seen="2001-01-01 09:30:00")], False)
        self.assertEqual(self.view("stock")["usable"], 0)
        p = self.view("stock", day="2025-12-13")
        self.assertEqual((p["latest"], p["today"], p["usable"]), ("2025-12-12", "2025-12-13", 1))
        self.assertFalse(p["rows"][0]["signal"])
        self.assertEqual(p["rows"][0]["seen"], "2025-12-13 16:00:00")
        self.at("2025-12-15 16:00:00")
        out = self.snap("2025-12-12", "2025-12-13", "2025-12-15")
        self.assertEqual(out["2025-12-12"]["value"]["pe"], 0)
        self.assertFalse(out["2025-12-12"]["stock"])
        self.assertFalse(any(out["2025-12-13"].values()))
        self.assertFalse(any(out["2025-12-15"].values()))

    def test_optional_disclosure_import_and_csv_priority(self):
        csv = ",".join(funds28._headers("stock")) + ",披露时间\n"
        csv += "2025-12-17,600519,示例,0,3,-3,日表,2025-12-17 17:00:10"
        funds28.request(self.core, "importFunds28", dict(kind="stock", text=csv))
        self.assertEqual(funds28._save(self.db, [flow("2025-12-17", 3)], False), 0)
        p = self.view("stock")
        self.assertEqual((p["total"], p["rows"][0]["noticeAt"]), (1, "2025-12-17 17:00:10"))
        self.assertEqual(self.snap("2025-12-17")["2025-12-17"]["stock"]["streak"], 0)
        for bad in ("2025-12-18", "2025-12-17 23:00:00", "2025-12-16", "invalid"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                funds28._parse("stock", csv.replace("2025-12-17 17:00:10", bad))

    def test_separate_reasons_paging_readonly_and_invalid_requests(self):
        day = "2025-12-17"
        funds28._save(self.db, [flow(day, 3, "日榜"), flow(day, 5, "三日榜")], False)
        funds28._save(self.db, [flow(day, 7, "日榜")], False)
        self.db.execute("PRAGMA query_only=1")
        page = self.view("dragon", filter="active")
        self.assertEqual((page["total"], page["usable"], page["matched"]), (3, 2, 2))
        self.assertEqual({r["buy"] for r in page["rows"]}, {5, 7})
        self.assertEqual(self.view("dragon", filter="inactive")["rows"][0]["buy"], 3)
        self.assertEqual(
            self.view("dragon", filter="active", offset=1, limit=1)["rows"], page["rows"][1:]
        )
        self.assertEqual(page["counts"]["dragon"], dict(total=3, usable=2))
        for options in (
            dict(filter=""),
            dict(limit=True),
            dict(limit=201),
            dict(offset=-2),
            dict(day="2025-12-18"),
            dict(day="2025-12-32"),
            dict(code="sh000001"),
            dict(kind=[]),
        ):
            with self.subTest(**options), self.assertRaises(ValueError):
                self.view(**options)

    def test_failure_rolls_back_cache_and_versions_together(self):
        history_versions.setup(self.db)
        flow1, flow2 = flow("2025-12-17", 4), flow("2025-12-16", 8)
        original = history_versions.append

        def abort(*args):
            original(*args)
            if args[1] == flow2:
                raise sqlite3.OperationalError("模拟失败")

        with (
            patch.object(history_versions, "append", side_effect=abort),
            self.assertRaises(sqlite3.OperationalError),
        ):
            funds28._save(self.db, [flow1, flow2], False)
        with self.assertRaises(ValueError):
            finance28._save(self.db, [report(), dict(report(code=OTHER), roe=float("nan"))])
        for table in ("history30", "finance28", "funds28"):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
        self.db.execute("BEGIN")
        funds28._save(self.db, [flow1], False)
        # A failed Store import must not undo an earlier change in the caller's transaction.
        with self.assertRaises(ValueError):
            finance28._save(self.core.db, [report(), dict(report(code=OTHER), roe=float("nan"))])
        self.assertEqual(self.view()["total"], 0)
        self.assertEqual(self.view("stock")["total"], 1)
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.assertEqual(self.view("stock")["total"], 0)

    def test_demo_is_separate_and_read_only(self):
        history_versions.setup(self.db)
        self.db.execute("PRAGMA query_only=1")
        self.core.mode = "demo"
        days = [b["date"] for b in demo.history(CODE)]
        out = history30.snapshots(self.core, [CODE, OTHER], days)
        for code, snapshots in out.items():
            self.assertEqual(len(snapshots), 160)
            for day, snapshot in snapshots.items():
                for k, row in snapshot.items():
                    self.assertEqual(row["code"], code)
                    self.assertLessEqual(row["available"][:10], day)
                    if k != "report":
                        self.assertEqual(row["period"], day)
        self.assertEqual(out[CODE]["2025-08-25"]["report"]["version"], 1)
        self.assertEqual(out[CODE]["2025-09-11"]["report"]["version"], 2)
        self.assertEqual(out[CODE][days[-1]]["stock"]["streak"], 4)
        for kind in history30.KINDS:
            page = self.view(kind)
            self.assertTrue(page["rows"])
            json.dumps(page, allow_nan=False)
        self.core.mode = "live"
        self.assertEqual(self.view("stock")["total"], 0)
        sql = []
        self.db.set_trace_callback(sql.append)
        history30.snapshots(self.core, [CODE, OTHER, CODE], days)
        self.assertEqual(len(sql), 2)
        cancel = Event()
        cancel.set()
        self.assertEqual(history30.snapshots(self.core, [CODE], days, cancel), {})
