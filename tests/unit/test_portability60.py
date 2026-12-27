"""Exercise the same generated exchange on two builds without a user profile.

Run start, relay and finish in order, using an empty scratch folder shared
between builds. The test passphrase is public. Never supply a user file.
"""

import argparse
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

from radar.app import exchange as exchange60
from radar.app import merge as merge60
from radar.market import maintenance
from radar.portfolio import workspace as cockpit35
from radar.strategy import versions as strategy54
from tests.unit import test_exchange60 as fixtures
from tests.unit.test_exchange60 import C, D, F


def exercise(stage, folder):
    profile = fixtures.Swap()
    try:
        profile.setUp()
        mode = profile.mode
        password = hashlib.sha256(b"PUBLIC, SYNTHETIC PROFILE FOR TESTS ONLY").hexdigest()
        first = folder / "测试样本-1.srsync"
        second = folder / "测试样本-2.srsync"
        if stage == "start":
            if not folder.is_dir() or any(folder.iterdir()):
                raise ValueError("Choose an empty, private scratch folder")
            profile.path = first
            profile.password = password
            profile.export(notes=True)
            return
        source = first if stage == "relay" else second
        review = merge60.preview(profile.dst.home, mode, source, password)
        profile.assertEqual(review.summary()["selected"], 0)
        # The relay adds a third locally held stock that is unchanged on return.
        expected = dict(conflict=3, add=3)
        if stage == "finish":
            expected["same"] = 2
        profile.assertEqual(review.counts, expected)
        profile.all(review)
        profile.merge(review)
        profile.assertTrue(maintenance.list_backups(profile.dst.home, mode))
        data = profile.dest()
        profile.assertEqual(data["watch"][C]["note"], "仅发送者的备注")
        profile.assertEqual(data["watch"][D]["note"], "多行\n备注")
        profile.assertEqual(data["watch"][F]["note"], "仅本机")
        profile.assertEqual(data["positions"][C]["qty"], 100)
        profile.assertEqual(data["positions"][D]["qty"], 150)
        profile.assertEqual(data["positions"][F]["qty"], 100)
        profile.assertEqual(list(data["strategies"]), [profile.second["fingerprint"]])
        profile.assertEqual(len(strategy54.saved(profile.right)), 1)
        prefs = cockpit35.preferences(profile.right)
        profile.assertTrue(prefs["hideBalance"])
        profile.assertEqual(prefs["workspace51"], dict(layout="trade", box=[10, 20, 30, 40]))
        if stage == "relay":
            exchange60.export(profile.dst.home, mode, second, password, list(exchange60.ORDER), True)
    finally:
        profile.doCleanups()


class Relay(unittest.TestCase):
    def test_generated_exchange_preserves_choices_after_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            for stage in ("start", "relay", "finish"):
                with self.subTest(stage=stage):
                    exercise(stage, Path(folder))


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("stage", choices=("start", "relay", "finish"))
    args.add_argument("folder", type=Path)
    parsed = args.parse_args()
    exercise(parsed.stage, parsed.folder)
    print("Exchange OK", sys.platform, parsed.stage)
