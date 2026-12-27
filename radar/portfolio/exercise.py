"""One cancellable historical exercise. The web view never receives the selected future bars."""

from datetime import date, timedelta
from random import SystemRandom
from types import SimpleNamespace

from radar.base import database as sql41
from radar.base import price_rules, timing
from radar.base import sessions as trading
from radar.base.transactions import atomic
from radar.market import close_series as observations50
from radar.market import execution as execution16
from radar.market import feed_policy as sources17
from radar.market import inputs as research50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.market.bar_inputs import valid_bar
from radar.market.snapshots import check, stamp, stock
from radar.portfolio import basket as basket50
from radar.portfolio import blind_replay as replay23
from radar.portfolio.blind_replay import NoWindow

JOB = "practice50"
JOBS = {JOB}
OPERATIONS = {"loadPractice50", "startPractice50", "stopPractice50"}
LIMIT = 6
SPAN = 729


def interval(cfg, rng):
    """At most one historical page per provider. A fixed day includes its exact warm-up."""
    start = max(date.fromisoformat(cfg["first"]), date(1990, 1, 1))
    end = date.fromisoformat(cfg["end"])
    extra = (end - start).days - SPAN
    if extra > 0:
        if cfg["fixed"]:
            raise NoWindow("所选固定练习跨度过大，请核对交易日历")
        start += timedelta(days=rng.randint(0, extra) if cfg["ranged"] else extra)
        end = start + timedelta(days=SPAN)
    day = start if trading.is_session(start) else trading.next_session(start)
    for _ in range(replay23._WARMUP + cfg["days"] - 1):
        day = trading.next_session(day)
    if day > end:
        raise NoWindow("该区间的预热和交易日不足，请扩大起止范围或缩短训练天数")
    return start.isoformat(), end.isoformat()


def _stocks(db, cfg, names, t, token, post, rng, cached=None):
    groups = dict(db.execute("SELECT code,group_name FROM watch"))
    today = str(t.date())
    directory = cached if cached and cached["day"] == today else market50.stored(db, "directory")
    listed = directory.get("names", {})
    if not directory.get("complete") or not "1990-01-01" <= directory.get("day", "") <= today:
        listed = {}
    if cfg["codes"]:
        pool = list(cfg["codes"])
        scope = "指定组合"
    elif cfg["code"]:
        pool = [cfg["code"]]
        scope = "指定股票"
    elif cfg["watch"]:
        pool = list(groups)
        scope = "本地自选"
    else:
        if len(listed) < market50.MIN_LIST:
            directory = market50.discover({}, {}, token, lambda msg: post("progress", msg))
            listed = directory["names"]
            if directory["day"] != today or not directory["complete"] or len(listed) < market50.MIN_LIST:
                raise NoWindow("沪深清单不完整，请指定股票或稍后再试")
            post("directory", dict(day=today, complete=True, names=listed))
        pool = list(listed)
        scope = f"随机抽取自 {directory['day']} 沪深清单，包含幸存者偏差"
    check(token)
    rng.shuffle(pool)
    options = []
    for c in pool:
        if not stock(c) or groups.get(c) == "黑名单" or cfg["watch"] and c not in groups:
            continue
        name = names.get(c) or listed.get(c) or c
        if (
            not isinstance(name, str)
            or not name.isprintable()
            or len(name) > 32
            or price_rules.name_warning(name)
        ):
            continue
        options.append(dict(code=c, name=name))
        if len(options) >= LIMIT:
            break
    if len(options) < cfg["size"]:
        raise NoWindow("该范围没有可练习的沪深股票，请核对自选、代码或黑名单")
    return scope, options


def _verified_bar(c, bar):
    return (
        valid_bar(bar, c)
        and not bar.get("adjusted")
        and bar.get("finalized", True) is True
        and all(price_rules.price_fen(bar[k]) for k in ("open", "high", "low", "close"))
        and int(bar["volume"]) == bar["volume"]
    )


