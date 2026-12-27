"""由 upgrade29 --source 在同一解释器版本下比较已核验的 6.6.2 与当前源码。

两版各建一份合成演示库。先逐字段核对输入，再对照完整结果，保留成交与排名顺序。
"""

import json
import os
import random
import subprocess
import sys
import tempfile
import zlib
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Event
from unittest.mock import patch

CLOCK = datetime(2025, 12, 17, 16)


def check_behavior(folder, previous, current, environment):
    from tests.support.parity import compare

    expected = _run(folder, previous, "6.6.2", environment)
    actual = _run(folder, current, "current", environment)
    compare(expected, actual, "behavior")
    local = actual["local"]
    print(
        f"6.6.2 → 当前源码 · 经典信号 {len(actual['classic']['signals'])}"
        f" · 多策略信号 {len(actual['multi']['signals'])} · 合并与拆分回测、三周期收盘推荐一致"
        f" · 复权 {len(actual['adjustments'])} 组 · 内置日历 {len(actual['calendar']['builtin'])} 天"
        f" · 手动日历授权与停用 · 本地模拟成交 AI {len(local['ai']['trades'])} 笔"
        f"、因子 {len(local['factor']['trades'])} 笔，逐字段核验通过",
        flush=True,
    )


def _run(folder, source, version, environment):
    with tempfile.TemporaryDirectory(prefix="sr-behavior-", dir=folder) as tmp:
        home = Path(tmp).resolve()
        (home / "runtime").mkdir(mode=0o700)
        # -I 会忽略 PYTHONHASHSEED。单独禁用用户包、脚本目录和外部 Python 设置。
        env = {k: v for k, v in environment(home).items() if not k.startswith("PYTHON")}
        env.update(PYTHONHASHSEED="662", TMPDIR=str(home))
        return json.loads(
            subprocess.check_output(
                [sys.executable, "-s", "-P", "-B", Path(__file__).resolve(), version, source.resolve()],
                cwd=home,
                env=env,
                timeout=90,
            )
        )


def _backtests(daily, app, path):
    params = dict(
        daily.options(app)["defaults"],
        codes="300308，002463 300308",
        pool="custom",
        start="2025-08-11",
        end="2025-08-20",
        maxPositions=1,
        strategies=["竞价异动", "放量突破"],
        holdingDays=1,
    )
    results = {}
    for name, split in (("combined", False), ("split", True)):
        settings = daily.parameters(app, dict(params, split=split))
        results[name] = [
            dict(summary=json.loads(summary), report=json.loads(zlib.decompress(data)))
            for summary, data in daily.compute(path, settings, Event(), lambda _: None)
        ]
    return results


def _recommendations(close, path, config):
    report, quotes, extra = close.calculate(
        path, {}, config, CLOCK, True, False, Event(), lambda _: None
    )
    extra["trail"] = {
        group: dict(digest=digest, rows=json.loads(zlib.decompress(data)))
        for group, (digest, data) in extra["trail"].items()
    }
    return dict(report=report, quotes=quotes, extra=extra)


def _adjustments(adjust):
    bars = [
        dict(date=f"2025-06-{day}", open=v, low=v - 1, high=v + 1, close=v, volume=1000, amount=10500)
        for day, v in enumerate([9, 10, 5, 6], start=24)
    ]
    original = json.dumps(bars, sort_keys=True)
    event = dict(kind="分红送转", date="2025-06-26", cash=10, bonus=3, transfer=5)
    factors = {"2000-01-04": 1, "2025-06-26": 2}
    cases = [("supplied", bars, factors), ("inferred", bars, {}), ("before_event", bars[:2], factors)]
    results = {
        f"{mode}_{name}": adjust.project(rows, values, [event], mode)
        for mode in ("qfq", "hfq")
        for name, rows, values in cases
    }
    if json.dumps(bars, sort_keys=True) != original:
        raise AssertionError("复权修改了输入日线")
    return results


def _calendar(sessions):
    def collect(first, last):
        rows = {}
        day = first
        while day <= last:
            rows[day.isoformat()] = dict(
                description=sessions.describe(day),
                automatic=sessions.automatic(day),
                worker_allowed=sessions.worker_allowed(day),
                worker_session=sessions.worker_session(day),
            )
            day += timedelta(days=1)
        return rows

    results = dict(builtin=collect(date(2023, 12, 29), date(2028, 1, 5)))
    # 此项最后执行，手动日历只在本次子进程内生效。
    for name, allowed in (("paused", False), ("allowed", True)):
        sessions._install({2028: (("手动假期", "01-03", "01-04"),)}, {2028: allowed})
        results[name] = collect(date(2028, 1, 1), date(2028, 1, 6))
    return results


