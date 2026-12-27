"""Historical snapshots, known-at revisions and independent page storage."""

import json
import tempfile
import unittest
from datetime import datetime
from threading import Event
from unittest.mock import patch

from radar.app import research_desk as research52
from radar.backtest import historical_universe as replay32
from radar.backtest import historical_universe_engine as sim32
from radar.base import timing
from radar.market import dataset as point52
from radar.market import fundamentals as finance28
from radar.market import security_status as facts41
from radar.market import snapshots as market50
from tests.unit.test_history30 import report
from tests.unit.test_sim32 import DAYS, ZERO, _rule
from tools.scale52 import seed


class Evidence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.core, self.codes = seed(temp.name, 130, 5)
        self.addCleanup(lambda: self.core.db.close())
        self.db = self.core.db.connection
        self.path = self.core.home / "live.sqlite3"
        self.params = dict(pool="local", start=DAYS[0], end=DAYS[4])

    def data(self, **kw):
        return point52.Dataset(self.db, "live", dict(self.params, **kw))

    def rows(self, **kw):
        return list(self.data(**kw).points(selected=self.codes[:1]))

    def test_clock_status_and_range(self):
        self.assertEqual(self.data(cutoff="16:44").missing, DAYS[:5])
        self.assertFalse(self.data(cutoff="16:45").missing)
        self.assertTrue(all(not p.usable for p in self.rows(status="strict")))
        for kw in (
            dict(start="2025-04-12"),
            dict(end="2101-01-05"),
            dict(cutoff="14:59"),
            dict(pool="fake"),
        ):
            with self.assertRaises(ValueError):
                self.data(**kw)
        d = self.data()
        d.token = Event()
        d.token.set()
        with self.assertRaises(InterruptedError):
            list(d.points())

    def test_after_close_revisions_financial_release_and_industry(self):
        c = self.codes[0]
        t = DAYS[2] + " 17:00:00"
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat(t)):
            x = dict(date=DAYS[0], open=10, high=12, low=9, close=11, volume=400000)
            self.core.db.save_bars(c, [x], source="修订")
            finance28._save(self.db, [report(DAYS[0], roe=7, code=c)])
        with self.db:
            for kind, value, day, seen in (
                ("industry", "新行业", DAYS[0], t),
                ("trade", "停牌", DAYS[3], DAYS[3] + " 09:00:00"),
                ("listed", "退市", DAYS[4], DAYS[4] + " 08:15:00"),
            ):
                item = dict(
                    code=c,
                    day=day,
                    published=day + " 08:00:00",
                    kind=kind,
                    value=value,
                    source="合成样本",
                )
                facts41._put(self.db, dict(facts41.normalize(item, seen), base=0), seen)
        rows = self.rows()
        self.assertEqual(rows[0].price["bar"]["close"], 10)
        self.assertNotIn("roe", rows[1].info["report"])
        self.assertEqual(rows[2].info["report"]["roe"], 7)
        self.assertEqual([p.industry for p in rows[:3]], ["", "", "新行业"])
        self.assertIn("停牌", rows[3].reason)
        self.assertIn("退市", rows[4].reason)
        self.assertEqual(self.rows(basis="latest")[0].price["bar"]["close"], 11)
        self.assertNotIn("roe", self.rows(cutoff="16:59")[2].info["report"])

    def test_archiving_verified_complete_directory_only(self):
        day = DAYS[0]
        c = "600519"
        directory = dict(day=day, complete=True, names={c: "样本"})
        quote = dict(
            name="样本",
            code=c,
            price=15.2,
            open=15,
            high=16,
            low=14.9,
            volume=1200,
            amount=20500,
            prev=15,
            time=day + " 15:00:00",
        )
        frame = dict(
            complete=True, phase=timing.CLOSED, listed=1, observed=day + " 16:30:00", quotes={c: quote}
        )

        def capture(d, f):
            return point52.capture(self.db, d, f, json.dumps(f))

        self.assertFalse(capture(directory, frame))
        with self.db, patch.object(market50, "MIN_LIST", 1):
            self.assertFalse(capture(dict(directory, day=DAYS[1]), frame))
            self.assertFalse(capture(dict(directory, complete=False), frame))
            self.assertFalse(capture(directory, dict(frame, phase=timing.PREVIOUS)))
            self.assertTrue(capture(directory, frame))
            self.assertFalse(capture(directory, frame))
            updated = dict(frame, observed=day + " 18:00:00", quotes={c: dict(quote, price=15.31)})
            self.assertTrue(capture(directory, updated))
        self.assertFalse(self.data(pool="market", cutoff="16:10").codes)
        for at, price in [("16:35", 15.2), ("18:15", 15.31)]:
            data = self.data(pool="market", cutoff=at)
            rows = list(data.points())
            self.assertEqual(data.codes, [c])
            self.assertEqual(rows[0].price["bar"]["close"], price)
            self.assertEqual(data.missing, DAYS[1:5])
            self.assertFalse(rows[1].usable)
            self.assertEqual(rows[1].name, c)

    def test_chunk_matches_original_and_partial_result_rolls_back(self):
        x = dict(
            self.params,
            capital=100000,
            maxPositions=5,
            costs=ZERO,
            strategy=_rule(),
            extra=[dict(metric="main", op=">", value=0)],
        )
        p = replay32.prepare(self.core, x)
        old = sim32.compute(self.path, p)
        expected = replay32.save(self.db, p, replay32.archive(p, old))
        p = replay32.prepare(self.core, dict(x, scale="batch"))
        new = replay32._worker(self.path, p, Event(), lambda *_: None)
        self.assertEqual(replay32.report(self.db, new)["run"], old["run"])
        for query in (
            dict(page=7),
            dict(page=3, filter="missing"),
            dict(code=self.codes[-1]),
            dict(day=DAYS[2], filter="matched"),
        ):
            self.assertEqual(
                replay32.page(self.db, dict(query, id=expected)),
                replay32.page(self.db, dict(query, id=new)),
            )
        token = Event()

        def cancel(event, msg):
            if "分批写入" in msg:
                token.set()

        with self.assertRaises(InterruptedError):
            replay32._worker(self.path, p, token, cancel)
        self.assertEqual(len(replay32.recent(self.db)), 2)

    def test_coverage_keeps_missing_separate(self):
        rows = point52.coverage(self.data(), dict(warmup=3))
        self.assertEqual(rows["usable"], 3)
        self.assertGreater(rows["reasons"]["连续日线不足"], 0)
        self.assertEqual(rows["daily"][-1]["complete"], 0)
        result = research52.Result(rows)
        self.assertEqual(result.page({"term": self.codes[0]})["total"], 1)
        self.assertEqual(len(result.page({})["rows"]), 20)
        with self.assertRaises(ValueError):
            result.page(dict(page=-1))

    def test_gui_writes_are_not_blocked_by_background_reads(self):
        seen = []
        self.db.execute("PRAGMA busy_timeout=1")

        def post(event, msg):
            if not seen:
                with self.db:
                    self.db.execute("INSERT INTO note35 VALUES(?,?)", (DAYS[0], "test"))
                seen.append(msg)

        research52.compute(self.path, "live", "coverage", self.params, Event(), post)
        self.assertTrue(seen)
