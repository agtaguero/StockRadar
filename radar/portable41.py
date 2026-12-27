"""Coordinate portable archives with the selected library and its local snapshots."""

from secrets import token_hex

from . import maintenance as m
from .backup_media import CONFIG as CONFIG
from .backup_media import _package, _path, recipient, unpack
from .backup_media import directory as directory
from .backup_media import forget as forget
from .backup_media import info as info
from .backup_media import mirror as mirror


def export(home, mode, path, password):
    source = m._database(home, mode)
    target = _path(home, path)
    with m._LOCK:
        return _package(target, mode, source, recipient(password))


def restore(home, mode, path, password):
    """Materialize a validated snapshot before invoking the normal restore + safety copy."""
    from . import collector41, sentinel34

    if mode == "live" and (sentinel34.running(home) or collector41.running(home)):
        raise ValueError("请先暂停独立进程，等待退出后再导入")
    folder = m._folder(m._database(home, mode), mode, create=True)
    with m._LOCK, m._stage(folder) as temp:
        unpack(home, mode, path, password, temp)
        prefix = f"{mode}-manual-{m._clock().strftime(m._STAMP)}-{token_hex(4)}"
        name = f"{prefix}-{m._digest(temp, prefix)}.sqlite3"
        m._publish(temp, folder / name)
    return m.restore_backup(home, mode, name)
