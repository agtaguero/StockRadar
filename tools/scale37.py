"""Offline 10,000-row GB18030 ledger exercise. Synthesizes 4,999 closed trading rounds and one open round."""

import csv
import tempfile
import time
from datetime import date
from pathlib import Path
from resource import RUSAGE_SELF, getrusage

from radar.app.core import Core
from radar.base import sessions as trading
from radar.portfolio import account as a
from radar.portfolio import execution_review as prof

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        home = root / "home"
        home.mkdir()
        (home / "mode").write_text("live")
        path = root / "private-placeholder.csv"
        day = date(2025, 1, 2)
        with path.open("w", encoding="gb18030") as file:
            w = csv.writer(file)
            w.writerow(a.DEFAULT_HEADER)
            w.writerow(
                [str(day), "", "入金", "", "", "", "", "", "1000000", "", "", "", "", "sr41-start", ""]
            )
            for k in range(50):
                for n in range(100):
                    name = f"{600000 + n:06}"
                    w.writerow(
                        [
                            str(day),
                            "10:30:22",
                            "买入",
                            name,
                            "合成",
                            100,
                            10,
                            "",
                            "",
                            5,
                            0,
                            0,
                            0,
                            f"b-{k}-{n}",
                            "全量测试",
                        ]
                    )
                day = trading.next_session(day)
                for n in range(100):
                    if k == 49 and n == 99:
                        break
                    name = f"{600000 + n:06}"
                    w.writerow(
                        [
                            str(day),
                            "10:30:22",
                            "卖出",
                            name,
                            "合成",
                            100,
                            11,
                            "",
                            "",
                            5,
                            0,
                            0,
                            0,
                            f"s-{k}-{n}",
                            "全量测试",
                        ]
                    )
                day = trading.next_session(day)
        c = Core(home)
        st = time.monotonic()
        inputs = a.fmt.file_rows(path)
        page, stage = a.preview(c, *inputs, "CSV")
        print(
            page["total"],
            len(page["rows"]),
            len(page["errors"]),
            page["summary"],
            len(a.dump(page)),
            time.monotonic() - st,
            flush=True,
        )
        assert not page["errors"] and len(page["rows"]) == 10000
        assert page["summary"]["cash"] == 1000000 + 4999 * 90 - 1005 and page["summary"]["held"] == 1
        bid = a.commit(c, stage, dict(confirm=True, token=page["token"]))
        c.db.close()
        c = Core(home)
        print("commit and reopen", time.monotonic() - st, flush=True)
        original = a.calculate(c)
        assert original["summary"]["cash"] == page["summary"]["cash"]
        assert original["summary"]["realized"] == 4999 * 90
        assert len(original["positions"]) == 1
        assert original["summary"]["equity"] is None
        preview, _ = a.preview(c, *inputs, "CSV")
        assert not preview["rows"] and len(preview["ignored"]) == 10000
        print("repetition", time.monotonic() - st, flush=True)
        data = prof.request(c, "profile40", {})
        print("profile", data["summary"], len(a.dump(data)), time.monotonic() - st, flush=True)
        assert (
            data["summary"]["count"] == 5000
            and data["summary"]["closed"] == 4999
            and data["summary"]["pnl"] == 4999 * 90
        )
        a.undo(c, dict(confirm=True, id=bid))
        assert not a.entries(c.db.connection)
        with path.open("a", encoding="gb18030") as f:
            csv.writer(f).writerow(
                [str(day), "", "入金", "", "", "", "", "", "500", "", "", "", "", "extra", ""]
            )
        try:
            a.fmt.file_rows(path)
        except ValueError as e:
            assert "10000" in str(e)
        else:
            raise RuntimeError("10001 rows accepted")
        assert c.db.connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        c.db.close()
        print(
            "OK 10k ledger",
            round(time.monotonic() - st, 2),
            "s, peak RSS",
            round(getrusage(RUSAGE_SELF).ru_maxrss / 1024, 2),
            "MiB",
            flush=True,
        )
