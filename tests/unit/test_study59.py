"""Read-only behavior reports, comparable experiments, and versioned close evidence."""

import json
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import behavior as b
from radar.ai import experiment_replay as d
from radar.ai import historical_engine as trial55
from radar.ai import historical_trials as ep
from radar.ai import training_desk as study59
from radar.app import core, workspace_results
from radar.market import dataset as point52
from radar.portfolio import account as account37
from radar.portfolio import personal_evidence as day59
from tests.unit import test_daily50 as daily
from tests.unit import test_diary20 as diary
from tests.unit import test_strategy54 as strategy


def noop(*_):
    pass


def statement(c):
    a = account37
    _, s = a.preview(c, *a.fmt.mapped(a.sample()), "演示样例")
    a.commit(c, s, dict(token=s["token"], confirm=True))


def experiment(c, kind="sample"):
    db = c.db.connection
    token = threading.Event()
    p = trial55.parameters(db, dict(point52.defaults(c)["form"], kind=kind))
    world = trial55.prepare(c.home / "demo.sqlite3", "demo", p, token, noop)
    data = ep.summary(world, p, None)
    k = ep.begin(db, data)
    report, body = ep.run(world, p, token, noop, threading.Event(), None)
    ep.finish(db, k, report["state"], dict(data, metrics=report["metrics"]), body)
    return k


