"""No future membership, revisions, benchmark substitutions or invented long-term lists."""

import json
import tempfile
from datetime import datetime
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from radar.market import snapshots as market50
from radar.research import close_review as daily50
from radar.research import price_tape as tape64
from radar.research import replay as replay64
from radar.research import study_inputs as history64
from tests.unit import test_daily50 as daily
from tests.unit.test_daily50 import DATE, S, quote, snapshot
from tests.unit.test_sim32 import DAYS
from tools.scale52 import seed


class Data(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.c, self.codes = seed(tmp.name, 4, 6)
        self.db = self.c.db.connection
        self.addCleanup(self.c.db.close)
        self.end = DAYS[5]

    def load(self, **overrides):
        params = dict(days=24, end=self.end) | overrides
        return history64.load(
            self.c.home / "live.sqlite3", "live", self.c.config, params, Event(), lambda v: None
        )

    def test_at_close_membership_and_tape_versions(self):
        book = self.load()
        i = book.days.index(DAYS[1])
        self.assertEqual((book.basis, len(book.stocks), len(book.scopes)), ("local", 4, 6))
        self.assertEqual(book.stocks[self.codes[0]].close[i], 10.51)
        self.assertEqual(book.benchmark.state[i], tape64.MISSING)
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat(DAYS[3] + " 16:00:00")):
            self.c.db.save_bars(
                self.codes[0], [dict(date=DAYS[1], open=8, high=9, low=7, close=8, volume=90000000)]
            )
        self.assertEqual(self.load().stocks[self.codes[0]].close[i], 10.51)
        with self.db:
            self.db.execute("DELETE FROM pool32 WHERE day=?", (DAYS[1],))
        changed = self.load()
        self.assertNotIn(i, changed.scopes)
        self.assertEqual(replay64.signals(changed, i, Event()).issues, {"缺当日股票池": 1})
        self.assertFalse(replay64.signals(changed, i, Event()).eligible)
        with self.db:
            self.db.execute("DELETE FROM pool32 WHERE day<?", (self.end,))
        current = self.load()
        self.assertEqual(current.basis, "rebuild")
        self.assertEqual(current.stocks[self.codes[0]].close[i], 10.51)

    def test_full_directory_beats_current_members_and_tracks_the_index(self):
        d = DAYS[1]
        at = d + " 15:02:00"
        frame = dict(
            observed=at,
            quotes={v: quote(v, t=datetime.fromisoformat(at)) for v in (self.codes[0], market50.INDEX)},
        )
        with self.db:
            self.db.execute(
                "INSERT INTO market52 VALUES(?,?,?,?,?,?)",
                (d, 1, at, "fixture", json.dumps({self.codes[0]: "甲"}), json.dumps(frame)),
            )
        book = self.load()
        i = book.days.index(d)
        self.assertEqual(book.basis, "market")
        self.assertEqual(set(book.scopes[i][0]), {self.codes[0]})
        self.assertEqual(book.benchmark.open[i], 10)
        self.assertFalse(replay64.signals(book, i + 1, Event()).eligible)
        self.assertEqual(self.load(basis="local").basis, "local")

    def test_new_backfill_is_not_an_at_the_time_price(self):
        first = self.codes[0]
        with self.db:
            self.db.execute(
                "UPDATE bars32 SET seen=? WHERE code=? AND day=?",
                (DAYS[5] + " 20:00:00.000000", first, DAYS[1]),
            )
        at = self.load()
        i = at.days.index(DAYS[1])
        self.assertEqual(at.stocks[first].state[i], tape64.MISSING)
        rebuilt = self.load(basis="rebuild")
        self.assertEqual(rebuilt.stocks[first].close[i], 10.51)
        self.assertGreater(rebuilt.issues["事后补录日线"], 0)

    def test_bad_input_and_cancellation(self):
        for x in (
            dict(days=3.1),
            dict(days=True),
            dict(days=5001),
            dict(end="2027-01-01"),
            dict(end="2026-02-30"),
            dict(basis="other"),
            dict(basis=[]),
        ):
            with self.assertRaises(ValueError):
                self.load(**x)
        stop = Event()
        stop.set()
        with self.assertRaises(InterruptedError):
            history64.load(self.c.home / "live.sqlite3", "live", self.c.config, {}, stop, lambda v: None)

    def test_historical_exchange_series_and_demo_are_isolated(self):
        self.assertEqual(self.load(end="2023-06-01").days[-1], "2023-06-01")
        example = history64.load(None, "demo", self.c.config, {}, Event(), lambda v: None)
        self.assertEqual(example.basis, "demo")
        self.assertGreater(len(example.stocks), 10)
        self.assertEqual(example.benchmark.state[-1], tape64.PRICE)
        with self.assertRaisesRegex(ValueError, "示例库"):
            history64.load(None, "demo", self.c.config, dict(basis="published"), Event(), lambda v: None)


class Actual(TestCase):
    setUp = daily.App.setUp
    launch = daily.App.launch
    calculate = daily.App.calculate
    seed = daily.App.seed

    def test_real_lists_use_original_trail_and_cutoff(self):
        self.seed()
        report, got, extra = self.calculate(
            snapshot(quote(S), quote("600000"), quote("600001", name="*ST 样本"))
        )
        report["created"] = DATE + " 16:00:00"
        daily50.record(self.db, report, got, trail=extra["trail"])
        result, why = history64.published(self.db, DATE, "2026-12-15")
        self.assertFalse(why)
        self.assertEqual(result.revision, 1)
        self.assertEqual(result.eligible, ["600000", S])
        self.assertIn("long", result.picks)
        self.assertEqual(result.picks["long"], [p["code"] for p in report["groups"]["long"]["picks"]])
        with self.db:
            self.db.execute("UPDATE closes50 SET created='2026-12-15 09:30:00'")
        self.assertIsNone(history64.published(self.db, DATE, "2026-12-15")[0])
        with self.db:
            self.db.execute("UPDATE closes50 SET created=?", (report["created"],))
            self.db.execute("UPDATE shortlist58 SET body=X'00'")
        skipped, note = history64.published(self.db, DATE, "2026-12-15")
        self.assertIsNone(skipped)
        self.assertIn("不完整", note)
        with self.db:
            self.db.execute("DELETE FROM shortlist58")
        self.assertIsNone(history64.published(self.db, DATE, "2026-12-15")[0])
