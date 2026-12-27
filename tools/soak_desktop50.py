"""Optional whole-session Qt test. No accounts, external HTTP or existing app files.

QT_QPA_PLATFORM=offscreen python -m tools.soak_desktop50
The default uses real time from 09:10 until 15:10 (six elapsed hours).
Use --speed 24 for a roughly fifteen-minute engineering check. Accelerated runs
keep the real Qt thread, worker pool and widget but scale polling and feed delays.
Add --days 5 to cover Monday to Friday. Non-trading nights are skipped.
Use --new-year instead of --days to run the five sessions across New Year 2027.
Add --lists to exercise the watchlist, holdings and personal close alongside the model.
Add --encrypted to simulate regular user activity in a temporary encrypted profile
and verify the account and archived reports after closing and unlocking it again.
"""

import argparse
import hashlib
import json
import os
import secrets
import statistics
import sys
import tempfile
import time
import traceback
from contextlib import ExitStack, closing
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import market_inputs as scout50
from radar.ai import providers as model29
from radar.ai import selection_exercise as picklesson50
from radar.ai import session_controller as cloud50
from radar.ai import transport as transport29
from radar.app import core, web_bridge, workspace_jobs
from radar.app import market_desk as work50
from radar.app import vault as vault41
from radar.base import database as sql41
from radar.base import sessions as trading
from radar.base import timing
from radar.market import flow_evidence as flow50
from radar.market import inputs as research50
from radar.market import listings as listings50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.research import close_review as daily50
from tests.support.desktop_kit import Core, QApplication, QTimer, Window
from tests.support.opening_samples461 import wire
from tests.unit.test_cloud50 import SECRET, SYMBOLS, at, frame
from tests.unit.test_daily50 import report, series
from tools.soak_cloud50 import Week

START = at(hms="09:10:00")
# Keep these independent of the calendar under test, including the Jan 1 closure.
NEW_YEAR = ("2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04")
NOTE = "SR-LIST-CHECK-PERSONAL-ONLY"


def revisit(desk, session):
    """At settlement, use only frozen quotes to practice on the week's actual inputs."""
    db = desk.db
    prior = db.total_changes
    q = desk.request(picklesson50.OP, dict(id=session["id"]))
    assert q["total"] == 5 and not q["skipped"]
    sizes = []
    for i, day in enumerate(session["daily"]):
        choice = day["choice"]
        assert (
            not q["example"] and q["step"] == i + 1 and not {"day", "now", "number", "scores"} & q.keys()
        )
        assert all(not {"code", "name", "buy", "close", "rate"} & row.keys() for row in q["rows"])
        sizes.append(len(q["rows"]))
        assert sizes[-1] == choice["buy"]["total"] + choice["other"]["total"] >= 35
        best = max(range(sizes[-1]), key=lambda j: q["rows"][j]["pct"])
        a = desk.request(picklesson50.OP, dict(ticket=q["ticket"], selected=[best], skip=False))
        assert a["number"] == choice["number"] and a["day"] == day["day"]
        assert [r["given"] for r in a["rows"]] == q["rows"]
        assert all(not r["buy"] or len(r["facts"]) >= 2 for r in a["rows"])
        point = a["scores"][-1]
        assert point["model"]["mean"] == choice["buy"]["rate"]
        assert point["mine"]["mean"] == round(a["rows"][best]["rate"], 4)
        assert point["common"] == int(a["rows"][best]["buy"])
        if i < 4:
            q = desk.request(picklesson50.OP, dict(ticket=q["ticket"], next=True))
    desk.request(picklesson50.OP, dict(ticket=q["ticket"], close=True))
    assert db.total_changes == prior and not desk.lesson.rounds and not desk.auth
    print("verified anonymous practice", sizes, "comparable", a["comparable"], flush=True)


def memory(pid):
    try:
        data = Path(f"/proc/{pid}/status").read_text()
        return int(data.split("VmRSS:")[1].split()[0]) // 1024
    except (OSError, IndexError):
        return None


def ms(values):
    if len(values) < 2:
        return "-"
    return [
        round(v, 2)
        for v in (
            statistics.median(values),
            statistics.quantiles(values, n=20, method="inclusive")[18],
            max(values),
        )
    ]


