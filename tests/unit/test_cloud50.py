"""No network, credentials or model billing. Exercise the real scheduling and transport contract."""

import json
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from queue import SimpleQueue
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import (
    audit,
    cloud_engine,
    cloud_jobs,
    cloud_results,
    decision_inputs,
    decision_protocol,
    market_inputs,
    providers,
    session_controller,
    transport,
)
from radar.app import core
from radar.base import timing, usage
from radar.market import inputs, snapshots
from radar.market import quotes as feeds
from radar.market.snapshots import INDEX, dump, stamp
from radar.research import screen_inputs

SYMBOLS = [f"{n:06d}" for n in range(1, 4000)] + [str(n) for n in range(600000, 601211)]
FIRST, LAST = SYMBOLS[0], SYMBOLS[-1]
DAY = "2026-12-14"
SECRET = "fixture-session-credential"
PRIVATE = "用户私有备注"


def at(day=DAY, hms="09:31:10"):
    return datetime.fromisoformat(day + " " + hms)


def quote(t, code=FIRST, price=10, prev=10, **overrides):
    return dict(
        dict(
            code=code,
            name="模拟甲",
            price=price,
            prev=prev,
            open=prev,
            high=max(prev, price),
            low=min(prev, price),
            volume=1_500_000,
            amount=16_000_000,
            turnoverPct=0.98,
            capYi=240,
            pbHint=1.06,
            peHint=21.6,
            source="腾讯证券",
            time=stamp(t),
        ),
        **overrides,
    )


def directory(t):
    return dict(
        names={c: "模拟甲" for c in SYMBOLS},
        day=str(t.date()),
        source="新浪全 A 清单",
        complete=True,
        warning="",
    )


def frame(t):
    return dict(
        listed=len(SYMBOLS),
        date=str(t.date()),
        complete=True,
        source="新浪全 A 清单",
        started=stamp(t - timedelta(seconds=42)),
        observed=stamp(t),
        phase=timing.LIVE,
        quotes={c: quote(t, c, note=PRIVATE) for c in SYMBOLS},
    )


def decision(code=FIRST, side="buy", amount=15000, **options):
    order = dict(
        code=code,
        side=side,
        why="日内量价可核实",
        risk="留意盘中回落",
        amount=amount,
        basis=["price", "pct"],
    )
    return dict(dict(view="评估成交量与振幅", risk="成交可能不足", next=15, orders=[order]), **options)


def packet(s, t, code=FIRST, **params):
    return decision_inputs.decision_message(s, {code: quote(t, code, **params)}, t, {})


def accept(s, t, *, msg=None, data=None):
    p = data or packet(s, t)
    answer = decision_protocol.parse(dump(msg or decision()), "decide", p)
    cloud_engine.accept(s, answer, p, t)


class Protocol(unittest.TestCase):
    def test_session_clock_and_rate_limits(self):
        for hms, minutes in (
            ("09:30:00", 237),
            ("10:30:00", 177),
            ("11:25:00", 122),
            ("11:30:00", 117),
            ("12:45:00", 117),
            ("13:10:00", 107),
            ("14:56:30", 0.5),
            ("15:00:00", 0),
        ):
            self.assertEqual(decision_inputs.remaining(at(hms=hms)), minutes)
        for gap in (0, 10, 91, True, "11", 30.0):
            with self.assertRaises(ValueError):
                decision_inputs.configuration(dict(requestGap=gap))
        cfg = decision_inputs.configuration({"requestGap": 60})
        self.assertEqual(decision_inputs.cost_hint(cfg, 5222)["minSeconds"], 540)
        self.assertEqual(decision_inputs.gap({}), 11)

    def test_full_list_and_last_symbol_reach_model_without_user_fields(self):
        t = at()
        f = frame(t)
        f["quotes"][SYMBOLS[3]]["name"] = "风险ST"
        f["quotes"][SYMBOLS[7]]["time"] = stamp(t - timedelta(seconds=121))
        f["quotes"][SYMBOLS[17]]["suspended"] = True
        rows, removed = decision_inputs.population(f, t)
        self.assertEqual(len(rows), len(SYMBOLS) - 3)
        self.assertEqual(sum(removed.values()), 3)
        for batch in (200, 600, 800):
            groups = decision_inputs.chunks(rows, batch)
            self.assertEqual(sorted(r[0] for g in groups for r in g), [r["code"] for r in rows])
            for i, g in enumerate(groups):
                msg = decision_inputs.scout_message(dict(index=i, day=DAY, parts=len(groups)), g)
                self.assertLess(len(dump(msg)), 65536)
                self.assertNotIn(PRIVATE, dump(msg))
                self.assertLessEqual(len(groups) * msg["limit"], screen_inputs.MAX_RESEARCH)
                if any(row[0] == LAST for row in g):
                    last_packet = msg
            response = decision_protocol.parse(
                dump(
                    dict(
                        view="偏向流动性",
                        picks=[dict(code=LAST, why="成交活跃", basis=["pct", "amountYi"])],
                    )
                ),
                "scout",
                last_packet,
            )
            self.assertEqual(response["picks"][0]["evidence"][1]["value"], 0.16)
        for overrides in (
            dict(complete=False),
            dict(listed=4999),
            dict(listed=11000),
            dict(date="2026-12-11"),
            dict(phase=timing.CLOSED),
            dict(started=stamp(t - timedelta(minutes=10))),
        ):
            with self.assertRaises(ValueError):
                decision_inputs.population(dict(f, **overrides), t)

    def test_decisions_have_independent_evidence_strict_allowlist_and_no_tool_calls(self):
        s = cloud_engine.new({}, {}, at())
        q = quote(at(), memo=PRIVATE, sector=PRIVATE)
        p = decision_inputs.decision_message(
            s,
            {FIRST: q},
            at(),
            {
                FIRST: dict(
                    roe=4, sector=PRIVATE, main=PRIVATE, pct5=float("nan"), flowDay=PRIVATE, cost=11223
                )
            },
        )
        self.assertNotIn(PRIVATE, dump(p))
        self.assertNotIn("11223", dump(p))
        self.assertEqual(p["rows"][0]["roe"], 4)
        good = decision()
        o = good["orders"][0]
        result = decision_protocol.parse(dump(good), "decide", p)
        self.assertEqual(result["orders"][0]["evidence"][0]["value"], 10)
        for raw in (
            "[]",
            "not JSON",
            '{"view":1,"view":2}',
            dump(decision(next=True)),
            dump(decision(next=1)),
            dump(decision(next=61)),
            dump(decision(risk="")),
            dump(decision(view="https://x")),
            dump(decision(amount=True)),
            dump(decision(amount=-1)),
            dump(decision(side="sell", amount=100)),
            dump(decision(side="short")),
            dump(decision(code="999999")),
            dump(decision(code=[])),
            dump(decision(orders=[o, o])),
            dump(decision(orders=[dict(o, price=11)])),
            dump(decision(orders=[dict(o, basis=["roe", "missing"])])),
            dump(decision(orders=[dict(o, basis=["pct", "pct"])])),
            dump(decision(orders=[dict(o, basis=["price"])])),
            dump(decision(orders=[dict(o, why="")])),
            dump(decision(tools=[])),
            dump(decision(orders=[dict(o, risk="")])),
        ):
            with self.subTest(raw=raw[:100]), self.assertRaises(ValueError):
                decision_protocol.parse(raw, "decide", p)
        self.assertEqual(decision_protocol.parse(dump(decision(orders=[])), "decide", p)["orders"], [])

    def test_server_structured_output_matches_supported_protocol(self):
        for kind, name in (("scout", "picks"), ("decide", "orders")):
            shape = decision_protocol.schema("gpt-4o-mini", kind)
            self.assertTrue(shape["strict"])
            schema = shape["schema"]
            self.assertEqual(set(schema["required"]), set(schema["properties"]))
            self.assertFalse(schema["additionalProperties"])
            fields = schema["properties"][name]["items"]
            self.assertFalse(fields["additionalProperties"])
            self.assertEqual(set(fields["required"]), set(fields["properties"]))
            basis = fields["properties"]["basis"]["items"]["enum"]
            self.assertNotIn("name", basis)
            self.assertIn("price", basis)
            self.assertEqual("roe" in basis, kind == "decide")
            self.assertEqual("industryGap" in basis, kind == "scout")
            self.assertEqual("scanPrice" in basis, kind == "decide")
            for key in decision_protocol.UNITS:
                self.assertEqual(f'"{key}":' in decision_protocol.prompt(kind), key in basis, key)
            self.assertIsNone(decision_protocol.schema("other-api-model", kind))

    def test_usage_only_permits_independent_unsigned_provider_numbers(self):
        a = dict(
            prompt_tokens=1500,
            completion_tokens=121,
            total_tokens=1621,
            prompt_tokens_details=dict(cached_tokens=1000, note=PRIVATE),
            metadata=SECRET,
        )
        valid = usage.measured(a)
        self.assertNotIn(PRIVATE, dump(valid))
        self.assertNotIn(SECRET, dump(valid))
        self.assertEqual(valid["cachedTokens"], 1000)
        for item in (
            None,
            [],
            {},
            dict(a, total_tokens=1200),
            dict(a, prompt_tokens=True),
            dict(a, prompt_tokens=-1),
            dict(a, completion_tokens=10**20),
            dict(a, completion_tokens="121"),
        ):
            self.assertEqual(usage.measured(item), {})
        self.assertNotIn(
            "cachedTokens", usage.measured(dict(a, prompt_tokens_details={"cached_tokens": 1600}))
        )

    def test_decision_sizing_market_context_and_verified_series(self):
        t = at()
        s = cloud_engine.new({}, {}, t)
        s["scan"] = dict(
            started=stamp(t),
            observed=stamp(t),
            valid=5,
            breadth=dict(up=1, down=3, flat=1, medianPct=-0.65, annotation=PRIVATE),
        )
        tech = dict(seriesDay=snapshots.asof(t), seriesClose=10, pct20=8.4, ma20=9.7)
        a = decision_inputs.decision_message(s, {FIRST: quote(t)}, t, {FIRST: tech})
        row = a["rows"][0]
        self.assertEqual(row["pct20"], 8.4)
        self.assertEqual(a["snapshot"]["medianPct"], -0.65)
        self.assertNotIn(PRIVATE, dump(a))
        self.assertEqual(row["lot"], 100)
        self.assertGreater(row["minBuy"], 1005)
        self.assertNotIn("sinceLastPct", row)
        accept(s, t, msg=decision(orders=[]), data=a)
        after = t + timedelta(minutes=10)
        b = decision_inputs.decision_message(
            s, {FIRST: quote(after, price=10.3)}, after, {FIRST: dict(tech, seriesClose=9)}
        )
        row = b["rows"][0]
        self.assertNotIn("pct20", row)
        self.assertNotIn("seriesDay", row)
        self.assertEqual(row["sinceLastPct"], 3.0)
        self.assertEqual(row["elapsedMin"], 10)
        other = "688900"
        c = decision_inputs.decision_message(s, {other: quote(t, other, price=12)}, t, {})
        self.assertEqual(c["rows"][0]["lot"], 200)
        self.assertNotIn("minBuy", c["rows"][0])

    def test_long_packets_retain_all_names_and_raw_prices(self):
        t = at()
        s = cloud_engine.new({}, {}, t)
        codes = SYMBOLS[:82]
        stocks = {c: quote(t, code=c, price=10.51, amount=1e15, name="合成股票" * 4) for c in codes}
        extras = {
            c: {k: 123456789123.321 for k in decision_inputs.EXTRA}
            | dict(
                seriesDay=snapshots.asof(t),
                seriesClose=10,
                reportDay="2026-09-30",
                reportPublished="2026-10-21",
                valuationDay="2026-12-11",
            )
            for c in codes
        }
        facts = decision_inputs.decision_message(s, stocks, t, extras)
        self.assertLessEqual(len(dump(facts)), 65536)
        self.assertEqual([r["code"] for r in facts["rows"]], codes)
        for r in facts["rows"]:
            self.assertIn("price", r)
            self.assertIn("minBuy", r)
            for key in facts.get("omitted", []):
                self.assertNotIn(key, r)

    def test_contract_configuration(self):
        cfg = decision_inputs.configuration({})
        self.assertEqual(cfg["capital"], 100000)
        self.assertEqual(decision_inputs.cost_hint(cfg, 5218)["minCalls"], 10)
        for x in (
            None,
            dict(capital=0),
            dict(requests=10000),
            dict(slots=False),
            dict(extra=True),
            dict(batch=5000),
            dict(scans=7),
            dict(maxPct=101),
        ):
            with self.assertRaises(ValueError):
                decision_inputs.configuration(x)