def select(rows, q, c, start, end, cfg, t, rng):
    """Reject mismatched packets. A non-tradable session breaks a usable price run."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= 640:
        return
    last, source = "", ""
    for row in rows:
        if not isinstance(row, dict):
            return
        day = row.get("date")
        if (
            row.get("code", c) != c
            or not isinstance(day, str)
            or not start <= day <= end
            or day <= last
            or row.get("source") not in sources17.NAMES
            or source
            and row["source"] != source
            or row.get("adjusted")
            or row.get("finalized", True) is not True
        ):
            return
        last, source = day, row["source"]
    if (
        q.get("code") != c
        or q.get("source") not in sources17.NAMES
        or q.get("adjusted")
        or q.get("priceConflict")
    ):
        q = {}
    completed = timing.finalize_series(rows, q, t)
    checked = (r if _verified_bar(c, r) else None for r in completed)
    return replay23._window(c, checked, cfg["days"], rng, grouped=cfg["size"] > 1)


def _agrees(db, c, bars):
    # Execution depends on the opening price and price limits, not only the frozen close.
    if not observations50.agrees(db, c, bars):
        return False
    chosen = {r["date"]: r for r in bars}
    for day, raw in db.execute(
        "SELECT date,data FROM bars WHERE code=? AND date BETWEEN ? AND ? AND finalized=1",
        (c, bars[0]["date"], bars[-1]["date"]),
    ):
        if day not in chosen:
            continue
        prior = research50.obj(raw)
        if (
            prior.get("adjusted")
            or prior.get("exRight")
            or prior.get("suspended")
            or any(price_rules.price_fen(prior.get(k)) != price_rules.price_fen(chosen[day][k]) for k in ("open", "high", "low"))
        ):
            return False
    return not any(
        tick[:10] in chosen and tick[11:16] >= "15:00"
        for (tick,) in db.execute(
            "SELECT stamp FROM conflicts42 WHERE code=? AND stamp>=? AND stamp<=?",
            (c, bars[0]["date"], bars[-1]["date"] + " 23:59:59"),
        )
    )


def _download(db, cfg, names, t, token, post, cached):
    rng = SystemRandom()
    start, end = interval(cfg, rng)
    scope, options = _stocks(db, cfg, names, t, token, post, rng, cached)
    size = cfg["size"]
    group = basket50.Common(size, replay23._WARMUP + cfg["days"], rng) if size > 1 else None
    errors = 0
    for i, candidate in enumerate(options):
        if i and token.wait(feeds.HISTORY_DELAY):
            raise InterruptedError()
        check(token)
        post("progress", f"正在核对历史日线 · 第 {i + 1} 只，最多 {len(options)} 只")
        c = candidate["code"]
        try:
            raw = feeds.fetch_history_range(c, start, end, cancel=token, include_source=True)
            check(token)
            q = {}
            if candidate["name"] == c or end == str(t.date()):
                try:
                    q = next(
                        (
                            q
                            for q in feeds.fetch_quotes([c])
                            if q.get("code") == c
                            and q.get("source") in sources17.NAMES
                            and not q.get("adjusted")
                        ),
                        {},
                    )
                except feeds.FeedError:
                    pass
                if q and (
                    price_rules.name_warning(q["name"]) or not q["name"].isprintable() or len(q["name"]) > 32
                ):
                    continue
                if q.get("name"):
                    candidate["name"] = q["name"]
            check(token)
            selected = select(raw, q, c, start, end, cfg, t, rng)
        except (feeds.FeedError, ValueError, TypeError, KeyError, OSError, OverflowError):
            check(token)
            errors += 1
            if errors >= 2:
                break
            continue
        if group:
            if not selected:
                continue
            frozen = group.add(dict(candidate, source=raw[0]["source"]), selected)
            if not frozen:
                continue
            assets = frozen["basket"]
            if not all(_agrees(db, a["code"], a["bars"]) for a in assets):
                raise NoWindow("组合中有历史行情与本地已确认日线冲突，请核对后重试")
            return dict(
                frozen,
                download=dict(
                    source="、".join(dict.fromkeys(a["source"] for a in assets)),
                    asof=stamp(timing.now()),
                    scope=scope,
                    verified=all(
                        trading.verified(date.fromisoformat(r["date"])) for r in assets[0]["bars"]
                    ),
                ),
            )
        if not selected or not _agrees(db, c, selected):
            continue
        return dict(
            candidate,
            bars=selected,
            costs=execution16.validate_costs(),
            download=dict(
                source=raw[0]["source"],
                asof=stamp(timing.now()),
                scope=scope,
                verified=all(trading.verified(date.fromisoformat(r["date"])) for r in selected),
            ),
        )
    if errors:
        raise NoWindow("历史行情获取或核对失败。请检查网络，调整日期或选用本地日线")
    if group:
        raise NoWindow(f"未能为 {size} 只股票找到同一段有效历史，请更换区间、缩短天数或减小组合")
    raise NoWindow("未找到够长的连续有效区间，可能有停牌、日线冲突或历史不足。请换区间或缩短天数")


def _local(db, names):
    return SimpleNamespace(
        mode="live", db=SimpleNamespace(connection=db), q={c: dict(name=n) for c, n in names.items()}
    )


def library(path, names, cutoff, before, token):
    """Read only the confirmed-bar index and cap each stock at the largest possible exercise."""
    check(token)
    with research50.read(path) as db:
        db.row_factory = sql41.Row
        db.set_progress_handler(lambda: int(token.is_set()), 3000)
        db.execute("BEGIN")
        home = replay23._home(_local(db, names), {"before": before}, cutoff)
        bounds = replay23._WARMUP + 120
        for row in home["stocks"]:
            check(token)
            row["count"] = db.execute(
                """SELECT count(*) FROM (SELECT 1 FROM bars WHERE code=? AND date<=? AND finalized=1
                   ORDER BY date DESC LIMIT ?)""",
                (row["code"], cutoff, bounds),
            ).fetchone()[0]
    return home


def prepare(path, cfg, names, t, network, token, post, *, cached=None):
    check(token)
    with research50.read(path) as db:
        db.row_factory = sql41.Row
        db.set_progress_handler(lambda: int(token.is_set()), 3000)
        if network:
            snap = _download(db, cfg, names, t, token, post, cached)
        else:
            snap = replay23.local(_local(db, names), cfg, token)
    check(token)
    return snap


def _commit(core, cfg, snap, t):
    assets = snap.get("basket", [snap])
    symbols = {a["code"] for a in assets}
    if (
        len(symbols) != cfg["size"]
        or len(assets) != cfg["size"]
        or cfg["codes"]
        and set(cfg["codes"]) != symbols
    ):
        raise ValueError("训练组合与所选范围不符，请重新准备")
    db = core.db.connection
    with atomic(db):
        days = [b["date"] for b in assets[0]["bars"]]
        for asset in assets:
            validate(asset, days, cfg, db, min(cfg["end"], replay23._cutoff(core, t)))
        return replay23.open_exercise(core, cfg, snap, stamp(t))["id"]


def validate(snap, days, cfg, db, cutoff):
    c = snap["code"]
    g = db.execute("SELECT group_name FROM watch WHERE code=?", (c,)).fetchone()
    if (
        g
        and g[0] == "黑名单"
        or cfg["watch"]
        and not g
        or not stock(c)
        or (cfg["code"] and cfg["code"] != c)
    ):
        raise ValueError("训练范围已改变，请重新开始")
    bars = snap["bars"]
    if (
        len(bars) != cfg["days"] + replay23._WARMUP
        or bars[-1]["date"] > cutoff
        or days != [b["date"] for b in bars]
        or bars[0]["date"] < cfg["first"]
        or not _agrees(db, c, bars)
    ):
        raise ValueError("这段行情与已确认资料不一致，请更换区间或核对数据")


class Desk:
    def __init__(self, bridge):
        self.b = bridge
        self.cached = None
        self.task = None

    def detach(self):
        self.task = None
        if token := self.b.jobs.pop(JOB, None):
            token.set()

    def _available(self):
        guard = getattr(getattr(self.b, "window", None), "guard", None)
        return (
            self.b.core.mode == "live"
            and getattr(self.b, "sensitive", False) is not True
            and getattr(guard, "locked", False) is not True
        )

    def request(self, op, x):
        if not self._available() or not isinstance(x, dict) or x.get("mode") != "live":
            raise ValueError("请先解锁并切换到联网库")
        key = x.get("task")
        if type(key) is not int or not 1 <= key < 2**53:
            raise ValueError("请重新打开训练")
        if op == "stopPractice50":
            if self.task and self.task[0] == key:
                self.detach()
                self.b.send(jobs=list(self.b.jobs))
            return dict(stopped=True)
        p = x.get("plan")
        network = x.get("network")
        loading = op == "loadPractice50"
        if not loading and (
            op != "startPractice50"
            or type(network) is not bool
            or not isinstance(p, dict)
            or p.keys() - replay23._FIELDS["replayStart"]
            or p.get("code")
            and p.get("watch")
        ):
            raise ValueError("请选择有效的练习范围、区间和数据来源")
        if self.task or JOB in self.b.jobs:
            raise ValueError("上一局还在准备，请先取消")
        t = timing.now()
        core = self.b.core
        cutoff = replay23._cutoff(core, t)
        cfg = None if loading else replay23.plan(core.db.connection, p, cutoff)
        before = x.get("before")
        path = core.home / "live.sqlite3"
        names = {code: q.get("name") for code, q in core.q.items()}
        cached = self.cached
        self.task = key, cfg

        def work(token, post):
            if loading:
                return library(path, names, cutoff, before, token)
            try:
                return prepare(path, cfg, names, t, network, token, post, cached=cached)
            except NoWindow as exc:
                return {"issue": str(exc)}

        try:
            self.b.hub.run(JOB, work)
        except Exception:
            self.detach()
            raise
        return dict(task=key)

    def receive(self, name, event, data, token):
        if name != JOB or token is not self.b.jobs.get(name) or self.task is None:
            return
        if token.is_set() or not self._available():
            self.detach()
            return
        key, cfg = self.task
        if event == "directory":
            self.cached = data
            return
        if event == "progress":
            self.b.send(practice50=dict(task=key, progress=data))
            return
        self.b.jobs.pop(JOB, None)
        self.task = None
        try:
            if event != "done":
                raise NoWindow("未能核对本局行情，请检查设置后重试")
            if "issue" in data:
                raise NoWindow(data["issue"])
            result = (
                dict(home=data)
                if cfg is None
                else dict(id=_commit(self.b.core, cfg, data, timing.now()))
            )
        except Exception as exc:
            result = dict(
                error=str(exc) if isinstance(exc, ValueError) else "训练记录未能保存，请检查本地资料库"
            )
        self.b.send(jobs=list(self.b.jobs), practice50=dict(task=key, **result))
