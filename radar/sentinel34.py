"""Standalone, explicitly enabled monitor. The Qt main loop is never needed for a price rule."""

import fcntl
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import calendar17, feeds, sources17, store, timing, trading
from . import channels34 as ch
from . import sql41 as sqlite3

CONFIG = ".focus34.json"
HEART = ".heartbeat34.json"
LOCK = ".focus34.lock"
DEFAULT = dict(
    enabled=False,
    background=False,
    interval=5,
    codes=[],
    watch=True,
    positions=True,
    authorizedFirst=False,
)
NAMES = (*sources17.NAMES, "授权接口")
LIMIT = 30


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS focuslog34(
           id INTEGER PRIMARY KEY, time TEXT, kind TEXT, message TEXT, sent TEXT DEFAULT '')""")
        db.execute("CREATE TABLE IF NOT EXISTS pushed34(id INTEGER PRIMARY KEY, time TEXT)")


def resolve(db, config):
    codes = list(config.get("codes", []))
    if config.get("positions"):
        codes.extend(r[0] for r in db.execute("SELECT code FROM positions ORDER BY rowid"))
    if config.get("watch"):
        codes.extend(
            r[0] for r in db.execute("SELECT code FROM watch WHERE group_name='重点关注' ORDER BY rowid")
        )
    return list(dict.fromkeys(codes))


def stamp(t):
    return t.isoformat(" ", timespec="seconds")


def seconds(t, then):
    try:
        return round((t - datetime.fromisoformat(then)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return None


def interval(t, setting, failures):
    """Do not strain the free endpoints at auctions, during lunch or on non-trading days."""
    if not trading.is_session(t.date()):
        return 0
    hm = (t.hour, t.minute)
    if (9, 30) <= hm < (11, 30) or (13, 0) <= hm < (15, 0):
        base = setting
    elif hm in ((11, 30), (15, 0), (15, 1), (15, 2)):
        base = 30
    else:
        return 0
    return min(150, base * (2 ** min(failures, 6)))


def age_ok(q, t):
    age = seconds(t, q.get("time"))
    return age is not None and 0 <= age <= 45 and q.get("volume", 0) > 0 and timing.fresh(q, t)


def read_provider(i, codes, private):
    if i == 3:
        return ch.licensed(private["quote"], codes)
    return {q["code"]: q for q in feeds._page([feeds._symbol(c) for c in codes], i).values()}


def rank(book, config, private, t):
    metrics = book.get("metrics", {})

    def key(i):
        row = metrics.get(str(i), {})
        # An unsampled free source gets one opportunity when the first degrades.
        return (-row.get("score", 78), i)

    options = sorted([0, 1], key=key)
    if config.get("east"):
        options.append(2)
    if "quote" in private:
        options.insert(0 if config.get("authorizedFirst") else len(options), 3)
    return [i for i in options if metrics.get(str(i), {}).get("retry", "") <= stamp(t)]


def capture(book, codes, cfg, private, clock=timing.now, reader=read_provider):
    """Only replace missing/stale coverage. Keep the last valid per-code sample for display."""
    t = clock()
    metrics = book.setdefault("metrics", {})
    live = timing.phase(t) == timing.LIVE
    found = {}
    attempted = False
    for i in rank(book, cfg, private, t):
        missing = [c for c in codes if c not in found]
        if not missing:
            break
        attempted = True
        row = metrics.setdefault(str(i), dict(name=NAMES[i], failed=0, attempts=0))
        before = time.monotonic()
        try:
            rows = reader(i, missing, private)
            t = clock()
            valid = [
                q
                for c in missing
                if (q := rows.get(c))
                and q["code"] == c
                and (age_ok(q, t) if live else feeds._usable(q, t))
            ]
            err = "报价缺失或超时"
        except (feeds.FeedError, ValueError, KeyError, TypeError, OSError, OverflowError):
            valid = []
            err = "网络、限流或接口异常"
        latency = round((time.monotonic() - before) * 1000)
        score = round(100 * len(valid) / len(missing) * (0.8 + 0.2 * 1000 / (1000 + latency)))
        row.update(
            latency=latency,
            time=stamp(t),
            error="" if valid else err,
            attempts=row["attempts"] + 1,
            coverage=len(valid),
            expected=len(missing),
            score=round(0.55 * row["score"] + 0.45 * score) if "score" in row else score,
            failed=0 if valid else row["failed"] + 1,
        )
        row["retry"] = (
            stamp(t + timedelta(seconds=min(180, 5 * 2 ** min(6, row["failed"])))) if not valid else ""
        )
        found.update((q["code"], q) for q in valid)
    if not attempted:
        # A provider cooldown is not a fresh failed request.
        return [], ""
    rows = book.setdefault("quotes", {})
    for c, q in found.items():
        if q["time"] >= rows.get(c, {}).get("time", ""):
            rows[c] = q
    book["quotes"] = {c: rows[c] for c in codes if c in rows}
    book["checked"] = stamp(t)
    book["available"] = len(found)
    book["failures"] = 0 if found else book.get("failures", 0) + 1
    event = ""
    if book["failures"] >= 2 and not book.get("outage"):
        book["outage"] = True
        event = "重点行情连续两轮未取得有效报价，请检查连接或停牌状态"
    elif found and book.get("outage"):
        book["outage"] = False
        event = "重点行情已恢复，当前有效 " + str(len(found)) + " 只"
    return list(found.values()), event


def log(db, t, kind, message):
    with db:
        cursor = db.execute(
            "INSERT INTO focuslog34(time,kind,message) VALUES(?,?,?)", (stamp(t), kind, message)
        )
        db.execute("DELETE FROM focuslog34 WHERE id <= ?", (cursor.lastrowid - 500,))
        return cursor.lastrowid


def process(db, book, rows, event, private, clock):
    """Share alert identifiers and cooldowns with the desktop. Reserve delivery before network I/O."""
    fresh = [q for q in rows if age_ok(q, clock)]
    if rows:
        from pypinyin import Style, lazy_pinyin

        from .core import SECTORS

        for q in rows:
            cached = db.execute("SELECT data FROM quotes WHERE code=?", (q["code"],)).fetchone()
            last = json.loads(cached[0]) if cached else {}
            q["sector"] = last.get("sector") or SECTORS.get(q["code"], "")
            q["initials"] = (last.get("initials") if last.get("name") == q["name"] else None) or "".join(
                lazy_pinyin(q["name"], style=Style.FIRST_LETTER)
            )
        with db:
            db.executemany(
                """INSERT INTO quotes(code,time,data) VALUES(?,?,?)
                ON CONFLICT(code) DO UPDATE SET time=excluded.time,data=excluded.data
                WHERE quotes.time IS NULL OR quotes.time<excluded.time""",
                [(r["code"], r["time"], store._dump(r)) for r in rows],
            )
    alarms = store.evaluate_rules(db, fresh)
    messages = []
    if event:
        messages.append((log(db, clock, "连接", event), event))
    for a in alarms:
        log(db, clock, "价格", a["message"])
    phone = private.get("phone")
    if not phone:
        return
    threshold = stamp(clock - timedelta(seconds=120))
    with db:
        db.execute("DELETE FROM pushed34 WHERE time<?", (stamp(clock - timedelta(days=3)),))
        matched = db.execute(
            """SELECT id,time,code,message FROM alerts WHERE id>? AND time BETWEEN ? AND ?
                     AND id NOT IN (SELECT id FROM pushed34) ORDER BY id""",
            (phone["after"], threshold, stamp(clock)),
        ).fetchall()
        for a in matched:
            if a["code"] not in book.get("codes", []):
                continue
            if db.execute("INSERT OR IGNORE INTO pushed34 VALUES(?,?)", (a["id"], a["time"])).rowcount:
                messages.append((None, a["message"]))
    if messages:
        try:
            ch.send(phone, "\n".join(m[1] for m in messages))
            result = "已提交"
        except ValueError:
            result = "未送达，请检查渠道"
        book["delivery"] = stamp(clock) + " · " + result
        log(db, clock, "推送", str(len(messages)) + " 条 · " + result)


def running(home, lock=LOCK):
    path = home / lock
    if not path.exists():
        return False
    try:
        with path.open("rb") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except FileNotFoundError:
        return False


def attached(cfg):
    try:
        return cfg.get("attached", 0) > 0 and Path(f"/proc/{int(cfg['attached'])}").exists()
    except (ValueError, TypeError):
        return False


def allowed(cfg):
    return (
        sqlite3.parent_alive()
        and cfg.get("enabled") is True
        and not cfg.get("suspended")
        and (cfg.get("background") is True or attached(cfg))
    )


def start(home, *, lock=LOCK, command_name="--monitor"):
    if running(home, lock):
        return None
    command = (
        [sys.executable]
        if getattr(sys, "frozen", False)
        else [sys.executable, "-B", str(Path(__file__).resolve().parents[1] / "main.py")]
    )
    child = subprocess.Popen(
        command + [command_name],
        env=dict(os.environ, STOCKRADAR_HOME=str(home), PYINSTALLER_RESET_ENVIRONMENT="1"),
        stdin=subprocess.PIPE if sqlite3.active() else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
    if sqlite3.active():
        with child.stdin as pipe:
            pipe.write(sqlite3.key())
    return child


def tick(home, db, book, cfg, clock=timing.now):
    t = clock()
    codes = resolve(db, cfg)[:LIMIT]
    if book.get("codes") != codes:
        book.update(codes=codes, quotes={}, available=0, failures=0, outage=False, checked="", next="")
    delay = interval(t, cfg["interval"], book.get("failures", 0))
    if not codes or not delay:
        book.update(status="等待添加重点股票" if not codes else "非交易时段待机", next="")
        return
    if book.get("next", "") > stamp(t) and (seconds(t, book["next"]) or 0) >= -150:
        return
    book.update(status="正在获取重点行情", beat=stamp(t))
    ch.write(home / HEART, book)
    private = ch.read(home / ch.PRIVATE, strict=True)
    rows, event = capture(book, codes, cfg, private, clock)
    # A pause, a channel revocation or a scope change during the request wins.
    if not allowed(cfg) or ch.read(home / CONFIG) != cfg or ch.read(home / ch.PRIVATE) != private:
        return
    t = clock()
    process(db, book, rows, event, private, t)
    delay = interval(t, cfg["interval"], book.get("failures", 0))
    book.update(
        status="连接中断" if book.get("outage") else "监测中" if rows else "等待重试",
        next=stamp(t + timedelta(seconds=delay)),
    )


def serve(home):
    os.umask(0o077)
    if not home.is_dir() or not allowed(ch.read(home / CONFIG)):
        return 0
    with (home / LOCK).open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 2
        calendar17.load(home)
        db = sqlite3.connect(
            (home / "live.sqlite3").resolve().as_uri() + "?mode=rw", uri=True, timeout=2
        )
        db.row_factory = sqlite3.Row
        setup(db)
        book = ch.read(home / HEART)
        book.update(pid=os.getpid(), next="", status="已启动", error="")
        last = 0
        try:
            while allowed(cfg := ch.read(home / CONFIG)):
                before = book.get("status")
                try:
                    tick(home, db, book, cfg)
                    book["error"] = ""
                except (sqlite3.Error, ValueError, OSError, KeyError, TypeError):
                    book.update(
                        error="本机配置或资料暂不可用，稍后重试",
                        status="等待重试",
                        next=stamp(timing.now() + timedelta(seconds=15)),
                    )
                if (
                    time.monotonic() - last >= 10
                    or before != book["status"]
                    or book.get("checked") != book.get("published")
                ):
                    book.update(beat=stamp(timing.now()), published=book.get("checked"))
                    ch.write(home / HEART, book)
                    last = time.monotonic()
                time.sleep(0.75)
        finally:
            db.close()
            book.update(status="已停止", pid=0, beat=stamp(timing.now()))
            ch.write(home / HEART, book)
        return 0