def _local(replay):
    codes = (
        "600519 000858 600036 000001 600276 603259 601318 600030 300308 "
        "000063 002463 002475 002594 601899 600547 300750 600580 600900"
    ).split()
    state = replay.play({}, codes)
    if state["status"] != "finished" or len(state["daily"]) != 5 or len(state["models"]) != 5:
        raise AssertionError("本地模拟未完成五天的训练和复盘")
    for key in ("ai", "factor"):
        book = state[key]
        if book["holdings"] or not book["trades"]:
            raise AssertionError(f"local.{key} 应有成交且期末空仓")
        if sum(t["cashFlow"] for t in book["trades"]) != state["weekly"][key]["pnl"]:
            raise AssertionError(f"local.weekly.{key}.pnl 与逐笔现金流不符")
    return state


def _snapshot(version, source, home):
    sys.path.insert(0, str(source))
    if version == "6.6.2":
        from radar import adjust17 as adjust
        from radar import core, timing
        from radar import daily50 as close
        from radar import lab16 as daily
        from radar import replay47 as replay
        from radar import screen15 as ranking
        from radar import trading as sessions

        candidates = core.candidates
    else:
        from radar.ai import demo_replay as replay
        from radar.app import core
        from radar.backtest import daily
        from radar.base import sessions, timing
        from radar.market import chart_adjustments as adjust
        from radar.research import close_review as close
        from radar.strategy import ranking
        from radar.strategy.classic import candidates

    for module in (core, timing, daily, close, ranking, adjust, replay, sessions):
        if not Path(module.__file__).resolve().is_relative_to(source / "radar"):
            raise RuntimeError(f"{version} 导入了其他版本的 {module.__name__}")

    def now():
        return CLOCK

    with (
        patch.object(timing, "now", now),
        patch.object(core, "now", now),
        patch.object(daily, "now", now),
    ):
        app = core.Core(home)
        try:
            if app.mode != "demo":
                raise AssertionError("合成资料未进入演示模式")
            path = home / "demo.sqlite3"
            inputs = dict(
                quotes=list(app.q.values()),
                intraday=app.intra,
                bars={code: app.db.bars(code) for code in app.q},
                config=app.config,
                weights=app.weights15,
            )
            signals = [s for code in app.q for s in app.analyze(code)]
            classic = dict(signals=signals, picks=candidates(signals, app.config))
            book = ranking.build(
                path, list(app.q.values()), "demo", app.config, set(), app.weights15, {}, CLOCK
            )
            multi = dict(
                info=book.info, signals=list(book.all_signals()), rows=book.rows, page=book.page()
            )
            return dict(
                inputs=inputs,
                classic=classic,
                multi=multi,
                backtest=_backtests(daily, app, path),
                recommendations=_recommendations(close, path, app.config),
                adjustments=_adjustments(adjust),
                local=_local(replay),
                calendar=_calendar(sessions),
            )
        finally:
            app.db.close()


def _worker():
    home = Path.cwd()
    if (
        len(sys.argv) != 3
        or sys.argv[1] not in ("6.6.2", "current")
        or not home.name.startswith("sr-behavior-")
        or os.environ.get("HOME") != str(home)
        or os.environ.get("STOCKRADAR_HOME") != str(home)
        or set(home.iterdir()) != {home / "runtime"}
    ):
        raise SystemExit("请通过 tests.upgrade.upgrade29 --source 运行")

    blocked = []

    def offline(event, args):
        if event.startswith("socket.") or event in ("urllib.Request", "os.system", "subprocess.Popen"):
            blocked.append(event)
            raise RuntimeError(f"离线核验禁止 {event}")

    sys.addaudithook(offline)
    random.seed(662)
    result = _snapshot(sys.argv[1], Path(sys.argv[2]), home)
    if blocked:
        raise AssertionError(f"离线核验期间尝试了 {blocked[0]}")
    json.dump(result, sys.stdout, allow_nan=False)


if __name__ == "__main__":
    _worker()
