import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.app import core
from radar.base import database
from radar.market import cninfo as news29
from radar.portfolio import event_calendar as cal

T = datetime(2026, 12, 9, 10, 30)
C = "600036"
ORG = "gssh0600036"
RAW = dict(
    secCode=C,
    orgId=ORG,
    secName="合成企业",
    announcementId="1225675080",
    announcementTime=1794931200000,
    announcementTitle="关于限售股份解禁的提示性公告",
    adjunctUrl="finalpage/2026-11-18/1225675080.PDF",
)


def local(code=C, when="2026-12-10"):
    return cal.normalize(
        dict(
            code=code,
            title="减持计划",
            disclosed="2026-12-01",
            event=when,
            source="本地核对",
            ref="test",
        )
    )


class Events(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        (self.root / "mode").write_text("live")
        self.c = core.Core(self.root)
        self.addCleanup(lambda: self.c.db.close())
        self.db = self.c.db.connection
        self.b = SimpleNamespace(core=self.c, jobs={}, notify=Mock(), hub=Mock(), send=Mock())
        self.desk = cal.Desk(self.b)

    def test_types(self):
        examples = [
            "风险警示",
            "收到立案通知",
            "复牌",
            "诉讼",
            "减持",
            "限售解禁",
            "股份质押",
            "业绩预告",
            "预约披露",
            "回购",
            "分红",
            "中标",
            "重组",
        ]
        self.assertEqual([cal.categories(k)[0] for k in examples], cal.CATEGORIES[:-1])
        self.assertEqual(len(cal.categories("股份回购以及减持")), 2)

    def test_no_network_default(self):
        self.c.db.watch(C, "自选")
        self.desk.poll(T)
        self.b.hub.run.assert_not_called()
        self.desk.request("enable38", dict(enabled=True, hours=2))
        self.desk.poll(T)
        self.b.hub.run.assert_called_once()
        self.c.switch("demo")
        self.assertFalse(cal.policy(self.c)["enabled"])
        with self.assertRaises(ValueError):
            self.desk.request("notices38", {})

    def test_issuer_and_time(self):
        with (
            patch.object(news29, "_org", return_value=ORG),
            patch.object(news29, "_load", return_value={"announcements": [RAW, RAW]}) as fetch,
        ):
            rows = cal.fetch(C, Event())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["event"], "")
        self.assertEqual(rows[0]["disclosed"], "2026-11-18")
        self.assertEqual(rows[0]["at"], "")
        self.assertTrue(rows[0]["url"].startswith("https://static.cninfo.com.cn/"))
        self.assertEqual(fetch.call_args.args[1]["pageSize"], 10)
        different = cal.external(C, ORG, [dict(RAW, adjunctUrl="https://other.invalid")])[0]
        self.assertNotIn("other", different["url"])
        with self.assertRaises(ValueError):
            cal.external("000001", ORG, [RAW])
        for url in (
            "file:///tmp/x",
            "https://www.cninfo.com.cn.fake.invalid",
            "https://www.sse.com.cn@other.invalid",
            "http://www.sse.com.cn/",
        ):
            with self.assertRaises(ValueError):
                cal.validate_url(url)

    def test_correction_preserves_manual_verified_date(self):
        r = cal.external(C, ORG, [RAW])[0]
        self.assertEqual(cal.accept(self.db, T, C, [r], 2), 1)
        self.desk.request("read38", dict(id=1, seen=True))
        self.assertTrue(cal.agenda(self.db, T.date())[0]["seen"])
        self.desk.request("verify38", dict(id=1, event="2026-12-16", note="核对原件"))
        self.assertEqual(cal.accept(self.db, T, C, [r], 2), 0)
        self.assertEqual(cal.agenda(self.db, T.date())[0]["event"], "2026-12-16")
        self.assertEqual(cal.accept(self.db, T, C, [dict(r, title="更正后的实际日期")], 2), 1)
        current = cal.agenda(self.db, T.date())[0]
        self.assertEqual(current["version"], 3)
        self.assertFalse(current["seen"])
        self.assertFalse(current["event"])
        with self.assertRaises(ValueError):
            self.desk.request("verify38", dict(id=1, event="2026-12-21", note="过期编辑"))
        self.desk.request("void38", dict(id=3, confirm=True))
        self.assertFalse(cal.agenda(self.db, T.date()))
        self.assertEqual(len(self.desk.request("history38", dict(id=3))["versions"]), 4)

    def test_issuer_rows_and_next_poll_checkpoint_commit_together(self):
        token = self.b.jobs[cal.JOB] = Event()
        item = (C, [local()])
        self.db.execute("""CREATE TEMP TRIGGER fail_checkpoint BEFORE INSERT ON check38
                          BEGIN SELECT RAISE(ABORT, 'checkpoint failed'); END""")
        with self.assertRaisesRegex(database.IntegrityError, "checkpoint failed"):
            self.desk.receive(cal.JOB, "issuer", item, token)
        self.assertEqual(self.desk.changed, 0)
        self.b.send.assert_not_called()
        self.assertFalse(self.db.in_transaction)
        self.assertIsNone(self.c.db.one("SELECT 1 FROM notices38"))
        self.db.execute("DROP TRIGGER fail_checkpoint")
        self.desk.receive(cal.JOB, "issuer", item, token)
        self.assertEqual(self.desk.changed, 1)
        self.assertEqual(self.c.db.one("SELECT count(*) FROM notices38")[0], 1)
        self.assertEqual(self.c.db.one("SELECT code FROM check38")[0], C)

    def test_retry_and_scope(self):
        self.c.db.position(C, 10, 100)
        self.c.db.watch("600519", "自选")
        self.c.db.watch("600030", "黑名单")
        self.assertEqual(cal.queue(self.db, T), [C, "600519"])
        cal.accept(self.db, T, C, [local()], 6)
        cal.accept(self.db, T, "600519", None, 6)
        self.assertFalse(cal.queue(self.db, T))
        self.assertEqual(cal.queue(self.db, T + timedelta(minutes=11)), ["600519"])
        cal.accept(self.db, T, C, None, 6)
        self.assertEqual(len(cal.agenda(self.db, T.date())), 1)

    def test_alerts_and_read(self):
        self.c.db.position(C, 10, 100)
        with self.db:
            for item in (local("600519"), local(), local("600030", "")):
                cal.store(self.db, item, T)
        agenda = cal.agenda(self.db, T.date())
        self.assertEqual(agenda[0]["code"], C)
        self.assertEqual(len(cal.notify(self.db, T)), 2)
        self.assertEqual(len(cal.notify(self.db, T)), 0)
        self.assertEqual(len(cal.notify(self.db, T + timedelta(days=1))), 2)

    def test_file_atomic_preview(self):
        p = self.root / "events.csv"
        raw = "证券代码,公告标题,披露日期,事件日期,来源\n600036,业绩快报,2026-12-01,,交易所\n"
        p.write_bytes((raw + "bad,股份质押,,,测试").encode("gb18030"))
        with self.assertRaisesRegex(ValueError, "第 3 行"):
            self.desk.prepare(p)
        self.assertFalse(cal.view(self.c)["rows"])
        p.write_bytes(raw.encode("gb18030"))
        page = self.desk.prepare(p)
        with self.assertRaises(ValueError):
            self.desk.request("import38", dict(token="unknown", confirm=True))
        self.desk.request("import38", dict(token=page["token"], confirm=True))
        self.assertEqual(len(cal.view(self.c)["rows"]), 1)
