"""An actual sparse WebChannel stream, delayed classic rankings and interrupted delivery."""

import json
import os
from contextlib import ExitStack
from datetime import timedelta
from time import perf_counter
from unittest.mock import patch

from radar.app import core, desktop_window, web_bridge
from radar.base import timing
from radar.market import data_center as center17
from radar.market import quotes as feeds
from radar.market.snapshots import dump
from radar.strategy import rating_warmup as ratings50
from tests.support.desktop_kit import Core, run
from tests.unit.test_cloud50 import SYMBOLS
from tests.unit.test_daily50 import D, quote, series

N = int(os.getenv("SR_RATING_ROWS", "640"))
assert 500 <= N <= len(SYMBOLS)
codes = SYMBOLS[:N]
CLOCK = [D]
seen = []
bridge = []
start = []


def prepare(path):
    (path / "mode").write_text("live")
    c = Core(path)
    try:
        c.db.configure(dict(auto=False, dailyBackup=False, growth=True, tech=True))
        db = c.db.connection
        center17.write(db, "review50", dict(enabled=False, network=False))
        bars = [(b, dump(b)) for b in series(n=60)]
        with db:
            # Bulk fixture only. Exercise the Store's normal history triggers and a real reopen.
            db.executemany(
                "INSERT INTO quotes VALUES(?,?,?)",
                (
                    (k, q["time"], dump(q))
                    for i, k in enumerate(codes)
                    for q in [quote(k, name=f"合成测试{i}", source="本地 CSV", initials="HCCS")]
                ),
            )
            db.executemany(
                "INSERT INTO bars VALUES(?,?,?,?,1)",
                ((k, b["date"], b["close"], raw) for k in codes for b, raw in bars),
            )
    finally:
        c.db.close()
    start.append(perf_counter())


def configure(window):
    window.updater.timer.stop()
    bridge.append(window.bridge)

    def size(raw):
        if "frame50" in raw:
            item = json.loads(raw)
            if "frame50" in item:
                seen.append((len(raw.encode()), item["frame50"]["base"]))

    window.bridge.changed.connect(size)


original = desktop_window.LocalPage.javaScriptConsoleMessage


def event(page, level, message, *args):
    if not message.startswith("fixture50 "):
        return original(page, level, message, *args)
    op = message.split(" ")[1]
    print(op, round((perf_counter() - start[0]) * 1000, 1), "ms", flush=True)
    b = bridge[0]
    if op == "input":
        # Release a deliberately slow first chunk, independent of startup speed.
        ratings50.INTERVAL_MS = 1
        b.ratings.timer.start(1)
        return
    if op == "partial":
        CLOCK[0] += timedelta(seconds=1)
        b.core.accept([quote(codes[-1], 10.22, t=CLOCK[0])], evaluate=False)
    elif op == "interrupted":
        # Drop one frame. Applying a patch to the wrong baseline would corrupt the last row.
        CLOCK[0] += timedelta(seconds=1)
        b.core.accept([quote(codes[-1], 10.24, t=CLOCK[0])], evaluate=False)
        b.frames.pack(dict(state=b.snapshot()))
    elif op == "stale":
        CLOCK[0] += timedelta(days=1)
    b.send(state=b.snapshot())


with ExitStack() as stack:
    for module in (core, timing, feeds, web_bridge):
        stack.enter_context(patch.object(module, "now", side_effect=lambda: CLOCK[0]))
    stack.enter_context(patch.object(ratings50, "INTERVAL_MS", 30000))
    stack.enter_context(patch.object(desktop_window.LocalPage, "javaScriptConsoleMessage", event))
    stack.enter_context(patch.object(feeds, "get_text", side_effect=AssertionError("unexpected network")))
    run(
        "ratings50",
        r"""
const state=()=>RadarUI.state(), size=state().quotes.length, last=()=>state().quotes.at(-1);
check(state().scoreStatus?.remaining===size&&!state().signals.length&&!state().picks.length,'initial ranking');
await click('[data-w51=tab][data-id="activity.ideas"]');
await until(()=>visible().includes('核对经典评分'),'progress in visible ranking tab');
await click('[data-w51=tab][data-id="activity.rule"]');
await until(()=>q('#home-rule-search')?.getClientRects().length,'monitor tab');
const f=q('#home-rule-search');f.focus();field('#home-rule-search','合成测试43');
check(q('[data-choose-home]')?.getClientRects().length&&state().scoreStatus?.remaining,'input before score');
await shot('pending');
// The shared screenshot helper blurs the field to suppress the blinking caret.
f.focus({preventScroll:true});
f.setSelectionRange(2,4);
console.info('fixture50 input');
await until(()=>state().signals.length===2*size&&!state().scoreStatus,'complete ranking');
check(state().picks.length>0&&state().quotes.length===size,'all picks');
console.info('fixture50 partial');
await until(()=>last().price===10.22,'last-row update');
console.info('fixture50 interrupted');
await until(()=>last().price===10.24,'recover after lost reference');
check(document.activeElement===f&&q('#home-rule-search')===f&&f.value==='合成测试43','field intact');
check(f.selectionStart===2&&f.selectionEnd===4,'selection intact');
await shot('recovered');
console.info('fixture50 stale');
await until(()=>state().stale===size&&last().quality==='已过期'&&!state().signals.length,'quote expiry');
await click('[data-a=mode]');await click('[data-a=switch][data-v=demo]');
await until(()=>state().mode==='demo'&&state().quotes.length<size&&!state().scoreStatus,'switch library');
check(!visible().includes('合成测试43'),'no cross-library data');
""",
        prepare=prepare,
        configure=configure,
        timeout=110000,
    )
print("push sizes", seen)
assert any(size < 20000 and base for size, base in seen)
assert any(not base for _, base in seen)
