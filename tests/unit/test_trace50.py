"""Follow the exact samples that produced the ledger drawdown and fill events."""

import sqlite3
import unittest
from datetime import timedelta

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import equity_curve as trace50
from radar.ai import report as report50
from radar.ai import research_chat as assistant29
from radar.market.snapshots import INDEX, dump, stamp
from tests.unit.test_cloud50 import FIRST, LAST, at, decision, quote


class Trajectory(unittest.TestCase):
    def setUp(self):
        self.t = at()
        self.s = paper50.new({}, {}, self.t)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        audit50.setup(self.db)

    def fill(self, codes):
        s = self.s
        s["serial"] += 1
        t = self.t
        data = pilot50.decision_message(s, {c: quote(t, c) for c in codes}, t, {})
        answer = decision(orders=[decision(c)["orders"][0] for c in codes])
        paper50.accept(s, decision_protocol.parse(dump(answer), "decide", data), data, t + timedelta(seconds=2))
        self.mark(7, [quote(t + timedelta(seconds=5), c) for c in codes])
        self.assertEqual(len(s["book"]["trades"]), len(codes))

    def mark(self, sec, qs):
        clock = self.t + timedelta(seconds=sec)
        paper50.mark(self.s, clock, qs)
        return paper50.summary(self.s)

    def test_same_minute_points_pin_initial_trade_high_and_low_and_export_actual_times(self):
        s = self.s
        self.fill([FIRST])
        first = trace50.extrema(s)
        self.assertTrue(first["initial"])
        self.assertIsNone(first["peak"])
        high = self.mark(15, [quote(self.t + timedelta(seconds=14), price=10.84)])
        low = self.mark(25, [quote(self.t + timedelta(seconds=24), price=9.9)])
        last = self.mark(40, [quote(self.t + timedelta(seconds=39), price=10.52)])
        self.assertEqual(len(s["trajectory"]), 2)
        audit50.save(self.db, s)
        reloaded = audit50.read(self.db, s["id"])
        self.assertIsNone(audit50.view(reloaded)["trace"])
        chart = audit50.view(reloaded, curve=True)["trace"]
        self.assertEqual(trace50.view(s), chart)
        self.assertEqual([r[0] for r in chart["points"]], [1, 2, 3, 4])
        w = chart["worst"]
        self.assertEqual((w["peakValue"], w["lowValue"]), (high["equity"], low["equity"]))
        self.assertEqual(w["drop"], high["equity"] - low["equity"])
        self.assertEqual(w["rate"], last["drawdown"])
        self.assertEqual(w["rate"], round((1 - low["equity"] / high["equity"]) * 100, 4))
        self.assertFalse(w["carried"])
        self.assertEqual(w["start"], stamp(self.t + timedelta(seconds=15)))
        self.assertEqual(w["end"], stamp(self.t + timedelta(seconds=25)))
        self.assertEqual(chart["links"]["1"][0]["time"], stamp(self.t + timedelta(seconds=5)))
        self.assertEqual(chart["points"][0][1], stamp(self.t + timedelta(seconds=7)))
        self.assertFalse(chart["legacy"])
        paper50.control(s, "end", self.t + timedelta(minutes=1))
        audit50.save(self.db, s)
        text = assistant29.markdown(report50.report(self.db, s["id"]))
        self.assertIn("最大回撤区间", text)
        self.assertIn(w["start"], text)
        self.assertIn(w["end"], text)

    def test_blank_index_and_carried_positions_are_distinct_from_flat(self):
        self.fill([FIRST, LAST])
        start = self.t + timedelta(minutes=1)
        self.mark(60, [quote(start, INDEX), quote(start, FIRST, 10.3)])
        next_time = start + timedelta(minutes=1)
        self.mark(120, [quote(next_time, FIRST, 9.50), quote(next_time, LAST)])
        self.mark(180, [quote(next_time + timedelta(seconds=60), INDEX)])
        chart = trace50.view(self.s)
        self.assertEqual([r[4] for r in chart["points"]], [None, 0, None, 0])
        self.assertEqual([r[5] for r in chart["points"]], [0, 1, 0, 2])
        self.assertTrue(chart["worst"]["carried"])
        self.assertEqual(len(chart["links"]), 1)
        self.assertEqual({r["code"] for r in chart["links"]["1"]}, {FIRST, LAST})
        self.assertEqual({r["decision"] for r in chart["links"]["1"]}, {1})
        self.assertFalse(any("reason" in r for r in chart["links"]["1"]))

    def test_old_records_have_no_invented_trade_or_peak(self):
        self.fill([FIRST])
        self.s.pop("traceMeta")
        p = self.s["trajectory"][0]
        for key in ("seq", "carried", "fills"):
            p.pop(key)
        chart = trace50.view(self.s)
        self.assertTrue(chart["legacy"])
        self.assertFalse(chart["worst"] or chart["links"])
        self.assertIsNone(chart["points"][0][5])
        q = quote(self.t + timedelta(seconds=70), FIRST, 10.1)
        self.mark(70, [q])
        chart = trace50.view(self.s)
        self.assertTrue(chart["legacy"])
        self.assertEqual([r[0] for r in chart["points"]], [1, 2])

    def test_unobserved_and_constant_portfolios(self):
        self.assertEqual(trace50.view(self.s)["points"], [])
        self.mark(0, [quote(self.t, INDEX)])
        self.mark(4, [quote(self.t + timedelta(seconds=4), INDEX)])
        chart = trace50.view(self.s)
        self.assertFalse(chart["worst"] or chart["links"])
        self.assertEqual(len(chart["points"]), 1)
        self.assertEqual(chart["points"][0][3], 0)
