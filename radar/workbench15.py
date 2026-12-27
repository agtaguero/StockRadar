"""Qt 主线程管理任务与快照。评分线程自行打开 SQLite 连接，归档仅在完整扫描后触发。"""

import threading
from datetime import timedelta

from radar.base import error_log as errorlog
from radar.base.symbols import STOCK
from radar.base.timing import LIVE, confirmed, finalize_series, now, phase
from radar.market import quotes as feeds
from radar.strategy import multi_strategy as multi15
from radar.strategy import ranking as screen15
from radar.strategy import ranking_archive as journal15
from radar.strategy import session_factors as factors15
from radar.strategy import signal_history as history15

OPERATIONS = {"picks15", "journal15", "tune15", "research15", "config15"}
JOBS = {"rank15", "study15", "auction15"}
_BUSY = {"scan", "sweep", "refresh", "market", "quality", "panoramaWide"}


def fetch_benchmark(day):
    code = "sh000300"
    quotes = feeds.fetch_quotes([code])
    t = now()
    q = next(
        (
            v
            for v in quotes
            if v.get("code") == code and confirmed(v, t, today=False) and v["time"][:10] == day
        ),
        None,
    )
    if not q:
        raise feeds.FeedError("沪深300收盘日期不符，相对强度须另行核对")
    return q, finalize_series(feeds.fetch_history(code, include_source=True), q, t)


class Workbench:
    def __init__(self, bridge):
        self.bridge = bridge
        self.book = None
        self.stamp = None
        self.next_capture = None
        self.progress = ""

    def _stamp(self, t):
        c = self.bridge.core
        if c.mode == "demo":
            return c.revision15
        period = phase(t)
        return (c.revision15, t.date(), period, int(t.timestamp() // 15) if period == LIVE else 0)

    def _start(self, name, work, *, publish=False):
        b = self.bridge
        if name in b.jobs:
            raise ValueError("同一任务正在运行，请稍候")
        token = threading.Event()
        b.jobs[name] = token
        b.send(jobs=list(b.jobs))

        def post(kind, arg):
            if not token.is_set():
                b.received.emit((name, token, kind, arg))

        def run():
            try:
                result = work(token, lambda message: post("progress", message))
                post("ready", result)
            except Exception as e:
                errorlog.record(e)
                post("error", str(e) or "计算失败")

        # Finish an already accepted closing snapshot on normal exit. stop() suppresses
        # callbacks, and this writer has its own database connection and frozen inputs.
        thread = threading.Thread(target=run, daemon=not publish, name=name)
        b.services.thread_map[name] = thread
        thread.start()

    def rank(self, scope=None, day="", blocked=None):
        core = self.bridge.core
        path = core.home / f"{core.mode}.sqlite3"
        quotes = list(core.q.values())
        if blocked is None:
            blocked = {r["code"] for r in core.db.snapshot()["watch"] if r["group"] == "黑名单"}
        weights = core.weights15.copy()
        mode, config, market, t = core.mode, core.config.copy(), core.market_info, now()
        key = self._stamp(t)
        self.progress = "读取本地行情"

        def work(token, progress):
            book = screen15.build(
                path,
                quotes,
                mode,
                config,
                blocked,
                weights,
                market,
                t,
                scope=scope,
                day=day,
                cancel=token if scope is None else None,
                progress=progress,
                auction_auto=config["auctionAuto"],
            )
            return key, book

        self._start("rank15", work, publish=scope is not None)

    def capture(self, t, base):
        b = self.bridge
        c = b.core
        if (
            not factors15.auction_window(t)
            or "auction15" in b.jobs
            or (self.next_capture and t < self.next_capture)
        ):
            return
        self.next_capture = t + timedelta(seconds=60)
        data = c.db.snapshot()
        blocked = {r["code"] for r in data["watch"] if r["group"] == "黑名单"}
        tracked = [r["code"] for group in ("positions", "watch") for r in data[group]]
        codes = [k for k in dict.fromkeys([*tracked, *base]) if k not in blocked][:80]
        if codes:
            self._start("auction15", lambda *_: feeds.fetch_quotes(codes))

    def receive(self, name, event, arg):
        b = self.bridge
        if event == "progress":
            self.progress = arg
            b.send(rankProgress=arg)
            return
        del b.jobs[name]
        out = dict(jobs=list(b.jobs))
        if event == "error":
            b.services.record_error(arg)
            out.update(message=arg, multiError=dict(job=name, message=arg))
        elif name == "rank15":
            self.stamp, self.book = arg
            self.progress = ""
            out["rankReady"] = True
            if "saved" in self.book.info:
                out["message"] = (
                    "多策略收盘档案已保存" if self.book.info["saved"] else "已保留当日首次多策略档案"
                )
                out["journalReady"] = True
        elif name == "auction15":
            count = factors15.capture_auctions(b.core.db.connection, arg, now())
            if count:
                b.core.revision15 += 1
                out["message"] = f"已保存 {count} 条竞价快照"
        else:
            out["studyReady"] = arg
        b.send(**out)

    def request(self, op, x):
        b = self.bridge
        c = b.core
        db = c.db.connection
        if op == "journal15":
            return journal15.query(db, x)
        if op == "research15":
            code = x.get("code", "")
            strategy = x.get("strategy")
            if code not in c.q or not STOCK.fullmatch(code) or strategy not in multi15.STRATEGIES:
                raise ValueError("请先加载个股行情并选择策略")
            # Copy the data on the database owner thread. Only CPU work goes to the worker.
            q, bars, weights = c.q[code], c.db.bars(code), c.weights15
            benchmark = c.db.bars("sh000300") if strategy == "相对强度" else None
            auctions = factors15.auction_history(db, code) if strategy == "竞价异动" else None
            self._start(
                "study15",
                lambda *_: history15.research(
                    q, bars, strategy, benchmark=benchmark, auctions=auctions, weights=weights
                ),
            )
            return dict(jobs=list(b.jobs))
        if op == "config15":
            return dict(
                weights=c.weights15,
                defaults=multi15.DEFAULT_WEIGHTS,
                auctionAuto=c.config["auctionAuto"],
            )
        if op == "tune15":
            if {"sweep", "rank15", "quality", "auction15"}.intersection(b.jobs):
                raise ValueError("计算或采集中，请完成后再调整")
            weights = multi15.validated(x["weights"])
            auto = x.get("auctionAuto", False)
            if type(auto) is not bool or (auto and c.mode != "live"):
                raise ValueError("竞价采集仅支持联网模式")
            c.db.configure(dict(weights15=weights, auctionAuto=auto))
            c.config["auctionAuto"] = auto
            c.weights15 = weights
            c.revision15 += 1
            return dict(message="已保存，按新权重重算")
        if op != "picks15":
            raise ValueError("未知多策略操作")
        if "rank15" in b.jobs:
            return dict(busy=True, progress=self.progress)
        if _BUSY.intersection(b.jobs):
            return dict(busy=True, progress="行情或日线正在更新，完成后将自动计算")
        if self.stamp != self._stamp(now()) or not self.book or x.get("recalc"):
            self.rank()
            return dict(busy=True, progress=self.progress)
        return self.book.page(x)
