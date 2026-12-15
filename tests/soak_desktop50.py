"""Optional whole-session Qt test. No accounts, external HTTP or existing app files.

QT_QPA_PLATFORM=offscreen PYTHONPATH=. python tests/soak_desktop50.py
The default uses real time from 09:10 until 15:10 (six elapsed hours).
Use --speed 24 for a roughly fifteen-minute engineering check. Accelerated runs
keep the real Qt thread, worker pool and widget but scale polling and feed delays.
"""

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
import traceback
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from desktop_kit import Core, QApplication, QTimer, Window
from opening_samples461 import wire
from soak_cloud50 import Week
from test_cloud50 import DAY, SECRET, SYMBOLS, at, directory, frame
from test_daily50 import report, series

import main
from radar import (
    audit50,
    cloud50,
    core,
    feeds,
    flow50,
    market50,
    model29,
    research50,
    scout50,
    timing,
    transport29,
    work50,
)

START = at(hms="09:10:00")
END = at(hms="15:10:00")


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


class Trial:
    def __init__(self, speed):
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

    def elapsed(self):
        return (time.monotonic() - self.start) * self.speed if self.start else 0

    def now(self):
        return START + timedelta(seconds=self.elapsed())

    def delay(self, seconds):
        time.sleep(seconds / self.speed)

    def quote_wire(self, url):
        if url.startswith(feeds._QUOTES[0]):
            t = self.now()
            return "".join(
                wire(s, t.strftime("%H:%M:%S"), matched=t.minute >= 25, prev="10.00")
                for s in url.split("=")[-1].split(",")
            )
        self.outside.append("HTTP")
        raise AssertionError("unexpected network")

    def prices(self, codes, t):
        batch = Week()
        batch.t = t
        data = list(batch.quotes(codes))
        if t.hour >= 15:
            for row in data:
                row.update(price=10.3, high=10.35, low=9.8, time=DAY + " 15:00:00")
        return data

    def sweep(self, catalogue, token, progress, preview=None):
        started = market50.stamp(self.now())
        for i in range(4):
            if token.wait(10 / self.speed):
                raise InterruptedError
            progress(f"离线压力测试 · {i + 1}/4")
        t = self.now()
        result = frame(t)
        result.update(
            started=started,
            phase=timing.phase(t),
            quotes={q["code"]: q for q in self.prices([*SYMBOLS, *market50.BENCHMARKS], t)},
        )
        return result

    def discover(self, previous, local, token, progress):
        if token.wait(35 / self.speed):
            raise InterruptedError
        return directory(self.now())

    def reply(self, address, key, payload, cancel):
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

        for m in (main, core, feeds, timing):
            stack.enter_context(patch.object(m, "now", self.now))
        for m, k, fn in (
            (model29, "time", SimpleNamespace(monotonic=self.elapsed)),
            (market50, "discover", self.discover),
            (market50, "fetch", self.sweep),
            (feeds, "fetch_quotes", lookup),
            (feeds, "fetch_history", lambda c, *a, **kw: series(c, 110)),
            (feeds, "fetch_intraday", lambda c: []),
            (feeds, "_get", self.quote_wire),
            (flow50, "_batch", lambda codes: []),
            (research50, "period_reports", lambda *args: []),
            (scout50, "supplement", self.model.extras),
            (scout50, "prepare", lambda *args: []),
            (research50, "enrich", lambda codes, *a, **kw: {c: report(c) for c in codes}),
            (transport29, "chat", self.reply),
        ):
            stack.enter_context(patch.object(m, k, fn))
        stack.enter_context(patch("socket.create_connection", self.model.fail_network))

    def launch(self):
        b = self.win.bridge
        self.start = time.monotonic()
        self.desk = b.plus.desks[cloud50]
        self.work = b.plus.desks[work50]
        self.work.request("schedule50", dict(enabled=True, network=True))
        self.desk.models.request(
            "saveModel29",
            dict(provider="openai", model="gpt-4o-mini", enabled=True, cloud=True, key=SECRET),
        )
        ticket = self.desk.request("previewCloud50", {})
        self.desk.request("authorizeCloud50", dict(check=ticket["check"], confirm=True, costs=True))
        b.timer.start(round(5000 / self.speed))
        print("start", self.now(), "x", self.speed, flush=True)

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
        assert session["status"] == "running", session["message"]
        if self.now() < END:
            return
        assert not self.outside, self.outside
        assert self.pages >= {"home", "cloud50", "market50"} and self.pings > 10
        assert len(session["daily"]) == 1, session["message"]
        day = session["daily"][0]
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
        assert day["day"] == DAY and not (day["errors"] or day["gaps"] or day["rejected"])
        assert day["buys"] == 5 and self.model.scanned == day["maxSeen"] == len(SYMBOLS)
        assert 20 <= day["calls"] == day["reports"] == self.model.calls <= 36
        assert self.work.card["day"] == DAY and self.work.card["n"] >= len(SYMBOLS)
        assert self.work.plan["status"] == "done" and self.paused
        assert not self.problem, self.problem
        self.success = True
        self.win.quit()

    def probe(self):
        if self.win.quitting:
            return
        if self.start is None:
            if self.win.bridge.ready:
                self.launch()
            return
        elapsed = self.elapsed()
        mark = int(elapsed // 900)
        if self.mark != mark or self.now() >= END:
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
            """(target=>{
              if(!window.RadarUI||!RadarUI.state())return 'switch';
              if(RadarUI.here()!==target){
                window.srProbe=null; RadarUI.navigate(target);return 'switch';
              }
              const body=document.querySelector('main');
              if(!body||body.scrollWidth>body.clientWidth+2)return 'overflow';
              const input=document.querySelector('#home-position-search,[name="search50"]');
              if(input){
                if(!window.srProbe){
                  input.focus(); input.value='模拟';input.dispatchEvent(new Event('input',{bubbles:true}));
                  window.srProbe=input;
                }
                if(input!==window.srProbe||input.value!=='模拟')return 'lost input on '+target;
              }
              return 'ok';
            })("""
            + json.dumps(tab)
            + ")",
            done,
        )

    def run(self, home):
        for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "STOCKRADAR_HOME"):
            os.environ[key] = str(home)
        home.joinpath("mode").write_text("live")
        with ExitStack() as stack:
            self.fake_services(stack)
            init = Core(home)
            init.db.configure(dict(dailyBackup=False, auto=True, tray=False, desktop=False))
            init.db.close()
            app = QApplication([])
            poll = main.Bridge.poll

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
            stack.enter_context(patch.object(main.Bridge, "poll", timed))
            self.win = Window(home)
            self.win.bridge.timer.stop()
            self.win.updater.timer.stop()
            self.win.resize(1280, 800)
            self.win.show()
            timer = QTimer(self.win)
            timer.timeout.connect(self.probe)
            timer.start(max(500, round(5000 / self.speed)))
            QTimer.singleShot(round(21600000 / self.speed) + 50000, self.win.quit)
            app.exec()
            assert self.success and not self.problem, self.problem or "session did not complete"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speed", type=int, default=1, choices=range(1, 61))
    with tempfile.TemporaryDirectory() as tmp:
        Trial(parser.parse_args().speed).run(Path(tmp))
