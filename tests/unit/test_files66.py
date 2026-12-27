"""Frozen desktop file-dialog contract. Real tool methods are replaced with harmless recorders."""

import json
import tempfile
import unittest
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.ai import quant_controller as quant47
from radar.ai import report as report50
from radar.ai import research_chat as assistant29
from radar.ai import session_controller as cloud50
from radar.app import dispatch as service27
from radar.app import native_dialogs as native41
from radar.app import web_bridge
from radar.backtest import daily as lab16
from radar.backtest import minute as lab39
from radar.base import database as sql41
from radar.market import maintenance
from radar.market import security_status as facts41
from radar.portfolio import account as account37
from radar.portfolio import event_calendar as calendar38
from radar.strategy import session_factors as factors15

OPEN = {
    "fileFacts41": ("预览证券沿革文件", "证券沿革 (*.csv)"),
    "file39": ("预览分钟数据", "分钟线 (*.csv)"),
    "file38": ("预览事件日历", "事件记录 (*.csv)"),
    "file37": ("预览交割单", "本地交割单 (*.csv *.txt *.xls *.xlsx)"),
    "importFormula26": ("导入策略模板", "JSON (*.json)"),
    "importStrategy54": ("导入策略模板", "JSON (*.json)"),
    "importAuction15": ("导入集合竞价记录", "CSV (*.csv)"),
    "import": ("导入不复权日线", "CSV (*.csv)"),
}
SAVE = {
    "exportQuant47": ("导出虚拟账户与策略复盘", "StockRadar-模拟复盘-2026-12-11.md"),
    "exportCloud50": ("导出虚拟账户与策略复盘", "StockRadar-云端模拟-第7轮-2026-12-11.md"),
    "exportResearch29": ("导出投研报告", "StockRadar-投研-20261212-102030.md"),
    "template37": ("导出合成交割单样例", "观潮-演示交割单.csv"),
    "exportFormula26": ("导出策略模板", "StockRadar-策略-20261212-102030.json"),
    "exportStrategy54": ("导出策略模板", "StockRadar-策略-20261212-102030.json"),
    "exportDiary20": ("导出交易日志", "StockRadar-交易日志-live-20261212-102030.csv"),
    "exportReview20": ("导出复盘和笔记", "StockRadar-复盘-live-20261212-102030.md"),
    "exportValidation20": ("导出验证报告", "StockRadar-样本外验证-live-20261212-102030.csv"),
    "exportStudy22": ("导出历史检验", "StockRadar-历史信号-live-20261212-102030.csv"),
    "export16": ("导出策略回测", "StockRadar-live-20261212-102030.zip"),
    "backup": ("导出本地备份", "stockradar-live-20261212.sqlite3"),
}
LABELS = {"md": "Markdown", "csv": "CSV", "json": "JSON", "zip": "ZIP", "sqlite3": "SQLite"}
REPORTS = {"exportDiary20", "exportReview20", "exportValidation20", "exportStudy22"}
APPENDED = set(SAVE) - {"template37", "export16", "backup"}
SNAPSHOT = {"user": "sample"}
INPUT = dict(id=7, ids=[7])


def request(b, op):
    return json.loads(web_bridge.Bridge.request(b, json.dumps([op, INPUT])))


