"""历史池回测的桌面接口。归档每次计算的证据，翻页时无需重读最新行情。"""

import json
import zlib
from collections import defaultdict
from contextlib import closing
from datetime import date

from radar.backtest import daily as lab16
from radar.backtest import historical_universe_engine as sim32
from radar.backtest import joint as joint30
from radar.base import database as sql41
from radar.base import sessions as trading
from radar.base import timing
from radar.base.job_policy import BLOCKING
from radar.market import bar_versions as bars32
from radar.market import corporate_actions as rights33
from radar.market import security_status as facts41
from radar.market import universe_versions as pool32
from radar.market.bar_inputs import calendar
from radar.market.statements import STOCK

JOB = "replay32"
JOBS = {JOB}
OPERATIONS = {JOB, "runReplay32", "stopReplay32", "reportReplay32", "pageReplay32"}
POOLS = ("watch", "positions", "local")
_FILTERS = dict(all=0, matched=1, missing=2, signalChanged=4, memberChanged=8, revised=16, late=32)
_LIMIT = 20
_INVALID = "历史池报告或逐日证据不完整，请重新运行"


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS replay32_runs(
          id INTEGER PRIMARY KEY, created TEXT NOT NULL, title TEXT NOT NULL,
          overview TEXT NOT NULL, codes TEXT NOT NULL, payload BLOB NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS replay52_parts(
          run INTEGER NOT NULL REFERENCES replay32_runs(id) ON DELETE CASCADE,
          day TEXT NOT NULL, part INTEGER NOT NULL, payload BLOB NOT NULL,
          PRIMARY KEY(run,day,part)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS replay32_rows(
          run INTEGER NOT NULL REFERENCES replay32_runs(id) ON DELETE CASCADE,
          day TEXT NOT NULL, marks BLOB NOT NULL, payload BLOB NOT NULL,
          PRIMARY KEY(run,day)) WITHOUT ROWID""")


def _bounds(core):

    first, last = bars32.bounds(core)
    if not last:
        return "", ""
    return first, min(last, lab16._last_close().isoformat())


def options(core, x):

    pool = x.get("pool", "watch")
    if pool not in POOLS:
        raise ValueError("历史池回测仅支持自选、手动持仓和本地股票")
    ordinary = joint30.options(core)
    first, last = _bounds(core)
    pools = pool32.bounds(core)
    default = ordinary["defaults"]
    start = ""
    if last:
        d = date.fromisoformat(last)
        for _ in range(119):
            d = trading.previous_session(d)
        start = max(first, d.isoformat())
        oldest = pools[pool]["first"]
        if oldest and oldest < last:
            start = max(start, oldest)
    default.update(
        pool=pool,
        start=x.get("start") or start,
        end=x.get("end") or last,
        rights="off",
        facts="off",
        scale="normal",
    )
    return dict(
        demo=core.mode == "demo",
        first=first,
        last=last,
        pools=pools,
        defaults=default,
        metrics=ordinary["metrics"],
        extraMetrics=ordinary["extraMetrics"],
        runs=recent(core.db.connection),
    )


def prepare(core, x):
    if not isinstance(x, dict) or x.get("pool") not in POOLS:
        raise ValueError("请选择有每日成员记录的自选、手动持仓或本地股票池")
    params = joint30.parameters(core, x, *_bounds(core))

    if x.get("rights", "off") not in rights33.MODES:
        raise ValueError("请选择公司行动口径")
    params["rights"] = x.get("rights", "off")
    status, scale = x.get("facts", "off"), x.get("scale", "normal")
    if (
        not isinstance(status, str)
        or status not in facts41.MODES
        or scale not in ("normal", "wide", "batch")
    ):
        raise ValueError("请选择证券沿革口径和计算规模")
    params.update(facts=status, scale=scale)
    # Never accept a current security list or board switches supplied by a saved form.
    params.update(
        version="sr-5.2" if scale == "batch" else "sr-4.1",
        growth=bool(core.config["growth"]),
        tech=bool(core.config["tech"]),
    )
    return params


def _pack(value):
    return zlib.compress(lab16._json(value).encode(), 3)


def _unpack(blob):
    stream = zlib.decompressobj()
    raw = stream.decompress(blob, 32 * 1024 * 1024)
    if not stream.eof or stream.unused_data:
        raise ValueError(_INVALID)
    return json.loads(raw)


def _flag(row):
    marks = 0
    for key, bit in _FILTERS.items():
        if bit and row[key]:
            marks |= bit
    if row["member"] is None:
        marks |= _FILTERS["missing"]
    return marks


_SIZE = 64
_PARTS = b"SR52"


class Chunks:
    """Index complete stock-days while compressing evidence in code order on the worker."""

    def __init__(self):
        self.marks = defaultdict(bytearray)
        self.buffer = defaultdict(list)
        self.parts = defaultdict(list)
        self.codes = []
        self.size = 0

    def __len__(self):
        return self.size

    def flush(self, day):
        records = self.buffer[day]
        if records:
            self.parts[day].append(_pack(records))
            records.clear()

    def append(self, row):
        day, code = row["day"], row["code"]
        at = len(self.marks[day])
        if at == len(self.codes):
            if not STOCK.fullmatch(code) or (at and self.codes[-1] >= code):
                raise ValueError(_INVALID)
            self.codes.append(code)
        if self.codes[at] != code:
            raise ValueError(_INVALID)
        self.marks[day].append(_flag(row))
        self.buffer[day].append(row)
        self.size += 1
        if len(self.buffer[day]) == _SIZE:
            self.flush(day)

    def finish(self, dates):
        for day in dates:
            self.flush(day)
            if len(self.marks[day]) != len(self.codes):
                raise ValueError(_INVALID)
        return [(d, bytes(self.marks[d]), self.parts[d]) for d in dates]


def archive(params, result, cancel=None):
    """Worker-side compression. One byte per stock-day indexes all report filters."""
    try:
        summary, run = result["summary"], result["run"]
        _, dates = calendar(params["start"], params["end"])
        if (
            params != result["params"]
            or len(dates) != params["dayCount"]
            or sorted(d["day"] for d in result["days"]) != dates
            or [p["date"] for p in run["curve"]] != dates
            or summary["dayCount"] != len(dates)
            or summary["total"] != len(result["rows"])
            or summary["matched"] != run["signals"]
        ):
            raise ValueError
        if isinstance(result["rows"], Chunks):
            collector = result["rows"]
            codes = collector.codes
            if len(codes) != summary["stockCount"]:
                raise ValueError(_INVALID)
            blocks = collector.finish(dates)
        else:
            groups = {d: [] for d in dates}
            for row in result["rows"]:
                groups[row["day"]].append(row)
            codes = sorted(r["code"] for r in groups[dates[0]])
            if (
                len(set(codes)) != len(codes)
                or len(codes) != summary["stockCount"]
                or any(not STOCK.fullmatch(c) for c in codes)
            ):
                raise ValueError
            blocks = []
            for day, rows in groups.items():
                if cancel is not None and cancel.is_set():
                    raise InterruptedError("历史池回测已取消")
                rows.sort(key=lambda r: r["code"])
                if [r["code"] for r in rows] != codes:
                    raise ValueError
                marks = bytes(_flag(r) for r in rows)
                blocks.append((day, marks, _pack(rows)))
        overview = {k: params[k] for k in ("start", "end", "poolName")}
        overview.update(
            {
                k: summary[k]
                for k in (
                    "stockCount",
                    "dayCount",
                    "coveragePct",
                    "signalChanged",
                    "memberChanged",
                    "revised",
                    "missingDays",
                )
            }
        )
        overview.update(
            rights=params.get("rights", "off"),
            signals=run["signals"],
            filled=run["metrics"]["filled"],
            totalReturn=run["metrics"]["totalReturn"],
        )
        payload = _pack({k: result[k] for k in ("params", "run", "days", "summary")})
        return lab16._json(overview), lab16._json(codes), payload, blocks
    except (TypeError, ValueError, KeyError, AttributeError, IndexError) as exc:
        raise ValueError(_INVALID) from exc


def save(db, params, packed, cancel=None):
    overview, codes, payload, blocks = packed
    if len(blocks) != params["dayCount"]:
        raise ValueError(_INVALID)
    with db:
        key = db.execute(
            "INSERT INTO replay32_runs(created,title,overview,codes,payload) VALUES(?,?,?,?,?)",
            (
                timing.now().isoformat(" ", timespec="seconds"),
                params["strategy"]["name"],
                overview,
                codes,
                payload,
            ),
        ).lastrowid
        db.executemany(
            "INSERT INTO replay32_rows(run,day,marks,payload) VALUES(?,?,?,?)",
            (
                (key, d, marks, _PARTS if isinstance(block, list) else block)
                for d, marks, block in blocks
            ),
        )
        for day, _, block in blocks:
            if isinstance(block, list):
                if cancel is not None and cancel.is_set():
                    raise InterruptedError("已停止保存分批报告")
                db.executemany(
                    "INSERT INTO replay52_parts VALUES(?,?,?,?)",
                    ((key, day, i, part) for i, part in enumerate(block)),
                )
        if cancel is not None and cancel.is_set():
            raise InterruptedError("已停止保存分批报告")
    return key


def recent(db):
    items = []
    for key, created, title, info in db.execute(
        "SELECT id, created, title, overview FROM replay32_runs ORDER BY id DESC LIMIT 30"
    ):
        try:
            obj = json.loads(info)
            obj.update(id=key, created=created, title=title)
        except (ValueError, TypeError, AttributeError):
            # A damaged overview must not prevent starting a new simulation.
            continue
        items.append(obj)
    return items


def _id(key):
    if type(key) is not int or not 0 < key < 2**53:
        raise ValueError("请选择已保存的历史池报告")
    return key


def report(db, key):
    row = db.execute(
        "SELECT created,title,payload FROM replay32_runs WHERE id=?", (_id(key),)
    ).fetchone()
    if not row:
        raise ValueError("当前行情库没有这份历史池报告")
    try:
        data = _unpack(row[2])
        if data["summary"]["dayCount"] != len(data["days"]):
            raise ValueError
        return dict(data, id=key, created=row[0], title=row[1])
    except (ValueError, zlib.error, TypeError, KeyError) as exc:
        raise ValueError(_INVALID) from exc


def page(db, x):
    key = _id(x.get("id"))
    number, kind = x.get("page", 1), x.get("filter", "all")
    if type(number) is not int or number < 1 or not isinstance(kind, str) or kind not in _FILTERS:
        raise ValueError("请检查筛选条件和页码")
    code, day = x.get("code", ""), x.get("day", "")
    if code != "" and (not isinstance(code, str) or not STOCK.fullmatch(code)):
        raise ValueError("请填写六位沪深 A 股代码")
    if day != "":
        lab16._day(day)
    rec = db.execute("SELECT codes,overview FROM replay32_runs WHERE id=?", (key,)).fetchone()
    if not rec:
        raise ValueError("当前行情库没有这份历史池报告")
    try:
        codes = json.loads(rec[0])
        mask = _FILTERS[kind]
        selected = []
        position = codes.index(code) if code in codes else -1
        flags = bytes(1 if not mask or i & mask else 0 for i in range(256))
        index = db.execute(
            "SELECT day,marks FROM replay32_rows WHERE run=? ORDER BY day DESC", (key,)
        ).fetchall()
        info = json.loads(rec[1])
        if (
            not index
            or index[0][0] != info["end"]
            or index[-1][0] != info["start"]
            or len(index) != info["dayCount"]
            or len(codes) != info["stockCount"]
        ):
            raise ValueError
        for stamp, marks in index:
            if day and stamp != day:
                continue
            if len(marks) != len(codes):
                raise ValueError
            good = marks.translate(flags)
            count = int(position >= 0 and good[position]) if code else good.count(1)
            if count:
                selected.append((stamp, marks, good, count))
        total = sum(r[3] for r in selected)
        pages = max(1, (total + _LIMIT - 1) // _LIMIT)
        number = min(number, pages)
        skip = (number - 1) * _LIMIT
        rows, wanted = [], []
        for stamp, marks, good, count in selected:
            if skip >= count:
                skip -= count
                continue
            for i in [position] if code else range(len(marks)):
                if not good[i]:
                    continue
                if skip:
                    skip -= 1
                    continue
                wanted.append((stamp, i, marks[i]))
                if len(wanted) == _LIMIT:
                    break
            if len(wanted) == _LIMIT:
                break
        last = part = None
        for stamp, i, mark in wanted:
            if stamp != last:
                blob = db.execute(
                    "SELECT payload FROM replay32_rows WHERE run=? AND day=?", (key, stamp)
                ).fetchone()
                block = None if blob[0] == _PARTS else _unpack(blob[0])
                last, part = stamp, None
            if block is None:
                if part != i // _SIZE:
                    part = i // _SIZE
                    page_blob = db.execute(
                        "SELECT payload FROM replay52_parts WHERE run=? AND day=? AND part=?",
                        (key, stamp, part),
                    ).fetchone()
                    chunk = _unpack(page_blob[0])
                row = chunk[i % _SIZE]
            else:
                row = block[i]
            if row["day"] != stamp or row["code"] != codes[i] or _flag(row) != mark:
                raise ValueError
            rows.append(row)
        return dict(rows=rows, total=total, page=number, pages=pages, limit=_LIMIT, codes=codes)
    except (ValueError, zlib.error, TypeError, KeyError, IndexError) as exc:
        raise ValueError(_INVALID) from exc


def _worker(path, params, token, post):

    chunks = Chunks() if params.get("scale") == "batch" else None
    result = sim32.compute(path, params, token, lambda text: post("progress", text), collector=chunks)
    if token.is_set():
        raise InterruptedError("历史池回测已取消")
    post("progress", "正在整理逐日信号和版本依据")
    packed = archive(params, result, token)
    if chunks is None:
        return packed
    if token.is_set():
        raise InterruptedError("历史池回测已取消")
    post("progress", "正在分批写入可查证据")
    # An independent connection prevents long UI stalls with large compressed ledgers.
    with closing(sql41.connect(path, timeout=8, require_current=True)) as db:
        return save(db, params, packed, token)


class Desk:
    def __init__(self, bridge):
        self.b = bridge
        self.store = self.params = None
        self.progress = ""

    def request(self, op, x):
        if not isinstance(x, dict):
            raise ValueError("请核对历史池回测参数")
        b = self.b
        if op == JOB:
            return dict(options(b.core, x), busy=JOB in b.jobs, progress=self.progress)
        if op == "reportReplay32":
            return report(b.core.db.connection, x.get("id"))
        if op == "pageReplay32":
            return page(b.core.db.connection, x)
        if op == "stopReplay32":
            if JOB in b.jobs:
                b.jobs[JOB].set()
            return dict(jobs=list(b.jobs))
        if op != "runReplay32":
            raise ValueError("未知历史回测操作")
        others = {"backtest16", "detail", "financeFetch28", "fetchFunds28", "tick", "syncAdjust17"}
        if (BLOCKING | others).intersection(b.jobs) or b.services.scanner_active():
            raise ValueError("请等待行情更新或研究任务结束后再回测")
        params = prepare(b.core, x)
        path = b.core.home / f"{b.core.mode}.sqlite3"
        self.params, self.store, self.progress = params, b.core.db, "正在核对历史成员和日线档案"
        try:
            return b.hub.run(JOB, lambda token, post: _worker(path, params, token, post))
        except Exception:
            if token := b.jobs.pop(JOB, None):
                token.set()
            self.params = self.store = None
            self.progress = ""
            raise

    def receive(self, name, event, data, token):
        b = self.b
        if name != JOB or token is None or b.jobs.get(JOB) is not token:
            return
        if event == "progress":
            if not token.is_set() and b.core.db is self.store:
                self.progress = str(data)
                b.send(replayProgress32=self.progress)
            return
        del b.jobs[JOB]
        params, store = self.params, self.store
        self.params = self.store = None
        self.progress = ""
        reply = dict(jobs=list(b.jobs), replayReady32=True)
        if token.is_set() or b.core.db is not store or params["mode"] != b.core.mode:
            reply["message"] = "历史池回测已取消，本次未保存报告"
        elif event != "done":
            reply["replayError32"] = str(data)
        else:
            try:
                reply["replayId32"] = data if type(data) is int else save(store.connection, params, data)
            except Exception as exc:
                reply["replayError32"] = f"保存历史池回测失败 · {exc}"
        if "replayError32" in reply:
            reply["message"] = reply["replayError32"]
            b.services.record_error(reply["message"])
        b.send(**reply)
