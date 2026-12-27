"""Offline, two-process cloud restart checks driven by tests/upgrade/upgrade29.py --source."""

import os
import socket
import subprocess
import sys
import tempfile
from datetime import timedelta
from itertools import product
from pathlib import Path
from unittest.mock import patch


def check_restarts(folder, previous, version, current, target, environment, legacy):
    # Both programs run in isolated interpreters. Only the synthetic profile is shared.
    cases = product(((version, previous), (target, current)), (0, 1, 800000, 999999), (False, True))
    for (prior, seed), micros, detach in cases:
        with tempfile.TemporaryDirectory(prefix="sr-cloud66-", dir=folder) as tmp:
            home = Path(tmp)
            (home / "fixture").write_text("synthetic", encoding="ascii")
            for step, app, expected in (("save", seed, prior), ("resume", current, target)):
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        Path(__file__).resolve(),
                        step,
                        prior,
                        expected,
                        str(micros),
                        str(int(detach)),
                        str(legacy),
                    ],
                    cwd=app,
                    env=environment(home),
                    timeout=60,
                    check=True,
                )
    print("Cloud restart checks passed · 16 profiles · 32 isolated processes", flush=True)


def resume(case, read, due):
    state = read(case.db)
    assert state["status"] == "paused" and case.d.auth is None
    assert case.d.page()["session"]["lastCall"] == "2026-12-14 09:31:25"
    assert state["serial"] == state["today"]["calls"] == 1 and state["today"]["callsLeft"] == 35
    assert not state["book"]["trades"] and not state["pending"]
    case.turn(0)
    assert not case.d.page()["authorized"] and not case.b.requests

    case.start({"id": 1})
    case.b.drain()
    case.now = due - timedelta(microseconds=1)
    case.turn(0)
    state = read(case.db)
    assert case.d.page()["authorized"] and not case.b.requests
    assert state["today"]["callsLeft"] == 35 and state["serviceWait"] == str(due)
    assert not state["book"]["trades"] and not state["pending"]

    # Allow the desk to prepare a fresh shortlist after the deadline.
    case.now = due
    for seconds in (0, 15, 15, 15):
        case.turn(seconds)
        if case.b.requests:
            break
    state = read(case.db)
    assert len(case.b.requests) == 1
    assert state["serial"] == state["today"]["calls"] == 2 and state["today"]["callsLeft"] == 34
    assert state["today"]["reports"] == state["today"]["errors"] == 1
    assert not state["book"]["trades"] and not state["pending"]


def worker():
    step, prior, expected, micros, detach, legacy = sys.argv[1:]
    home = Path(os.environ["STOCKRADAR_HOME"])
    assert home == home.resolve() and home.name.startswith("sr-cloud66-")
    assert (home / "fixture").read_text(encoding="ascii") == "synthetic"
    assert step in ("save", "resume") and detach in ("0", "1")
    source = Path.cwd().resolve()
    sys.path.insert(0, str(source))
    if step == "save" and expected in {"6.6.0", "6.6.1", "6.6.2"}:
        from radar import audit50, cloud50, core, safety41

        fixtures = Path(legacy).resolve()
        sys.path.insert(1, str(fixtures))
        import test_cloud50
    else:
        from radar.ai import audit as audit50
        from radar.ai import session_controller as cloud50
        from radar.app import core
        from radar.app import diagnostics as safety41
        from tests.unit import test_cloud50

        fixtures = source / "tests/unit"
    assert Path(test_cloud50.__file__).resolve() == fixtures / "test_cloud50.py"
    at = test_cloud50.at
    assert safety41.VERSION == expected
    for module in (audit50, cloud50, core, safety41):
        assert Path(module.__file__).resolve().is_relative_to(source / "radar")
    now = at(hms="09:30:55").replace(microsecond=int(micros))
    # 6.6.0 truncated subsecond times. An upgrade cannot recover that fraction.
    rounded = prior != "6.6.0" and now.microsecond != 0
    due = at(hms="09:34:26" if rounded else "09:34:25")
    case = test_cloud50.Integration()
    try:
        if step == "save":
            case.open_profile(home, now)
            state = case.fail_first(429, 180)
            assert case.now == now + timedelta(seconds=30)
            assert state["today"]["calls"] == state["serial"] == 1
            if detach == "1":
                case.d.detach()
            assert audit50.read(case.db)["status"] == ("paused" if detach == "1" else "running")
        else:
            case.open_profile(home, now + timedelta(seconds=40), resume=True)
            state = audit50.read(case.db)
            resume(case, audit50.read, due)
        assert case.a.home == home and state["serviceWait"] == str(due)
        assert not case.b.errors
        assert case.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not case.db.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        if not case.doCleanups():
            raise AssertionError("Failed to close the synthetic profile")


if __name__ == "__main__":
    with patch.object(socket.socket, "connect", side_effect=AssertionError("offline only")) as net:
        worker()
        net.assert_not_called()
