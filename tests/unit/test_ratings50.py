"""An incomplete personal screen can never masquerade as a complete ranking."""

import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import channel_frames as frames50
from radar.app import core, dashboard
from radar.base import timing
from radar.strategy import rating_warmup as ratings50
from tests.unit.test_daily50 import D, quote, series


class Timer:
    def __init__(self):
        self.timeout = SimpleNamespace(connect=self.connect)
        self.active = False

    def connect(self, fn):
        self.fn = fn

    def start(self, n):
        self.active = True

    def stop(self):
        self.active = False

    def setSingleShot(self, val):
        self.once = val

    def isActive(self):
        return self.active

    def fire(self):
        assert self.active and self.once
        self.stop()
        self.fn()


class Warmup(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        p = Path(home.name)
        (p / "mode").write_text("live")
        c = self.c = core.Core(p)
        self.addCleanup(c.db.close)
        self.clock = D
        fix = patch.object(core, "now", side_effect=lambda: self.clock)
        fix.start()
        self.addCleanup(fix.stop)
        self.b = SimpleNamespace(
            core=c,
            ready=True,
            window=SimpleNamespace(guard=SimpleNamespace(locked=False)),
            sensitive=False,
            send=Mock(),
            services=Mock(),
            snapshot=self.snapshot,
        )
        self.t = Timer()
        self.w = ratings50.Warmup(self.b, self.t)
        self.codes = [str(600000 + i) for i in range(520)]
        c.bars_available.update(self.codes)
        c.q.update({k: quote(k) for k in self.codes})
        self.bars = series()
        self.read = Mock(side_effect=lambda code, limit: self.bars if code != self.codes[2] else [])
        c.db.bars = self.read

    def snapshot(self, record=False):
        return self.c.state(record, prepare=self.w.prepare)

    def finish(self):
        for _ in range(500):
            if not self.t.isActive():
                break
            self.t.fire()
        self.assertFalse(self.t.isActive())
        return self.b.send.call_args.kwargs["state"]

    def test_same_result_masks_incomplete_rank_and_updates_changes(self):
        data = self.snapshot()
        self.assertEqual(data["scoreStatus"]["remaining"], len(self.codes))
        self.assertFalse(data["signals"] or data["picks"] or data["latest"])
        self.t.fire()
        self.assertGreater(len(self.c.cache), 0)
        self.assertFalse(self.snapshot()["signals"])
        initial = self.finish()
        self.assertTrue(initial["signals"] and initial["picks"])
        self.assertEqual(len(initial["signals"]), 1038)
        self.assertEqual(self.read.call_count, 520)
        self.assertEqual(self.snapshot(), self.c.state())
        self.assertEqual(self.read.call_count, 520)
        self.c.db.watch(self.codes[0], "黑名单", "")
        checked = self.snapshot()
        self.assertFalse(any(r["code"] == self.codes[0] for r in checked["signals"]))
        self.assertEqual(checked, self.c.state())
        self.c.config.update(minScore=100)
        self.assertEqual(self.snapshot(), self.c.state())
        self.assertFalse(self.snapshot()["picks"])
        key = self.codes[1]
        self.clock += timedelta(seconds=5)
        self.c.accept([quote(key, 10.36, t=self.clock)], evaluate=False)
        self.assertEqual(self.snapshot(), self.c.state())
        self.assertEqual(self.read.call_count, 521)
        self.c.save_bars(self.codes[2], self.bars)
        self.assertEqual(self.snapshot(), self.c.state())
        self.assertEqual(self.read.call_count, 522)

    def test_pause_lock_switch_and_deadline(self):
        self.snapshot()
        self.b.window.guard.locked = True
        self.t.fire()
        self.b.window.guard.locked = False
        self.b.sensitive = True
        self.t.fire()
        self.assertFalse(self.read.called)
        self.b.sensitive = False
        self.t.fire()
        self.assertTrue(self.read.called)
        self.clock = D + timedelta(days=1)
        current = self.finish()
        self.assertFalse(current["signals"] or current["picks"])
        self.assertEqual(current["stale"], len(self.codes))
        self.clock = D
        self.c.cache.clear()
        self.snapshot()
        with patch.object(self.c, "db", Mock()):
            self.t.fire()
        self.assertFalse(self.w.pending)
        self.assertFalse(self.t.active)

    def test_recording_is_always_a_complete_synchronous_pass(self):
        self.snapshot()
        self.t.fire()
        self.assertFalse(self.c.db.snapshot()["records"])
        self.c.scan_busy = True
        recorded = self.snapshot(True)
        self.assertFalse(self.w.pending)
        self.assertEqual(recorded, self.c.state(True))
        self.assertTrue(recorded["picks"])

    def test_changed_quote_or_exclusion_while_warming(self):
        self.snapshot()
        self.t.fire()
        first = self.codes[0]
        self.c.cache.pop(first)
        self.c.db.watch(self.codes[1], "黑名单", "")
        current = self.finish()
        self.assertEqual(current, self.c.state())
        self.assertEqual(self.read.call_count, 521)

    def test_clock_labels_and_inactive_rows(self):
        quotes = dict(x=quote(), y=quote(volume=0), z=quote(time=""), j=quote(t=D - timedelta(days=3)))
        for mode in ("live", "demo"):
            for h in (9, 10, 12, 14, 15, 16):
                now = D.replace(hour=h)
                self.assertEqual(
                    dashboard.quote_labels(quotes, now, mode),
                    {k: timing.quality(q, now, mode) for k, q in quotes.items()},
                )


class Frame(unittest.TestCase):
    def test_opt_in_and_lossless_updates(self):
        s = frames50.Stream()
        first = dict(
            mode="live", quotes=[quote(str(600000 + i)) for i in range(600)], signals=[], time="0"
        )
        self.assertIs(s.initial(first), first)
        self.assertFalse(s.rows)
        s.enabled = True
        baseline = s.initial(first)
        second = dict(first, quotes=first["quotes"].copy(), time="1")
        second["quotes"][0] = dict(first["quotes"][0], quality="已过期")
        second["quotes"][-1] = quote("000001")
        event = s.pack(dict(state=second, progress="a"))
        self.assertNotIn("quotes", event["state"])
        self.assertEqual(event["frame50"]["base"], baseline["initialFrame50"])
        self.assertEqual(event["progress"], "a")
        self.assertEqual(len(event["frame50"]["changes"]["quotes"]), 2)
        self.assertIn("quotes", second)
        update = first["quotes"].copy()
        for i, q in event["frame50"]["changes"]["quotes"]:
            update[i] = q
        self.assertEqual(update, second["quotes"])
        self.assertLess(len(json.dumps(event)), len(json.dumps(second)) / 50)
        self.assertEqual(s.pack(dict(state=second))["frame50"]["changes"]["quotes"], [])

    def test_mode_order_count_and_large_differences(self):
        s = frames50.Stream()
        s.enabled = True
        first = dict(mode="live", quotes=[quote(str(600000 + i)) for i in range(508)], signals=[])
        for state in (
            first,
            dict(first, quotes=first["quotes"][::-1]),
            dict(first, mode="demo"),
            dict(first, quotes=first["quotes"][:-1]),
        ):
            packet = s.pack(dict(state=state))
            self.assertEqual(packet["state"], state)
            self.assertEqual(packet["frame50"]["base"], 0)
        self.assertNotIn("frame50", s.pack(dict(state=dict(first, quotes=[]))))
        self.assertEqual(s.pack(dict(state=first))["frame50"]["base"], 0)
        s.reset()
        self.assertIn("quotes", s.pack(dict(state=first))["state"])
