"""A frozen exercise may be prepared online. Playback and restarts never contact a quote provider."""

import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from random import Random
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from radar.app import core
from radar.base import timing
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.portfolio import blind_replay as replay23
from radar.portfolio import exercise as practice50
from radar.portfolio.exercise import JOB
from tests.unit.test_cloud50 import directory
from tests.unit.test_daily50 import quote
from tests.unit.test_replay23 import CODE, DAYS, series

NOW = datetime.fromisoformat("2026-12-14 11:10:00")
FIXED = dict(code=CODE, days=5, start=DAYS[60], fixed=True)


def raw(code=CODE):
    return [dict(b, code=code, source="腾讯证券") for b in series()]


class ExerciseCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.c = core.Core(tmp.name)
        self.addCleanup(lambda: self.c.db.close())
        self.c.switch("live")
        self.db = self.c.db.connection
        self.c.q[CODE] = quote(CODE, t=NOW, name="训练示例")
        self.path = self.c.home / "live.sqlite3"
        self.cfg = replay23.parameters(FIXED, str(NOW.date()))
        self.clock = self.stub(timing, "now", return_value=NOW)
        self.stub(feeds, "get_text", side_effect=AssertionError("offline only"))
        self.q = self.stub(feeds, "fetch_quotes", return_value=[])
        self.h = self.stub(feeds, "fetch_history_range", return_value=raw())
        self.discovery = self.stub(market50, "discover", return_value=directory(NOW))
        self.sent = []
        self.b = SimpleNamespace(
            core=self.c,
            jobs={},
            hub=SimpleNamespace(run=self.launch),
            send=lambda **kw: self.sent.append(kw),
        )
        self.d = practice50.Desk(self.b)
        self.token = Event()

    def stub(self, mod, key, **kwargs):
        m = patch.object(mod, key, **kwargs)
        self.addCleanup(m.stop)
        return m.start()

    def launch(self, name, work):
        self.work = work
        self.token = self.b.jobs[name] = Event()

    def prepare(self, cfg=None, network=True, names=None):
        return practice50.prepare(
            self.path,
            cfg or self.cfg,
            names or {CODE: "训练示例"},
            NOW,
            network,
            self.token,
            lambda *_: None,
        )

    def read(self, op="replayGet", **kw):
        return replay23.request(self.c, op, kw)

    def saved(self):
        return self.db.execute("SELECT count(*) FROM replay23_runs").fetchone()[0]

    def start(self, task=1, network=True, plan=None):
        return self.d.request(
            "startPractice50", dict(mode="live", task=task, network=network, plan=plan or FIXED)
        )

    def render(self):
        return self.work(self.token, lambda k, v: self.d.receive(JOB, k, v, self.token))

    def finish(self):
        self.d.receive(JOB, "done", self.render(), self.token)
        return self.sent[-1]["practice50"]


