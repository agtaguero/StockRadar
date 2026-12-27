"""Cross-profile tests use generated, isolated data. No native or network credentials."""

import copy
import json
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from radar.app import core
from radar.app import exchange as x
from radar.app import merge as m
from radar.app import vault as vault41
from radar.base import database as sql41
from radar.market import maintenance
from radar.portfolio import workspace as cockpit35
from radar.strategy import versions as strategy54

STAMP = "2026-12-14 15:05:00"
C = "600036"
D = "000001"
F = "002475"


class Swap(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(sql41.activate, None)
        self.root = Path(temp.name)
        self.mode = "live"
        self.password = secrets.token_urlsafe(18)
        self.path = self.root / "改动.srsync"
        for i in ("src", "dst"):
            home = self.root / i
            home.mkdir()
            (home / "mode").write_text(self.mode)
            c = core.Core(home)
            setattr(self, i, c)
            self.addCleanup(c.db.close)
        self.left = self.src.db.connection
        self.right = self.dst.db.connection
        self.src.db.watch(C, "重点关注", "仅发送者的备注")
        self.src.db.watch(D, "黑名单", "多行\n备注")
        self.src.db.position(C, 42.5, 100)
        self.src.db.position(D, 12.33, 150)
        self.dst.db.watch(C, "自选", "请保留这段")
        self.dst.db.watch(F, "自选", "仅本机")
        self.dst.db.position(C, 42.75, 300)
        self.dst.db.position(F, 18.93, 100)
        with self.left:
            self.left.execute("INSERT INTO note35(day,body) VALUES(?,?)", ("2025-12-19", "私人盘中日志"))
        self.first = strategy54.save(self.left, strategy54.build())
        self.second = strategy54.save(
            self.left, dict(self.first["spec"], stopLoss=7), parent=self.first["id"]
        )
        cockpit35.save(
            self.left,
            dict(hideBalance=False, workspace51=dict(layout="trade", box=[100, 500, 100, 330])),
        )
        cockpit35.save(
            self.right, dict(hideBalance=True, workspace51=dict(layout="daily", box=[10, 20, 30, 40]))
        )

    def prepare(self, parts=None, notes=False):
        data = x.package(self.left, self.mode, parts or list(x.ORDER), notes)
        return m.Review(self.right, self.mode, data)

    def export(self, parts=None, notes=False):
        return x.export(
            self.src.home, self.mode, self.path, self.password, parts or list(x.ORDER), notes
        )

    def merge(self, r):
        return r.apply(self.dst.home, self.mode, r.token, STAMP)

    def all(self, r):
        for row in r.entries:
            if row["state"] != "same":
                r.change("toggle", dict(number=row["number"], checked=True))

    def dest(self):
        return x.read(self.right, list(x.ORDER), True)

    def test_real_file_only_selected_fields_and_no_cleartext(self):
        info = self.export(["watch"])
        data = self.path.read_bytes()
        self.assertEqual(info["count"], 2)
        self.assertEqual(len(data), info["size"])
        self.assertIn(x.MAGIC, data)
        for v in (self.password, "仅发送者的备注", "重点关注", "私人盘中日志", C):
            self.assertNotIn(v.encode(), data)
        p = x.load(self.dst.home, self.mode, self.path, self.password)
        self.assertEqual(list(p["items"]), ["watch"])
        self.assertEqual(p["items"]["watch"][C], dict(group="重点关注"))
        self.assertNotIn("私人盘中日志", str(p))
        with self.assertRaises(ValueError):
            self.export()
        self.assertEqual(self.path.read_bytes(), data)
        with self.assertRaises(ValueError):
            x.load(self.dst.home, "demo", self.path, self.password)
        with self.assertRaises(ValueError):
            x.load(self.dst.home, self.mode, self.path, self.password + "x")
        for body in (data[:20], data + b"x", data[:-1] + bytes([data[-1] ^ 1]), b"bad" + data):
            with self.assertRaises(ValueError):
                x.unseal(self.password, body, self.mode)
        with self.assertRaises(ValueError):
            x.export(self.src.home, self.mode, self.src.home / "nested.srsync", self.password, ["watch"])
        self.assertEqual([f for f in self.root.iterdir() if f.is_file()], [self.path])

    def test_no_change_before_selection_conflict_protected_and_repeat(self):
        r = self.prepare()
        before = self.dest()
        self.assertEqual(r.counts, dict(conflict=3, add=3))
        self.assertEqual(r.summary()["selected"], 0)
        with self.assertRaises(ValueError):
            self.merge(r)
        page = r.page("live", dict(token=r.token, action="new"))
        self.assertEqual(page["selected"], 3)
        self.assertEqual(page["replace"], 0)
        self.assertEqual(self.dest(), before)
        done = self.merge(r)
        self.assertTrue(maintenance.list_backups(self.dst.home, self.mode))
        self.assertIn("-safety-", done["backup"])
        with self.assertRaisesRegex(ValueError, "失效"):
            self.merge(r)
        saved = self.dest()
        self.assertEqual(saved["positions"][C], before["positions"][C])
        self.assertEqual(saved["watch"][C], before["watch"][C])
        self.assertEqual(saved["positions"][D]["qty"], 150)
        self.assertIn(F, saved["positions"])
        self.assertEqual(list(saved["strategies"]), [self.second["fingerprint"]])
        r = self.prepare()
        self.assertEqual(r.counts, dict(same=3, conflict=3))
        self.all(r)
        self.merge(r)
        again = self.prepare()
        self.assertEqual(again.counts, dict(same=6))
        self.assertEqual(len(strategy54.saved(self.right)), 1)
        prefs = cockpit35.preferences(self.right)
        self.assertTrue(prefs["hideBalance"])
        self.assertEqual(prefs["workspace51"], dict(layout="trade", box=[10, 20, 30, 40]))
        saved = self.dest()
        self.assertEqual(saved["watch"][C], dict(group="重点关注", note="请保留这段"))
        self.assertEqual(saved["watch"][D], dict(group="黑名单", note=""))
        self.assertEqual(
            self.right.execute("SELECT time,qty FROM change35 WHERE code=?", (C,)).fetchone()[:],
            (STAMP, 100),
        )
        self.assertEqual(self.right.execute("SELECT count(*) FROM fills37").fetchone()[0], 0)

    def test_encrypted_database_preview_notes_and_backup_is_encrypted(self):
        self.export(notes=True)
        self.dst.db.close()
        vault41.transition(self.dst.home, secrets.token_urlsafe(18), enable=True)
        r = m.preview(self.dst.home, self.mode, self.path, self.password)
        summary = r.page("live", dict(token=r.token, group="positions"), hide=True)
        self.assertNotIn("42.75", str(summary))
        self.assertNotIn("42.5", str(summary))
        self.all(r)
        self.merge(r)
        with m._open(self.dst.home, "live") as db:
            self.assertEqual(x.read(db, ["watch"], True)["watch"][C]["note"], "仅发送者的备注")
        files = list(self.dst.home.rglob("*safety*.sqlite3"))
        self.assertEqual(len(files), 1)
        self.assertNotIn(b"SQLite format", files[0].read_bytes()[:20])

    def test_equal_name_different_strategy_saved_as_copy_with_no_schedule(self):
        original = strategy54.save(self.right, self.first["spec"])
        r = self.prepare(["strategies"])
        self.assertEqual(r.counts, dict(conflict=1))
        r.change("new", {})
        self.assertFalse(r.selected)
        self.all(r)
        self.merge(r)
        old = strategy54.load(self.right, original["id"])
        self.assertEqual(old, original)
        latest = strategy54.saved(self.right)
        self.assertEqual(len(latest), 2)
        self.assertNotEqual(latest[0]["family"], latest[1]["family"])
        self.assertIsNone(latest[0]["parent"])
        self.assertEqual(self.right.execute("SELECT count(*) FROM runs54").fetchone()[0], 0)

    def test_expiry_active_library_and_invalid_selection(self):
        r = self.prepare()
        token = r.token
        for bad in (
            dict(token=""),
            dict(token=token, kind="raw"),
            dict(token=token, page=-1),
            dict(token=token, action="toggle", number=True, checked=True),
            dict(token=token, action="toggle", number=0, checked=1),
        ):
            with self.assertRaises(ValueError):
                r.page("live", bad)
        self.assertFalse(r.selected)
        with self.assertRaises(ValueError):
            r.page("demo", dict(token=token))
        with patch.object(time, "time", return_value=r.wall + 601):
            with self.assertRaisesRegex(ValueError, "失效"):
                r.page("live", dict(token=token))
        with patch.object(time, "monotonic", return_value=r.start + 601):
            self.assertEqual(r.remaining(), 0)

    def test_verify_again_in_transaction(self):
        r = self.prepare()
        self.all(r)
        self.dst.db.position(C, 44.25, 150)
        before = self.dest()
        with self.assertRaisesRegex(ValueError, "改变"):
            self.merge(r)
        self.assertEqual(self.dest(), before)
        self.assertFalse(maintenance.list_backups(self.dst.home, "live"))

    def test_no_commit_inside_backup_or_column_failure(self):
        r = self.prepare()
        self.all(r)
        before = self.dest()
        with patch.object(maintenance, "safety_copy", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.merge(r)
        self.assertEqual(self.dest(), before)
        original = m._write

        def interrupted(*args):
            original(*args)
            if args[1]["group"] == "strategies":
                raise OSError("fail after last write")

        with patch.object(m, "_write", side_effect=interrupted):
            with self.assertRaises(OSError):
                self.merge(r)
        self.assertEqual(self.dest(), before)
        self.assertEqual(self.right.execute("SELECT count(*) FROM change35").fetchone()[0], 0)

    def test_scope_type_limits_hidden_fields_no_autostart(self):
        raw = x.package(self.left, "live", list(x.ORDER), False)
        self.assertNotIn("box", raw["items"]["layout"]["desktop"]["workspace51"])
        for bad in ([], ["watch", "watch"], ["not-supported"], "watch", None, ["watch", []]):
            with self.assertRaises(ValueError):
                x.package(self.left, self.mode, bad)
        with self.assertRaises(ValueError):
            x.package(self.left, self.mode, ["positions"], True)
        for key, obj in [
            ("watch", {C: dict(group="other")}),
            ("watch", {"sh000001": dict(group="自选")}),
            ("watch", {D: dict(group="自选", note="unapproved")}),
            ("positions", {C: dict(cost=358.1, qty=0)}),
            ("positions", {D: dict(cost=True, qty=100)}),
            ("layout", dict(desktop={**raw["items"]["layout"]["desktop"], "auto": True})),
            ("strategies", {"0001": self.first["spec"]}),
        ]:
            data = copy.deepcopy(raw)
            data["items"][key] = obj
            with self.assertRaises(ValueError):
                x.validate(data)
        self.assertNotIn("私人盘中日志", json.dumps(raw, ensure_ascii=False))

    def test_single_row_comparison_is_explicit_and_respects_hidden_amounts(self):
        r = self.prepare(notes=True)
        args = dict(token=r.token, group="watch", term=C)
        first = r.page("live", args)
        self.assertNotIn("仅发送者的备注", str(first))
        self.assertIsNone(first["detail"])
        i = first["rows"][0]["number"]
        data = r.page("live", dict(args, inspect=i))["detail"]
        self.assertEqual(data["before"]["note"], "请保留这段")
        self.assertEqual(data["after"]["note"], "仅发送者的备注")
        for index in (True, -1, "0", 999, i + 1):
            with self.assertRaises(ValueError):
                r.page("live", dict(args, inspect=index))
        args["group"] = "positions"
        i = r.page("live", args)["rows"][0]["number"]
        reply = r.page("live", dict(args, inspect=i), hide=True)
        self.assertTrue(reply["detail"]["hidden"])
        self.assertNotIn("42.75", str(reply))
        self.assertNotIn("42.5", str(reply))
        self.assertEqual(r.summary()["selected"], 0)

    def test_category_selection_with_pages_and_filtering(self):
        self.left.executemany(
            "INSERT OR REPLACE INTO watch VALUES(?,?,?)", ((f"601{n:03}", "自选", "") for n in range(55))
        )
        self.left.commit()
        r = self.prepare()
        page = r.page("live", dict(token=r.token, term="601", group="watch", kind="add", page=1))
        self.assertEqual(len(page["rows"]), m.PAGE)
        self.assertEqual(page["total"], 55)
        self.assertEqual(page["additions"], 55)
        page = r.page("live", dict(token=r.token, group="watch", action="new", kind="conflict"))
        self.assertEqual(page["selected"], 0)
        page = r.page("live", dict(token=r.token, term="601", group="watch", action="new", kind="add"))
        self.assertEqual(page["selected"], 55)
        self.assertEqual(page["additions"], 0)
        page = r.page("live", dict(token=r.token, kind="selected"))
        self.assertEqual(page["total"], 55)
        self.assertNotIn("positions", page["parts"])
        page = r.page("live", dict(token=r.token, action="none"))
        self.assertEqual(page["selected"], 0)
