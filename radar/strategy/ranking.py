"""按一次固定的行情截面评分，压缩逐条证据，翻页不必再次评分。"""

import json
import zlib
from collections import Counter
from contextlib import closing
from pathlib import Path

from radar.base import database as sqlite3
from radar.base import timing
from radar.base.timing import STALE, UNDATED, quality
from radar.market import market_scan as scanner
from radar.market import overview as panorama
from radar.strategy import forward_records
from radar.strategy import multi_strategy as multi15
from radar.strategy import ranking_archive as journal15
from radar.strategy import session_factors as factors15

_STATUS = ("条件满足", "等待确认", "持续观察", "风险升高", "数据不足")
_PAGE = 24


class Book:
    def __init__(self, mode, day, weights, config, auction_auto=False):
        self.weights = multi15.validated(weights)
        self.threshold = max(75, config["minScore"])
        self.info = dict(
            mode=mode,
            day=day,
            version=multi15.VERSION,
            weights=self.weights,
            threshold=self.threshold,
            defaults=multi15.DEFAULT_WEIGHTS,
            auctionAuto=auction_auto,
            stamp="",
            scored=0,
            universe=0,
        )
        self.catalog = [
            dict(style=("短线", "波段")[i // 6], strategy=name, picked=0, confirmed=0, available=0)
            for i, name in enumerate(multi15.STRATEGIES)
        ]
        self.blocks = {}
        self.names = {}
        self.rows = []
        self.picks = set()

    def add(self, q, signals):
        code = q["code"]
        self.names[code] = q["name"].casefold()
        self.info["stamp"] = max(self.info["stamp"], q["time"])
        self.info["universe"] += 1
        self.info["scored"] += any(s["available"] for s in signals)
        for i, s in enumerate(signals):
            s["threshold"] = self.threshold
            self.catalog[i]["available"] += s["available"]
            self.catalog[i]["confirmed"] += s["status"] == "条件满足"
            self.rows.append((code, i, s["score"] if s["available"] else -1, s["status"]))
        self.blocks[code] = zlib.compress(
            json.dumps(signals, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode(), 1
        )

    def finish(self):
        self.rows.sort(key=lambda r: (_STATUS.index(r[3]), -r[2], r[0], r[1]))
        selected = [set(), set()]
        for code, i, score, status in self.rows:
            if status != "条件满足" or score < self.threshold:
                break
            group = selected[i // 6]
            if code not in group and len(group) < 5:
                group.add(code)
                self.picks.add((code, i))
                self.catalog[i]["picked"] += 1
        self.rows.sort(key=lambda r: r[:2] not in self.picks)
        counts = Counter(r[3] for r in self.rows)
        self.info.update(
            catalog=self.catalog,
            stats=dict(
                picked=len(self.picks),
                **{
                    k: counts[v]
                    for k, v in zip(("confirmed", "waiting", "watch", "risk", "missing"), _STATUS)
                },
            ),
        )
        return self

    def _read(self, code):
        signals = json.loads(zlib.decompress(self.blocks[code]))
        for i, s in enumerate(signals):
            s["picked"] = (code, i) in self.picks
        return signals

    def all_signals(self):
        for code in sorted(self.blocks):
            yield from self._read(code)

    def page(self, filters=None):
        x = filters or {}
        f = dict(
            style=x.get("style", ""),
            strategy=x.get("strategy", ""),
            status=x.get("status", ""),
            picked="1" if x.get("picked", "1") in (1, "1") else "",
            code=str(x.get("code", "")).strip()[:40],
            minScore=max(0, min(100, int(x.get("minScore") or 0))),
        )
        search = f["code"].casefold()
        group = {
            i
            for i, c in enumerate(self.catalog)
            if all(not f[k] or c[k] == f[k] for k in ("style", "strategy"))
        }
        found = [
            (code, i)
            for code, i, score, status in self.rows
            if i in group
            and (not f["picked"] or (code, i) in self.picks)
            and (not f["status"] or status == f["status"])
            and (not f["minScore"] or score >= f["minScore"])
            and (not search or search in code or search in self.names[code])
        ]
        pages = max(1, (len(found) + _PAGE - 1) // _PAGE)
        f["page"] = min(pages, max(1, int(x.get("page") or 1)))
        start = (f["page"] - 1) * _PAGE
        keys = found[start : start + _PAGE]
        cache = {c: self._read(c) for c in {code for code, _ in keys}}
        return dict(
            self.info,
            filters=f,
            total=len(found),
            pages=pages,
            busy=False,
            rows=[cache[c][i] for c, i in keys],
        )


def _history(db, code, day):
    bars = []
    for stamp, data, final in db.execute(
        "SELECT date,data,finalized FROM bars WHERE code=? AND date<=? ORDER BY date DESC LIMIT 60",
        (code, day),
    ):
        try:
            b = json.loads(data)
        except (TypeError, ValueError, RecursionError):
            continue
        if isinstance(b, dict) and b.get("date") == stamp:
            bars.append(dict(b, finalized=bool(final)))
    bars.reverse()
    return bars


def build(
    path,
    quotes,
    mode,
    config,
    blocked,
    weights,
    market,
    clock,
    *,
    scope=None,
    day="",
    progress=lambda _: None,
    cancel=None,
    auction_auto=False,
):
    """Only an explicit, complete sweep may write a journal. Never backfill a prior version."""

    def check():
        if cancel is not None and cancel.is_set():
            raise InterruptedError("多策略计算已取消")

    check()
    if scope is not None:
        wanted = {c for c, s in scope.items() if s == "scored"}
        sample = [
            q
            for q in quotes
            if q["code"] in scope
            and q.get("time", "")[:10] == day
            and q["time"][11:16] >= "15:00"
            and not q.get("suspended")
        ]
        eligible = [q for q in sample if q["code"] in wanted]
        if {q["code"] for q in eligible} != wanted or len(eligible) != len(wanted):
            raise ValueError("收盘行情未覆盖扫描清单，未写入多策略档案")
    else:
        sample = panorama.select_sample(quotes, mode, clock)
        day = sample[0]["time"][:10] if sample else ""
        eligible = [q for q in sample if not scanner._excluded(q, config, blocked)]
    book = Book(mode, day, weights, config, auction_auto)
    index = next((q for q in quotes if q["code"] == "sh000300" and q.get("time", "")[:10] == day), None)
    if index and scope is None and quality(index, clock, mode) in (STALE, UNDATED):
        index = None
    url = Path(path).resolve().as_uri() + ("?mode=ro" if scope is None else "?mode=rw")
    with closing(sqlite3.connect(url, uri=True, timeout=10, require_current=scope is not None)) as db:
        db.execute("PRAGMA foreign_keys=ON")

        def history(code):
            check()
            return _history(db, code, day)

        progress(f"核对板块和市场情绪 · {len(sample)} 只")
        ctx = factors15.contexts(
            sample,
            history,
            benchmark=index,
            auctions=factors15.load_auctions(db, day) if day else {},
            market=market,
        )
        for i, q in enumerate(eligible):
            if i % 250 == 0:
                progress(f"多策略评分 · {i} / {len(eligible)} 只")
            code = q["code"]
            signals = multi15.evaluate(q, history(code), ctx.get(code, {}), book.weights)
            book.add(q, signals)
        book.finish()
        check()
        if scope is not None:
            progress("保存多策略收盘档案")
            metadata = dict(
                version=multi15.VERSION,
                complete=True,
                universe=scope,
                scored=len(eligible),
                weights=book.weights,
                strategies=list(multi15.STRATEGIES),
                minScore=book.threshold,
                growth=config["growth"],
                tech=config["tech"],
                selection="仅限条件满足且达到门槛，按评分降序、代码升序、策略清单顺序，短线和波段各取前 5 只，同一风格每股至多 1 条",
                blocked=sorted(blocked),
            )

            def freeze_forward():
                if mode == "live":
                    first = [book._read(c)[i] for c, i in sorted(book.picks)]
                    forward_records.freeze(
                        db,
                        day,
                        "multi",
                        first,
                        {q["code"]: q for q in sample},
                        {k: v for k, v in metadata.items() if k != "universe"},
                        mode,
                        timing.now(),
                    )

            book.info["saved"] = journal15.freeze(
                db, day, book.all_signals(), metadata, on_publish=freeze_forward
            )
    return book
