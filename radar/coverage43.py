"""Share only the codes of open lots between the ledger and two opt-in workers."""

from . import channels34 as channels


def update(db, codes):
    """Called in the same transaction as the batch change. Rebuild on desktop open for older imports."""
    db.execute("DELETE FROM holdings43")
    db.executemany("INSERT INTO holdings43(code) VALUES(?)", ((code,) for code in sorted(codes)))


def blocked(db):
    return {r[0] for r in db.execute("SELECT code FROM watch WHERE group_name='黑名单'")}


def selected(db, cfg):
    if cfg.get("ledger") is not True:
        return []
    return [r[0] for r in db.execute("SELECT code FROM holdings43 ORDER BY code")]


def includes(db, cfg, code):
    return cfg.get("ledger") is True and bool(
        db.execute(
            """SELECT 1 FROM holdings43 WHERE code=?
                       AND NOT EXISTS (SELECT 1 FROM watch WHERE code=? AND group_name='黑名单')""",
            (code, code),
        ).fetchone()
    )


def ledger_view(c):
    from . import collector41 as daily
    from . import sentinel34 as focus

    db = c.db.connection
    held = selected(db, dict(ledger=True))
    if not held or c.mode != "live":
        return []
    watch = focus.DEFAULT | channels.read(c.home / focus.CONFIG)
    collect = daily.DEFAULT | channels.read(c.home / daily.CONFIG)
    realtime = focus.resolve(db, watch)
    archive = daily.pool(c, collect)
    deny = blocked(db)

    def state(code, cfg, values, limit, all_or_none):
        if code in deny:
            return "黑名单"
        if code not in values:
            return "未纳入"
        if len(values) > limit and (all_or_none or code not in values[:limit]):
            return f"超出 {limit} 只上限"
        if not cfg.get("enabled") or cfg.get("suspended"):
            return "已纳入 · 暂停"
        return "已纳入"

    return [
        dict(
            code=code,
            focus=state(code, watch, realtime, focus.LIMIT, False),
            daily=state(code, collect, archive, daily.LIMIT, True),
        )
        for code in held
    ]
