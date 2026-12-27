"""Positive, negative and exchangeable null controls for the unmodified production scoring."""

from random import Random
from threading import Event
from unittest import TestCase

from radar.research import price_tape as tape64
from radar.research import selection as recommend50
from radar.research import study_results as evidence64
from tests.unit.test_replay64 import COSTS, bar, dates


def market(effect):
    # Every second close passes the strength test. Rank is driven by the
    # turnover at that close. The following open cannot enter the signal.
    rng = Random(6407)
    book = tape64.Book(dates(183))
    lines = [book.add(str(600000 + j)) for j in range(25)]
    for i, d in enumerate(book.days):
        book.benchmark.put(i, bar(d, 10))
        noise = [rng.randrange(-9, 10) for _ in range(5)]
        for j, line in enumerate(lines):
            if not j % 5:
                rng.shuffle(noise)
            close = 10.30 if i % 2 else 10.0
            volume = 300_000_000 if j < 5 else 22_000_000
            opening = (
                10.10 if i % 2 else round(10 + (noise[j % 5] - (15 * effect if j < 5 else 0)) / 100, 2)
            )
            line.put(
                i, bar(d, close, open=opening, high=10.32, low=9.7, volume=volume, amount=volume * close)
            )
    for line in lines:
        line.prepare()
    return book


class Controls(TestCase):
    def test_frozen_version_detects_direction_and_refuses_spurious_advantage(self):
        self.assertEqual((recommend50.VERSION, recommend50.CAP), (2, 5))
        for effect, want in [(0, "未证明有效"), (1, "历史上领先"), (-1, "历史上落后")]:
            with self.subTest(effect=effect):
                r = evidence64.evaluate(market(effect), COSTS, Event(), lambda v: None)
                row = r["groups"]["short"][0]
                self.assertEqual((row["n"], row["orders"], row["peers"]["orders"]), (90, 450, 2250))
                self.assertEqual(row["verdict"], want)
                self.assertEqual(
                    [o["code"] for o in r["details"]["1"][-1]["orders"]],
                    [str(600000 + i) for i in range(5)],
                )
                if not effect:
                    self.assertEqual((row["low"], row["high"], row["excess"]), (0.0, 0.0, 0.0))
