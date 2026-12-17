"""Local state. Only the GUI thread owns the primary Store connection."""

import csv
import json
import math
from copy import copy
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import archive, demo, factors15, initials50, journal15, multi15, strategy, trading, watch18
from .lifecycle import Lifecycle
from .store import Store, advances
from .symbols import STOCK
from .timing import CST as CST
from .timing import DEMO, PREVIOUS, STALE, UNDATED, confirmed, fresh, phase, quality
from .timing import now as now

INDICES = ("sh000001", "sz399001", "sz399006", "sh000300")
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


# A small, local classification for the startup universe. No price data here.
SECTORS = {
    code: sector
    for sector, items in {
        "食品饮料": "600519 000858",
        "银行": "600036 000001",
        "医药生物": "600276 603259",
        "非银金融": "601318 600030",
        "通信设备": "300308 000063",
        "电子元件": "002463 002475",
        "汽车整车": "002594",
        "有色金属": "601899 600547",
        "电力设备": "300750 600580",
        "公用事业": "600900",
    }.items()
    for code in items.split()
}


def numeric(value, high=1e9):
    x = float(value)
    if not math.isfinite(x) or x <= 0 or x > high:
        raise ValueError("数值超出范围")
    return x


def read_csv(path):
    """Parse completely before mutating the DB. Non-adjusted daily bars, volume in shares."""
    rows = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for i, r in enumerate(csv.DictReader(f), 2):
            try:
                code = r["code"].strip()
                day = datetime.strptime(r["date"], "%Y-%m-%d")
                name = r["name"].strip()
                if not trading.is_session(day.date()):
                    raise ValueError("非交易日")
                if not (
                    STOCK.fullmatch(code) and 1 <= len(name) <= 32 and day.replace(hour=15) <= now()
                ):
                    raise ValueError()
                bar = {k: numeric(r[k], 1e14) for k in ("open", "high", "low", "close", "volume")}
                if not (
                    bar["low"]
                    <= min(bar["open"], bar["close"])
                    <= max(bar["open"], bar["close"])
                    <= bar["high"]
                ):
                    raise ValueError()
                bar.update(
                    date=day.strftime("%Y-%m-%d"),
                    amount=float(numeric(r["amount"], 1e16)) if r.get("amount") else 0,
                )
                row = rows.setdefault(code, (name, (r.get("sector") or "")[:32], {}))
                if name != row[0] or bar["date"] in row[2]:
                    raise ValueError()
                row[2][bar["date"]] = bar
                if i > 100001:
                    raise ValueError("单次最多 10 万行")
            except (ValueError, KeyError, AttributeError, TypeError) as exc:
                raise ValueError(f"CSV 第 {i} 行有误，请检查表头、日期、代码、价格和重复记录") from exc
    if not rows or any(len(r[2]) < 2 for r in rows.values()):
        raise ValueError("每只股票至少需要 2 个不同日期的日线数据")
    return rows


def tick_bar(q):
    return dict(
        date=q["time"][:10],
        close=q["price"],
        **{k: q.get(k, 0) for k in ("open", "high", "low", "volume", "amount")},
    )


def _labels(quotes, clock, mode):
    # Many CSV closes and live batches share one timestamp. Only the stamp and a positive
    # volume affect quality. Never reuse a label across clock samples.
    lookup = {}
    labels = {}
    for code, q in quotes.items():
        when = q.get("time")
        if not isinstance(when, str):
            labels[code] = quality(q, clock, mode)
            continue
        k = (when, (q.get("volume") or 0) > 0)
        if k not in lookup:
            lookup[k] = quality(q, clock, mode)
        labels[code] = lookup[k]
    return labels


def candidates(signals, config):
    result = []
    for style in ("短线", "波段"):
        ranked = [
            s
            for s in signals
            if s["style"] == style
            and s["score"] >= config["minScore"]
            and s["status"] in ("条件满足", "等待确认")
        ]
        result += sorted(ranked, key=lambda s: (-s["score"], s["code"]))[:5]
    return sorted(result, key=lambda s: -s["score"])


