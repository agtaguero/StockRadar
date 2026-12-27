"""日线版本账。采集时间由本机记录，历史重放只使用独立保存的版本。"""

import json
from contextlib import contextmanager
from datetime import datetime

from radar.base import timing
from radar.base.symbols import INDICES, STOCK
from radar.market import demo
from radar.market.bar_inputs import signal_bar

OPERATIONS = {"bars32"}
_PAGE = 20
_KINDS = {
    "baseline": "升级基线",
    "first": "首版",
    "revision": "修订",
    "withdrawn": "撤销确认",
    "deleted": "删除",
    "restored": "恢复确认",
}
_SCHEMA = """CREATE TABLE bars32(
    code TEXT NOT NULL, day TEXT NOT NULL, version INTEGER NOT NULL, seen TEXT NOT NULL,
    source TEXT NOT NULL, kind TEXT NOT NULL, close REAL, data TEXT,
    PRIMARY KEY(code,day,version)) WITHOUT ROWID"""

# TEMP 触发器也覆盖 Store.connection 的直接 SQL，且不会进入备份或影响外部连接。
# 对照上一个版本还可覆盖 INSERT OR REPLACE 隐式删除不触发 DELETE 的情形。
# SQLite 单个 max 聚合的同行列取自唯一最大版号。空集也返回一行，首版无需另一次探测。
_SAVE = """
    INSERT INTO bars32
    SELECT NEW.code,NEW.date,coalesce(v.version,0)+1,bars32_seen(),bars32_source(NEW.data),
           CASE WHEN v.version IS NULL THEN 'first'
                WHEN v.data IS NULL THEN 'restored' ELSE 'revision' END,
           NEW.close,NEW.data
    FROM (
        SELECT max(version) AS version,close,data FROM bars32 WHERE code=NEW.code AND day=NEW.date
    ) v
    WHERE v.close IS NOT NEW.close OR NOT bars32_same(v.data,NEW.data);
"""


def _remove(key, kind):
    return f"""
        INSERT INTO bars32
        SELECT {key}.code,{key}.date,version+1,bars32_seen(),'本地变更','{kind}',NULL,NULL
        FROM (SELECT version,data FROM bars32 WHERE code={key}.code AND day={key}.date
              ORDER BY version DESC LIMIT 1)
        WHERE data IS NOT NULL;
    """


_MOVED = "OLD.code IS NOT NEW.code OR OLD.date IS NOT NEW.date"
_CHANGED = f"{_MOVED} OR OLD.finalized=0 OR OLD.close<>NEW.close OR OLD.data<>NEW.data"
_TRIGGERS = (
    ("initial", "INSERT", "NEW.finalized=1", _SAVE),
    ("replace_live", "INSERT", "NEW.finalized=0", _remove("NEW", "withdrawn")),
    ("change", "UPDATE", f"NEW.finalized=1 AND ({_CHANGED})", _SAVE),
    ("revoke", "UPDATE", "NEW.finalized=0", _remove("NEW", "withdrawn")),
    ("move", "UPDATE", f"OLD.finalized=1 AND ({_MOVED})", _remove("OLD", "deleted")),
    ("erase", "DELETE", "OLD.finalized=1", _remove("OLD", "deleted")),
)


def _stamp():
    now = timing.now()
    if now.tzinfo:
        now = now.astimezone(timing.CST).replace(tzinfo=None)
    return now.isoformat(" ", timespec="microseconds")


def _body(raw):
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except (ValueError, TypeError, RecursionError):
        pass
    return None


def _same(old, new):
    if old == new:
        return True
    a, b = _body(old), _body(new)
    if a is None or b is None:
        return False
    for item in (a, b):
        if item.get("finalized") is True:
            item.pop("finalized")
        # 仅更换供应商时保留该行情版本最先记下的出处，不重复报作修订。
        for key in ("source", "seen", "observed", "available", "version", "stamp"):
            item.pop(key, None)
    # A boolean must not stand in for a numeric field (True == 1 in Python).
    return a == b and all(isinstance(a[k], bool) == isinstance(b[k], bool) for k in a)


