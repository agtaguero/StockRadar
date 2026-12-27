"""Interrupted cloud requests and real SQLite transaction boundaries in disposable child processes."""

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import radar
from radar.ai import audit as audit50
from radar.app import core
from radar.base import database as sql41
from radar.base import usage as usage50
from radar.market import snapshots as market50
from tests.unit.test_cloud50 import SECRET, Controlled, at
from tools.soak_cloud50 import Week

BOUNDARIES = ("network", "pending", "writing", "committed")
STOP = 83
BOOT = """\
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
sys.path.append(sys.argv[2])
import radar
assert Path(radar.__file__).resolve().parent == Path(sys.argv[1]) / "radar"
from tests.unit import test_restart50
assert Path(test_restart50.__file__).resolve() == Path(sys.argv[2]) / "tests/unit/test_restart50.py"
test_restart50.child(*sys.argv[3:])
"""


def authorize(desk, plan):
    desk.models.request(
        "saveModel29",
        dict(provider="openai", model="gpt-4o-mini", enabled=True, cloud=True, key=SECRET),
    )
    ticket = desk.request("previewCloud50", plan)
    desk.request("authorizeCloud50", dict(check=ticket["check"], confirm=True, costs=True))


def setup(stack, home, key):
    sim = Week()
    sim.t = at(hms="09:30:55")
    stack.enter_context(patch.object(socket, "create_connection", sim.fail_network))
    sim.fixtures(stack)
    if key:
        sql41.activate(key)
        stack.callback(sql41.activate, None)
    app = core.Core(home)
    stack.callback(app.db.close)
    app.db.configure({"dailyBackup": False, "auto": False})
    return sim, app


def child(temp, proof, boundary, encrypted):
    # Parent creates a unique empty fixture. This path is never derived from any product configuration.
    home = Path(temp)
    if (
        proof != home.name
        or len(proof) != 32
        or not home.is_absolute()
        or boundary not in BOUNDARIES
        or set(home.iterdir()) != {home / ".fixture"}
        or (home / ".fixture").read_text() != proof
    ):
        raise ValueError("expected a new temporary test home")
    key = bytes.fromhex(proof * 2) if encrypted == "yes" else None
    (home / "mode").write_text("live")
    with ExitStack() as stack:
        sim, app = setup(stack, home, key)
        db = app.db.connection
        b = Controlled(app)
        if boundary == "network":
            # As if the remote side received a request, but no answer reached the ledger.
            from radar.ai import transport as transport29

            def interrupt(address, secret, payload, cancel):
                if not json.loads(payload["messages"][1]["content"]).get("columns"):
                    os._exit(STOP)
                return sim.reply(address, secret, payload, cancel)

            stack.enter_context(patch.object(transport29, "chat", interrupt))
        elif boundary == "writing":
            # Spill dirty pages; exit after inserting one fill but before SQLite COMMIT.
            db.execute("PRAGMA cache_size=3")
            db.execute("PRAGMA cache_spill=ON")
            db.create_function("stop_fixture", 0, lambda: os._exit(STOP))
            db.execute("""CREATE TEMP TRIGGER interrupt_fill AFTER INSERT ON evidence50
                 WHEN NEW.kind='fill' BEGIN SELECT stop_fixture(); END""")
        authorize(b.d, {"config": {"strictCoverage": 1, "tokenLimit": 1_000_000}})
        for _ in range(45):
            b.drain()
            s = audit50.read(db)
            if boundary == "pending" and len(s["pending"]) == 5:
                os._exit(STOP)
            if boundary == "committed" and len(s["book"]["trades"]) == 5:
                os._exit(STOP)
            sim.t += timedelta(seconds=15)
            b.d.poll(sim.t)
        raise AssertionError((boundary, s["message"], b.errors))


