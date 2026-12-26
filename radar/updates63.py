"""One opt-in editor over the existing in-app and independent close jobs."""

import hashlib
import secrets

from . import channels34, collector41, coverage43, refresh30, schedule31, sql41

_FIELDS = {"enabled", "scope", "time", "autoRetry", "background", "ledger", "minutes"}


def _read(core):
    if core.mode != "live":
        return {}
    return channels34.read(core.home / collector41.CONFIG, strict=True)


def _state(window, raw):
    worker = collector41.validate(collector41.DEFAULT | raw)
    background = worker["enabled"]
    if background and window["enabled"]:
        raise ValueError("检测到两项收盘任务，请先在后台记录暂停独立任务")
    active = worker if background else window
    return dict(
        enabled=active["enabled"],
        scope=active["scope"],
        time=active["time"],
        autoRetry=worker["retry"] if background else window["autoRetry"],
        background=background,
        minutes=worker["minutes"],
        ledger=worker["ledger"],
    )


def _reference(window, raw):
    # Only return a revision, never the worker's private config or job identifiers.
    revision = sorted(window.items()), sorted(raw.items()), sql41.active()
    return hashlib.sha256(repr(revision).encode()).hexdigest()


def preview(core, window):
    try:
        raw = _read(core)
        selection = _state(window, raw)
    except (ValueError, TypeError, RecursionError):
        return dict(error="收盘任务设置无法核对，请检查后台记录和本机配置。原设置保持不变。")
    db = core.db.connection
    # The UI can show the scope including ledger positions, without sending holdings.
    extra = set(coverage43.selected(db, {"ledger": True})) - coverage43.blocked(db)
    counts = {}
    if extra:
        for scope in ("watch", "positions", "all"):
            counts[scope] = len(extra.union(collector41.pool(core, {"scope": scope})))
    return dict(
        selection=selection,
        revision=_reference(window, raw),
        protected=sql41.active(),
        running=core.mode == "live" and collector41.running(core.home),
        limit=collector41.LIMIT,
        withLedger=counts,
    )


def save(desk, request):
    core = desk.b.core
    if core.mode != "live":
        raise ValueError("请先切换至联网行情")
    db = core.db.connection
    window = schedule31.settings(db)
    raw = _read(core)
    previous = _state(window, raw)
    if request.get("revision") != _reference(window, raw):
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
        with db:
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
