"""Cloud-boundary tests. No credentials, real network, live usage or charges."""

import json
import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import anonymous_protocol as blind
from radar.ai import historical_engine, providers
from radar.ai import historical_trials as lab
from radar.app import core
from radar.base import timing
from radar.market import dataset, snapshots
from radar.strategy import formulas, versions
from tests.unit.test_sim32 import DAYS, ZERO, _rule

SECRET = "fixture-credential55"
PROFILE = dict(consent=True, provider="openai", model="gpt-5.4-mini", key=SECRET)
PARAMS = dict(
    kind="cloud",
    capital=100000,
    calls=20,
    rateIn=1,
    rateOut=2,
    selection="all",
    pool="market",
    start=DAYS[1],
    end=DAYS[5],
    tokens=100000,
    costs=ZERO,
)


def live(home, size=12, n=6):
    Path(home, "mode").write_text("live")
    c = core.Core(home)
    db = c.db.connection
    codes = [f"60{x:04}" for x in range(1, min(999, size) + 1)]
    if size > 999:
        codes.extend(
            f"{pre}{x:03}"
            for pre in ("000", "001", "002", "003", "601", "603", "605")
            for x in range(1, 1000)
        )
        codes = codes[:size]
    with db, patch.object(snapshots, "MIN_LIST", 1):
        for i, d in enumerate(DAYS[:n]):
            quotes = {}
            for j, key in enumerate([*codes, snapshots.INDEX]):
                prev = round(10 + ((j % 9) - 4) * (i - 1) / 100, 2)
                price = round(10 + ((j % 9) - 4) * i / 100, 2)
                quotes[key] = dict(
                    code=key,
                    name="私有示例" + str(j),
                    price=price,
                    prev=prev,
                    open=prev,
                    high=11,
                    low=9,
                    volume=100000 + j,
                    amount=1100000 + j * 10000,
                    time=d + " 15:00:00",
                    source="不可上传",
                )
            frame = dict(
                quotes=quotes, complete=True, phase=timing.CLOSED, observed=d + " 16:00:00", listed=size
            )
            assert dataset.capture(
                db,
                dict(day=d, names={k: quotes[k]["name"] for k in codes}, complete=True),
                frame,
                json.dumps(frame),
            )
    return c


def no(*args):
    pass


def fake_response(address, secret, payload, token):
    return dict(
        model="safe-model-2026",
        usage=dict(prompt_tokens=500, completion_tokens=48, total_tokens=548),
        choices=[
            dict(
                finish_reason="stop",
                message=dict(
                    role="assistant",
                    content=blind.demo_reply(json.loads(payload["messages"][1]["content"])),
                ),
            )
        ],
    )


