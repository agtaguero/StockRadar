"""Desktop protocol before the bridge rewrite. Requests here cannot reach a real service."""

import json
import unittest
from contextlib import ExitStack
from operator import attrgetter
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtGui import QDesktopServices

from radar.app import web_bridge
from radar.base import host as host45
from radar.base import schema
from radar.base.data_access import ReadAccess
from radar.market import announcements as notice50
from radar.market import articles as press50

# Freeze the names and target families independently of future registry edits.
GROUPS = {
    "window.updater": "updates46".split(),
    "audit64": "audit64 auditPage64 startAudit64 stopAudit64".split(),
    "companion": "companion51".split(),
    "native": (
        "applySync60 checkUrl41 copyApt46 directory41 exportSync60 forget41 idle41 inspect41 "
        "install46 lock41 logs41 openDeb46 portable41 previewSync60 protect41 restore41 rotate41 "
        "unprotect41 update41 vault41"
    ).split(),
    "console60": "discard60 exchangePage60 pauseAccount60 pauseTask60 runtime60 stopTask60 tray60".split(),
    "plus": (
        "account37 account662 addAlert26 adopt50 advance59 agent662 ai29 alerts26 applyMinutes39 archive59 assetAdd25 "
        "assetCatalog25 assetRefresh25 assetRemove25 assetStop25 assets25 audit55 authorizeCloud50 "
        "autoProfile50 bars32 buildResearch29 calc59 calendar31 calendar38 cancel37 cancelAI29 "
        "cancelRetry50 capturePool32 channel34 checkPool50 checkRange31 checkStrategy54 "
        "clearModelKey29 cloud50 cloudHistory50 cockpit35 collector41 commit37 compare50 "
        "confirmAI29 contest56 controlCloud50 controlQuant47 cycle27 data25 deepen50 deepenBars50 "
        "deleteFormula26 deleteResearch29 detailResearch52 diffStrategy54 discard55 discard56 "
        "discardPreview50 dismissSchedule31 drill59 enable38 eventAnalyze29 eventDelete29 "
        "eventOpen29 eventSave29 eventSearch29 eventStop29 events29 evidence50 exampleReport50 "
        "experiment55 facts41 finance28 financeImport28 financeRefresh28 financeStop28 focus34 "
        "follow54 forget55 formula26 forward36 funds28 habitPage59 habits59 history30 history38 "
        "ideaTape50 import38 importFunds28 insertPersonal50 inspect39 inspectRun54 joint30 lab39 "
        "language29 ledger57 legacyFacts41 loadPractice50 loadStrategy54 lock37 manual37 manual41 "
        "market50 measure36 minuteHistory25 model29 modelLanguage29 note35 notices38 open57 "
        "openResearch29 outcomes44 pageCalendar31 pageJoint30 pageLanguage29 pageReplay32 "
        "pageResearch52 parseLanguage29 pause55 pause56 pauseCollector41 pauseFocus34 pickLesson50 "
        "play59 pool32 pref35 prepare59 preview55 preview56 previewAI29 previewCloud50 "
        "previewModelTest29 previewPersonal50 previewQuant47 previewTrial50 profile40 profile50 "
        "profile55 profileTicks50 quality30 quant47 rankingRate50 read38 readVisible50 refresh30 "
        "refreshClose50 refreshFunds28 release37 removeAlert26 repair63 replay32 report39 report44 "
        "report55 report56 reportJoint30 reportReplay32 reportTester26 research52 researchQuant47 "
        "retry59 retryCollector41 retryRefresh30 retrySchedule31 review50 rights33 run39 run55 "
        "run56 runCalendar31 runJoint30 runReplay32 runResearch52 runTester26 runs54 samePlan50 "
        "sample37 save38 saveCollector41 saveFocus34 saveFormula26 saveModel29 saveResearch29 "
        "saveRights33 saveSchedule31 saveStrategy54 saveUpdates63 schedule31 schedule50 screen26 "
        "screenCheck50 settings25 shortlist58 stageFacts41 startData25 startPractice50 startQuant47 "
        "state25 stop36 stop38 stop39 stop44 stop55 stop56 stop59 stopCalendar31 stopData25 "
        "stopFollow54 stopFunds28 stopJoint30 stopModelTest29 stopPractice50 stopRefresh30 "
        "stopReplay32 stopResearch29 stopResearch52 stopScreen26 stopTester26 stopTrial50 "
        "stopWork50 strategies54 testModel29 tester26 textStrategy54 timeline50 toggleAlert26 "
        "track50 trialCloud50 tryChannel34 undo37 updateMarket50 updateProfile50 verify38 "
        "visibleRate50 void38 voidFacts41 voidRights33 watchQuotes50 work50 writeFacts41"
    ).split(),
    "workshop": (
        "deleteRule21 replayBranch50 replayFinish replayGet replayHome replayOrders50 replayStart "
        "replayStep reportStudy22 rules21 runStudy22 saveRule21 screen21 stopStudy22 stress24 "
        "study22"
    ).split(),
    "desk20": (
        "deleteDiary20 deleteReview20 diary20 explain20 history20 models20 readReview20 report20 "
        "review20 saveDiary20 saveReview20 stopLocal20 stopValidation20 validate20 validation20"
    ).split(),
    "plan": "deletePlan19 draft19 plan19 savePlan19 saveRisk19 size19".split(),
    "minutes": "minute18 refreshMinute18 settingsMinute18 stopMinute18 watch18".split(),
    "hub": (
        "adjust17 calendar17 center17 clearCache17 compact17 confirmCalendar66 deleteAction17 "
        "diagnose17 history17 importActions17 previewCalendar66 stop17 syncAdjust17 toggle17"
    ).split(),
    "services.lab": (
        "batch16 cancel16 cancelPaper16 lab16 openPaper16 orderPaper16 paper16 report16 run16 "
        "runs16 stepPaper16"
    ).split(),
    "services.multi": "config15 journal15 picks15 research15 tune15".split(),
    "services": (
        "archive backupLocal cancelTool crosscheck flows panorama quality restoreBackup startLogin "
        "testNotify tools"
    ).split(),
    "files": (
        "backup export16 exportCloud50 exportDiary20 exportFormula26 exportQuant47 exportResearch29 "
        "exportReview20 exportStrategy54 exportStudy22 exportValidation20 file37 file38 file39 "
        "fileFacts41 import importAuction15 importFormula26 importStrategy54 template37"
    ).split(),
    "core": (
        "delete detail position read removeStrategy rule settings study subscribe toggle "
        "toggleStrategy watch"
    ).split(),
    "local": (
        "init load market mode pauseSweep pressMaterial50 refresh restoreFrame50 scan source38 "
        "sourceNotice50 sourcePress50 stop sweep"
    ).split(),
}
NAMES = {name for rows in GROUPS.values() for name in rows}
PAYLOAD = {"name": "原样传递", "id": 4, "code": "600036", "ref": "local", "doc": "paper", "mode": "live"}


