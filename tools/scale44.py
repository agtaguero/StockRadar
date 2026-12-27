"""Offline 30-symbol monitor replay across a holiday. Run with python -m tools.scale44."""

import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from radar.app.core import Core
from radar.base import channels as channels34
from radar.base import monitor_state
from radar.workers import monitor_worker as monitor
from radar.workers import reliability as quality44
from tests.unit.test_focus34 import quote


def run(home):
    (home / "mode").write_text("live")
    codes = [str(600000 + i) for i in range(30)]
    anchor = datetime(2026, 10, 20, 17)
    days = quality44.window(anchor)[::-1]
    assert len(days) == 20 and days[days.index("2026-09-30") + 1] == "2026-10-08"
    cfg = dict(monitor_state.DEFAULT, codes=codes, enabled=True, background=True)
    channels34.write(home / monitor.CONFIG, cfg)
    channels34.set_channel(
        home, dict(type="phone", consent=True, kind="wechat", token="offline-load-test"), 0
    )
    core = Core(home)
    book = {}

    def read(symbols, provider):
        # Every day, the first symbol fails for two minutes on all feeds. Another needs fallback.
        return {
            s: dict(quote(code=s[2:]), time=str(t), source="合成" + str(provider))
            for s in symbols
            if not (minute in (10, 11) and s[2:] == codes[0])
            and not (minute == 190 and len(symbols) == len(codes) and s[2:] == codes[1])
        }

    try:
        with (
            patch.object(monitor.feeds, "quote_page", read),
            patch.object(channels34, "send") as send,
            patch("socket.socket.connect", side_effect=AssertionError("unexpected network")),
        ):
            for n, day in enumerate(days, start=1):
                start = datetime.fromisoformat(day + " 09:30:00")
                for minute in range(241):
                    t = start + timedelta(minutes=minute + (90 if minute >= 120 else 0))
                    monitor.tick(home, core.db.connection, book, cfg, lambda: t)
                    if n == 10 and minute == 10:
                        channels34.write(home / monitor.HEART, book)
                        core.db.close()
                        core = Core(home)
                        book = channels34.read(home / monitor.HEART, strict=True)
                if n % 5 == 0:
                    print(day, n, "days", send.call_count, "synthetic receipts", flush=True)
            report = quality44.report(core, {}, anchor)
            assert report["count"] == report["complete"] == 20
            assert report["totals"]["asked"] == 144000 and report["totals"]["valid"] == 143960
            assert report["totals"]["incidents"] == 20
            assert sum(r["recoveries"] for r in report["codes"]) == 20
            assert len(report["codes"]) == 600 and all(r["price"] == 10 for r in report["codes"])
            assert len(report["providers"]) == 2 and all(r["days"] == 20 for r in report["providers"])
            assert send.call_count == 40 and report["receipts"] == {"accepted": 40}
            assert core.db.connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            print("20 days × 240 minutes × 30 symbols OK", report["totals"], report["receipts"])
    finally:
        core.db.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        run(Path(directory))
