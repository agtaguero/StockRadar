"""6.6.2 暂停三批持仓，当前源码恢复后卖出，核对原版直接卖出及冻结账本。"""

import json
import os
import sys
import tempfile
from copy import deepcopy
from datetime import datetime
from pathlib import Path

SALE = 8  # paper50 的第九步，卖出前两批的 700 股和 200 股。当天新买的 500 股不可卖。


def check_lot_upgrade(folder, previous, current, environment):
    from tests.support.parity import compare, isolated_result

    def sample(name):
        path = current / "tests/fixtures" / f"ledger_{name}_6_6_2.json"
        return json.loads(path.read_text("utf-8"))["paper50"]

    case = json.dumps(sample("inputs")).encode()
    expected = sample("expected")
    with tempfile.TemporaryDirectory(prefix="sr-lots-", dir=folder) as tmp:
        home = Path(tmp).resolve()
        (home / "runtime").mkdir(mode=0o700)
        direct = isolated_result(__file__, home, previous, "seed", environment, case)
        resumed = isolated_result(__file__, home, current, "resume", environment, case)
    compare(expected["trades"][4], resumed.pop("receipt"), "paper50.sale")
    compare(expected["states"][SALE], resumed.pop("account"), "paper50.account")
    compare(direct, resumed, "paper50.upgrade")
    print("6.6.2 分批持仓恢复后卖出 900 股 · 批次、成本、费用、盈亏和可卖数量一致", flush=True)


def _apply(state, step, engine, inputs, parse):
    now = datetime.fromisoformat
    t = now(step["at"])
    if step["kind"] == "close":
        engine.mark(state, t, step["quotes"])
        engine.roll(state, t, confirmed=True)
        return
    code = step["code"]
    packet = inputs.decision_message(state, {code: step["proposal"]}, t, {})
    plan = parse(json.dumps(step["response"], ensure_ascii=False, sort_keys=True), "decide", packet)
    before = len(state["book"]["trades"])
    state["serial"] += 1
    engine.accept(state, plan, packet, now(step["accepted"]), sources={code: step["proposal"]["source"]})
    if len(state["book"]["trades"]) != before:
        raise AssertionError("决策时已提前成交")
    engine.mark(state, now(step["at_mark"]), step["quotes"])
    if state["pending"]:
        raise AssertionError("报价到达后仍有未处理委托")


def _worker(step, source):
    home = Path.cwd()
    if (
        step not in ("seed", "resume")
        or not home.name.startswith("sr-lots-")
        or str(home) != os.environ["HOME"]
        or str(home) != os.environ["STOCKRADAR_HOME"]
        or (step == "seed" and set(home.iterdir()) != {home / "runtime"})
        or (home / "live.sqlite3").exists() != (step == "resume")
    ):
        raise SystemExit("请通过 tests.upgrade.upgrade29 --source 运行")

    def offline(event, args):
        if event.startswith("socket.") or event in ("urllib.Request", "os.system", "subprocess.Popen"):
            raise SystemExit(f"离线核验禁止 {event}")

    sys.addaudithook(offline)
    sys.path.insert(0, str(source))
    if step == "seed":
        from radar import audit50 as audit
        from radar import core
        from radar import paper50 as engine
        from radar import pilot50 as inputs

        parse = inputs.parse
        (home / "mode").write_text("live")
    else:
        from radar.ai import audit
        from radar.ai import cloud_engine as engine
        from radar.ai import decision_inputs as inputs
        from radar.ai.decision_protocol import parse
        from radar.app import core
        from tests.support.ledger_replay import mark_book, staged_position, staged_trade

    for module in (core, audit, engine, inputs):
        if not Path(module.__file__).resolve().is_relative_to(source / "radar"):
            raise RuntimeError(f"导入了其他版本的 {module.__name__}")

    case = json.load(sys.stdin)
    sale = case["actions"][SALE]
    app = core.Core(home)
    try:
        db = app.db.connection
        if step == "seed":
            state = engine.new(case["config"], {}, datetime.fromisoformat(case["start"]))
            for action in case["actions"][:SALE]:
                _apply(state, action, engine, inputs, parse)
                audit.save(db, state)
            # 旧进程保留运行中的原状态直接卖出，落盘的副本供新进程恢复。
            paused = deepcopy(state)
            engine.control(paused, "pause", datetime(2026, 12, 15, 10, 22))
            audit.save(db, paused)
        opening = audit.read(db, active=True)
        if not opening or opening["status"] != "paused" or opening["pending"]:
            raise AssertionError("旧账本应已暂停且没有待成交委托")
        if step == "resume":
            state = deepcopy(opening)
            engine.control(state, "resume", datetime(2026, 12, 15, 10, 23))
            audit.save(db, state)
        _apply(state, sale, engine, inputs, parse)
        if step == "resume":
            audit.save(db, state)
            state = audit.read(db, state["id"])
        book = state["book"]
        result = dict(opening=opening, book=book, summary=engine.summary(state))
        if step == "resume":
            day = sale["at"][:10]
            pos = {code: staged_position(p, day) for code, p in book["holdings"].items()}
            account = mark_book(book, state["config"]["capital"] * 100)
            result["account"] = dict(at=sale["at_mark"], kind=sale["kind"], holdings=pos, **account)
            result["receipt"] = staged_trade(book["trades"][-1], day)
    finally:
        app.db.close()
    json.dump(result, sys.stdout, allow_nan=False)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("请通过 tests.upgrade.upgrade29 --source 运行")
    _worker(sys.argv[1], Path(sys.argv[2]))
