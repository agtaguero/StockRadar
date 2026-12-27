"""Offline SSE annual-update checks using the 2026 notice (SSE 2025 no. 45)."""

import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import MagicMock, call, patch

from radar.app import data_hub as service17
from radar.app.core import Core
from radar.app.services import BLOCKING
from radar.base import sessions as trading
from radar.base import timing
from radar.market import calendar_updates as calendar

PATH = "/disclosure/announcement/general/c/c_20251222_10802507.shtml"
TITLE = "关于上海证券交易所2026年部分节假日休市安排的通知"
INDEX = f'<div id="sse_list_1"><a href="{PATH}" title="{TITLE}">{TITLE}</a></div>'
PERIODS = [
    "（一）元旦：1月1日（星期四）至1月3日（星期六）休市，1月5日（星期一）起照常开市。另外，1月4日（星期日）为周末休市。",
    "（二）春节：2月15日（星期日）至2月23日（星期一）休市，2月24日（星期二）起照常开市。",
    "（三）清明节：4月4日（星期六）至4月6日（星期一）休市，4月7日（星期二）起照常开市。",
    "（四）劳动节：5月1日（星期五）至5月5日（星期二）休市，5月6日（星期三）起照常开市。",
    "（五）端午节：6月19日（星期五）至6月21日（星期日）休市，6月22日（星期一）起照常开市。",
    "（六）中秋节：9月25日（星期五）至9月27日（星期日）休市，9月28日（星期一）起照常开市。",
    "（七）国庆节：10月1日（星期四）至10月7日（星期三）休市，10月8日（星期四）起照常开市。",
]
PARAGRAPHS = [
    "上证公告〔2025〕45号",
    "上海证券交易所现将2026年部分节假日休市安排通知如下。",
    "一、休市安排",
    *PERIODS,
    "二、有关清算事宜另行安排。",
    "上海证券交易所",
    "2025年12月22日",
]
ARTICLE = (
    f'<h2>栏目</h2><div class="article-infor "><h2>{TITLE}</h2><div class="allZoom">'
    + "".join(f"<p>{p}</p>" for p in PARAGRAPHS)
    + "</div></div>"
)


# SSE letter 2026 no. 4229, published 2026-12-23. New number format and a line of address.
LETTER = [
    "上证函〔2026〕4229号",
    "各市场参与人：",
    "根据中国证监会有关通知要求，上海证券交易所（以下简称本所）现将2027年部分节假日休市安排通知如下。",
    "一、休市安排：",
    "（一）元旦：1月1日（星期五）至1月3日（星期日）休市，1月4日（星期一）起照常开市。",
    "（二）春节：2月5日（星期五）至2月13日（星期六）休市，2月15日（星期一）起照常开市。"
    "另外，1月31日（星期日）、2月14日（星期日）为周末休市。",
    "（三）清明节：4月3日（星期六）至4月5日（星期一）休市，4月6日（星期二）起照常开市。",
    "（四）劳动节：5月1日（星期六）至5月5日（星期三）休市，5月6日（星期四）起照常开市。"
    "另外，5月8日（星期六）为周末休市。",
    "（五）端午节：6月9日（星期三）休市，6月10日（星期四）起照常开市。",
    "（六）中秋节：9月15日（星期三）休市，9月16日（星期四）起照常开市。",
    "（七）国庆节：10月1日（星期五）至10月7日（星期四）休市，10月8日（星期五）起照常开市。"
    "另外，9月26日（星期日）、10月9日（星期六）为周末休市。",
    "二、有关清算事宜，根据中国证券登记结算有限责任公司的安排进行。",
    "三、有关春节、国庆节测试事宜，本所将另行通知。",
    "请各市场参与人据此安排相关工作。",
    "上海证券交易所",
    "2026年12月23日",
]
LETTER_PATH = "/disclosure/announcement/general/c/c_20261223_10841920.shtml"


def letter(lines):
    title = TITLE.replace("2026", "2027")
    body = "".join(f"<p>{p}</p>" for p in lines)
    return f'<div class="article-infor"><h2>{title}</h2><div class="allZoom">{body}</div></div>'


