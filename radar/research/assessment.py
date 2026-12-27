"""Background controller and atomic, library-local storage for recommendation checks."""

import json
import secrets
import time
import zlib

from radar.base import database as sql41
from radar.base import timing
from radar.market import execution as execution16
from radar.research import price_tape as tape64
from radar.research import selection as recommend50
from radar.research import study_inputs as history64
from radar.research import study_results as evidence64

JOB = "audit64"
OPERATIONS = {JOB, "startAudit64", "stopAudit64", "auditPage64"}
PAGE = 12
_LIMIT = 1024 * 1024
_TABLE = """CREATE TABLE IF NOT EXISTS audit64 (
    mode TEXT NOT NULL, horizon INTEGER NOT NULL, page INTEGER NOT NULL,
    run TEXT NOT NULL, body BLOB NOT NULL, PRIMARY KEY(mode,horizon,page)
) WITHOUT ROWID"""


def _encode(value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    if len(raw) > _LIMIT:
        raise ValueError("逐日检验记录过大，请缩短日期范围")
    return zlib.compress(raw, 3)


def _decode(body):
    unpack = zlib.decompressobj()
    try:
        data = unpack.decompress(body, _LIMIT + 1)
        if not unpack.eof or unpack.unused_data or len(data) > _LIMIT:
            raise ValueError
        return json.loads(data)
    except (TypeError, zlib.error, ValueError, RecursionError):
        raise ValueError("上次检验记录不完整，请重新检验") from None


def _work(path, mode, cfg, options, costs, key, token, post):
    last = -1.0

    def progress(text):
        nonlocal last
        tape64.check(token)
        now = time.monotonic()
        if now - last >= 0.25:
            post("progress", text)
            last = now

    try:
        book = history64.load(path, mode, cfg, options, token, progress)
        try:
            summary = evidence64.evaluate(book, costs, token, progress)
        finally:
            book.release()
        # Prepare every page off the GUI thread before opening the transaction.
        packed = []
        for duration, rows in summary.pop("details").items():
            for index in range(0, len(rows), PAGE):
                tape64.check(token)
                packed.append((int(duration), index // PAGE, _encode(rows[index : index + PAGE])))
        summary.update(created=timing.now().isoformat(" ", timespec="seconds"), id=key, options=options)
        packed.append((0, 0, _encode(summary)))
        tape64.check(token)
        return packed
    except InterruptedError:
        if not token.is_set():
            raise
        return None


def _reports(db, damaged=None):
    reports = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit64'").fetchone():
        for category, key, raw in db.execute(
            "SELECT mode,run,body FROM audit64 WHERE horizon=0 AND page=0"
        ):
            try:
                summary = _decode(raw)
                if summary["id"] != key or not isinstance(summary["groups"], dict):
                    raise ValueError
                if summary["version"] == recommend50.VERSION and category in ("replay", "published"):
                    reports[category] = summary
            except (KeyError, TypeError, ValueError):
                if damaged is not None:
                    damaged.append(category)
    return reports


def _page(db, x):
    mode, h, page = x.get("mode"), x.get("h"), x.get("page", 0)
    if mode not in ("published", "replay") or type(h) is not int or type(page) is not int or page < 0:
        raise ValueError("请核对检验来源、期限和页码")
    report = _reports(db).get(mode)
    if not report or report["id"] != x.get("id"):
        raise ValueError("成绩单已更新，请重新打开")
    group = next((r for periods in report["groups"].values() for r in periods if r["h"] == h), None)
    if not group or page >= max(1, (group["signals"] + PAGE - 1) // PAGE):
        raise ValueError("请核对检验期限和页码")
    n = group["signals"]
    row = db.execute(
        "SELECT body FROM audit64 WHERE mode=? AND horizon=? AND page=? AND run=?",
        (mode, h, page, report["id"]),
    ).fetchone()
    if not row and n:
        raise ValueError("检验明细不完整，请重新检验")
    return dict(page=page, pages=(n + PAGE - 1) // PAGE, rows=_decode(row[0]) if row else [])


class Desk:
    def __init__(self, bridge):
        self.b = bridge
        self.owner = None
        self.key = self.progress = self.note = self.category = ""

    def status(self):
        b = self.b
        damaged = []
        reports = _reports(b.core.db.connection, damaged)
        return dict(
            reports=reports,
            notice="部分成绩单不完整，请重新检验" if damaged else "",
            running=JOB in b.jobs,
            id=self.key,
            progress=self.progress,
            note=self.note,
            mode=self.category,
            defaults=execution16.DEFAULT_COSTS,
            limits=evidence64.limits(),
            demo=b.core.mode == "demo",
        )

    def stop(self):
        if token := self.b.jobs.get(JOB):
            token.set()
            self.progress = "正在停止，保留上次完整结果"

    def request(self, op, x):
        b = self.b
        if op == JOB:
            return self.status()
        if op == "auditPage64":
            return _page(b.core.db.connection, x)
        if op == "stopAudit64":
            if JOB not in b.jobs or x.get("id") != self.key:
                raise ValueError("本次检验已结束，请重新查看")
            self.stop()
            return self.status()
        if op != "startAudit64" or x.get("confirm") is not True:
            raise ValueError("请先确认本机检验范围")
        if JOB in b.jobs:
            raise ValueError("已有检验在运行，可以先停止")
        c = b.core
        cfg = {k: c.config[k] for k in ("growth", "tech")}
        mode = c.mode
        path = c.home / f"{mode}.sqlite3"
        opts = history64.options(x)
        costs = execution16.validate_costs(x.get("costs"))
        actual = opts["basis"] == "published"
        if actual and mode == "demo":
            raise ValueError("示例库没有真实名单")
        self.owner = c.db
        self.category = "published" if actual else "replay"
        key = self.key = secrets.token_hex(12)
        self.note = ""
        self.progress = "准备读取本机资料"
        try:
            b.hub.run(JOB, lambda token, post: _work(path, mode, cfg, opts, costs, key, token, post))
        except Exception:
            self.owner = None
            if token := b.jobs.pop(JOB, None):
                token.set()
            self.progress = ""
            raise
        return self.status()

    def receive(self, event, arg, token):
        b = self.b
        if b.jobs.get(JOB) is not token:
            return
        if event == "progress":
            if not token.is_set() and self.owner is b.core.db:
                self.progress = arg
                b.send(progress64=arg)
            return
        if token.is_set() or (not arg and event == "done") or self.owner is not b.core.db:
            self.note = "检验已停止，保留上次完整结果"
        elif event != "done":
            self.note = "检验未完成 · " + str(arg)
        else:
            try:
                with self.owner.connection as db:
                    db.execute(_TABLE)
                    db.execute("DELETE FROM audit64 WHERE mode=?", (self.category,))
                    db.executemany(
                        "INSERT INTO audit64 VALUES(?,?,?,?,?)",
                        ((self.category, h, p, self.key, data) for h, p, data in arg),
                    )
                self.note = "本机检验完成"
            except sql41.Error:
                self.note = "检验结果未能保存，保留上次完整结果。请检查磁盘空间和写入权限。"
                if hasattr(b.jobs, "received"):
                    b.jobs.received(JOB, "error")
        self.progress = ""
        self.owner = None
        b.jobs.pop(JOB, None)
        b.send(jobs=list(b.jobs), audit64=self.status())
