"""Market, automatic closing review and security detail desks. All downloads are cancellable."""

import time
from datetime import datetime, timedelta

from . import (
    board50,
    center17,
    closeplan50,
    daily50,
    dossier50,
    entries50,
    expand50,
    feeds,
    finance28,
    funds28,
    ideas50,
    initials50,
    liveflow50,
    market50,
    personal50,
    research50,
    sector50,
    session47,
    shortlist58,
    statements28,
    supplement50,
    timeline50,
    timing,
    track50,
    trading,
    viewport50,
)
from .market50 import check, dump, stock

CACHE, WIDE, CLOSE, DETAIL, DEEP = "cache50", "wide50", "close50", "detail50", "reports50"
VIEW = "viewport50"
TRACK = "track50"
BARS = "studyBars50"
EXTRA = expand50.JOB
POOL = "checkPool50"
BULK = {WIDE, CLOSE, DEEP, BARS, EXTRA, POOL}
JOBS = {board50.JOB, CACHE, DETAIL, VIEW, TRACK, timeline50.JOB, liveflow50.JOB, *BULK}
OPERATIONS = {
    "work50",
    "market50",
    "review50",
    "shortlist58",
    "ideaTape50",
    TRACK,
    "updateMarket50",
    POOL,
    "refreshClose50",
    "schedule50",
    "cancelRetry50",
    "adopt50",
    "profile50",
    "profileTicks50",
    timeline50.JOB,
    "updateProfile50",
    "stopWork50",
    "watchQuotes50",
    "visibleRate50",
    "autoProfile50",
    "readVisible50",
    "rankingRate50",
    "deepen50",
    "deepenBars50",
    "compare50",
    "previewPersonal50",
    "insertPersonal50",
}


def _catalogue(directory, frame):
    return market50.index(directory, frame.get("quotes", {}))


def _cached(path, token, post):
    with research50.read(path) as db:
        directory = market50.stored(db, "directory")
        frame = market50.stored(db, "snapshot")
    check(token)
    return (
        directory,
        frame,
        _catalogue(directory, frame),
        "",
        market50.overview(frame),
        sector50.Snapshot(directory, frame),
    )


def _prepare(directory, frame, token):
    check(token)
    indexed = _catalogue(directory, frame)
    check(token)
    return (
        directory,
        frame,
        indexed,
        dump(frame),
        market50.overview(frame),
        sector50.Snapshot(directory, frame),
    )


def _load(previous, local, prior, token, post, *, names_only=False):
    directory = market50.for_quotes(previous, local, token, lambda msg: post("progress", msg))
    check(token)
    if directory is not previous or not prior:
        post("listing", (directory, market50.index(directory, prior), dump(directory)))
    check(token)
    if names_only:
        return None
    frame = market50.fetch(
        directory,
        token,
        lambda msg: post("progress", msg),
        lambda phase, rows: post("previews", (phase, rows)),
    )
    return _prepare(directory, frame, token)


def _save_frame(db, frame, body, listing="", *, directory=None):
    with db:
        if listing:
            db.execute(
                "INSERT OR REPLACE INTO market50 VALUES('directory',?,?)", (frame["observed"], listing)
            )
        names = ["snapshot"]
        if frame["phase"] in (timing.CLOSED, timing.PREVIOUS):
            names.append("closing")
        for k in names:
            db.execute("INSERT OR REPLACE INTO market50 VALUES(?,?,?)", (k, frame["observed"], body))
        if directory:
            from . import point52
            point52.capture(db,directory,frame,body)


def _calculate(path, frame, cfg, simulate, online, token, post, *, expansion=None):
    t = timing.now()
    if not simulate and frame.get("phase") not in (timing.CLOSED, timing.PREVIOUS):
        with research50.read(path) as db:
            frame = market50.stored(db, "closing")
    result = daily50.calculate(
        path,
        frame,
        cfg,
        t,
        simulate,
        online,
        token,
        lambda msg: post("progress", msg),
        lambda c, rows: post("bars", (c, rows)),
    )
    if expansion and expansion["day"] == result[0]["day"]:
        result[0]["expanded"] = {k: expansion[k] for k in ("start", "end", "saved", "needed", "status")}
    return result


def _merge(available, q):
    if not isinstance(available.get("time", ""), str):
        available = {}
    if isinstance(q.get("time"), str) and q["time"] and q["time"] >= (available.get("time") or ""):
        return q
    return available


def _lite(core):
    return {c: dict(name=q.get("name", "")) for c, q in core.q.items() if stock(c)}