class _Writer:
    """接收本批的实际来源，不向原行情 JSON 添加版本字段。"""

    source = None

    def origin(self, raw):
        source = None
        if isinstance(raw, str) and '"source"' in raw:
            source = (_body(raw) or {}).get("source")
        for value in (source, self.source):
            if isinstance(value, str) and value.strip() and value.strip().isprintable():
                return value.strip()
        return "来源未注明"

    @contextmanager
    def batch(self, db, source):
        db.execute("SAVEPOINT bars32_batch")
        previous, self.source = self.source, source
        try:
            yield
            db.execute("RELEASE bars32_batch")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK TO bars32_batch")
                db.execute("RELEASE bars32_batch")
            raise
        finally:
            self.source = previous


def setup(db, *, check_clock=True, initialize=True):
    """桌面在升级事务内建账。独立积累进程只安装本连接的函数和临时触发器。"""
    writer = _Writer()
    db.create_function("bars32_seen", 0, _stamp)
    db.create_function("bars32_same", 2, _same)
    db.create_function("bars32_source", 1, writer.origin)
    if initialize:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bars32'").fetchone():
            db.execute(_SCHEMA)
            if db.execute("SELECT 1 FROM bars LIMIT 1").fetchone():
                db.execute(
                    """INSERT INTO bars32 SELECT code,date,1,?,bars32_source(data),'baseline',close,data
                       FROM bars WHERE finalized=1 AND code IS NOT NULL AND date IS NOT NULL""",
                    (_stamp(),),
                )
        db.execute("CREATE INDEX IF NOT EXISTS bars32_days ON bars32(day) WHERE data IS NOT NULL")
    # 演示模式可以反复演练固定日期，其历史回放只使用 _synthetic。
    if check_clock:
        db.execute("""CREATE TEMP TRIGGER IF NOT EXISTS bars32_clock BEFORE INSERT ON main.bars32
            WHEN NEW.version>1 AND NEW.seen < (SELECT seen FROM bars32
            WHERE code=NEW.code AND day=NEW.day AND version=NEW.version-1)
            BEGIN SELECT RAISE(ABORT,'系统时间早于日线上一版采集时间，请检查时钟'); END""")
    for name, event, condition, sql in _TRIGGERS:
        db.execute(f"""CREATE TEMP TRIGGER IF NOT EXISTS bars32_{name} AFTER {event} ON main.bars
            WHEN {condition} BEGIN {sql} END""")
    return writer


# 合成样本从固定行情派生。两次首版均收跌，次日更正后收涨，原行情完全不动。
_EXAMPLES = {
    ("600519", "2025-11-25"): (1401.0, "2025-11-26"),
    ("600519", "2025-12-10"): (1449.0, "2025-12-11"),
}


def _synthetic(code, start, end):
    for bar in demo.history(code):
        day = bar["date"]
        if not start <= day <= end:
            continue
        seen = day + " 15:00:00.000000"
        example = _EXAMPLES.get((code, day))
        if example:
            close, revised = example
            yield day, 1, seen, "合成演示", "first", close, json.dumps(dict(bar, close=close))
            seen = revised + " 16:10:00.000000"
        yield (
            day,
            2 if example else 1,
            seen,
            "合成演示",
            "revision" if example else "first",
            bar["close"],
            json.dumps(bar),
        )


def _time(stamp):
    try:
        value = datetime.fromisoformat(stamp)
        if value.tzinfo is None and value.isoformat(" ", timespec="microseconds") == stamp:
            return stamp
    except (TypeError, ValueError):
        pass
    raise ValueError("日线版本的采集时间无法核验，无法重放")


def versions(db, mode, code, end, *, start=""):
    """每股一次范围扫描，包含预热期和失效标记。不可用的版本必须遮住旧版。"""
    if mode == "demo":
        rows = _synthetic(code, start, end)
    elif mode == "live":
        rows = db.execute(
            """SELECT day,version,seen,source,kind,close,data FROM bars32
               WHERE code=? AND day BETWEEN ? AND ? ORDER BY day,version""",
            (code, start, end),
        )
    else:
        raise ValueError("行情模式错误")
    result = {}
    for day, version, seen, source, kind, close, raw in rows:
        items = result.setdefault(day, [])
        seen = _time(seen)
        if version != len(items) + 1 or kind not in _KINDS or (items and seen < items[-1]["seen"]):
            raise ValueError("日线版本顺序异常，请检查历史资料")
        available = max(seen, day + " 15:00:00.000000")
        if kind in ("withdrawn", "deleted"):
            bar, reason = None, _KINDS[kind]
        else:
            bar = signal_bar(code, day, close, raw)
            reason = "" if bar else "日线无效或无法确认"
        items.append(
            dict(
                code=code,
                day=day,
                version=version,
                seen=seen,
                available=available,
                source=source,
                kind=kind,
                label=_KINDS[kind],
                bar=bar,
                reason=reason,
            )
        )
    return result


