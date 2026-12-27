"""按交易日检查主库日线。在工作线程只读，通过回调提交已核实的变更。"""

import json
import threading
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from . import demo, feeds, trading
from . import sql41 as sqlite3
from .quote_fields import tick_bar
from .symbols import STOCK
from .timing import now

_INTERVAL = 0.5
_BATCH = 8
_LIMIT = 640  # 行情接口允许的最大根数
_MINIMUM = 60


@lru_cache(maxsize=2048)
def _session(day):
    try:
        value = date.fromisoformat(day)
        if value.isoformat() == day and trading.is_session(value):
            return value
    except ValueError:
        pass
    return None


def close_day(quote, clock):
    """收盘时间需为规范的北京时间，成交状态由调用方另验。"""
    try:
        raw = quote["time"]
        stamp = datetime.fromisoformat(raw)
        if (
            len(raw) == 19
            and stamp.isoformat(" ") == raw
            and stamp.tzinfo is None
            and stamp.hour >= 15
            and stamp <= clock
        ):
            return _session(raw[:10])
    except (KeyError, ValueError, TypeError):
        pass
    return None


def valid_bar(bar, code):
    """检验日期、证券、量价。历史源可能没有成交额，0 表示未知。"""
    if not isinstance(bar, dict) or bar.get("code", code) != code or bar.get("suspended"):
        return False
    day = bar.get("date")
    if not isinstance(day, str) or not _session(day):
        return False
    try:
        op, high, low, close = bar["open"], bar["high"], bar["low"], bar["close"]
        volume, amount = bar["volume"], bar.get("amount", 0)
        for value in (op, high, low, close, volume, amount):
            if type(value) not in (int, float) or not 0 <= value <= 1e16:
                return False
        return low > 0 and low <= op <= high and low <= close <= high and volume > 0
    except KeyError:
        return False


def _object(data):
    try:
        obj = json.loads(data)
        if isinstance(obj, dict):
            return obj
    except (TypeError, ValueError, RecursionError):
        pass
    return {}


def _scope(db, codes):
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "bars" not in tables:
        raise ValueError("缺少日线表，请先打开对应行情库")
    if codes is None:
        codes = set()
        for table in ("bars", "watch", "positions", "quotes"):
            if table in tables:
                codes.update(r[0] for r in db.execute(f"SELECT DISTINCT code FROM {table}"))
    elif isinstance(codes, str):
        codes = [codes]
    return sorted({c for c in codes if isinstance(c, str) and STOCK.fullmatch(c)}), "quotes" in tables


def _label(title, days):
    sample = "、".join(str(day)[:10] for day in days[:3])
    return f"{title} {len(days)} 根（{sample}{'…' if len(days) > 3 else ''}）"


@dataclass
class _Review:
    row: dict
    valid: set
    wanted: set
    suspended: bool


