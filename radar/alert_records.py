"""Shared local alert rows. The caller owns the transaction and any delivery policy."""


def append(db, code, stamp, message):
    """Return the inserted row so evidence and price notifications use its exact ID."""
    key = db.execute(
        "INSERT INTO alerts(code,time,message) VALUES(?,?,?)", (code, stamp, message)
    ).lastrowid
    return dict(id=key, code=code, time=stamp, message=message, read=False)


def mark_read(db):
    db.execute("UPDATE alerts SET read=1 WHERE read=0")
