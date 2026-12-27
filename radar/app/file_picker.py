"""One guarded native file selection. The caller still owns file-format validation."""

from pathlib import Path

LOCKED = "当前行情库或锁定状态已变化"
SWITCHED = "已切换行情库，请重新选择"
DESK_CHANGED = "已切换行情，请重新选择"


class Cancelled(Exception):
    """Close the request with its existing per-operation response."""

    def __init__(self, response):
        self.response = response


def choose(
    bridge,
    dialog,
    title,
    pattern,
    *,
    suggest="",
    append="",
    cancel=None,
    current=None,
    changed=SWITCHED,
    collision="同名文件已存在，请另选名称",
    scope_first=False,
):
    """Qt runs an event loop in the picker. Check the exact owner after it returns."""
    core = bridge.core
    database, mode = core.db, core.mode
    guard = getattr(bridge.window, "guard", None)
    pick = dialog.getSaveFileName if suggest else dialog.getOpenFileName
    path, _ = pick(bridge.window, title, suggest, pattern)
    if not path:
        if callable(cancel):
            raise Cancelled(cancel())
        raise Cancelled(dict(cancelled=True) if cancel is None else dict(message=cancel))

    def validate():
        if (
            bridge.core is not core
            or core.db is not database
            or core.mode != mode
            or (current is not None and not current())
        ):
            raise ValueError(changed)
        if (
            bridge.sensitive is True
            or getattr(guard, "locked", False) is True
            or getattr(getattr(bridge.window, "guard", None), "locked", False) is True
        ):
            raise ValueError(LOCKED)

    # Some historical exporters check the owner before the extension. Never
    # overwrite an unconfirmed path that only appeared after adding a suffix.
    if scope_first:
        validate()
    if append and not Path(path).suffix:
        path += append
        if Path(path).exists() or Path(path).is_symlink():
            raise ValueError(collision)
    if not scope_first:
        validate()
    return path
