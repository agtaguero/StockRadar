"""Browse timely recommendations, visible missing data and original editions without waiting a year."""

from datetime import datetime
from threading import Event
from unittest.mock import patch

from radar.base import sessions as trading
from radar.base import timing
from radar.market import close_series as observations50
from radar.market.snapshots import INDEX, stamp
from radar.research import close_review as daily50
from tests.support.desktop_kit import Core, run
from tests.unit.test_daily50 import P, S, quote, snapshot

NOW = datetime(2026, 12, 14, 18)


def library(folder):
    c = Core(folder)
    try:
        c.switch("live")
        c.db.configure({"auto": False, "dailyBackup": False})
        db = c.db.connection
        day = NOW.date()
        days = []
        for _ in range(19):
            days.append(day)
            day = trading.previous_session(day)
        for i, d in enumerate(reversed(days)):
            if i == 6:
                continue
            t = datetime.combine(d, NOW.time())
            prices = []
            for code, name, base in ((S, "合成甲", 10), (P, "合成乙", 15)):
                if code == P and i == 11:
                    continue
                p = round(base + i * 0.20, 2)
                prices.append(
                    quote(
                        code,
                        p,
                        t,
                        name=name,
                        low=p - 0.23,
                        high=p + 0.01,
                        open=p - 0.17,
                        prev=round(p - 0.2, 2),
                    )
                )
            if i != 4:
                prices.append(quote(INDEX, 4000 + i, t, prev=3999 + i))
            report, quotes, _ = daily50.calculate(
                folder / "live.sqlite3",
                snapshot(*prices),
                c.config,
                t,
                False,
                False,
                Event(),
                lambda _: None,
            )
            report["created"] = stamp(t)
            daily50.record(db, report, quotes)
            if i == 18:
                with db:
                    observations50.flag(db, str(d), [S])
            if i in (1, 14):
                report["created"] = stamp(NOW)
                report["groups"]["short"].update(total=0, picks=[])
                daily50.record(db, report, quotes)
    finally:
        c.db.close()


with patch.object(timing, "now", return_value=NOW):
    run(
        "history50",
        r"""
await open('ideas50');
await until(()=>q('main .w50-conflicts'),'price conflict banner');
check(visible().includes('收盘记录冲突')&&q('main .w50-conflicts').innerText.includes('600519'),'archive conflict details');
await shot('conflict');
await act('horizon','short');
await click('main [data-a=dailySettings50]');
await click('#overlay [data-v="scope.all"]');
await until(()=>RadarUI.state().config.tech&&RadarUI.state().config.growth);
await click('#overlay [data-a=close]');
check(visible().includes('本版范围 · 沪深主板')&&visible().includes('下次复盘 · 沪深主板、创业板、科创板'),'retained edition scope');
await shot('boards');
await act('history');
await until(()=>visible().includes('入选日')&&q('main [data-do=edition]'),'historical results');
check(visible().includes('未正常发布 1 日'),'publication gap');
check(visible().includes('缺收盘'),'incomplete group');
await shot('one');
await act('paginate','history|1');check(visible().includes('缺当日复盘'),'missing day');
await shot('more');
await act('duration','5');
await until(()=>visible().includes('观察 5 个交易日')&&q('main [data-do=edition]'));
await shot('five');
await act('horizon','long');check(visible().includes('当日无候选'),'long needs reports');
await act('horizon','short');
await act('duration','1');
await until(()=>visible().includes('观察 1 个交易日')&&q('main [data-do=edition]'));
const old=q('main [data-do=edition]').dataset.value.split('|');
await act('edition');
check(q('main [name=day50]').value===old[0]&&q('main [name=version50]').value===old[1],'link to edition');
await shot('reopen');
""",
        prepare=library,
        configure=lambda win: win.updater.timer.stop(),
    )
