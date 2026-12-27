"""Version and structural checks for the per-mode libraries, excluding scan caches."""

import json

VERSION = 2
MODE_IDS = {"demo": 0x53524444, "live": 0x5352444C}
_COLUMNS = {
    "quotes": "code time data",
    "bars": "code date close data finalized",
    "watch": "code group_name note",
    "positions": "code cost qty",
    "rules": "id code kind value cooldown enabled peak last_seen last_alert",
    "alerts": "id code time message read",
    "records": "code date style name price signal",
    "settings": "key value",
}
_WORKER_TABLES = _COLUMNS.keys() | {
    "bars32",
    "collect41",
    "delivery43",
    "focuslog34",
    "pushed34",
    "qday44",
    "qcode44",
    "qsource44",
}


class UnsupportedVersion(ValueError):
    """A different desktop version must open this library first."""


def version(db):
    value = db.execute("PRAGMA user_version").fetchone()[0]
    if value not in (0, 1, VERSION):
        raise UnsupportedVersion(f"不支持此版本的数据库（{value}），请使用与资料匹配的新版观潮")
    return value


def _tables(db):
    return {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}


def active_version(db, *, worker=False):
    """Do not let a worker initialize, repair or overwrite an unrecognized library."""
    value = version(db)
    if db.execute("PRAGMA application_id").fetchone()[0] != 0:
        raise UnsupportedVersion("请通过数据管理恢复备份，不能直接打开备份文件")
    if worker and (value != VERSION or not _WORKER_TABLES <= _tables(db)):
        raise UnsupportedVersion("请先在桌面打开对应资料库，完成升级后再启动后台任务")
    return value


def validate(db, mode, *, restoring=False, upgraded=False):
    """Check a library without changing it, including pre-versioned 1.0 layouts."""
    source = version(db)
    app_id = db.execute("PRAGMA application_id").fetchone()[0]
    if app_id != MODE_IDS[mode] and (restoring or app_id != 0):
        raise ValueError("数据库的行情模式不匹配")
    tables = _tables(db)
    # Early libraries can predate the watch list and settings, and bars.finalized.
    legacy = source == 0 and not upgraded
    required = {"bars"} if legacy else _COLUMNS.keys()
    if (
        not required <= tables
        or db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type IN ('view','trigger') OR sql LIKE 'CREATE VIRTUAL%'"
        ).fetchone()
    ):
        raise ValueError("数据库结构不匹配")
    for name, columns in _COLUMNS.items():
        if name not in tables:
            continue
        present = {r[1] for r in db.execute(f"PRAGMA table_info({name})")}
        if legacy and name == "bars":
            columns = "code date close data"
        if not present.issuperset(columns.split()):
            raise ValueError("数据库缺少必要字段")
    check = "PRAGMA integrity_check" if upgraded or restoring else "PRAGMA quick_check"
    if db.execute(check).fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("数据库完整性检查失败")
    # SQLCipher reports bad pages as rows. Plain SQLite ignores this pragma.
    if restoring and db.execute("PRAGMA cipher_integrity_check").fetchone():
        raise ValueError("加密备份完整性校验失败")
    # Check the fields Core reads immediately when it reopens a snapshot.
    if "quotes" in tables:
        for code, data in db.execute("SELECT code, data FROM quotes"):
            quote = json.loads(data)
            if not code or not isinstance(quote, dict) or quote.get("code") != code:
                raise ValueError("行情数据损坏")
    if "settings" in tables:
        for key, value in db.execute("SELECT key, value FROM settings"):
            if not isinstance(key, str):
                raise ValueError("设置数据损坏")
            json.loads(value)
    if "reports" in tables:
        row = db.execute("SELECT result FROM reports ORDER BY day DESC LIMIT 1").fetchone()
        if row and not isinstance(json.loads(row[0]), dict):
            raise ValueError("扫描报告损坏")
    return source
