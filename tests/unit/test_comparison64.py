from threading import Event
from unittest import TestCase
from unittest.mock import patch

from radar.research import benchmark_comparison as comparison64
from radar.research import price_tape as tape64
from radar.research import replay as replay64
from tests.unit.test_replay64 import CODE, COSTS, bar, dates

PEER = "600001"
ZERO = dict.fromkeys(COSTS, 0)


def one_day():
    book = tape64.Book(dates(4))
    book.basis = "published"
    book.publications[0] = replay64.Signal([CODE, PEER], dict(short=[CODE], swing=[], long=[]), 0, {}, 2)
    for c, prices in (
        (CODE, [10, 10, 10.5, 10.8]),
        (PEER, [10, 11, 11, 11]),
        (tape64.INDEX, [10, 10.2, 10.5, 9]),
    ):
        line = book.add(c)
        for i, p in enumerate(prices):
            line.put(i, bar(book.days[i], p))
        line.prepare()
    return book


def audit(book, costs=COSTS):
    return list(comparison64.compare(book, costs, Event(), lambda text: None))


class Groups(TestCase):
    def test_each_peer_and_the_index_have_the_same_planned_opens(self):
        book = one_day()
        with patch.object(replay64, "outcomes", wraps=replay64.outcomes) as matched:
            rows = audit(book)
        self.assertEqual(matched.call_count, 2)
        self.assertEqual(
            [(r["h"], r["status"]) for r in rows], [(1, "ok"), (3, "pending"), (5, "pending")]
        )
        row = rows[0]
        self.assertEqual(
            (row["day"], row["buyDay"], row["due"], row["end"]),
            (book.days[0], book.days[1], book.days[2], 2),
        )
        self.assertAlmostEqual(row["gross"], 4.75)
        self.assertAlmostEqual(row["net"], 4.4582)
        self.assertAlmostEqual(row["peer"], 2.2291)
        self.assertAlmostEqual(row["index"], 100 * (10.5 / 10.2 - 1))
        self.assertEqual(row["peers"]["rejected"], 1)
        self.assertEqual(row["peers"]["orders"], 2)
        self.assertEqual(row["selected"]["orders"], 1)
        self.assertEqual(row["revision"], 2)
        self.assertEqual(row["orders"][0]["code"], CODE)
        free = audit(book, ZERO)[0]
        self.assertAlmostEqual(free["net"], 5.0)
        self.assertAlmostEqual(free["peer"], 2.5)

    def test_bad_index_ex_right_or_incomplete_basket_is_never_imputed(self):
        for bad, expected in ((tape64.INDEX, "benchmark"), (CODE, "picks"), (PEER, "peers")):
            book = one_day()
            line = book.add(bad)
            line.state[1] = tape64.MISSING
            line.prepare()
            result = audit(book)[0]
            self.assertEqual(result["status"], expected)
            self.assertIsNone(result["excess"])
        book = one_day()
        line = book.add(PEER)
        line.prepare(suspect={1})
        row = audit(book)[0]
        self.assertEqual((row["status"], row["peers"]["rights"]), ("peers", 1))

    def test_reject_stays_cash_and_a_delayed_sale_extends_the_observation(self):
        book = one_day()
        book.publications[0].picks["short"] = [CODE, PEER]
        selected = book.add(CODE)
        selected.halt(2)
        selected.prepare()
        row = audit(book)[0]
        self.assertEqual(row["end"], 3)
        self.assertEqual(row["selected"]["delayed"], 1)
        self.assertEqual(row["selected"]["filled"], 1)
        self.assertEqual(row["selected"]["rejected"], 1)
        self.assertAlmostEqual(row["excess"], 0.0)
        self.assertEqual(row["orders"][0]["exit"], book.days[3])
        self.assertEqual(row["orders"][1]["state"], "rejected")
        self.assertEqual(row["orders"][1]["net"], 0)

    def test_cancel_early_and_mid_scan(self):
        for preset in (True, False):
            stop = Event()
            if preset:
                stop.set()
            with self.assertRaises(InterruptedError):
                list(comparison64.compare(one_day(), ZERO, stop, lambda v: stop.set()))