class Official2027(unittest.TestCase):
    """The notice that releases up to 6.0.5 could not read."""

    def setUp(self):
        clock = patch.object(timing, "now", return_value=datetime(2026, 12, 25))
        clock.start()
        self.addCleanup(clock.stop)

    def test_original_matches_the_built_in_year(self):
        self.assertEqual(calendar._parse(2027, LETTER_PATH, letter(LETTER)), trading._RANGES[2027])

    def test_opening_may_vary_but_dates_and_identity_may_not(self):
        without = [LETTER[0], *LETTER[2:]]
        self.assertEqual(calendar._parse(2027, LETTER_PATH, letter(without)), trading._RANGES[2027])
        for lines in (
            ["上证发〔2026〕4229号", *LETTER[1:]],
            [LETTER[0].replace("2026", "2025"), *LETTER[1:]],
            [LETTER[0], *LETTER[3:]],
            [LETTER[0], LETTER[2], *LETTER[2:]],
            [*LETTER[:2], "说明一", "说明二", *LETTER[2:]],
            [*LETTER[:3], "补充说明", *LETTER[4:]],
            [*LETTER[:4], *LETTER[5:]],
            [*LETTER[:11], "二、另行休市。", *LETTER[12:]],
            [*LETTER[:-1], "2026年12月22日"],
        ):
            with self.subTest(first=lines[:3]), self.assertRaises(ValueError):
                calendar._parse(2027, LETTER_PATH, letter(lines))


