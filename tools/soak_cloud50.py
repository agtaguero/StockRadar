"""Five continuous simulated trading days using the real desk, provider protocol and SQLite log.

Run with python -m tools.soak_cloud50. This is an offline reliability test,
not a model prediction test. The fake model selects five symbols from every batch.
"""

import json
import math
import statistics
import tempfile
import time
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import market_inputs as scout50
from radar.ai import providers as model29
from radar.ai import transport as transport29
from radar.app import core
from radar.backtest import five_sessions as session47
from radar.base import timing
from radar.market import industry_groups as sector50
from radar.market import inputs as research50
from radar.market import listings as listings50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.market.snapshots import dump, stamp
from radar.research import close_review as daily50
from radar.research import screen_inputs
from tests.unit.test_cloud50 import (
    DAY,
    SECRET,
    SYMBOLS,
    Controlled,
    at,
    decision,
    directory,
    frame,
    quote,
)


class Week:
    def __init__(self):
        self.t = at(DAY, "09:09:55")
        self.calls = 0
        self.scanned = 0
        self.decisions = 0
        self.largest = 0
        self.ticks = 0
        self.waits = []
        self.pagetime = []
        self.pagesize = []

    def directory(self, *args):
        return dict(
            directory(self.t),
            source=listings50.SOURCE,
            profiles={
                c: dict(
                    industry=sector50.CATEGORIES[i % len(sector50.CATEGORIES)][1], listed="2010-01-04"
                )
                for i, c in enumerate(SYMBOLS)
            },
        )

    def sweep(self, *args):
        data = dict(frame(self.t), source=listings50.SOURCE)
        data["started"] = stamp(max(at(str(self.t.date()), "09:30:00"), self.t - timedelta(seconds=40)))
        return data

    def quotes(self, codes):
        self.ticks += 1
        n = (self.t.hour * 60 + self.t.minute) * 60 + self.t.second
        for c in codes:
            price = 10
            if self.t.hour < 15:
                price = round(10 + 0.20 * math.sin(n / 2800 + int(c[-4:]) * 0.012 + self.t.day), 2)
            yield quote(self.t, c, price, volume=100_000_000 + 300 * n)

    def extras(self, path, codes, t, token, post):
        return {
            c: dict(
                roe=11.5,
                debt=52.3,
                profitGrowth=4.2,
                reportDay="2026-09-30",
                pct20=2.15,
                volRatio=1.4,
                drawdown60=-0.9,
                pct5=2,
                ma20=9.92,
            )
            for c in codes
        }

    def reply(self, address, key, payload, cancel):
        assert key == SECRET and SECRET not in dump(payload)
        assert session47.window(self.t) == "live"
        system, user = payload["messages"]
        data = json.loads(user["content"])
        self.largest = max(self.largest, len(user["content"]))
        self.calls += 1
        if system["content"] == decision_protocol.SCOUT:
            assert len(data["industries"]) == len(sector50.CATEGORIES)
            assert sum(g["count"] for g in data["industries"].values()) == len(SYMBOLS)
            assert all(v[-1] == 0 and v[-2] in data["industries"] for v in data["rows"])
            self.scanned += len(data["rows"])
            answer = dict(
                view="仅供负载验证",
                picks=[
                    dict(code=r[0], why="验证全批次信号与证据", basis=["price", "pct", "industryGap"])
                    for r in data["rows"][-data["limit"] :]
                ],
            )
        else:
            assert sum("sinceScanPct" in r for r in data["rows"]) == 45
            self.decisions += 1
            held = data["positions"]
            rows = {q["code"] for q in data["rows"]}
            exits = [c for c, p in held.items() if p["sellable"] and c in rows]
            if exits:
                orders = [decision(c, "sell", 0)["orders"][0] for c in exits[:5]]
            elif not held:
                orders = [decision(c)["orders"][0] for c in sorted(rows)[-5:]]
            else:
                orders = []
            answer = decision(orders=orders, next=9, rescan=False)
        return dict(
            choices=[dict(finish_reason="stop", message=dict(role="assistant", content=dump(answer)))],
            usage=dict(prompt_tokens=30000, completion_tokens=500),
        )

    def close_review(self, core, desk, path, day):
        done = at(day, "15:00:10")
        snapshot = dict(frame(done), phase=timing.CLOSED)
        start = time.perf_counter()
        r, got, extra = daily50.calculate(
            path / "live.sqlite3", snapshot, core.config, self.t, False, False, Event(), lambda msg: None
        )
        write = time.perf_counter()
        daily50.record(core.db.connection, r, got, contrasts=extra["contrasts"])
        after = time.perf_counter()
        item = desk.page()["contrasts"]["rows"][-1]
        assert item["total"] == item["matched"] == len(SYMBOLS)
        assert item["selected"] == item["parts"] * screen_inputs.SHORTLIST
        assert item["day"] == day and item["difference"] == 0 and item["wins"] == 0
        print(
            day,
            "close_calc_ms",
            round(1000 * (write - start), 2),
            "save_ms",
            round(1000 * (after - write), 2),
            "selections",
            item["selected"],
            flush=True,
        )

    def fixtures(self, ctx):
        for mod, k, v in (
            (model29, "time", SimpleNamespace(monotonic=lambda: self.t.timestamp())),
            (timing, "now", lambda: self.t),
            (market50, "discover", self.directory),
            (market50, "fetch", self.sweep),
            (feeds, "fetch_quotes", lambda codes, **kw: list(self.quotes(codes))),
            (feeds, "get_text", self.fail_network),
            (scout50, "supplement", self.extras),
            (scout50, "prepare", lambda *args: []),
            (scout50, "histories", self.fail_network),
            (research50, "enrich", self.fail_network),
            (transport29, "chat", self.reply),
        ):
            ctx.enter_context(patch.object(mod, k, v))

    def run(self, path):
        path.joinpath("mode").write_text("live")
        a = core.Core(path)
        a.db.configure({"dailyBackup": False, "auto": False})
        with ExitStack() as ctx:
            ctx.callback(a.db.close)
            self.fixtures(ctx)
            b = Controlled(a)
            d = b.d
            d.models.request(
                "saveModel29",
                dict(provider="openai", model="gpt-4o-mini", enabled=True, cloud=True, key=SECRET),
            )
            ticket = d.request("previewCloud50", {})
            d.request("authorizeCloud50", dict(check=ticket["check"], confirm=True, costs=True))
            times = 0
            for day in ticket["dates"]:
                self.t = at(day, "09:10:00")
                while self.t <= at(day, "15:06:00"):
                    times += 1
                    started = time.perf_counter()
                    d.poll(self.t)
                    self.waits.append(1000 * (time.perf_counter() - started))
                    b.drain()
                    assert not b.errors, b.errors
                    if times % 60 == 0:
                        started = time.perf_counter()
                        view = d.page()
                        self.pagesize.append(len(dump(view).encode()))
                        self.pagetime.append(1000 * (time.perf_counter() - started))
                    self.t += timedelta(seconds=5)
                s = audit50.read(a.db.connection)
                daily = s["daily"][-1]
                self.close_review(a, d, path, day)
                print(
                    day,
                    {
                        k: daily[k]
                        for k in (
                            "frames",
                            "calls",
                            "maxSeen",
                            "decisions",
                            "buys",
                            "sells",
                            "gaps",
                            "errors",
                            "notes",
                        )
                    },
                    flush=True,
                )
                assert daily["day"] == day and daily["maxSeen"] == len(SYMBOLS)
                assert not daily["notes"] and not daily["gaps"] and not daily["errors"]
                assert not daily["rejected"] and daily["calls"] <= pilot50.DEFAULTS["requests"]
                assert daily["reports"] == daily["calls"]
                impact = daily["impact"]
                assert not impact["issue"] and not impact["estimate"]
                assert impact["count"] == daily["buys"] + daily["sells"]
                assert impact["baseline"] + impact["net"] == daily["equity"]
                assert impact["carry"] + impact["net"] == daily["change"]
                assert sum(r["net"] for r in impact["rows"]) == impact["net"]
                assert all(r["sampleSource"] and r["close"]["source"] for r in impact["rows"])
                assert daily["buys"] == 5 and daily["sells"] == (0 if day == DAY else 5)
                assert (
                    not daily["choice"]["other"]["count"]
                    or daily["choice"]["other"]["total"] == daily["choice"]["other"]["count"]
                )
            stmt = paper50.summary(s)
            summary = d.page()["session"]["impact"]
            assert summary == s["weekly"]["impact"]
            assert summary["valid"] == summary["active"] == 5
            assert summary["count"] == 45
            assert summary["net"] + sum(d["impact"]["carry"] for d in s["daily"]) == stmt["pnl"]
            print("daily impact", summary, flush=True)
            assert d.page()["contrasts"]["days"] == 5
            assert d.page({"curve": False})["session"]["trace"] is None
            chart = d.page({"curve": True})["session"]["trace"]
            assert len(chart["points"]) > 1000 and not chart["legacy"]
            assert chart["points"][-1][2] == stmt["equity"]
            assert chart["worst"]["rate"] == stmt["drawdown"]
            assert sum(len(v) for v in chart["links"].values()) == stmt["count"]
            assert {p[1][:10] for p in chart["points"]} == set(ticket["dates"])
            print("chart marks", len(chart["points"]), "execution groups", len(chart["links"]))
            assert not d.auth and not b.jobs and s["status"] == "finished"
            assert self.scanned == len(SYMBOLS) * 5
            assert s["weekly"]["totals"]["calls"] == self.calls
            assert s["weekly"]["totals"]["decisions"] == self.decisions
            assert s["weekly"]["totals"]["inputTokens"] == 30000 * self.calls
            assert len(s["weekly"]["paths"]) == 25
            assert "5 / 5 日" in s["weekly"]["checks"][0]["answer"]
            assert stmt["excess"] is not None and not stmt["comparisonIssue"]
            assert all(not day["comparisonIssue"] for day in s["daily"])
            assert sum(r["net"] for r in s["weekly"]["paths"]) == stmt["pnl"]
            cash = 100000 * 100
            entries = {}
            for tr in s["book"]["trades"]:
                assert tr["time"] > tr["decided"] >= tr["sample"] and len(tr["evidence"]) >= 2
                if tr["side"] == "买入":
                    assert tr["code"] not in entries
                    entries[tr["code"]] = tr
                else:
                    opened = entries.pop(tr["code"])
                    assert tr["time"][:10] > opened["time"][:10]
                    assert tr["pnl"] == opened["cashFlow"] + tr["cashFlow"]
                cash += tr["cashFlow"]
                assert cash == tr["cash"] and cash >= 0
            assert (
                cash + sum(h["qty"] * h["mark"] for h in s["book"]["holdings"].values())
                == stmt["equity"]
            )
            assert audit50.journal(a.db.connection, 1, category="calls")["total"] == self.calls
            for r in a.db.connection.execute("SELECT body FROM evidence50"):
                assert SECRET not in r[0]
            print(
                "polls",
                times,
                "quotes",
                self.ticks,
                "model_calls",
                self.calls,
                "decisions",
                self.decisions,
                "trades",
                stmt["count"],
                "largest_prompt_chars",
                self.largest,
                "max_view_bytes",
                max(self.pagesize),
            )
            for name, m in (("poll", self.waits), ("page", self.pagetime)):
                print(
                    name,
                    "ms p50 %.2f p95 %.2f max %.2f"
                    % (statistics.median(m), statistics.quantiles(m, n=20)[18], max(m)),
                )
            print("db_bytes", sum(x.stat().st_size for x in path.glob("live.sqlite3*")))

    def fail_network(self, *args, **kwargs):
        raise AssertionError("unexpected network attempt")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        Week().run(Path(tmp))
