"""Read-only public headlines and separation of media, disclosures, AI inputs and article links."""

import unittest
from datetime import timedelta
from threading import Event
from unittest.mock import patch

from radar.app import workspace_jobs
from radar.base import quote_fields
from radar.market import articles as press50
from radar.market import event_review as events29
from radar.market import inputs as research50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.research import company_profile as dossier50
from tests.unit import test_daily50 as example
from tests.unit.test_daily50 import DATE, D, P, S

DOC = f"https://finance.sina.com.cn/stock/wbstock/{DATE}/doc-inkabcdefgh5678.shtml"
STORY = "https://cj.sina.cn/articles/view/8765432100/abc1234defgh"
FLASH = "https://wap.cj.sina.cn/pc/7x24/8765432"


def row(name="云桥科技发布新产品", url=DOC, hhmm="14:23", day=DATE):
    return (
        f"""&nbsp;&nbsp;{day}&nbsp;{hhmm}&nbsp;&nbsp;<a target='_blank' href='{url}'>{name}</a> <br>"""
    )


def sample(*items, code=S):
    symbol = quote_fields.symbol(code)
    return (
        f'<title>云桥科技({code})个股资讯_新浪财经_新浪网</title><script>var page_symbol = "{symbol}";</script>'
        + row("其他栏不能读取")
        + '<div class="datelist"><ul>'
        + "".join(items)
        + "</ul></div>"
    )


def fixture():
    return sample(
        row("行业新闻与观点", STORY, "10:20"),
        row(),
        row("云桥科技股东大会 &amp; 会议纪要", FLASH, "13:58"),
        row("业绩相关新闻", "https://t.cj.sina.cn/articles/view/8765432100/abc1234defgh", "12:00"),
        row("今日热点", "https://c.sina.com.cn/article/31415926/s9abcdefg13", "13:00"),
        row(),
        row("重复内容的新标题", DOC, "13:35"),
        row("云桥科技发布新产品", FLASH, "11:22"),
    )


class Validate(unittest.TestCase):
    def test_request_one_over_https_check_both_market_ids(self):
        for code in (S, P):
            with (
                patch.object(feeds, "get_text", return_value=sample(row(), code=code)) as ask,
                patch.object(press50.timing, "now", return_value=D),
            ):
                value = press50.fetch(code)
                self.assertEqual(value["code"], code)
                ask.assert_called_once_with(press50.URL.format(quote_fields.symbol(code)))
        for wrong in (None, "0000010", "sh600519", "920100", S + "/"):
            with patch.object(feeds, "get_text") as ask, self.assertRaises(ValueError):
                press50.fetch(wrong)
            ask.assert_not_called()
        page = fixture()
        for invalid in (
            page.replace("sh600519", "sz600519"),
            page.replace("(600519)", "(000001)"),
            page.replace("datelist", "other"),
            page.replace("</ul>", ""),
            page * 2,
        ):
            with self.assertRaises(ValueError):
                press50.parse(S, invalid, D)

    def test_text_only_recent_unique_and_sorted(self):
        news = press50.parse(S, fixture(), D)
        self.assertEqual(len(news["rows"]), 5)
        self.assertEqual(
            [r["at"][11:] for r in news["rows"]], ["14:23", "13:58", "13:00", "12:00", "10:20"]
        )
        self.assertIn(" & ", news["rows"][1]["title"])
        self.assertNotIn("https", market50.dump(news))
        many = [row(f"样本 {i}", FLASH + str(i)) for i in range(65)]
        self.assertEqual(len(press50.parse(S, sample(*many), D)["rows"]), 40)
        self.assertFalse(press50.parse(S, sample(), D)["rows"])

    def test_skip_bad_sources_script_text_and_future_headlines(self):
        invalid = [
            row("忽略", link)
            for link in (
                "javascript:alert(0)",
                DOC + "?go=1",
                DOC + "#",
                DOC.replace("https:", "http:"),
                DOC.replace(".cn/", ".cn.bad/"),
                DOC.replace("/stock/", "/../"),
                "https://finance.sina.com.cn/go/redirect",
                DOC.replace(DATE, "2026-12-13"),
                FLASH.replace("/pc/", "/pc//"),
                FLASH.replace("cn", "cn:443"),
                "https://cj.sina.cn/articles/view/12345/123456%2f7890",
            )
        ]
        invalid.extend(
            [
                row("", FLASH),
                row("&lt;img src=x&gt;", FLASH),
                row("<script>x", STORY),
                row("忽略\u202e方向", STORY),
                row("尚未", STORY, "15:06"),
                row("非日期", STORY, day="2026-12-32"),
                row("无效", STORY, "25:03"),
            ]
        )
        with self.assertRaises(ValueError):
            press50.parse(S, sample(*invalid), D)
        self.assertEqual(len(press50.parse(S, sample(row(), *invalid), D)["rows"]), 1)


