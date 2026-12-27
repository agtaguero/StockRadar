"""Opt-in independent daily accumulation with durable per-day, per-symbol checkpoints."""

import os
import secrets
import time
from datetime import timedelta
from threading import Event

from . import (
    archive25,
    calendar17,
    center17,
    coverage43,
    host45,
    metric18,
    pool32,
    quality30,
    refresh30,
    schedule31,
    sentinel34,
    timing,
    trading,
)
from . import channels34 as ch
from . import sql41 as sqlite3
from .preferences import DEFAULTS
from .quote_cache import QuoteCache
from .store import Store, advances

OPERATIONS = {"collector41", "saveCollector41", "pauseCollector41", "retryCollector41"}
JOBS = set()
CONFIG = ".collector41.json"
LOCK = ".collector41.lock"
HEART = ".collector41.status"
DEFAULT = dict(enabled=False, time="16:45", scope="all", ledger=False, minutes=False, retry=True)
KINDS = dict(
    quote="收盘报价", bars="日线", stock="资金流向", value="估值", report="财报", minutes="分钟线"
)
LIMIT = 600


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS collect41(
        target TEXT,code TEXT,kind TEXT,seq INTEGER NOT NULL, tries INTEGER NOT NULL DEFAULT 0,
        state TEXT NOT NULL DEFAULT 'pending', stamp TEXT NOT NULL DEFAULT '',
        due TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (target,code,kind)) WITHOUT ROWID""")
    db.execute("CREATE INDEX IF NOT EXISTS collect41_next ON collect41(target,state,due,seq)")


def running(home):
    return sentinel34.running(home, LOCK)


def validate(x):
    settings = schedule31._validate(
        dict(
            enabled=x.get("enabled"), scope=x.get("scope"), time=x.get("time"), autoRetry=x.get("retry")
        )
    )
    if type(x.get("ledger", False)) is not bool:
        raise ValueError("请选择是否纳入交割单持仓")
    if type(x.get("minutes")) is not bool:
        raise ValueError("请选择是否纳入分钟线")
    return dict(
        enabled=settings["enabled"],
        scope=settings["scope"],
        time=settings["time"],
        minutes=x["minutes"],
        ledger=x.get("ledger", False),
        retry=x["retry"],
    )


def configured(home):
    return ch.read(home / CONFIG).get("enabled") is True


def current(home):
    if not sqlite3.parent_alive():
        return {}
    cfg = ch.read(home / CONFIG)
    try:
        if (
            not cfg.get("suspended")
            and cfg.get("enabled") is True
            and (home / "mode").read_text().strip() == "live"
        ):
            validate(cfg)
            return cfg
    except (ValueError, OSError, TypeError):
        pass
    return {}


def target(cfg, t):
    if not trading.worker_allowed(t.date()):
        return ""
    if cfg.get("manual") == center17.latest(t) and cfg.get("requested") == str(t.date()):
        return cfg["manual"]
    if trading.is_session(t.date()) and t.strftime("%H:%M") >= cfg["time"]:
        return str(t.date())
    return ""


class Context(QuoteCache):
    """Do not run the GUI initializers or reset interrupted GUI jobs on a second connection."""

    mode = "live"

    def __init__(self, home):
        self.home = home
        if not (home / "live.sqlite3").is_file():
            raise ValueError("缺少联网数据库")
        self.db = Store(str(home / "live.sqlite3"))
        self.config = {**DEFAULTS, **self.db.settings()}
        self.q = {q["code"]: q for q in self.db.quotes()}
        self.history, self.cache, self.bars_available = {}, {}, set()
        self.revision15 = 0
        setup(self.db.connection)

    def accept(self, quotes, *, evaluate=False):
        if evaluate:
            raise ValueError("后台采集不执行提醒")
        self.merge_quotes(quotes, timing.now())
        return []


def pool(c, cfg):
    db = c.db.connection
    normal = quality30.pool(c, cfg["scope"])
    ledger = coverage43.selected(db, cfg)
    return sorted((set(normal) | set(ledger)) - coverage43.blocked(db)) if ledger else normal


def member(db, cfg, code):
    return refresh30._member(db, cfg["scope"], code) or coverage43.includes(db, cfg, code)


def prepare(c, cfg, day, t):
    db = c.db.connection
    if schedule31.settings(db)["enabled"]:
        raise ValueError("收盘自动更新已启用")
    codes = pool(c, cfg)
    if len(codes) > LIMIT:
        raise ValueError("核查范围超过上限")
    c.config.update(c.db.settings())
    if str(t.date()) == day and t.hour >= 15:
        pool32.capture(c, t)
    kinds = list(KINDS) if cfg["minutes"] else list(refresh30._ORDER)
    with db:
        db.executemany(
            "INSERT OR IGNORE INTO collect41(target,code,kind,seq) VALUES(?,?,?,?)",
            ((day, code, kind, i) for code in codes for i, kind in enumerate(kinds)),
        )
    return set(codes), set(kinds)


def next_item(db, day, cfg, scope, t):
    codes, kinds = scope
    stamp = sentinel34.stamp(t)
    q = """SELECT code,kind,tries FROM collect41 WHERE target=? AND (state='pending' OR
        (? AND state IN ('missing','failed') AND tries<3 AND due<>'' AND due<=?))
        ORDER BY tries,seq,code"""
    for code, kind, tries in db.execute(q, (day, cfg["retry"], stamp)):
        if code in codes and kind in kinds and member(db, cfg, code):
            return code, kind, tries
    return None


def read(code, kind, day):
    if kind == "minutes":
        return archive25.fetch_minutes(code)
    return refresh30._fetch(code, kind, day, Event())


def save(c, code, kind, rows, day):
    if kind == "minutes":
        valid = [
            p
            for p in rows
            if p.get("code") == code and p.get("rows") and all(r["time"][:10] <= day for r in p["rows"])
        ]
        count = archive25.record_minutes(c, valid)
        stamps = [
            stamp
            for (stamp,) in c.db.connection.execute(
                "SELECT stamp FROM minute25 WHERE code=? AND day=?", (code, day)
            )
            if stamp[:10] == day
        ]
        missing, auction = metric18.coverage(stamps)
        note = f"归档 {count} 条，目标日 {len(stamps)} 分钟"
        if auction:
            note += "，收盘集合竞价合并记录"
        if missing:
            return "missing", note + f"，仍缺 {len(missing)} 分钟"
        return "ok", note
    state, last, source, note = refresh30._save(c, code, kind, rows, day)
    return state, " · ".join(filter(None, (last, source, note)))


def work(c, cfg, day, item, *, reader=read, writer=save, clock=timing.now, calendar=None):
    code, kind, tries = item
    db = c.db.connection

    def same():
        return (
            (calendar is None or calendar.current())
            and current(c.home) == cfg
            and target(cfg, clock()) == day
            and member(db, cfg, code)
            and not schedule31.settings(db)["enabled"]
        )

    if not same():
        return False
    try:
        rows = reader(code, kind, day)
        if not same():
            return False
        state, note = writer(c, code, kind, rows, day)
    except sqlite3.Error:
        raise
    except Exception:
        if not same():
            return False
        state, note = "failed", "来源不可用或返回格式异常，保留原缓存"
    stamp = clock()
    retry = cfg["retry"] and state in ("missing", "failed") and tries < 2
    due = sentinel34.stamp(stamp + timedelta(minutes=(15, 45)[tries])) if retry else ""
    with db:
        db.execute(
            """UPDATE collect41 SET state=?,tries=tries+1,stamp=?,due=?,note=?
            WHERE target=? AND code=? AND kind=?""",
            (state, sentinel34.stamp(stamp), due, note[:220], day, code, kind),
        )
    return True


def serve(home):
    os.umask(0o077)
    if not current(home):
        return 0
    with (home / LOCK).open("a+b") as lock:
        try:
            host45.exclusive(lock)
        except BlockingIOError:
            return 2
        if not current(home):
            return 0
        calendar = calendar17.Watcher(home)
        c = Context(home)
        book = dict(status="已启动", beat="", target="", version=0)
        serial = scope = None
        last_refresh = last_beat = 0
        try:
            while cfg := current(home):
                t = timing.now()
                before = book["status"]
                delay = 5
                try:
                    if calendar.refresh():
                        serial = scope = None
                    day = target(cfg, t)
                    book["target"] = day
                    if not day:
                        book["status"] = (
                            "等待交易日收盘" if trading.worker_allowed(t.date()) else "请核验交易日历"
                        )
                    else:
                        if serial != (day, cfg) or time.monotonic() - last_refresh >= 45:
                            scope = prepare(c, cfg, day, t)
                            serial = (day, cfg)
                            last_refresh = time.monotonic()
                        item = next_item(c.db.connection, day, cfg, scope, t)
                        if item:
                            book.update(status="积累中 · " + KINDS[item[1]], beat=sentinel34.stamp(t))
                            ch.write(home / HEART, book)
                            if work(c, cfg, day, item, calendar=calendar):
                                book["version"] += 1
                            delay = 1
                        else:
                            book["status"] = "已检查，等待新任务" if scope[0] else "等待添加证券"
                except (OSError, sqlite3.Error, KeyError, ValueError, TypeError):
                    book["status"] = "等待重试，请检查范围、自动更新和本地存储"
                    serial = None
                if book["status"] != before or delay == 1 or time.monotonic() - last_beat >= 15:
                    book["beat"] = sentinel34.stamp(timing.now())
                    ch.write(home / HEART, book)
                    last_beat = time.monotonic()
                for _ in range(delay * 2):
                    time.sleep(0.5)
                    if current(home) != cfg:
                        break
        finally:
            c.db.close()
            ch.write(home / HEART, dict(book, status="已停止", beat=sentinel34.stamp(timing.now())))
    return 0


def snapshot(c, x):
    t = timing.now()
    db = c.db.connection
    live = c.mode == "live"
    cfg = {**DEFAULT, **(ch.read(c.home / CONFIG, strict=True) if live else {})}
    dates = [
        r[0] for r in db.execute("SELECT DISTINCT target FROM collect41 ORDER BY target DESC LIMIT 90")
    ]
    last = center17.latest(t)
    day = x.get("day") or (dates[0] if dates else last)
    if day not in dates + [last]:
        raise ValueError("请选择已有积累日期")
    if last not in dates:
        dates.insert(0, last)
    items = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM collect41 WHERE target=? ORDER BY CASE state WHEN 'failed' THEN 0 WHEN 'missing' THEN 1 WHEN 'pending' THEN 2 ELSE 3 END,seq,code",
            (day,),
        )
    ]
    active = running(c.home) if live else False
    book = ch.read(c.home / HEART) if live else {}
    enabled = cfg["enabled"]
    status = (
        book.get("status", "启动中")
        if enabled and active
        else ("等待启动" if enabled else ("正在暂停" if active else "已暂停"))
    )
    return dict(
        demo=not live,
        cfg={k: cfg.get(k) for k in DEFAULT},
        latest=last,
        day=day,
        dates=dates,
        status=status,
        verified=trading.verified(t.date()),
        workerAllowed=trading.worker_allowed(t.date()),
        manualNotice=trading.describe(t.date())["notice"] if live and trading.manual(t.date()) else "",
        other=schedule31.settings(db)["enabled"],
        running=active,
        beat=book.get("beat", ""),
        kinds=KINDS,
        items=items,
        protected=sqlite3.active(),
        count=len(pool(c, cfg)),
        limit=LIMIT,
    )


class Desk:
    def __init__(self, b):
        self.b = b
        self.active = False
        self.last = None
        self.proc = None
        self.next = 0

    def attach(self):
        c = self.b.core
        if c.mode != "live":
            return
        cfg = ch.read(c.home / CONFIG)
        if cfg.get("enabled") is True:
            cfg["suspended"] = False
            ch.write(c.home / CONFIG, cfg)
            self.active = True
            self.ensure()

    def detach(self, switch=False):
        if self.active and switch:
            path = self.b.core.home / CONFIG
            ch.write(path, dict(ch.read(path), suspended=True))
        self.active = False

    def ensure(self):
        if not self.active or time.monotonic() < self.next:
            return
        self.next = time.monotonic() + 20
        if self.proc and self.proc.poll() is None:
            return
        home = self.b.core.home
        if current(home):
            self.proc = sentinel34.start(home, lock=LOCK, command_name="--archive")

    def poll(self, t):
        if not self.active:
            return
        self.ensure()
        c = self.b.core
        book = ch.read(c.home / HEART)
        key = (book.get("target"), book.get("version"), book.get("status"))
        if self.last == key:
            return
        self.last = key
        if key[1] and book.get("beat"):
            # Reconcile the GUI cache without re-evaluating alerts or writing stale quotes.
            for row in c.db.quotes():
                code = row["code"]
                if advances(row, c.q.get(code)):
                    c.q[code] = row
            c.history.clear()
            c.cache.clear()
            c.bars_available = c.db.history_codes()
            c.revision15 += 1
        self.b.send(collectorTick41=True)

    def request(self, op, x):
        c = self.b.core
        if op == "collector41":
            return snapshot(c, x)
        if c.mode != "live":
            raise ValueError("请先切换至联网行情")
        path = c.home / CONFIG
        cfg = ch.read(path)
        db = c.db.connection
        if op == "pauseCollector41":
            ch.write(path, DEFAULT | {k: cfg[k] for k in DEFAULT if k in cfg and k != "enabled"})
            self.active = False
        elif op == "saveCollector41":
            prefs = validate(x)
            if prefs["enabled"]:
                if x.get("consent") is not True:
                    raise ValueError("请确认允许独立进程联网并在退出后继续")
                if schedule31.settings(db)["enabled"]:
                    raise ValueError("请先关闭「自动更新」中的收盘后更新，避免重复请求")
                if len(pool(c, prefs)) > LIMIT:
                    raise ValueError("请选择较小的自选或持仓范围")
            ch.write(path, dict(prefs, serial=secrets.token_hex(8)))
            self.active = prefs["enabled"]
        elif op == "retryCollector41":
            if not current(c.home):
                raise ValueError("请先启用后台积累")
            t = timing.now()
            day = center17.latest(t)
            if not trading.worker_allowed(t.date()):
                raise ValueError("请先核验今年的交易日历")
            ch.write(path, dict(cfg, manual=day, requested=str(t.date()), serial=secrets.token_hex(8)))
            with db:
                db.execute(
                    "UPDATE collect41 SET state='pending',tries=0,due='' WHERE target=? AND state IN ('failed','missing')",
                    (day,),
                )
            self.active = True
        else:
            raise ValueError("未知积累操作")
        self.next = 0
        self.ensure()
        return snapshot(c, {})