class Core:
    def __init__(self, home):
        from . import sql41

        self.home = Path(home)
        if sql41.protected(self.home) and not sql41.active():
            raise ValueError("资料已加密，请先解锁")
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        from . import calendar17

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

    def _load_library(self, mode):
        self.mode = mode
        path = self.home / f"{mode}.sqlite3"
        self.history = {}
        self.q = {}
        self.db = Store(str(path), demo=mode == "demo", initialize=self._initialize)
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
            self.q = {x["code"]: x for x in self.db.quotes()}
        if mode == "demo":
            self.intra = {c: demo.intraday(c) for c in self.q}
        self.config = {**DEFAULTS, "growth": mode == "demo", **self.db.settings()}
        self.weights15 = multi15.validated(self.config.pop("weights15", None))
        self.bars_available = set(self.history)
        # A quote does not imply there are enough candles for screening.
        if not self.bars_available:
            self.bars_available = self.db.history_codes()

    def _initialize(self, store, connection, fresh):
        # Lifecycle outlives initialization. Keep the original connection for
        # its later writes. Its constructor only creates its two tables.
        self.lifecycle = Lifecycle(connection)
        db = store.connection
        archive.setup(db)
        factors15.setup(db)
        journal15.setup(db)
        from . import (
            account37,
            adjust17,
            alerts26,
            archive25,
            assets25,
            assistant29,
            audit50,
            calendar38,
            center17,
            cockpit35,
            collector41,
            contest56,
            daily50,
            diary20,
            drill59,
            events29,
            experiment55,
            facts41,
            finance28,
            focus34,
            formula26,
            forward36,
            funds28,
            history30,
            joint30,
            lab16,
            lab39,
            language29,
            learning57,
            log54,
            market50,
            model29,
            paper16,
            plan19,
            point52,
            pool32,
            quant47,
            refresh30,
            replay23,
            replay32,
            review20,
            rights33,
            rules21,
            service18,
            strategy54,
            study22,
            tester26,
            validation20,
        )

        lab16.setup(db)
        paper16.setup(db)
        center17.setup(db)
        adjust17.setup(db)
        service18.setup(db)
        plan19.setup(db)
        review20.setup(db)
        diary20.setup(db)
        validation20.setup(db)
        rules21.setup(db)
        study22.setup(db)
        replay23.setup(db)
        for module in (
            assistant29,
            audit50,
            contest56,
            daily50,
            drill59,
            events29,
            experiment55,
            finance28,
            funds28,
            language29,
            learning57,
            log54,
            market50,
            model29,
            archive25,
            assets25,
            formula26,
            alerts26,
            tester26,
            refresh30,
            joint30,
            history30,
            point52,
            strategy54,
            pool32,
            replay32,
            rights33,
            collector41,
            facts41,
            lab39,
            calendar38,
            account37,
            forward36,
            quant47,
            cockpit35,
            focus34,
        ):
            module.setup(db)
        if fresh:
            # Lack of a saved preference in an upgraded library still means "all".
            cockpit35.start_layout(db)
        if self.mode == "demo" and not db.execute("SELECT 1 FROM quotes LIMIT 1").fetchone():
            self._seed(store)

    def _seed(self, store):
        qs = demo.quotes()
        store.save_quotes(qs)
        self.q = {q["code"]: q for q in qs}
        for code in self.q:
            bars = demo.history(code)
            self.history[code] = bars
            store.save_bars(code, bars)
            if code in INDICES:
                continue
            for n in (24, 12, 6, 3):
                b = bars[-n - 1]
                old = {
                    **self.q[code],
                    **b,
                    "price": b["close"],
                    "prev": bars[-n - 2]["close"],
                    "time": b["date"] + " 15:00:00",
                }
                for s in strategy.analyze(old, bars[:-n]):
                    if s["score"] >= 75 and s["status"] == "条件满足":
                        store.record(old, s)
        for i, code in enumerate(
            ("600519", "600036", "002463", "601899", "600276", "002475", "600580", "300308")
        ):
            if code in self.q:
                store.watch(code, POOLS[i % 4])
                if i < 3:
                    store.position(
                        code,
                        round(self.q[code]["price"] * (0.941, 1.027, 0.897)[i], 2),
                        (100, 1200, 500)[i],
                    )
        # Generate demo events from actual points in the illustrative paths.
        for code, idx in zip(
            ("601899", "600519", "600580", "002594", "002463"), (72, 131, 166, 214, 237)
        ):
            if code not in self.q:
                continue
            q = self.q[code]
            p = demo.intraday(code)[idx]
            kind = "above" if p["price"] >= q["prev"] else "below"
            if code in ("600580", "601899"):
                store.rule(code, "gain", 3 if code == "600580" else 2, 240)
            else:
                store.rule(code, kind, p["price"], 240)
            store.evaluate(
                [{**q, "time": q["time"][:11] + p["time"][:5] + ":00", "price": p["price"]}]
            )

    def save_bars(self, code, bars, *, source=None):
        if bars:
            self.db.save_bars(code, bars, source=source)
            self.revision15 += 1
            self.history.pop(code, None)
            self.cache.pop(code, None)
            self.bars_available.add(code)

    def bars(self, code):
        if code in self.history:
            return self.history[code]
        return self.db.bars(code)

    def accept(self, quotes, *, evaluate=True):
        selected = []
        candidates = []
        alerts = []
        t = now()
        for q in quotes:
            code = q["code"]
            if q.get("time") and q["time"] > t.isoformat(" ", timespec="seconds"):
                continue
            seen = self.q.get(code, {})
            if seen.get("time") and q["time"] < seen["time"]:
                continue
            if not q.get("sector"):
                q["sector"] = seen.get("sector") or SECTORS.get(code, "")
            if not q.get("initials"):
                if q["name"] == seen.get("name") and seen.get("initials"):
                    q["initials"] = seen["initials"]
                else:
                    q["initials"] = initials50.letters(q["name"])
            candidates.append(q)
        for q in self.db.save_quotes(candidates) if candidates else []:
            code = q["code"]
            if not advances(q, self.q.get(code)):
                continue
            self.q[code] = q
            self.cache.pop(code, None)
            selected.append(q)
            if evaluate and code in self._subscribed and not confirmed(q, t):
                alerts.extend(self.observe(code))
        if selected:
            self.revision15 += 1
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
        """Publish one dated, immutable first-pass list only with confirmed coverage."""
        if (
            summary.get("status") != "complete"
            or not summary.get("listed")
            or len(codes) != summary["scored"]
        ):
            return False
        day = summary["date"]
        if any(c not in self.q or self.q[c]["time"][:10] != day or not self.analyze(c) for c in codes):
            return False
        config = {**self.config, **summary.get("config", {})}
        signals = [s for c in sorted(codes) for s in self.analyze(c)]
        ranked = candidates(signals, config)
        report = dict(
            date=day,
            total=summary["total"],
            scored=len(codes),
            minScore=config["minScore"],
            picks=[
                dict(s, price=self.q[s["code"]]["price"], name=self.q[s["code"]]["name"]) for s in ranked
            ],
        )
        con = self.db.connection
        from . import forward36

        try:
            archive.freeze(
                con,
                report,
                dict(summary, config=config),
                signals,
                self.q,
                universe=universe,
                blocked=blocked,
                on_publish=lambda: forward36.freeze(
                    con,
                    day,
                    "sweep",
                    report["picks"],
                    {k: self.q[k] for k in codes},
                    dict(
                        minScore=config["minScore"],
                        growth=config["growth"],
                        tech=config["tech"],
                        version=archive.STRATEGY_VERSION,
                        blocked=sorted(blocked or []),
                    ),
                    self.mode,
                    now(),
                ),
            )
        except ValueError:
            # A date or scope mismatch must never create a partial report.
            return False
        if day == str(now().date()) and self.mode == "live":
            # Re-running a day cannot silently append a different ranking to the first report.
            first = json.loads(
                con.execute("SELECT result FROM reports WHERE day=?", (day,)).fetchone()[0]
            )
            for item in first["picks"]:
                signal = dict(item)
                price = signal.pop("price")
                name = signal.pop("name")
                original = self.q.get(item["code"])
                if original and original["time"][:10] == day:
                    self.db.record(dict(original, price=price, name=name), signal)
        return True

    def last_report(self):
        row = self.db.connection.execute(
            "SELECT result FROM reports ORDER BY day DESC LIMIT 1"
        ).fetchone()
        return json.loads(row[0]) if row else None

    def import_daily(self, path):
        if self.mode != "live":
            raise ValueError("请先切换至本地实盘库")
        rows = read_csv(path)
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
        from .sectors import classify

        q = self.q[code]
        market = self.market_info if self.market_info.get("day") == q["time"][:10] else None
        industry, themes = classify(code, q["name"], q.get("sector", ""), market)
        bars = list(self.bars(code))
        if q["time"] and q.get("volume", 0) > 0 and q.get("low", 0) > 0:
            bar = tick_bar(q)
            if bars and bars[-1]["date"] == bar["date"]:
                bars[-1] = bar
            elif bars and bars[-1]["date"] < bar["date"]:
                bars.append(bar)
        return dict(
            quote=dict(q, quality=quality(q, now(), self.mode)),
            industry=industry,
            themes=themes,
            bars=bars,
            intraday=self.intra.get(code, []),
            signals=self.analyze(code),
        )

    def _classic(self, codes, *, reuse):
        """Only reuse projections derived from the exact cached analysis and its close date."""
        threshold = self.config["minScore"]
        if reuse and self._ranking:
            previous, score, result = self._ranking
            if (
                score == threshold
                and previous == codes
                and all(
                    self.cache.get(c) is self._ratings[c][0]
                    and self.q[c]["time"][:10] == self._ratings[c][1]
                    for c in codes
                )
            ):
                return result
        entries = {}
        latest = ""
        visible = []
        for c in codes:
            group = self.analyze(c)
            day = self.q[c]["time"][:10]
            if group and day > latest:
                latest = day
            old = self._ratings.get(c) if reuse else None
            brief = (
                old[2]
                if old and old[0] is group
                else [
                    {k: s[k] for k in ("code", "score", "style", "strategy", "status", "risk")}
                    for s in group
                ]
            )
            entries[c] = (group, day, brief)
            visible.extend(brief)
        picks = candidates(
            [s for group, day, _ in entries.values() if day == latest for s in group], self.config
        )
        result = visible, latest, picks
        if reuse:
            self._ranking = (codes, threshold, result)
            self._ratings = entries
        return result

    def state(self, record=False, *, prepare=None):
        from . import cockpit35

        cfg = self.config
        data = self.db.snapshot()
        t = now()
        evidence = self.lifecycle.evidence([a["id"] for a in data["alerts"]])
        for a in data["alerts"]:
            if a["id"] in evidence:
                a["evidence"] = evidence[a["id"]]
        data["subscriptions"] = self.lifecycle.subscriptions()
        data["multiWatch"] = watch18.listing(self)
        data["strategyNames"] = multi15.STRATEGIES
        labels = _labels(self.q, t, self.mode)
        eligible = {c for c, label in labels.items() if label not in (STALE, UNDATED)}
        if phase(t) == PREVIOUS and self.mode == "live":
            newest = max((self.q[c]["time"][:10] for c in eligible), default="")
            for c in list(eligible):
                if self.q[c]["time"][:10] != newest:
                    eligible.discard(c)
                    labels[c] = STALE
        excluded = {w["code"] for w in data["watch"] if w["group"] == "黑名单"}
        ranked = []
        for c in sorted(self.bars_available):
            if (
                c not in eligible
                or c in excluded
                or c in INDICES
                or (c.startswith("30") and not cfg["growth"])
                or (c.startswith("68") and not cfg["tech"])
            ):
                continue
            ranked.append(c)
        progress = prepare(ranked, record) if prepare else None
        if progress:
            signals, latest, picks = [], "", []
        else:
            signals, latest, picks = self._classic(
                ranked, reuse=bool(prepare and not record and len(ranked) >= 500)
            )
        if record and not progress and not self.scan_busy:
            if self.mode == "live" and t.hour >= 15 and latest == str(t.date()):
                from . import forward36

                with self.db.connection:
                    forward36.freeze(
                        self.db.connection,
                        latest,
                        "daily",
                        picks,
                        {k: self.q[k] for k in eligible},
                        dict(
                            minScore=cfg["minScore"],
                            growth=cfg["growth"],
                            tech=cfg["tech"],
                            blocked=sorted(excluded),
                            version=archive.STRATEGY_VERSION,
                        ),
                        self.mode,
                        t,
                    )
            for s in picks:
                q = self.q[s["code"]]
                if (
                    q["source"] != "本地 CSV"
                    and (self.mode == "demo" or confirmed(q, t))
                    and "15:00:00" <= q["time"][11:]
                    and (
                        self.mode == "demo"
                        or (q["time"][:10] == now().strftime("%Y-%m-%d") and now().hour >= 15)
                    )
                ):
                    self.db.record(q, s)
            data["records"] = self.db.snapshot()["records"]
        # Do not load additional histories on the GUI thread for a miniature chart.
        # Only the first watch rows need samples, and only from the in-memory cache.
        mini = {}
        for w in data["watch"]:
            if w["group"] == "黑名单":
                continue
            c = w["code"]
            ticks = self.intra.get(c, ())
            series = ticks if ticks else self.history.get(c, ())
            mini[c] = dict(
                period="分时采样" if ticks else "日线采样",
                line=[v["price" if ticks else "close"] for v in series[-30:]],
            )
            if len(mini) == 7:
                break
        index = []
        for c in INDICES:
            if c in self.q:
                prices = [b["price"] for b in self.intra.get(c, [])]
                index.append(
                    dict(
                        **self.q[c],
                        line=prices or [b["close"] for b in self.bars(c)[-30:]],
                        period="分时" if prices else "日线",
                    )
                )
        return dict(
            **data,
            scoreStatus=progress,
            config=cfg,
            preferences35=cockpit35.preferences(self.db.connection),
            watchLines51=mini,
            mode=self.mode,
            quotes=[dict(q, quality=labels[c]) for c, q in self.q.items()],
            phase=DEMO if self.mode == "demo" else phase(t),
            stale=sum(labels[c] in (STALE, UNDATED) for c in self.q if c not in INDICES),
            report=self.last_report(),
            indices=index,
            picks=picks,
            signals=signals,
            status=self.status,
            latest=latest,
            path=str(self.home),
            time=now().isoformat(" ", timespec="seconds"),
        )

    def mutate(self, op, x, *, prepare=None):
        db = self.db
        code = x.get("code")
        # Explicitly bind an unpriced personal entry to its selected code. It never creates
        # a quote and grants no authority to use this shortcut for a rule or other operation.
        personal = op in ("watch", "position")
        manual = "manualCode50" in x
        if manual and not (
            personal
            and self.mode == "live"
            and isinstance(code, str)
            and STOCK.fullmatch(code)
            and x["manualCode50"] == code
        ):
            raise ValueError("请在联网库重新核对要记录的沪深股票代码")
        if personal and not isinstance(code, str):
            raise ValueError("请输入沪深股票代码")
        if op in ("watch", "position", "rule", "detail", "study", "subscribe") and code not in self.q:
            # A delisting or missing quote must not make an existing personal record impossible to remove.
            removing = (op == "watch" and x.get("group") == "") or (
                op == "position" and x.get("qty") in (0, "0")
            )
            table = "watch" if op == "watch" else "positions"
            if removing:
                if not db.connection.execute(f"SELECT 1 FROM {table} WHERE code=?", (code,)).fetchone():
                    raise ValueError("请先选择或加载股票")
            elif not manual:
                raise ValueError("请先选择或加载股票")
        if op in ("watch", "position", "rule", "subscribe") and code in INDICES:
            raise ValueError("请选择个股")
        if op == "watch":
            if x["group"] not in (*POOLS, ""):
                raise ValueError("无效分组")
            self.revision15 += 1
            db.watch(code, x["group"], str(x.get("note", ""))[:300])
            if x["group"] == "黑名单":
                with db.connection:
                    db.connection.execute(
                        "UPDATE alert_rules26 SET matched=NULL,last='',note='' WHERE code=?", (code,)
                    )
        elif op == "position":
            if manual and (
                type(x.get("qty")) not in (float, int, str)
                or type(x.get("cost")) not in (float, int, str)
            ):
                raise ValueError("请填写每股成本和持股数")
            qty = float(x["qty"])
            if not qty.is_integer() or not 0 <= qty <= 1e9 or manual and not qty:
                raise ValueError("持股数必须是非负整数")
            from . import cockpit35

            clock = now()
            db.position(
                code,
                numeric(x["cost"]),
                int(qty),
                stamp=cockpit35.day_of(self, clock) + " " + str(clock.time())[:8],
            )
        elif op == "rule":
            q = self.q[code]
            seed = (
                q["price"]
                if self.mode == "demo" or (fresh(q, now()) and q.get("volume", 0) > 0)
                else None
            )
            db.rule(
                code,
                x["kind"],
                numeric(x["value"]),
                int(numeric(x["cooldown"], 1440)),
                rule_id=x.get("id"),
                create_only=x.get("createOnly") is True,
                initial_price=seed,
                initial_time=q.get("time"),
            )
            if self.mode == "demo":
                db.evaluate([self.q[code]])
        elif op in ("subscribe", "toggleStrategy", "removeStrategy"):
            if op == "subscribe":
                self.lifecycle.subscribe(code, x["style"], close_only=bool(x.get("closeOnly")))
            elif op == "toggleStrategy":
                self.lifecycle.toggle(int(x["id"]), bool(x["enabled"]))
            else:
                self.lifecycle.remove(int(x["id"]))
            self._subscribed = {r["code"] for r in self.lifecycle.subscriptions() if r["enabled"]}
            if op == "subscribe":
                self.observe(code)
        elif op == "toggle":
            db.toggle(int(x["id"]), bool(x["enabled"]))
        elif op == "delete":
            db.delete_rule(int(x["id"]))
        elif op == "read":
            db.read_all()
        elif op == "settings":
            cfg = {k: type(v)(x.get(k, self.config[k])) for k, v in DEFAULTS.items()}
            if cfg["interval"] not in (15, 30, 60, 120) or not 50 <= cfg["minScore"] <= 100:
                raise ValueError("设置超出范围")
            self.revision15 += 1
            db.configure(cfg)
            self.config = cfg
        elif op == "detail":
            return self.detail(code)
        elif op == "study":
            bars = self.bars(code)
            return strategy.study(self.q[code], bars, x["style"], int(x["minScore"]))
        else:
            raise ValueError("未知操作")
        return self.state(prepare=prepare)
