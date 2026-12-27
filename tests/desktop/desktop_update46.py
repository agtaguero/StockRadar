"""Checks the public update UI on both desktops, isolated from the network and personal files."""

from contextlib import contextmanager
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from radar.app import deb_install, native_dialogs
from radar.app import releases as update
from radar.base import host
from radar.base import release_signature as sig
from tests.support.desktop_kit import run
from tests.unit.test_update46 import fixture

key = Ed25519PrivateKey.generate()
body = b"offline test file" * 120000
requests = []


@contextmanager
def stream(route, stop, size=None):
    requests.append(route.name)
    if size is None:
        route.version = "9.0.8"
        yield [fixture(key, body, host.WINDOWS).encode()]
        return

    def blocks():
        for start in range(0, len(body), 65536):
            if stop.wait(0.04):
                raise update.Cancelled
            yield body[start : start + 65536]

    yield blocks()


def schedule(win):
    # Run auto-check shortly after the real WebChannel becomes ready.
    win.updater.timer.start(300)


with (
    patch.object(sig, "PUBLIC_KEY", key.public_key().public_bytes_raw()),
    patch.object(deb_install, "supported", return_value=True),
    patch.object(
        deb_install, "authorize", side_effect=deb_install.InstallationError(deb_install.MESSAGES[126])
    ) as auth,
    patch.object(update, "stream", side_effect=stream),
    patch.object(
        native_dialogs, "confirm", side_effect=[native_dialogs.Cancel, None, native_dialogs.Cancel]
    ) as confirm,
):
    run(
        "update46",
        r"""
const action=key=>click('#update46 [data-update46="'+key+'"]');
const dialog=()=>q('#update46[open]');
const status=()=>RadarUI.call('updates46',{action:'status'});
await until(()=>q('#notice46'));
check(q('#notice46').innerText.includes('9.0.8'),'background message');
await click('#notice46 [data-update46="open"]');
await until(()=>dialog());
check(q('#auto46').checked,'default opt in');
check(q('.up-pick [aria-pressed=true] strong').innerText.includes('推荐'),'preferred package');
await shot('offered');
await click('#auto46');
check(!(await status()).enabled,'persist opt out');
await action('skip');
check((await status()).skipped&&!q('#openUpdate46').classList.contains('has-update'),'ignored version');
await action('check');
await until(()=>q('#update46 [data-update46=skip]'),'manual recheck');
await action('pick1');
await action('download');
await until(()=>q('#bar46')?.value>0,'progress');
await shot('progress');
await action('cancel');
await until(()=>q('#updateTitle46').innerText.includes('已取消'),'cancelled');
await action('download');
await action('close');
await until(()=>q('#notice46')?.innerText.includes('校验通过'),'background completion');
await click('#notice46 [data-update46="open"]');
check(q('[data-update46=folder]')&&!q('[data-update46=install]'),'portable handoff');
await shot('portable');
await action('check');
await until(()=>q('[data-update46=pick0]'),'choose installation');
await action('pick0');
await action('download');
await until(()=>q('[data-update46=install]'),'verified installer');
await shot('verified');
if(!(await status()).windows){
  check(q('[data-update46=install]').innerText==='安装并重启','explicit installation');
  check(!q('.up-more').open,'hide advanced options');
  await click('.up-more summary');
  await action('copy');
  await until(()=>q('#problem46').innerText.includes('已复制 apt'),'copy Linux install command');
  await click('.up-more summary');
}
await action('install');
await until(()=>q('#problem46')?.innerText.includes('已取消安装'),'confirmation cancelled');
if(!(await status()).windows){
  await action('install');
  await until(()=>q('#problem46')?.innerText.includes('已取消系统授权'),'authorization cancelled');
  check((await status()).phase==='ready'&&dialog(),'retained verified package');
  await shot('retry',true);
  await click('.up-more summary');
  await action('system');
  await until(()=>q('#problem46')?.innerText.includes('已取消安装'),'installer cancelled');
}
check(!(await status()).enabled,'manual checks cannot silently turn on background checks');
await action('close');
await open('vault41',{tab:'check'});
await act('updates46');
await until(()=>dialog());
check(!q('#auto46').checked,'shared update state');
await action('close');
await until(()=>!dialog());
""",
        configure=schedule,
    )
    assert confirm.call_count == (1 if host.WINDOWS else 3)
    assert auth.call_count == (0 if host.WINDOWS else 1)
    assert requests.count(update.CHANNELS[host.WINDOWS]) == 3, requests
