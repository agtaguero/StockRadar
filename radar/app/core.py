"""Local state. Only the GUI thread owns the primary Store connection."""

from copy import copy
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from radar.app import close_screen, dashboard, library_actions, library_setup
from radar.base import database as sql41
from radar.base import sessions as trading
from radar.base.preferences import DEFAULTS
from radar.base.symbols import INDICES
from radar.base.timing import confirmed, fresh, now
from radar.market import calendar_updates as calendar17
from radar.market import daily_csv, demo
from radar.market.quote_cache import QuoteCache
from radar.market.store import Store
from radar.strategy import classic as strategy
from radar.strategy import classic_archive as archive
from radar.strategy import multi_strategy as multi15
from radar.strategy.signal_lifecycle import Lifecycle


class Core(QuoteCache):
    def __init__(self, home):

        self.home = Path(home)
        if sql41.protected(self.home) and not sql41.active():
            raise ValueError("资料已加密，请先解锁")
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)

        calendar17.load(self.home)
        self.pref = self.home / "mode"
        self.db = None
        self.switch(self.pref.read_text().strip() if self.pref.exists() else "demo")

    def switch(self, mode):
        if mode not in ("demo", "live"):
            raise ValueError("模式错误")
        # A locked or damaged target must never leave the previous page backed by
        # a closed connection or a partly loaded set of quotes and preferences.
        target = copy(self)
        target.db = None
        try:
            target._load_library(mode)
            if not self.pref.exists() or self.pref.read_text().strip() != mode:
                with NamedTemporaryFile(
                    dir=self.home, prefix=".mode-", mode="w", delete=False
                ) as handle:
                    temp = Path(handle.name)
                    try:
                        handle.write(mode)
                        handle.flush()
                        handle.close()
                        temp.replace(self.pref)
                    finally:
                        temp.unlink(missing_ok=True)
        except BaseException:
            if target.db is not None:
                target.db.close()
            raise
        if self.db:
            self.db.close()
        self.__dict__.update(vars(target))
        self._pool32_checked = None

    def prepare_restore(self, folder, mode):
        """Try the complete desktop open on a verified private copy only."""
        target = copy(self)
        target.home = folder
        target.pref = folder / "mode"
        target.db = None
        try:
            target._load_library(mode, restoring=True)
        finally:
            if target.db is not None:
                target.db.close()

    def _load_library(self, mode, *, restoring=False):
        self.mode = mode
        path = self.home / f"{mode}.sqlite3"
        self.history = {}
        self.q = {}
        self.db = Store(str(path), demo=mode == "demo", initialize=self._initialize, restoring=restoring)

    def _read_library(self, store):
        # Invalid saved preferences or subscriptions must also abort an upgrade.
        mode = self.mode
        self.revision15 = 0
        self.market_info = {}
        self.pending_alerts = []
        self.scan_busy = False

        self._subscribed = {r["code"] for r in self.lifecycle.subscriptions() if r["enabled"]}
        self.intra = {}
        self.status = ""
        self.cache = {}
        self._ratings = {}
        self._ranking = None
        if not self.q:
            self.q = {x["code"]: x for x in store.quotes()}
        if mode == "demo":
            self.intra = {c: demo.intraday(c) for c in self.q}
        self.config = {**DEFAULTS, "growth": mode == "demo", **store.settings()}
        self.weights15 = multi15.validated(self.config.pop("weights15", None))
        self.bars_available = set(self.history)
        # A quote does not imply there are enough candles for screening.
        if not self.bars_available:
            self.bars_available = store.history_codes()

    def _initialize(self, store, connection, fresh):
        # Lifecycle outlives initialization. Keep the original connection for
        # its later writes. Its constructor only creates its two tables.
        self.lifecycle = Lifecycle(connection)
        db = store.connection

        library_setup.setup(db, fresh=fresh)
        if self.mode == "demo" and not db.execute("SELECT 1 FROM quotes LIMIT 1").fetchone():
            library_setup.seed(self, store)
        self._read_library(store)

    def accept(self, quotes, *, evaluate=True):
        alerts = []
        t = now()

        def observe(q):
            code = q["code"]
            if code in self._subscribed and not confirmed(q, t):
                alerts.extend(self.observe(code))

        selected = self.merge_quotes(quotes, t, observe=observe if evaluate else None)
        if evaluate:
            alerts.extend(self.db.evaluate([q for q in selected if fresh(q, t)]))
        return alerts

    def observe(self, code):
        if code not in self._subscribed or code not in self.q:
            return []
        q = self.q[code]
        t = now()
        if not q.get("time") or q.get("source") == "本地 CSV" or q.get("volume", 0) <= 0:
            return []
        final = confirmed(q, t)
        if self.mode == "demo":
            final = True
        if not final and not fresh(q, t):
            return []
        signals = self.analyze(code)
        if final and self.mode != "demo":
            rows = self.db.bars(code, limit=1)
            if not rows or rows[-1]["date"] != q["time"][:10] or not rows[-1].get("finalized", True):
                return []
        return self.lifecycle.observe(q, signals, final=final)

    def commit_batch(self, batch):
        """The scan worker waits for durable storage before moving its checkpoint."""
        self.accept([q for q, _ in batch], evaluate=False)
        outcomes = {}
        for q, bars in batch:
            c = q["code"]
            if not self.q.get(c, {}).get("time", "").startswith(q["time"][:10]):
                continue
            if bars:
                self.save_bars(c, bars)
            outcomes[c] = bool(self.analyze(c))
            self.pending_alerts.extend(self.observe(c))
        return outcomes

    def publish(self, summary, codes, *, universe=None, blocked=None):
        return close_screen.publish(self, summary, codes, universe=universe, blocked=blocked, clock=now)

    def last_report(self):
        return archive.last_report(self.db.connection)

    def import_daily(self, path):
        if self.mode != "live":
            raise ValueError("请先切换至本地实盘库")
        rows = daily_csv.read_csv(path, clock=now)
        quotes = []
        for c, (name, sector, data) in rows.items():
            bars = sorted(data.values(), key=lambda b: b["date"])
            self.save_bars(c, bars, source="本地 CSV")
            b = bars[-1]
            quotes.append(
                dict(
                    code=c,
                    name=name,
                    sector=sector,
                    price=b["close"],
                    prev=bars[-2]["close"],
                    time=b["date"] + " 15:00:00",
                    source="本地 CSV",
                    **{k: b[k] for k in ("open", "high", "low", "volume", "amount")},
                )
            )
        self.accept(quotes, evaluate=False)
        return f"已导入 {len(rows)} 只股票的日线"

    def analyze(self, code):
        if code not in self.cache:
            q = self.q[code]
            data = self.db.bars(code, limit=60)
            if (
                not q.get("time")
                or not data
                or any(not b.get("finalized", True) and b["date"] != q["time"][:10] for b in data)
                or code in INDICES
                or data[-1]["date"]
                < trading.previous_session(datetime.fromisoformat(q["time"]).date()).isoformat()
            ):
                # A missing or unusable window is also a result, until the quote or bars change.
                self.cache[code] = []
                return self.cache[code]
            self.cache[code] = [dict(s, code=code) for s in strategy.analyze(q, data)]
        return self.cache[code]

    def detail(self, code):
        return dashboard.detail(self, code, now)

    def state(self, record=False, *, prepare=None):
        return dashboard.state(self, record, prepare=prepare, clock=now)

    def mutate(self, op, x, *, prepare=None):
        return library_actions.apply(self, op, x, prepare=prepare, clock=now)

    def configure(self, values):
        cfg = {k: type(v)(values.get(k, self.config[k])) for k, v in DEFAULTS.items()}
        if cfg["interval"] not in (15, 30, 60, 120) or not 50 <= cfg["minScore"] <= 100:
            raise ValueError("设置超出范围")
        self.revision15 += 1
        self.db.configure(cfg)
        self.config = cfg