class Calendar17(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.expected = trading._RANGES[2026]
        # Simulate upgrading a release with 2024–2025 built in. No fictional future dates.
        for mock in (
            patch.object(timing, "now", return_value=datetime(2026, 12, 12)),
            patch.object(trading, "BUILTIN_END", 2025),
            patch.object(trading, "_RANGES", {year: trading._RANGES[year] for year in (2024, 2025)}),
            patch.object(trading, "_calendar", trading._calendar),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        calendar.load(self.home)

    @patch.object(calendar, "_fetch", side_effect=[INDEX, ARTICLE, INDEX])
    def test_worker_then_offline_load_resets_cached_adjacency(self, fetch):
        self.assertEqual(calendar.next_year(), 2026)
        last, first = date(2025, 12, 31), date(2026, 1, 5)
        self.assertEqual(trading.next_session(last), date(2026, 1, 1))
        self.assertEqual(trading.previous_session(first), date(2026, 1, 2))
        self.assertIn("2026", calendar.update(self.home))
        self.assertEqual(fetch.call_args_list, [call(calendar._INDEX), call(PATH)])
        self.assertFalse(trading.verified(first))
        calendar.load(self.home)
        self.assertEqual(fetch.call_count, 2)
        self.assertTrue(trading.verified(first))
        self.assertEqual(trading.next_session(last), first)
        self.assertEqual(trading.previous_session(first), last)
        self.assertEqual(trading.describe(first)["coverage"], "2024–2026")
        self.assertEqual(calendar.next_year(), 2027)
        snapshot = calendar._cache(self.home, 2026).read_bytes()
        message = calendar.update(self.home)
        self.assertIn("2027", message)
        self.assertIn("推算", message)
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(calendar._cache(self.home, 2026).read_bytes(), snapshot)

    def test_background_calendar_reloads_after_atomic_update_and_invalidation(self):
        worker = calendar.Watcher(self.home)
        self.assertFalse(worker.refresh())
        with patch.object(calendar, "_fetch", side_effect=[INDEX, ARTICLE]):
            self.assertIn("已核验", calendar.update(self.home))
        self.assertTrue(worker.refresh())
        self.assertTrue(trading.automatic(date(2026, 1, 5)))
        self.assertFalse(trading.is_session(date(2026, 1, 1)))
        calendar._cache(self.home, 2026).write_text("{}")
        self.assertTrue(worker.refresh())
        self.assertFalse(trading.automatic(date(2026, 1, 5)))

    def test_structure_dates_weekdays_and_all_festivals_required(self):
        self.assertEqual(calendar._parse(2026, PATH, ARTICLE), self.expected)
        for old, new in (
            (TITLE, "改版"),
            ("〔2025〕", "〔2026〕"),
            ("12月22日", "12月21日"),
            (PERIODS[0], ""),
            (PERIODS[2], PERIODS[3]),
            ("星期四", "星期五"),
            ("2月24日（星期二）", "2月25日（星期三）"),
            ("1月4日（星期日）", "1月5日（星期一）"),
            ("端午节", "其他"),
            ("2月23日", "2月30日"),
        ):
            with self.subTest(change=old), self.assertRaises(ValueError):
                calendar._parse(2026, PATH, ARTICLE.replace(old, new))

    def test_annual_only_fixed_host_and_matching_title(self):
        self.assertIsNone(calendar._find(2027, INDEX))
        self.assertIsNone(calendar._find(2026, INDEX.replace(TITLE, "关于2026年春节休市安排的公告")))
        for html in (
            INDEX + INDEX,
            INDEX.replace(PATH, "https://example.invalid/"),
            INDEX.replace(PATH, "//other.example/" + PATH),
            INDEX.replace("20251222", "20271222"),
            INDEX.replace(f">{TITLE}<", ">不一致<"),
        ):
            with self.subTest(html=html), self.assertRaises(ValueError):
                calendar._find(2026, html)
        with patch.object(calendar, "build_opener") as builder:
            with self.assertRaises(ValueError):
                calendar._fetch("http://www.sse.com.cn/")
            builder.assert_not_called()

    @patch.object(calendar, "build_opener")
    def test_transport_bounds_and_origin(self, builder):
        response = MagicMock(status=200)
        builder.return_value.open.return_value.__enter__.return_value = response
        response.geturl.return_value = "https://example.invalid/"
        with self.assertRaises(ValueError):
            calendar._fetch(PATH)
        response.read.assert_not_called()
        response.geturl.return_value = calendar._SITE + PATH
        response.read.return_value = b"x" * (calendar._MAX_BYTES + 1)
        with self.assertRaises(ValueError):
            calendar._fetch(PATH)
        response.read.assert_called_once_with(calendar._MAX_BYTES + 1)

    @patch.object(calendar, "_fetch")
    def test_refuse_bad_network_markup_or_disk(self, fetch):
        for replies in ([TimeoutError()], [INDEX, "<html>暂不可用</html>"], [INDEX, ARTICLE]):
            with (
                self.subTest(count=len(replies)),
                patch.object(calendar.os, "replace", side_effect=OSError()),
            ):
                fetch.side_effect = replies
                self.assertIn("推算", calendar.update(self.home))
                self.assertEqual(list(self.home.iterdir()), [])
                self.assertEqual(calendar.next_year(), 2026)

    @patch.object(calendar, "_fetch")
    def test_cache_revalidated_offline_builtin_cannot_be_overwritten(self, fetch):
        calendar._cache(self.home, 2025).write_text("{}")
        path = calendar._cache(self.home, 2026)
        for text in (
            "{",
            "null",
            json.dumps(dict(path=PATH, html=ARTICLE.replace("元旦", "异常"))),
            json.dumps(dict(path="https://example.invalid", html=ARTICLE)),
        ):
            path.write_text(text)
            calendar.load(self.home)
            self.assertTrue(trading.verified(date(2025, 1, 1)))
            self.assertFalse(trading.verified(date(2026, 1, 1)))
        fetch.assert_not_called()
        with self.assertRaises(ValueError):
            trading._install({trading.BUILTIN_END + 2: ()})


class Automatic(unittest.TestCase):
    """The yearly lookup is quiet, rare and never blocks a page."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.now = datetime(2026, 12, 1, 9)
        for mock in (
            patch.object(timing, "now", lambda: self.now),
            patch.object(trading, "BUILTIN_END", 2025),
            patch.object(trading, "_RANGES", {year: trading._RANGES[year] for year in (2024, 2025)}),
            patch.object(trading, "_calendar", trading._calendar),
            patch.object(service17, "calendar17", calendar),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        self.core = Core(self.home)
        self.addCleanup(lambda: self.core.db.close())
        self.core.switch("live")
        self.b = MagicMock(core=self.core, jobs={})
        self.b.services.has_writer.return_value = False
        self.b.services.thread_map = {}
        self.b.snapshot.return_value = {}
        self.hub = service17.Hub(self.b, [])
        self.runs = []
        run = patch.object(self.hub, "run", lambda name, work: self.runs.append((name, work)))
        run.start()
        self.addCleanup(run.stop)

    def poll(self, text):
        self.now = datetime.fromisoformat(text)
        before = len(self.runs)
        self.hub.poll(self.now)
        return len(self.runs) - before

    def test_window_interval_and_missed_boundary(self):
        # 2026 is not verified here, so both this and last December qualify.
        self.assertEqual(self.poll("2025-11-30 10:00:00"), 0)
        self.assertEqual(self.poll("2025-12-01 10:00:00"), 1)
        self.assertEqual(self.poll("2025-12-01 13:59:59"), 0)
        self.assertEqual(self.poll("2025-12-01 14:00:00"), 1)
        self.assertEqual(self.poll("2026-03-02 10:00:00"), 1)
        # A clock that was moved back does not postpone the lookup for months.
        self.assertEqual(self.poll("2026-02-02 10:00:00"), 1)

    def test_restart_keeps_the_interval(self):
        self.assertEqual(self.poll("2025-12-01 10:00:00"), 1)
        again = service17.Hub(self.b, [])
        with patch.object(again, "run") as run:
            again.poll(datetime(2025, 12, 1, 11))
        run.assert_not_called()

    def test_demo_never_polls_even_when_auto_flags_are_set(self):
        self.core.switch("demo")
        self.core.config["auto"] = self.hub.auto = True
        self.assertEqual(self.poll("2025-12-01 17:00:00"), 0)

    def test_unusable_calendar_timestamp_is_replaced_by_local_time(self):
        service17.center17.write(
            self.core.db.connection, service17.CALENDAR_KEY, "2025-12-01T08:00:00+08:00"
        )
        self.assertEqual(self.poll("2025-12-01 10:00:00"), 1)
        self.assertEqual(self.poll("2025-12-01 10:01:00"), 0)

    def test_preference_other_jobs_and_writers_come_first(self):
        self.core.config["auto"] = False
        self.assertEqual(self.poll("2025-12-01 10:00:00"), 0)
        self.core.config["auto"] = True
        self.b.jobs["refresh"] = object()
        self.assertEqual(self.poll("2025-12-01 10:00:05"), 0)
        self.b.jobs.clear()
        self.b.services.has_writer.return_value = True
        self.assertEqual(self.poll("2025-12-01 10:00:10"), 0)
        self.b.services.has_writer.return_value = False
        self.assertEqual(self.poll("2025-12-01 10:00:15"), 1)

    def test_pages_cannot_request_the_quiet_job_and_it_blocks_nothing(self):
        self.assertNotIn(service17.AUTO_CALENDAR, service17.OPERATIONS)
        self.assertIn(service17.AUTO_CALENDAR, service17.JOBS)
        self.assertNotIn(service17.AUTO_CALENDAR, BLOCKING)
        with self.assertRaises(ValueError):
            self.hub.request(service17.AUTO_CALENDAR, {})

    def finish(self):
        name, work = self.runs[-1]
        self.b.jobs[name] = token = MagicMock()
        self.b.send.reset_mock()
        self.hub.receive(name, "done", work(token, None), token)
        self.assertNotIn(name, self.b.jobs)
        return self.b.send.call_args.kwargs

    def test_unpublished_is_silent_then_success_updates_without_restart(self):
        self.poll("2025-12-22 08:00:00")
        with patch.object(calendar, "_fetch", side_effect=OSError):
            self.assertEqual(set(self.finish()), {"jobs"})
        self.b.services.record_error.assert_not_called()
        self.assertFalse(trading.verified(date(2026, 1, 5)))
        self.poll("2025-12-22 20:00:00")
        with patch.object(calendar, "_fetch", side_effect=[INDEX, ARTICLE]):
            packet = self.finish()
        self.assertIn("2026", packet["message"])
        self.assertIn("state", packet)
        self.assertTrue(trading.verified(date(2026, 1, 5)))
        self.assertEqual(self.poll("2025-12-23 20:00:00"), 0)
        self.assertEqual(self.poll("2026-12-01 09:00:00"), 1)
