"""Watchlist and position refresh. Only the owner thread writes to SQLite."""

import re
import secrets
from threading import Event

from radar.base import database as sqlite3
from radar.base import timing
from radar.base.job_policy import BLOCKING
from radar.base.quote_fields import tick_bar
from radar.market import capital_flows as funds28
from radar.market import collection_settings, quote_decoders
from radar.market import data_center as center17
from radar.market import flow_reports as flowfeeds28
from radar.market import fundamentals as finance28
from radar.market import minute_archive as archive25
from radar.market import quotes as feeds
from radar.market import refresh_schedule as schedule31
from radar.market import statements as statements28
from radar.market import watchlist_quality as quality30
from radar.market.bar_inputs import close_day, valid_bar

JOB = "refresh30"
JOBS = {JOB}
OPERATIONS = {"quality30", JOB, "repair63", "retryRefresh30", "stopRefresh30"} | schedule31.OPERATIONS
INTERVAL = 0.65
_WRITE_ERROR = "更新中断，记录未能完整保存，请检查磁盘空间和写入权限后重新打开行情库"
_ORDER = ("quote", "bars", "stock", "value", "report")
_SOURCES = {
    "quote": "公开报价",
    "bars": "公开不复权日线",
    "stock": "东方财富资金流向",
    "value": "东方财富数据中心",
    "report": "东方财富数据中心",
}


def _now():
    return timing.now().isoformat(" ", timespec="seconds")