class Cases(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.c = live(t.name)
        self.addCleanup(self.c.db.close)
        self.db = self.c.db.connection
        self.path = self.c.home / "live.sqlite3"
        self.p = historical_engine.parameters(self.db, PARAMS)
        self.world = historical_engine.prepare(self.path, "live", self.p, Event(), no)

    def test_only_whitelisted_buckets_in_real_transport_payload(self):
        sent = []

        def chat(address, secret, payload, token):
            self.assertEqual(secret, SECRET)
            self.assertNotIn("tools", payload)
            self.assertNotIn("web_search_options", payload)
            self.assertEqual(len(payload["messages"]), 2)
            for bad in [
                SECRET,
                "私有示例",
                "不可上传",
                "2025-",
                "600001",
                "code",
                "notes",
                "stopLoss",
                "capital",
                "100000",
            ]:
                self.assertNotIn(bad, json.dumps(payload, ensure_ascii=False))
            sent.append(payload["messages"][1]["content"])
            return fake_response(address, secret, payload, token)

        preview = historical_engine.preview(self.world, self.p)
        with patch("radar.ai.transport.chat", side_effect=chat):
            report, blob = lab.run(
                self.world, self.p, Event(), no, Event(), lab.Credential(PROFILE, providers._Limits())
            )
        self.assertEqual(len(sent), 4)
        self.assertEqual(sent[0], preview["first"])
        self.assertEqual(report["state"], "done")
        self.assertEqual(report["usage"]["accepted"], 4)
        self.assertEqual(report["usage"]["reports"], 4)
        self.assertEqual(report["usage"]["versions"], ["safe-model-2026"])
        self.assertEqual(report["usage"]["estimated"], 0.002384)
        self.assertGreater(report["metrics"]["filled"], 0)
        db = self.db
        key = lab.begin(db, dict(title="安全演练"))
        lab.finish(db, key, "done", dict(metrics=report["metrics"]), blob)
        raw = lab.archived(db, key)
        self.assertNotIn(SECRET, json.dumps(raw))
        self.assertEqual(lab.audit(raw, 0)["prompt"], sent[0])
        self.assertNotEqual(
            self.world.ids.map, historical_engine.prepare(self.path, "live", self.p, Event(), no).ids.map
        )
        self.assertTrue(all(o["signal"] < o["date"] for o in raw["ledger"]["orders"]))

    def test_plan_historical_no_tariff_but_still_blinded_and_measured(self):
        from tests.support.planfixture662 import ACCESS, MODEL, REFRESH, Routes, connected, historical

        b = SimpleNamespace(core=self.c, jobs={})
        models = providers.Desk(b)
        plan = models.access.plan = connected()
        profile = lab.Credential(
            dict(consent=True, provider="chatgpt", model=MODEL, session=plan.id),
            models._limits,
            models.access,
        )
        x = {k: v for k, v in PARAMS.items() if not k.startswith("rate")}
        with self.assertRaises(ValueError):
            historical_engine.parameters(self.db, dict(x, plan=True))
        params = historical_engine.parameters(self.db, x, plan=True)
        preview = historical_engine.preview(self.world, params)
        self.assertIsNone(preview["estimate"])
        self.assertIsNone(preview["limit"])
        routes = Routes()
        routes.hook = historical
        with routes.stub(), patch("radar.ai.transport.chat", side_effect=AssertionError("fallback")):
            report, blob = lab.run(self.world, params, Event(), no, Event(), profile)
        self.assertEqual(report["state"], "done")
        self.assertEqual(report["usage"]["versions"], [MODEL])
        self.assertEqual(report["usage"]["reports"], 4)
        self.assertIsNone(report["usage"]["estimated"])
        self.assertGreater(report["metrics"]["filled"], 0)
        self.assertEqual(len(routes.sent), 4)
        self.assertEqual(
            json.loads(routes.packet(0)[2]["input"][0]["content"]), json.loads(preview["first"])
        )
        for i in range(4):
            outgoing = json.dumps(routes.packet(i)[2], ensure_ascii=False)
            for bad in (
                "私有示例",
                "600001",
                "code",
                "notes",
                "2025-",
                "capital",
                "100000",
                ACCESS,
                REFRESH,
            ):
                self.assertNotIn(bad, outgoing)
        for secret in (ACCESS, REFRESH, plan.id, plan.identity):
            self.assertNotIn(secret, str(lab.run_history.unpack(blob)))

    def test_missing_usage_cap_and_bad_provider_text(self):
        count = 0

        def service(*_):
            nonlocal count
            count += 1
            raise RuntimeError("不得保存 " + SECRET)

        profile = lab.Credential(PROFILE, providers._Limits())
        with patch("radar.ai.transport.chat", side_effect=service):
            r, blob = lab.run(self.world, self.p, Event(), no, Event(), profile)
        self.assertEqual(count, 1)
        self.assertEqual(r["state"], "budget")
        self.assertNotIn(SECRET, str(r))
        self.assertNotIn(SECRET, str(lab.run_history.unpack(blob)))
        p = dict(self.p, tokens=1000)
        with patch("radar.ai.transport.chat", side_effect=fake_response):
            r, _ = lab.run(self.world, p, Event(), no, Event(), profile)
            self.assertEqual(r["state"], "budget")
            self.assertEqual(r["usage"]["attempted"], 2)
        self.assertFalse(historical_engine.preview(self.world, dict(self.p, calls=1))["allowed"])

    def test_paused_stop_and_revoked(self):
        stop, paused = Event(), Event()
        profile = lab.Credential(PROFILE, providers._Limits())
        ctrl = lab.Control(stop, paused, profile, no)
        self.assertTrue(ctrl.can_send())
        paused.set()
        self.assertFalse(ctrl.can_send())
        stop.set()
        with self.assertRaises(InterruptedError):
            ctrl.checkpoint()
        with patch("radar.ai.transport.chat", side_effect=AssertionError("network")) as call:
            p, _ = lab.run(self.world, self.p, stop, no, paused, profile)
            self.assertEqual(p["state"], "stopped")
            self.assertNotIn("metrics", p)
            profile.revoke()
            p, _ = lab.run(self.world, self.p, Event(), no, Event(), profile)
            self.assertEqual(p["state"], "stopped")
            call.assert_not_called()
        self.assertFalse(profile.session.secret)

    def test_scope_and_settings_validation(self):
        for x in (
            dict(provider="ollama"),
            dict(auth="none"),
            dict(consent=False),
            dict(model="gpt-4o-search-preview"),
            dict(model=SECRET),
            dict(provider="compatible", endpoint="http://127.0.0.1:11434/v1"),
        ):
            with self.assertRaises(ValueError):
                lab.Credential(dict(PROFILE, **x), providers._Limits())
        for x in (
            dict(pool="watch"),
            dict(pool="positions"),
            dict(pool="local"),
            dict(calls=True),
            dict(rateIn=0),
            dict(tokens=-1),
        ):
            with self.assertRaises(ValueError):
                historical_engine.parameters(self.db, dict(PARAMS, **x))
        with self.assertRaises(ValueError):
            historical_engine.prepare(self.path, "live", dict(self.p, end=DAYS[7]), Event(), no)
        with self.assertRaises(ValueError):
            historical_engine.prepare(self.path, "live", dict(self.p, end=DAYS[1]), Event(), no)

    def test_local_saved_rule_and_confirmed_formula_need_no_network(self):
        v = versions.build("balance", "market")
        v.update(factors=[dict(key="price", weight=100, required=True, direction="high")], minScore=0)
        key = versions.save(self.db, v)["id"]
        rule = formulas._save(self.db, dict(_rule(), name="已确认的本地草稿"))
        with patch("radar.ai.providers.generate", side_effect=AssertionError("cloud")) as send:
            for fixed in [f"saved-{key}", f"rule-{rule}"]:
                p = historical_engine.parameters(
                    self.db, dict(PARAMS, kind="fixed", fixed=fixed, useSaved=fixed.startswith("saved"))
                )
                world = historical_engine.prepare(self.path, "live", p, Event(), no)
                report, blob = lab.run(world, p, Event(), no, Event(), None)
                self.assertEqual(report["requests"], 0)
                self.assertFalse(lab.run_history.unpack(blob)["aliases"])
                self.assertEqual(report["state"], "done")
        send.assert_not_called()

    def test_preview_must_be_one_use_and_cost_approved(self):
        class Hub:
            def run(self, name, work):
                self.work = work
                self.name = name
                self.token = b.jobs[name] = Event()
                return {}

            def complete(self):
                d.receive(self.name, "done", self.work(self.token, no), self.token)

        b = SimpleNamespace(
            core=self.c,
            jobs={},
            hub=Hub(),
            send=lambda **x: None,
            services=SimpleNamespace(scanner_active=lambda: False),
            plus=SimpleNamespace(desks={providers: SimpleNamespace(_limits=providers._Limits())}),
        )
        d = lab.Desk(b)
        d.configure("profile55", PROFILE)
        with patch("radar.ai.transport.chat", side_effect=fake_response) as chat:
            d.prepare(PARAMS)
            b.hub.complete()
            first = d.home()["preview"]
            chat.assert_not_called()
            request = dict(ticket=first["ticket"], confirm=True, privacy=True)
            with self.assertRaises(ValueError):
                d.start(request)
            request["cost"] = True
            with self.assertRaises(ValueError):
                d.start(request)
            d.prepare(PARAMS)
            b.hub.complete()
            request["ticket"] = d.home()["preview"]["ticket"]
            with (
                patch("radar.base.timing.time.time", return_value=d.ticket[1][1] + lab.TTL),
                self.assertRaises(ValueError),
            ):
                d.start(request)
            chat.assert_not_called()
            d.prepare(PARAMS)
            b.hub.complete()
            request["ticket"] = d.home()["preview"]["ticket"]
            d.start(request)
            b.hub.complete()
            self.assertEqual(chat.call_count, 4)
            with self.assertRaises(ValueError):
                d.start(request)
            self.assertEqual(d.home()["items"][0]["state"], "done")
            d.detach()
            self.assertFalse(d.profiles)


class Protocol(unittest.TestCase):
    def test_structured_answer_evidence_checked(self):
        key = "QABCDEF"
        portfolio = dict(cash=100, positions={})
        p = blind.request(1, "decide", [key], {key: [5, 1, 3, 5, None, 1, 1, 5, 1]}, portfolio)
        order = dict(id=key, side="buy", size=5, motive="momentum", refs=["day:5", "risk:1"])
        valid = dict(hold="trade", orders=[order])
        self.assertEqual(blind.parse(json.dumps(valid), p), valid)
        for bad in (
            dict(size=True),
            dict(id="600519"),
            dict(motive="risk"),
            dict(refs=["day:5", "flow:3"]),
            dict(refs=["day:5", "day:5"]),
            dict(refs=["day:4", "risk:1"]),
            dict(refs=["week:1", "risk:1"]),
            dict(side="sell"),
            dict(note="额外叙述"),
        ):
            with self.subTest(bad=bad), self.assertRaises(blind.Rejected):
                blind.parse(json.dumps(dict(valid, orders=[dict(order, **bad)])), p)
        for raw in (
            '{"orders":[],"orders":[],"hold":"patient"}',
            "bad",
            json.dumps(dict(valid, orders=[order, order])),
        ):
            with self.assertRaises(blind.Rejected):
                blind.parse(raw, p)
        for k in ("600519", "2025-04-08", "QABC01X"):
            with self.assertRaises(ValueError):
                blind.request(1, "scout", [k], {k: [1] * len(blind.FEATURES)}, portfolio)

    def test_all_members_scouted_once_at_first_level(self):
        from radar.backtest import portfolio_book

        ids = blind.Identifiers()
        data = {ids.alias(str(i)): [5] * len(blind.FEATURES) for i in range(5200)}
        seen = []

        def ask(stage, system, user, usage):
            p = json.loads(user)
            seen.append(p)
            return blind.demo_reply(p)

        agent = blind.Agent(dict(selection="all", sample=True, calls=100, tokens=50000), ids, ask)
        book = portfolio_book.Book(versions.build())
        orders, _, n = agent.decide(data, 1, book)
        self.assertEqual(n, 5200)
        self.assertEqual(len(seen), blind.upper(5200, "all"))
        self.assertEqual({c[0] for p in seen[:65] for c in p["candidates"]}, set(data))
        self.assertTrue(orders)
        self.assertEqual(len(blind.bins(data, "short", {})), 40)
        self.assertEqual(blind.upper(5200, "short"), 1)
