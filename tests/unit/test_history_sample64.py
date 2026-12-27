"""Verify the optional research fixture without requiring DuckDB or market data."""

import unittest
from datetime import date

from radar.base import sessions as trading
from radar.research import price_tape
from tests.integration import history_sample64 as history


class Replication(unittest.TestCase):
    def test_fixed_window_and_nonoverlapping_signal_dates(self):
        old, start = history.sessions(extended=False)
        self.assertEqual((old[0], old[start], old[-1]), ("2022-01-04", "2023-01-03", "2025-12-31"))
        self.assertEqual((len(old), len(old) - start), (969, 727))
        self.assertEqual(len(history.CODES), len(set(history.CODES)))
        self.assertEqual(len(history.CODES), 200)
        new, warmup = history.sessions(extended=True)
        self.assertEqual(warmup, 20)
        self.assertEqual(new[:warmup], old[-20:])
        self.assertEqual((new[warmup], new[-1]), ("2026-01-05", "2026-12-10"))
        self.assertFalse(set(new[warmup:]).intersection(old))
        for prev, day in zip(new, new[1:]):
            self.assertEqual(trading.next_session(date.fromisoformat(prev)).isoformat(), day)

    def test_all_supported_codes_and_two_fixed_board_choices(self):
        values = ["688001", "600519", "300001", "000001", "002001", "920001", "430001", "sh000300"]
        self.assertEqual(history.supported(values), sorted(values[:5]))
        book = price_tape.Book([])
        self.assertEqual(history.EXTENDED_BOARDS, (dict(tech=True, growth=True), book.cfg))

    def test_sorted_input_is_unique_and_does_not_fill_gaps(self):
        a = ("000001", date(2026, 1, 5))
        b = ("000001", date(2026, 1, 7))
        self.assertEqual(list(history.unique_rows([a, b])), [a, b])
        for invalid in ([a, a], [b, a]):
            with self.assertRaisesRegex(ValueError, "顺序或重复"):
                list(history.unique_rows(invalid))

    def test_bad_amount_or_missing_st_is_a_gap_even_if_the_price_is_valid(self):
        day = date(2026, 1, 5)
        index = {day.isoformat(): 0}
        for k, (volume, amount, st) in enumerate(
            ((0, 1e8, 0), (1e7, None, 0), (1e7, 1e8, None), (1e7, 1e8, 0))
        ):
            book = price_tape.Book(list(index))
            rows = [("600000", day, 10, 11, 9, 10, volume, amount, st)]
            audit = history.read_bars(rows, book, index, extended=True)
            expected = price_tape.PRICE if k == 3 else price_tape.MISSING
            self.assertEqual(book.stocks["600000"].state[0], expected)
            self.assertEqual(audit["empty"], int(k < 3))
