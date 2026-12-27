"""Coordinate portable archives with the selected library and its local snapshots."""

from radar.market import maintenance as m
from radar.market.backup_media import _package, _path, recipient, unpack


def export(home, mode, path, password):
    source = m._database(home, mode)
    target = _path(home, path)
    with m._LOCK:
        return _package(target, mode, source, recipient(password))


def restore(home, mode, path, password, *, prepare=None):
    """Validate the snapshot before replacing the local profile and its safety copy."""
    return m.restore_archive(
        home, mode, lambda temp: unpack(home, mode, path, password, temp), prepare=prepare
    )
