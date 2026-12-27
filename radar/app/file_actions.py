"""Desktop file actions. Only Bridge creates the short-lived handler for a selected operation."""

from functools import partial
from pathlib import Path

from radar.ai import quant_controller as quant47
from radar.ai import report as report50
from radar.ai import research_chat as assistant29
from radar.ai import session_controller as cloud50
from radar.app import dispatch as service27
from radar.app import file_picker as filepicker66
from radar.app import native_dialogs as native41
from radar.app import routes as routes66
from radar.app import strategy_workshop as service24
from radar.backtest import daily as lab16
from radar.backtest import minute as lab39
from radar.base import database as sql41
from radar.market import maintenance
from radar.market import security_status as facts41
from radar.portfolio import account as account37
from radar.portfolio import event_calendar as calendar38
from radar.strategy import session_factors as factors15

_PREVIEWS = {
    "fileFacts41": (facts41, "预览证券沿革文件", "证券沿革 (*.csv)"),
    "file39": (lab39, "预览分钟数据", "分钟线 (*.csv)"),
    "file38": (calendar38, "预览事件日历", "事件记录 (*.csv)"),
    "file37": (account37, "预览交割单", "本地交割单 (*.csv *.txt *.xls *.xlsx)"),
    "template37": (account37, "导出合成交割单样例", "CSV (*.csv)"),
}
_REPORTS = {
    service24.EXPORT: ("导出历史检验", "历史信号", "csv", "CSV"),
    "exportDiary20": ("导出交易日志", "交易日志", "csv", "CSV"),
    "exportReview20": ("导出复盘和笔记", "复盘", "md", "Markdown"),
    "exportValidation20": ("导出验证报告", "样本外验证", "csv", "CSV"),
}


class Actions:
    def __init__(self, bridge, dialog, now):
        self.bridge = bridge
        self.core = bridge.core
        self.now = now
        self.choose = partial(filepicker66.choose, bridge, dialog)

    def simulation(self, op, x):
        cloud = op == "exportCloud50"
        desk = cloud50 if cloud else quant47
        owner = self.bridge.plus.desks[desk]
        key = x.get("id")
        report = report50.report(owner.db, key) if cloud else owner.report(key, True)
        prefix = f"云端模拟-第{key}轮" if cloud else "模拟复盘"
        path = self.choose(
            "导出虚拟账户与策略复盘",
            "Markdown (*.md)",
            suggest=f"StockRadar-{prefix}-{report['day']}.md",
            append=".md",
            current=lambda: self.bridge.plus.desks[desk] is owner,
            changed=filepicker66.LOCKED,
        )
        assistant29.write_file(self.core.home, path, report)
        return dict(message="已导出本轮复盘与逐笔记录")

    def research(self, op, x):
        owner = self.bridge.plus.desks[assistant29]
        report = owner.report
        if not report:
            raise ValueError("请先生成报告")
        path = self.choose(
            "导出投研报告",
            "Markdown (*.md)",
            suggest=f"StockRadar-投研-{self.now():%Y%m%d-%H%M%S}.md",
            append=".md",
            current=lambda: self.bridge.plus.desks[assistant29] is owner and report is owner.report,
            changed="报告已变化，请重新选择",
        )
        assistant29.write_file(self.core.home, path, report)
        return dict(message="报告与依据已导出")

    def ledger(self, op, x):
        service, title, pattern = _PREVIEWS[op]
        owner = self.bridge.plus.desks[service]
        path = self.choose(
            title,
            pattern,
            suggest="观潮-演示交割单.csv" if op == "template37" else "",
            current=lambda: self.bridge.plus.desks[service] is owner,
            changed=filepicker66.DESK_CHANGED,
        )
        if op == "template37":
            return account37.template(self.core.home, path)
        if op == "file37":
            return owner.read(path)
        if op == "file38":
            return owner.prepare(path)
        return owner.stage_csv(path)

    def strategy(self, op, x):
        saving = op in ("exportFormula26", "exportStrategy54")
        path = self.choose(
            "导出策略模板" if saving else "导入策略模板",
            "JSON (*.json)",
            suggest=f"StockRadar-策略-{self.now():%Y%m%d-%H%M%S}.json" if saving else "",
            append=".json" if saving else "",
        )
        return service27.transfer(self.core, op, x, path)

    def analysis(self, op, x):
        label, stem, ext, kind = _REPORTS[op]
        path = self.choose(
            label,
            f"{kind} (*.{ext})",
            suggest=f"StockRadar-{stem}-{self.core.mode}-{self.now():%Y%m%d-%H%M%S}.{ext}",
            append="." + ext,
            cancel="已取消导出",
            changed="行情库已切换，请重新选择内容",
            collision="已有同名文件，请选择另一个文件名",
            scope_first=True,
        )
        if op == service24.EXPORT:
            return self.bridge.workshop.export(x, path)
        return self.bridge.desk20.export(op, x, path)

    def backtest(self, op, x):
        owner = self.core.db
        path = self.choose(
            "导出策略回测",
            "ZIP (*.zip)",
            suggest=f"StockRadar-{self.core.mode}-{self.now():%Y%m%d-%H%M%S}.zip",
            cancel="已取消",
            changed="行情库已切换，请重新选择报告",
        )
        lab16.export_zip(owner.connection, x["ids"], path)
        return dict(message="回测报告已导出，包含 CSV 明细和原始 JSON")

    def auction(self, op, x):
        if self.core.mode != "live":
            raise ValueError("请先切换到联网行情")
        if {"sweep", "quality", "rank15", "auction15"}.intersection(self.bridge.jobs):
            raise ValueError("请在扫描或计算结束后导入竞价")
        path = self.choose("导入集合竞价记录", "CSV (*.csv)", cancel="已取消")
        count = factors15.import_auctions(self.core.db.connection, path)
        self.core.revision15 += 1
        return dict(message=f"已写入 {count} 条竞价记录", imported=True)

    def daily(self, op, x):
        if {"sweep", "quality", "rank15", "history17", "refresh30", "joint30", "replay32"}.intersection(
            self.bridge.jobs
        ):
            raise ValueError("请先结束扫描或检查，再导入日线")
        path = self.choose("导入不复权日线", "CSV (*.csv)", cancel=self.bridge.snapshot)
        self.core.status = self.core.import_daily(path)
        return self.bridge.snapshot()

    def backup(self, op, x):
        if sql41.active():
            return native41.request(self.bridge, "portable41", {})
        path = self.choose(
            "导出本地备份",
            "SQLite (*.sqlite3)",
            suggest=f"stockradar-{self.core.mode}-{self.now():%Y%m%d}.sqlite3",
            cancel="已取消",
        )
        if Path(path).resolve().parent == self.core.home.resolve():
            raise ValueError("请选择应用数据目录以外的备份位置")
        maintenance.export_backup(self.core.home, self.core.mode, path)
        return dict(message="备份已保存")


ROUTES = routes66.build(
    (("exportQuant47", "exportCloud50"), Actions.simulation),
    (("exportResearch29",), Actions.research),
    (_PREVIEWS, Actions.ledger),
    (_REPORTS, Actions.analysis),
    (("importFormula26", "exportFormula26", "importStrategy54", "exportStrategy54"), Actions.strategy),
    (("export16",), Actions.backtest),
    (("importAuction15",), Actions.auction),
    (("import",), Actions.daily),
    (("backup",), Actions.backup),
)


def request(bridge, op, x, dialog, now):
    return ROUTES[op](Actions(bridge, dialog, now), op, x)
