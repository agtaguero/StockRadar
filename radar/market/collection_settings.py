"""Read and validate in-app and background close schedules without launching either job."""

import hashlib
import re

from radar.base import channels as channels34
from radar.base import database as sql41
from radar.base import host as host45
from radar.market import worker_scope

CONFIG = ".collector41.json"
LOCK = host45.COLLECTOR_LOCK
HEART = ".collector41.status"
DEFAULT = dict(enabled=False, time="16:45", scope="all", ledger=False, minutes=False, retry=True)
LIMIT = 600
WINDOW_DEFAULT = dict(enabled=False, scope="all", time="16:30", autoRetry=False)


def validate_window(x):
    if (
        not isinstance(x, dict)
        or set(x) != set(WINDOW_DEFAULT)
        or type(x["enabled"]) is not bool
        or type(x["autoRetry"]) is not bool
        or x["scope"] not in ("all", "watch", "positions")
    ):
        raise ValueError("请核对自动更新范围和开关")
    if not isinstance(x["time"], str) or not re.fullmatch(r"(?:1[5-9]|2[0-3]):[0-5][0-9]", x["time"]):
        raise ValueError("请填写北京时间 15:00 至 23:59，格式为 HH:MM")
    return dict(x, autoRetry=x["enabled"] and x["autoRetry"])


def validate(x):
    settings = validate_window(
        dict(
            enabled=x.get("enabled"), scope=x.get("scope"), time=x.get("time"), autoRetry=x.get("retry")
        )
    )
    if type(x.get("ledger", False)) is not bool:
        raise ValueError("请选择是否纳入交割单持仓")
    if type(x.get("minutes")) is not bool:
        raise ValueError("请选择是否纳入分钟线")
    return dict(
        enabled=settings["enabled"],
        scope=settings["scope"],
        time=settings["time"],
        minutes=x["minutes"],
        ledger=x.get("ledger", False),
        retry=x["retry"],
    )


def configured(home):
    return channels34.read(home / CONFIG).get("enabled") is True


def read(core):
    if core.mode != "live":
        return {}
    return channels34.read(core.home / CONFIG, strict=True)


def state(window, raw):
    worker = validate(DEFAULT | raw)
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


def reference(window, raw):
    # Only return a revision, never the worker's private config or job identifiers.
    revision = sorted(window.items()), sorted(raw.items()), sql41.active()
    return hashlib.sha256(repr(revision).encode()).hexdigest()


def preview(core, window):
    try:
        raw = read(core)
        selection = state(window, raw)
    except (ValueError, TypeError, RecursionError):
        return dict(error="收盘任务设置无法核对，请检查后台记录和本机配置。原设置保持不变。")
    # The UI can show the scope including ledger positions, without sending holdings.
    with core.db.reading() as db:
        extra = set(worker_scope.selected(db, {"ledger": True})) - worker_scope.blocked(db)
    counts = {}
    if extra:
        for scope in ("watch", "positions", "all"):
            counts[scope] = len(extra.union(worker_scope.pool(core, {"scope": scope})))
    return dict(
        selection=selection,
        revision=reference(window, raw),
        protected=sql41.active(),
        running=core.mode == "live" and host45.locked(core.home / LOCK),
        limit=LIMIT,
        withLedger=counts,
    )
