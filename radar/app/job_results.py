"""Dispatch background replies on the Qt owner thread.

Only job names are indexed. Resolve the recipients on the current bridge so
a replaced library, a cancelled task or an old token cannot receive a reply.
"""

import traceback
from datetime import datetime
from operator import attrgetter
from typing import NamedTuple

from radar.app import backtest_service as service16
from radar.app import data_hub as service17
from radar.app import dispatch as service27
from radar.app import intraday_monitor as service18
from radar.app import review_service as service20
from radar.app import routes as routes66
from radar.app import services, workspace_jobs
from radar.app import strategy_workshop as service24
from radar.app import tasks as runtime60
from radar.backtest import screening_service as workbench15
from radar.base import sessions as trading
from radar.base.quote_fields import tick_bar
from radar.base.timing import confirmed, finalize_series
from radar.research import assessment as assessment64
from radar.strategy import strategy_alerts as alerts26
from radar.strategy import subscriptions as watch18


class Reply(NamedTuple):
    name: str
    token: object
    event: str
    data: object


def _receiver(path, *, named=False):
    resolve = attrgetter(path)

    def forward(bridge, reply, clock):
        receive = resolve(bridge)
        if named:
            receive(reply.name, reply.event, reply.data, reply.token)
        else:
            receive(reply.event, reply.data, reply.token)

    return forward


def _plus(bridge, reply, clock):
    bridge.plus.receive(reply.name, reply.event, reply.data, reply.token)
    if (
        reply.name == workspace_jobs.CLOSE
        and bridge.core.mode == "demo"
        and reply.name not in bridge.jobs
    ):
        bridge.services.daily(clock())


def _history(bridge, reply, clock):
    bridge.hub.receive(reply.name, reply.event, reply.data, reply.token)
    if reply.name == "history17" and reply.event == "done" and not reply.token.is_set():
        bridge.plus.observe(alerts26.codes(bridge.core))


def _bars(bridge, reply, clock):
    core = bridge.core
    code, rows, quote, closing = reply.data
    t = clock()
    cached = core.q.get(code, {})
    if quote.get("time") and cached.get("time") == quote["time"] and confirmed(cached, t, today=False):
        quote = cached
    series = finalize_series(rows, quote, t)
    if (
        series
        and confirmed(quote, t, today=False)
        and series[-1]["date"] <= quote["time"][:10]
        and series[-1]["date"]
        >= trading.previous_session(datetime.fromisoformat(quote["time"]).date()).isoformat()
    ):
        # Prefer the confirmed close to a partial bar from the history server.
        bar = dict(tick_bar(quote), source=quote.get("source") or "收盘报价")
        if series[-1]["date"] == bar["date"]:
            series[-1] = bar
        else:
            series.append(bar)
    core.save_bars(code, series)
    bridge.opening.dirty = True
    if bridge.bell.active is reply.token and any(
        row["date"] == str(trading.previous_session(t.date())) and row["finalized"]
        for row in reversed(series)
    ):
        bridge.bell.received(reply.token, code)
    if not quote:
        return
    bridge.notify(core.observe(code))
    bridge.notify(watch18.observe(core, code))
    bridge.plus.observe([code])
    if (
        closing
        and series
        and confirmed(quote, t)
        and quote["time"][:10] == bridge.close_schedule.day
        and series[-1]["date"] == bridge.close_schedule.day
        and series[-1].get("finalized", True)
    ):
        bridge.close_schedule.received(code)


