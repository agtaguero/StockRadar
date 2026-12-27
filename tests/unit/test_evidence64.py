"""Date-level paired evidence, interval coverage and strict sample gates."""

from random import Random
from statistics import fmean
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from radar.research import price_tape, study_results
from radar.research import replay as market_replay
from tests.integration.verify_summary64 import verify
from tests.unit.test_comparison64 import COSTS, PEER, audit, one_day
from tests.unit.test_replay64 import CODE, bar, dates


def fixtures(values, h=1, delay=0):
    days = dates(len(values) + h + delay + 3)
    common = audit(one_day())[0]
    return [
        dict(
            common,
            day=days[i],
            begin=i + 1,
            end=i + 1 + h + delay,
            h=h,
            net=v,
            gross=v + 0.1,
            excess=v,
            peer=0,
            peerGross=0.1,
            index=1,
            settled=days[i + 1 + h + delay],
        )
        for i, v in enumerate(values)
    ]


class Paired(TestCase):
    def test_daily_verification_detects_altered_orders_intervals_and_years(self):
        book = price_tape.Book(dates(93, "2024-11-15"))
        book.basis = "published"
        for i in range(len(book.days)):
            book.publications[i] = market_replay.Signal(
                [CODE, PEER], dict(short=[CODE], swing=[], long=[]), 0, {}, 2
            )
        for code in (CODE, PEER, price_tape.INDEX):
            tape = book.add(code)
            for i, d in enumerate(book.days):
                price = round(10 + 0.02 * i + 0.03 * (i % 3), 2) if code == CODE else 10
                tape.put(i, bar(d, price))
            tape.prepare()
        result = study_results.evaluate(book, COSTS, Event(), lambda _: None)
        first = result["groups"]["short"][0]
        self.assertEqual(first["verdict"], "历史上领先")
        self.assertEqual(len(first["years"]), 2)
        verify(book, result)
        for data, key in (
            (result["details"]["1"][-1]["orders"][0], "net"),
            (first["years"][0], "n"),
            (first, "independent"),
            (first, "high"),
        ):
            with (
                self.subTest(key=key),
                patch.dict(data, {key: data[key] + 1}),
                self.assertRaises(AssertionError),
            ):
                verify(book, result)

    def test_thresholds_are_number_of_signal_days_and_disjoint_intervals(self):
        self.assertEqual(study_results.summarize(fixtures([1.0] * 59), 1)["verdict"], "证据不足")
        good = study_results.summarize(fixtures([1.0] * 60), 1)
        self.assertEqual((good["n"], good["independent"], good["verdict"]), (60, 30, "历史上领先"))
        delayed = study_results.summarize(fixtures([1.0] * 60, delay=5), 1)
        self.assertEqual((delayed["independent"], delayed["verdict"]), (9, "证据不足"))
        losses = study_results.summarize(fixtures([-1.0] * 61), 1)
        self.assertEqual(losses["verdict"], "历史上落后")
        self.assertAlmostEqual(losses["drawdown"], 100 * (1 - 0.99**31))
        self.assertEqual(losses["worst"], -1)
        self.assertAlmostEqual(losses["indexExcess"], -2)
        self.assertEqual(study_results.summarize(fixtures([0.0] * 60), 1)["verdict"], "未证明有效")

    def test_correlated_samples_have_reproducible_intervals_and_years(self):
        rng = Random(82)
        values = [rng.gauss(0, 2) for _ in range(320)]
        # Center exactly to make the expected direction unambiguous.
        samples = fixtures([x - fmean(values) for x in values], h=10)
        r = study_results.summarize(samples, 10)
        self.assertEqual(r, study_results.summarize(samples, 10))
        self.assertEqual(r["verdict"], "未证明有效")
        self.assertGreaterEqual(r["block"], 10)
        self.assertLess(r["low"], 0)
        self.assertGreater(r["high"], 0)
        self.assertEqual(sum(y["n"] for y in r["years"]), 320)
        self.assertEqual(len(r["years"]), 2)
        self.assertEqual(r["n"], 320)
        self.assertEqual(r["selected"]["orders"], 320)
        self.assertEqual(r["peers"]["orders"], 640)

    def test_report_never_blends_lists_and_never_mutates_the_book(self):
        book = one_day()
        r = study_results.evaluate(book, COSTS, Event(), lambda v: None)
        verify(book, r)
        self.assertEqual(r, study_results.evaluate(book, COSTS, Event(), lambda v: None))
        self.assertEqual(r["basis"], "published")
        self.assertEqual([t["h"] for t in r["groups"]["long"]], [120, 250])
        result = r["groups"]["short"][0]
        self.assertEqual((result["n"], result["orders"], result["fillPct"]), (1, 1, 100))
        self.assertEqual(result["verdict"], "证据不足")
        self.assertEqual(result["years"][0]["net"], result["net"])
        self.assertEqual(r["groups"]["short"][1]["skips"], {"pending": 1})
        self.assertEqual(r["details"]["1"][0]["revision"], 2)
        self.assertEqual(r["costs"], COSTS)
        book.basis = "rebuild"
        replay = study_results.evaluate(book, COSTS, Event(), lambda v: None)
        self.assertNotIn("long", replay["groups"])
        self.assertIn("未含已退市股票，结果可能偏高", replay["warning"])

    def test_gaps_never_count_towards_thresholds(self):
        values = fixtures([0.5] * 60)
        values[0].update(status="peers", excess=None)
        r = study_results.summarize(values, 1)
        self.assertEqual((r["n"], r["verdict"], r["skips"]), (59, "证据不足", {"peers": 1}))
        r = study_results.summarize([], 30)
        self.assertEqual(
            (r["n"], r["orders"], r["fillPct"], r["low"], r["net"]), (0, 0, None, None, None)
        )