class _Job:
    def __init__(self, db, clock, simulate, cancel, has_quotes):
        self.db = db
        self.clock = clock
        self.cancel = cancel
        self.has_quotes = has_quotes
        self.demo_quotes = {q["code"]: q for q in demo.quotes()} if simulate else None
        self.today = clock.date().isoformat()
        day = clock.date()
        if not trading.is_session(day) or clock.hour < 15:
            day = trading.previous_session(day)
        self.target = day
        self.dates = {}
        self.expected = []
        # 检查日历覆盖范围内的缺口。重取窗口受接口 640 根上限约束。
        while len(self.dates) < _LIMIT or trading.verified(day):
            value = day.isoformat()
            if len(self.dates) < _LIMIT:
                self.dates[value] = len(self.dates) + 1
            if trading.verified(day) or day == self.target:
                self.expected.append(value)
            day = trading.previous_session(day)

    def check(self, delay=0):
        if self.cancel.wait(delay):
            raise InterruptedError("已停止，已写入的数据保留")

    def inspect(self, code, *, suspended=False, verify=None):
        quote = {}
        if self.has_quotes:
            data = self.db.execute("SELECT data FROM quotes WHERE code=?", (code,)).fetchone()
            if data and (q := _object(data[0])).get("code") == code:
                quote = q
        if close_day(quote, self.clock) == self.target:
            suspended |= bool(quote.get("suspended") or quote.get("volume") == 0)
        seen, valid, invalid, provisional = set(), set(), [], []
        repaired = 0
        rows = self.db.execute(
            "SELECT date,close,data,finalized FROM bars WHERE code=? ORDER BY date", (code,)
        )
        for day, price, data, final in rows:
            if not isinstance(day, str) or not _session(day) or day > self.today:
                invalid.append(day)
                continue
            seen.add(day)
            bar = _object(data)
            if (
                bar.get("date") != day
                or bar.get("close") != price
                or not valid_bar(bar, code)
                or final not in (0, 1)
                or (final and (day > self.expected[0] or bar.get("finalized", True) is not True))
            ):
                invalid.append(day)
            elif not final:
                provisional.append(day)
            else:
                valid.add(day)
                if verify and day in verify and all(bar.get(k) == v for k, v in verify[day].items()):
                    repaired += 1

        # 首条记录前、未核对年份不推断内部缺口。无记录时仅标记目标日。
        target = self.expected[0]
        first = min(target, min(seen, default=target))
        missing = [
            d for d in self.expected if d >= first and d not in seen and not (suspended and d == target)
        ]
        wanted = self.dates.keys() & set(missing + invalid + provisional)
        if suspended:
            wanted.discard(target)
        reasons = []
        if missing:
            reasons.append(_label("疑似缺失", missing))
        if invalid:
            reasons.append(_label("日期或量价异常", invalid))
        if provisional:
            reasons.append(_label("待确认", provisional))
        if len(valid) < _MINIMUM:
            reasons.append("有效日线不足 60 根")
        name = quote.get("name")
        row = dict(
            code=code,
            name=name[:32] if isinstance(name, str) else "",
            last=max(valid, default=""),
            count=len(valid),
            missing=len(missing),
            invalid=len(invalid),
            unconfirmed=len(provisional),
            reason=" · ".join(reasons),
            repaired=repaired,
            error="",
        )
        return _Review(row, valid, wanted, suspended)

    def quotes(self, items):
        codes = [item.row["code"] for item in items if self.today in item.wanted]
        if not codes:
            return {}
        if self.demo_quotes is not None:
            return self.demo_quotes
        self.check(_INTERVAL)
        try:
            quotes = feeds.fetch_quotes(codes)
            return {q["code"]: q for q in quotes if isinstance(q, dict) and q.get("code") in codes}
        except InterruptedError:
            raise
        except (feeds.FeedError, OSError):
            return {}

    def replacements(self, item, quote):
        """只写缺失或已检出的异常项。当天只能用同股同日的已收盘报价。"""
        code = item.row["code"]
        changes = {}
        errors = []
        if self.today in item.wanted:
            if close_day(quote, self.clock) != self.target:
                errors.append("缺少当日收盘报价")
            elif quote.get("suspended") or quote.get("volume") == 0:
                item.suspended = True
            elif "price" in quote and valid_bar(bar := tick_bar(quote), code):
                if self.demo_quotes is None:
                    bar["source"] = quote.get("source") or "收盘报价"
                changes[self.today] = bar
            else:
                errors.append("收盘量价异常")

        older = item.wanted - {self.today}
        short = len(item.valid) + len(changes) < _MINIMUM
        if older or short:
            limit = min(_LIMIT, max(150 if short else 0, self.dates[min(older)] + 2 if older else 0))
            if self.demo_quotes is not None:
                bars = demo.history(code)[-limit:]
            else:
                self.check(_INTERVAL)
                bars = feeds.fetch_history(code, limit=limit, include_source=True)
            usable = False
            for bar in bars:
                if not valid_bar(bar, code) or bar.get("finalized", True) is not True:
                    continue
                day = bar["date"]
                if day > self.today or (item.suspended and day == self.expected[0]):
                    continue
                usable = True
                if (
                    day < self.today
                    and day not in item.valid
                    and (day in older or (short and day in self.dates))
                ):
                    changes[day] = bar
            if not usable:
                errors.append("未取得有效历史日线")
        return changes, " · ".join(errors)

    def repair(self, items, commit):
        quotes = self.quotes(items)
        pending, errors = {}, {}
        for item in items:
            self.check()
            code = item.row["code"]
            try:
                changed, error = self.replacements(item, quotes.get(code))
                if changed:
                    pending[code] = changed
                if error:
                    errors[code] = error
            except InterruptedError:
                raise
            except (feeds.FeedError, OSError, ValueError, KeyError, TypeError) as exc:
                errors[code] = str(exc) or "日线获取失败"

        self.check()
        batch = [(c, [bars[d] for d in sorted(bars)]) for c, bars in pending.items()]
        accepted = (commit(batch) or set()) if batch else set()
        if isinstance(accepted, dict):
            accepted = {code for code, ok in accepted.items() if ok}
        for item in items:
            code = item.row["code"]
            if code in pending or item.suspended:
                item = self.inspect(code, suspended=item.suspended, verify=pending.get(code))
            if code in pending:
                if code not in accepted:
                    item.row["repaired"] = 0
                if item.row["repaired"] != len(pending[code]):
                    errors[code] = "写入未获确认或读回核对失败"
            item.row["error"] = errors.get(code, "")
            yield item


