"""Offline package checks. Never operate on the desktop profile or contact a provider."""

# Each standalone check loads only the components it exercises.
import secrets
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


def initials():
    from radar.base import name_initials

    compiled = name_initials.read(name_initials._location())
    if name_initials.letters("平安银行 重庆钢铁 *ST长安A") != "payh cqgt *STcaA":
        raise RuntimeError("首字母检索核对失败")
    return f"{len(compiled):,} 项"


def guide():
    from radar.app.manual import guide as read

    topics = read()["chapters"]
    pages = {p for t in topics for p in t["pages"]}
    if len(topics) < 45 or len(pages) < 57:
        raise RuntimeError("随包手册不完整")
    print(f"GUIDE OK {len(topics)} chapters {len(pages)} pages")


def security():
    from openpyxl import Workbook
    from xlrd import open_workbook

    from radar.app import migration_archive, vault
    from radar.app.core import Core
    from radar.base import database
    from radar.portfolio import account, broker_statements

    if database.active() or not callable(open_workbook):
        raise RuntimeError("请从独立进程执行自检")
    one, two, transfer = (secrets.token_urlsafe(24) for _ in range(3))
    with TemporaryDirectory(prefix="stockradar-self-check-") as folder:
        root = Path(folder)
        home = root / "local"
        home.mkdir(mode=0o700)
        library = home / "demo.sqlite3"
        path = root / "sample.xlsx"
        backup = root / "portable.srb"
        book = Workbook()
        for row in account.sample():
            book.active.append(row)
        book.save(path)
        book.close()
        c = Core(home)
        try:
            page, stage = account.preview(c, *broker_statements.file_rows(path), "演示样例")
            account.commit(c, stage, dict(confirm=True, token=page["token"]))
            expected = c.db.read(account.entries)
            if len(expected) != 10:
                raise RuntimeError("示例账本读写失败")
        finally:
            c.db.close()
        try:
            vault.transition(home, one, enable=True)
            with library.open("rb") as f:
                if f.read(16).startswith(b"SQLite format"):
                    raise RuntimeError("数据库未加密")
            database.activate(None)
            vault.unlock(home, one)
            with closing(database.connect(library)) as db:
                cipher = db.execute("PRAGMA cipher_version").fetchone()[0]
                provider = db.execute("PRAGMA cipher_provider_version").fetchone()[0]
                if db.execute("SELECT count(*) FROM fills37").fetchone()[0] != len(expected):
                    raise RuntimeError("加密数据库读取失败")
            migration_archive.export(home, "demo", backup, transfer)
            vault.rotate(home, one, two)
            database.activate(None)
            vault.unlock(home, two)
            with closing(database.connect(library)) as db, db:
                db.execute("DELETE FROM fills37")
            migration_archive.restore(home, "demo", backup, transfer)
            vault.transition(home, two, enable=False)
            c = Core(home)
            try:
                if expected != c.db.read(account.entries):
                    raise RuntimeError("迁移后未能还原原始交割单")
            finally:
                c.db.close()
        finally:
            database.activate(None)
    print(f"SECURITY OK SQLCipher {cipher} {provider} XLSX {len(expected)} rows")
