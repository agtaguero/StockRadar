"""Share only the codes of open lots between the ledger and two opt-in workers."""

from radar.base import channels
from radar.base import monitor_state as focus
from radar.market import collection_settings as daily
from radar.market.worker_scope import blocked, pool, resolve, selected


def update(db, codes):
    """Called in the same transaction as the batch change. Rebuild on desktop open for older imports."""
    db.execute("DELETE FROM holdings43")
    db.executemany("INSERT INTO holdings43(code) VALUES(?)", ((code,) for code in sorted(codes)))


def ledger_view(c):
    store = c.db
    held = store.read(selected, dict(ledger=True))
    if not held or c.mode != "live":
        return []
    watch = focus.DEFAULT | channels.read(c.home / focus.CONFIG)
    collect = daily.DEFAULT | channels.read(c.home / daily.CONFIG)
    realtime = store.read(resolve, watch)
    archive = pool(c, collect)
    deny = store.read(blocked)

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
