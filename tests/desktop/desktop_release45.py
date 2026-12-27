"""Verify a disposable signed package in the desktop and reject a damaged copy."""

import os
from unittest.mock import patch

from radar.app import native_dialogs as native41
from tests.support.desktop_kit import run

if os.name == "nt":
    from tests.unit.test_windows45 import WindowsRelease as Authenticity
else:
    from tests.unit.test_signature45 import Authenticity

case = Authenticity()
try:
    case.setUp()
    if os.name == "nt":
        payload, broken = case.files
        broken.with_name(broken.name + ".sig").write_bytes(case.key.sign(b"different"))
    else:
        case.manifest.write_bytes(case.raw)
        payload = case.deb
        case.sidecar.write_bytes(case.key.sign(payload.read_bytes()))
        broken = case.dir / "changed.deb"
        broken.write_bytes(payload.read_bytes() + b"X")
        (case.dir / "changed.deb.sig").write_bytes(case.sidecar.read_bytes())
    selected = iter([case.manifest, payload, broken])
    with patch.object(
        native41.QFileDialog, "getOpenFileName", side_effect=lambda *_: (str(next(selected)), "")
    ):
        run(
            "release45",
            r"""
await open('vault41',{tab:'check'});
await act('update41');
check(visible().includes('清单签名有效')&&visible().includes('尚未检查安装包'),'signed manifest only');
await act('update41');
check(visible().includes('安装包签名有效')&&visible().includes('版本相同'),'signed package');
q('#vault41View details').open=true;
q('#releaseResult45').scrollIntoView({block:'center'});
await shot('verified');
await act('update41');
check(!q('#releaseResult45')&&q('.sr-alert').innerText.includes('签名无效'),'reject altered file without stale pass');
await act('dismiss');
document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'F1',bubbles:true,cancelable:true}));
await until(()=>q('.help41 article h2'));
check(q('.help41 article h2').textContent.includes('版本更新'),'upgrade context');
await click('.help41 [data-a=close]');await act('tab','backup');
check(visible().includes('迁移包'),'backup');
""",
        )
finally:
    case.doCleanups()