class Desk:
    def __init__(self, b):
        self.b = b
        self.attached = False
        self.cfg = {"enabled": True, "network": False, "expand": False}
        self.expansion = expand50.Tracker()
        self.directory = {}
        self.indexed = {}
        self.sectors = sector50.Snapshot({}, {})
        self.local_index = {}
        self.empty_prints = {}
        self.frame = {}
        self.entries = entries50.Batch()
        self.personal_cache = {}
        self.tracking = {}
        self.summary = {}
        self.pool_check = None
        self.card = {}
        self.progress = {}
        self.issues = {}
        self.requested = ""
        self.plan = {}
        self.local_count = 0
        self.redo = None
        self.review_after = False
        self.prices = {}
        self._clear_previews()
        self.rate = viewport50.Rate()
        self.reader = viewport50.OnOpen()
        self.board = board50.Cycle(self)
        self.focussed = []
        self.full = ""
        self.personal_page = ""
        self.viewport = 0
        self.line = timeline50.Timeline(self)
        self.money = liveflow50.Panel(self)
        self.sections = {}
        self.section_code = ""
        self.section_day = ""
        self.section_counts = {}
        self.wanted = ()
        self.section_quote = {}
        self.queued_bars = []
        self.added = 0
        self.saved = {}

    @property
    def db(self):
        return self.b.core.db.connection

    @property
    def path(self):
        return self.b.core.home / f"{self.b.core.mode}.sqlite3"

    @property
    def simulated(self):
        return self.b.core.mode == "demo"

    def review_mode(self):
        if not self.cfg.get("enabled"):
            return "off"
        return "full" if self.cfg.get("network") else "local"

    def attach(self):
        if self.attached:
            return
        self.attached = True
        self.cfg = {**self.cfg, **center17.read(self.db, "review50", {})}
        self.card = daily50.digest(daily50.page(self.db)["report"])
        self.plan = closeplan50.load(self.db, timing.now())
        if not self.simulated:
            self.expansion.load(self.db)
            self.rate.load(self.db)
            self.reader.load(self.db)
            self.board.load()
        if self.simulated:
            if not self.card:
                self._close(False)
        elif self.db.execute(
            "SELECT 1 FROM market50 WHERE kind IN ('directory','snapshot') LIMIT 1"
        ).fetchone():
            path = self.path
            self._run(CACHE, "正在打开上次行情", lambda token, post: _cached(path, token, post))
        elif any(q.get("name") and not q.get("initials") for q in self.b.core.q.values()):
            initials50.warm()

    def detach(self):
        self.pool_check = None
        self.entries = entries50.Batch()
        self.rate = viewport50.Rate()
        self.reader = viewport50.OnOpen()
        self.board = board50.Cycle(self)
        self.attached = False
        self.tracking.clear()
        for name in JOBS:
            self._cancel(name)
        self.focussed = []
        self.full = ""
        self.personal_page = ""
        self.line = timeline50.Timeline(self)
        self.money = liveflow50.Panel(self)

    def _clear_previews(self):
        self.preview_phase = None
        self.pending_prices = {}
        self.names_only = False

    def _cancel(self, name):
        if name == DETAIL:
            self.reader.automatic = False
        if name == WIDE:
            self._clear_previews()
        token = self.b.jobs.pop(name, None)
        if token:
            token.set()
        self.progress.pop(name, None)

    def _run(self, name, title, work):
        if name in board50.RIVALS:
            self.board.cancel()
        if name in self.b.jobs:
            raise ValueError("该任务已在运行")
        self.issues.pop(name, None)
        self.progress[name] = title
        self.b.hub.run(name, work)

    def _plan(self, p):
        if self.plan != p:
            self.plan = p
            center17.write(self.db, closeplan50.KEY, p)

    def _retry(self, name):
        if name in (WIDE, CLOSE) and self.plan.get("status") == "running":
            self._plan(closeplan50.failed(self.plan, timing.now()))

    def _pending_codes(self):
        if not self.simulated:
            for (code,) in self.db.execute("SELECT code FROM watch UNION SELECT code FROM positions"):
                if code not in self.b.core.q and stock(code):
                    yield code

    def _unpriced(self):
        if not self.indexed:
            return {}
        return {
            code: dict(code=code, name=self.indexed[code][0], initials=self.indexed[code][2])
            for code in self._pending_codes()
            if code in self.indexed
        }

    def _complete_personal(self, received):
        """Transfer a first verified snapshot only. Never use a catalogue or preview as a mark."""
        now = timing.now()
        quotes = []
        if not received:
            return False
        for code in self._pending_codes():
            if code not in received:
                continue
            q = self._quote(code)
            if (
                q.get("code") == code
                and not q.get("priceConflict")
                and not q.get("suspended")
                and market50.current(q, now)
            ):
                copied = dict(q)
                entry = self.indexed.get(code)
                if entry and entry[0] == q["name"] and not copied.get("initials"):
                    copied["initials"] = entry[2]
                quotes.append(copied)
        if len(quotes) > 16:
            ticks = [q["time"] for q in quotes]
            conflicts = {
                (c, ts)
                for c, ts in self.db.execute(
                    "SELECT code,stamp FROM conflicts42 WHERE stamp BETWEEN ? AND ?",
                    (min(ticks), max(ticks)),
                )
            }
            quotes = [q for q in quotes if (q["code"], q["time"]) not in conflicts]
        else:
            quotes = [q for q in quotes if not dossier50.price_conflict(self.db, q["code"], q["time"])]
        if not quotes:
            return False
        self.b.core.accept(quotes, evaluate=False)
        return any(q["code"] in self.b.core.q for q in quotes)

    def badge(self):
        catalog = (
            dict(
                listed=len(self.directory["names"]),
                source=self.directory.get("source", ""),
                date=self.directory.get("day", ""),
                complete=bool(self.directory.get("complete")),
                warning=self.directory.get("warning", ""),
            )
            if self.directory.get("names")
            else {}
        )
        return dict(
            catalog=catalog,
            unpriced=self._unpriced(),
            expansion=self.expansion.state if not self.simulated else {},
            namesOnly=self.names_only,
            poolCheck=None if self.simulated else self.pool_check,
            viewport=self.rate.badge(timing.now()),
            autoProfile=self.reader.enabled,
            ranking=self.board.badge(timing.now()),
            plan=closeplan50.badge(self.plan, self.cfg, timing.now()) if not self.simulated else {},
            close=self.card,
            scope=market50.headline(self.summary, timing.now()) or catalog,
            config=self.cfg,
            progress=self.progress.copy(),
            issues=self.issues.copy(),
        )

    def personal(self):
        return personal50.view(self, timing.now())

    def _send(self, **extra):
        if "state" not in extra and (
            extra.get("workChanged50") in (CACHE, WIDE)
            or extra.get("viewportChanged50")
            or extra.get("profileChanged50")
        ):
            extra["personal50"] = self.personal()
        self.b.send(jobs=list(self.b.jobs), workBadge50=self.badge(), **extra)

    def _snapshot(self):
        return self.b.snapshot() if hasattr(self.b, "snapshot") else self.b.core.state()

    def _wide(self, *, review=False, names_only=False):
        if self.simulated:
            raise ValueError("示例库仅显示合成数据")
        if set(self.b.jobs) & BULK:
            raise ValueError("请先等待全市场更新或停止当前任务")
        if CACHE in self.b.jobs and not self.frame:
            raise ValueError("正在打开上次行情，请稍后重试")
        if names_only and review:
            raise ValueError("仅更新名录时无法同时复盘")
        self._cancel(CACHE)
        previous = self.directory or market50.stored(self.db, "directory")
        prior = self.frame.get("quotes", {})
        local = _lite(self.b.core)
        self.review_after = review
        self._clear_previews()
        self.names_only = names_only
        self._run(
            WIDE,
            "正在获取沪深清单",
            lambda token, post: _load(previous, local, prior, token, post, names_only=names_only),
        )

    def offer(self, directory, frame):
        """Reuse the same public snapshot as the cloud session. Never send private state back."""
        if not self.attached or self.simulated or WIDE in self.b.jobs or CACHE in self.b.jobs:
            return
        if self.frame.get("observed", "") < frame["observed"]:
            self._run(CACHE, "正在整理全市场快照", lambda token, post: _prepare(directory, frame, token))

    def _close(self, online, *, expansion=None):
        if set(self.b.jobs) & BULK:
            raise ValueError("正在更新收盘或补充资料，请等待完成或停止后重试")
        simulate = self.simulated
        cfg = {k: self.b.core.config[k] for k in ("growth", "tech")}
        path = self.path
        frame = self.frame
        self._run(
            CLOSE,
            "正在整理收盘资料",
            lambda token, post: _calculate(
                path, frame, cfg, simulate, online, token, post, expansion=expansion
            ),
        )

    def _expire_previews(self, t):
        if not self.pending_prices:
            return
        codes, full = self.visible()
        if self.preview_phase != market50.phase_key(t):
            self._clear_previews()
        else:
            expired = [
                c
                for c in codes
                if c in self.pending_prices and not market50.current(self.pending_prices[c], t)
            ]
            if not expired:
                return
            for c in expired:
                del self.pending_prices[c]
        if codes and not full:
            self.b.send(previewQuotes50=True)

    def _price_poll(self, t, *, entering=False):
        if not self.attached or self.simulated:
            return
        self.money.poll(t)
        if not viewport50.foreground(self.b):
            self._cancel(VIEW)
            return
        if not entering:
            self._expire_previews(t)
            self.line.poll(t)
        codes, full = self.visible()
        if not codes or not viewport50.active(self.b, t):
            self._cancel(VIEW)
            return
        if VIEW in self.b.jobs:
            return
        if (
            DETAIL in self.b.jobs
            and self.section_code in codes
            and self.sections.get("quote") == "请求中"
        ):
            # Wait only for an overlapping price request. Reports may take several refreshes.
            return
        if self.rate.due(t, self.b.core.config["interval"]):
            self.b.hub.run(VIEW, lambda token, post: feeds.fetch_quotes(codes, book=full, cancel=token))

    def _expire_pool(self, t):
        sample = self.pool_check
        if not sample or sample.get("stale") or not self.attached or self.simulated:
            return
        checked = datetime.fromisoformat(sample["checked"])
        if (
            t < checked
            or market50.phase_key(checked) != market50.phase_key(t)
            or sample["live"]
            and (session47.window(t) != "live" or (t - checked).total_seconds() > 120)
        ):
            self.pool_check = dict(sample, stale=True)
            self._send(workChanged50=POOL)

    def poll(self, t):
        self._expire_pool(t)
        self._read_visible(t)
        self._price_poll(t)
        self.board.poll(t, _prepare)
        if (
            not self.attached
            or self.simulated
            or not self.cfg["enabled"]
            or getattr(self.b, "sensitive", False) is True
            or set(self.b.jobs) & {CACHE, *BULK}
        ):
            return
        if trading.is_session(t.date()) and t.hour == 15 and t.time() < daily50.CLOSE:
            return
        day = daily50.due(t)
        if not trading.automatic(datetime.fromisoformat(day).date()) or not trading.verified(t.date()):
            return
        try:
            if self.requested != day:
                self.requested = day
                self.redo = t + timedelta(minutes=2)
                self.local_count = self._local_prices(day, t)
                if (
                    self.card.get("day") != day
                    or not self.card.get("n")
                    or self.local_count > self.card["n"]
                ):
                    self._close(False)
                    self._send()
                    return
            if self.redo and t >= self.redo:
                self.redo = t + timedelta(minutes=5)
                n = self._local_prices(day, t)
                if n > self.local_count and n > self.card.get("n", 0):
                    self.local_count = n
                    self._close(False)
                    self._send()
                    return
            if self.cfg["network"] and closeplan50.should(self.plan, day, t):
                self._plan(closeplan50.begin(self.plan, day, t))
                self._wide(review=True)
                self._send()
            elif expand50.eligible(self.cfg, self.plan, self.expansion.state, day, t):
                cfg = {k: self.b.core.config[k] for k in ("growth", "tech")}
                path = self.path
                self.expansion.start(self.db, day, t)
                try:
                    self._run(
                        EXTRA,
                        "盘后补资料 · 核对已保存的收盘",
                        lambda token, post: expand50.run(path, cfg, day, token, post),
                    )
                except Exception:
                    self.expansion.finish(self.db, "failed", ["补资料任务未能启动"])
                    raise
                self._send()
        except Exception:
            self.issues[CLOSE] = "自动复盘未执行，请检查本地存储或手动刷新"
            try:
                self._retry(WIDE)
            except Exception:
                self.b.services.record_error(self.issues[CLOSE])
            self._send()

    def _local_prices(self, day, t):
        return sum(stock(c) and daily50._close(q, day, t, False) for c, q in self.b.core.q.items())

    def _quote(self, c):
        frame = self.frame.get("quotes", {}).get(c, {})
        local = self.b.core.q.get(c, {})
        recent = self.prices.get(c, {})
        direct = self.section_quote if self.section_quote.get("code") == c else {}
        q = _merge(_merge(frame, local), recent)
        if q.get("priceConflict"):
            return q
        if q and any(
            r.get("time") == q.get("time")
            and (r.get("priceConflict") or r.get("price") != q.get("price") and market50.valid(r))
            for r in (frame, local, recent, direct)
        ):
            return dict(q, priceConflict=True)
        if (
            direct.get("code") == c
            and direct.get("price") == q.get("price")
            and direct.get("time") == q.get("time")
            and "depth" in direct
        ):
            return direct
        return q

    def _adopt(self, c):
        c = statements28.code_of(c)
        if self.simulated and c not in self.b.core.q:
            raise ValueError("示例库没有这只股票")
        q = self._quote(c)
        if q.get("priceConflict") or dossier50.price_conflict(self.db, c, q.get("time")):
            raise ValueError("同秒报价冲突，请等下一笔报价后再试")
        if not market50.valid(q):
            raise ValueError("暂缺有效报价，请先在个股资料中更新行情")
        if not self.simulated and q is not self.b.core.q.get(c):
            self.b.core.accept([dict(q)], evaluate=False)
        if c not in self.b.core.q:
            raise ValueError("行情尚未核实，暂不能加入。请刷新后重试")
        return dict(code=c, state=self._snapshot())

    def _peek(self, c, t):
        """Ephemeral prices are only for display, never a source for adoption or research."""
        q = self._quote(c)
        new = self.pending_prices.get(c)
        if not new or not market50.current(new, t):
            return q
        if (q.get("time") or "") >= new["time"]:
            if q.get("time") == new["time"] and q.get("price") != new["price"]:
                return dict(q, priceConflict=True)
            return q
        if dossier50.price_conflict(self.db, c, new["time"]):
            return q
        return dict(new, preview=True)

    def _with_activity(self, row, t):
        """Annotate visible rows only. Previous closes retain their original stamps."""
        if self.simulated or row.get("quality") == "报价冲突":
            return row
        c = row["code"]
        if not self.empty_prints and not self.frame.get("noTrades"):
            return row
        notices = [
            observation
            for item in (self.empty_prints.get(c), self.frame.get("noTrades", {}).get(c))
            if (observation := market50.no_trade(item, c, t))
        ]
        if notices and not market50.current(row.get("quote", row), t):
            row["noTrade"] = max(notices, key=lambda r: r["time"])
        return row

    def _market(self, x):
        scope = x.get("scope", "all")
        if scope not in ("all", "watch", "held"):
            raise ValueError("请选择行情范围")
        if scope == "all":
            indexed = self.indexed.copy()
            wanted = None
        else:
            sql = (
                "SELECT code FROM watch WHERE group_name <> '黑名单'"
                if scope == "watch"
                else "SELECT code FROM positions WHERE qty>0"
            )
            wanted = {c for (c,) in self.db.execute(sql) if stock(c)}
            indexed = {c: self.indexed[c] for c in wanted if c in self.indexed}
        # Rows absent from the directory (including locally imported codes) still belong in search.
        for c in wanted if wanted is not None else self.b.core.q:
            if c in indexed or not stock(c):
                continue
            q = self.b.core.q.get(c)
            old = self.local_index.get(c)
            if not old or old[3] is not q:
                n = q["name"] if q else "暂缺名称"
                hint = market50.normal((q or {}).get("initials"))
                self.local_index[c] = market50.entry(n, q, hint)
            indexed[c] = self.local_index[c]
        group = x.get("sector", "")
        if group:
            if not isinstance(group, str) or group not in sector50.TITLES:
                raise ValueError("请选择交易所行业门类")
            codes = self.sectors.codes(group)
            indexed = {c: indexed[c] for c in codes if c in indexed}
        t = timing.now()
        preview = (
            x.get("preview") is True
            and self.pending_prices
            and WIDE in self.b.jobs
            and self.preview_phase == market50.phase_key(t)
            and not self.simulated
        )
        result = market50.page(
            indexed,
            x,
            t,
            latest=(lambda c: self._peek(c, t)) if preview else self._quote,
            demo=self.simulated,
        )
        for r in result["rows"]:
            self._with_activity(r, t)
        return dict(
            result,
            demo=self.simulated,
            badge=self.badge(),
            sectors={k: v["title"] for k, v in self.sectors.summary.items()},
            sector=self.sectors.summary.get(group) if group else None,
        )

    def _profile(self, c):
        s = dossier50.page(self.b.core, c, self._quote(c), self.directory)
        t = timing.now()
        self._with_activity(s, t)
        self.money.apply(s, t)
        return dict(
            s,
            peers=self.sectors.profile(c),
            sections=self.sections.copy() if c == self.section_code else {},
            reading=self.reader.automatic,
            active=self.section_code if DETAIL in self.b.jobs else "",
        )

    def visible(self):
        if time.monotonic() - self.viewport > 75 or self.simulated:
            return [], ""
        if self.personal_page:
            if not self.rate.seconds:
                return [], ""
            return viewport50.personal_codes(self.b.core, self.personal_page, self.focussed), ""
        return self.focussed, self.full

    def _follow(self, x):
        codes = x.get("codes", [])
        personal = x.get("personal", "")
        column = x.get("column", "")
        if (
            not isinstance(codes, list)
            or personal not in ("", "star", "wallet")
            or personal
            and (x.get("ranking") or x.get("detail"))
            or not isinstance(column, str)
            or column
            and (column not in self.reader.columns or x.get("detail") is not True)
            or type(x.get("ranking", False)) is not bool
            or x.get("ranking")
            and x.get("detail") is True
            or len(codes) > 30
            or not all(stock(c) for c in codes)
            or x.get("detail") is True
            and len(codes) != 1
            or (x.get("timeline") is True or x.get("funds") is True)
            and x.get("detail") is not True
            or x.get("timeline") is True
            and x.get("funds") is True
        ):
            raise ValueError("只可跟踪当前行情页或单只股票")
        codes = list(dict.fromkeys(codes))
        if personal:
            codes = viewport50.personal_codes(self.b.core, personal, codes) if self.rate.seconds else []
        full = codes[0] if x.get("detail") is True else ""
        if set(self.focussed) != set(codes) or full != self.full or personal != self.personal_page:
            self._cancel(VIEW)
            self.issues.pop(VIEW, None)
            self.rate.changed = True
        self.focussed = codes
        self.full = full
        self.personal_page = personal
        self.viewport = time.monotonic()
        if self.reader.visit(full, column):
            self._stop_reading()
        self.board.visit(x.get("ranking") is True)
        self.line.focus(full if x.get("timeline") is True else "")
        self.money.focus(full if x.get("funds") is True else "")
        if self.money.focused:
            self.money.poll(timing.now())
        if self.rate.seconds and self.rate.changed and codes:
            self._price_poll(timing.now(), entering=True)
        return dict(watching=len(self.focussed))

    def _compare(self, x):
        codes = x.get("codes", [])
        if not isinstance(codes, list) or not 2 <= len(codes) <= 5 or not all(stock(c) for c in codes):
            raise ValueError("请选择 2 至 5 只股票进行对照")
        if len(set(codes)) != len(codes):
            raise ValueError("请不要重复选择")
        return dict(
            items=[
                self._with_activity(
                    dossier50.page(self.b.core, c, self._quote(c), self.directory, compare=True),
                    timing.now(),
                )
                for c in codes
            ]
        )

    def _add_personal(self, x):
        added = self.entries.insert(self, x)
        message = f"已添加 {len(added)} 只" + ("自选股" if x["kind"] == "watch" else "持仓")
        try:
            self._complete_personal(added)
        except Exception as exc:
            self.b.services.record_error(exc)
            message += "，行情待补充"
        if hasattr(self.b, "capture_pool"):
            self.b.capture_pool(timing.now())
        if x["kind"] == "position" and hasattr(self.b, "check_risk"):
            self.b.check_risk()
        return dict(added=len(added), message=message, state=self._snapshot())

    def request(self, op, x):
        if op == "previewPersonal50":
            return self.entries.preview(self, x)
        if op == "insertPersonal50":
            return self._add_personal(x)
        if op == "work50":
            return self.badge()
        if op == "market50":
            return self._market(x)
        if op == "profile50":
            return self._profile(statements28.code_of(x.get("code")))
        if op == timeline50.JOB:
            return self.line.request(x)
        if op == "profileTicks50":
            codes = x.get("codes")
            if (
                not isinstance(codes, list)
                or not 1 <= len(codes) <= 5
                or not all(stock(c) for c in codes)
                or len(set(codes)) != len(codes)
            ):
                raise ValueError("只可刷新一到五只不同股票")
            t = timing.now()
            rows = [
                dossier50.ticker(
                    self.b.core, c, self._quote(c), t, name=self.directory.get("names", {}).get(c)
                )
                for c in codes
            ]
            for row in rows:
                self._with_activity(row, t)
            if len(rows) == 1:
                self.money.apply(rows[0], t)
            else:
                for row in rows:
                    row["quote"].pop("depth", None)
                    row["quote"].pop("bookStats", None)
            return dict(day=market50.asof(t), items=rows)
        if op == "compare50":
            return self._compare(x)
        if op == "ideaTape50":
            return ideas50.page(self, x, timing.now())
        if op == "review50":
            return dict(daily50.page(self.db, x), badge=self.badge())
        if op == "shortlist58":
            return shortlist58.page(self.db,x)
        if op == TRACK:
            n = track50.duration(x)
            self._cancel(TRACK)
            self.issues.pop(TRACK, None)
            version = track50.revision(self.db)
            if version is None:
                raise ValueError("请先保存一份收盘复盘")
            cached = self.tracking.get((version, n))
            if cached is None:
                path = self.path

                def run(token, post):
                    return version, track50.calculate(path, n, token)

                self._run(TRACK, "正在核对历史发布版本与收盘数据", run)
            return dict(badge=self.badge(), ready=cached)
        if op == "watchQuotes50":
            return self._follow(x)
        if op == "autoProfile50":
            if self.simulated:
                raise ValueError("请先切换到联网行情")
            self.reader.set(self.db, x.get("enabled"))
            if not self.reader.enabled:
                self._stop_reading()
            return self.badge()
        if op == "readVisible50":
            if self.reader.target == (x.get("code"), x.get("column")):
                self._read_visible(timing.now())
                return dict(wait=self.reader.delay_ms())
            return {}
        if op == "rankingRate50":
            return self.board.set(x.get("minutes"))
        if op == "visibleRate50":
            if self.simulated:
                raise ValueError("请先切换到联网行情")
            self.rate.set(self.db, x.get("seconds"))
            if self.personal_page and not self.rate.seconds:
                self._follow({})
            self._send(viewportChanged50=True)
            return self.badge()
        if op == "adopt50":
            result = self._adopt(x.get("code"))
            if "idea" in x:
                result["idea"] = ideas50.reminder(self, x["idea"], result["code"], timing.now())
            return result
        if op == "stopWork50":
            name = x.get("name")
            if name == board50.JOB:
                return self.board.set(0)
            if name not in {*BULK, DETAIL, TRACK}:
                raise ValueError("请选择可停止的任务")
            active = name in self.b.jobs
            self._cancel(name)
            if active and name in (WIDE, CLOSE) and not self.simulated:
                day = daily50.due(timing.now())
                if self.cfg["network"] and (
                    self.review_after or name == CLOSE or self.plan.get("status") == "running"
                ):
                    self._plan(closeplan50.stopped(self.plan, day))
                if name == CLOSE:
                    self.redo = None
                    self.requested = day
            if name == WIDE:
                self.review_after = False
            if name == EXTRA:
                self.expansion.finish(self.db, "stopped")
            if name == DETAIL:
                self.reader.pending = False
                self.sections = {k: v if v != "请求中" else "已停止" for k, v in self.sections.items()}
            self.issues[name] = "股票池检查已停止" if name == POOL else "更新已停止，保留已完成的资料"
        elif op == "cancelRetry50":
            if (
                self.simulated
                or self.plan.get("status") != "retry"
                or self.plan.get("day") != daily50.due(timing.now())
            ):
                raise ValueError("当前没有待补查的收盘任务")
            self._plan(closeplan50.stopped(self.plan, self.plan["day"]))
        elif op == "schedule50":
            if self.simulated or any(type(x.get(k)) is not bool for k in ("network", "enabled")):
                raise ValueError("请在联网行情中选择复盘方式")
            expand = x.get("expand", False)
            if (
                type(expand) is not bool
                or expand
                and not (x["enabled"] and x["network"] and x.get("confirmExpansion") is True)
            ):
                raise ValueError("请先确认全市场复盘后的自动补资料范围")
            cfg = dict(enabled=x["enabled"], network=x["enabled"] and x["network"], expand=expand)
            center17.write(self.db, "review50", cfg)
            self.cfg = cfg
            self.requested = ""
            if not expand and self.expansion.running():
                self._cancel(EXTRA)
                self.expansion.finish(self.db, "stopped")
            if not cfg["network"]:
                if self.plan.get("status") in ("running", "retry"):
                    self._plan(closeplan50.stopped(self.plan, self.plan["day"]))
                if self.review_after:
                    self._cancel(WIDE)
                self.review_after = False
                self._cancel(CLOSE)
        elif op == POOL:
            from . import pilot50, scout50

            if self.simulated:
                raise ValueError("请先切换至联网行情")
            if set(self.b.jobs) & {*BULK, "cloudMarket50", "cloudList50"}:
                raise ValueError("请等待正在进行的市场任务完成，或先停止该任务")
            batch = scout50.check_batch(x.get("batch", pilot50.DEFAULTS["batch"]))
            previous = self.directory
            self.pool_check = None
            self._run(
                POOL,
                "正在核对沪深清单",
                lambda token, post: scout50.check_pool(previous, batch, token, post),
            )
        elif op == "updateMarket50":
            self._wide(review=x.get("review") is True, names_only=x.get("namesOnly") is True)
        elif op == "refreshClose50":
            if x.get("online") is True:
                if self.simulated or timing.phase(timing.now()) not in (timing.CLOSED, timing.PREVIOUS):
                    raise ValueError("请在交易日收盘后或开盘前更新全市场收盘。盘中可查看已有复盘")
                self._wide(review=True)
            else:
                self._close(False)
        elif op == "updateProfile50":
            if self.simulated:
                raise ValueError("请在联网行情中更新")
            c = statements28.code_of(x.get("code"))
            group = "quick" if x.get("quick") is True else x.get("group", "all")
            if not isinstance(group, str) or group not in dossier50.GROUPS:
                raise ValueError("请选择要更新的个股资料")
            t = timing.now()
            self._update_profile(c, t, dossier50.sections(group, t))
        elif op == "deepenBars50":
            scope = x.get("scope")
            if (
                self.simulated
                or x.get("confirm") is not True
                or scope not in supplement50.SCOPES
                or set(self.b.jobs) & {CACHE, *BULK}
            ):
                raise ValueError("请先结束当前任务并确认补充日线的范围")
            cfg = {k: self.b.core.config[k] for k in ("growth", "tech")}
            self.added = 0
            path, frame, t = self.path, self.frame, timing.now()
            self._run(
                BARS,
                "核对最近收盘和已存日线",
                lambda token, post: supplement50.run(path, frame, cfg, t, scope, token, post),
            )
        elif op == "deepen50":
            if self.simulated or x.get("confirm") is not True or set(self.b.jobs) & {CACHE, *BULK}:
                raise ValueError("请先完成收盘更新并确认批量下载近期财报")
            scope = x.get("scope", "reports")
            if scope not in ("values", "reports", "all"):
                raise ValueError("请选择补齐财报或行业估值")
            codes = sorted(c for c in self.directory.get("names", {}) if stock(c))
            path, t = self.path, timing.now()
            if (
                not codes
                or not self.directory.get("complete")
                or self.directory.get("day") not in (market50.asof(t), str(t.date()))
            ):
                raise ValueError("请先更新沪深全市场清单")
            self.saved = dict(report=0, value=0)
            self._run(
                DEEP,
                "核对财报与估值覆盖",
                lambda token, post: expand50.financials(path, codes, t, token, post, scope),
            )
        else:
            raise ValueError("未知工作台操作")
        if op in ("stopWork50", "schedule50") and WIDE not in self.b.jobs:
            self._send(previewQuotes50=True)
        else:
            self._send()
        return self.badge()

    def _readable(self):
        return (
            self.attached
            and not self.simulated
            and self.reader.enabled
            and self.reader.target
            and self.visible()[1] == self.reader.target[0]
            and viewport50.foreground(self.b)
        )

    def _stop_reading(self):
        if self.reader.automatic:
            self._cancel(DETAIL)
            self.sections = {k: v for k, v in self.sections.items() if v != "请求中"}
            self.queued_bars = []
            self._send(workChanged50=DETAIL)

    def _read_visible(self, t):
        if not (self.reader.pending or self.reader.automatic):
            return
        if not self._readable():
            self._stop_reading()
            return
        if DETAIL in self.b.jobs or not self.reader.pending or self.reader.delay_ms():
            return
        c, column = self.reader.target
        day = market50.asof(t)
        # Foreground streaming already handles the book in-session. Don't ask for
        # intraday net flows here. They have their own price and timestamp checks.
        parts = list(self.reader.missing(c, dossier50.GROUPS[column], day))
        if "bars" in parts:
            rows = research50.history(self.db, c, day, 120)
            if len(rows) == 120 and rows[-1]["date"] == day:
                parts.remove("bars")
        if "quote" in parts:
            q = self.b.core.q.get(c)
            if (
                VIEW in self.b.jobs
                or self.rate.retry
                and t < self.rate.retry
                or q
                and q.get("depth")
                and market50.current(q, t)
            ):
                parts.remove("quote")
        if parts:
            self._update_profile(c, t, tuple(parts), automatic=True)
            self._send(workChanged50=DETAIL)

    def _update_profile(self, c, t, parts, *, automatic=False):
        self._cancel(DETAIL)
        if c != self.section_code:
            self.sections = {}
            self.section_quote = {}
        else:
            self.sections = {k: v for k, v in self.sections.items() if v != "请求中"}
        self.section_code = c
        self.section_day = market50.asof(t)
        self.section_counts = {}
        self.queued_bars = []
        self.wanted = parts
        if not automatic and c == self.money.focused and "stock" in parts:
            self.money.poll(t, manual=True)
        if "quote" in parts and self.full == c:
            # A manual refresh supersedes the foreground-only task for the same code.
            self._cancel(VIEW)
            self.rate.started(t)
        self.reader.started(c, automatic)
        self.sections.update({k: "请求中" for k in parts})
        title = "正在更新当前栏目" if automatic else "连接公开数据源"
        self._run(
            DETAIL,
            f"{c} · {title}",
            lambda token, post: dossier50.download(c, t, token, post, parts=parts, incremental=True),
        )

    def _finance_batch(self, arg):
        if self.sections.get("finance") != "请求中":
            return
        label, rows = arg
        c = self.section_code
        if label != "同行估值" and any(row["code"] != c for row in rows):
            raise ValueError("财报与当前股票不符")
        message = dossier50.save(
            self.b.core, c, "finance", dict(rows=rows, partial=[]), counts=self.section_counts
        )
        self.progress[DETAIL] = f"{c} · 已核对{label} · {message}，继续补充其余资料"
        self._send(profileChanged50=c, section50="finance")

    def _section(self, arg):
        k, data, error = arg
        if k not in self.wanted:
            return
        c = self.section_code
        if error:
            self.sections[k] = error
        elif k == "quote" and isinstance(data, dict) and data.get("noTrade"):
            obs = market50.no_trade(data["noTrade"], c, timing.now())
            if obs:
                self.empty_prints[c] = obs
                while len(self.empty_prints) > 240:
                    self.empty_prints.pop(next(iter(self.empty_prints)))
            self.sections[k] = "来源显示零成交量" if obs else "未取得有效报价"
        else:
            try:
                if k == "bars" and self.sections.get("quote") == "请求中":
                    self.queued_bars = data
                self.sections[k] = dossier50.save(self.b.core, c, k, data, counts=self.section_counts)
                if k == "quote":
                    self.section_quote = data
                    if self.full == c and market50.current(data, timing.now()):
                        self.rate.started(timing.now())
                        self.rate.received(timing.now(), True)
                        self.issues.pop(VIEW, None)
                if k == "quote" and self.queued_bars:
                    self.sections["bars"] = dossier50.save(
                        self.b.core, c, "bars", self.queued_bars, counts=self.section_counts
                    )
                    self.queued_bars = []
            except (KeyError, TypeError, ValueError, RuntimeError):
                self.sections[k] = "资料未通过校验"
        self.reader.received(c, k, self.section_day, error)
        n = sum(self.sections[k] != "请求中" for k in self.wanted)
        self.progress[DETAIL] = f"{c} · {n}/{len(self.wanted)} · {dossier50.SECTIONS[k]}"
        self._send(profileChanged50=c, section50=k)

    def _cache_prices(self, fresh):
        # Keep the last visible pages when paging back. Never roll a stock back in time.
        for c, q in fresh.items():
            current = self.prices.pop(c, {})
            if current and q.get("time") == current.get("time"):
                if q.get("price") != current.get("price") or current.get("priceConflict"):
                    self.prices[c] = dict(current, priceConflict=True)
                    continue
                if (
                    "depth" in current
                    and "depth" not in q
                    and q.get("source") == current.get("source")
                    and q.get("volume") == current.get("volume")
                    and q.get("amount") == current.get("amount")
                ):
                    q = dict(q, depth=current["depth"])
            self.prices[c] = _merge(current, q)
        while len(self.prices) > 240:
            self.prices.pop(next(iter(self.prices)))

    def _received_frame(self, arg, *, listing=""):
        directory, frame, indexed, body, summary, sectors = arg
        if self.frame.get("observed", "") > frame.get("observed", ""):
            return False
        if body:
            if (
                frame.get("phase") in (timing.LIVE, timing.NOON)
                and frame.get("phase") == self.frame.get("phase")
                and summary.get("count", 0) < self.summary.get("count", 0) * 0.8
                and market50.headline(self.summary, timing.now()).get("quality") == frame["phase"]
            ):
                self.issues[WIDE] = (
                    f"本次只核实 {summary.get('count', 0):,} 只，保留上一次仍有效的行情快照"
                )
                self._cache_prices({c: q for c, q in frame["quotes"].items() if c in self.focussed})
                return False
            if (
                frame.get("phase") in (timing.CLOSED, timing.PREVIOUS)
                and self.frame.get("phase") in (timing.CLOSED, timing.PREVIOUS)
                and self.frame.get("quotes")
                and len(frame["quotes"]) < len(self.frame["quotes"])
            ):
                prev = max(q["time"][:10] for q in self.frame["quotes"].values())
                now = max(q["time"][:10] for q in frame["quotes"].values())
                if prev == now:
                    self.issues[WIDE] = "本次收盘覆盖较少，保留上次收盘快照"
                    return False
            _save_frame(self.db, frame, body, listing, directory=directory)
        self.frame, self.indexed, self.directory = frame, indexed, directory
        self.personal_cache.clear()
        self.sectors = sectors
        self.summary = summary
        return True

    def _received_close(self, arg):
        report, got, extra = arg
        if not self.simulated and report["day"] != market50.asof(timing.now()):
            self.requested = ""
            raise ValueError("跨过收盘日，已忽略旧结果。请重新生成")
        if extra["reports"]:
            finance28._save(self.db, extra["reports"])
        if extra.get("flows"):
            funds28._save(self.db, extra["flows"], False)
        saved, note = daily50.record(
            self.db, report, got, contrasts=extra.get("contrasts"), trail=extra.get("trail"),
            archive59=extra.get("archive59"),
        )
        # Conflicts can invalidate observations even when a smaller new report is discarded.
        self._cancel(TRACK)
        self.tracking.clear()
        self.card = daily50.digest(saved)
        if report["online"] and self.cfg["network"]:
            self._plan(closeplan50.after(self.plan, saved, timing.now()))
        return f"{saved['day']} · {note} · {saved['market']['n']:,} 只收盘样本"

    def receive(self, name, event, arg, token):
        if token is not self.b.jobs.get(name) or token.is_set() or not self.attached:
            return
        try:
            if name == DETAIL and self.reader.automatic and not self._readable():
                self._stop_reading()
                return
            if name == board50.JOB:
                self.board.receive(event, arg, timing.now())
                return
            if event == "progress":
                self.progress[name] = str(arg)[:120]
                self.b.send(workProgress50=self.progress.copy())
                return
            if name == liveflow50.JOB:
                self.money.receive(event, arg)
                return
            if name == timeline50.JOB:
                self.line.receive(event, arg)
                return
            if name == DETAIL and event == "financeBatch":
                self._finance_batch(arg)
                return
            if name == DETAIL and event == "section":
                self._section(arg)
                return
            if name == WIDE and event == "previews":
                phase, updates = arg
                if not self.names_only and phase == market50.phase_key(timing.now()):
                    self.preview_phase = phase
                    for c, q in updates.items():
                        if q:
                            self.pending_prices[c] = q
                        else:
                            self.pending_prices.pop(c, None)
                    codes, full = self.visible()
                    if not full and any(c in updates for c in codes):
                        self.b.send(previewQuotes50=True)
                return
            if name == WIDE and event == "listing":
                directory, indexed, body = arg
                with self.db:
                    self.db.execute(
                        "INSERT OR REPLACE INTO market50 VALUES('directory',?,?)",
                        (market50.stamp(timing.now()), body),
                    )
                self.directory, self.indexed = directory, indexed
                self._send(workChanged50="listing")
                return
            if name == EXTRA and event in ("bars", "reports"):
                self.expansion.write(self.b.core, event, arg)
                return
            if name == CLOSE and event == "bars":
                supplement50.save(self.b.core, *arg)
                return
            if name == BARS and event == "bars":
                self.added += int(bool(supplement50.save(self.b.core, *arg)))
                return
            if name == DEEP and event == "reports":
                self.saved[arg[0]["kind"]] += finance28._save(self.db, arg)
                return
            if event not in ("done", "error"):
                return
            self.b.jobs.pop(name, None)
            self.progress.pop(name, None)
            if name == WIDE:
                self._clear_previews()
            if name == DETAIL:
                self.reader.automatic = False
            if event == "error":
                if name == VIEW:
                    self.rate.received(timing.now(), False, str(arg))
                self._retry(name)
                self.issues[name] = str(arg)[:220]
                if name == EXTRA:
                    self.expansion.finish(self.db, "failed", ["补资料未完成，已保留核实的批次"])
                if name == WIDE:
                    self.review_after = False
                self._send(workChanged50=name)
                return
            extra = {}
            if name == POOL:
                self.pool_check = arg
            elif name in (CACHE, WIDE):
                if arg is not None and self._received_frame(arg):
                    if self._complete_personal(self.frame.get("quotes")):
                        extra["state"] = self._snapshot()
                if name == WIDE and self.review_after:
                    self.review_after = False
                    if timing.phase(timing.now()) in (timing.CLOSED, timing.PREVIOUS):
                        self._close(True)
                    else:
                        self._retry(WIDE)
            elif name == EXTRA:
                self.expansion.finish(
                    self.db, "partial" if arg["issues"] else "done", arg["issues"], arg.get("needed")
                )
                if self.expansion.changed() and self.expansion.state["day"] == market50.asof(
                    timing.now()
                ):
                    self._close(False, expansion=self.expansion.state)
            elif name == TRACK:
                version, result = arg
                if version != track50.revision(self.db):
                    raise ValueError("复盘刚刚更新，请重新统计")
                self.tracking[version, result["n"]] = result
                extra["past50"] = result
            elif name == CLOSE:
                extra["reviewNote50"] = self._received_close(arg)
            elif name == DETAIL:
                extra["profileChanged50"] = self.section_code
                extra["state"] = self._snapshot()
            elif name == BARS:
                if arg["stopped"]:
                    self.issues[BARS] = "连续三次未取得日线，已停止。保留已完成的日线，下次可继续"
                extra["reportNote50"] = (
                    f"日线新增 {self.added:,} 只，已齐全 {arg['ready']:,} 只，"
                    f"未通过或未写入 {arg['missing'] + arg['fetched'] - self.added:,} 只，"
                    f"自选与持仓缺可用收盘 {arg['absent']:,} 只"
                )
                if self.added:
                    self._close(False)
            elif name == DEEP:
                if arg["issues"]:
                    self.issues[DEEP] = "。".join(arg["issues"])
                labels = dict(value="行业估值", report="近期财报")
                extra["reportNote50"] = " · ".join(
                    f"{labels[k]}补齐 {self.saved[k]:,} / {n:,} 只" if n else f"{labels[k]}已齐全"
                    for k, n in arg["needed"].items()
                )
                if any(self.saved.values()):
                    self._close(False)
            elif name == VIEW:
                t = timing.now()
                wanted = set(self.visible()[0])
                if not viewport50.active(self.b, t) or not wanted:
                    return
                fresh = {q["code"]: q for q in arg if market50.current(q, t) and q["code"] in wanted}
                self.issues.pop(VIEW, None)
                if len(fresh) < len(wanted):
                    self.issues[VIEW] = (
                        f"本次未取得 {len(wanted) - len(fresh)} / {len(wanted)} 只的有效报价，请核对时间与来源"
                    )
                self.rate.received(t, bool(fresh))
                self._cache_prices(fresh)
                if not self.personal_page and self._complete_personal(fresh):
                    extra["state"] = self._snapshot()
                self._send(viewportChanged50=True, **extra)
                return
            self._send(workChanged50=name, **extra)
        except Exception as exc:
            self._cancel(name)
            self.issues[name] = (
                str(exc)[:150] if isinstance(exc, ValueError) else "任务未完成，请检查资料与磁盘空间"
            )
            try:
                if name == EXTRA:
                    self.expansion.finish(self.db, "failed", ["无法保存补充资料，请检查本机存储"])
                self._retry(name)
            except Exception:
                self.issues[name] = "无法保存自动复盘状态，请检查磁盘空间或手动更新"
            self.b.services.record_error(self.issues[name])
            self._send(workChanged50=name)