class Execution(unittest.TestCase):
    def setUp(self):
        self.t = at()
        self.s = cloud_engine.new({}, {}, self.t)
        self.later = self.t + timedelta(seconds=5)

    def test_no_retroactive_fill_t1_realized_accounting_and_weekly(self):
        s, t = self.s, self.t
        accept(s, t)
        cloud_engine.mark(s, self.later, [quote(t)])
        self.assertEqual(s["book"]["trades"], [])
        self.assertEqual(len(s["pending"]), 1)
        cloud_engine.mark(s, self.later, [quote(self.later), quote(self.later, INDEX)])
        cloud_engine.mark(s, self.later, [quote(self.later)])
        self.assertEqual(len(s["book"]["trades"]), 1)
        self.assertLess(s["book"]["cash"], 10_000_000)
        self.assertGreater(cloud_engine.summary(s)["fees"], 0)
        sell = decision(side="sell", amount=0)
        accept(s, self.later, msg=sell)
        self.assertFalse(s["pending"])
        self.assertIn("T+1", s["message"])
        t = at(s["dates"][1])
        cloud_engine.roll(s, t)
        accept(s, t, msg=sell, data=packet(s, t, price=10.3))
        later = t + timedelta(seconds=4)
        cloud_engine.mark(s, later, [quote(later, price=10.4), quote(later, INDEX, 10.1)])
        out = cloud_engine.summary(s)
        self.assertEqual(out["wins"], 1)
        self.assertGreater(out["pnl"], 0)
        self.assertEqual(out["benchmark"], 1)
        self.assertEqual(out["realized"], out["pnl"])
        self.assertEqual(out["floating"], 0)
        self.assertEqual(out["cash"], 10_000_000 + out["pnl"])
        self.assertEqual(s["book"]["trades"][-1]["age"], 1)
        cloud_engine.roll(s, at(s["dates"][-1], "15:06:00"))
        self.assertEqual(s["weekly"]["days"], 5)
        self.assertEqual(s["weekly"]["totals"]["rejected"], 1)
        self.assertEqual(s["weekly"]["best"]["pnl"], out["pnl"])
        self.assertFalse(cloud_engine.roll(s, at("2026-12-21")))
        self.assertEqual(len(s["daily"]), 5)

    def test_path_counts_only_unique_prices_in_time_and_limits_the_exit_comparison(self):
        s = self.s
        s["serial"] = 1
        accept(s, self.t)
        cloud_engine.mark(s, self.later, [quote(self.later)])
        peak = at(hms="10:25:04")
        cloud_engine.mark(s, peak, [quote(peak, price=10.90)])
        cloud_engine.mark(s, peak, [quote(peak, price=10.90)])
        low = at(hms="14:16:23")
        cloud_engine.mark(s, low, [quote(low, price=9.50)])
        self.assertIsNone(s["book"]["holdings"][FIRST]["path"]["best"])
        end = at(hms="15:01:00")
        cloud_engine.mark(s, end, [quote(end)])
        cloud_engine.roll(s, end, confirmed=True)
        second = at(s["dates"][1])
        cloud_engine.mark(s, second, [quote(second, price=10.80, volume=1000)])
        high = second + timedelta(minutes=1)
        cloud_engine.mark(s, high, [quote(high, price=10.60)])
        s["serial"] = 2
        ask = high + timedelta(minutes=2)
        accept(s, ask, msg=decision(side="sell", amount=0), data=packet(s, ask, price=10.30))
        sold = ask + timedelta(seconds=5)
        cloud_engine.mark(s, sold, [quote(sold, price=10.25)])
        cloud_engine.control(s, "end", sold)
        path = s["weekly"]["paths"][0]
        self.assertEqual((path["number"], path["exit"]), (1, 2))
        self.assertEqual(path["n"], 7)
        self.assertEqual(path["available"], 2)
        self.assertEqual(path["low"]["price"], 950)
        self.assertEqual(path["high"]["price"], 1090)
        self.assertEqual(path["high"]["time"], stamp(peak))
        self.assertEqual(path["best"]["price"], 1060)
        self.assertEqual(path["best"]["time"], stamp(high))
        self.assertGreater(path["gap"], 0)
        self.assertEqual(path["net"] + path["gap"], path["best"]["pnl"])
        self.assertEqual(path["net"], cloud_engine.summary(s)["pnl"])

    def test_holdings_frozen_at_a_confirmed_close_discontinuity(self):
        s = self.s
        accept(s, self.t)
        cloud_engine.mark(s, self.later, [quote(self.later)])
        end = at(hms="15:00:04")
        cloud_engine.mark(s, end, [quote(end, price=10.80)])
        cloud_engine.roll(s, end, confirmed=True)
        next_day = at(s["dates"][1])
        cloud_engine.mark(s, next_day, [quote(next_day, price=9, prev=9)])
        self.assertIn("昨收", s["frozen"][FIRST])
        self.assertEqual(s["book"]["holdings"][FIRST]["mark"], 1080)
        cloud_engine.control(s, "end", next_day)
        path = s["weekly"]["paths"][0]
        self.assertIsNone(path["best"])
        self.assertIsNone(path["gap"])
        self.assertEqual(path["net"], cloud_engine.summary(s)["floating"])

    def test_freshness_limits_conflicts_and_volume(self):
        for opts, kwargs, reason in (
            (dict(price=10.4), {}, "偏离"),
            (dict(limitUp=10), {}, "涨停"),
            (dict(volume=1000), {}, "1%"),
            ({}, {"blocked": {FIRST}}, "黑名单"),
            (dict(exRight=True), {}, "除权"),
            ({}, {"conflicts": {(FIRST, stamp(self.later))}}, "冲突"),
            (dict(suspended=True), {}, "停牌"),
        ):
            s = deepcopy(self.s)
            accept(s, self.t)
            cloud_engine.mark(
                s, self.later, [quote(self.later, **opts), quote(self.later, INDEX)], **kwargs
            )
            self.assertFalse(s["book"]["trades"])
            self.assertIn(reason, s["message"])
        for opts in (
            dict(time=stamp(self.later + timedelta(seconds=1))),
            dict(source="模拟"),
            dict(time=stamp(self.t - timedelta(minutes=3))),
            dict(volume=0),
            dict(low=11),
        ):
            s = deepcopy(self.s)
            accept(s, self.t)
            cloud_engine.mark(s, self.later, [quote(self.later, **opts)])
            self.assertFalse(s["book"]["trades"])
            cloud_engine.roll(s, self.t + timedelta(seconds=121))
            self.assertFalse(s["pending"])
            self.assertEqual(s["today"]["rejected"], 1)

    def test_volume_rollback_and_halt_only_row(self):
        for halted, reason in (({}, "累计成交量倒退"), ({FIRST: "停牌"}, "停牌")):
            s = deepcopy(self.s)
            cloud_engine.mark(s, self.t, [quote(self.t)])
            accept(s, self.t)
            cloud_engine.mark(s, self.later, [quote(self.later, volume=1_100_000)], halted=halted)
            self.assertEqual(s["pending"], [])
            self.assertIn(reason, s["message"])
            self.assertEqual(cloud_engine.summary(s)["equity"], 10_000_000)

    def test_late_source_timestamp_marks_an_existing_position_without_filling_a_stale_order(self):
        s = self.s
        accept(s, self.t)
        close = at(hms="16:14:57")
        now = at(hms="18:20:00")
        data = [quote(close, price=10.3), quote(close, INDEX, 10.1)]
        seen = cloud_engine.mark(s, now, data)
        self.assertEqual(set(seen), {FIRST, INDEX})
        self.assertFalse(s["book"]["holdings"])
        self.assertFalse(s["book"]["trades"])
        self.assertFalse(s["pending"])
        other = cloud_engine.new({}, {}, self.t)
        accept(other, self.t)
        cloud_engine.mark(other, self.later, [quote(self.later), quote(self.later, INDEX)])
        early = cloud_engine.mark(other, at(hms="15:05:00"), data)
        self.assertFalse(early)
        self.assertEqual(other["book"]["holdings"][FIRST]["mark"], 1000)
        cloud_engine.mark(other, now, data)
        self.assertEqual(len(other["book"]["trades"]), 1)
        self.assertEqual(other["book"]["holdings"][FIRST]["confirmed"], {"day": DAY, "price": 1030})
        self.assertEqual(other["index"]["mark"], 10.1)

    def test_late_quote_does_not_replay_index_and_no_fictional_close(self):
        s = self.s
        accept(s, self.t)
        cloud_engine.mark(s, self.later, [quote(self.later), quote(self.later, INDEX)])
        cloud_engine.mark(
            s,
            self.later + timedelta(seconds=1),
            [quote(self.later, price=10.3), quote(self.later, INDEX, 10.3)],
        )
        self.assertEqual(s["book"]["holdings"][FIRST]["mark"], 1000)
        self.assertEqual(s["index"]["mark"], 10)
        cloud_engine.roll(s, at("2026-12-21"))
        self.assertTrue(s["daily"][0]["notes"])
        self.assertTrue(s["weekly"]["result"]["floating"] < 0)
        self.assertEqual(s["weekly"]["attribution"][0]["pnl"], s["weekly"]["result"]["pnl"])

    def test_resume_cancel_budget_out_of_hours_and_future(self):
        s = self.s
        t = self.t
        accept(s, t, msg=decision(amount=30001))
        self.assertEqual(s["today"]["rejected"], 1)
        accept(s, t)
        cloud_engine.control(s, "pause", t)
        self.assertEqual(s["pending"], [])
        cloud_engine.control(s, "resume", self.later)
        for clock in (t, at(hms="11:31:00"), at(hms="14:57:00"), at(hms="15:00:00"), at("2026-12-15")):
            with self.assertRaises(ValueError):
                accept(s, clock)
        with self.assertRaises(ValueError):
            accept(s, self.later, data=packet(s, t))
        with self.assertRaises(ValueError):
            accept(s, self.later + timedelta(seconds=121), data=packet(s, self.later))
        self.assertFalse(s["pending"])
        cloud_engine.control(s, "end", self.later)
        self.assertEqual(s["status"], "ended")
        self.assertEqual(s["weekly"]["days"], 0)


