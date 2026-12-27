"""Opt-in periodic rankings. One foreground lease, one worker, no automatic orders."""

import time
from datetime import datetime, timedelta

from radar.base import sessions as trading
from radar.base import timing
from radar.market import data_center as center17
from radar.market import foreground_refresh as viewport50
from radar.market import snapshots as market50

JOB = "boardCycle50"
KEY = "marketRanking50"
MINUTES = (0, 5, 10, 15)
RIVALS = {
    "checkPool50",
    "wide50",
    "cache50",
    "close50",
    "reports50",
    "studyBars50",
    "expand50",
    "cloudMarket50",
    "cloudList50",
}


def _period(t):
    return str(t.date()) + ("pm" if t.hour >= 12 else "am")


def _clock(t, starting=False):
    if not trading.automatic(t.date()):
        return False
    minutes = t.hour * 60 + t.minute
    if starting:
        return 571 <= minutes < 688 or 781 <= minutes < 898
    return 570 <= minutes < 690 or 780 <= minutes < 900


def _date(value):
    try:
        t = datetime.fromisoformat(value)
        if not t.tzinfo and market50.stamp(t) == value:
            return t
    except (ValueError, TypeError):
        pass


def collect(previous, index, token, post):
    t = timing.now()
    if not _clock(t, True):
        raise InterruptedError()

    def progress(msg):
        post("progress", msg)

    directory = market50.discover(previous, {}, token, progress)
    market50.check(token)
    if (
        not directory.get("complete")
        or directory.get("day") != str(t.date())
        or len(directory["names"]) < market50.MIN_LIST
    ):
        raise ValueError("未取得当日完整名录，保留原排行")
    if _period(timing.now()) != _period(t) or not _clock(timing.now()):
        raise InterruptedError()
    frame = market50.fetch(directory, token, progress)
    market50.check(token)
    data = index(directory, frame, token)
    count = data[4]["count"]
    if count < len(directory["names"]) * 0.80:
        raise ValueError(f"仅核实 {count:,} 只，未达到清单八成，保留原排行")
    return data, market50.dump(directory) if directory is not previous else ""


class Cycle:
    def __init__(self, desk):
        self.d = desk
        self.focus = False
        self.minutes = 0
        self.failures = 0
        self.last = self.retry = None
        self.period = ""

    @property
    def running(self):
        return JOB in self.d.b.jobs

    def load(self):
        state = center17.read(self.d.db, KEY, {})
        if not isinstance(state, dict):
            return
        n = state.get("minutes")
        if type(n) is int and n in MINUTES:
            self.minutes = n
        self.last = _date(state.get("last"))
        self.retry = _date(state.get("retry"))
        count = state.get("failures")
        if self.last and type(count) is int and 0 <= count <= 3:
            self.period = _period(self.last)
            self.failures = count

    def save(self):
        center17.write(
            self.d.db,
            KEY,
            dict(
                minutes=self.minutes,
                failures=self.failures,
                retry=market50.stamp(self.retry) if self.retry else "",
                last=market50.stamp(self.last) if self.last else "",
            ),
        )

    def set(self, n):
        if self.d.simulated or type(n) is not int or n not in MINUTES:
            raise ValueError("仅联网库可选手动或每 5、10、15 分钟更新排行")
        old, self.minutes = self.minutes, n
        try:
            self.save()
        except Exception:
            self.minutes = old
            raise
        if not n:
            self.d.cancel(JOB)
            self.d.issues.pop(JOB, None)
        self.d.send(workChanged50=JOB)
        return self.d.badge()

    def cancel(self):
        if self.running:
            self.d.cancel(JOB)
            self.d.send(workChanged50=JOB)

    def visit(self, showing):
        self.focus = showing
        if not showing:
            self.cancel()

    def allowed(self, t):
        d = self.d
        return (
            self.focus
            and self.minutes
            and d.attached
            and not d.simulated
            and time.monotonic() - d.viewport <= 75
            and viewport50.active(d.b, t)
            and _clock(t)
            and not RIVALS.intersection(d.b.jobs)
        )

    def eligible_at(self, t):
        current = _period(t)
        frame = self.d.frame
        observed = (
            _date(frame.get("observed"))
            if frame.get("phase") == timing.LIVE and frame.get("date") == str(t.date())
            else None
        )
        stamps = [v for v in (self.last, observed) if v and _period(v) == current]
        due = max(stamps) + timedelta(minutes=self.minutes) if stamps else None
        if self.retry and self.period == current:
            due = max(self.retry, due or self.retry)
        return due

    def badge(self, t):
        if not self.minutes:
            return dict(minutes=0)
        stopped = self.period == _period(t) and self.failures >= 3
        retry = (
            self.retry
            if not stopped and self.period == _period(t) and self.retry and self.retry > t
            else None
        )
        due = self.eligible_at(t)
        return dict(
            minutes=self.minutes,
            running=self.running,
            stopped=stopped,
            retry=market50.stamp(retry) if retry else "",
            next=market50.stamp(due) if not stopped and due and due > t and _clock(due, True) else "",
        )

    def poll(self, t, index):
        if not self.minutes:
            return
        if self.running:
            if not self.allowed(t) or self.period != _period(t):
                self.cancel()
            return
        if not self.allowed(t) or not _clock(t, True):
            return
        if self.period != _period(t):
            self.period = _period(t)
            self.failures = 0
            self.retry = None
            self.d.issues.pop(JOB, None)
        due = self.eligible_at(t)
        if self.failures >= 3 or due and due > t:
            return
        self.last = t
        try:
            self.save()
            previous = self.d.directory
            self.d.run_job(JOB, "核对沪深排行", lambda token, post: collect(previous, index, token, post))
        except Exception:
            self.d.cancel(JOB)
            self.failures = 3
            self.d.issues[JOB] = "无法保存刷新进度或启动行情任务，本时段暂停"
        self.d.send(workChanged50=JOB)

    def _fail(self, t, message):
        self.failures = min(3, self.failures + 1)
        wait = min(30, self.minutes * 2**self.failures)
        if any(k in message for k in ("403", "429", "503", "限流")):
            wait = 30
        self.retry = t + timedelta(minutes=wait)
        self.d.issues[JOB] = message[:156]

    def receive(self, event, arg, t, apply_frame):
        if not self.allowed(t) or self.period != _period(t):
            self.cancel()
            return
        if event == "progress":
            self.d.progress[JOB] = str(arg)[:120]
            self.d.b.send(workProgress50=self.d.progress.copy())
            return
        d = self.d
        d.b.jobs.pop(JOB, None)
        d.progress.pop(JOB, None)
        if event != "done":
            self._fail(t, str(arg))
        else:
            data, listing = arg
            frame, summary = data[1], data[4]
            if (
                frame["date"] != str(t.date())
                or frame["phase"] != timing.LIVE
                or frame["observed"] > market50.stamp(t)
                or market50.headline(summary, t).get("quality") != timing.LIVE
            ):
                self._fail(t, "本轮行情失效，保留原排行")
            elif apply_frame(d, data, listing=listing):
                self.failures = 0
                self.last = t
                self.retry = None
                self.save()
                d.issues.pop("wide50", None)
                extra = {}
                if d.complete_personal(d.frame.get("quotes")):
                    extra["state"] = d.snapshot()
                d.send(workChanged50="wide50", **extra)
                return
            else:
                self._fail(t, "上次排行更新或更完整，本轮未替换")
        self.save()
        d.send(workChanged50=JOB)
