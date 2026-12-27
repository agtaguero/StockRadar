"""Two long-lived interpreters use the normal monitor/collector calendar reload loop, offline."""

from datetime import datetime
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.base import sessions as trading
from radar.base import timing
from radar.market import calendar_updates as calendar17
from radar.workers import collector as collector41
from radar.workers import monitor_worker as sentinel34
from tests.unit.test_calendar17 import ARTICLE, INDEX


def reader(home, kind, pipe):
    with (
        patch.object(timing, "now", return_value=datetime(2026, 12, 1)),
        patch.object(trading, "BUILTIN_END", 2025),
        patch.object(trading, "_RANGES", {y: trading._RANGES[y] for y in (2024, 2025)}),
    ):
        observer = calendar17.Watcher(home)
        # Prime separate process caches before the first file exists.
        t = datetime(2026, 2, 23, 10)
        pipe.send(str(trading.previous_session(t.date())))
        try:
            while pipe.recv():
                changed = not observer.current()
                reloaded = observer.refresh()
                active = (
                    bool(sentinel34.interval(t, 5, 0))
                    if kind == "monitor"
                    else bool(collector41.target(collector41.DEFAULT, t.replace(hour=18)))
                )
                pipe.send(
                    (
                        changed,
                        reloaded,
                        trading.verified(t.date()),
                        trading.is_session(t.date()),
                        active,
                        str(trading.previous_session(t.date())),
                    )
                )
        finally:
            pipe.close()


def check(home):
    workers = []
    ctx = get_context("spawn")

    def compare(expected):
        for kind, p, pipe in workers:
            pipe.send(True)
            assert pipe.poll(15), (kind, p.exitcode)
            actual = pipe.recv()
            assert actual == expected, (kind, expected, actual)

    def stage(rows, permit):
        _, draft = calendar17.draft(home, dict(year=2026, periods=rows, workers=permit))
        calendar17.apply_draft(home, draft)

    try:
        for kind in ("monitor", "archive"):
            parent, child = ctx.Pipe()
            p = ctx.Process(target=reader, args=(home, kind, child))
            p.start()
            child.close()
            workers.append((kind, p, parent))
            assert parent.poll(20) and parent.recv() == "2026-02-20"
        rows = [dict(name=n, start=a, end=b) for n, a, b in trading._RANGES[2026]]
        rows[1]["end"] = "02-22"
        with (
            patch.object(timing, "now", return_value=datetime(2026, 12, 1)),
            patch.object(trading, "BUILTIN_END", 2025),
            patch.object(trading, "_RANGES", {y: trading._RANGES[y] for y in (2024, 2025)}),
        ):
            compare((False, False, False, True, False, "2026-02-20"))
            stage(rows, False)
            compare((True, True, False, True, False, "2026-02-13"))
            stage(rows, True)
            compare((True, True, False, True, True, "2026-02-13"))
            stage(rows, False)
            compare((True, True, False, True, False, "2026-02-13"))
            with patch.object(calendar17, "_fetch", side_effect=[INDEX, ARTICLE]):
                assert "替换" in calendar17.update(home)
            compare((True, True, True, False, False, "2026-02-13"))
            calendar17._cache(home, 2026).write_text("{}")
            compare((True, True, False, True, False, "2026-02-20"))
    finally:
        for _, p, pipe in workers:
            if p.is_alive():
                pipe.send(False)
            pipe.close()
            p.join(20)
            assert p.exitcode == 0
    print("Calendar worker reload, provisional opt-in, withdrawal and official correction OK")


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        check(Path(root))
