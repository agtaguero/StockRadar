"""Read only the monitor configuration, lock and heartbeat for status displays."""

from dataclasses import dataclass
from datetime import datetime

from radar.base import channels as ch
from radar.base import host as host45

CONFIG = ".focus34.json"
HEART = ".heartbeat34.json"
LOCK = host45.MONITOR_LOCK
DEFAULT = dict(
    enabled=False,
    background=False,
    interval=5,
    codes=[],
    watch=True,
    positions=True,
    ledger=False,
    authorizedFirst=False,
)
LIMIT = 30


@dataclass(frozen=True)
class Status:
    cfg: dict
    book: dict
    running: bool
    status: str
    channel: dict


def seconds(t, then):
    try:
        return round((t - datetime.fromisoformat(then)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return None


def read(home, live, t):
    cfg = {**DEFAULT, **(ch.read(home / CONFIG, strict=True) if live else {})}
    book = ch.read(home / HEART) if live else {}
    active = live and host45.locked(home / LOCK)
    elapsed = seconds(t, book.get("beat"))
    status = (
        "示例数据"
        if not live
        else "暂停中"
        if not cfg["enabled"] and active
        else "已暂停"
        if not cfg["enabled"]
        else "等待启动"
        if not active
        else "心跳延迟"
        if elapsed is not None and elapsed > 40
        else book.get("status", "正在启动")
    )
    channel = ch.public(home) if live else dict(quote=False, phone="", detail=False)
    return Status(cfg, book, active, status, channel)
