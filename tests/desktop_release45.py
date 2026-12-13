"""Verify a disposable signed DEB with the actual desktop dialogs and reject a damaged copy."""

from unittest.mock import patch

from desktop_kit import run
from test_signature45 import Authenticity

from radar import native41

case = Authenticity()
try:
    case.setUp()
    case.manifest.write_bytes(case.raw)
    case.sidecar.write_bytes(case.key.sign(case.deb.read_bytes()))
    broken = case.dir / "changed.deb"
    broken.write_bytes(case.deb.read_bytes() + b"X")
    (case.dir / "changed.deb.sig").write_bytes(case.sidecar.read_bytes())
    selected = iter([case.manifest, case.deb, broken])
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
