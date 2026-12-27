"""First publication, fillability, T+1 and performance attribution."""

import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from radar.app import core
from radar.market import demo
from radar.research import forward_tracking as f
from radar.strategy import forward_records

C = "600036"
T = datetime(2026, 11, 2, 15, 5)
DAY = str(T.date())
DATES = f.sessions(DAY)


def bar(day, price=10):
    return dict(date=day, open=price, high=price, low=price, close=price, volume=150000, amount=1500000)


def quote(code=C):
    return dict(
        code=code,
        name="样例",
        sector="样例行业",
        time=DAY + " 15:00:00",
        source="测试",
        price=10,
        volume=150000,
        prev=9.8,
    )


PICK = dict(code=C, style="短线", score=88, strategy="突破", status="条件满足")
QUOTES = {c: quote(c) for c in [C, "000001"]}
COHORT = f._payload(DAY, [PICK], QUOTES, dict(minScore=85))
ITEM = COHORT["rows"][0]


class Fills(unittest.TestCase):
    def setUp(self):
        self.bars = {day: bar(day) for day in DATES}

    def study(self, end=20):
        return f.outcomes(ITEM, COHORT, lambda c: self.bars, DATES, DATES[end])

    def test_mark_and_fee(self):
        self.bars[DATES[2]].update(high=10.9, low=9.2)
        result = self.study(3)
        self.assertTrue(result["entry"])
        marks = result["horizons"]
        self.assertEqual(marks["1"]["state"], "T+1 估值")
        self.assertGreater(marks["1"]["net"], marks["3"]["net"])
        self.assertLess(marks["1"]["net"], 0)
        self.assertEqual(marks["3"]["net"], marks["3"]["alpha"])
        self.assertEqual(marks["3"]["peerN"], 1)
        self.assertGreater(marks["3"]["peak"], 8)
        self.assertLess(marks["3"]["trough"], -7)
        self.assertEqual(marks["5"]["state"], "未到期")

    def test_cannot_enter(self):
        self.bars[DATES[1]] = bar(DATES[1], 11)
        self.assertFalse(self.study()["entry"])
        self.assertIn("涨停", self.study()["reason"])
        self.bars[DATES[1]] = dict(bar(DATES[1]), volume=0)
        self.assertFalse(self.study()["entry"])
        del self.bars[DATES[1]]
        self.assertIsNone(self.study()["entry"])
        self.assertEqual(self.study()["horizons"]["3"]["state"], "日线待核")

    def test_exit_lower_limit_and_missing_intermediate(self):
        self.bars[DATES[3]] = bar(DATES[3], 9)
        r = self.study()["horizons"]
        self.assertEqual(r["3"]["state"], "退出受限")
        del self.bars[DATES[4]]
        self.assertEqual(self.study()["horizons"]["5"]["state"], "缺口")
        self.bars[DATES[0]]["close"] = 10.5
        self.assertIsNone(self.study()["entry"])

    def test_action_and_no_future(self):
        previous = self.study(1)["horizons"]["1"]
        for d in DATES[2:]:
            self.bars[d] = bar(d, 5)
        action = dict(code=C, ex=DATES[2], listed=DATES[5], cash=0, bonus=10, transfer=0)
        r = f.outcomes(ITEM, COHORT, lambda c: self.bars, DATES, DATES[5], {DATES[2]: action})
        self.assertEqual(previous, r["horizons"]["1"])
        self.assertEqual(r["horizons"]["3"]["state"], "送转冻结")
        self.assertGreater(r["horizons"]["5"]["net"], -1)

    def test_wilson_and_decline(self):
        self.assertEqual(f.wilson(0, 0), [None, None])
        self.assertEqual(f.wilson(5, 10), [23.66, 76.34])
        rows = []
        for idx in range(40):
            row = dict(self.study(), bucket="80–89", strategy="突破", style="短线", regime="偏弱")
            row["horizons"]["5"]["net"] = -2 if idx < 20 else 3
            rows.append(row)
        self.assertEqual(len(f.group(rows, 5)), 4)
        self.assertEqual(f.group(rows, 5)[0]["state"], "近期转弱")
        self.assertEqual(f.group(rows[:-1], 5)[0]["state"], "少于 40 条")


class Archive(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.c = core.Core(folder.name)
        self.addCleanup(lambda: self.c.db.close())

    def test_first_only(self):
        self.c.switch("live")
        db = self.c.db.connection

        def submit(t, params, quotes=QUOTES, mode="live"):
            with db:
                return forward_records.freeze(db, DAY, "daily", [PICK], quotes, params, mode, t)

        self.assertFalse(submit(T + timedelta(days=1), {}))
        self.assertFalse(submit(T, {}, mode="demo"))
        self.assertFalse(submit(T, {}, quotes={C: dict(quote(), source="本地 CSV")}))
        self.assertTrue(submit(T, dict(minScore=81)))
        self.assertFalse(submit(T, dict(minScore=92)))
        data = f.compute(self.c.home / "live.sqlite3", f.options({}, "live"))
        self.assertEqual(data["snapshots"][DAY]["params"]["minScore"], 81)
        self.assertEqual(data["rows"][0]["peers"], ["000001"])
        with db:
            db.execute("UPDATE forward36 SET payload='{}'")
        with self.assertRaises(ValueError):
            f.compute(self.c.home / "live.sqlite3", f.options({}, "live"))

    def test_separate_old_records(self):
        demo_data = f.compute(self.c.home / "demo.sqlite3", f.options({}, "demo"))
        self.assertGreater(demo_data["totals"]["5"]["mature"], 0)
        self.c.switch("live")
        self.c.db.record(quote(), PICK)
        old = f.compute(self.c.home / "live.sqlite3", f.options({"track": "archive"}, "live"))
        self.assertEqual(len(old["rows"]), 1)
        self.assertEqual(old["rows"][0]["regime"], "未归档")
        self.assertEqual(f.compute(self.c.home / "live.sqlite3", f.options({}, "live"))["rows"], [])

    def test_record_in_actual_core(self):
        self.c.switch("live")
        q = next(q for q in demo.quotes() if q["code"] == "601899")
        t = datetime.fromisoformat(q["time"]) + timedelta(minutes=2)
        with patch("radar.app.core.now", return_value=t):
            self.c.accept([dict(q, source="公开源测试")])
            self.c.save_bars(q["code"], demo.history(q["code"]))
            self.c.state(record=True)
        self.assertIsNotNone(f.info(self.c)["latest"])