class Controlled:
    """Deliveries use the real desk in deterministic order. Rate-limit time advances with market time."""

    def __init__(self, app):
        self.core = app
        self.jobs = {}
        self.work = {}
        self.errors = []
        self.batches = []
        self.requests = []
        self.hub = SimpleNamespace(run=self.launch)
        self.services = SimpleNamespace(record_error=self.errors.append)
        self.plus = SimpleNamespace(desks={providers: providers.Desk(self)})
        self.d = session_controller.Desk(self)
        self.plus.desks[session_controller] = self.d
        self.d.attach()

    def send(self, **kw):
        if SECRET in dump(kw):
            raise AssertionError("credential in browser packet")
        self.batches.append(kw)

    def launch(self, name, work):
        if name in self.jobs:
            raise AssertionError("duplicate task")
        self.jobs[name] = Event()
        self.work[name] = work

    def finish(self, name, error=None):
        token = self.jobs[name]

        # Like Qt's queued signal, return nested-worker deliveries to the database owner.
        pending = SimpleQueue()

        def post(event, arg):
            pending.put((event, arg))

        if error:
            post("error", error)
        else:
            result = self.work[name](token, post)
            post("done", result)
        while not pending.empty():
            event, arg = pending.get_nowait()
            self.d.receive(name, event, arg, token)

    def drain(self):
        for _ in range(25):
            if not self.jobs:
                return
            self.finish(next(iter(self.jobs)))
        raise AssertionError("runaway loop")


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name)
        # Several test suites share setUp without inheriting this TestCase.
        Integration.open_profile(self, p, at(hms="09:30:55"))

    def open_profile(self, home, now, *, resume=False):
        """Use a fresh temporary profile or reopen it without resetting any data."""
        if not resume:
            (home / "mode").write_text("live")
        self.a = core.Core(home)
        self.addCleanup(self.a.db.close)
        if not resume:
            self.a.db.configure({"auto": False, "dailyBackup": False})
        self.db = self.a.db.connection
        self.prior_calls = audit.read(self.db)["serial"] if resume else 0
        self.now = now
        self.patch(timing, "now", lambda: self.now)
        self.b = Controlled(self.a)
        self.d = self.b.d
        self.empty = False
        self.wait = False
        self.malformed = False
        self.patch(snapshots, "discover", lambda *args: directory(self.now))
        self.patch(snapshots, "fetch", lambda *args: frame(self.now))
        self.patch(feeds, "fetch_quotes", self.quotes)
        self.patch(inputs, "enrich", lambda *args, **kwargs: {})
        self.patch(market_inputs, "histories", lambda *args: None)
        self.patch(market_inputs, "notices", lambda *args: None)
        self.patch(market_inputs.flow_evidence, "previous", lambda *args: None)
        self.patch(transport, "chat", self.chat)
        self.profile = dict(provider="openai", model="gpt-4o-mini", enabled=True, cloud=True, key=SECRET)
        self.seen = []
        self.actions = []
        if not resume:
            self.a.db.watch("600456", "持仓观察", PRIVATE)

    def patch(self, owner, name, f):
        ctx = patch.object(owner, name, f)
        ctx.start()
        self.addCleanup(ctx.stop)

    def quotes(self, codes, **kw):
        return [quote(self.now, c, 10.3 if self.now.day > 14 else 10) for c in codes]

    def chat(self, address, key, payload, cancel):
        self.assertEqual(address, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(key, SECRET)
        self.assertEqual(payload["response_format"]["type"], "json_schema")
        self.assertIs(payload["response_format"]["json_schema"]["strict"], True)
        self.assertEqual(payload["max_completion_tokens"], 2048)
        self.assertFalse(payload["stream"])
        self.assertNotIn(SECRET, dump(payload))
        self.assertNotIn(PRIVATE, dump(payload))
        self.assertNotIn("持仓观察", dump(payload))
        system, user = payload["messages"]
        data = json.loads(user["content"])
        reserved = audit.read(self.db, active=True)
        self.assertEqual(reserved["serial"], self.prior_calls + len(self.b.requests) + 1)
        self.b.requests.append(data)
        if system["content"] == decision_protocol.SCOUT:
            codes = [r[0] for r in data["rows"]]
            self.seen.extend(codes)
            picks = (
                [dict(code=LAST, why="量价可复核", basis=["pct", "price"])]
                if LAST in codes and not self.empty
                else []
            )
            answer = dict(view="比较振幅与换手", picks=picks)
        else:
            self.assertEqual(system["content"], decision_protocol.DECIDE)
            self.assertEqual([r["code"] for r in data["rows"]], [LAST])
            self.actions.append(data)
            if self.wait or data["day"] >= 3:
                answer = decision(orders=[], next=45)
            elif data["day"] == 1:
                answer = decision(LAST)
            else:
                self.assertTrue(data["positions"][LAST]["sellable"])
                answer = decision(LAST, "sell", 0)
        text = "invalid" if self.malformed else dump(answer)
        return dict(
            choices=[dict(finish_reason="stop", message=dict(role="assistant", content=text))],
            usage=getattr(
                self, "usage", dict(prompt_tokens=1000, completion_tokens=200, total_tokens=1200)
            ),
        )

    def configure(self):
        self.d.models.request("saveModel29", self.profile)

    def start(self, x=None):
        if not self.d.models.snapshot()["ready"]:
            self.configure()
        plan = self.d.request("previewCloud50", x or {})
        return self.d.request("authorizeCloud50", dict(confirm=True, costs=True, check=plan["check"]))

    def control(self, action):
        return self.d.request("controlCloud50", dict(id=1, action=action, confirm=True))

    def turn(self, seconds=15):
        self.now += timedelta(seconds=seconds)
        if self.d.auth:
            self.d.auth.limits.starts.clear()  # 15 seconds of virtual time, not actual network use
        self.d.poll(self.now)
        self.b.drain()
        self.assertEqual(self.b.errors, [])

    def test_public_funds_are_dated_and_exclude_hand_entries(self):
        from radar.market import capital_flows
        from tests.unit.test_daily50 import flow

        day = "2026-12-11"
        capital_flows._save(self.db, [flow(LAST, day=day, source=PRIVATE, main=90000000)], True)

        def recent(codes, date, token, post):
            self.assertEqual(date, day)
            self.assertIn(LAST, codes)
            post("fund", (LAST, flow(LAST, day=day)))
            post("fund", (LAST, flow(LAST, day=DAY, main=0, super=0, big=0)))
            return True

        self.patch(market_inputs.flow_evidence, "previous", recent)
        self.start()
        self.b.drain()
        for _ in range(17):
            self.turn()
        self.assertTrue(self.actions)
        row = self.actions[-1]["rows"][0]
        self.assertEqual((row["flowDay"], row["flowWan"]), (day, 600))
        self.assertEqual(inputs.flows(self.db, [LAST], day)[LAST]["main"], 90000000)
        self.assertFalse(inputs.flows(self.db, [LAST], day, public=True))
        self.assertFalse(inputs.flows(self.db, [LAST], DAY))

    def test_five_days_all_symbols_decisions_subsequent_fills_and_audit(self):
        start = self.start()
        self.assertEqual(start["session"]["config"]["capital"], 100000)
        self.b.drain()
        dates = start["session"]["dates"]
        for n, d in enumerate(dates):
            self.now = at(d, "09:31:00")
            self.seen.clear()
            for _ in range(17):
                self.turn()
            s = audit.read(self.db)
            self.assertEqual(s["status"], "running")
            self.assertEqual(sorted(self.seen), SYMBOLS)
            self.assertEqual(s["today"]["maxSeen"], len(SYMBOLS))
            self.assertEqual(s["scan"]["seen"], len(SYMBOLS))
            self.assertEqual(s["today"]["calls"], len(SYMBOLS) // 600 + 2)
            self.assertEqual(s["today"]["decisions"], 1)
            self.assertEqual(len(s["book"]["trades"]), min(2, n + 1))
            self.assertEqual(len(self.actions), n + 1)
            self.now = at(d, "15:00:00")
            self.turn()
            self.turn()
        page = self.d.page()
        s = page["session"]
        self.assertEqual(s["status"], "finished")
        self.assertFalse(page["authorized"])
        self.assertIsNone(page["active"])
        self.assertEqual(len(s["daily"]), 5)
        self.assertEqual(len(s["trades"]), 2)
        self.assertEqual(s["weekly"]["totals"]["calls"], 50)
        self.assertEqual(s["weekly"]["totals"]["reports"], 50)
        self.assertEqual(s["weekly"]["totals"]["inputTokens"], 50000)
        self.assertEqual(s["weekly"]["totals"]["outputTokens"], 10000)
        self.assertEqual(s["weekly"]["totals"]["waits"], 3)
        self.assertEqual(s["weekly"]["result"]["exits"], 1)
        self.assertEqual(s["weekly"]["result"]["pnl"], s["trades"][0]["pnl"])
        self.assertGreater(s["weekly"]["result"]["realized"], 0)
        self.assertEqual(s["weekly"]["result"]["cash"], s["trades"][0]["cash"])
        self.assertEqual(page["history"]["rows"][0]["pnl"], s["result"]["pnl"])
        self.assertLess(len(dump(page)), 65000)
        self.assertGreater(page["journal"]["pages"], 1)
        for r in s["trades"]:
            self.assertGreater(r["time"], r["decided"])
            self.assertEqual(len(r["evidence"]), 2)
            detail = audit.detail(self.db, dict(id=1, number=r["decision"]))
            self.assertEqual(detail["item"]["kind"], "decision")
            self.assertIn("fill", [x["kind"] for x in detail["links"]])
        result = audit.journal(self.db, 1, 1, "calls")
        self.assertEqual(result["total"], 50)
        request = audit.detail(self.db, dict(id=1, event=result["rows"][1]["id"], page=9000))
        self.assertEqual(request["item"]["request"]["rows"][-1], self.b.requests[-2]["rows"][-1])
        # Follow the last ticker through its actual mixed group and reconstruct the evidence page.
        nth, offset = next(
            (number, i)
            for number, payload in enumerate(self.b.requests[-10:-1], 41)
            for i, row in enumerate(payload["rows"])
            if row[0] == LAST
        )
        event = next(r for r in result["rows"] if r["number"] == nth)
        detail = audit.detail(self.db, dict(id=1, event=event["id"], page=offset // 25 + 1))
        self.assertEqual(detail["item"]["request"]["rows"][offset % 25][0], LAST)
        self.assertLessEqual(len(request["item"]["request"]["rows"]), 25)
        self.assertNotIn(SECRET, dump(page))
        for (body,) in self.db.execute(
            "SELECT body FROM evidence50 UNION ALL SELECT body FROM experiments50"
        ):
            self.assertNotIn(SECRET, body)
            self.assertNotIn(PRIVATE, body)
        self.turn(86400)
        self.assertEqual(len(self.b.requests), 50)

    def test_request_interval_limits_initial_scan_and_is_preserved_on_resume(self):
        self.start({"config": {"requestGap": 60}})
        self.b.drain()
        for _ in range(5):
            self.turn(5)
            if self.b.requests:
                break
        self.assertEqual(len(self.b.requests), 1)
        self.turn(59)
        self.assertEqual(len(self.b.requests), 1)
        self.assertIn("下一批最早", self.d.page()["caption"])
        self.turn(1)
        self.assertEqual(len(self.b.requests), 2)
        self.control("pause")
        with self.assertRaises(ValueError):
            self.d.preview(dict(id=1, config=dict(requestGap=11)), self.now)
        self.assertEqual(self.d.preview(dict(id=1), self.now)["config"]["requestGap"], 60)

    def test_fractional_batch_start_keeps_the_full_user_interval(self):
        self.now = self.now.replace(microsecond=750000)
        self.start({"config": {"requestGap": 60}})
        self.b.drain()
        for _ in range(5):
            self.turn(5)
            if self.b.requests:
                break
        first = self.now
        self.assertEqual(len(self.b.requests), 1)
        self.assertEqual(self.d.page()["session"]["lastCall"], stamp(first))
        self.turn(59.999999)
        self.assertEqual(len(self.b.requests), 1)
        self.assertIn((first + timedelta(seconds=61)).strftime("%H:%M:%S"), self.d.page()["caption"])
        self.turn(0.000001)
        self.assertEqual(len(self.b.requests), 2)

    def test_do_not_pay_for_a_new_scan_that_cannot_fit_before_lunch(self):
        self.now = at(hms="11:27:40")
        self.start({"config": {"requestGap": 60}})
        self.b.drain()
        for _ in range(5):
            self.turn(5)
        self.assertFalse(self.b.requests)
        self.assertIn("13:00", self.d.page()["caption"])
        self.assertEqual(audit.read(self.db)["today"]["callsLeft"], 36)
        self.now = at(hms="13:01:00")
        for _ in range(17):
            self.turn(60)
            if self.actions:
                break
        self.assertEqual(len(self.seen), len(SYMBOLS))
        self.assertEqual(self.actions[0]["callsUsedBeforeThis"], 9)
        self.assertEqual(self.actions[0]["lastScanBatches"], 9)
        self.assertEqual(self.actions[0]["sessionEnds"], "14:57")
        self.assertLess(self.actions[0]["remainingTradingMin"], 117)

    def test_late_full_scan_defers_and_marks_the_account_without_cloud_calls(self):
        self.now = at(hms="14:47:05")
        self.start({"config": {"requestGap": 90}})
        self.b.drain()
        for _ in range(6):
            self.turn(10)
        self.assertFalse(self.b.requests)
        self.assertIn("继续跟踪持仓", self.d.page()["caption"])
        self.now = at(hms="15:00:00")
        self.turn()
        self.turn()
        daily = audit.read(self.db)["daily"][0]
        self.assertEqual(daily["calls"], 0)
        self.assertEqual(daily["buys"], 0)
        self.assertEqual(daily["change"], 0)

    def test_choose_full_first_day_skip_mid_session_and_no_call_until_open(self):
        self.now = at(hms="14:41:26")
        d = self.d.page()
        self.assertTrue(d["partial"])
        self.assertEqual(d["dates"][0], DAY)
        self.assertEqual(d["fullDates"][0], "2026-12-15")
        self.assertEqual(d["fullDates"][-1], "2026-12-21")
        page = self.start({"full": True})
        self.assertEqual(page["session"]["dates"], d["fullDates"])
        self.assertFalse(self.d.tasks)
        self.now = at(hms="15:05:01")
        self.turn()
        self.assertFalse(self.b.requests)
        self.assertFalse(self.d.page()["session"]["daily"])
        self.now = at("2026-12-15", "09:19:00")
        self.turn()
        self.assertFalse(self.b.requests)
        self.assertEqual(self.d.directory["day"], "2026-12-15")
        self.now = at("2026-12-15", "09:31:00")  # test snapshot spans 42 seconds
        for _ in range(4):
            self.turn()
        self.assertTrue(self.b.requests)
        self.control("pause")
        with self.assertRaisesRegex(ValueError, "原定日期"):
            self.d.request("previewCloud50", dict(id=1, full=False))

    def test_full_day_preview_does_not_move_on_weekend_and_expires_crossing_open(self):
        self.now = at("2026-12-12", "10:17:31")
        self.assertEqual(self.d.page()["fullDates"], self.d.page()["dates"])
        self.now = at(hms="09:29:37")
        self.configure()
        self.assertEqual(self.d.page()["fullDates"], self.d.page()["dates"])
        self.assertFalse(self.d.page()["partial"])
        pending = self.d.preview({"full": True}, self.now)
        self.now = at(hms="09:30:01")
        with self.assertRaisesRegex(ValueError, "日期"):
            self.d.request("authorizeCloud50", dict(confirm=True, costs=True, check=pending["check"]))
        self.assertFalse(self.b.requests)
        self.assertIsNone(audit.read(self.db))
        with self.assertRaises(ValueError):
            self.d.preview({"full": "yes"}, self.now)
        self.now = at(hms="14:50:00")
        self.assertEqual(self.d.page()["fullDates"], self.d.page()["dates"])
        self.assertFalse(self.d.page()["partial"])

    def test_new_year_preview_skips_the_closure_and_starts_again_on_january_fourth(self):
        year_end = ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-04"]
        first_week = [f"2027-01-{day:02d}" for day in range(4, 9)]
        self.now = at("2026-12-28", "09:10:00")
        self.assertEqual(self.d.page()["dates"], year_end)
        self.now = at("2026-12-31", "09:30:00")
        self.assertEqual(self.d.page()["dates"], [year_end[3], *first_week[:4]])
        self.assertEqual(self.d.page()["fullDates"], first_week)
        for day in ("2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04"):
            with self.subTest(day=day):
                self.now = at(day, "09:20:00")
                plan = self.d.page()
                self.assertEqual(plan["dates"], first_week)
                self.assertEqual(plan["fullDates"], first_week)
                self.assertFalse(plan["partial"])
        self.assertFalse(self.b.jobs or self.b.requests)
        self.assertIsNone(audit.read(self.db))

    def test_open_plan_poll_is_sparse_and_never_reads_accounts_or_sends_an_order(self):
        self.now = at(hms="09:29:35")
        self.d.page()
        self.b.batches.clear()
        with patch.object(audit, "read", side_effect=AssertionError("No ledger on rollout")):
            for sec in range(20):
                self.d.poll(self.now + timedelta(seconds=sec))
            self.assertFalse(self.b.batches)
            self.d.poll(at(hms="09:30:00"))
            self.d.poll(at(hms="10:00:00"))
            self.d.poll(at(hms="13:05:23"))
            self.d.poll(at(hms="14:50:00"))
            self.d.poll(at("2026-12-19", "19:55:00"))
            self.d.poll(at("2027-12-29"))
        self.assertEqual(len(self.b.batches), 4)
        morning, late, sat, unavailable = (r["cloudPlan50"] for r in self.b.batches)
        self.assertTrue(morning["partial"])
        self.assertEqual(morning["fullDates"], late["dates"])
        self.assertEqual(late["dates"][0], "2026-12-15")
        self.assertFalse(late["partial"])
        self.assertEqual(sat["dates"][0], "2026-12-21")
        self.assertFalse(unavailable["dates"])
        self.assertIn("2028", unavailable["notice"])
        self.assertFalse(self.b.jobs or self.b.requests)

    def test_expire_confirmation_on_wall_or_monotonic_timeout_open_boundary_and_clock_rollback(self):
        self.configure()
        for start, now, reason in (
            ("09:29:59", "09:30:00", "open"),
            ("14:49:59", "14:50:00", "next trading day"),
            ("09:31:00", "09:30:59", "clock went backwards"),
            ("09:31:00", "09:36:01", "wall"),
            ("09:31:00", "09:31:15", "monotonic"),
        ):
            with self.subTest(reason):
                self.now = at(hms=start)
                self.d.page()
                ticket = self.d.preview({}, self.now)
                self.b.batches.clear()
                self.now = at(hms=now)
                created = self.d.ticket[2]
                elapsed = 301 if reason == "monotonic" else 1
                with patch.object(session_controller.clock, "monotonic", return_value=created + elapsed):
                    self.d.poll(self.now)
                    self.d.poll(self.now)
                self.assertEqual(len(self.b.batches), 1)
                self.assertEqual(self.b.batches[0]["cloudExpired50"], ticket["serial"])
                self.assertNotIn(ticket["check"], dump(self.b.batches))
                self.assertIsNone(self.d.ticket)
                with self.assertRaises(ValueError):
                    self.d.request(
                        "authorizeCloud50", dict(confirm=True, costs=True, check=ticket["check"])
                    )
                self.assertFalse(self.b.jobs or self.b.requests)
                self.assertIsNone(audit.read(self.db))

    def test_start_next_full_day_keeps_matching_dates_and_actual_consent_is_still_required(self):
        self.now = at(hms="14:49:55")
        self.configure()
        self.d.page()
        ticket = self.d.preview({"full": True}, self.now)
        self.now = at(hms="14:50:03")
        self.d.poll(self.now)
        self.assertEqual(self.d.ticket[1]["dates"], ticket["dates"])
        self.assertFalse(self.b.requests or self.d.active)
        self.d.request("authorizeCloud50", dict(confirm=True, costs=True, check=ticket["check"]))
        self.assertEqual(self.d.active, 1)
        self.assertEqual(audit.read(self.db)["dates"], ticket["dates"])
        self.assertFalse(self.b.requests)

    def test_back_discards_only_the_matching_consent_even_if_a_newer_plan_is_open(self):
        self.configure()
        first = self.d.preview({}, self.now)
        second = self.d.preview({}, self.now)
        for attempt in (first, {"serial": second["serial"], "check": first["check"]}, {}):
            self.d.request("discardPreview50", attempt)
            self.assertEqual(self.d.ticket[1]["check"], second["check"])
        self.d.request("discardPreview50", dict(check=second["check"], serial=second["serial"]))
        self.assertIsNone(self.d.ticket)
        with self.assertRaises(ValueError):
            self.d.request("authorizeCloud50", dict(confirm=True, costs=True, check=second["check"]))
        self.assertFalse(self.d.active or self.b.jobs or self.b.requests)

    def test_authority_preview_budget_and_replay_protection(self):
        with self.assertRaises(ValueError):
            self.d.preview({}, self.now)
        self.configure()
        with self.assertRaises(ValueError):
            self.d.preview(dict(config=dict(batch=200, requests=5)), self.now)
        for param in ("confirm", "costs", "check", "expired", "revoked"):
            p = self.d.preview({}, self.now)
            values = dict(check=p["check"], costs=True, confirm=True)
            values[param] = False
            if param == "expired":
                self.now += timedelta(minutes=6)
            if param == "revoked":
                self.configure()
            with self.assertRaises(ValueError):
                self.d.request("authorizeCloud50", values)
            self.assertFalse(self.b.jobs)
        p = self.d.preview({}, self.now)
        values = dict(check=p["check"], costs=True, confirm=True)
        self.d.request("authorizeCloud50", values)
        with self.assertRaises(ValueError):
            self.d.request("authorizeCloud50", values)
        self.assertEqual(self.d.active, 1)
        self.assertEqual(len(self.b.requests), 0)

    def test_pause_while_in_flight_resume_with_new_consent_and_end(self):
        self.start()
        self.b.drain()
        self.turn()
        self.now += timedelta(seconds=15)
        self.d.poll(self.now)
        token = self.b.jobs[cloud_jobs.CALL]
        self.control("pause")
        self.assertTrue(token.is_set())
        self.assertFalse(self.b.jobs)
        self.d.receive(cloud_jobs.CALL, "done", (111, {}, ""), token)
        self.assertEqual(self.d.page()["session"]["today"]["decisions"], 0)
        self.d.models.request("saveModel29", dict(self.profile, model="different"))
        with self.assertRaises(ValueError):
            self.d.preview(dict(id=1), self.now)
        self.configure()
        self.start(dict(id=1))
        self.assertTrue(self.d.page()["authorized"])
        self.d.models.request("clearModelKey29", {})
        self.d.invalidated()
        self.assertEqual(self.d.page()["session"]["status"], "paused")
        self.assertFalse(self.b.jobs)
        self.control("end")
        self.assertEqual(self.d.page()["session"]["status"], "ended")
        self.assertEqual(self.d.page()["session"]["weekly"]["days"], 0)

    def test_interrupted_session_settles_without_replaying(self):
        self.start()
        self.b.drain()
        for _ in range(15):
            self.turn()
            if self.d.page()["session"]["pending"]:
                break
        self.assertTrue(audit.read(self.db)["pending"])
        self.assertEqual(len(self.b.requests), 10)
        restored = Controlled(self.a)
        self.assertIsNone(restored.d.auth)
        s = restored.d.page()["session"]
        self.assertEqual(s["status"], "paused")
        self.assertFalse(s["pending"])
        self.now = at("2026-12-21")
        restored.d.poll(self.now)
        s = restored.d.page()["session"]
        self.assertEqual(s["weekly"]["days"], 5)
        self.assertEqual(s["weekly"]["result"]["count"], 0)
        self.assertFalse(restored.jobs)
        self.assertEqual(len(self.b.requests), 10)

    def test_model_can_abstain_and_errors_do_not_generate_orders(self):
        self.empty = True
        self.start()
        self.b.drain()
        for _ in range(24):
            self.turn()
        s = audit.read(self.db)
        self.assertEqual(s["today"]["waits"], 1)
        self.assertEqual(s["today"]["calls"], 9)
        self.assertEqual(s["today"]["orders"], 0)
        self.assertFalse(s["candidates"])
        self.assertEqual(self.actions, [])
        frames = s["today"]["frames"]
        self.turn(45)
        marked = audit.read(self.db)
        self.assertGreater(marked["today"]["frames"], frames)
        self.assertEqual(marked["today"]["calls"], 9)
        self.assertEqual(marked["index"]["asof"], stamp(self.now))

    def test_token_stop_trips_immediately_without_losing_observations_or_reset_on_resume(self):
        self.start({"config": {"tokenLimit": 2000}})
        self.b.drain()
        for _ in range(12):
            self.turn()
        s = audit.read(self.db)
        self.assertIn("停止线", usage.stop(s))
        self.assertEqual(s["today"]["reports"], 2)
        self.assertEqual(s["today"]["calls"], 2)
        self.assertEqual(s["today"]["inputTokens"], 2000)
        self.assertEqual(s["today"]["outputTokens"], 400)
        self.assertEqual(s["today"]["decisions"], 0)
        self.assertGreater(s["today"]["frames"], 1)
        self.control("pause")
        self.start({"id": s["id"]})
        self.turn()
        self.assertEqual(len(self.b.requests), 2)
        self.now = at(s["dates"][0], "15:01:00")
        self.turn()
        self.turn()
        self.now = at(s["dates"][1], "09:31:05")
        for _ in range(6):
            self.turn()
        s = audit.read(self.db)
        self.assertEqual(len(self.b.requests), 4)
        self.assertEqual(s["today"]["calls"], 2)
        self.assertTrue(any("停止线" in msg for msg in s["daily"][0]["notes"]))

    def test_missing_usage_enforces_stop_even_after_restart(self):
        self.usage = {"prompt_tokens": 12, "secret": PRIVATE}
        self.start({"config": {"tokenLimit": 500000}})
        self.b.drain()
        for _ in range(5):
            self.turn()
        self.assertEqual(len(self.b.requests), 1)
        self.d.detach()
        self.d.attach()
        self.start({"id": 1})
        for _ in range(5):
            self.turn()
        s = audit.read(self.db)
        self.assertIn("缺少", usage.stop(s))
        self.assertEqual(s["today"]["reports"], 0)
        self.assertEqual(len(self.b.requests), 1)
        self.assertNotIn(PRIVATE, dump(s))
        self.assertNotIn(SECRET, dump(s))

    def test_manual_rate_limit_keeps_the_next_order_budget_and_quotes(self):
        clock = SimpleNamespace(monotonic=lambda: self.now.timestamp())
        self.patch(providers, "time", clock)
        self.configure()
        research = self.b.plus.desks[providers]
        research.request("saveModel29", dict(provider="ollama", enabled=True, model="demo:8b"))
        limits = research.prepare().limits
        for _ in range(limits.PER_MINUTE):
            with limits:
                pass
        self.start()
        self.b.drain()
        self.assertIs(self.d.auth.limits, limits)
        for step in (15, 15, 15, 14):
            self.now += timedelta(seconds=step)
            self.d.poll(self.now)
            self.b.drain()
            state = audit.read(self.db)
            self.assertEqual(state["serial"], 0)
            self.assertEqual(state["today"]["calls"], 0)
            self.assertEqual(self.b.requests, [])
        self.assertIn("每分钟请求已满", self.d.page()["caption"])
        self.assertGreater(state["today"]["frames"], 0)
        self.assertEqual(limits.wait(), 1)
        self.now += timedelta(seconds=1)
        self.d.poll(self.now)
        self.b.drain()
        self.assertEqual(len(self.b.requests), 1)
        self.assertEqual(audit.read(self.db)["today"]["calls"], 1)

    def test_rate_and_budget_stop_before_new_call(self):
        self.wait = True
        self.start(dict(config={"requests": 10}))
        self.b.drain()
        for _ in range(15):
            self.turn()
        self.turn(3000)
        s = audit.read(self.db)
        self.assertEqual(s["today"]["callsLeft"], 0)
        self.assertEqual(len(self.b.requests), 10)
        self.assertEqual(s["today"]["waits"], 1)
        self.assertGreater(s["today"]["frames"], 2)

    def test_invalid_json_pauses_after_three_without_any_decisions(self):
        self.malformed = True
        self.start()
        self.b.drain()
        for _ in range(22):
            self.turn()
        s = audit.read(self.db)
        self.assertEqual(s["status"], "paused")
        self.assertEqual(s["today"]["calls"], 3)
        self.assertEqual(s["today"]["decisions"], 0)
        self.assertFalse(s["pending"])
        self.assertEqual(self.b.jobs, {})
        self.assertNotIn("formatReminder", self.b.requests[0])
        self.assertEqual(
            [p["formatReminder"] for p in self.b.requests[1:]], [decision_inputs.REMINDERS["shape"]] * 2
        )
        self.start({"id": 1})
        self.b.drain()
        self.turn(120)
        self.assertGreater(len(self.b.requests), 3)
        self.assertNotIn("formatReminder", self.b.requests[3])

    def test_invalid_evidence_rechecks_new_prices_without_echo_or_partial_orders(self):
        damaged = set()

        def answer(*args):
            out = self.chat(*args)
            r = out["choices"][0]["message"]
            obj = json.loads(r["content"])
            if "picks" in obj and "scout" not in damaged:
                damaged.add("scout")
                r["content"] = PRIVATE + " {"
            elif "orders" in obj and "decide" not in damaged:
                damaged.add("decide")
                obj["orders"][0].update(why=PRIVATE, basis=["price", "flowWan"])
                r["content"] = dump(obj)
            return out

        self.patch(transport, "chat", answer)
        self.start()
        self.b.drain()
        for _ in range(38):
            self.turn()
            if len(self.actions) == 1:
                self.assertFalse(audit.read(self.db)["pending"])
            if len(self.actions) == 2:
                break
        self.assertEqual(damaged, {"scout", "decide"})
        self.assertEqual(self.b.requests[0]["rows"], self.b.requests[1]["rows"])
        self.assertEqual(
            [p["formatReminder"] for p in self.b.requests if "formatReminder" in p],
            [decision_inputs.REMINDERS["shape"], decision_inputs.REMINDERS["proof"]],
        )
        self.assertEqual(len(self.actions), 2)
        self.assertGreater(self.actions[1]["rows"][0]["at"], self.actions[0]["rows"][0]["at"])
        s = audit.read(self.db)
        self.assertEqual(s["today"]["errors"], 2)
        self.assertEqual(s["today"]["decisions"], 1)
        self.assertEqual(s["today"]["calls"], 12)
        self.assertEqual(s["today"]["reports"], 12)
        self.assertEqual(s["today"]["orders"], 1)
        self.assertEqual(s["errors"], 0)
        self.assertNotIn(PRIVATE, dump(s))
        for (data,) in self.db.execute("SELECT body FROM evidence50"):
            self.assertNotIn(PRIVATE, data)
        self.turn(1000)
        self.assertNotIn("formatReminder", self.b.requests[-1])

    def fail_first(self, status, delay=0, config=None):
        def overloaded(*args):
            out = self.chat(*args)
            if len(self.b.requests) == 1:
                raise transport.ServiceError(status, f"模型服务返回 HTTP {status}", delay)
            return out

        self.patch(transport, "chat", overloaded)
        self.start({"config": config or {}})
        self.b.drain()
        for _ in range(5):
            if self.b.requests:
                break
            self.turn()
        self.assertEqual(len(self.b.requests), 1)
        return audit.read(self.db)

    def test_retry_after_remains_a_lower_bound_on_reauthorizing(self):
        s = self.fail_first(429, 245)
        self.assertIn("等待", self.d.page()["caption"])
        self.assertEqual(s["serviceWait"], stamp(self.now + timedelta(seconds=245)))
        self.turn(120)
        self.assertGreater(audit.read(self.db)["today"]["frames"], s["today"]["frames"])
        self.control("pause")
        self.start({"id": 1})
        self.b.drain()
        self.turn(124)
        self.assertEqual(len(self.b.requests), 1)
        self.turn(1)
        self.turn(15)
        self.assertGreater(len(self.b.requests), 1)
        self.assertNotIn("formatReminder", self.b.requests[1])

    def test_fractional_429_cannot_retry_in_the_previous_second(self):
        self.now = self.now.replace(microsecond=800000)
        self.fail_first(429, 180)
        failed_at = self.now
        self.turn(179.2)
        self.assertEqual(len(self.b.requests), 1)
        state = audit.read(self.db)
        self.assertEqual(state["retry"], state["serviceWait"])
        self.assertEqual(state["serviceWait"], stamp(failed_at + timedelta(seconds=181)))
        self.assertEqual(state["today"]["calls"], 1)
        self.assertIn(state["serviceWait"][11:], self.d.page()["caption"])
        self.turn(1)
        self.assertEqual(len(self.b.requests), 2)
        self.assertEqual(self.b.requests[0]["rows"], self.b.requests[1]["rows"])

    def test_fractional_503_keeps_minimum_wait_after_resume(self):
        self.now = self.now.replace(microsecond=1)
        state = self.fail_first(503, 15)
        self.assertEqual(state["serviceWait"], stamp(self.now + timedelta(seconds=91)))
        self.control("pause")
        self.start({"id": 1})
        self.b.drain()
        self.turn(89.999999)
        self.assertEqual(len(self.b.requests), 1)
        self.assertIn(state["serviceWait"][11:], self.d.page()["caption"])
        self.turn(1)
        self.turn(15)
        self.assertGreater(len(self.b.requests), 1)

    def test_fractional_invalid_reply_waits_before_spending_another_request(self):
        self.malformed = True
        self.now = self.now.replace(microsecond=999999)
        self.start()
        self.b.drain()
        for _ in range(5):
            self.turn()
            if self.b.requests:
                break
        self.assertEqual(len(self.b.requests), 1)
        self.malformed = False
        self.turn(89.000001)
        self.assertEqual(len(self.b.requests), 1)
        self.turn(1)
        self.assertEqual(len(self.b.requests), 2)
        self.assertEqual(audit.read(self.db)["today"]["errors"], 1)

    def test_fractional_service_wait_to_auction_spends_no_more_attempts(self):
        self.now = self.now.replace(microsecond=900000)
        # fail_first takes two 15s turns. The exact deadline is 14:56:59.9.
        seconds = int((at(hms="14:57:00") - self.now).total_seconds()) - 30
        s = self.fail_first(429, seconds)
        self.assertEqual(s["serviceWait"], stamp(at(hms="14:57:00")))
        self.assertIn("只跟踪估值", s["today"]["modelStop"])
        self.now = at(hms="14:56:59")
        self.turn(0)
        self.turn(1)
        self.assertEqual(len(self.b.requests), 1)

    def test_busy_service_does_not_override_missing_usage_stop(self):
        s = self.fail_first(503, 15, {"tokenLimit": 100000})
        self.assertEqual(s["serviceWait"], stamp(self.now + timedelta(seconds=90)))
        self.turn(300)
        self.assertIn("缺少用量", self.d.page()["caption"])
        self.assertEqual(len(self.b.requests), 1)

    def test_unsuitable_parameters_only_spend_one_attempt(self):
        s = self.fail_first(422)
        self.assertEqual(s["status"], "paused")
        self.assertIn("422", s["message"])
        self.assertEqual(s["today"]["calls"], 1)
        self.assertIsNone(self.d.auth)
        self.turn(200)
        self.assertEqual(len(self.b.requests), 1)

    def awaiting_last_call(self, start):
        self.now = min(at(hms=start), at(hms="14:49:00"))
        self.start({"config": {"tokenLimit": 250000}})
        self.now = at(hms=start)
        self.b.drain()
        for _ in range(25):
            self.now += timedelta(seconds=15)
            self.d.auth.limits.starts.clear()
            self.d.poll(self.now)

            def deciding():
                job = self.d.tasks.get(cloud_jobs.CALL)
                return job and job[3]["stage"] == "decide"

            for name in list(self.b.jobs):
                if deciding():
                    break
                if name in self.b.jobs:
                    self.b.finish(name)
            if deciding():
                return
            self.b.drain()
        self.fail("test did not reach a decision")

    def check_late_response(self, when, *, polled):
        self.now = at(hms=when)
        if polled:
            self.d.poll(self.now)
        self.assertIn(cloud_jobs.CALL, self.b.jobs)
        self.b.finish(cloud_jobs.CALL)
        s = audit.read(self.db)
        self.assertEqual(s["today"]["calls"], 10)
        self.assertEqual(s["today"]["reports"], 10)
        self.assertEqual(s["today"]["outputTokens"], 2000)
        self.assertEqual(s["today"]["decisions"], 0)
        self.assertFalse(s["pending"])
        self.assertFalse(usage.stop(s))
        self.assertIn("跨交易时段", s["message"])
        self.assertFalse(self.b.errors)

    def test_answer_at_lunch_counts_usage_but_never_queues_an_order(self):
        self.awaiting_last_call("11:26:42")
        self.check_late_response("11:30:01", polled=True)
        self.now = at(hms="13:00:10")
        for _ in range(4):
            self.turn()
        self.assertEqual(len(self.actions), 2)
        self.assertIn("13:0", self.actions[1]["now"])
        self.assertEqual(audit.read(self.db)["today"]["decisions"], 1)

    def test_queued_reply_waking_after_lunch_is_still_a_morning_decision(self):
        self.awaiting_last_call("11:26:42")
        self.check_late_response("13:00:10", polled=False)

    def test_at_closing_auction_only_provider_usage_is_accepted(self):
        self.awaiting_last_call("14:53:42")
        self.check_late_response("14:57:00", polled=True)

    def test_retry_after_cannot_turn_into_a_late_trade(self):
        s = self.fail_first(429, 6 * 3600)
        self.assertIn("超过", s["today"]["modelStop"])
        self.now = at(hms="14:55:00")
        self.turn(0)
        self.assertEqual(len(self.b.requests), 1)
        self.now = at(hms="15:05:00")
        self.turn(0)
        self.turn(60)
        self.assertEqual(audit.read(self.db)["daily"][0]["decisions"], 0)
        self.now = at("2026-12-15")
        self.turn()
        self.turn()
        self.turn()
        self.assertGreater(len(self.b.requests), 1)
        self.assertEqual(self.b.requests[1]["day"], "2026-12-15")

    def test_order_rejected_if_original_decision_tick_later_contested_even_after_outage(self):
        self.start()
        for _ in range(20):
            self.turn()
            s = audit.read(self.db, active=True)
            if s["pending"]:
                break
        order = s["pending"][0]
        self.d.tick_error = self.now
        earlier = datetime.fromisoformat(order["sample"])
        self.a.db.save_quotes([quote(earlier, LAST, 10)])
        self.a.db.save_quotes([quote(earlier, LAST, 10.1)])
        self.now += timedelta(seconds=10)
        cloud_results.mark(self.d, s, self.now, [], dict(decision=False))
        s = audit.read(self.db, active=True)
        self.assertEqual(s["today"]["rejected"], 1)
        self.assertFalse(s["pending"])
        self.assertIn("冲突", s["sample"]["rows"][LAST]["issue"])
        self.turn()
        self.assertFalse(audit.read(self.db)["book"]["trades"])
        self.now = at(hms="15:00:01")
        self.turn()
        self.turn()
        self.assertEqual(audit.read(self.db)["daily"][0]["choice"]["buy"]["count"], 0)

    def test_cancelled_midday_research_reopens_when_trading_resumes(self):
        self.start()
        self.b.drain()
        s = audit.read(self.db, active=True)
        s["candidates"] = [dict(code=LAST)]
        cloud_jobs.enrich_early(self.d, s, self.now)
        self.assertIn(LAST, self.d.attempted)
        old = self.b.jobs[cloud_jobs.SERIES]
        self.now = at(hms="11:31:00")
        cloud_jobs.advance(self.d, s, self.now)
        self.assertTrue(old.is_set())
        self.assertNotIn(LAST, self.d.attempted)
        self.now = at(hms="13:10:00")
        cloud_jobs.enrich_early(self.d, s, self.now)
        self.assertIsNot(old, self.b.jobs[cloud_jobs.SERIES])

    def test_compare_and_swap_rolls_back_account_and_audit_together(self):
        self.start()
        original = audit.read(self.db)
        old = deepcopy(original)
        self.control("pause")
        with self.assertRaises(ValueError):
            audit.save(self.db, old)
        s = audit.read(self.db)
        self.assertEqual(s["status"], "paused")
        self.db.execute("""CREATE TRIGGER fail50 BEFORE INSERT ON evidence50
            BEGIN SELECT raise(ABORT,'failed'); END""")
        cloud_engine.control(s, "end", self.now)
        with self.assertRaisesRegex(Exception, "failed"):
            audit.save(self.db, s)
        self.assertEqual(audit.read(self.db)["status"], "paused")
