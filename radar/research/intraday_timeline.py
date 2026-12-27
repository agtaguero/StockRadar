"""Dated intraday display for a single visible dossier. Never makes decisions or writes to the store."""

from datetime import datetime, time
from functools import partial

from radar.base import price_rules, timing
from radar.base import sessions as trading
from radar.market import demo
from radar.market import feed_policy as sources17
from radar.market import intraday as minute18
from radar.market import minute_bars as metric18
from radar.market import snapshots as market50
from radar.research import company_profile as dossier50

JOB = "timeline50"
CACHE = 8


def shape(code, packet, t, simulated=False):
    """One source and one trading date. An absent minute must not move another minute earlier."""
    rows = packet["rows"]
    source = packet["source"]
    if (
        packet["code"] != code
        or not market50.stock(code)
        or packet["mode"] != ("demo" if simulated else "live")
        or (source != demo.SOURCE if simulated else source not in ("新浪财经", "东方财富"))
        or not isinstance(rows, list)
        or not 1 <= len(rows) <= 240
    ):
        raise ValueError("请检查分时证券和来源")
    # Only accept the same complete, ordered observations as the minute service.
    normal = minute18._normalize([dict(r, day=r["time"]) for r in rows], t)
    if packet["time"] != normal[-1]["time"] or [r["time"] for r in normal] != [r["time"] for r in rows]:
        raise ValueError("分时跨日、时间无效或含有未来数据")
    missing, auction = metric18.coverage(r["time"] for r in normal)
    slots = metric18.slot(normal[-1]["time"])
    gaps = [s for s in missing if s <= slots]
    # Only show the actual volume-weighted price while all turnover and volume is verifiable.
    turnover, total = 0.0, 0
    points = []
    for r in normal:
        slot = metric18.slot(r["time"])
        amount, vol = r["amount"], r["volume"]
        if turnover is not None:
            if (
                gaps
                and slot > gaps[0]
                or (vol and (amount is None or not r["low"] - 0.01 <= amount / vol <= r["high"] + 0.01))
            ):
                turnover = None
            else:
                turnover += amount or 0
        total += vol
        vwap = round(turnover / total, 4) if total and turnover is not None else None
        points.append([slot, r["time"][11:16], r["open"], r["high"], r["low"], r["close"], vol, vwap])
    prev = packet.get("prev")
    return dict(
        code=code,
        source=source,
        time=packet["time"],
        prev=prev if price_rules.price_fen(prev) else None,
        points=points,
        auction=auction,
        gaps=len(gaps),
        observed=market50.stamp(t),
    )


def download(code, token, post):
    market50.check(token)
    raw = minute18.fetch(code, {}, [], "live", timing.now())
    market50.check(token)
    return shape(code, raw, timing.now())


def describe(data, q, t, simulated):
    """Identify old sessions and reference conflicts without altering any prices."""
    latest = data["time"]
    if latest > market50.stamp(t):
        raise ValueError("本机时钟早于上次分时数据，请核对时间")
    row = data["points"][-1]
    last = dict(time=latest, volume=row[6])
    quality = timing.DEMO if simulated else minute18._quality(last, t)
    prev = data.get("prev")
    note = ""
    try:
        stamp = datetime.fromisoformat(q["time"])
        same_day = (
            stamp.tzinfo is None
            and stamp <= t
            and market50.stamp(stamp) == q["time"]
            and q["time"][:10] == latest[:10]
        )
    except (KeyError, TypeError, ValueError):
        same_day = False
    if (
        same_day
        and q.get("code") == data["code"]
        and not q.get("adjusted")
        and not q.get("priceConflict")
        and q.get("source") in ((demo.SOURCE,) if simulated else sources17.NAMES)
        and market50.valid(q)
        and price_rules.price_fen(q["prev"])
    ):
        if prev and price_rules.price_fen(prev) != price_rules.price_fen(q["prev"]):
            note = "分时与盘口昨收不一致，暂不标涨跌幅"
            prev = None
        else:
            prev = q["prev"]
        if row[0] == 240 and q["time"] >= latest and price_rules.price_fen(row[5]) != price_rules.price_fen(q["price"]):
            note = "末分钟与盘口收盘价有差异，请核对来源"
    return dict(data, quality=quality, prev=prev, notice=note)


def due(t):
    """Allow a short window to receive each session's final completed minute."""
    return trading.automatic(t.date()) and (
        time(9, 31) <= t.time() < time(11, 33) or time(13, 1) <= t.time() < time(15, 3)
    )


