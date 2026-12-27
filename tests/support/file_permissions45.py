"""Assert the native confidentiality guarantees of isolated test files."""

import stat
import unittest

from radar.base import host as host45


def assert_private(test, path):
    info = path.lstat()
    if host45.WINDOWS:
        test.assertTrue(host45.safe(path, info, private=True))
    else:
        test.assertEqual(stat.S_IMODE(info.st_mode), 0o700 if path.is_dir() else 0o600)


def symbolic(link, target):
    """Exercise real links only. Wine 10's CreateSymbolicLinkW can succeed without creating one."""
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as exc:
        if host45.WINDOWS and getattr(exc, "winerror", 0) in (1, 50, 1314):
            raise unittest.SkipTest("系统不支持符号链接，或当前用户无创建权限") from exc
        raise
    if host45.WINDOWS and not link.is_symlink() and not link.exists():
        raise unittest.SkipTest("系统未实际创建符号链接")
    if not link.is_symlink():
        raise AssertionError("没有有效的符号链接")