def archive_digest(db):
    s = audit50.read(db)
    h = hashlib.sha256()
    for key in ("book", "daily", "weekly"):
        h.update(json.dumps(s[key], sort_keys=True, allow_nan=False).encode())
    for row in db.execute("SELECT day,revision,digest,body FROM closes50 ORDER BY day,revision"):
        h.update(json.dumps(tuple(row)).encode())
    for row in db.execute("SELECT id,kind,body FROM evidence50 ORDER BY id"):
        # Closing the window during an unfinished week may append a pause.
        if row[1] in ("decision", "fill", "call", "request", "scan", "close", "coverage"):
            h.update(json.dumps(tuple(row)).encode())
    return h.digest()


def reopen(home, secret, expected):
    path = home / "live.sqlite3"
    sql41.activate(None)
    assert sql41.protected(home)
    with path.open("rb") as source:
        assert source.read(16) != b"SQLite format 3\x00"
    vault41.unlock(home, secret)
    try:
        with closing(sql41.connect(str(path))) as db:
            assert db.execute("PRAGMA cipher_version").fetchone()[0]
            assert not db.execute("PRAGMA cipher_integrity_check").fetchall()
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            assert archive_digest(db) == expected
            assert audit50.read(db)["status"] in ("paused", "finished")
            print("encrypted reopen verified", audit50.read(db)["status"], flush=True)
    finally:
        sql41.activate(None)