def _quote_result(bridge, reply, clock):
    name, token, event, data = reply
    if event == "preview":
        bridge.opening.receive(data, clock())
        if name != "tick":
            bridge.send(state=bridge.snapshot())
    elif event in ("market", "quotes"):
        bridge.notify(bridge.core.accept(data, evaluate=event == "quotes"))
        if event == "quotes":
            bridge.check_risk()
            bridge.notify(watch18.observe(bridge.core, [q["code"] for q in data]))
            if name in ("refresh", "scan"):
                bridge.send(state=bridge.snapshot())
    elif event == "listing":
        bridge.market_list = data
        bridge.list_time = clock().isoformat(" ", timespec="seconds")
    elif event == "bars":
        _bars(bridge, reply, clock)
    elif event == "intra":
        bridge.core.intra[data[0]] = data[1]
    elif event == "partial":
        bridge.send(state=bridge.snapshot())
    elif event == "warning":
        bridge.services.record_error(data)
        bridge.send(message=data)
    elif event == "progress":
        bridge.send(progress=data)
    else:
        _finished(bridge, reply, clock)


def _finished(bridge, reply, clock):
    name, token, event, data = reply
    del bridge.jobs[name]
    core = bridge.core
    opening_job = bridge.bell.active is token
    bridge.bell.finish(token, clock())
    if opening_job and core.config["auto"] and bridge.bell.next_at:
        data += f" · {bridge.bell.next_at:%H:%M:%S} 补查 {len(bridge.bell.pending)} 项"
    if name == "refresh" and bridge.close_schedule.day == str(clock().date()):
        bridge.close_schedule.finish(clock())
    if event == "error":
        bridge.services.record_error(data)
        core.status = f"更新失败 · {data}，可用时保留缓存"
        bridge.send(state=bridge.snapshot(), message=core.status, progress="")
    elif name == "detail":
        bridge.send(state=bridge.snapshot(), detail=data, progress="")
    else:
        core.status = data
        if "缺失" in data and bridge.services.record_error(data):
            bridge.send(message=data)
        record = name == "scan" or (
            name == "refresh" and bridge.close_schedule.complete and not core.config["autoSweep"]
        )
        bridge.send(state=bridge.snapshot(record=record), progress="")


RECEIVERS = routes66.build(
    ({assessment64.JOB}, _receiver("audit64.receive")),
    (service27.JOBS, _plus),
    ({service24.SCREEN}, _receiver("workshop.receive_screen")),
    ({service24.JOB}, _receiver("workshop.receive")),
    (service20.JOBS, _receiver("desk20.receive", named=True)),
    ({service18.JOB}, _receiver("minutes.receive")),
    (service17.JOBS, _history),
    ({service16.JOB}, _receiver("services.lab.receive")),
    (workbench15.JOBS, lambda b, r, clock: b.services.multi.receive(r.name, r.event, r.data)),
    (services.EXTRA_JOBS, _receiver("services.receive", named=True)),
    ({"sweep"}, lambda b, r, clock: b.sweep_event(r.event, r.data)),
    ({"detail", "market", "refresh", "scan", "tick"}, _quote_result),
)


def receive(bridge, packet, clock):
    reply = Reply(*packet)
    name, token = reply.name, reply.token
    if token is None or token is not bridge.jobs.get(name) or name not in RECEIVERS:
        return
    if isinstance(bridge.jobs, runtime60.Jobs):
        bridge.jobs.received(name, reply.event)
    try:
        RECEIVERS[name](bridge, reply, clock)
    except Exception as exc:
        traceback.print_exc()
        token.set()
        bridge.bell.finish(token, clock())
        # A receiver may remove its job, then start another under the same name
        # before failing. Release only the failed token and any alias it owns.
        if bridge.jobs.get(name) is token:
            del bridge.jobs[name]
        restarted = name in bridge.jobs
        if name == "sweep" and not restarted:
            bridge.core.scan_busy = False
            bridge.scan.update(status="error", stage="结果待核对", message=f"写入或归档失败 · {exc}")
            bridge.send(scan=bridge.scan)
        if name == "panorama" and bridge.jobs.get("panoramaWide") is token:
            del bridge.jobs["panoramaWide"]
        bridge.services.record_error(exc)
        if name == "refresh" and not restarted:
            bridge.close_schedule.finish(clock())
        notice = dict(message=f"更新失败 · {exc}", jobs=list(bridge.jobs))
        if not restarted:
            notice["progress"] = ""
        bridge.send(**notice)
