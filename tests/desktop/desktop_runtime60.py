"""Exercise the real Qt bridge and real encrypted files with scripted native chooser answers."""

import secrets
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from radar.app import core
from radar.app import exchange as exchange60
from radar.app import native_dialogs as native41
from radar.strategy import versions as strategy54
from tests.support.desktop_kit import run

with tempfile.TemporaryDirectory() as root, ExitStack() as stack:
    root = Path(root)
    src = core.Core(root / "second")
    inbound = root / "from.srsync"
    outbound = root / "to.srsync"
    key = secrets.token_urlsafe(14)
    try:
        src.db.watch("600036", "黑名单", "本机模拟笔记")
        for i in range(34):
            src.db.watch(f"601{i:03}", "自选")
        strategy54.save(src.db.connection, strategy54.build())
        exchange60.export(src.home, "demo", inbound, key, list(exchange60.ORDER), notes=True)
    finally:
        src.db.close()
    stack.enter_context(patch.object(native41, "confirm"))
    stack.enter_context(patch.object(native41, "new_password", return_value=key))
    stack.enter_context(patch.object(native41, "answer", return_value=key))
    stack.enter_context(patch.object(native41, "file_name", return_value=str(outbound)))
    stack.enter_context(
        patch.object(native41.QFileDialog, "getOpenFileName", return_value=(str(inbound), ""))
    )

    def configure(win):
        win.continuity.tray_available = lambda: True

    run(
        "runtime60",
        r"""
await until(()=>!RadarUI.state().jobs.length,'startup');
document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'B',ctrlKey:true,shiftKey:true,bubbles:true,cancelable:true}));
await ready('runtime60');
check(visible().includes('关闭主窗口')&&visible().includes('退出应用'),'settings');
await act('tray60');check(visible().includes('转入托盘'),'tray');
await act('tray60');check(visible().includes('退出应用'),'quit');
await shot('tasks');
await act('tab60','sync');await shot('sync');
enter('watch',false);
check(q('main [name=notes]').disabled&&q('main [data-submit=export60] [type=submit]').disabled,'scope');
enter('positions',true);
await submit('export60');check(visible().includes('已加密导出'),'saved');
await act('preview60');check(visible().includes('合并前确认 · 已选 0 项'),'safe defaults');
await shot('compare');
await act('page60',1);
check(visible().includes('第 2 /'),'paging');
enter('kind','conflict');await submit('filter60');
check(visible().includes('600036'),'conflict');
await act('detail60');
check(visible().includes('本机模拟笔记')&&visible().includes('逐项核对'),'check private note');
await shot('note');
await act('closeDetail60');
check(!visible().includes('本机模拟笔记')&&q('[data-do=adds60]').disabled,'hidden detail');
await act('pick60');check(visible().includes('已选 1 项'),'chosen');
await act('none60');check(visible().includes('已选 0 项'),'cleared');
const search=q('main [name=term]');search.focus();enter('term','策略');
search.dispatchEvent(new KeyboardEvent('keydown',{key:'B',ctrlKey:true,shiftKey:true,bubbles:true,cancelable:true}));
check(q('main [name=term]')===search&&search.value==='策略','draft');
enter('term','');enter('kind','diff');enter('group','strategies');await submit('filter60');
await act('detail60');
check(q('.rt60-detail')?.innerText.includes('评分因子'),'check imported definition');
await shot('definition');await act('closeDetail60');
await act('adds60');check(visible().includes('已选 1 项'),'strategy');
await act('apply60');
check(visible().includes('已合并 1 项'),'merged');
await shot('done');
await act('preview60');enter('kind','same');enter('group','strategies');await submit('filter60');
check(visible().includes('多因子')||visible().includes('因子 · '),'idempotent');
await act('drop60');await act('tab60','tasks');await shot('returned');
""",
        configure=configure,
    )
    saved = exchange60.load(root / "second", "demo", outbound, key)
    assert set(saved["items"]) == {"positions"}
