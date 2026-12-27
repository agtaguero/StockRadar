"""Owner-thread persistence, opt-in data acquisition and cancellation for five-session experiments."""

import json
import re
from datetime import date, datetime, time, timedelta
from hashlib import sha256

from radar.ai import demo_replay as replay47
from radar.ai import research_chat as assistant29
from radar.backtest import five_sessions as session47
from radar.backtest import review as review47
from radar.backtest import ridge as learning47
from radar.base import sessions as trading
from radar.base import timing
from radar.base.quote_fields import SECTORS
from radar.market import demo, trading_events
from radar.market import quotes as feeds

TRAIN, QUOTES, PLAY = "learn47", "quotes47", "demo47"
JOBS = {TRAIN, QUOTES, PLAY}
OPERATIONS = {"quant47", "previewQuant47", "startQuant47", "controlQuant47", "researchQuant47"}
ACTIVE = ("running", "paused")


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS simulations47 (
            id INTEGER PRIMARY KEY, status TEXT NOT NULL, first TEXT NOT NULL, last TEXT NOT NULL,
            pnl INTEGER NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL)""")
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS single47 ON simulations47((1))
                        WHERE status IN ('running','paused')""")


def _dump(state):
    return json.dumps(state, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _save(db, state):
    pnl = review47.snapshot(state)["ai"]["pnl"]
    with db:
        if "id" not in state:
            key = db.execute(
                """INSERT INTO simulations47(status,first,last,pnl,revision,body)
                               VALUES(?,?,?,?,1,?)""",
                (state["status"], state["dates"][0], state["dates"][-1], pnl, _dump(state)),
            ).lastrowid
            revision = 1
        else:
            key, revision = state["id"], state["revision"] + 1
            saved = db.execute(
                """UPDATE simulations47 SET status=?,pnl=?,revision=?,body=?
                                 WHERE id=? AND revision=?""",
                (state["status"], pnl, revision, _dump(state), key, state["revision"]),
            )
            if saved.rowcount != 1:
                raise ValueError("模拟轮次已更新，请刷新")
    state.update(id=key, revision=revision)
    return state


def _read(db, key=None, *, active=False):
    sql = "SELECT id,revision,body FROM simulations47"
    args = ()
    if active:
        sql += " WHERE status IN ('running','paused')"
    elif key is not None:
        if type(key) is not int or not 0 < key < 2**53:
            raise ValueError("轮次编号无效")
        sql += " WHERE id=?"
        args = (key,)
    row = db.execute(sql + " ORDER BY id DESC LIMIT 1", args).fetchone()
    if not row:
        if key is not None:
            raise ValueError("没有找到此轮模拟")
        return None
    state = json.loads(row[2])
    state.update(id=row[0], revision=row[1])
    return state


def _watch(db):
    return dict(db.execute("SELECT code,group_name FROM watch"))


def prepare(core, x, t):
    watch = _watch(core.db.connection)
    params = x.get("config", {})
    if not isinstance(params, dict):
        raise ValueError("请核对设置")
    pool = params.get("pool", "sample")
    if pool == "manual":
        text = x.get("manual", "")
        if not isinstance(text, str) or len(text) > 1000:
            raise ValueError("请填写股票代码")
        raw = list(dict.fromkeys(c for c in re.split(r"[，、,\s]+", text.strip()) if c))
    elif pool == "watch":
        raw = sorted(watch)
    else:
        raw = list(SECTORS)
    codes = [c for c in raw if watch.get(c) != "黑名单"]
    if not codes:
        raise ValueError("没有可用的股票，请核对自选与黑名单或更换股票池")
    simulated = core.mode == "demo"
    cfg = session47.configuration(params, codes)
    if simulated:
        if any(not demo.history(c) for c in codes):
            raise ValueError("演示仅支持内置合成行情中的股票")
    plan = dict(
        config=cfg,
        dates=session47.schedule(replay47.start() if simulated else t),
        demo=simulated,
        excluded=len(raw) - len(codes),
    )
    plan["check"] = sha256(_dump(plan).encode()).hexdigest()
    return plan


def _learn(codes, day, strategy, token):
    """Do not put downloaded bars in the user's price store or reuse unverified CSV data."""
    histories = {}
    for code in codes:
        if token.is_set():
            raise InterruptedError()
        try:
            histories[code] = feeds.fetch_history(code, include_source=True)
        except (feeds.FeedError, OSError, ValueError):
            histories[code] = []
        if token.wait(0.2):
            raise InterruptedError()
    return learning47.train(histories, day, strategy)


def _due(state, t):
    day = str(t.date())
    if state["status"] != "running" or session47.stamp(t) < state["clock"]:
        return False
    return day in state["dates"][len(state["daily"]) :] and trading.automatic(t.date())


def _reusable(core, state, t, period):
    rows, needed = [], []
    for code in [*state["config"]["codes"], session47.INDEX]:
        q = core.q.get(code)
        if q and not session47._check(q, t, False, period):
            when = datetime.fromisoformat(q["time"])
            if period == "close" or (
                (t - when).total_seconds() <= 20
                and q["time"] > state["latest"].get(code, {}).get("time", "")
                and q["time"] >= state["since"]
            ):
                rows.append(dict(q))
                continue
        needed.append(code)
    return rows, needed


def _fetch(rows, needed, token):
    if not token.is_set() and needed:
        try:
            rows = rows + feeds.fetch_quotes(needed)
        except (feeds.FeedError, ValueError, OSError):
            return rows, "行情请求失败，稍后自动重试。可在数据中心检查行情源。"
    return rows, ""


def _apply(core, state, t, rows, error):
    db = core.db.connection
    codes = state["config"]["codes"]
    halted = trading_events.trading_halts(db, codes, t)
    blocked = {c for c, group in _watch(db).items() if group == "黑名单"}
    conflicts = set()
    for row in rows:
        k = (row["code"], row["time"])
        other = core.q.get(row["code"])
        if (other and other["time"] == k[1] and other["price"] != row["price"]) or db.execute(
            "SELECT 1 FROM conflicts42 WHERE code=? AND stamp=? LIMIT 1", k
        ).fetchone():
            conflicts.add(k)
    return session47.observe(
        state, t, rows, halted=halted, blacklist=blocked, conflicts=conflicts, error=error
    )


def _next(state, t):
    if state["status"] == "paused":
        return "暂停期间不采集、不成交，原定交易日期和结算时间不变"
    if state["status"] != "running":
        return "本轮已归档，不再采集或成交"
    if session47.stamp(t) < state["clock"]:
        return "系统时间倒退，已暂停交易，请校时"
    due = state["dates"][len(state["daily"])]
    if due > str(t.date()):
        return due + " 09:30 等待开盘"
    if due < str(t.date()):
        return "等待结算，错过的时段不补单"
    if t.time() < time(9, 30):
        return "09:30 起检查盘中报价"
    if time(11, 30) <= t.time() < time(13):
        return "午间休市，13:00 继续"
    if t.time() >= session47.CUTOFF:
        return "等待收盘确认，15:05 起可按最后可用估值结算"
    if due == state["dates"][-1]:
        return "第五日不再买入，14:50–14:57 尝试卖出"
    return "约每 30 秒检查一次新报价，14:50 起只检查卖出"


class Desk:
    def __init__(self, b):
        self.b = b
        self.tasks = {}
        self.attached = False
        self.enabled = False
        self.last = None
        self.retry = None
        self.fault = ""

    @property
    def db(self):
        return self.b.core.db.connection

    def attach(self):
        self.attached = True
        self.enabled = self.b.core.mode == "live" and bool(_read(self.db, active=True))
        self.last = self.retry = None

    def detach(self):
        self.attached = False
        self._cancel()

    def _cancel(self):
        for name in JOBS:
            token = self.b.jobs.pop(name, None)
            if token:
                token.set()
        self.tasks.clear()
        self.last = self.retry = None

    def badge(self):
        if self.b.core.mode != "live":
            return ""
        row = self.db.execute("SELECT status FROM simulations47 ORDER BY id DESC LIMIT 1").fetchone()
        return (
            {"running": "运行中", "paused": "已暂停", "finished": "周报已生成"}.get(row[0], "")
            if row
            else ""
        )

    def page(self, key=None):
        t = timing.now()
        state = _read(self.db, key)
        recent = [
            dict(r)
            for r in self.db.execute(
                "SELECT id,status,first,last,pnl FROM simulations47 ORDER BY id DESC LIMIT 100"
            )
        ]
        if state:
            state.update(
                summary=review47.snapshot(state),
                comparison=review47.benchmark(state),
                next=_next(state, t),
            )
        watch = _watch(self.db)
        return dict(
            run=state,
            recent=recent,
            active=next((r["id"] for r in recent if r["status"] in ACTIVE), None),
            demo=self.b.core.mode == "demo",
            defaults=session47.DEFAULTS,
            limits=session47.LIMITS,
            sample=sum(watch.get(c) != "黑名单" for c in SECTORS),
            watch=sum(group != "黑名单" for group in watch.values()),
            jobs=sorted(JOBS.intersection(self.b.jobs)),
            fault=self.fault,
            clock=session47.stamp(t),
        )

    def report(self, key, detailed):
        if key is None:
            raise ValueError("请先选择一轮模拟")
        return review47.report(_read(self.db, key), detailed=detailed)

    def request(self, op, x):
        b = self.b
        t = timing.now()
        key = x.get("id")
        if op == "quant47":
            return self.page(key)
        if op == "researchQuant47":
            owner = b.plus.desks[assistant29]
            if assistant29.JOBS.intersection(b.jobs):
                raise ValueError("请先等待投研或模型请求完成")
            owner.report = self.report(key, False)
            owner.preview = owner.current_id = None
            return dict(ready=True)
        if op in {"previewQuant47", "startQuant47"}:
            if PLAY in b.jobs or _read(self.db, active=True):
                raise ValueError("请先结束当前模拟")
            plan = prepare(b.core, x, t)
            if op == "previewQuant47":
                return plan
            if x.get("check") != plan["check"] or x.get("confirm") is not True:
                raise ValueError("日期、股票池或参数已变化，请重新预览并确认")
            params = x.get("config", {})
            codes = plan["config"]["codes"]
            self.fault = ""
            if plan["demo"]:
                b.hub.run(PLAY, lambda token, post: replay47.play(params, codes, token))
                return self.page()
            state = _save(self.db, session47.new(params, codes, t))
            self.enabled = True
            self.last = self.retry = None
        elif op == "controlQuant47":
            if key is None or x.get("confirm") is not True:
                raise ValueError("请确认本轮操作")
            state = _read(self.db, key)
            session47.control(state, x.get("action"), t)
            _save(self.db, state)
            self._cancel()
            self.enabled = state["status"] in ACTIVE
            self.fault = ""
        else:
            raise ValueError("未知操作")
        self._notify()
        self.poll(t)
        return self.page(state["id"])

    def _notify(self, message=""):
        packet = dict(quantChanged47=True, quantBadge47=self.badge(), jobs=list(self.b.jobs))
        if message:
            packet["message"] = message
        self.b.send(**packet)

    def _warn(self):
        self.fault = "自动模拟未能更新，请检查磁盘及行情源。未写入的模拟成交不生效。"
        if self.b.services.record_error(self.fault):
            self._notify(self.fault)

    def poll(self, t):
        if not self.attached or not self.enabled or self.b.core.mode != "live":
            return
        if getattr(self.b, "sensitive", False) is True:
            return
        try:
            self._advance(t)
        except Exception:
            self._warn()

    def _advance(self, t):
        state = _read(self.db, active=True)
        if not state:
            self.enabled = False
            return
        day = str(t.date())
        # On a same-evening restart allow one bounded attempt to get the real close.
        closing = day in state["dates"] and t.time() >= session47.FINAL and _due(state, t)
        pending = self.last and self.last.date() == t.date() and self.last.time() >= session47.FINAL
        try_close = (
            closing
            and not state["coverage"].get(day, {}).get("closeChecks")
            and (not pending or (t - self.last).total_seconds() < 45)
        )
        if session47.roll(state, t, defer_today=try_close):
            self._notify(self._commit(state, True))
        if not _due(state, t):
            return
        for name, (_, sent, _) in list(self.tasks.items()):
            if day != sent:
                token = self.b.jobs.pop(name, None)
                if token:
                    token.set()
                self.tasks.pop(name, None)
        model = state["models"].get(day)
        cfg = state["config"]
        if (
            time(9, 10) <= t.time() < session47.LAST_ENTRY
            and TRAIN not in self.b.jobs
            and (not model or len(model["signals"]) * 2 < len(cfg["codes"]))
            and (not self.retry or t >= self.retry)
        ):
            self.retry = t + timedelta(minutes=3)
            self.tasks[TRAIN] = (state["id"], day, "")
            self.b.hub.run(TRAIN, lambda token, post: _learn(cfg["codes"], day, cfg["strategy"], token))
            self._notify()
        period = session47.window(t)
        if not period or QUOTES in self.b.jobs:
            return
        if (
            self.last
            and self.last.date() == t.date()
            and session47.window(self.last) == period
            and 0 <= (t - self.last).total_seconds() < 30
            and not (self.last.time() < session47.LAST_ENTRY <= t.time())
        ):
            return
        self.last = t
        rows, needed = _reusable(self.b.core, state, t, period)
        if not needed:
            if _apply(self.b.core, state, t, rows, ""):
                self._notify(self._commit(state, period == "close"))
            return
        self.tasks[QUOTES] = (state["id"], day, period)
        self.b.hub.run(QUOTES, lambda token, post: _fetch(rows, needed, token))

    def _commit(self, state, settling):
        _save(self.db, state)
        self.fault = ""
        self.enabled = state["status"] in ACTIVE
        if not self.enabled:
            self._cancel()
        notice = settling and state["message"].endswith("已生成")
        return "AI 自动交易 · " + state["message"] if notice else ""

    def receive(self, name, event, arg, token):
        if token is not self.b.jobs.get(name) or event not in ("done", "error"):
            return
        del self.b.jobs[name]
        task = self.tasks.pop(name, None)
        message = ""
        try:
            if token.is_set() or not self.attached:
                return
            if name == PLAY:
                if self.b.core.mode == "demo" and event == "done":
                    _save(self.db, arg)
                    message = "合成演示已完成，五日复盘已生成"
                else:
                    self.fault = "合成回放未能完成，请核对本地数据"
                return
            t = timing.now()
            if self.b.core.mode != "live" or not task:
                return
            key, day, period = task
            state = _read(self.db, active=True)
            if not state or state["id"] != key or day != str(t.date()) or not _due(state, t):
                return
            if name == TRAIN:
                if event == "error":
                    self.fault = "训练失败，三分钟后重试。继续检查持仓风险。"
                elif arg["day"] == day and arg["cutoff"] == str(
                    trading.previous_session(date.fromisoformat(day))
                ):
                    state["models"][day] = arg
                    state["clock"] = session47.stamp(t)
                    self.last = None
                    message = self._commit(state, False)
            elif period == session47.window(t):
                rows, error = arg if event == "done" else ([], "获取行情失败，稍后自动重试")
                if _apply(self.b.core, state, t, rows, error):
                    message = self._commit(state, period == "close")
        finally:
            self._notify(message)