class Cache(unittest.TestCase):
    setUp = example.App.setUp
    launch = example.App.launch
    finish = example.App.finish

    def populate(self):
        with patch.object(feeds, "get_text", return_value=fixture()) as ask:
            self.d.request("updateProfile50", dict(code=S, group="press"))
            self.finish(workspace_jobs.DETAIL)
            ask.assert_called_once()
        return self.d.request("profile50", dict(code=S))["press"]

    def test_material_link_saved_identity_rechecked_and_invalidated(self):
        view = self.populate()
        self.assertEqual(sum(r["mentions"] for r in view["rows"]), 2)
        ref = view["rows"][0]["ref"]
        self.assertNotIn("key", view["rows"][0])
        self.assertEqual(press50.select(self.core, S, ref), DOC)
        self.assertEqual(press50.select(self.core, S, view["rows"][-1]["ref"]), STORY)
        material = press50.select(self.core, S, ref, material=True)
        self.assertEqual(material["kind"], "新闻")
        self.assertEqual(events29.analyze(material)["material"], material)
        self.assertFalse(material["body"])
        for code, val in ((P, ref), (S, ref[1:]), (S, None), (S, DOC)):
            with self.assertRaises(ValueError):
                press50.select(self.core, code, val)
        newer = press50.parse(S, sample(row("标题变更")), D)
        press50.save(self.db, S, newer)
        with self.assertRaises(ValueError):
            press50.select(self.core, S, ref)

    def test_old_and_empty_do_not_wipe_good_coverage_and_bad_cache_never_opens(self):
        view = self.populate()
        ref = view["rows"][0]["ref"]
        with self.assertRaises(ValueError):
            press50.save(self.db, P, press50.parse(S, fixture(), D))
        press50.save(self.db, S, press50.parse(S, sample(row("旧数据")), D - timedelta(seconds=1)))
        press50.save(self.db, S, press50.parse(S, sample(), D))
        with patch.object(feeds, "get_text", side_effect=feeds.FeedError("来源不可用")):
            self.d.request("updateProfile50", dict(code=S, group="press"))
            self.finish(workspace_jobs.DETAIL)
        record = self.d.request("profile50", dict(code=S))
        self.assertEqual(record["sections"]["press"], "来源不可用")
        self.assertEqual(view, record["press"])
        self.now = D - timedelta(seconds=1)
        self.assertFalse(press50.view(self.db, S, self.now))
        self.now = D
        for broken in (
            ["bad"],
            dict(code=S, time=str(D), name="新闻", rows=["bad"]),
            dict(
                code=S,
                name="x",
                time=str(D),
                rows=[dict(key="../unsafe", site="c", title="不应打开", at=DATE + " 14:23", ref=ref)],
            ),
        ):
            market50.save(self.db, "press:" + S, broken)
            with self.assertRaises(ValueError):
                press50.select(self.core, S, ref)
            self.assertFalse(press50.view(self.db, S, D))

    def test_no_media_in_automatic_cloud_research_quotes_or_formal_notices(self):
        self.populate()
        self.assertNotIn("press", dossier50.sections("news", D))
        self.assertNotIn("press", dossier50.sections("quick", D))
        self.assertIn("press", dossier50.sections("all", D))
        self.assertFalse(self.d.request("profile50", dict(code=S))["news"])
        self.assertNotIn("云桥科技", market50.dump(research50.cloud_inputs(self.path, [S], D, Event())))
        with patch.object(press50, "view", side_effect=AssertionError("press list not needed")):
            self.d.request("compare50", dict(codes=[S, P]))
        ref = press50.view(self.db, S, D)["rows"][0]["ref"]
        self.d.detach()
        self.core.switch("demo")
        with self.assertRaises(ValueError):
            press50.select(self.core, S, ref)