def run(path, *, repair=False, simulate=False, codes=None, cancel=None, progress=None, commit=None):
    """同步检查或修复。commit([(code, bars), ...]) 应返回已持久化的代码集合。"""
    info = dict(
        status="running",
        stage="修复日线" if repair else "检查日线",
        date="",
        message="",
        total=0,
        done=0,
        issues=0,
        missing=0,
        invalid=0,
        unconfirmed=0,
        short=0,
        repaired=0,
        failed=0,
    )
    rows = []
    try:
        if repair and not callable(commit):
            raise ValueError("修复需要主库写入回调")
        clock = datetime.fromisoformat(demo.AS_OF) if simulate else now()
        uri = Path(path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            selected, has_quotes = _scope(db, codes)
            job = _Job(db, clock, simulate, cancel or threading.Event(), has_quotes)
            info.update(
                total=len(selected),
                date=job.target.isoformat(),
                verified=trading.verified(clock.date()) and trading.verified(job.target),
            )
            if progress:
                progress(info.copy())
            for offset in range(0, len(selected), _BATCH):
                job.check()
                items = [job.inspect(c) for c in selected[offset : offset + _BATCH]]
                updating = repair and any(item.row["reason"] for item in items)
                for item in job.repair(items, commit) if updating else items:
                    row = item.row
                    info["done"] += 1
                    info["short"] += row["count"] < _MINIMUM
                    info["issues"] += bool(row["reason"])
                    info["failed"] += bool(row["error"])
                    for field in ("missing", "invalid", "unconfirmed", "repaired"):
                        info[field] += row[field]
                    if row["reason"] or row["error"] or row["repaired"]:
                        rows.append(row)
                if progress and (updating or info["done"] % 40 == 0):
                    progress(info.copy())
            job.check()
        info.update(
            status="partial" if info["failed"] else "complete",
            stage="修复完成" if repair else "检查完成",
        )
        info["message"] = f"已检查 {info['done']} 只，{info['issues']} 只待核对"
        if repair:
            info["message"] += f"，修复 {info['repaired']} 根，失败 {info['failed']} 只"
        if not info["verified"]:
            info["message"] += " · 目标日期按工作日估算"
    except InterruptedError as exc:
        info.update(status="paused", stage="已停止", message=str(exc) or "已停止")
    except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
        info.update(status="error", stage="任务失败", message=str(exc), error=str(exc))
    if progress:
        progress(info.copy())
    return dict(info, rows=rows)