class Timeline:
    def __init__(self, desk):
        self.desk = desk
        self.cache = {}
        self.started = {}
        self.issue = {}
        self.active = ""
        self.stopped = set()
        self.reference = None

    @property
    def paused(self):
        return self.active in self.stopped

    def focus(self, code):
        if code != self.active:
            self.desk.cancel(JOB)
            self.active = code
            self.reference = None
            if code:
                self.started[code] = self.started.pop(code, None)
                while len(self.started) > CACHE:
                    prior = next(iter(self.started))
                    del self.started[prior]
                    self.issue.pop(prior, None)
                    self.cache.pop(prior, None)
                    self.stopped.discard(prior)

    def _begin(self, t, *, manual=False):
        c = self.active
        if not c or self.paused or JOB in self.desk.b.jobs:
            return
        previous = self.started.get(c)
        if not manual and previous and 0 <= (t - previous).total_seconds() < 60:
            return
        data = self.cache.get(c)
        if data and not manual and data["time"][:10] == str(t.date()):
            if data["time"][11:16] in ("15:00", "11:30") and data["time"][:13] == market50.stamp(t)[:13]:
                return
        self.started[c] = t
        self.issue.pop(c, None)
        self.desk.run_job(JOB, "正在核对分时", partial(download, c))
        self.desk.send()

    def _series(self, p, t, simulated):
        c = p["code"]
        q = self.desk.quote(c)
        if not simulated and dossier50.price_conflict(self.desk.db, c, q.get("time")):
            q = {}
        if p["time"] > market50.stamp(t):
            return None, "本机时钟早于上次分时数据，请核对时间"
        return describe(p, q, t, simulated), ""

    @staticmethod
    def _reference(series):
        return (series["quality"], series["prev"], series["notice"]) if series else ()

    def poll(self, t):
        c = self.active
        if not c or self.desk.visible()[1] != c:
            return
        # A pause stops new requests, but the quality label must still age. Only notify
        # the view when the label or the independently verified reference has changed.
        if c in self.cache and self.reference is not None:
            series, _ = self._series(self.cache[c], t, False)
            ref = self._reference(series)
            if ref != self.reference:
                self.reference = ref
                self.desk.b.send(timelineChanged50=c)
        if not self.paused and self.desk.b.core.config["auto"] and due(t):
            self._begin(t)

    def request(self, x):
        c = x.get("code")
        action = x.get("action", "view")
        if not market50.stock(c) or action not in ("view", "show", "refresh", "stop"):
            raise ValueError("请选择当前股票及分时操作")
        demo_mode = self.desk.simulated
        t = datetime.fromisoformat(demo.AS_OF) if demo_mode else timing.now()
        if demo_mode:
            if c not in self.desk.b.core.q:
                raise ValueError("示例库没有这只股票")
            p = shape(c, minute18.fetch(c, {}, [], "demo", t), t, True)
        else:
            if not self.desk.attached or self.active != c or self.desk.visible()[1] != c:
                raise ValueError("分时已切换，请重新打开")
            if action == "stop":
                self.stopped.add(c)
                self.desk.cancel(JOB)
                self.issue[c] = "已暂停分时刷新"
                self.desk.send()
            elif action in ("show", "refresh"):
                if action == "refresh":
                    self.stopped.discard(c)
                self._begin(t, manual=action == "refresh")
            p = self.cache.get(c)
        series = None
        error = ""
        if p:
            series, error = self._series(p, t, demo_mode)
            self.reference = self._reference(series)
        return dict(
            series=series,
            busy=JOB in self.desk.b.jobs and c == self.active,
            paused=self.paused,
            issue=error or self.issue.get(c, ""),
        )

    def receive(self, event, data):
        if event not in ("done", "error"):
            return
        c = self.active
        self.desk.b.jobs.pop(JOB, None)
        self.desk.progress.pop(JOB, None)
        previous = self.cache.get(c, {})
        if event == "error":
            self.issue[c] = "未取得有效分时，请核对网络和分钟行情源"
        elif data.get("code") != c or data["time"] > market50.stamp(timing.now()):
            self.issue[c] = "证券或时间不符，未采纳本次分时"
        elif previous.get("time", "") > data["time"]:
            self.issue[c] = "本次分时较旧，保留已有记录"
        elif previous.get("time") == data["time"] and previous["points"][-1][5] != data["points"][-1][5]:
            self.issue[c] = "同一分钟收盘价冲突，保留上次记录"
        else:
            self.cache[c] = data
            self.issue.pop(c, None)
        self.reference = None
        self.desk.send(timelineChanged50=c)
