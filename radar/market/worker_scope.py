"""Calculate monitor and close-collection membership from the read-only holdings index."""

from radar.market import watchlist_quality as quality30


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


def resolve(db, config):
    codes = list(config.get("codes", []))
    if config.get("positions"):
        codes.extend(r[0] for r in db.execute("SELECT code FROM positions WHERE qty>0 ORDER BY rowid"))
    codes.extend(selected(db, config))
    if config.get("watch"):
        codes.extend(
            r[0] for r in db.execute("SELECT code FROM watch WHERE group_name='重点关注' ORDER BY rowid")
        )
    denied = blocked(db)
    return [code for code in dict.fromkeys(codes) if code not in denied]


def pool(c, cfg):
    store = c.db
    normal = quality30.pool(c, cfg["scope"])
    ledger = store.read(selected, cfg)
    return sorted((set(normal) | set(ledger)) - store.read(blocked)) if ledger else normal