def as_of(history, cutoff):
    """指定北京时间（日期表示当天结束）取当时每个交易日的最后可见版本。"""
    if cutoff is None:
        return {day: items[-1] for day, items in history.items()}
    if isinstance(cutoff, str):
        if len(cutoff) == 10:
            cutoff += " 23:59:59.999999"
        try:
            cutoff = datetime.fromisoformat(cutoff)
        except ValueError:
            pass
    if not isinstance(cutoff, datetime) or cutoff.tzinfo is not None:
        raise ValueError("请填写有效的北京时间")
    stamp = cutoff.isoformat(" ", timespec="microseconds")
    result = {}
    for day, items in history.items():
        for item in reversed(items):
            if item["available"] <= stamp:
                result[day] = item
                break
    return result


def bounds(core):
    """交易日窗口包含后来删除或撤销的记录，不能以当前 bars 反推。"""
    if core.mode == "demo":
        days = demo.history("600519")
        return days[0]["date"], days[-1]["date"]

    def edge(db, order):
        rows = db.execute(
            f"SELECT code,day,close,data FROM bars32 WHERE data IS NOT NULL ORDER BY day {order}"
        )
        for code, day, close, raw in rows:
            if STOCK.fullmatch(code) and signal_bar(code, day, close, raw):
                return day
        return ""

    return core.db.read(edge, "ASC"), core.db.read(edge, "DESC")


def request(core, op, x):
    if op != "bars32" or not isinstance(x, dict):
        raise ValueError("请检查日线版本查询参数")
    return core.db.read(_page, core, x)


def _page(db, core, x):
    mode = core.mode
    code, day = x.get("code", ""), x.get("day", x.get("date", ""))
    page, version, revised = x.get("page", 1), x.get("version"), x.get("revisedOnly", False)
    if type(page) is not int or page < 1 or type(revised) is not bool:
        raise ValueError("请检查日线版本页码和筛选条件")
    if day != "":
        timing.market_date(day)
    if version is not None and (not day or type(version) is not int or version < 1):
        raise ValueError("请指定交易日期和有效版号")
    if code == "":
        if mode == "demo":
            code = "600519"
        else:
            row = db.execute("SELECT code FROM bars32 ORDER BY code LIMIT 1").fetchone()
            code = row[0] if row else ""
    if not isinstance(code, str) or (code and code not in INDICES and not STOCK.fullmatch(code)):
        raise ValueError("请填写六位沪深股票代码或指数代码")
    if mode == "demo":
        history = versions(db, mode, code, "9999-12-31")
        counts = {d: len(items) for d, items in history.items()}
    else:
        counts = dict(
            db.execute("SELECT day,count(*) FROM bars32 WHERE code=? GROUP BY day ORDER BY day", (code,))
        )
    selected = [d for d in reversed(counts) if (not day or d == day) and (not revised or counts[d] > 1)]
    total = sum(counts[d] for d in selected)
    if version is not None:
        if version > total:
            raise ValueError("该交易日没有对应版本")
        page = (total - version) // _PAGE + 1
    pages = max(1, (total + _PAGE - 1) // _PAGE)
    page = min(page, pages)
    offset, rows = (page - 1) * _PAGE, []
    for d in selected:
        if offset >= counts[d]:
            offset -= counts[d]
            continue
        if mode == "live":
            history = versions(db, mode, code, d, start=d)
        items = history[d]
        for i in range(len(items) - 1 - offset, -1, -1):
            previous = items[i - 1] if i else {}
            prior = previous.get("bar")
            rows.append(
                dict(
                    items[i],
                    previousBar=prior,
                    previousClose=prior and prior["close"],
                    previousSeen=previous.get("seen"),
                )
            )
            if len(rows) == _PAGE:
                break
        if len(rows) == _PAGE:
            break
        offset = 0
    return dict(
        mode=mode,
        code=code,
        name=core.q.get(code, {}).get("name") or code,
        day=day,
        first=min(counts, default=""),
        last=max(counts, default=""),
        days=len(counts),
        changedDays=sum(n > 1 for n in counts.values()),
        revisedOnly=revised,
        page=page,
        pages=pages,
        total=total,
        rows=rows,
    )