class Restart(unittest.TestCase):
    def exercise(self, boundary, encrypted):
        with ExitStack() as stack:
            proof = secrets.token_hex(16)
            home = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve() / proof
            home.mkdir()
            (home / ".fixture").write_text(proof)
            # The child must use the same installed or source app as its parent.
            cmd = [
                sys.executable,
                "-I",
                "-B",
                "-X",
                "utf8",
                "-c",
                BOOT,
                str(Path(radar.__file__).resolve().parents[1]),
                str(Path(__file__).resolve().parents[2]),
                str(home),
                proof,
                boundary,
                "yes" if encrypted else "no",
            ]
            result = subprocess.run(cmd, capture_output=True, timeout=90)
            self.assertEqual(result.returncode, STOP, result.stderr.decode("utf-8", "replace"))
            path = home / "live.sqlite3"
            self.assertEqual(path.read_bytes().startswith(b"SQLite format 3"), not encrypted)
            for store in home.glob("live.sqlite3*"):
                self.assertNotIn(SECRET.encode(), store.read_bytes())
            key = bytes.fromhex(proof * 2) if encrypted else None
            sim, app = setup(stack, home, key)
            db = app.db.connection
            self.assertEqual([r[0] for r in db.execute("PRAGMA integrity_check")], ["ok"])
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
            before = audit50.read(db)
            self.assertEqual(before["status"], "running")
            self.assertEqual(before["serial"], 10)
            self.assertEqual(before["today"]["calls"], 10)
            self.assertEqual(before["today"]["reports"], 9 if boundary == "network" else 10)
            pending = 5 if boundary in ("pending", "writing") else 0
            filled = 5 if boundary == "committed" else 0
            self.assertEqual(len(before["pending"]), pending)
            sim.t = at(hms="10:15:00")
            b = Controlled(app)
            for _ in range(3):
                sim.t += timedelta(seconds=15)
                b.d.poll(sim.t)
                b.drain()
            s = audit50.read(db)
            self.assertIsNone(b.d.auth)
            self.assertEqual(sim.calls, 0)
            self.assertEqual(s["status"], "paused")
            self.assertFalse(s["pending"])
            self.assertEqual(s["today"]["rejected"], pending)
            self.assertEqual(s["today"]["callsLeft"], 26)
            self.assertEqual(s["book"], before["book"])
            book = s["book"]
            self.assertEqual(len(book["holdings"]), filled)
            self.assertEqual(len(book["trades"]), filled)
            self.assertEqual(
                book["cash"] + sum(h["cost"] for h in book["holdings"].values()), 10_000_000
            )
            kinds = dict(db.execute("SELECT kind, count(*) FROM evidence50 WHERE owner=1 GROUP BY kind"))
            self.assertEqual(kinds.get("fill", 0), filled)
            self.assertEqual(kinds.get("reject", 0), pending)
            self.assertEqual(kinds["request"], 10)
            self.assertEqual(bool(usage50.stop(s)), boundary == "network")
            self.assertNotIn(SECRET, market50.dump(s))
            authorize(b.d, {"id": s["id"]})
            for _ in range(18):
                b.drain()
                s = audit50.read(db)
                if sim.calls:
                    break
                sim.t += timedelta(seconds=15)
                b.d.poll(sim.t)
            self.assertFalse(b.errors)
            self.assertEqual(sim.calls, 0 if boundary == "network" else 1)
            self.assertEqual(s["book"]["trades"], book["trades"])
            self.assertEqual(s["serial"], 10 + sim.calls)
            self.assertEqual(
                [
                    r[0]
                    for r in db.execute("SELECT number FROM evidence50 WHERE kind='request' ORDER BY id")
                ],
                list(range(1, 11 + sim.calls)),
            )

    def run_boundaries(self, encrypted):
        for case in BOUNDARIES:
            with self.subTest(case=case):
                self.exercise(case, encrypted)

    def test_plain(self):
        self.run_boundaries(False)

    def test_sqlcipher(self):
        try:
            sql41.cipher()
        except ValueError:
            self.skipTest("SQLCipher is unavailable in this interpreter")
        self.run_boundaries(True)
