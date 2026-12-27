from unittest.mock import patch

from radar.app.core import Core
from tests.support.desktop_kit import run


def prepare(path):
    c = Core(path)
    c.switch("live")
    c.db.configure(dict(auto=False))
    c.db.close()


with (
    patch("radar.workers.monitor_worker.start"),
    patch("radar.base.channels.send", return_value="模拟渠道已接收") as sent,
):
    run(
        "focus34",
        r"""
await open('focus34');
check(visible().includes('已暂停'),'no auto');
await act('tab','config');
enter('enabled',true);
await submit('save');
check(q('.sr-alert').innerText.includes('没有重点股票'),'empty scope');
enter('codes','600036，000001');
enter('interval',3);enter('background',true);
await shot('options',true);
await submit('save');
check(visible().includes('600036')&&visible().includes('3 秒'),'list');
await shot('board');
await act('pause');
check(visible().includes('已暂停'),'paused');
await act('tab','phone');
enter('token','offline-test-channel');
await submit('phone');
check(!q('input[type=password]').value&&q('.sr-alert').innerText.includes('授权'),'consent and wipe');
enter('token','offline-test-channel');enter('consent',true);
await submit('phone');
check(!q('input[type=password]').value&&!q('main').innerHTML.includes('offline-test-channel'),'no echo');
await act('preview');
await shot('consent');
await act('send');await until(()=>visible().includes('模拟渠道已接收'));
await act('remove');
check(!q('[data-do=preview]'),'revoked');
await act('tab','quote');
enter('url','http://example.invalid');enter('consent',true);enter('token','offline-only');
await submit('quote');
check(q('.sr-alert').innerText.includes('HTTPS'),'reject insecure');
enter('url','https://example.invalid/quotes');enter('token','offline-only');await submit('quote');
check(visible().includes('已授权'),'licensed');
await act('remove');
""",
        prepare,
    )
    sent.assert_called_once()