class Exercise(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.c = core.Core(t.name)
        self.addCleanup(lambda: self.c.db.close())
        self.db = self.c.db.connection
        self.path = self.c.home / "demo.sqlite3"
        self.token = threading.Event()

    def trial(self, kind="sample"):
        self.source = experiment(self.c, kind)
        self.case = d.prepare(self.path, "demo", self.source, self.token, noop)
        self.key = d.begin(self.db, self.case)
        self.x = dict(id=self.key)
        return d.view(self.db, self.x)

    def test_bare_anonymous_then_restore_replay_and_ledger(self):
        r = self.trial()
        self.assertGreater(r["total"], 0)
        self.assertEqual(set(r["rows"][0]), {"key", "bucket", "bins"})
        self.assertEqual(len(r["rows"][0]["bins"]), len(d.SORT))
        self.assertTrue(all(v is None or v in range(1, 6) for q in r["rows"] for v in q["bins"]))
        text = json.dumps(r, ensure_ascii=False)
        for key in (
            "fingerprint",
            "ledger",
            "name",
            "600036",
            "招商银行",
            "2025-",
            "2026-",
            "code",
            "reference",
            "source",
            "days",
        ):
            self.assertNotIn(key, text)
        alias = r["rows"][0]["key"]
        req = dict(
            id=self.key,
            orders=[dict(key=alias, side="buy", size=15)],
            step=0,
            tag="control",
            note="只在本地",
        )
        g = d.advance(self.db, req)
        self.assertEqual(g["step"], 1)
        self.assertTrue(g["updates"])
        self.assertNotIn("只在本地", json.dumps(g, ensure_ascii=False))
        with self.assertRaisesRegex(ValueError, "重复"):
            d.advance(self.db, req)
        with self.assertRaisesRegex(ValueError, "先完成"):
            d.retry(self.db, self.key)
        self.c.db.close()
        self.c = core.Core(self.path.parent)
        self.db = self.c.db.connection
        self.assertEqual(g, d.view(self.db, self.x))
        while not g["done"]:
            req = dict(id=self.key, step=g["step"], tag="mix", orders=[])
            if g["held"]:
                req["orders"].append(dict(key=g["held"][0]["key"], side="sell"))
            g = d.advance(self.db, req)
        self.assertIn("只在本地", g["turns"][0]["note"])
        self.assertIn(alias, g["names"])
        self.assertEqual(g["source"], self.source)
        self.assertEqual(len(g["turns"]), r["count"])
        self.assertEqual(g["reference"], ep.archived(self.db, self.source)["ledger"]["metrics"])
        self.assertEqual(g, d.view(self.db, self.x))
        k = d.retry(self.db, self.key)
        different = d.view(self.db, dict(id=k))
        self.assertNotIn(alias, json.dumps(different))
        self.assertEqual(different["step"], 0)
        self.assertTrue(d.home(self.db)["rounds"][-1]["score"])
        self.assertEqual(d.view(self.db, self.x), g)
        with patch.object(trial55, "prepare", side_effect=AssertionError("recomputed")):
            frozen = d.prepare(self.path, "demo", self.source, self.token, noop)
            self.assertNotIn("frames", frozen)
            self.assertGreater(d.begin(self.db, frozen), k)

    def test_fixed_and_malformed_instructions_cannot_move_forward(self):
        r = self.trial("fixed")
        alias = r["rows"][0]["key"]
        buy = dict(key=alias, side="buy", size=1)
        default = dict(id=self.key, step=0, tag="control", orders=[buy])
        invalid = [
            dict(step=True),
            dict(tag=[]),
            dict(note="a" * 221),
            dict(orders=[buy, buy]),
            dict(orders=[dict(buy, key="000001")]),
            dict(orders=[dict(buy, side="sell")]),
        ]
        invalid.extend(dict(orders=[dict(buy, size=v)]) for v in (True, 0, 1.5, "10", 1000))
        for change in invalid:
            with self.assertRaises(ValueError):
                d.advance(self.db, dict(default, **change))
        self.assertEqual(r, d.view(self.db, self.x))
        filtered = d.view(self.db, dict(self.x, term=alias.lower(), desc=False, order="risk"))
        self.assertEqual(filtered["matched"], 1)
        self.assertEqual(filtered["rows"], r["rows"][:1])
        for bad in [dict(id=True), dict(page=-1), dict(desc=0), dict(order="pnl"), dict(term="z" * 19)]:
            with self.assertRaises(ValueError):
                d.view(self.db, dict(self.x, **bad))
        while not r["done"]:
            r = d.advance(self.db, dict(id=self.key, step=r["step"], orders=[], tag="review"))
        self.assertEqual(r["metrics"]["filled"], 0)
        self.assertEqual(r["metrics"]["pnl"], 0)

    def test_incompatible_datasets_and_cancellation(self):
        k = experiment(self.c)
        with self.assertRaisesRegex(ValueError, "当时"):
            d.prepare(self.path, "live", k, self.token, noop)
        with patch.object(trial55, "prepare", return_value=SimpleNamespace(fingerprint="other")):
            with self.assertRaisesRegex(ValueError, "不一致"):
                d.prepare(self.path, "demo", k, self.token, noop)
        self.token.set()
        with self.assertRaises(InterruptedError):
            d.prepare(self.path, "demo", k, self.token, noop)
        self.assertFalse(d.home(self.db)["rounds"])

    def test_local_and_history_sources_stay_separate(self):
        statement(self.c)
        for kind in ("sample", "fixed"):
            k = experiment(self.c, kind)
            a = b.worker(self.path, "demo", dict(source="history", id=k), self.token)
            m = ep.archived(self.db, k)["ledger"]["metrics"]
            self.assertEqual(
                (a["ending"], a["failed"], a["fills"]), (m["ending"], m["failed"], m["filled"])
            )
            self.assertAlmostEqual(a["fees"], m["fees"], places=2)
            self.assertEqual(a["closed"], m["closed"])
        before = account37.entries(self.db)
        a = b.worker(self.path, "demo", dict(source="personal"), self.token)
        self.assertEqual(account37.entries(self.db), before)
        self.assertEqual((a["closed"], a["net"], a["open"]), (3, 591.42, 1))
        self.assertEqual(a["plan"], dict(planned=3, deviations=2, paired=3, difference=-229.24))
        self.assertAlmostEqual(sum(t["weight"] for t in a["weights"]), 100, 1)
        self.assertEqual(a["alternative"]["pairs"], 2)
        self.assertEqual(b.worker(self.path, "demo", dict(source="manual"), self.token)["fills"], 0)
        for v in [
            dict(source="missing"),
            dict(source="personal", id=True),
            dict(source="history", id=0),
            dict(source="manual", id=1),
            dict(source="history", id=-1),
        ]:
            with self.assertRaises(ValueError):
                b.analyze(self.db, "demo", v)
        self.token.set()
        with self.assertRaises(InterruptedError):
            b.worker(self.path, "demo", dict(source="personal"), self.token)

    def test_realtime_ledgers_local_and_cloud(self):
        from datetime import timedelta

        from radar.ai import audit as audit50
        from radar.ai import cloud_engine as paper50
        from radar.ai import quant_controller as quant47
        from radar.backtest import execution_ledger as ledger47
        from tests.unit import test_cloud50 as cloud
        from tests.unit import test_quant47 as q

        s = q.account()
        q.observe(s)
        q.observe(s, 2, price=9.2)
        quant47._save(self.db, s)
        t = cloud.at()
        c = paper50.new({}, {}, t)
        cloud.accept(c, t)
        later = t + timedelta(seconds=5)
        paper50.mark(c, later, [cloud.quote(later)])
        audit50.save(self.db, c)
        for source, state, book in [("cloud", c, "book"), ("local", s, "ai")]:
            a = b.worker(self.path, "demo", dict(source=source, id=state["id"]), self.token)
            z = ledger47.summary(state[book], state["config"]["capital"] * 100)
            self.assertGreater(a["buys"], 0)
            self.assertEqual(a["fees"], z["fees"] / 100)
            self.assertEqual(a["net"] or 0, z["realized"] / 100)
            self.assertEqual(a["floating"], z["floating"] / 100)

    def test_counterfactual_uses_real_session_and_no_chain_from_skipped(self):
        def pair(start, end, pnl):
            return b._entry("000001", start, end, pnl, independent=True)

        events = [
            pair("2026-09-29", "2026-09-30", -100),
            pair("2026-10-08", "2026-10-09", -50),
            pair("2026-10-12", "2026-10-13", 60),
        ]
        a = b.pause(events[::-1])
        self.assertEqual(
            (a["pairs"], a["count"], a["actual"], a["instead"], a["gap"]), (3, 1, -90, -40, 50)
        )
        events[0]["independent"] = False
        z = b.pause(events)
        self.assertEqual(z["gap"], -60)
        self.assertIsNone(b.pause([])["gap"])

    def test_paging_is_cached_only_for_the_same_anonymous_day(self):
        r = self.trial()
        cache = {}
        self.assertEqual(d.view(self.db, self.x, cache), r)
        with patch.object(d, "_frame", side_effect=AssertionError("reloaded")):
            for order in d.SORT:
                v = d.view(self.db, dict(self.x, page=1, order=order), cache)
                self.assertEqual(v["step"], 0)
                self.assertNotIn("frame", cache["public"])
        d.advance(self.db, dict(self.x, step=0, tag="review", orders=[]))
        self.assertEqual(d.view(self.db, self.x, cache)["step"], 1)
        self.assertEqual(cache["stamp"][1], 1)

    def test_learning_account_is_selected_not_baseline(self):
        from radar.backtest import walk_forward as ml

        x = ml.home(self.c)["form"]
        v = ml.research(point52.Dataset(self.db, "demo", x), x)
        ml.save(self.db, v)
        info = b.worker(self.path, "demo", dict(source="learning", id=v["runId"]), self.token)
        metrics = v["metrics"][x["style"]]
        self.assertEqual(info["ending"], metrics["ending"])
        self.assertEqual(info["fills"], metrics["filled"])
        self.assertEqual(info["fees"], metrics["fees"])
        self.assertEqual(len(b.menu(self.db, "demo")["choices"]["learning"]), 1)


class Archive(unittest.TestCase):
    setUp = daily.App.setUp
    launch = daily.App.launch
    seed = daily.App.seed
    calculate = daily.App.calculate

    def test_full_list_edition_is_immutable_and_private(self):
        self.seed()
        for i in range(34):
            self.core.db.watch(f"601{i:03}", "自选", "私人备注")
        self.core.db.watch("600002", "黑名单", "隐藏")
        r = self.calculate()
        workspace_results.received_close(self.d, r)
        workspace_results.received_close(self.d, r)
        day = r[0]["day"]

        def read(**v):
            return day59.page(self.db, dict(dict(day=day, revision=1, tab="watch"), **v))

        first = read()
        self.assertEqual((first["total"], first["pages"]), (35, 3))
        self.assertNotIn("私人备注", json.dumps(first, ensure_ascii=False))
        self.assertTrue(read(page=2)["rows"][0]["missing"])
        self.assertEqual(read(tab="holdings")["total"], 2)
        self.assertEqual(read(tab="trades")["total"], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM closes50").fetchone()[0], 1)
        self.core.db.watch("601001", "黑名单", "不再关注")
        workspace_results.received_close(self.d, self.calculate())
        self.assertEqual(read(revision=2)["total"], 34)
        self.assertEqual(read(), first)
        for change in (
            dict(tab="favorites"),
            dict(revision=0),
            dict(revision=True),
            dict(revision=3),
            dict(page=-1),
            dict(page=10),
        ):
            with self.assertRaises(ValueError):
                read(**change)

    def test_statement_details_include_no_reference_or_strategy(self):
        self.seed()
        with self.db:
            self.db.execute("INSERT INTO batches37 VALUES(1,'import',?,1,'')", (daily.stamp(daily.D),))
            x = daily.broker37.normalize(
                dict(
                    date=daily.DATE,
                    time="11:00:00",
                    ref="个人流水号",
                    strategy="私人策略",
                    side="buy",
                    price="10.10",
                    qty=200,
                    fee="5",
                    code=daily.S,
                ),
                daily.D,
            )
            self.db.execute(
                "INSERT INTO fills37(batch,signature,body,active) VALUES (1,?,?,1)", ("x", daily.dump(x))
            )
        v = self.calculate()
        workspace_results.received_close(self.d, v)
        row = day59.page(self.db, dict(day=daily.DATE, revision=1, tab="trades"))["rows"][0]
        self.assertEqual((row["gross"], row["fees"], row["qty"]), (2020, 5, 200))
        self.assertNotIn("个人流水号", str(row))
        self.assertNotIn("私人策略", str(row))

    def test_bad_digest_rolls_back_related_writes(self):
        self.seed()
        value = self.calculate()
        value[-1]["archive59"]["digest"] = "bad"
        with self.assertRaisesRegex(ValueError, "版本"):
            workspace_results.received_close(self.d, value)
        for q in ("SELECT COUNT(*) FROM day59", "SELECT COUNT(*) FROM closes50"):
            self.assertEqual(self.db.execute(q).fetchone()[0], 0)

    def test_background_result_guarded_by_database_and_token(self):
        self.b.services.scanner_active = lambda: False
        desk = study59.Desk(self.b)
        desk.request("calc59", dict(source="manual"))
        with self.assertRaises(ValueError):
            desk.request("prepare59", dict(source=1))
        t = self.b.jobs["habits59"]
        desk.receive("habits59", "done", {}, threading.Event())
        self.assertIn("habits59", self.b.jobs)
        desk.request("stop59", dict(job="habits59"))
        self.assertTrue(t.is_set())
        desk.receive("habits59", "error", "cancelled", t)
        self.assertIn("停止", desk.request("habits59", {})["errorText"])
        desk.request("calc59", dict(source="personal"))
        t = self.b.jobs["habits59"]
        result = self.pending["habits59"](t, noop)
        desk.receive("habits59", "done", result, t)
        self.assertEqual(desk.request("habits59", {})["report"]["fills"], 0)
        with self.assertRaises(ValueError):
            desk.request("habitPage59", dict(id=0, source="manual"))
        desk.request("prepare59", dict(source=1))
        t = self.b.jobs["preparing59"]
        desk.detach()
        desk.receive("preparing59", "done", {"bad": True}, t)
        self.assertTrue(t.is_set())
        self.assertIsNone(desk.game)
        self.assertIsNone(desk.last)


class Diaries(unittest.TestCase):
    setUp = diary.Diary.setUp
    manual = diary.Diary.manual
    call = diary.Diary.call
    frozen = diary.Diary.frozen
    paper = diary.Diary.paper
    order = diary.Diary.order
    step = diary.Diary.step
    create = diary.Diary.create

    def test_diary_and_partial_sales(self):
        self.create()
        self.manual(note="用户隐私")
        self.order("buy", 200)
        self.step()
        self.order("sell", 100)
        self.step()
        self.order("sell", 100)
        self.step()
        before = self.frozen()
        path = self.home / "demo.sqlite3"
        man = b.worker(path, "demo", dict(source="manual"), None)
        paper = b.worker(path, "demo", dict(source="paper", id=1), None)
        self.assertEqual(self.frozen(), before)
        self.assertEqual(man["net"], 89.5)
        self.assertNotIn("用户隐私", str(man))
        self.assertEqual((paper["buys"], paper["sells"], paper["open"]), (1, 2, 0))
        self.assertEqual(paper["alternative"]["pairs"], 0)
        self.assertEqual(
            paper["fees"], self.db.execute("SELECT sum(fees) FROM paper16_trades").fetchone()[0] / 100
        )


class Strategy(unittest.TestCase):
    setUp = strategy.Forward.setUp

    def test_custom_ledger(self):
        from radar.app import research_desk as research52
        from radar.backtest import run_history as log54
        from radar.strategy import versions as s

        p = s.prepare(self.db, dict(id=1, start=strategy.DAYS[0], end=strategy.DAYS[4]))
        r = research52.compute(self.path, "live", "validate", p, threading.Event(), noop)
        with self.db:
            k = log54.save(self.db, r, "history")
        a = b.worker(self.path, "live", dict(source="custom", id=k), None)
        self.assertEqual(a["ending"], r["metrics"]["ending"])
        self.assertEqual(a["open"], r["metrics"]["held"])
        self.assertEqual(b.menu(self.db, "live")["choices"]["custom"][0]["id"], k)
