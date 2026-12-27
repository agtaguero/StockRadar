"""No production profiles, network requests or real messages."""

import json
import os
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from radar.app import monitor_desk as focus34
from radar.app.core import Core
from radar.base import channels as ch
from radar.base import error_log as errorlog
from radar.base import monitor_state
from radar.market import store
from radar.workers import monitor_worker as w
from tests.support.file_permissions45 import assert_private

T = datetime(2026, 12, 11, 10)
C = "600036"


def quote(offset=0, code=C):
    return dict(
        code=code,
        name="样例",
        price=10,
        prev=9.8,
        open=9.9,
        high=10.2,
        low=9.8,
        amount=1e4,
        volume=1000,
        time=str(T + timedelta(seconds=offset)),
        source="虚拟行情",
    )


class Adaptive(unittest.TestCase):
    def test_session_limits(self):
        for at, delay in (
            ("09:25", 0),
            ("09:30", 3),
            ("11:30", 30),
            ("11:31", 0),
            ("12:59", 0),
            ("13:00", 3),
            ("15:01", 30),
            ("15:05", 0),
        ):
            self.assertEqual(w.interval(datetime.fromisoformat("2026-12-11 " + at), 3, 0), delay)
        self.assertEqual(w.interval(T + timedelta(days=1), 3, 0), 0)
        self.assertEqual(w.interval(T, 3, 200), 150)
        for delta in (-46, 1, 180):
            self.assertFalse(w.age_ok(quote(delta), T))
        self.assertTrue(w.age_ok(quote(-45), T))

    def test_only_fills_missing(self):
        attempts = []

        def reader(i, codes, _):
            attempts.append((i, codes))
            return {c: quote(-80 if i == 0 and c == C else 0, c) for c in codes}

        book = {}
        rows, e = w.capture(book, [C, "000001"], {}, {}, lambda: T, reader)
        self.assertEqual(len(rows), 2)
        self.assertEqual(attempts, [(0, [C, "000001"]), (1, [C])])
        self.assertEqual(w.rank(book, {}, {}, T), [1, 0])
        self.assertEqual(w.rank(book, {"authorizedFirst": True}, {"quote": 1}, T), [3, 1, 0])
        self.assertFalse(e)

    def test_down_and_recovery(self):
        book = {}

        def read(i, codes, _):
            raise OSError("redacted")

        def step(sec):
            return w.capture(book, [C], {}, {}, lambda: T + timedelta(seconds=sec), read)[1]

        self.assertEqual(step(0), "")
        self.assertEqual(step(2), "")
        self.assertIn("连续", step(10))
        self.assertEqual(step(30), "")

        def back(sec):
            return w.capture(
                book, [C], {}, {}, lambda: T + timedelta(seconds=sec), lambda *_: {C: quote(sec)}
            )[1]

        self.assertIn("恢复", back(72))
        self.assertFalse(back(73))
        self.assertNotIn("redacted", str(book))

    def test_parse(self):
        self.assertEqual(
            focus34.parse(dict(interval=5, codes=C + "，000001 " + C), True)["codes"], [C, "000001"]
        )
        for x in [dict(interval=1), dict(interval=5, codes="abc"), dict(interval=5, background=True)]:
            with self.assertRaises(ValueError):
                focus34.parse(x, False)