def setup(db):
    db = getattr(db, "connection", db)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS refresh30_runs(
            id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL,
            target TEXT NOT NULL, started TEXT NOT NULL, ended TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL DEFAULT 'running', note TEXT NOT NULL DEFAULT '',
            retry INTEGER)""")
        db.execute("""CREATE TABLE IF NOT EXISTS refresh30_items(
            run INTEGER NOT NULL REFERENCES refresh30_runs(id) ON DELETE CASCADE,
            code TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            date TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '',
            reason TEXT NOT NULL DEFAULT '', checked TEXT NOT NULL DEFAULT '',
            PRIMARY KEY(run,code,kind))""")
        schedule31.setup(db)
        # Interrupted batches must not resume automatically after a restart.
        for (key,) in db.execute("SELECT id FROM refresh30_runs WHERE state='running'").fetchall():
            _finish(db, key, "stopped", "上次更新中断")


def _finish(db, key, state, reason):
    now = _now()
    with db:
        db.execute(
            """UPDATE refresh30_items SET status='skipped',reason=?,checked=?
               WHERE run=? AND status='pending'""",
            (reason, now, key),
        )
        counts = dict(
            db.execute("SELECT status,COUNT(*) FROM refresh30_items WHERE run=? GROUP BY status", (key,))
        )
        note = (
            f"{reason} · 成功 {counts.get('ok', 0)} · 缺项 {counts.get('missing', 0)}"
            f" · 失败 {counts.get('failed', 0)} · 跳过 {counts.get('skipped', 0)}"
        )
        db.execute(
            "UPDATE refresh30_runs SET state=?,note=?,ended=? WHERE id=? AND state='running'",
            (state, note, now, key),
        )
        schedule31.finish(db, key, state, counts, now)
    return note


def _id(value):
    if type(value) is not int or not 0 < value < 2**53:
        raise ValueError("请选择有效的更新批次")
    return value


def _history(db, key):
    if key is not None:
        key = _id(key)
    # A still-visible reminder can outlive the journal's 30-row selector.
    runs = [
        dict(r)
        for r in db.execute(
            """WITH recent AS (
                SELECT id FROM refresh30_runs ORDER BY id DESC LIMIT 30
            ), selected AS (
                SELECT id FROM recent UNION SELECT run FROM schedule31
                WHERE run=? AND ((issue=1 AND dismissed=0) OR run=(SELECT MAX(run) FROM schedule31))
            )
            SELECT r.*, COUNT(*) AS total,
                SUM(i.status IN ('ok','missing','failed')) AS completed,
                SUM(i.status='ok') AS ok, SUM(i.status='missing') AS missing,
                SUM(i.status='failed') AS failed, SUM(i.status='skipped') AS skipped
            FROM selected JOIN refresh30_runs AS r ON r.id=selected.id
            JOIN refresh30_items AS i ON i.run=r.id GROUP BY r.id ORDER BY r.id DESC""",
            (key,),
        )
    ]
    if key is None:
        chosen = runs[0] if runs else None
    else:
        chosen = next((r for r in runs if r["id"] == key), None)
        if not chosen:
            raise ValueError("当前行情库最近 30 次更新中没有该批次")
    if not chosen:
        return runs, None
    items = [
        dict(row, label=quality30.KINDS[row["kind"]])
        for row in db.execute(
            """SELECT code,kind,status,date,source,reason,checked FROM refresh30_items
               WHERE run=? ORDER BY rowid""",
            (chosen["id"],),
        )
    ]
    return runs, dict(chosen, items=items)


class _EmptyPlan(ValueError):
    pass


def _plan(core, scope, retry):
    wanted = None
    if retry is not None:
        db = core.db.connection
        row = db.execute(
            "SELECT scope FROM refresh30_runs WHERE id=? AND state<>'running'", (retry,)
        ).fetchone()
        if not row:
            raise ValueError("未找到可重试的更新批次")
        scope = row[0]
        wanted = {
            (code, kind)
            for code, kind in db.execute(
                """SELECT code,kind FROM refresh30_items
                   WHERE run=? AND status IN ('missing','failed','skipped')""",
                (retry,),
            )
        }
    tasks = [
        (code, kind)
        for code in quality30.pool(core, scope)
        for kind in _ORDER
        if wanted is None or (code, kind) in wanted
    ]
    if not tasks:
        if wanted is not None:
            raise _EmptyPlan("当前范围内没有可重试的项目")
        raise _EmptyPlan("所选范围暂无可更新的沪深股票")
    return scope, tasks


def _repair_plan(check):
    """Never let a changed watchlist silently enlarge an approved repair."""
    tasks = [
        (row["code"], item["kind"])
        for row in check["rows"]
        for item in row["items"]
        if item["status"] in ("missing", "stale", "partial")
    ]
    codes = frozenset(row["code"] for row in check["rows"])
    return tasks, (check["scope"], check["target"], check["reportTarget"], codes)


def _member(db, scope, code):
    """A user can remove or blacklist a symbol while a long refresh is in progress."""
    row = db.execute("SELECT group_name FROM watch WHERE code=?", (code,)).fetchone()
    if row and row[0] == "黑名单":
        return False
    if row and scope != "positions":
        return True
    return scope != "watch" and bool(
        db.execute("SELECT 1 FROM positions WHERE code=? AND qty>0", (code,)).fetchone()
    )


def _fetch(code, kind, target, token):
    """Fetch a single instrument through the existing public, typed adapters."""
    code = statements28.code_of(code)
    if kind == "quote":
        return feeds.fetch_quotes([code])
    if kind == "bars":
        return feeds.fetch_history(code, 151, include_source=True)
    if kind == "stock":
        rows, issue = flowfeeds28.fetch(kind, code, target, token, lambda *_: None)
        if issue and "没有可用收盘记录" not in issue:
            raise feeds.FeedError(issue)
        return rows
    if kind not in ("report", "value"):
        raise ValueError("未知更新项目")
    # One code and one dataset only. Keep the exact source announcement and
    # record when the response arrived, never an inferred release timestamp.
    raw = statements28._read(kind, f'(SECURITY_CODE="{code}")', 12 if kind == "report" else 128)
    observed = _now()
    accepted = []
    for item in raw:
        try:
            row = statements28._public(kind, item, observed)
        except quote_decoders.PARSE_ERRORS:
            continue
        if row["code"] != code or (kind == "value" and row["period"] > target):
            continue
        accepted.append(row)
    return statements28.versions(accepted)


def _failure(exc):
    """Keep external exceptions, which may contain proxy credentials, out of the journal."""
    status = re.search(r"HTTP (\d{3})\b", str(exc))
    if status:
        return status[0]
    for word in ("限流", "超时", "证书", "格式"):
        if word in str(exc):
            return f"来源异常 · {word}"
    return "公开接口读取失败"


def _work(tasks, target, token, post):
    paused = {}
    requested = False
    for number, (code, kind) in enumerate(tasks, 1):
        source = "datacenter" if kind in ("value", "report") else kind
        if token.is_set():
            return
        if source in paused:
            post("item", (code, kind, [], "skipped", paused[source]))
            continue
        if requested and token.wait(INTERVAL):
            return
        requested = False
        # The bridge rechecks membership on the SQLite owner thread before
        # authorising each query. Cancellation also releases a detached worker.
        ready, allowed = Event(), Event()
        progress = f"{number} / {len(tasks)} · {code} · {quality30.KINDS[kind]}"
        post("check", (code, progress, ready, allowed))
        while not ready.wait(0.1):
            if token.is_set():
                return
        if token.is_set():
            return
        if not allowed.is_set():
            post("item", (code, kind, [], "skipped", "已移出范围或加入黑名单"))
            continue
        requested = True
        try:
            rows = _fetch(code, kind, target, token)
        except Exception as exc:
            if token.is_set():
                return
            reason = _failure(exc)
            if kind in ("stock", "value", "report") and reason in (
                "HTTP 401",
                "HTTP 403",
                "HTTP 429",
                "HTTP 503",
            ):
                paused[source] = f"{reason} · 本批暂停此来源"
            post("item", (code, kind, [], "failed", reason + "，保留原缓存"))
        else:
            if token.is_set():
                return
            post("item", (code, kind, rows, "", ""))


def _bars(core, code, rows, target, clock):
    """Only fill gaps, and never turn an intraday or suspended quote into a closing price."""
    q = core.q.get(code, {})
    if q.get("code") != code:
        q = {}
    suspended = ""
    if q.get("suspended") or q.get("volume") == 0:
        suspended = str(close_day(q, clock) or "")
    candidates = [
        b
        for b in rows
        if valid_bar(b, code)
        and not b.get("adjusted")
        and b.get("finalized", True)
        and b["date"] <= target
        and b["date"] != suspended
    ]
    clean = {b["date"]: b for b in timing.finalize_series(candidates, q, clock) if b["finalized"]}
    # Same closing convention as the existing data center. The dated quote
    # supplies turnover too, even when the daily endpoint omits that field.
    if not q.get("suspended") and timing.confirmed(q, clock, today=False) and q["time"][:10] == target:
        bar = tick_bar(q)
        if valid_bar(bar, code):
            clean[target] = dict(bar, finalized=True, source=q.get("source", "收盘报价"))
    if not clean:
        return "", "", 0
    days = sorted(clean)[-150:]
    _, gaps = archive25.coverage(core, code, days)
    new = [clean[d] for d in gaps]
    if new:
        core.save_bars(code, new)
    return days[-1], clean[days[-1]].get("source", _SOURCES["bars"]), len(new)


def _save(core, code, kind, rows, target):
    """Persist each item independently. A successful HTTP response alone is insufficient."""
    source = _SOURCES[kind]
    if not rows:
        return "missing", "", source, "来源没有返回可用记录，保留原缓存"
    clock = timing.now()
    db = core.db.connection
    due = target
    if kind == "quote":
        q = rows[0]
        result = quality30.check_quote(core, code, q, clock=clock)
        if result["status"] != "ok":
            return (
                "missing",
                result["date"],
                result["source"] or source,
                result["reason"] + "，保留原缓存",
            )
        previous = core.q.get(code)
        core.accept([q], evaluate=False)
        if core.q.get(code) is previous:
            local = quality30.check_quote(core, code, previous, clock=clock)
            if local["status"] != "ok":
                return "missing", result["date"], result["source"], "本地同刻或更新报价仍需核对"
            return "ok", result["date"], result["source"], "保留本地同刻或更新报价"
        return "ok", result["date"], result["source"], result["reason"]
    if kind == "bars":
        day, source, count = _bars(core, code, rows, target, clock)
        if not day:
            return "missing", "", _SOURCES[kind], "无可确认的收盘日线，保留原缓存"
        note = f"补入 {count} 根，保留已有确认日线"
    else:
        field = "day" if kind == "stock" else "period"
        if kind == "report":
            due = quality30.report_target(clock.date())
        end = str(clock.date()) if kind == "report" else target
        if any(r["code"] != code or r["kind"] != kind or r[field] > end for r in rows):
            raise ValueError("证券、类型或日期不符")
        last = max(rows, key=lambda r: r[field])
        day, source = last[field], last["source"]
        if kind == "stock":
            count = funds28._save(db, rows, False)
        else:
            count = finance28._save(db, rows)
        note = f"写入 {count} / {len(rows)} 条"
        if count < len(rows):
            note += "，其余沿用本地记录"
    # The page and journal use the same rules for gaps, partial fields and stale records.
    items = quality30.inspect(core, code)["items"]
    result = next(item for item in items if item["kind"] == kind)
    if result["status"] != "ok":
        return "missing", day, source, f"{note} · {result['reason']}"
    if day < due:
        return "missing", day, source, f"{note} · 来源尚未覆盖 {due}"
    return "ok", day, source, note


class Desk:
    def __init__(self, b):
        self.b = b
        self.owner = None
        self.key = None
        self.scope = self.target = ""
        self.progress = ""
        self.automatic = self.tracked = False
        self.poll_error = None
        self._approvals = {}

    def _remember(self, plan):
        # The compact summary and the detail view can share an approval. Keep
        # recently viewed scopes alive even if the user alternates between them.
        entry = (self.b.core.db, plan)
        for key, value in self._approvals.items():
            if value == entry:
                break
        else:
            key = secrets.token_hex(32)
        self._approvals.pop(key, None)
        self._approvals[key] = entry
        if len(self._approvals) > 8:
            del self._approvals[next(iter(self._approvals))]
        return key

    def _approved(self, key, plan):
        owner, saved = self._approvals.get(key, (None, None))
        return owner is self.b.core.db and saved[:3] == plan[:3] and plan[3] <= saved[3]

    def _close(self, state, reason):
        try:
            if self.owner is self.b.core.db and self.key is not None:
                return _finish(self.owner.connection, self.key, state, reason)
        except sqlite3.Error:
            # Even a full or read-only disk must not strand the UI in a busy
            # state or prevent the application from closing the current store.
            return _WRITE_ERROR
        finally:
            self.owner = self.key = None
            self.progress = ""
            self.automatic = self.tracked = False

    def detach(self):
        """Bridge.stop() calls this before closing the current store."""
        self._approvals.clear()
        if self.owner is not None and JOB in self.b.jobs:
            self.b.jobs[JOB].set()
        self._close("stopped", "退出或切库，更新已停止")

    def _changed(self):
        return dict(scheduleChanged31=True, scheduleAlerts31=schedule31.alert_count(self.b.core.db))

    def _outside_session(self, t):
        return self.automatic and (self.target != str(t.date()) or t.hour < 15)

    def poll(self, t):
        b = self.b
        if b.core.mode != "live":
            return
        if t.tzinfo:
            t = t.astimezone(timing.CST).replace(tzinfo=None)
        if self._outside_session(t) and JOB in b.jobs:
            b.jobs[JOB].set()
        if schedule31.busy(b):
            return
        db = b.core.db.connection
        try:
            plan = schedule31.due(db, t)
            if not plan:
                return
            scope, retry, allow_retry = plan
            try:
                self._start(scope, retry, t, automatic=True, allow_retry=allow_retry)
            except _EmptyPlan:
                if retry is not None:
                    # All failed items have left the eligible pool. Keep the
                    # reminder but do not silently query them if they return.
                    schedule31.cancel_retry(db, retry)
                    b.send(**self._changed())
                return
            self.poll_error = None
        except (sqlite3.Error, ValueError):
            # Never propagate exception text from a worker, proxy or local
            # file to the timer, toasts or persisted application logs.
            if self.poll_error != t.date():
                self.poll_error = t.date()
                b.send(
                    scheduleChanged31=True, message="收盘自动更新未能启动，请检查更新记录和本地存储权限"
                )

    def request(self, op, x):
        b = self.b
        core = b.core
        db = core.db.connection
        scope = x.get("scope", "all")
        if op in schedule31.OPERATIONS:
            if op != "schedule31" and core.mode != "live":
                raise ValueError("请切换到联网行情库后操作")
            if op == "saveSchedule31":
                if x.get("enabled") and collection_settings.configured(core.home):
                    raise ValueError("后台积累已启用，请先暂停该独立任务，避免重复更新")
                schedule31.save(db, x)
                b.send(**self._changed())
            elif op == "dismissSchedule31":
                schedule31.dismiss(db, _id(x.get("id")))
                b.send(**self._changed())
            elif op == "retrySchedule31":
                retry = _id(x.get("id"))
                if not schedule31.alert(db, retry):
                    raise ValueError("该提醒已处理，请重新检查")
                self._start(scope, retry, timing.now())
            return schedule31.snapshot(self)
        if op == "quality30":
            # Older callers still receive the complete result. A collapsed page
            # needs the same repair plan, but no per-stock payload or journal.
            part = x.get("part", "all")
            if part not in ("all", "status", "items", "log") or scope not in ("all", "watch", "positions"):
                raise ValueError("请核对检查范围和查看内容")
            if part == "log":
                result = dict(scope=scope, demo=core.mode == "demo")
            else:
                result = quality30.snapshot(core, scope)
                tasks, plan = _repair_plan(result)
                result.update(repairCount=len(tasks), repairPlan=self._remember(plan))
                if part == "status":
                    del result["rows"]
            if part in ("log", "all"):
                runs, run = _history(db, x.get("id"))
                result.update(runs=runs, run=run)
            busy = JOB in b.jobs and self.owner is core.db
            return dict(
                result,
                busy=busy,
                progress=self.progress if busy else "",
                jobs=list(b.jobs),
            )
        if op == "stopRefresh30":
            if "id" in x and _id(x["id"]) != self.key:
                raise ValueError("该批次已结束，请重新检查")
            if JOB in b.jobs:
                b.jobs[JOB].set()
                self.progress = "正在停止，保留已完成项目"
            return dict(jobs=list(b.jobs), id=self.key)
        if op not in (JOB, "retryRefresh30", "repair63") or core.mode != "live":
            raise ValueError("请切换到联网行情库后手动更新")
        if op == "repair63":
            if x.get("confirm") is not True or not isinstance(x.get("plan"), str):
                raise ValueError("请先检查范围并确认联网修复")
            return self._start(scope, None, timing.now(), repair=x["plan"])
        retry = _id(x.get("id")) if op == "retryRefresh30" else None
        return self._start(scope, retry, timing.now())

    def _start(self, scope, retry, clock, *, automatic=False, allow_retry=False, repair=None):
        b = self.b
        core = b.core
        db = core.db.connection
        if (
            BLOCKING
            | {
                JOB,
                funds28.JOB,
                finance28.JOB,
                "joint30",
                "backtest16",
                "tick",
                "detail",
                "syncAdjust17",
                "crosscheck",
            }
        ).intersection(b.jobs):
            raise ValueError("请等待当前行情更新或研究任务结束")
        if repair is None:
            scope, tasks = _plan(core, scope, retry)
        else:
            tasks, plan = _repair_plan(quality30.snapshot(core, scope, clock=clock))
            if not self._approved(repair, plan):
                raise ValueError("待修复的项目已变化，请重新检查后再修复")
            if not tasks:
                raise _EmptyPlan("当前范围内没有需要修复的项目")
        target = center17.latest(clock)
        with db:
            key = db.execute(
                "INSERT INTO refresh30_runs(scope,target,started,retry) VALUES(?,?,?,?)",
                (scope, target, clock.isoformat(" ", timespec="seconds"), retry),
            ).lastrowid
            tracked = schedule31.claim(db, key, target, retry, automatic, allow_retry)
            db.executemany(
                "INSERT INTO refresh30_items(run,code,kind) VALUES(?,?,?)",
                ((key, code, kind) for code, kind in tasks),
            )
        self.owner, self.key = core.db, key
        self.scope, self.target = scope, target
        self.automatic, self.tracked = automatic, tracked
        self.progress = f"准备查询 {len(tasks)} 项"
        try:
            b.hub.run(JOB, lambda token, post: _work(tasks, target, token, post))
        except Exception:
            token = b.jobs.pop(JOB, None)
            if token:
                token.set()
            self._close("failed", "更新任务未能启动")
            if tracked:
                b.send(**self._changed())
                raise ValueError("收盘归档未能启动，请检查更新记录") from None
            raise
        if tracked:
            b.send(**self._changed())
        return dict(jobs=list(b.jobs), id=key)

    def _item(self, data):
        db = self.owner.connection
        code, kind, rows, status, reason = data
        if not _member(db, self.scope, code):
            status, reason = "skipped", "已移出范围或加入黑名单"
        if status:
            record = status, "", _SOURCES[kind], reason
        else:
            try:
                record = _save(self.b.core, code, kind, rows, self.target)
            except (sqlite3.Error, *quote_decoders.PARSE_ERRORS):
                record = "failed", "", _SOURCES[kind], "校验或写入失败，请检查本地缓存"
        with db:
            db.execute(
                """UPDATE refresh30_items SET status=?,date=?,source=?,reason=?,checked=?
                   WHERE run=? AND code=? AND kind=? AND status='pending'""",
                (*record, _now(), self.key, code, kind),
            )

    def receive(self, name, event, arg, token):
        b = self.b
        if name != JOB or b.jobs.get(name) is not token:
            return
        if self.owner is not b.core.db or b.core.mode != "live":
            token.set()
            b.jobs.pop(name)
            self.detach()
            return
        if self._outside_session(timing.now()):
            token.set()
        cancelled = token.is_set()
        try:
            if event == "check":
                code, progress, ready, allowed = arg
                try:
                    if not token.is_set():
                        if _member(self.owner.connection, self.scope, code):
                            allowed.set()
                        self.progress = progress
                        b.send(refreshProgress30=progress)
                finally:
                    ready.set()
                return
            if event == "item":
                if not token.is_set():
                    self._item(arg)
                return
        except sqlite3.Error:
            token.set()
            event = "error"
        del b.jobs[name]
        if cancelled:
            state, reason = "stopped", "更新已停止"
        elif event != "done":
            state, reason = "failed", "更新中断，已保留完成项目"
        else:
            state, reason = "done", "更新结束"
        key, tracked = self.key, self.tracked
        note = self._close(state, reason)
        extra = {}
        if tracked:
            extra = self._changed()
            if state != "stopped" and schedule31.alert(b.core.db.connection, key):
                extra["message"] = f"收盘归档有未成功项，请查看更新提醒 · {note}"
            elif note == _WRITE_ERROR:
                extra["message"] = note
        b.send(refreshDone30=True, refreshNote30=note, jobs=list(b.jobs), state=b.snapshot(), **extra)