class Trial:
    input_term = "模拟"
    expected_errors = 0
    missing_bills = 0

    def __init__(self, speed, days=1, *, new_year=False):
        if new_year:
            self.starts = [at(day, "09:10:00") for day in NEW_YEAR]
        else:
            self.starts = [START + timedelta(days=i) for i in range(days)]
        self.days = len(self.starts)
        self.plan = dict(strictCoverage=1)
        # A 60x fast-forward leaves only five real seconds between the scheduled
        # review and the end. Network delays scale, but SQLite, parsing and Qt do
        # not. Keep at least 18 seconds for the full review before skipping night.
        extra = max(0, 18 * speed - 300)
        self.period = 21600 + extra
        self.end = self.starts[-1] + timedelta(seconds=self.period)
        self.speed = speed
        self.start = None
        self.model = Week()
        self.polls = []
        self.responses = []
        self.pages = set()
        self.mark = -1
        self.hidden = False
        self.pending = False
        self.pings = 0
        self.outside = []
        self.problem = ""
        self.success = False
        self.paused = False
        self.lists = False
        self.list_days = {}

    def elapsed(self):
        return (time.monotonic() - self.start) * self.speed if self.start else 0

    def now(self):
        elapsed = self.elapsed()
        index = min(int(elapsed // self.period), self.days - 1)
        return self.starts[index] + timedelta(seconds=elapsed - index * self.period)

    def delay(self, seconds):
        time.sleep(seconds / self.speed)

    def quote_wire(self, url):
        if url.startswith(feeds._QUOTES[0]):
            t = self.now()
            return "".join(
                wire(s, t.strftime("%H:%M:%S"), matched=t.minute >= 25, prev="10.00").replace(
                    "20261214", t.strftime("%Y%m%d")
                )
                for s in url.split("=")[-1].split(",")
            )
        self.outside.append("HTTP")
        raise AssertionError("unexpected network")

    def prices(self, codes, t):
        batch = Week()
        batch.t = t
        data = list(batch.quotes(codes))
        for row in data:
            row.update(high=10.35, low=9.75, amount=10 * row["volume"])
            if t.hour >= 15:
                row.update(price=10, time=str(t.date()) + " 15:00:00")
        return data

    def history(self, c, *args, **kw):
        rows = series(c, 110)
        day = self.now().date()
        if self.now().hour < 15:
            day = trading.previous_session(day)
        for bar in reversed(rows):
            bar["date"] = str(day)
            if day >= self.starts[0].date():
                bar.update(open=10, close=10, high=10.35, low=9.75)
            day = trading.previous_session(day)
        return rows

    def sweep(self, catalogue, token, progress, preview=None):
        started = market50.stamp(self.now())
        for i in range(4):
            if token.wait(10 / self.speed):
                raise InterruptedError
            progress(f"离线压力测试 · {i + 1}/4")
        t = self.now()
        result = frame(t)
        result.update(
            source=listings50.SOURCE,
            started=started,
            phase=timing.phase(t),
            quotes={q["code"]: q for q in self.prices([*SYMBOLS, *market50.BENCHMARKS], t)},
        )
        # Keep the initial comparison neutral, then let subsequent quotes vary.
        for q in result["quotes"].values():
            q["price"] = 10.0
        return result

    def discover(self, previous, local, token, progress):
        if token.wait(35 / self.speed):
            raise InterruptedError
        fixture = Week()
        fixture.t = self.now()
        return fixture.directory()

    def reply(self, address, key, payload, cancel):
        if self.lists:
            assert NOTE not in json.dumps(payload, ensure_ascii=False)
        self.model.t = self.now()
        result = self.model.reply(address, key, payload, cancel)
        self.delay(2 + self.model.calls % 7)
        return result

    def fake_services(self, stack):
        original = feeds.fetch_quotes

        def lookup(codes, **kw):
            self.delay(0.8 if len(codes) < 20 else 1.45)
            if kw.get("preview") is not None:
                return original(codes, **kw)
            return self.prices(codes, self.now())

        for m in (web_bridge, core, feeds, timing):
            stack.enter_context(patch.object(m, "now", self.now))
        for m, k, fn in (
            (model29, "time", SimpleNamespace(monotonic=self.elapsed)),
            (market50, "discover", self.discover),
            (market50, "fetch", self.sweep),
            (feeds, "fetch_quotes", lookup),
            (feeds, "fetch_history", self.history),
            (feeds, "fetch_intraday", lambda c: []),
            (feeds, "get_text", self.quote_wire),
            (flow50, "_batch", lambda codes: []),
            (research50, "period_reports", lambda *args: []),
            (scout50, "supplement", self.model.extras),
            (scout50, "prepare", lambda *args: []),
            (research50, "enrich", lambda codes, *a, **kw: {c: report(c) for c in codes}),
            (transport29, "chat", self.reply),
        ):
            stack.enter_context(patch.object(m, k, fn))
        stack.enter_context(patch("socket.create_connection", self.model.fail_network))

    def configure_model(self):
        self.desk.models.request(
            "saveModel29",
            dict(provider="openai", model="gpt-6-luna", enabled=True, cloud=True, key=SECRET),
        )

    def launch(self):
        b = self.win.bridge
        self.start = time.monotonic()
        self.desk = b.plus.desks[cloud50]
        self.work = b.plus.desks[work50]
        if self.lists:
            self.prepare_lists(b)
        self.work.request("schedule50", dict(enabled=True, network=True))
        self.work.request("visibleRate50", dict(seconds=5))
        self.configure_model()
        ticket = self.desk.request("previewCloud50", dict(config=self.plan))
        self.desk.request("authorizeCloud50", dict(check=ticket["check"], confirm=True, costs=True))
        dates = audit50.read(self.desk.db)["dates"][: self.days]
        assert dates == [str(t.date()) for t in self.starts], dates
        print("verified planned dates", dates, flush=True)
        b.timer.start(round(5000 / self.speed))
        print("start", self.now(), "x", self.speed, flush=True)

    def prepare_lists(self, bridge):
        db = bridge.core.db
        for c in SYMBOLS[-65:]:
            db.watch(c, "自选", NOTE)
        for c in SYMBOLS[-6:]:
            db.position(c, 9.28, 100, stamp="2026-12-11 14:15:00")
        bridge.send(state=bridge.snapshot())
        receive = self.work.receive

        def observe(name, event, arg, token):
            kind = self.work.personal_page
            wanted = self.work.visible()[0] if name == workspace_jobs.VIEW and kind else []
            result = receive(name, event, arg, token)
            if event == "done" and wanted:
                now = self.now()
                if all(market50.current(self.work.prices.get(c, {}), now) for c in wanted):
                    day = self.list_days.setdefault(str(now.date()), {"star": 0, "wallet": 0})
                    day[kind] += 1
            return result

        self.work.receive = observe

    def verify_lists(self, session):
        print("list refreshes", self.list_days, flush=True)
        assert self.pages >= {"star", "wallet"} and len(self.list_days) == self.days
        assert NOTE not in json.dumps(session, ensure_ascii=False)
        for day, seen in self.list_days.items():
            assert min(seen.values()) > 0, (day, seen)
            report = daily50.page(self.desk.db, {"day": day})["report"]
            account = report["personal"]
            assert report["day"] == day and account["watchN"] == account["watchPriced"] == 65
            assert account["count"] == 6 and not account["missingN"]
            for r in account["holdings"]:
                assert (r["cost"], r["qty"]) == (9.28, 100)
                assert round(r["value"], 2) == round(r["qty"] * r["price"], 2)

    def check(self):
        session = audit50.read(self.desk.db)
        print(
            self.now(),
            "calls",
            self.model.calls,
            "decisions",
            self.model.decisions,
            "scanned",
            self.model.scanned,
            "trades",
            len(session["book"]["trades"]),
            "status",
            session["status"],
            "polls",
            len(self.polls),
            "poll ms",
            ms(self.polls),
            "JS ms",
            ms(self.responses),
            "MiB host/render",
            memory(os.getpid()),
            memory(self.win.view.page().renderProcessPid()),
            "close",
            self.work.card.get("n"),
            "schedule",
            self.work.plan.get("status"),
            "views",
            sorted(self.pages),
            "hidden",
            self.hidden,
            flush=True,
        )
        assert session["status"] in ("running", "finished"), session["message"]
        assert session["status"] == "running" or len(session["daily"]) == 5
        if self.now() < self.end:
            return
        assert not self.outside, self.outside
        assert self.pages >= {"home", "cloud50", "market50"} and self.pings > 10
        assert len(session["daily"]) == self.days, session["message"]
        if self.lists:
            self.verify_lists(session)
        day = session["daily"][-1]
        print(
            "summary",
            {
                k: day[k]
                for k in (
                    "day",
                    "maxSeen",
                    "buys",
                    "calls",
                    "gaps",
                    "notes",
                    "errors",
                    "decisions",
                    "reports",
                    "rejected",
                )
            },
            flush=True,
        )
        for i, item in enumerate(session["daily"]):
            assert item["day"] == session["dates"][i]
            assert not (item["gaps"] or item["rejected"]), item["notes"]
            assert item["errors"] == self.expected_errors, item["notes"]
            assert item["buys"] == 5 and item["sells"] == (5 if i else 0)
            assert 20 <= item["calls"] == item["reports"] + self.missing_bills <= 36
            assert item["maxSeen"] == len(SYMBOLS)
            covered = self.desk.db.execute(
                "SELECT max(n) FROM closes50 WHERE day=?", (item["day"],)
            ).fetchone()[0]
            assert covered and covered >= len(SYMBOLS), (item["day"], covered, self.work.plan)
        assert self.model.scanned == len(SYMBOLS) * self.days
        assert self.model.calls == sum(x["calls"] for x in session["daily"])
        assert bool(session["weekly"]) == (self.days == 5)
        if session["weekly"]:
            assert session["status"] == "finished" and self.desk.auth is None
            assert len(session["book"]["trades"]) == 45 and not session["pending"]
            assert len(self.desk.page()["contrasts"]["rows"]) == 5
            revisit(self.desk, session)
        assert self.work.card["day"] == day["day"] and self.work.card["n"] >= len(SYMBOLS)
        assert self.work.plan["status"] == "done" and self.paused
        assert not self.problem, self.problem
        if self.encrypted:
            assert sql41.active() and not self.win.guard.locked
            self.digest = archive_digest(self.desk.db)
        self.success = True
        self.win.quit()

    def probe(self):
        if self.win.quitting:
            return
        if self.encrypted and time.monotonic() - self.last_activity >= 300:
            # Synthetic activity only in this isolated test. Idle locking is tested separately.
            assert not self.win.guard.locked and self.win.guard.timeout == 15
            self.win.guard.touch()
            self.last_activity = time.monotonic()
        if self.start is None:
            if self.win.bridge.ready:
                self.launch()
            return
        elapsed = self.elapsed()
        mark = int(elapsed // 900)
        if self.mark != mark or self.now() >= self.end:
            self.mark = mark
            self.check()
            if self.success:
                return
        hm = self.now().strftime("%H:%M")
        hidden = "11:45" <= hm < "13:22"
        if hidden != self.hidden:
            self.hidden = hidden
            if hidden:
                self.paused = True
                self.win.hide()
            else:
                self.win.restore()
        if hidden or self.pending:
            return
        tab = "home"
        if "09:41" <= hm < "10:32" or "14:10" <= hm < "15:02":
            tab = "cloud50"
        elif "10:32" <= hm < "11:32":
            tab = "market50"
        elif self.lists and "13:35" <= hm < "13:51":
            tab = "star" if hm < "13:43" else "wallet"
        self.pending = True
        sent = time.perf_counter()

        def done(value):
            if self.win.quitting:
                return
            self.responses.append((time.perf_counter() - sent) * 1000)
            self.pending = False
            if value == "ok":
                self.pages.add(tab)
                self.pings += 1
            elif value != "switch":
                self.problem = str(value)
                print("view failed", hm, self.problem, flush=True)

        self.win.view.page().runJavaScript(
            """((target,term)=>{
              if(!window.RadarUI||!RadarUI.state())return 'switch';
              if(RadarUI.here()!==target){
                window.srProbe=null; RadarUI.navigate(target);return 'switch';
              }
              const body=document.querySelector('main');
              if(!body||body.scrollWidth>body.clientWidth+2)return 'overflow';
              const input=document.querySelector('#s51watch,#home-position-search,[name="search50"],#termPersonal50');
              if(input){
                if(!window.srProbe){
                  input.focus(); input.value=term;input.dispatchEvent(new Event('input',{bubbles:true}));
                  window.srProbe=input;
                }
                if(input!==window.srProbe||input.value!==term)return 'lost input on '+target;
              }
              return 'ok';
            })("""
            + json.dumps(tab)
            + ","
            + json.dumps("" if tab in ("star", "wallet") else self.input_term)
            + ")",
            done,
        )

    def run(self, home, *, encrypted=False):
        self.encrypted = encrypted
        if encrypted:
            assert not any(home.iterdir()) and not sql41.active()
        for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "STOCKRADAR_HOME"):
            os.environ[key] = str(home)
        home.joinpath("mode").write_text("live")
        with ExitStack() as stack:
            self.fake_services(stack)
            init = Core(home)
            init.db.configure(dict(dailyBackup=False, auto=True, tray=False, desktop=False))
            init.db.close()
            if encrypted:
                secret = secrets.token_urlsafe(36)
                vault41.transition(home, secret, enable=True)
                vault41.unlock(home, secret)
                self.last_activity = time.monotonic()
                print("encrypted temporary profile", flush=True)
            app = QApplication([])
            poll = web_bridge.Bridge.poll

            def timed(b):
                before = time.perf_counter()
                poll(b)
                self.polls.append(1000 * (time.perf_counter() - before))

            def problem(*args):
                self.problem = "".join(traceback.format_exception(*args))
                print(self.problem, flush=True)
                if hasattr(self, "win"):
                    self.win.quit()

            stack.enter_context(patch.object(sys, "excepthook", problem))
            stack.enter_context(patch.object(web_bridge.Bridge, "poll", timed))
            self.win = Window(home)
            self.win.bridge.timer.stop()
            self.win.updater.timer.stop()
            self.win.resize(1280, 800)
            self.win.show()
            timer = QTimer(self.win)
            timer.timeout.connect(self.probe)
            timer.start(max(500, round(5000 / self.speed)))
            QTimer.singleShot(round(self.days * self.period * 1000 / self.speed) + 50000, self.win.quit)
            app.exec()
            assert self.success and not self.problem, self.problem or "session did not complete"
            if encrypted:
                reopen(home, secret, self.digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speed", type=int, default=1, choices=range(1, 61))
    period = parser.add_mutually_exclusive_group()
    period.add_argument("--days", type=int, default=1, choices=(1, 2, 5))
    period.add_argument("--new-year", action="store_true", help="Dec 28, 2026 to Jan 4, 2027")
    parser.add_argument("--encrypted", action="store_true")
    parser.add_argument("--lists", action="store_true")
    args = parser.parse_args()
    trial = Trial(args.speed, args.days, new_year=args.new_year)
    trial.lists = args.lists
    with tempfile.TemporaryDirectory() as tmp:
        trial.run(Path(tmp), encrypted=args.encrypted)
