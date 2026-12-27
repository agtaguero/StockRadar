"""Smoke test both execution modes against the independent five-session ledger."""

import unittest

from tools.soak_ledger50 import run


class IndependentBook(unittest.TestCase):
    def test_flat(self):
        week = run(0)
        self.assertEqual(week["closes"], 5)
        self.assertGreater(week["buys"], 0)
        self.assertGreater(week["sells"], 0)
        self.assertGreater(week["reject_duplicate"], 0)
        self.assertGreater(week["reject_T+1"], 0)
        self.assertEqual(week["partial"] + week["added"], 0)

    def test_staged_over_may_holiday(self):
        week = run(5)
        self.assertEqual(week["closes"], 5)
        for case in ("partial", "combined", "odd_exit", "reentered", "added"):
            self.assertGreater(week[case], 0, case)
