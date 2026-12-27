"""联合回测的桌面接口。主线程校验参数和归档，后台只读取当前库的一致快照。"""

import json
import zlib
from copy import deepcopy
from datetime import date
from itertools import islice

from radar.backtest import daily as lab16
from radar.backtest import joint_engine as sim30
from radar.base import sessions as trading
from radar.base.job_policy import BLOCKING
from radar.base.timing import now
from radar.market import execution as execution16
from radar.market.bar_inputs import calendar
from radar.market.statements import STOCK
from radar.strategy import formulas as formula26
from radar.strategy import rules as rules21

JOB = "joint30"
JOBS = {JOB}
OPERATIONS = {JOB, "runJoint30", "checkRange31", "stopJoint30", "reportJoint30", "pageJoint30"}
_POOLS = dict(local="本地股票", watch="我的自选", positions="手动持仓", custom="指定代码")
_FILTERS = dict(matched="M", unmatched="U", missing="X", all="MUX")
_PAGE = 20
_DEFAULT = formula26.normalize(
    dict(
        name="日线收涨观察",
        buy=dict(logic="all", conditions=[dict(metric="change", days=1, op=">", value=0)]),
        sell=dict(logic="all", conditions=[dict(metric="change", days=1, op="<", value=0)]),
        takeProfit=10,
        stopLoss=5,
    )
)


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS joint30_runs (
        id INTEGER PRIMARY KEY, created TEXT NOT NULL, title TEXT NOT NULL,
        overview TEXT NOT NULL, days TEXT NOT NULL, states TEXT NOT NULL, payload BLOB NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS joint30_evidence (
        run INTEGER NOT NULL REFERENCES joint30_runs(id) ON DELETE CASCADE,
        code TEXT NOT NULL, seq INTEGER NOT NULL, payload BLOB NOT NULL,
        PRIMARY KEY(run,code,seq)
    ) WITHOUT ROWID""")


def _codes(core, members, blocked):
    # 代码、板块开关和黑名单确定研究范围。不可用当前 ST、退市等标签改写历史。
    return sorted(
        code
        for code in members - blocked
        if isinstance(code, str)
        and STOCK.fullmatch(code)
        and (core.config["growth"] or not code.startswith("30"))
        and (core.config["tech"] or not code.startswith("68"))
    )


def _bounds(core):
    first, last = rules21._bounds(core)
    return first, min(last, lab16._last_close().isoformat())


def options(core):
    db = core.db.connection
    pools, blocked = rules21._members(core)
    counts = {k: len(_codes(core, v, blocked)) for k, v in pools.items()}
    first, last = _bounds(core)
    start = ""
    if last:
        day = date.fromisoformat(last)
        for _ in range(119):
            day = trading.previous_session(day)
        start = max(first, day.isoformat())
    defaults = dict(
        start=start,
        end=last,
        pool="local" if counts["local"] <= 200 else "watch",
        codes=[],
        capital=100000,
        maxPositions=5,
        costs=execution16.validate_costs(),
        strategy=deepcopy(_DEFAULT),
        extra=[dict(metric="main", op=">", value=0), dict(metric="roe", op=">=", value=5)],
    )
    return dict(
        first=first,
        last=last,
        poolCounts=counts,
        defaults=defaults,
        templates=deepcopy(formula26.TEMPLATES),
        strategies=formula26.saved(db),
        metrics=formula26.METRICS,
        extraMetrics=list(sim30.METRICS.values()),
        runs=recent(db),
    )


def parameters(core, x, first, last):
    """Validate shared simulation settings before choosing the membership timeline."""
    if not isinstance(x, dict) or x.get("grid"):
        raise ValueError("请核对联合回测参数，本页只支持单次回测")
    strategy = formula26.normalize(x.get("strategy"))
    extra = sim30.normalize(x.get("extra"))
    capital, limit = x.get("capital", 100000), x.get("maxPositions", 5)
    if type(capital) not in (int, float) or not 1 <= capital <= 1e9 or round(capital, 2) != capital:
        raise ValueError("初始资金应为 1 元至 10 亿元，最多两位小数")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("同时持仓上限须为 1 至 50 的整数")
    costs = execution16.validate_costs(x.get("costs"))
    pool = x.get("pool", "local")
    if not isinstance(pool, str) or pool not in _POOLS:
        raise ValueError("请选择有效的股票池")
    if not last:
        raise ValueError("当前库暂无已确认的日线，请先采集或导入")
    start, end = lab16._day(x.get("start")), lab16._day(x.get("end"))
    if not first <= str(start) < str(end) <= last:
        raise ValueError(f"回测起止日须在 {first} 至 {last} 内，结束日晚于开始日")
    if not trading.is_session(start) or not trading.is_session(end):
        raise ValueError("请用交易日作为起止日期")
    _, days = calendar(str(start), str(end))
    return dict(
        version="sr-3.0",
        mode=core.mode,
        first=first,
        start=str(start),
        end=str(end),
        dayCount=len(days),
        pool=pool,
        poolName=_POOLS[pool],
        strategy=strategy,
        extra=extra,
        capital=capital,
        maxPositions=limit,
        costs=costs,
    )


def prepare(core, x):
    params = parameters(core, x, *_bounds(core))
    pool = params["pool"]
    pools, blocked = rules21._members(core)
    members = rules21._custom(x.get("codes")) if pool == "custom" else pools[pool]
    codes = _codes(core, members, blocked)
    if not 1 <= len(codes) <= 200:
        raise ValueError("请选择 1 至 200 只沪深股票，或核对黑名单和板块设置")
    return dict(params, codes=codes)


def _complete(result, days, states):
    try:
        p, run, coverage = result["params"], result["run"], result["coverage"]
        m = run["metrics"]
        return (
            len(days) == p["dayCount"]
            and days == [point["date"] for point in run["curve"]]
            and days[0] == run["start"] == p["start"]
            and days[-1] == run["end"] == p["end"]
            and run["curve"][-1]["equity"] == m["final"]
            and len(run["orders"]) == m["orders"] == m["filled"] + m["rejected"]
            and len(run["trades"]) == m["trades"]
            and m["filled"] == 2 * m["trades"] + len(run["positions"])
            and list(states) == p["codes"]
            and all(len(s) == len(days) and not set(s) - set("MUX") for s in states.values())
            and coverage["total"] == len(states) * len(days)
            and coverage["available"] + coverage["missing"] == coverage["total"]
            and coverage["missing"] == sum(s.count("X") for s in states.values())
            and coverage["matched"] == run["signals"] == sum(s.count("M") for s in states.values())
            and len(coverage["stocks"]) == len(states)
            and len(coverage["factors"]) == len(p["extra"])
        )
    except (IndexError, KeyError, TypeError, AttributeError):
        return False


def _blocks(days):
    return (len(days) + sim30.BLOCK_SIZE - 1) // sim30.BLOCK_SIZE


def save(db, params, result):
    try:
        evidence = result["evidence"]
        days = [point["date"] for point in result["run"]["curve"]]
        states = {code: state for code, (state, _) in evidence.items()}
        if (
            params != result["params"]
            or not _complete(result, days, states)
            or any(len(blocks) != _blocks(days) for _, blocks in evidence.values())
        ):
            raise ValueError
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        raise ValueError("联合回测尚未完成，未写入部分报告") from exc
    summary = {k: params[k] for k in ("start", "end", "poolName", "extra")}
    summary.update(
        stockCount=len(params["codes"]),
        signals=result["run"]["signals"],
        coveragePct=result["coverage"]["coveragePct"],
    )
    summary.update({k: result["run"]["metrics"][k] for k in ("filled", "trades", "totalReturn")})
    body = {key: value for key, value in result.items() if key != "evidence"}
    payload = zlib.compress(lab16._json(body).encode(), 3)
    with db:
        key = db.execute(
            """INSERT INTO joint30_runs(created,title,overview,days,states,payload)
               VALUES(?,?,?,?,?,?)""",
            (
                now().isoformat(" ", timespec="seconds"),
                params["strategy"]["name"],
                lab16._json(summary),
                lab16._json(days),
                lab16._json(states),
                payload,
            ),
        ).lastrowid
        db.executemany(
            "INSERT INTO joint30_evidence(run,code,seq,payload) VALUES(?,?,?,?)",
            (
                (key, code, i, data)
                for code, (_, blocks) in evidence.items()
                for i, data in enumerate(blocks)
            ),
        )
    return key


def recent(db):
    return [
        dict(json.loads(overview), id=key, created=created, title=title)
        for key, created, title, overview in db.execute(
            "SELECT id,created,title,overview FROM joint30_runs ORDER BY id DESC LIMIT 25"
        )
    ]


def _index(db, key):
    if type(key) is not int or not 0 < key < 2**63:
        raise ValueError("请选择有效的联合回测报告")
    row = db.execute("SELECT days,states FROM joint30_runs WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("当前行情库中没有这份联合回测报告")
    try:
        days, states = map(json.loads, row)
        if not isinstance(days, list) or not isinstance(states, dict) or not days or not states:
            raise ValueError
        if any(not isinstance(s, str) or len(s) != len(days) for s in states.values()):
            raise ValueError
        return days, states
    except (TypeError, ValueError) as exc:
        raise ValueError("联合回测证据索引损坏") from exc


def report(db, key):
    days, states = _index(db, key)
    row = db.execute("SELECT created,title,payload FROM joint30_runs WHERE id=?", (key,)).fetchone()
    count = db.execute("SELECT count(*) FROM joint30_evidence WHERE run=?", (key,)).fetchone()[0]
    try:
        result = json.loads(zlib.decompress(row[2]))
        if not _complete(result, days, states) or count != _blocks(days) * len(states):
            raise ValueError
        return dict(result, id=key, created=row[0], title=row[1])
    except (zlib.error, TypeError, ValueError) as exc:
        raise ValueError("联合回测报告或证据损坏，无法读取") from exc


def page(db, x):
    """按存档的日期索引取证，不重读当前交易日历、价格、最新财务缓存。"""
    key = x.get("id")
    days, states = _index(db, key)
    code, day = x.get("code", ""), x.get("day", "")
    mode, number = x.get("filter", "matched"), x.get("page", 1)
    if type(number) is not int or number < 1 or not isinstance(mode, str) or mode not in _FILTERS:
        raise ValueError("请检查信号分类和页码")
    if code != "" and (not isinstance(code, str) or not STOCK.fullmatch(code)):
        raise ValueError("请填写六位沪深股票代码")
    if day != "":
        lab16._day(day)
    if code:
        states = {code: states[code]} if code in states else {}
    mark = _FILTERS[mode]
    # 索引只存每个股票交易日的入选、未入选或缺项标记，翻页最多展开 20 个证据块。
    indices = [i for i in reversed(range(len(days))) if not day or days[i] == day]
    if day:
        total = sum(s[i] in mark for i in indices for s in states.values())
    else:
        total = sum(s.count(ch) for ch in mark for s in states.values())
    pages = max(1, (total + _PAGE - 1) // _PAGE)
    number = min(number, pages)
    matched = ((i, c) for i in indices for c, s in states.items() if s[i] in mark)
    rows, cache = [], {}
    try:
        for i, c in islice(matched, (number - 1) * _PAGE, number * _PAGE):
            seq, offset = divmod(i, sim30.BLOCK_SIZE)
            if (c, seq) not in cache:
                block = db.execute(
                    "SELECT payload FROM joint30_evidence WHERE run=? AND code=? AND seq=?",
                    (key, c, seq),
                ).fetchone()
                cache[c, seq] = json.loads(zlib.decompress(block[0]))
            row = cache[c, seq][offset]
            if row["day"] != days[i] or row["code"] != c:
                raise ValueError
            rows.append(row)
    except (zlib.error, ValueError, TypeError, KeyError, IndexError) as exc:
        raise ValueError("联合回测信号证据损坏，无法读取") from exc
    return dict(page=number, pages=pages, total=total, rows=rows)


class Desk:
    def __init__(self, bridge):
        self.b = bridge
        self.store = self.params = None
        self.progress = ""
        self.checking_range = False

    def request(self, op, x):
        if not isinstance(x, dict):
            raise ValueError("请检查联合回测参数")
        b = self.b
        if op == JOB:
            busy = JOB in b.jobs
            return dict(
                options(b.core),
                busy=busy,
                checkingRange31=busy and self.checking_range,
                progress=self.progress if busy else "",
            )
        if op == "stopJoint30":
            if JOB in b.jobs:
                b.jobs[JOB].set()
            return dict(jobs=list(b.jobs))
        if op == "reportJoint30":
            return report(b.core.db.connection, x.get("id"))
        if op == "pageJoint30":
            return page(b.core.db.connection, x)
        if op not in ("runJoint30", "checkRange31"):
            raise ValueError("未知联合回测操作")
        others = {"backtest16", "detail", "financeFetch28", "fetchFunds28"}
        if (BLOCKING | JOBS | others).intersection(b.jobs) or b.services.scanner_active():
            raise ValueError("行情更新或研究任务正在进行，请稍后再回测")
        params = prepare(b.core, x)
        path = b.core.home / f"{b.core.mode}.sqlite3"
        check_range = op == "checkRange31"
        self.checking_range = check_range
        self.params, self.store, self.progress = params, b.core.db, "正在读取已确认日线"
        return b.hub.run(
            JOB,
            lambda cancel, post: sim30.compute(
                path, params, cancel, lambda msg: post("progress", msg), check_range=check_range
            ),
        )

    def receive(self, name, event, data, token):
        b = self.b
        if name != JOB or token is None or b.jobs.get(name) is not token:
            return
        if event == "progress":
            if not token.is_set() and b.core.db is self.store:
                self.progress = str(data)
                b.send(jointProgress30=self.progress)
            return
        del b.jobs[name]
        params, store = self.params, self.store
        check_range, self.checking_range = self.checking_range, False
        self.params, self.store, self.progress = None, None, ""
        reply = dict(jobs=list(b.jobs), jointReady30=True)
        if check_range:
            reply["checkedRange31"] = True
        if token.is_set() or store is not b.core.db or params["mode"] != b.core.mode:
            reply["message"] = "可用区间检查已取消" if check_range else "联合回测已取消，本次未保存报告"
        elif event != "done":
            reply["jointError30"] = str(data)
            b.services.record_error(data)
        elif check_range:
            reply["range31"] = data
        else:
            try:
                reply["jointId30"] = save(store.connection, params, data)
            except Exception as exc:
                reply["jointError30"] = f"联合回测报告保存失败 · {exc}"
                b.services.record_error(exc)
        if "jointError30" in reply:
            reply["message"] = reply["jointError30"]
        b.send(**reply)
