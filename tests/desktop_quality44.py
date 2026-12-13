"""Inspect monitor coverage, diagnostics, local history and wired navigation with synthetic data."""

from datetime import datetime, timedelta
from unittest.mock import patch

from desktop_kit import run
from test_focus34 import C, T, quote

from radar import account37, quality44
from radar.core import Core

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


with (
    patch("radar.timing.now", return_value=END),
    patch("radar.sentinel34.start"),
    patch("radar.collector41.sentinel34.start"),
):
    run(
        "quality44",
        r"""
await open('focus34',{tab:'quality'});
check(visible().includes('19 / 20 日'),'missing sample');
await shot('history');
await act('part44','sources');
check(visible().includes('行情源 A')&&visible().includes('行情源 B'),'providers');
await shot('source');
await act('part44','days');
await act('date44','2026-12-11');
check(visible().includes('000001'),'missing code');
enter('code','600036');await submit('symbol44');
check(!visible().includes('000001')&&visible().includes('600036'),'code filter');
await shot('code');
await act('part44','alerts');await act('measure44');
await until(()=>visible().includes('没有到期'));
await shot('maturity');
await act('tab','delivery');
check(visible().includes('回执不明'),'delivery');
await shot('delivery');
await open('account37');
check(visible().includes('未纳入'),'ledger scope');
await shot('ledger');
q('[data-do="go"][data-value*="focus34"]').click();await ready('focus34');
check(!q('input[name=ledger]').checked,'must opt in');
enter('ledger',true);await submit('save');
check(visible().includes('600036'),'ledger scope saved');
await open('account37');
q('[data-do="go"][data-value*="collector41"]').click();await ready('collector41');
check(!q('input[name=ledger]').checked,'post close must opt in separately');
await shot('collector');
RadarUI.navigate('center17');await click('[data-c17=quality44]');await ready('focus34');
check(visible().includes('最近 20 个交易日'),'jump from data center');
""",
        prepare,
    )
