"""Use a nested SQLite savepoint without committing the caller's transaction."""

from contextlib import contextmanager


@contextmanager
def atomic(db):
    db.execute("SAVEPOINT plan19_request")
    try:
        yield
        db.execute("RELEASE plan19_request")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK TO plan19_request")
            db.execute("RELEASE plan19_request")
        raise
