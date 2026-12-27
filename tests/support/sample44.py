"""Inspect monitor coverage, diagnostics, local history and wired navigation with synthetic data."""

from datetime import datetime, timedelta

from radar.app.core import Core
from radar.portfolio import account as account37
from radar.workers import reliability as quality44
from tests.unit.test_focus34 import C, T, quote

END = T.replace(hour=18)


def prepare(path):
    core = Core(path)
    core.switch("live")
    core.db.configure(dict(auto=False, dailyBackup=False))
    db = core.db.connection
    days = quality44.window(END)
    for i, day in enumerate(days):
        if i == 4:
            continue
        now = datetime.fromisoformat(day + " 09:45:00")
        codes = [C, "000001"]
        quotes = [dict(quote(), time=str(now - timedelta(seconds=3)))]
        if i % 3:
            quotes.append(dict(quote(code=codes[1]), time=str(now - timedelta(seconds=5))))
        stats = [
            dict(source="行情源 A · 演示", asked=2, valid=len(quotes), error=False, ms=200 + i * 10)
        ]
        if len(quotes) < 2:
            stats.append(dict(source="行情源 B · 演示", asked=1, valid=0, error=True, ms=520))
        quality44.record(db, now, codes, quotes, {}, {}, stats)
    with db:
        db.execute(
            """INSERT INTO delivery43(event,audience,channel,kind,code,message,created,state,attempts,last)
        VALUES('sample','local','wechat','断报',?,'合成回执',?,'unknown',1,?)""",
            (C, str(T), str(T)),
        )
    page, stage = account37.preview(
        core,
        {},
        [(1, dict(side="opening", qty=100, code=C, date="2026-12-07", price=10, fee=0))],
        "样例",
    )
    account37.commit(core, stage, dict(token=page["token"], confirm=True))
    core.db.close()