class Dialogs(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.folder = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))

        def replace(obj, name, result):
            return self.stack.enter_context(patch.object(obj, name, return_value=result))

        replace(web_bridge, "now", datetime(2026, 12, 12, 10, 20, 30))
        self.active = replace(sql41, "active", False)
        self.native = replace(native41, "request", {"native": True})
        self.open = replace(web_bridge.QFileDialog, "getOpenFileName", ("", ""))
        self.save = replace(web_bridge.QFileDialog, "getSaveFileName", ("", ""))
        self.core = core = Mock(mode="live", home=self.folder / "profile", revision15=4)
        self.b = b = Mock(
            core=core,
            window=SimpleNamespace(guard=SimpleNamespace(locked=False)),
            sensitive=False,
            jobs={},
        )
        b.snapshot.return_value = SNAPSHOT
        self.desks = b.plus.desks = {
            m: Mock()
            for m in (
                account37,
                lab39,
                facts41,
                calendar38,
                quant47,
                cloud50,
                assistant29,
            )
        }
        report = dict(day="2026-12-11")
        self.desks[quant47].report.return_value = report
        self.desks[assistant29].report = report
        replace(report50, "report", report)
        markdown = replace(assistant29, "write_file", None)
        transfer = replace(service27, "transfer", {"saved": True})
        self.outputs = {
            "exportQuant47": (markdown, 1),
            "exportCloud50": (markdown, 1),
            "exportResearch29": (markdown, 1),
            "fileFacts41": (self.desks[facts41].stage_csv, 0),
            "file39": (self.desks[lab39].stage_csv, 0),
            "file38": (self.desks[calendar38].prepare, 0),
            "file37": (self.desks[account37].read, 0),
            "template37": (replace(account37, "template", {"saved": True}), 1),
            "export16": (replace(lab16, "export_zip", None), 2),
            "importAuction15": (replace(factors15, "import_auctions", 9), 1),
            "import": (core.import_daily, 0),
            "backup": (replace(maintenance, "export_backup", None), 2),
            "exportStudy22": (b.workshop.export, 1),
        }
        for key in ("importFormula26", "exportFormula26", "importStrategy54", "exportStrategy54"):
            self.outputs[key] = (transfer, 3)
        for key in REPORTS - {"exportStudy22"}:
            self.outputs[key] = (b.desk20.export, 2)
        for fn, _ in self.outputs.values():
            if isinstance(fn.return_value, Mock):
                fn.return_value = dict(accepted=True)
        self.assertEqual(set(OPEN) | set(SAVE), self.outputs.keys())

    def test_dialog_contract_and_cancellation(self):
        for key in self.outputs:
            with self.subTest(key=key):
                self.open.reset_mock()
                self.save.reset_mock()
                expected = {"cancelled": True}
                if key in REPORTS:
                    expected = {"message": "已取消导出"}
                if key in ("backup", "export16", "importAuction15"):
                    expected = {"message": "已取消"}
                if key == "import":
                    expected = SNAPSHOT
                self.assertEqual(request(self.b, key), expected)
                if key in SAVE:
                    title, suggested = SAVE[key]
                    suffix = Path(suggested).suffix
                    self.save.assert_called_once_with(
                        self.b.window, title, suggested, f"{LABELS[suffix[1:]]} (*{suffix})"
                    )
                    self.open.assert_not_called()
                else:
                    title, pattern = OPEN[key]
                    self.open.assert_called_once_with(self.b.window, title, "", pattern)
                    self.save.assert_not_called()
                self.outputs[key][0].assert_not_called()

    def test_paths_are_passed_to_the_intended_service(self):
        for key, (fn, index) in self.outputs.items():
            with self.subTest(key=key):
                fn.reset_mock()
                dest = str(self.folder / "测试 文件")
                self.open.return_value = self.save.return_value = (dest, "")
                reply = request(self.b, key)
                self.assertNotIn("error", reply)
                fn.assert_called_once()
                suffix = Path(SAVE[key][1]).suffix if key in APPENDED else ""
                self.assertEqual(fn.call_args.args[index], dest + suffix)
                if key == "importAuction15":
                    self.assertEqual(reply, {"message": "已写入 9 条竞价记录", "imported": True})
                    self.assertEqual(self.core.revision15, 5)
                elif key == "import":
                    self.assertEqual(reply, SNAPSHOT)
                elif key == "backup":
                    self.assertEqual(reply, {"message": "备份已保存"})

    def test_auto_extension_does_not_overwrite(self):
        for key in APPENDED:
            with self.subTest(key=key):
                dest = self.folder / key
                file = dest.with_suffix(Path(SAVE[key][1]).suffix)
                file.write_text("keep")
                self.save.return_value = (str(dest), "")
                message = (
                    "已有同名文件，请选择另一个文件名"
                    if key in REPORTS
                    else "同名文件已存在，请另选名称"
                )
                self.assertEqual(request(self.b, key), {"error": message})
                self.outputs[key][0].assert_not_called()
                self.assertEqual(file.read_text(), "keep")

    def test_library_switched_by_nested_event_loop(self):
        def switch(*args):
            self.core.db = Mock()
            return str(self.folder / "new-file.csv"), ""

        self.open.side_effect = self.save.side_effect = switch
        for key in self.outputs:
            with self.subTest(key=key):
                message = "已切换行情库，请重新选择"
                if key in REPORTS:
                    message = "行情库已切换，请重新选择内容"
                elif key in ("fileFacts41", "file39", "file38", "file37", "template37"):
                    message = "已切换行情，请重新选择"
                elif key == "exportResearch29":
                    message = "报告已变化，请重新选择"
                elif key in ("exportQuant47", "exportCloud50"):
                    message = "当前行情库或锁定状态已变化"
                elif key == "export16":
                    message = "行情库已切换，请重新选择报告"
                self.assertEqual(request(self.b, key), dict(error=message))
                self.outputs[key][0].assert_not_called()

    def test_lock_during_selection_always_stops_the_handler(self):
        def lock(*args):
            self.b.window.guard.locked = True
            return str(self.folder / "new-file.csv"), ""

        self.open.side_effect = self.save.side_effect = lock
        for key in self.outputs:
            with self.subTest(key=key):
                self.b.window.guard.locked = False
                self.assertEqual(request(self.b, key), {"error": "当前行情库或锁定状态已变化"})
                self.outputs[key][0].assert_not_called()

    def test_report_generation_and_encrypted_backup_paths(self):
        def replace(*args):
            self.desks[assistant29].report = {"day": "2026-12-11"}
            return str(self.folder / "x.md"), ""

        self.save.side_effect = replace
        self.assertEqual(request(self.b, "exportResearch29"), {"error": "报告已变化，请重新选择"})
        self.save.reset_mock()
        self.active.return_value = True
        self.assertEqual(request(self.b, "backup"), {"native": True})
        self.native.assert_called_once_with(self.b, "portable41", {})
        self.save.assert_not_called()

    def test_file_groups_are_explicit(self):
        from radar.app import file_actions as fileops66

        self.assertEqual(set(fileops66.ROUTES), set(OPEN) | set(SAVE))
        self.assertTrue(all(callable(handler) for handler in fileops66.ROUTES.values()))
        with self.assertRaises(TypeError):
            fileops66.ROUTES["backup"] = object()

    def test_job_guards_still_apply_before_open(self):
        self.core.mode = "demo"
        self.assertEqual(request(self.b, "importAuction15"), dict(error="请先切换到联网行情"))
        self.core.mode = "live"
        self.b.jobs = {"sweep": object()}
        self.assertEqual(request(self.b, "importAuction15"), dict(error="请在扫描或计算结束后导入竞价"))
        self.assertEqual(request(self.b, "import"), dict(error="请先结束扫描或检查，再导入日线"))
        self.b.jobs = {"calendar17": object()}
        self.assertEqual(request(self.b, "template37"), dict(error="请等待数据库维护或交易日历核验结束"))
        self.open.assert_not_called()
        self.save.assert_not_called()
