"""Short-lived access for trusted features borrowing a library's SQLite handle.

Readers can issue SELECTs, but cannot commit, reconfigure the driver or keep an
active cursor. Mutations keep the owner's original transaction boundaries. This
is an internal API for reviewed SQL, not a sandbox for user-supplied queries.
"""

import re
from contextlib import contextmanager
from weakref import WeakSet

from radar.base.transactions import atomic

_SELECT = re.compile(r"\s*SELECT\b", re.I | re.ASCII)
_CHANGE = re.compile(r"\s*(?:INSERT|REPLACE|UPDATE|DELETE)\b", re.I | re.ASCII)


class _Rows:
    """Expose row values and affected counts without cursor.connection."""

    def __init__(self, cursor):
        self._cursor = cursor
        self.lastrowid = cursor.lastrowid
        self.rowcount = cursor.rowcount

    def _active(self):
        if self._cursor is None:
            raise RuntimeError("查询已经结束")
        return self._cursor

    def _expire(self):
        self._cursor.close()
        self._cursor = None

    @property
    def description(self):
        return self._active().description

    def fetchone(self):
        return self._active().fetchone()

    def fetchall(self):
        return self._active().fetchall()

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._active())


class _Reader:
    def __init__(self, db):
        self._db = db
        self._open = WeakSet()

    def _expire(self):
        self._db = None
        # Normal iterations release their cursors immediately, even in long scans.
        for rows in self._open:
            rows._expire()

    def _result(self, cursor):
        rows = _Rows(cursor)
        self._open.add(rows)
        return rows

    def _active(self):
        if self._db is None:
            raise RuntimeError("资料访问已经结束")
        return self._db

    def execute(self, sql, args=(), /):
        if not _SELECT.match(sql):
            raise ValueError("只读查询仅接受 SELECT")
        return self._result(self._active().execute(sql, args))


class _Changes(_Reader):
    """DML inside one existing transaction. Transaction control stays with the owner."""

    @property
    def total_changes(self):
        return self._active().total_changes

    def _writer(self, sql):
        db = self._active()
        if not _CHANGE.match(sql):
            raise ValueError("请在写入事务中执行增删改")
        return db

    def execute(self, sql, args=(), /):
        if _SELECT.match(sql):
            return super().execute(sql, args)
        return self._result(self._writer(sql).execute(sql, args))

    def executemany(self, sql, rows, /):
        return self._result(self._writer(sql).executemany(sql, rows))


class _Session(_Changes):
    """A feature must explicitly enter its normal write block before any DML."""

    def __init__(self, db):
        super().__init__(db)
        self._depth = 0

    def __enter__(self):
        self._active().__enter__()
        self._depth += 1
        return self

    def __exit__(self, *exc):
        self._depth -= 1
        return self._active().__exit__(*exc)

    def _writer(self, sql):
        if not self._depth:
            raise ValueError("请在写入事务中执行增删改")
        return super()._writer(sql)


class _WriteScope:
    """Enter and leave exactly one existing driver or staged transaction."""

    def __init__(self, db):
        self._session = _Session(db)

    def __enter__(self):
        return self._session.__enter__()

    def __exit__(self, *exc):
        try:
            return self._session.__exit__(*exc)
        finally:
            self._session._expire()


class ReadAccess:
    """Borrow the caller's connection. Never start or end a transaction on reads."""

    def __init__(self, db):
        self._db = db

    @contextmanager
    def reading(self):
        reader = _Reader(self._db)
        try:
            yield reader
        finally:
            reader._expire()

    def read(self, query, /, *args, **kwargs):
        with self.reading() as reader:
            return query(reader, *args, **kwargs)

    def one(self, sql, args=(), /):
        if not _SELECT.match(sql):
            raise ValueError("只读查询仅接受 SELECT")
        return self._db.execute(sql, args).fetchone()

    def rows(self, sql, args=(), /):
        if not _SELECT.match(sql):
            raise ValueError("只读查询仅接受 SELECT")
        return self._db.execute(sql, args).fetchall()


class LibraryAccess(ReadAccess):
    @contextmanager
    def session(self):
        """Lend the feature a handle without moving any of its write boundaries."""
        session = _Session(self._db)
        try:
            yield session
        finally:
            session._expire()

    def run(self, command, /, *args, **kwargs):
        """Use for a command which already owns its own 'with db' blocks."""
        with self.session() as session:
            return command(session, *args, **kwargs)

    @contextmanager
    def savepoint(self):
        """Roll back one operation without committing a surrounding transaction."""
        with atomic(self._db):
            changes = _Changes(self._db)
            try:
                yield changes
            finally:
                changes._expire()

    def writing(self):
        """For an existing single 'with db' block at the call site."""
        return _WriteScope(self._db)


# Slow-write diagnostics should name the caller, never these forwarding frames.
WRITE_FRAMES = frozenset(
    method.__code__
    for method in (_Changes.execute, _Changes.executemany, _Session.__exit__, _WriteScope.__exit__)
)
