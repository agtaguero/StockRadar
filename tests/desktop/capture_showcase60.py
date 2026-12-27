"""Capture the public README from an isolated offline desktop, without user files."""

import argparse
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from radar.ai import transport as transport29
from radar.market import quotes as feeds
from tests.support.desktop_kit import offline_libraries, run

STEPS = r"""
const save=async name=>{
 check(!RadarUI.live(),'demo only');
 await delay(370);
 await shot(name);
};
await until(()=>q('#s51today')&&!RadarUI.state().jobs.length);
await save('overview');
await click('[data-w51=tab][data-id="mine.position"]');
field('#home-rule-search','平安');
field('#home-position-search','贵州');
await save('picker');
await click('[data-a=finder35]');await until(()=>q('#find35'));
await save('tools');RadarUI.closeModal();
await open('profile50',{code:'600519'});
RadarUI.Guide51.research();
await until(()=>q('#r662question')?.offsetHeight);
await click('[data-r662=exercise]');await until(()=>q('[data-r662=start]'));
await click('[data-r662=start]');await until(()=>q('#r662summary .r662-cite'));
check(q('#r662summary').innerText.includes('演练小结'),'offline example');
await save('assistant');
await click('[data-r662=clear]');
await click('[data-g51=min]');
RadarUI.navigate('market');await until(()=>q('main [data-code]'));
await click('main [data-code]');await until(()=>q('#chart canvas'));
await save('chart');RadarUI.closeModal();
await open('review50');
await until(()=>all('.brief65 dd').length===4,'complete close summary');
await save('review');
await open('ideas50');
await until(()=>['short','swing','long'].every(kind=>
  all('.ideas65 [data-kind="'+kind+'"] [data-do=ideaJump]').length===5),'all three groups');
await save('ideas');
await act('open64','short');
await until(()=>q('form[data-submit=start64]'),'scorecard');
await submit('start64');
await until(()=>q('.results64')&&!q('[data-do=stop64]'),'completed check');
check(visible().includes('示例')&&q('.results64').innerText.includes('历史表现'),'demo results only');
await save('scorecard');
await act('return64');
await open('factor53');await submit('scan53');await until(()=>q('[data-do=why53]'));
await save('screener');
await open('cloud50');await act('example');
await until(()=>q('.c50-example-day')&&visible().includes('人工预设'));
await act('exampleDay','4');
const scene=q('.c50-example-day');scene.querySelector('details').open=true;
scene.scrollIntoView({block:'start'});await save('week');
q('[data-curve-act=trough]').click();
q('[data-path50]').closest('section').scrollIntoView({block:'center'});
await save('curve');await act('leaveExample');
RadarUI.navigate('replay23',{code:'601899'});
await click('#rpSetup .primary');await until(()=>q('#rpChart'));
await save('practice');
"""


def capture():
    folder = Path(os.environ["SR_SHOTS"])
    if any(folder.glob("demo60-*.png")):
        raise SystemExit("请使用新的截图目录，以免覆盖以前的示例")
    with (
        patch.object(feeds, "get_text", side_effect=AssertionError("network")) as quotes,
        patch.object(transport29, "chat", side_effect=AssertionError("cloud")) as chat,
        patch.object(transport29, "request", side_effect=AssertionError("plan")) as plan,
        patch("urllib.request.urlopen", side_effect=AssertionError("network")) as network,
    ):
        run(
            "demo60",
            STEPS,
            prepare=offline_libraries,
            configure=lambda w: w.updater.timer.stop(),
            timeout=95000,
        )
        assert not (quotes.called or chat.called or plan.called or network.called)
    page = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")
    expected = set(re.findall(r"!\[[^\]]*\]\(docs/images/([\w-]+\.png)\)", page))
    found = {p.name.removeprefix("demo60-") for p in folder.glob("demo60-*.png") if p.stat().st_size}
    assert found and expected == found, (expected - found, found - expected)
    print(f"{len(found)} README examples OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只在临时目录中验证所有插图")
    if parser.parse_args().check:
        with TemporaryDirectory(prefix="showcase-") as tmp, patch.dict(os.environ, SR_SHOTS=tmp):
            capture()
    elif os.environ.get("SR_SHOTS"):
        capture()
    else:
        parser.error("请指定一个新的临时截图目录 SR_SHOTS")
