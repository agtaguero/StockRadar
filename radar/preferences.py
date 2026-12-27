"""Desktop preferences shared with background collection and library exchange."""

import math

DEFAULTS = dict(
    minScore=75,
    growth=False,
    tech=False,
    interval=30,
    desktop=True,
    sound=False,
    tray=False,
    auto=True,
    autoSweep=False,
    auctionAuto=False,
    dailyBackup=True,
)
POOLS = ("自选", "重点关注", "等待回调", "等待突破", "黑名单")


def numeric(value, high=1e9):
    x = float(value)
    if not math.isfinite(x) or x <= 0 or x > high:
        raise ValueError("数值超出范围")
    return x
