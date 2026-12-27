"""Exercise provisional schedules with real published SSE periods and no live requests."""

import json
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from radar.app import core, data_hub
from radar.base import monitor_state, timing
from radar.base import sessions as trading
from radar.market import bar_quality as quality
from radar.market import calendar_updates
from radar.workers import collector, monitor_worker
from tests.unit.test_calendar17 import ARTICLE, INDEX


def entries(year):
    return [dict(name=name, start=first, end=last) for name, first, last in trading._RANGES[year]]


class Manual(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.periods = entries(2026)
        self.following = entries(2027)
        self.clocks = datetime(2026, 12, 1, 8)
        self.official = trading._RANGES
        for p in (
            patch.object(timing, "now", lambda: self.clocks),
            patch.object(trading, "BUILTIN_END", 2025),
            patch.object(trading, "_RANGES", {y: self.official[y] for y in (2024, 2025)}),
            patch.object(trading, "_calendar", trading._calendar),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(quality._session.cache_clear)
        self.c = core.Core(self.home)
        self.c.switch("live")
        self.addCleanup(lambda: self.c.db.close())
        self.b = MagicMock(core=self.c, jobs={})
        self.b.services.has_writer.return_value = False
        self.b.snapshot.return_value = {}
        self.hub = data_hub.Hub(self.b, [])
        self.path = calendar_updates._cache(self.home, 2026)

    def preview(self, **overrides):
        data = dict(year=2026, periods=self.periods, workers=False)
        return self.hub.request("previewCalendar66", data | overrides)

    def confirm(self, p):
        return self.hub.request("confirmCalendar66", dict(token=p["token"]))

    def detail(self):
        return self.hub.request("center17", {})["manualCalendar"]

    def test_manual_is_not_verification_and_worker_choice_is_explicit(self):
        worker = calendar_updates.Watcher(self.home)
        self.assertFalse(worker.refresh())
        t = datetime(2026, 1, 5, 10)
        self.assertEqual(trading.previous_session(t.date()), date(2026, 1, 2))
        draft = self.preview()
        self.assertEqual(draft["periods"][0]["reopen"], "01-05 星期一")
        self.assertFalse(self.path.exists())
        self.confirm(draft)
        self.assertTrue(worker.refresh())
        self.assertFalse(worker.refresh())
        self.assertEqual(trading.previous_session(t.date()), date(2025, 12, 31))
        self.assertFalse(trading.is_session(date(2026, 1, 2)))
        self.assertTrue(trading.is_session(t.date()))
        self.assertIn("手动录入，未经官网核验", trading.describe(t.date())["label"])
        self.assertEqual(trading.describe(t.date())["coverage"], "2024–2025")
        self.assertFalse(trading.describe(date(2025, 12, 31))["nextVerified"])
        self.assertFalse(trading.verified(t.date()))
        self.assertFalse(trading.automatic(t.date()))
        self.assertEqual(monitor_worker.interval(t, 5, 0), 0)
        cfg = dict(collector.DEFAULT, enabled=True)
        self.assertEqual(collector.target(cfg, t.replace(hour=18)), "")
        self.confirm(self.preview(workers=True))
        self.assertTrue(worker.refresh())
        self.assertFalse(trading.verified(t.date()))
        self.assertFalse(trading.automatic(t.date()))
        self.assertEqual(monitor_worker.interval(t, 5, 0), 5)
        self.assertEqual(collector.target(cfg, t.replace(hour=18)), "2026-01-05")
        closed = t.replace(day=2)
        self.assertEqual(monitor_worker.interval(closed, 5, 0), 0)
        self.assertEqual(collector.target(cfg, closed.replace(hour=18)), "")
        self.assertEqual(calendar_updates.next_year(), 2026)
        self.assertTrue(calendar_updates.wanted(t))
        self.assertTrue(self.hub._calendar_due(t))
        self.confirm(self.preview(withdraw=True))
        self.assertTrue(worker.refresh())
        self.assertTrue(trading.is_session(closed.date()))
        self.assertEqual(monitor_worker.interval(t, 5, 0), 0)
        self.assertFalse(collector.target(cfg, t.replace(hour=18)))

    def test_dates_weekdays_validity_order_and_merging(self):
        p = self.periods
        for invalid in (
            dict(year=True),
            dict(year=2025),
            dict(year=2027),
            dict(year=2028),
            dict(workers="yes"),
            dict(periods=p[:-1]),
            dict(periods=p + p),
            dict(periods=[None, *p[1:]]),
            dict(periods=[p[0] | dict(start="2025-01-01"), *p[1:]]),
            dict(periods=[p[0] | dict(start="01-01 星期五"), *p[1:]]),
            dict(periods=[p[0] | dict(end="01-17"), *p[1:]]),
            dict(periods=[p[0], p[1] | dict(end="02-29"), *p[2:]]),
            dict(periods=[p[0], p[1] | dict(end="02-09"), *p[2:]]),
            dict(periods=[*p[:2], p[3], p[2], *p[4:]]),
            dict(periods=[*p[:5], p[5] | dict(end="10-01"), p[6]]),
            dict(periods=[*p[:6], p[6] | dict(start="10-02")]),
            dict(periods=[*p[:5], p[5] | dict(name="<b>中秋</b>"), p[6]]),
            dict(periods=[p[0] | dict(start="\0"), *p[1:]]),
        ):
            with self.subTest(data=invalid), self.assertRaises(ValueError):
                self.preview(**invalid)
            self.assertFalse(self.path.exists())
        self.assertTrue(self.preview(periods=[p[0] | dict(start="2026-01-01 星期四"), *p[1:]]))
        for combined in ("中秋节、国庆节", "国庆节、中秋节"):
            draft = self.preview(periods=[*p[:5], p[6] | dict(name=combined)])
            self.assertEqual(len(draft["periods"]), 6)

    def test_official_replaces_with_differences_and_failure_preserves_manual(self):
        self.periods[1]["end"] = "02-22"
        self.confirm(self.preview(workers=True))
        raw = self.path.read_bytes()
        self.assertTrue(trading.is_session(date(2026, 2, 23)))
        watcher = calendar_updates.Watcher(self.home)
        for responses in ([INDEX, ARTICLE.replace("上证公告", "其他")], OSError):
            with patch.object(calendar_updates, "_fetch", side_effect=responses):
                text = calendar_updates.update(self.home)
                self.assertIn("手动", text)
                self.assertNotIn("按周一至周五推算", text)
            self.assertEqual(raw, self.path.read_bytes())
        with (
            patch.object(calendar_updates, "_fetch", side_effect=[INDEX, ARTICLE]),
            patch.object(calendar_updates.os, "replace", side_effect=OSError),
        ):
            self.assertIn("无法保存", calendar_updates.update(self.home))
        self.assertEqual(raw, self.path.read_bytes())
        old = self.preview()
        with patch.object(calendar_updates, "_fetch", side_effect=[INDEX, ARTICLE]):
            text = calendar_updates.update(self.home)
        self.assertIn("手动", text)
        self.assertIn("春节", text)
        self.assertFalse(trading.verified(date(2026, 2, 23)))
        self.assertTrue(watcher.refresh())
        self.assertFalse(trading.is_session(date(2026, 2, 23)))
        self.assertTrue(trading.verified(date(2026, 2, 23)))
        with self.assertRaises(ValueError):
            self.confirm(old)
        with self.assertRaises(ValueError):
            self.preview()
        calendar_updates.load(self.home)
        self.assertEqual(calendar_updates.next_year(), 2027)
        report = self.detail()["comparisons"][0]
        self.assertEqual(report["year"], 2026)
        self.assertEqual(len(report["changes"]), 1)
        self.assertIn("02-22", report["changes"][0])
        self.assertIn("02-23", report["changes"][0])
        self.path.write_text("{}")
        self.assertTrue(watcher.refresh())
        self.assertFalse(trading.verified(date(2026, 2, 23)))
        self.assertFalse(monitor_worker.interval(datetime(2026, 2, 23, 10), 5, 0))

    def test_official_notice_can_replace_calendar_open_for_reading(self):
        self.confirm(self.preview(workers=True))
        real_replace = os.replace
        original = self.path.read_bytes()
        directory = set(self.home.iterdir())
        attempts = []

        def replace(stage, target):
            attempts.append(stage)
            try:
                return real_replace(stage, target)
            finally:
                # CPython's Windows file descriptor does not share delete access.
                # Hold it through exactly one real atomic replace, no timing guesses.
                reader.close()

        with (
            self.path.open("rb") as reader,
            patch.object(calendar_updates, "_fetch", side_effect=[INDEX, ARTICLE]) as fetch,
            patch.object(calendar_updates.os, "replace", side_effect=replace),
        ):
            self.assertEqual(reader.read(), original)
            self.assertIn("已替换", calendar_updates.update(self.home))
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(len(set(attempts)), 1)
        self.assertEqual(set(self.home.iterdir()), directory)
        self.assertTrue(calendar_updates._entry(self.home, 2026)["replacedManual"]["workers"])
        self.assertEqual(self.detail()["choices"][0]["year"], 2027)

    @staticmethod
    def _windows_error(code):
        error = PermissionError("calendar busy")
        error.winerror = code
        return error

    def test_only_transient_windows_errors_retry_in_background_and_stop(self):
        self.confirm(self.preview(workers=True))
        original = self.path.read_bytes()
        directory = set(self.home.iterdir())
        for code in (5, 32, 33, 112, None):
            with (
                self.subTest(code=code),
                patch.object(calendar_updates, "_fetch", side_effect=[INDEX, ARTICLE]) as fetch,
                patch.object(
                    calendar_updates.os, "replace", side_effect=self._windows_error(code)
                ) as replace,
                patch("time.sleep") as pause,
            ):
                text = calendar_updates.update(self.home)
                self.assertIn("无法保存", text)
                self.assertIn("手动", text)
                self.assertEqual(fetch.call_count, 2)
                if code in (5, 32, 33):
                    self.assertGreater(pause.call_count, 0)
                    self.assertLessEqual(sum(c.args[0] for c in pause.call_args_list), 0.25)
                else:
                    pause.assert_not_called()
                self.assertEqual(replace.call_count, 1 + pause.call_count)
                self.assertEqual(self.path.read_bytes(), original)
                self.assertEqual(set(self.home.iterdir()), directory)
        for withdraw in (False, True):
            draft = self.preview(withdraw=withdraw)
            with (
                patch.object(
                    calendar_updates.os, "replace", side_effect=self._windows_error(5)
                ) as replace,
                patch("time.sleep") as pause,
                self.assertRaisesRegex(ValueError, "无法保存"),
            ):
                self.confirm(draft)
            pause.assert_not_called()
            self.assertEqual(replace.call_count, 1)
            self.assertEqual(self.path.read_bytes(), original)

    def test_changed_calendar_during_wait_is_preserved(self):
        self.confirm(self.preview(workers=True))
        directory = set(self.home.iterdir())
        manual = json.loads(self.path.read_bytes())
        self.assertTrue(manual["workers"])
        newer = json.dumps(dict(manual, workers=False)).encode()
        with (
            patch.object(calendar_updates, "_fetch", side_effect=[INDEX, ARTICLE]),
            patch.object(calendar_updates.os, "replace", side_effect=self._windows_error(32)) as replace,
            patch("time.sleep", side_effect=lambda _: self.path.write_bytes(newer)),
        ):
            self.assertIn("已变化", calendar_updates.update(self.home))
        self.assertEqual(replace.call_count, 1)
        self.assertEqual(self.path.read_bytes(), newer)
        self.assertEqual(set(self.home.iterdir()), directory)
        self.assertFalse(self.detail()["choices"][0]["workers"])

    def test_calendar_changes_while_downloading_do_not_overwrite_revised_dates(self):
        self.confirm(self.preview())
        manual = json.loads(self.path.read_bytes())
        self.assertEqual(manual["periods"][1]["end"], "02-23")
        manual["periods"][1]["end"] = "02-22"
        revision = json.dumps(manual).encode()

        def fetch(path):
            if path == calendar_updates._INDEX:
                return INDEX
            self.path.write_bytes(revision)
            return ARTICLE

        with patch.object(calendar_updates, "_fetch", side_effect=fetch):
            self.assertIn("已变化", calendar_updates.update(self.home))
        self.assertEqual(self.path.read_bytes(), revision)

    def test_corrupt_input_invalidates_following_years_and_rechecks_official_first(self):
        self.confirm(self.preview())
        self.confirm(self.preview(year=2027, periods=self.following))
        self.assertEqual(calendar_updates.next_year(), 2026)
        self.assertFalse(trading.is_session(date(2027, 1, 1)))
        with self.assertRaises(ValueError):
            self.preview(withdraw=True)
        with patch.object(calendar_updates, "_fetch", side_effect=[INDEX, ARTICLE]):
            self.assertIn("一致", calendar_updates.update(self.home))
        calendar_updates.load(self.home)
        self.assertTrue(trading.verified(date(2026, 1, 2)))
        self.assertFalse(trading.verified(date(2027, 1, 1)))
        self.assertFalse(trading.is_session(date(2027, 1, 1)))
        self.path.write_text("invalid")
        calendar_updates.load(self.home)
        self.assertTrue(trading.is_session(date(2027, 1, 1)))
        self.assertFalse(trading.verified(date(2026, 1, 2)))

    def test_decline_stale_or_unconfirmed_change(self):
        with self.assertRaises(ValueError):
            self.confirm(dict(token=""))
        old = self.preview()
        good = self.preview()
        with self.assertRaises(ValueError):
            self.confirm(old)
        self.confirm(good)
        with self.assertRaises(ValueError):
            self.confirm(good)
        expected = self.path.read_bytes()
        p = self.preview(workers=True)
        self.b.jobs["calendarAuto"] = object()
        with self.assertRaises(ValueError):
            self.confirm(p)
        self.b.jobs.clear()
        with patch.object(timing, "preview_expired", return_value=True), self.assertRaises(ValueError):
            self.confirm(self.preview())
        self.assertEqual(self.path.read_bytes(), expected)
        p = self.preview(workers=True)
        self.c.switch("demo")
        with self.assertRaises(ValueError):
            self.preview()
        with self.assertRaises(ValueError):
            self.confirm(p)
        self.c.switch("live")
        with self.assertRaises(ValueError):
            self.confirm(p)
        self.assertEqual(self.path.read_bytes(), expected)
        p = self.preview()
        self.path.write_text(json.dumps({}))
        with self.assertRaises(ValueError):
            self.confirm(p)
        self.assertEqual(self.path.read_text(), "{}")

    def test_new_built_in_supersedes_saved_manual_even_without_network(self):
        self.periods[1]["end"] = "02-22"
        self.confirm(self.preview(workers=True))
        with (
            patch.object(trading, "_RANGES", {k: v for k, v in self.official.items() if k < 2027}),
            patch.object(trading, "BUILTIN_END", 2026),
        ):
            calendar_updates.load(self.home)
            closed = date(2026, 2, 23)
            self.assertTrue(trading.verified(closed))
            self.assertFalse(trading.is_session(closed))
            self.assertFalse(trading.manual(closed))
            self.assertIn("春节", self.detail()["comparisons"][0]["changes"][0])
            with self.assertRaises(ValueError):
                self.preview()

    def test_editing_guarded_right_through_delivery(self):
        self.confirm(self.preview(workers=True))
        self.c.db.watch("600036", "自选")
        observer = calendar_updates.Watcher(self.home)
        cfg = dict(collector.DEFAULT, enabled=True)

        def changed(*args):
            proposal = calendar_updates.draft(
                self.home, dict(year=2026, periods=self.periods, workers=False)
            )[1]
            calendar_updates.apply_draft(self.home, proposal)
            return []

        writer = MagicMock()
        archive = collector.Context(self.home)
        self.addCleanup(archive.db.close)
        with patch.object(collector, "current", return_value=cfg):
            accepted = collector.work(
                archive,
                cfg,
                "2026-01-05",
                ("600036", "quote", 0),
                reader=changed,
                writer=writer,
                clock=lambda: datetime(2026, 1, 5, 18),
                calendar=observer,
            )
        self.assertFalse(accepted)
        self.assertFalse(observer.current())
        writer.assert_not_called()
        self.assertTrue(observer.refresh())
        self.confirm(self.preview(workers=True))
        self.assertTrue(observer.refresh())
        config = dict(monitor_state.DEFAULT, enabled=True, codes=["600036"], background=True)
        monitor_worker.ch.write(self.home / monitor_worker.CONFIG, config)

        def discard(*args):
            changed()
            return [], "test"

        with (
            patch.object(monitor_worker, "capture", side_effect=discard) as fetch,
            patch.object(monitor_worker, "process") as post,
        ):
            monitor_worker.tick(
                self.home,
                self.c.db.connection,
                {},
                config,
                lambda: datetime(2026, 1, 5, 10),
                calendar=observer,
            )
        fetch.assert_called_once()
        post.assert_not_called()

    def test_forged_manual_fields_and_unavailable_storage(self):
        self.confirm(self.preview(workers=True))
        state = json.loads(self.path.read_bytes())
        for broken in (
            state | {"verified": True},
            state | {"workers": 1},
            state | {"year": 2027},
            state | {"periods": []},
            state | {"source": "sse"},
        ):
            self.path.write_text(json.dumps(broken))
            calendar_updates.load(self.home)
            self.assertFalse(trading.manual(date(2026, 1, 5)))
            self.assertFalse(trading.worker_allowed(date(2026, 1, 5)))
            self.assertFalse(trading.verified(date(2026, 1, 5)))
        self.path.write_text(json.dumps(state))
        draft = self.preview()
        with (
            patch.object(calendar_updates.os, "replace", side_effect=OSError),
            self.assertRaises(ValueError),
        ):
            self.confirm(draft)
        self.assertEqual(json.loads(self.path.read_bytes()), state)