class Exercise(ExerciseCase):
    def test_precise_range_and_offline_resume_in_separate_library(self):
        self.start()
        reply = self.finish()
        key = reply["id"]
        self.h.assert_called_once_with(CODE, DAYS[0], DAYS[64], cancel=self.token, include_source=True)
        self.assertFalse(self.q.called)
        self.assertFalse(self.discovery.called)
        self.assertNotIn(CODE, str(self.sent))
        self.assertEqual(self.db.execute("SELECT count(*) FROM bars").fetchone()[0], 0)
        self.assertNotIn("内部标记", self.db.execute("SELECT snapshot FROM replay23_runs").fetchone()[0])
        g = self.read(id=key)
        for i, action in enumerate(("buy", "sell", "hold", "hold", "hold")):
            self.assertTrue(g["online"])
            self.assertFalse(g["code"])
            self.assertFalse(g["start"])
            self.assertNotIn("download", g)
            self.assertEqual(len(g["bars"]), 60 + i)
            for secret in ("训练示例", "内部标记", CODE, DAYS[0], DAYS[-1], "腾讯证券"):
                self.assertNotIn(secret, json.dumps(g, ensure_ascii=False))
            g = self.read("replayStep", id=key, step=i, action=action, qty=100 if i < 2 else 0)
            if i == 1:
                self.c.switch("demo")
                self.assertFalse(self.read("replayHome")["history"])
                self.c.switch("live")
                g = self.read(id=key)
        self.assertTrue(g["finished"])
        self.assertEqual(g["download"]["source"], "腾讯证券")
        self.assertEqual(g["name"], "训练示例")
        self.assertEqual(g["pnl"], -12.52)
        a = self.read("replayBranch50", id=key, day=4)
        self.assertEqual(len(a["bars"]), 63)
        self.assertNotIn("download", a)
        self.assertEqual(self.h.call_count, 1)
        self.assertFalse(self.read("replayHome")["stocks"])

    def test_background_catalog_capped_counts_empty_cancel_and_watch(self):
        self.d.request("loadPractice50", dict(mode="live", task=15))
        self.assertEqual(self.finish()["home"]["stocks"], [])
        self.c.save_bars(CODE, series())
        self.c.db.watch(CODE, "训练自选", "私密备注")
        self.d.request("loadPractice50", dict(mode="live", task=16))
        old = self.token
        reply = self.render()
        self.d.request("stopPractice50", dict(mode="live", task=16))
        self.d.request("loadPractice50", dict(mode="live", task=17))
        self.d.receive(JOB, "done", reply, old)
        self.assertIs(self.b.jobs[JOB], self.token)
        home = self.finish()["home"]
        self.assertEqual(home["stocks"][0]["count"], 65)
        self.assertEqual(home["watch"][0]["count"], 65)
        self.assertNotIn("私密备注", str(self.sent))
        self.assertFalse(self.h.called or self.discovery.called or self.q.called)

    def test_network_never_implicit_or_enabled_in_demo(self):
        for v in (None, 1, [], "on"):
            with self.assertRaises(ValueError):
                self.start(network=v)
        for diff in (
            dict(code="60012345"),
            dict(watch=True),
            dict(reason="不应发出"),
            dict(days=3),
            dict(fixed=1),
        ):
            with self.assertRaises(ValueError):
                self.start(plan=dict(FIXED, **diff))
        self.start(network=False)
        self.assertIn("此前 60 根", self.finish()["error"])
        self.c.save_bars(CODE, series())
        self.start(network=False)
        self.assertTrue(self.finish()["id"])
        self.assertFalse(self.read(id=1).get("online"))
        self.assertFalse(self.h.called)
        self.assertFalse(self.discovery.called)
        self.c.switch("demo")
        with self.assertRaises(ValueError):
            self.start()

    def test_stale_completion_cancel_changed_scope_lock_and_error_sanitization(self):
        self.start()
        old = self.token
        snap = self.render()
        with self.assertRaises(ValueError):
            self.start(task=2)
        self.d.request("stopPractice50", dict(mode="live", task=2))
        self.assertFalse(old.is_set())
        self.d.request("stopPractice50", dict(mode="live", task=1))
        self.assertTrue(old.is_set())
        self.start(task=2)
        self.d.receive(JOB, "done", snap, old)
        self.assertIs(self.b.jobs[JOB], self.token)
        self.d.receive(JOB, "error", "历史行情 " + CODE + " 私人信息", self.token)
        self.assertNotIn(CODE, str(self.sent))
        self.start(task=3)
        self.b.sensitive = True
        self.d.receive(JOB, "done", snap, self.token)
        self.assertTrue(self.token.is_set())
        self.b.sensitive = False
        self.start(task=4)
        self.c.db.watch(CODE, "黑名单", "")
        self.d.receive(JOB, "done", snap, self.token)
        self.assertIn("训练范围", self.sent[-1]["practice50"]["error"])
        self.start(task=5)
        self.assertIn("没有可练习", self.finish()["error"])
        self.assertEqual(self.saved(), 0)

    def test_older_windows_cutoff_today_and_early_finish(self):
        cfg = replay23.parameters(dict(days=5, start="2005-01-04"), str(NOW.date()))
        start, end = practice50.interval(cfg, Random(1))
        self.assertEqual((date.fromisoformat(end) - date.fromisoformat(start)).days, 729)
        self.assertTrue(cfg["first"] <= start < end <= cfg["end"])
        t = datetime.fromisoformat(DAYS[-1] + " 15:10:00")
        q = quote(CODE, 10, t)
        for current in [
            {},
            dict(q, source="本地 CSV"),
            dict(q, code="000001"),
            dict(q, priceConflict=True),
            dict(q, price=10.5),
            dict(q, time=str(t + timedelta(seconds=1))),
        ]:
            self.assertFalse(
                practice50.select(raw(), current, CODE, DAYS[0], DAYS[-1], self.cfg, t, Random(0))
            )
        self.assertEqual(
            len(practice50.select(raw(), q, CODE, DAYS[0], DAYS[-1], self.cfg, t, Random(0))), 65
        )
        self.start()
        key = self.finish()["id"]
        self.read("replayStep", id=key, step=0, action="hold")
        g = self.read("replayFinish", id=key, step=1)
        self.assertEqual(g["end"], DAYS[60])
        self.assertNotIn(DAYS[64], str(g))
        self.assertNotIn("100064", str(g))

    def test_validation_rejects_invalid_non_public_or_incomplete_windows(self):
        for bad in (
            dict(code="000001"),
            dict(source="新浪财经"),
            dict(source="本地 CSV"),
            dict(adjusted=True),
            dict(volume=0),
            dict(volume=5.7),
            dict(finalized=False),
            dict(exRight=True),
            dict(prev=8),
            dict(suspended=True),
            dict(high=5),
            dict(date=DAYS[8]),
            dict(price=-1, open=10.002),
            dict(name="ST测试"),
        ):
            records = raw()
            records[30].update(bad)
            with self.subTest(bad=bad):
                self.assertFalse(
                    practice50.select(records, {}, CODE, DAYS[0], DAYS[-1], self.cfg, NOW, Random(0))
                )
        self.assertFalse(
            practice50.select(raw()[1:], {}, CODE, DAYS[0], DAYS[-1], self.cfg, NOW, Random(0))
        )
        with self.assertRaises(ValueError):
            self.prepare(dict(self.cfg, first=DAYS[2]))
        self.h.side_effect = feeds.FeedError("PRIVATE")
        self.start()
        result = self.finish()
        self.assertIn("历史行情", result["error"])
        self.assertNotIn("PRIVATE", str(self.sent))

    def test_conflict_before_and_during_download_never_replaces_an_import(self):
        self.start()
        snap = self.render()
        imported = dict(series()[3], open=9.95, source="本地 CSV")
        self.c.save_bars(CODE, [imported])
        self.d.receive(JOB, "done", snap, self.token)
        self.assertIn("不一致", self.sent[-1]["practice50"]["error"])
        with self.assertRaisesRegex(ValueError, "日线冲突"):
            self.prepare()
        self.assertEqual(self.saved(), 0)
        self.assertEqual(self.c.bars(CODE)[0]["open"], 9.95)

    def test_watch_privacy_random_reuse_scope_and_cancel(self):
        cfg = dict(self.cfg, code="", watch=True)
        with self.assertRaises(ValueError):
            self.prepare(cfg)
        self.c.db.watch(CODE, "训练自选", "私密备注")
        snap = self.prepare(cfg)
        self.assertEqual(snap["download"]["scope"], "本地自选")
        self.assertNotIn("私密备注", str(self.h.call_args))
        self.assertFalse(self.discovery.called)
        self.h.return_value = [{k: v for k, v in b.items() if k != "code"} for b in raw()]
        for i in (1, 2):
            self.start(task=i, plan=dict(FIXED, code=""))
            snap = self.render()
            self.assertIn("幸存者偏差", snap["download"]["scope"])
            self.d.detach()
            self.d.receive(JOB, "done", snap, self.token)
        self.assertEqual(self.discovery.call_count, 1)
        self.assertNotIn("私密备注", str(self.sent))
        self.assertFalse(self.saved())
        with self.assertRaises(InterruptedError):
            self.prepare(cfg)
