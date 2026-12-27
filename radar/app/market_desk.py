"""Market workspace lifecycle, visible data and automatic review scheduling."""

import time
from datetime import datetime, timedelta

from radar.app import workspace_jobs, workspace_requests, workspace_results
from radar.app.workspace_jobs import BULK, CACHE, CLOSE, DETAIL, EXTRA, POOL, TRACK, VIEW, WIDE
from radar.backtest import five_sessions as session47
from radar.backtest import intraday_flows as liveflow50
from radar.base import name_initials as initials50
from radar.base import sessions as trading
from radar.base import timing
from radar.market import data_center as center17
from radar.market import foreground_refresh as viewport50
from radar.market import industry_groups as sector50
from radar.market import inputs as research50
from radar.market import quotes as feeds
from radar.market import rankings as board50
from radar.market import snapshots as market50
from radar.market.snapshots import stock
from radar.portfolio import manual_entries as entries50
from radar.portfolio import valuation as personal50
from radar.research import close_downloads as expand50
from radar.research import close_review as daily50
from radar.research import close_schedule as closeplan50
from radar.research import company_profile as dossier50
from radar.research import intraday_timeline as timeline50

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
        self.clear_previews()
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
                self.start_review(False)
        elif self.db.execute(
            "SELECT 1 FROM market50 WHERE kind IN ('directory','snapshot') LIMIT 1"
        ).fetchone():
            path = self.path
            self.run_job(
                CACHE, "正在打开上次行情", lambda token, post: workspace_jobs.cached(path, token, post)
            )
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
            self.cancel(name)
        self.focussed = []
        self.full = ""
        self.personal_page = ""
        self.line = timeline50.Timeline(self)
        self.money = liveflow50.Panel(self)

    def clear_previews(self):
        self.preview_phase = None
        self.pending_prices = {}
        self.names_only = False

    def cancel(self, name):
        if name == DETAIL:
            self.reader.automatic = False
        if name == WIDE:
            self.clear_previews()
        token = self.b.jobs.pop(name, None)
        if token:
            token.set()
        self.progress.pop(name, None)

    def run_job(self, name, title, work):
        if name in board50.RIVALS:
            self.board.cancel()
        if name in self.b.jobs:
            raise ValueError("该任务已在运行")
        self.issues.pop(name, None)
        self.progress[name] = title
        self.b.hub.run(name, work)

    def set_plan(self, p):
        if self.plan != p:
            self.plan = p
            center17.write(self.db, closeplan50.KEY, p)

    def retry(self, name):
        if name in (WIDE, CLOSE) and self.plan.get("status") == "running":
            self.set_plan(closeplan50.failed(self.plan, timing.now()))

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

    def complete_personal(self, received):
        """Transfer a first verified snapshot only. Never use a catalogue or preview as a mark."""
        now = timing.now()
        quotes = []
        if not received:
            return False
        for code in self._pending_codes():
            if code not in received:
                continue
            q = self.quote(code)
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

    def send(self, **extra):
        if "state" not in extra and (
            extra.get("workChanged50") in (CACHE, WIDE)
            or extra.get("viewportChanged50")
            or extra.get("profileChanged50")
        ):
            extra["personal50"] = self.personal()
        self.b.send(jobs=list(self.b.jobs), workBadge50=self.badge(), **extra)

    def snapshot(self):
        return self.b.snapshot() if hasattr(self.b, "snapshot") else self.b.core.state()

    def refresh_market(self, *, review=False, names_only=False):
        if self.simulated:
            raise ValueError("示例库仅显示合成数据")
        if set(self.b.jobs) & BULK:
            raise ValueError("请先等待全市场更新或停止当前任务")
        if CACHE in self.b.jobs and not self.frame:
            raise ValueError("正在打开上次行情，请稍后重试")
        if names_only and review:
            raise ValueError("仅更新名录时无法同时复盘")
        self.cancel(CACHE)
        previous = self.directory or market50.stored(self.db, "directory")
        prior = self.frame.get("quotes", {})
        local = workspace_jobs.names(self.b.core)
        self.review_after = review
        self.clear_previews()
        self.names_only = names_only
        self.run_job(
            WIDE,
            "正在获取沪深清单",
            lambda token, post: workspace_jobs.load(
                previous, local, prior, token, post, names_only=names_only
            ),
        )

    def offer(self, directory, frame):
        """Reuse the same public snapshot as the cloud session. Never send private state back."""
        if not self.attached or self.simulated or WIDE in self.b.jobs or CACHE in self.b.jobs:
            return
        if self.frame.get("observed", "") < frame["observed"]:
            self.run_job(
                CACHE,
                "正在整理全市场快照",
                lambda token, post: workspace_jobs.prepare(directory, frame, token),
            )

    def start_review(self, online, *, expansion=None):
        if set(self.b.jobs) & BULK:
            raise ValueError("正在更新收盘或补充资料，请等待完成或停止后重试")
        simulate = self.simulated
        cfg = {k: self.b.core.config[k] for k in ("growth", "tech")}
        path = self.path
        frame = self.frame
        self.run_job(
            CLOSE,
            "正在整理收盘资料",
            lambda token, post: workspace_jobs.calculate(
                path, frame, cfg, simulate, online, token, post, expansion=expansion
            ),
        )

    def _expire_previews(self, t):
        if not self.pending_prices:
            return
        codes, full = self.visible()
        if self.preview_phase != market50.phase_key(t):
            self.clear_previews()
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

    def price_poll(self, t, *, entering=False):
        if not self.attached or self.simulated:
            return
        self.money.poll(t)
        if not viewport50.foreground(self.b):
            self.cancel(VIEW)
            return
        if not entering:
            self._expire_previews(t)
            self.line.poll(t)
        codes, full = self.visible()
        if not codes or not viewport50.active(self.b, t):
            self.cancel(VIEW)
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
            self.send(workChanged50=POOL)

    def poll(self, t):
        self._expire_pool(t)
        self.read_visible(t)
        self.price_poll(t)
        self.board.poll(t, workspace_jobs.prepare)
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
                    self.start_review(False)
                    self.send()
                    return
            if self.redo and t >= self.redo:
                self.redo = t + timedelta(minutes=5)
                n = self._local_prices(day, t)
                if n > self.local_count and n > self.card.get("n", 0):
                    self.local_count = n
                    self.start_review(False)
                    self.send()
                    return
            if self.cfg["network"] and closeplan50.should(self.plan, day, t):
                self.set_plan(closeplan50.begin(self.plan, day, t))
                self.refresh_market(review=True)
                self.send()
            elif expand50.eligible(self.cfg, self.plan, self.expansion.state, day, t):
                cfg = {k: self.b.core.config[k] for k in ("growth", "tech")}
                path = self.path
                self.expansion.start(self.db, day, t)
                try:
                    self.run_job(
                        EXTRA,
                        "盘后补资料 · 核对已保存的收盘",
                        lambda token, post: expand50.run(path, cfg, day, token, post),
                    )
                except Exception:
                    self.expansion.finish(self.db, "failed", ["补资料任务未能启动"])
                    raise
                self.send()
        except Exception:
            self.issues[CLOSE] = "自动复盘未执行，请检查本地存储或手动刷新"
            try:
                self.retry(WIDE)
            except Exception:
                self.b.services.record_error(self.issues[CLOSE])
            self.send()

    def _local_prices(self, day, t):
        return sum(stock(c) and daily50._close(q, day, t, False) for c, q in self.b.core.q.items())

    def quote(self, c):
        frame = self.frame.get("quotes", {}).get(c, {})
        local = self.b.core.q.get(c, {})
        recent = self.prices.get(c, {})
        direct = self.section_quote if self.section_quote.get("code") == c else {}
        q = workspace_jobs.latest_price(workspace_jobs.latest_price(frame, local), recent)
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

    def with_activity(self, row, t):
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


    def visible(self):
        if time.monotonic() - self.viewport > 75 or self.simulated:
            return [], ""
        if self.personal_page:
            if not self.rate.seconds:
                return [], ""
            return viewport50.personal_codes(self.b.core, self.personal_page, self.focussed), ""
        return self.focussed, self.full

    def readable(self):
        return (
            self.attached
            and not self.simulated
            and self.reader.enabled
            and self.reader.target
            and self.visible()[1] == self.reader.target[0]
            and viewport50.foreground(self.b)
        )

    def stop_reading(self):
        if self.reader.automatic:
            self.cancel(DETAIL)
            self.sections = {k: v for k, v in self.sections.items() if v != "请求中"}
            self.queued_bars = []
            self.send(workChanged50=DETAIL)

    def read_visible(self, t):
        if not (self.reader.pending or self.reader.automatic):
            return
        if not self.readable():
            self.stop_reading()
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
            self.update_profile(c, t, tuple(parts), automatic=True)
            self.send(workChanged50=DETAIL)

    def update_profile(self, c, t, parts, *, automatic=False):
        self.cancel(DETAIL)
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
            self.cancel(VIEW)
            self.rate.started(t)
        self.reader.started(c, automatic)
        self.sections.update({k: "请求中" for k in parts})
        title = "正在更新当前栏目" if automatic else "连接公开数据源"
        self.run_job(
            DETAIL,
            f"{c} · {title}",
            lambda token, post: dossier50.download(c, t, token, post, parts=parts, incremental=True),
        )

    def finance_batch(self, arg):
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
        self.send(profileChanged50=c, section50="finance")

    def section(self, arg):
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
        self.send(profileChanged50=c, section50=k)

    def cache_prices(self, fresh):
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
            self.prices[c] = workspace_jobs.latest_price(current, q)
        while len(self.prices) > 240:
            self.prices.pop(next(iter(self.prices)))

    def request(self, op, x):
        return workspace_requests.request(self, op, x)

    def receive(self, name, event, arg, token):
        return workspace_results.receive(self, name, event, arg, token)