def echo(target):
    return lambda op, payload: {"target": target, "op": op, "payload": payload}


class Requests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.b = b = Mock(sensitive=False, jobs={}, ready=True)
        b.window.guard = SimpleNamespace(locked=False)
        b.window.quitting = False
        b.core.mode = "live"
        b.core.db = ReadAccess(Mock())
        b.core.config = {"auto": False, "growth": True}
        b.services.has_writer.return_value = False
        b.close_schedule.pending = False
        b.check_risk.return_value = False
        b.context.return_value = {}
        b.snapshot.side_effect = lambda **kwargs: {"snapshot": True}
        b.core.mutate.side_effect = lambda op, payload, prepare: echo("core")(op, payload)
        for target in (
            "audit64",
            "console60",
            "plus",
            "workshop",
            "desk20",
            "minutes",
            "hub",
            "services.lab",
            "services.multi",
            "services",
        ):
            attrgetter(target)(b).request.side_effect = echo(target)
        b.window.updater.request.side_effect = lambda payload: echo("window.updater")(
            "updates46", payload
        )
        stack.enter_context(patch.object(web_bridge.companion51, "clear"))
        stack.enter_context(
            patch.object(
                web_bridge.companion51,
                "request",
                side_effect=lambda win, x: echo("companion")("companion51", x),
            )
        )
        for module, name in (
            (web_bridge.native41, "native"),
            (web_bridge.plan19, "plan"),
            (web_bridge.fileops66, "files"),
        ):
            stack.enter_context(
                patch.object(
                    module,
                    "request",
                    side_effect=lambda owner, op, x, *args, name=name: echo(name)(op, x),
                )
            )
        self.url = stack.enter_context(patch.object(QDesktopServices, "openUrl", return_value=True))
        self.press = stack.enter_context(
            patch.object(
                press50,
                "select",
                side_effect=lambda *a, material=False: (
                    dict(material=True) if material else "https://example.invalid/press"
                ),
            )
        )
        self.link = stack.enter_context(
            patch.object(notice50, "link", return_value="https://example.invalid/notice")
        )
        stack.enter_context(
            patch.object(web_bridge.calendar38, "link", return_value="https://example.invalid/event")
        )

    def call(self, op, data=PAYLOAD):
        return json.loads(web_bridge.Bridge.request(self.b, json.dumps([op, data])))

    def test_all_receivers_and_payloads(self):
        self.assertEqual(len(NAMES), 398)
        self.assertEqual(sum(map(len, GROUPS.values())), len(NAMES))
        for target, names in GROUPS.items():
            if target == "local":
                continue
            for name in names:
                with self.subTest(target=target, name=name):
                    self.assertEqual(self.call(name), echo(target)(name, PAYLOAD))

    def test_local_actions_and_side_effects(self):
        b = self.b
        self.assertEqual(self.call("init"), dict(snapshot=True, jobs=[]))
        self.assertEqual(self.call("mode"), dict(snapshot=True, jobs=[]))
        b.stop.assert_called_once_with(switching=True)
        b.core.switch.assert_called_once_with("live")
        b.reset_schedule.assert_called_once()
        self.assertEqual(self.call("restoreFrame50"), {})
        b.send.assert_called_once_with(state={"snapshot": True})
        self.assertEqual(self.call("pressMaterial50"), {"material": True})
        self.press.assert_called_once_with(b.core, "600036", "local", material=True)
        for op, source in (
            ("source38", "event"),
            ("sourcePress50", "press"),
            ("sourceNotice50", "notice"),
        ):
            self.assertEqual(self.call(op), {"opened": True})
            self.assertEqual(self.url.call_args.args[0].toString(), "https://example.invalid/" + source)
        self.link.assert_called_once_with(b.core, "600036", "local", "paper")
        for op in ("refresh", "market", "scan", "load"):
            self.assertEqual(self.call(op), dict(jobs=[]))
            b.launch.assert_called_with("detail" if op == "load" else op, "600036")
        self.assertEqual(self.call("sweep", {"restart": True}), {})
        b.launch_sweep.assert_called_once_with(True)
        b.jobs = {"sweep": Mock(), "refresh": Mock(), "backupLocal": Mock(), "detail": Mock()}
        self.assertEqual(self.call("pauseSweep"), {})
        b.jobs["sweep"].set.assert_called_once()
        b.close_schedule.pending = True
        self.assertEqual(self.call("stop"), {"snapshot": True})
        b.bell.cancel.assert_called_once()
        b.close_schedule.finish.assert_called_once()
        self.assertEqual(set(b.jobs), {"sweep", "backupLocal"})
        b.jobs["backupLocal"].set.assert_not_called()

    def test_all_lock_and_maintenance_guards(self):
        b = self.b
        allowed = {
            "updates46",
            "companion51",
            "runtime60",
            "discard60",
            "exchangePage60",
            "center17",
            "tools",
            "detail",
            *GROUPS["audit64"],
        }
        for locked in ("locked", "sensitive", "quit", "calendar17", "compact17"):
            b.jobs = {locked: Mock()} if locked in ("calendar17", "compact17") else {}
            b.window.guard.locked = locked == "locked"
            b.sensitive = locked in ("sensitive", "quit")
            b.window.quitting = locked == "quit"
            for name in NAMES:
                result = self.call(name)
                if b.jobs and name in allowed:
                    self.assertNotIn("error", result, (locked, name))
                    continue
                message = (
                    "请等待数据库维护或交易日历核验结束"
                    if b.jobs
                    else ("程序正在退出，已停止接收请求" if locked == "quit" else "正在维护或窗口已锁定")
                )
                self.assertEqual(result, {"error": message}, (locked, name))

    def test_switch_wait_failure_and_unknown_operation(self):
        b = self.b
        b.core.mode = "demo"
        b.jobs = {"backupLocal": b.services.daily_backup}
        self.assertEqual(
            self.call("mode", dict(waitDemo50=True, mode="live")), dict(waitingForDemoBackup50=True)
        )
        self.assertEqual(
            self.call("mode"), dict(error="请等待备份或多策略计算完成，或先暂停扫描，再切换行情")
        )
        b.stop.assert_not_called()
        b.jobs.clear()
        b.core.switch.side_effect = ValueError("do not return this")
        self.assertEqual(
            self.call("mode"),
            dict(error="切换失败，已保留原行情库。请检查目标库的权限、磁盘空间和完整性。"),
        )
        b.plus.attach.assert_called_once()
        b.core.mutate.reset_mock()
        self.assertEqual(self.call("does-not-exist"), {"error": "未知操作"})
        b.ready = False
        self.assertEqual(self.call("restoreFrame50"), {"error": "未知操作"})
        b.core.mutate.assert_not_called()
        self.assertEqual(
            self.call("refresh"), dict(message="示例数据固定在模拟收盘日，切换到联网行情可获取新数据")
        )

    def test_safe_library_diagnostics_for_launch_and_switch(self):
        for error in (
            schema.UnsupportedVersion("请使用与资料匹配的新版观潮"),
            host45.WritersRunning("请先停止独立监测和后台积累"),
        ):
            with self.subTest(error=type(error).__name__):
                self.b.core.switch.side_effect = error
                self.assertIn(str(error), web_bridge.library_error(error))
                self.assertEqual(self.call("mode"), {"error": "切换失败，已保留原行情库。" + str(error)})
                self.assertFalse(self.b.reset_schedule.called)
        self.assertNotIn("private", web_bridge.library_error(ValueError("private data")))

    def test_scan_and_risk_checks(self):
        b = self.b
        b.jobs = {"rank15": True}
        self.assertEqual(
            self.call("settings", dict(growth=False)),
            dict(error="请先暂停扫描，再调整入选范围或评分门槛"),
        )
        self.assertEqual(
            self.call("watch", dict(group="黑名单")), dict(error="请先暂停扫描，再调整黑名单")
        )
        b.jobs.clear()
        b.check_risk.return_value = True
        b.core.state.return_value = {"adjusted": True}
        self.assertEqual(self.call("position"), {"adjusted": True})
        b.capture_pool.assert_called_once()
        self.call("stepPaper16")
        b.send.assert_called_once_with(state={"snapshot": True})
        web_bridge.plan19.request.side_effect = [{"account": "paper"}, {"notices": ["ok"]}]
        self.assertEqual(self.call("savePlan19"), dict(account="paper", notices=["ok"]))
        self.assertEqual(b.send.call_count, 2)

    def test_after_switch_handlers_follow_the_current_library(self):
        b = self.b
        old_plus, old_services = b.plus, b.services
        op = GROUPS["plus"][0]
        nested_op = GROUPS["services.multi"][0]
        self.assertEqual(self.call(op), echo("plus")(op, PAYLOAD))
        self.assertEqual(self.call(nested_op), echo("services.multi")(nested_op, PAYLOAD))
        self.assertEqual(self.call("mode"), dict(snapshot=True, jobs=[]))
        b.plus, b.services = Mock(), Mock()
        b.plus.request.side_effect = echo("switched")
        b.services.multi.request.side_effect = echo("switched.multi")
        self.assertEqual(self.call(op), echo("switched")(op, PAYLOAD))
        self.assertEqual(self.call(nested_op), echo("switched.multi")(nested_op, PAYLOAD))
        old_plus.request.assert_called_once_with(op, PAYLOAD)
        old_services.multi.request.assert_called_once_with(nested_op, PAYLOAD)

    def test_read_only_routes_and_duplicate_registration(self):
        from radar.app import routes as routes66

        with self.assertRaises(ValueError):
            routes66.build((("a", "b"), echo("A")), (("b",), echo("B")))
        with self.assertRaises(TypeError):
            web_bridge.REQUESTS["new"] = object()
        self.assertEqual(set(web_bridge.REQUESTS), NAMES)
        self.assertTrue(all(callable(fn) for fn in web_bridge.REQUESTS.values()))
