"""Read-only, dated market snapshots. Never mutate signals or fire alerts."""

import json
from contextlib import closing
from pathlib import Path

from radar.base import database as sqlite3
from radar.base import sessions as trading
from radar.base.quote_fields import SECTORS
from radar.base.symbols import STOCK
from radar.base.timing import PREVIOUS, STALE, UNDATED, now, phase, quality
from radar.market import breadth as mood
from radar.market import quotes as feeds
from radar.market import sector_rotation as sectors


def select_sample(quotes, mode, clock):
    """Only one trading day per analysis. Competing feeds are not extra votes."""
    target = trading.previous_session(clock.date()) if phase(clock) == PREVIOUS else clock.date()
    found = {}
    for q in quotes:
        code = q.get("code", "")
        if not STOCK.fullmatch(code) or q.get("suspended") or not q.get("time"):
            continue
        if min(q.get(k, 0) for k in ("price", "prev", "volume")) <= 0:
            continue
        if mode == "live" and (
            q["time"][:10] != str(target) or quality(q, clock, mode) in (STALE, UNDATED)
        ):
            continue
        if code not in found or q["time"] > found[code]["time"]:
            found[code] = q
    newest = max((q["time"][:10] for q in found.values()), default="")
    return [
        dict(q, sector=q.get("sector") or SECTORS.get(q["code"], ""))
        for q in found.values()
        if q["time"][:10] == newest
    ]


def collect(cancel, progress, clock=now, interval=0.5):
    """A dated sweep is explicit. Time is checked per batch, not after a long download."""

    def check():
        if cancel.wait(interval):
            raise InterruptedError("已停止获取快照")

    universe = {}
    for rows in feeds.iter_market():
        if cancel.is_set():
            raise InterruptedError("已停止获取快照")
        universe.update({q["code"]: None for q in rows if STOCK.fullmatch(q["code"])})
        progress(f"正在读取沪深列表 · {len(universe)} 只")
    if not universe:
        raise feeds.FeedError("沪深列表为空，请稍后再试")
    codes = list(universe)
    started = clock()
    sample = []
    errors = 0
    for pos in range(0, len(codes), 80):
        check()
        batch = codes[pos : pos + 80]
        try:
            quotes = feeds.fetch_quotes(batch)
        except feeds.FeedError:
            errors += 1
            quotes = []
        t = clock()
        if started.date() != t.date() or phase(t) != phase(started):
            raise feeds.FeedError("采集期间交易时段已切换，请重新获取快照")
        sample.extend(select_sample([q for q in quotes if q["code"] in batch], "live", t))
        progress(f"分批核对报价 · {pos + len(batch)} / {len(codes)} · 有效 {len(sample)} 只")
    if not sample:
        raise feeds.FeedError("没有取得有效的同日行情，原快照已保留")
    return sample, len(codes), errors


def analyze(path, local, mode, cancel, progress, *, wide=False, clock=now):
    if wide and mode != "live":
        raise ValueError("请先切换为联网行情")
    if wide:
        sample, total, failed = collect(cancel, progress, clock)
    else:
        sample = select_sample(local, mode, clock())
        total = len([q for q in local if STOCK.fullmatch(q["code"])])
        failed = 0
    stamps = [q["time"] for q in sample]
    day = max(stamps, default="")[:10]
    meta = dict(
        day=day,
        mode=mode,
        total=total,
        count=len(sample),
        wide=wide,
        failed=failed,
        first=min(stamps, default=""),
        last=max(stamps, default=""),
        generated=clock().isoformat(" ", timespec="seconds"),
    )
    if not sample:
        return dict(meta=meta)
    progress(f"读取近期交易日 · {len(sample)} 只")
    pulse, rotation = compute(path, sample, day, cancel, progress)
    return dict(meta=meta, mood=pulse, sector=rotation, _sample=sample)


def compute(path, sample, day, cancel, progress, market=None):
    # Short individual reads avoid taking a long-lived read lock against the scan writer.
    url = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(url, uri=True, timeout=8)) as db:

        def history(code):
            if cancel.is_set():
                raise InterruptedError("快照计算已停止")
            items = []
            for (data,) in db.execute(
                "SELECT data FROM bars WHERE code=? AND date<=? AND finalized=1 ORDER BY date DESC LIMIT 40",
                (code, day),
            ):
                try:
                    b = json.loads(data)
                    if isinstance(b, dict) and b.get("date") and float(b.get("close", 0)) > 0:
                        items.append(b)
                except (ValueError, TypeError):
                    continue
            return items[::-1]

        pulse = mood.summarize(sample, history) if market is None else None
        progress("正在计算板块轮动和持续天数")
        rotation = sectors.summarize(sample, history, market)
    return pulse, rotation