class Standalone(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.home = Path(self.folder.name)
        (self.home / "mode").write_text("live")
        self.c = Core(self.home)
        self.addCleanup(lambda: self.c.db.close())
        self.db = self.c.db.connection
        self.desk = focus34.Desk(SimpleNamespace(core=self.c, jobs={}))

    def test_atomic_rule_and_delivery(self):
        self.c.db.rule(C, "above", 9.5, 1)
        p = dict(phone=dict(kind="wechat", token="test-phone-offline", dest="", detail=False, after=0))
        with patch.object(ch, "post", return_value={"errcode": 0}) as send:
            for delta in (-92, 0, 0, 10):
                w.process(self.db, dict(codes=[C]), [quote(delta)], "", p, T)
            send.assert_called_once()
            self.assertNotIn(C, str(send.call_args))
            self.assertNotIn("样例", str(send.call_args))
        self.assertEqual(len(self.c.db.snapshot()["alerts"]), 1)
        self.assertTrue(self.c.db.quotes()[0]["initials"])
        with patch.object(ch, "send", side_effect=ValueError) as fail:
            w.process(self.db, dict(codes=[C]), [quote(61)], "", p, T + timedelta(seconds=61))
            w.process(self.db, dict(codes=[C]), [quote(61)], "", p, T + timedelta(seconds=61))
            fail.assert_called_once()
        self.assertIn("未送达", focus34.summary(self.c)["logs"][0]["message"])

    def test_parallel_cursor(self):
        self.c.db.rule(C, "above", 9.5, 1)

        def check(_):
            con = sqlite3.connect(self.home / "live.sqlite3")
            con.row_factory = sqlite3.Row
            try:
                return store.evaluate_rules(con, [quote()])
            finally:
                con.close()

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(map(len, pool.map(check, range(12)))), 1)

    def test_secret_storage(self):
        secret = "offline-channel-test"
        phone = dict(type="phone", kind="wechat", token=secret)
        with self.assertRaises(ValueError):
            ch.set_channel(self.home, phone, 0)
        ch.set_channel(self.home, dict(phone, consent=True), 12)
        self.assertNotIn(secret, json.dumps(focus34.summary(self.c)))
        path = self.home / ch.PRIVATE
        assert_private(self, path)
        self.assertNotIn(secret, "".join(self.db.iterdump()))
        if ch.host45.WINDOWS:
            with patch("radar.base.windows.owned", return_value=False), self.assertRaises(ValueError):
                ch.public(self.home)
        else:
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                ch.public(self.home)
            path.chmod(0o600)
        ch.set_channel(self.home, dict(type="phone", remove=True), 13)
        self.assertFalse(path.exists())

    def test_no_redirect_or_raw_transport_error(self):
        for url in (
            "http://example.invalid",
            "https://user@example.invalid/a",
            "https://example.invalid/p?k=bogus",
        ):
            with self.assertRaises(ValueError):
                ch.valid_quote(url, "token123")
        cfg = ch.valid_quote("https://example.invalid/quotes", "test-token")
        with patch.object(
            ch,
            "post",
            return_value=dict(quotes=[quote(), quote(1, code="000001"), dict(quote(), volume=-1)]),
        ):
            self.assertEqual(set(ch.licensed(cfg, [C])), {C})
        phone = ch.valid_phone("telegram", "123456:" + "x" * 30, "-456", True)
        with patch.object(ch, "post", return_value={"ok": True}) as m:
            ch.send(phone, "仅测试")
            self.assertIn("仅测试", m.call_args.args[1]["text"])
        with patch.object(ch, "build_opener", side_effect=OSError("leak-test")):
            with self.assertRaises(ValueError) as error:
                ch.send(phone)
            self.assertNotIn("leak-test", str(error.exception))
        self.assertIsNone(ch.NoRedirect().redirect_request(None))

    def test_windows_heartbeat_survives_transient_reader_and_preserves_previous_on_denial(self):
        path = self.home / w.HEART
        ch.write(path, dict(pid=1))
        busy = PermissionError()
        busy.winerror = 32
        attempts = []

        def transient(source, dest):
            attempts.append(source)
            if len(attempts) == 1:
                raise busy
            return os.replace(source, dest)

        with patch.object(ch.host45, "WINDOWS", True), patch.object(ch.time, "sleep"):
            with patch.object(ch.host45, "replace", side_effect=transient):
                ch.write(path, dict(pid=2))
            self.assertEqual(attempts, [attempts[0]] * 2)
            with patch.object(ch.host45, "replace", side_effect=busy) as rename:
                with self.assertRaises(PermissionError):
                    ch.write(path, dict(pid=3))
                self.assertEqual(rename.call_count, 4)
            with patch.object(ch.host45, "replace", side_effect=PermissionError) as rename:
                with self.assertRaises(PermissionError):
                    ch.write(path, dict(pid=4))
                rename.assert_called_once()
        self.assertEqual(ch.read(path), dict(pid=2))
        self.assertFalse(list(self.home.glob(".sr-*")))

    def test_unattended_service_restart_without_targets(self):
        # No targets means an independent child can exercise its lock and exit protocol offline.
        cfg = dict(monitor_state.DEFAULT, enabled=True, background=True, attached=0)
        for _ in range(2):
            ch.write(self.home / w.CONFIG, cfg)
            child = w.start(self.home)
            try:
                limit = time.monotonic() + 8
                while time.monotonic() < limit and ch.read(self.home / w.HEART).get("pid") != child.pid:
                    if child.poll() is not None:
                        break
                    time.sleep(0.05)
                self.assertEqual(
                    ch.read(self.home / w.HEART).get("pid"), child.pid, errorlog.recent(self.home, 2)
                )
                self.assertTrue(w.running(self.home))
                self.assertIsNone(w.start(self.home))
                self.assertIn("等待添加", ch.read(self.home / w.HEART)["status"])
            finally:
                ch.write(self.home / w.CONFIG, dict(cfg, enabled=False))
                self.assertEqual(child.wait(timeout=5), 0, errorlog.recent(self.home, 2))
            self.assertFalse(w.running(self.home))

    def test_scope_isolation(self):
        with patch.object(w, "start") as start:
            x = dict(enabled=True, background=True, interval=5, codes=C)
            self.desk.request("saveFocus34", x)
            start.assert_called_once()
            self.desk.detach(True)
            self.assertFalse(w.allowed(ch.read(self.home / w.CONFIG)))
            self.c.switch("demo")
            self.assertTrue(self.desk.request("focus34", {})["demo"])
            with self.assertRaises(ValueError):
                self.desk.request("saveFocus34", x)
