"""One opt-in editor over the existing in-app and independent close jobs."""

import secrets

from radar.base import channels as channels34
from radar.market import collection_settings
from radar.market import refresh_schedule as schedule31
from radar.market import watchlist_refresh as refresh30
from radar.workers import collector as collector41

_FIELDS = {"enabled", "scope", "time", "autoRetry", "background", "ledger", "minutes"}


def save(desk, request):
    core = desk.b.core
    if core.mode != "live":
        raise ValueError("请先切换至联网行情")
    window = core.db.read(schedule31.settings)
    raw = collection_settings.read(core)
    previous = collection_settings.state(window, raw)
    if request.get("revision") != collection_settings.reference(window, raw):
        raise ValueError("收盘任务已变化，请撤销修改并刷新状态后重新设置")
    selection = request.get("selection")
    if (
        not isinstance(selection, dict)
        or set(selection) != _FIELDS
        or type(selection["background"]) is not bool
    ):
        raise ValueError("请核对收盘更新范围和运行方式")
    plan = schedule31._validate({key: selection[key] for key in schedule31.DEFAULT})
    independent = plan["enabled"] and selection["background"]
    worker = collector41.validate(
        dict(
            enabled=independent,
            scope=plan["scope"],
            time=plan["time"],
            retry=selection["autoRetry"],
            ledger=selection["ledger"],
            minutes=selection["minutes"],
        )
    )
    if independent:
        if request.get("consent") is not True:
            raise ValueError("请确认允许独立进程联网更新")
        if refresh30.JOB in desk.b.jobs:
            raise ValueError("正在更新资料，请完成或停止本批后再切换到独立运行")
        if len(collector41.pool(core, worker)) > collector41.LIMIT:
            raise ValueError(f"独立运行最多 {collector41.LIMIT} 只，请缩小范围")
        # Disable pending window retries but retain its old scope and time.
        plan = dict(window, enabled=False, autoRetry=False)
    elif previous["background"]:
        worker = collector41.validate(collector41.DEFAULT | raw)
        worker["enabled"] = False

    # Both stores predate this editor. Keep the SQL transaction open through
    # atomic file replacement and worker launch so failures also undo retry changes.
    path = core.home / collector41.CONFIG
    replaced = False
    active, deadline = desk.active, desk.next
    try:
        with core.db.writing() as db:
            schedule31.stage(db, plan)
            if independent or previous["background"]:
                channels34.write(path, dict(worker, serial=secrets.token_hex(8)))
                replaced = True
            desk.active = independent
            desk.next = 0
            if independent:
                desk.ensure()
    except Exception as exc:
        desk.active, desk.next = active, deadline
        if replaced:
            try:
                channels34.write(path, raw)
            except Exception:
                desk.active = False
                raise ValueError("未能恢复独立更新设置，请立即检查后台记录并暂停任务") from None
        raise ValueError("收盘更新未保存，原设置已保留。请检查本机存储和运行权限") from exc
