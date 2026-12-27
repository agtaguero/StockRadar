"""沪深盘后扫描。工作线程只持有任务清单，行情由调用方同步写入主库。"""

import hashlib
import json
import threading
from collections import Counter
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from unicodedata import normalize

from radar.base import database as sqlite3
from radar.base.quote_fields import tick_bar
from radar.base.sessions import is_session, previous_session
from radar.base.symbols import STOCK
from radar.base.timing import now
from radar.market import demo
from radar.market import quotes as feeds
from radar.market.bar_quality import close_day, valid_bar

_INTERVAL = 0.5
_DEMO_INTERVAL = 0.1
_QUOTES = 40
_BATCH = 8
_HISTORY = 150
_MINIMUM = 60
_INDEX = "sh000001"
_ACTIVE = set()
_LOCK = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS scan_job (
    id INTEGER PRIMARY KEY CHECK (id=1), date TEXT, config TEXT, blocked TEXT,
    listed INTEGER, status TEXT, stage TEXT, message TEXT
);
INSERT OR IGNORE INTO scan_job VALUES (1,'','{}','',0,'idle','尚未扫描','');
CREATE TABLE IF NOT EXISTS scan_items (
    code TEXT PRIMARY KEY, state TEXT NOT NULL, reason TEXT NOT NULL DEFAULT ''
);
"""


def _empty(status="idle", stage="尚未扫描", message=""):
    return dict(
        status=status,
        stage=stage,
        message=message,
        date="",
        config={},
        listed=False,
        total=0,
        done=0,
        scored=0,
        excluded=0,
        suspended=0,
        failed=0,
        failedCodes=[],
        downloaded=0,
        ready=0,
        short=0,
    )


def _summary(db, counts=None):
    row = db.execute(
        "SELECT date,config,listed,status,stage,message FROM scan_job WHERE id=1"
    ).fetchone()
    if row is None:
        raise ValueError("缺少扫描任务信息")
    info = dict(row)
    info["config"] = json.loads(info["config"])
    info["listed"] = bool(info["listed"])
    detailed = counts is None
    if detailed:
        counts = dict(db.execute("SELECT state,count(*) FROM scan_items GROUP BY state"))
    result = {**_empty(), **info}
    for key in ("scored", "failed", "suspended", "short"):
        result[key] = counts.get(key, 0)
    result["total"] = sum(counts.values())
    result["done"] = result["total"] - counts.get("pending", 0)
    result["ready"] = result["scored"] + counts.get("filtered", 0)
    result["downloaded"] = result["ready"] + result["short"]
    result["excluded"] = counts.get("excluded", 0) + counts.get("filtered", 0) + result["short"]
    if detailed and result["failed"]:
        result["failedCodes"] = [
            row[0]
            for row in db.execute("SELECT code FROM scan_items WHERE state='failed' ORDER BY code")
        ]
    return result


def summary(path) -> dict:
    """只读快照。进程中断留下的 running 在重启后按暂停处理。"""
    try:
        path = Path(path).resolve()
        if not path.exists() or not path.stat().st_size:
            return _empty()
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            info = _summary(db)
        with _LOCK:
            if info["status"] == "running" and path not in _ACTIVE:
                info.update(status="paused", stage="已暂停", message="上次扫描中断，可继续扫描")
        return info
    except (OSError, sqlite3.Error, TypeError, ValueError) as exc:
        return _empty("error", "清单读取失败", str(exc))


def completed_codes(path) -> set[str]:
    """已落库且可评分的代码。展示本次排名前还需检查任务状态与日期。"""
    try:
        path = Path(path).resolve()
        if not path.exists():
            return set()
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            return {r[0] for r in db.execute("SELECT code FROM scan_items WHERE state='scored'")}
    except (OSError, sqlite3.Error):
        return set()


def universe(path) -> dict[str, str]:
    """只读本轮完整清单中全部股票的处理状态，缺少或尚未列全时返回空字典。"""
    try:
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            return dict(
                db.execute(
                    """SELECT code,state FROM scan_items
                   WHERE EXISTS (SELECT 1 FROM scan_job WHERE id=1 AND listed=1)
                   ORDER BY code"""
                )
            )
    except (OSError, sqlite3.Error):
        return {}


def _valid_quote(q):
    if not isinstance(q.get("name"), str) or not q["name"].strip():
        return False
    if q.get("suspended") or q.get("volume") == 0:
        return True
    return (
        type(q.get("prev")) in (int, float)
        and 0 < q["prev"] <= 1e16
        and "price" in q
        and valid_bar(tick_bar(q), q["code"])
    )


def _excluded(q, config, blocked):
    code = q["code"]
    name = normalize("NFKC", q["name"]).upper()
    return (
        not STOCK.fullmatch(code)
        or code in blocked
        or "ST" in name
        or "退" in name
        or (code.startswith("30") and not config["growth"])
        or (code.startswith("68") and not config["tech"])
    )


class _Demo:
    """同一轮模拟扫描始终使用同一份本地快照。"""

    def __init__(self):
        self.rows = {q["code"]: q for q in demo.quotes()}

    def fetch_quotes(self, codes):
        return [self.rows[c].copy() for c in codes]

    def iter_market(self):
        yield self.rows.values()

    def fetch_history(self, code, limit, *, include_source=False):
        return demo.history(code)[-limit:]


class _Scan:
    def __init__(self, db, cancel, progress, simulate):
        self.db = db
        self.progress = progress
        self.cancel = cancel
        self.simulate = simulate
        self.source = _Demo() if simulate else feeds
        self.clock = (lambda: datetime.fromisoformat(demo.AS_OF)) if simulate else now
        self.interval = _DEMO_INTERVAL if simulate else _INTERVAL
        self.started = self.clock().date()
        self.day = None
        self.stage = None
        self.counts = None

    def check(self, wait=0):
        if self.cancel.wait(wait):
            raise InterruptedError("可继续上次扫描")
        if self.clock().date() != self.started:
            raise InterruptedError("北京时间已跨日，继续前需重新确认收盘日期")

    def update(self, stage, status="running", message=""):
        if stage != self.stage or status != "running":
            with self.db:
                self.db.execute(
                    "UPDATE scan_job SET status=?,stage=?,message=?", (status, stage, message)
                )
            self.stage = stage
        info = _summary(self.db, self.counts if status == "running" else None)
        if status == "running" and self.counts is not None and info["failed"]:
            info["failedCodes"] = list(self.failures)
        self.progress(info)
        return info

    def retry(self, fetch, *, paginated=False):
        """每轮最多两次请求，重试前退避。分页间隔由 feeds 自身控制。"""
        for attempt in range(2):
            self.check(self.interval * (1 + attempt * 2))
            try:
                return fetch()
            except InterruptedError:
                raise
            except (feeds.FeedError, OSError) as exc:
                self.check()
                # 分页器封装的原页请求异常已按 HTTP 状态退避或停止，避免再次拉取全部前页。
                if attempt or (paginated and isinstance(exc.__cause__, (feeds.FeedError, ValueError))):
                    raise feeds.FeedError(str(exc)) from exc

    def index_day(self):
        rows = self.source.fetch_quotes([_INDEX])
        clock = self.clock()
        expected = self.started if is_session(self.started) else previous_session(self.started)
        for q in rows:
            if not isinstance(q, dict) or q.get("code") != _INDEX:
                continue
            if (
                close_day(q, clock) == expected
                and not q.get("suspended")
                and type(q.get("volume")) in (int, float)
                and 0 < q["volume"] <= 1e16
            ):
                return expected
        raise feeds.FeedError("上证指数未确认有效收盘，请在交易日收盘后重试")

    def market(self, config, blocked):
        # 先在内存中完整枚举，分页失败不生成可续扫的残缺清单。
        items = {}
        for page in self.source.iter_market():
            self.check()
            for q in page:
                if not isinstance(q, dict) or not isinstance(q.get("code"), str):
                    raise feeds.FeedError("市场列表缺少股票代码")
                if STOCK.fullmatch(q["code"]):
                    if not isinstance(q.get("name"), str) or not q["name"].strip():
                        raise feeds.FeedError("市场列表缺少股票名称")
                    items[q["code"]] = "excluded" if _excluded(q, config, blocked) else "pending"
            self.progress(
                dict(
                    _empty("running", "下载市场列表", f"已读取 {len(items)} 只，范围待确认"),
                    date=self.day.isoformat(),
                    config=config,
                )
            )
            self.check()
        if not items:
            raise feeds.FeedError("市场列表为空，无法确定扫描范围")
        return items

    def quotes(self, codes):
        found = {}

        def fetch():
            missing = [c for c in codes if c not in found]
            for q in self.source.fetch_quotes(missing):
                if (
                    isinstance(q, dict)
                    and q.get("code") in missing
                    and close_day(q, self.clock()) == self.day
                    and _valid_quote(q)
                ):
                    found[q["code"]] = q
            if len(found) != len(codes):
                raise feeds.FeedError("缺少同日有效收盘报价")

        try:
            self.retry(fetch)
        except feeds.FeedError:
            pass  # 只将仍然缺失的代码记为失败
        return found

    def history(self, q, info):
        n, last = info
        day = self.day.isoformat()
        previous = previous_session(self.day).isoformat()
        if last:
            try:
                end = date.fromisoformat(last)
                if end.isoformat() != last or not is_session(end):
                    raise ValueError
            except (TypeError, ValueError) as exc:
                raise feeds.FeedError("本地日线末日异常，请检查日线") from exc
        if last > day:
            raise feeds.FeedError("本地已有更晚日线")
        tick = tick_bar(q)
        if not self.simulate:
            tick["source"] = q.get("source") or "收盘报价"
        # 评分只需最近 60 根。已有足量历史的次新股也能逐日追加，避免每天全量重取。
        if (n >= _MINIMUM and last == day) or (n >= _MINIMUM - 1 and last == previous):
            if self.simulate:
                self.check(self.interval)
            return [tick], True

        limit = _HISTORY
        incremental = n >= _MINIMUM - 1 and bool(last) and last < day
        if incremental:
            limit = min(limit, (self.day - end).days + 2)

        def fetch():
            bars = {
                b["date"]: b
                for b in self.source.fetch_history(
                    q["code"], limit=limit, include_source=not self.simulate
                )
                if valid_bar(b, q["code"]) and b.get("finalized", True) is True and b["date"] <= day
            }
            if not bars or max(bars) < previous:
                raise feeds.FeedError("未取得近期日线")
            return [bars[d] for d in sorted(bars) if d < day] + [tick]

        bars = self.retry(fetch)
        if incremental:
            # 避免重复写入已收盘历史，特别是带有实际成交额的本地数据。
            bars = [b for b in bars if b["date"] > last]
        size = max(len(bars), n + sum(b["date"] > last for b in bars))
        return bars, size >= _MINIMUM

    def process(self, codes, quotes, config, blocked, history_info, commit):
        changes, batch, ready = [], [], set()
        for code in codes:
            self.check()
            q = quotes.get(code)
            if not q:
                changes.append(("failed", "缺少同日有效收盘报价", code))
            elif _excluded(q, config, blocked):
                changes.append(("excluded", "", code))
            elif q.get("suspended") or q["volume"] <= 0:
                changes.append(("suspended", "", code))
            else:
                try:
                    bars, enough = self.history(q, history_info.get(code, (0, "")))
                except feeds.FeedError as exc:
                    changes.append(("failed", str(exc), code))
                    continue
                batch.append((q, bars))
                if enough:
                    ready.add(code)
        self.check()
        if batch:
            accepted = commit(batch)
            for q, _ in batch:
                code = q["code"]
                if code not in accepted:
                    changes.append(("failed", "未确认写入", code))
                elif accepted[code]:
                    changes.append(("scored", "", code))
                else:
                    changes.append(("filtered" if code in ready else "short", "", code))
        # 成功返回后即使此刻请求暂停，也应保留本批进度。
        with self.db:
            self.db.executemany("UPDATE scan_items SET state=?,reason=? WHERE code=?", changes)
        for state, _, code in changes:
            self.counts[self.states[code]] -= 1
            self.counts[state] += 1
            if state == "failed":
                self.failures[code] = None
            else:
                self.failures.pop(code, None)
        self.update("更新日线与评分")

    def execute(self, config, excluded, history_info, commit, restart):
        config = {
            k: config.get(k, default)
            for k, default in (("growth", False), ("tech", False), ("minScore", 75))
        }
        blocked = frozenset(excluded)
        scope = hashlib.sha256(json.dumps([self.simulate, sorted(blocked)]).encode()).hexdigest()
        self.update("核验指数收盘")
        self.day = self.retry(self.index_day)
        self.check()
        day = self.day.isoformat()
        job = self.db.execute("SELECT * FROM scan_job").fetchone()
        if job["date"] > day:
            raise feeds.FeedError("指数收盘日期早于现有任务，请稍后重试")
        if (
            restart
            or not job["listed"]
            or job["date"] != day
            or job["blocked"] != scope
            or (json.loads(job["config"]) != config)
        ):
            with self.db:
                self.db.execute("DELETE FROM scan_items")
                self.db.execute(
                    "UPDATE scan_job SET listed=0,date=?,config=?,blocked=?",
                    (day, json.dumps(config), scope),
                )
            self.update("下载市场列表")
            items = self.retry(lambda: self.market(config, blocked), paginated=True)
            self.check()
            with self.db:
                self.db.executemany("INSERT INTO scan_items(code,state) VALUES (?,?)", items.items())
                self.db.execute("UPDATE scan_job SET listed=1")
        # 每个待处理代码本轮只过一次。批量提交后更新计数，结束时从磁盘复核。
        self.states = dict(self.db.execute("SELECT code,state FROM scan_items ORDER BY code"))
        self.counts = Counter(self.states.values())
        self.failures = dict.fromkeys(code for code, state in self.states.items() if state == "failed")
        self.update("核验个股收盘")
        pending = [code for code, state in self.states.items() if state in ("pending", "failed")]
        for i in range(0, len(pending), _QUOTES):
            codes = pending[i : i + _QUOTES]
            quotes = self.quotes(codes)
            for offset in range(0, len(codes), _BATCH):
                self.process(
                    codes[offset : offset + _BATCH], quotes, config, blocked, history_info, commit
                )
        self.check()
        failed = self.counts["failed"]
        if failed:
            return self.update("部分失败", "partial", f"{failed} 只未完成，继续扫描可重试失败项")
        return self.update("扫描完成", "complete", f"{day} 收盘扫描完成")


def run(
    path, *, config, excluded, history_info, cancel, progress, commit, restart=False, simulate=False
) -> dict:
    """同步执行后台任务。commit 需等待行情持久化后返回每个代码能否评分。"""
    path = Path(path).resolve()
    with _LOCK:
        if path in _ACTIVE:
            return _empty("error", "扫描中", "请等待当前扫描结束")
        _ACTIVE.add(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(path)) as db:
            db.row_factory = sqlite3.Row
            db.executescript(_SCHEMA)
            scan = _Scan(db, cancel, progress, simulate)
            try:
                return scan.execute(config, excluded, history_info, commit, restart)
            except InterruptedError as exc:
                return scan.update("已暂停", "paused", str(exc) or "可继续上次扫描")
            except Exception as exc:
                return scan.update("扫描失败", "error", str(exc) or "请稍后重试")
    except (OSError, sqlite3.Error) as exc:
        return _empty("error", "清单写入失败", str(exc))
    finally:
        with _LOCK:
            _ACTIVE.discard(path)
