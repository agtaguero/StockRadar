"""自定义回测和网格检验的参数校验、快照存档与 Qt 后台任务。"""

import json
import zlib
from copy import deepcopy
from datetime import date

from radar.backtest import daily as lab16
from radar.backtest import strategy_engine as sim26
from radar.base import sessions as trading
from radar.base.job_policy import BLOCKING
from radar.base.timing import now
from radar.market import execution as execution16
from radar.market.bar_inputs import calendar
from radar.strategy import formulas as formula26
from radar.strategy import rules as rules21

JOB = "tester26"
JOBS = {JOB}
OPERATIONS = {JOB, "runTester26", "stopTester26", "reportTester26"}
_POOLS = dict(local="本地股票", watch="我的自选", positions="手动持仓", custom="指定代码")


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tester26_runs (
        id INTEGER PRIMARY KEY, created TEXT NOT NULL, title TEXT NOT NULL,
        overview TEXT NOT NULL, payload BLOB NOT NULL
    )""")


def options(core):
    menu = rules21.request(core, "rules21", {})
    last = min(menu["last"], lab16._last_close().isoformat())
    start = ""
    if last:
        day = date.fromisoformat(last)
        for _ in range(119):
            day = trading.previous_session(day)
        start = max(menu["first"], day.isoformat())
    defaults = dict(
        start=start,
        end=last,
        strategy=deepcopy(formula26.TEMPLATES[0]),
        pool="local" if menu["poolCounts"]["local"] <= 200 else "watch",
        codes=[],
        capital=100000,
        maxPositions=5,
        costs=execution16.validate_costs(),
        grid=[],
        trainPct=70,
        objective="risk",
    )
    db = core.db.connection
    return dict(
        defaults=defaults,
        first=menu["first"],
        last=last,
        poolCounts=menu["poolCounts"],
        templates=formula26.TEMPLATES,
        strategies=formula26.saved(db),
        metrics=formula26.METRICS,
        runs=recent(db),
    )


def prepare(core, x):
    if not isinstance(x, dict):
        raise ValueError("请检查回测参数")
    strategy = formula26.normalize(x.get("strategy"))
    grid = x.get("grid", [])
    count = sim26.validate_grid(strategy, grid)
    train, objective = x.get("trainPct", 70), x.get("objective", "risk")
    if type(train) is not int or not 50 <= train <= 90 or objective not in ("risk", "return"):
        raise ValueError("请选择训练目标和 50% 至 90% 的整数训练比例")
    capital, limit = x.get("capital", 100000), x.get("maxPositions", 5)
    if type(capital) not in (int, float) or not 1 <= capital <= 1e9 or round(capital, 2) != capital:
        raise ValueError("初始资金应为 1 元至 10 亿元，最多两位小数")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("同时持仓上限须为 1 至 50 的整数")
    costs = execution16.validate_costs(x.get("costs"))
    pool = x.get("pool", "local")
    codes = rules21.universe(core, pool, x.get("codes"))
    if not 1 <= len(codes) <= 200:
        raise ValueError("请选择 1 至 200 只可用股票，或核对黑名单和板块设置")
    first, last = rules21._bounds(core)
    last = min(last, lab16._last_close().isoformat())
    if not last:
        raise ValueError("没有已确认的收盘日线，请前往数据中心导入或更新")
    start, end = lab16._day(x.get("start")), lab16._day(x.get("end"))
    if not first <= str(start) < str(end) <= last:
        raise ValueError(f"回测起止日须在 {first} 至 {last} 内，结束日晚于开始日")
    if not trading.is_session(start) or not trading.is_session(end):
        raise ValueError("请选择交易日作为回测起止日期")
    _, days = calendar(str(start), str(end))
    split = len(days) * train // 100 if grid else 0
    if grid and min(split, len(days) - split) < 2:
        raise ValueError("训练与验证各至少需要两个交易日，请扩大区间或调整比例")
    if len(days) * len(codes) * count > 2_000_000:
        raise ValueError("交易日数 × 股票数 × 组合数不能超过 200 万，请缩小范围")
    return dict(
        version="sr-2.6",
        mode=core.mode,
        first=first,
        start=str(start),
        end=str(end),
        strategy=strategy,
        grid=deepcopy(grid),
        count=count,
        trainPct=train,
        trainDays=split,
        dayCount=len(days),
        objective=objective,
        pool=pool,
        poolName=_POOLS[pool],
        codes=codes,
        capital=capital,
        maxPositions=limit,
        costs=costs,
    )


def _complete(result):
    def complete_run(run, n):
        m = run["metrics"]
        curve = run["curve"]
        return (
            len(curve) == n
            and curve[0]["date"] == run["start"]
            and curve[-1]["date"] == run["end"]
            and len(run["orders"]) == m["orders"] == m["filled"] + m["rejected"]
            and len(run["trades"]) == m["trades"]
            and m["filled"] == 2 * m["trades"] + len(run["positions"])
            and curve[-1]["equity"] == m["final"]
        )

    try:
        p, run = result["params"], result["run"]
        if (
            not complete_run(run, p["dayCount"] - p["trainDays"])
            or run["end"] != p["end"]
            or not result["metrics"]
            or not result["info"]["warnings"]
        ):
            return False
        if not p["grid"]:
            return run["start"] == p["start"] and result["selected"] == p["strategy"]
        training = result["training"]
        return (
            complete_run(training, p["trainDays"])
            and training["start"] == p["start"]
            and training["end"] < run["start"]
            and len(result["rows"]) == p["count"]
            and len(result["sensitivity"]) == len(p["grid"])
            and result["rows"][0]["totalReturn"] == training["metrics"]["totalReturn"]
            and result["selected"]
            == sim26.variant(p["strategy"], p["grid"], result["rows"][0]["values"])
        )
    except (KeyError, TypeError, IndexError, ValueError):
        return False


def save(db, params, result):
    if not _complete(result) or params != result["params"]:
        raise ValueError("回测尚未完成，未写入部分报告")
    overview = {key: params[key] for key in ("start", "end", "poolName", "count")}
    overview.update(totalReturn=result["run"]["metrics"]["totalReturn"])
    payload = zlib.compress(lab16._json(result).encode(), 3)
    with db:
        return db.execute(
            "INSERT INTO tester26_runs(created,title,overview,payload) VALUES(?,?,?,?)",
            (
                now().isoformat(" ", timespec="seconds"),
                params["strategy"]["name"],
                lab16._json(overview),
                payload,
            ),
        ).lastrowid


def recent(db):
    return [
        dict(json.loads(overview), id=key, created=created, title=title)
        for key, created, title, overview in db.execute(
            "SELECT id,created,title,overview FROM tester26_runs ORDER BY id DESC LIMIT 25"
        )
    ]


def report(db, key):
    if type(key) is not int or not 0 < key < 2**63:
        raise ValueError("请选择有效的回测报告")
    row = db.execute("SELECT created,title,payload FROM tester26_runs WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("当前行情库中没有这份回测报告")
    try:
        result = json.loads(zlib.decompress(row[2]))
        if not _complete(result):
            raise ValueError()
        return dict(result, id=key, created=row[0], title=row[1])
    except (zlib.error, ValueError, TypeError) as exc:
        raise ValueError("回测报告损坏，无法读取") from exc


class Desk:
    def __init__(self, bridge):
        self.b = bridge
        self.params = None
        self.progress = ""

    def request(self, op, x):
        if not isinstance(x, dict):
            raise ValueError("请检查回测参数")
        b = self.b
        if op == JOB:
            return dict(
                options(b.core), busy=JOB in b.jobs, progress=self.progress if JOB in b.jobs else ""
            )
        if op == "stopTester26":
            if JOB in b.jobs:
                b.jobs[JOB].set()
            return dict(jobs=list(b.jobs))
        if op == "reportTester26":
            return report(b.core.db.connection, x.get("id"))
        if op != "runTester26":
            raise ValueError("未知回测操作")
        if (BLOCKING | JOBS | {"backtest16", "detail"}).intersection(
            b.jobs
        ) or b.services.scanner_active():
            raise ValueError("行情更新或研究任务正在进行，请稍后再回测")
        params = prepare(b.core, x)
        path = b.core.home / f"{b.core.mode}.sqlite3"
        self.params, self.progress = params, "正在读取已确认日线"
        return b.hub.run(
            JOB,
            lambda cancel, post: sim26.compute(path, params, cancel, lambda msg: post("progress", msg)),
        )

    def receive(self, name, event, data, token):
        b = self.b
        if name != JOB or token is None or b.jobs.get(name) is not token:
            return
        if event == "progress":
            if not token.is_set():
                self.progress = str(data)
                b.send(testerProgress26=self.progress)
            return
        del b.jobs[name]
        params, self.params, self.progress = self.params, None, ""
        reply = dict(jobs=list(b.jobs), testerReady26=True)
        if token.is_set() or params["mode"] != b.core.mode:
            reply["message"] = "回测已取消，本次未保存报告"
        elif event != "done":
            reply["testerError26"] = str(data)
            b.services.record_error(data)
        else:
            try:
                reply["testerId26"] = save(b.core.db.connection, params, data)
            except Exception as exc:
                reply["testerError26"] = f"回测报告保存失败 · {exc}"
                b.services.record_error(exc)
        if "testerError26" in reply:
            reply["message"] = reply["testerError26"]
        b.send(**reply)
