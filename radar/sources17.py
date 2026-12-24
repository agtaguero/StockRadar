"""In-memory feed health, optional Eastmoney fallback and read-only public probes."""

import errno
import ssl
import threading
import time
from collections import deque
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from itertools import combinations
from urllib.error import HTTPError, URLError

from . import opening461, timing

NAMES = ("腾讯证券", "新浪财经", "东方财富")
_lock = threading.Lock()
_enabled = False
_health = {}
_paused = {}
_WINDOW = 24
_ROUTE_SECONDS = 90
_MIN_SAMPLES = 4


def _metrics(samples):
    """Speed uses successful requests. Stability rewards adjacent, similarly timed successes."""
    result = dict(
        samples=len(samples), avg_ms=None, recent_rate=None, speed=None, stability=None, score=None
    )
    if not samples:
        return result
    times = [ms for _, ok, ms in samples if ok]
    rate = len(times) / len(samples)
    result["recent_rate"] = round(rate * 100, 1)
    speed = 0
    if times:
        avg = sum(times) / len(times)
        speed = 1000 / (1000 + avg)
        result.update(avg_ms=round(avg), speed=round(100 * speed, 1))
    stability = rate
    if len(samples) > 1:
        pairs = zip(samples, samples[1:])
        stability = sum(
            (100 + min(a, b)) / (100 + max(a, b))
            for (_, left, a), (_, right, b) in pairs
            if left and right
        ) / (len(samples) - 1)
        result["stability"] = round(100 * stability, 1)
    result["score"] = round(rate * (55 + 25 * stability + 20 * speed), 1)
    return result


def quote_order(day, prefer_sina=False):
    """Only automatic quotes may affect ordering. Discard old samples and require a clear lead."""
    with _lock:
        clock = time.monotonic()
        recent = [
            [
                item
                for item in _health.get(i, {}).get("_quotes", ())
                if _health.get(i, {}).get("_day") == day and 0 <= clock - item[0] < _ROUTE_SECONDS
            ]
            for i in (0, 1)
        ]
        if not prefer_sina and all(len(items) >= _MIN_SAMPLES for items in recent):
            first, second = map(_metrics, recent)
            prefer_sina = second["recent_rate"] >= 75 and second["score"] >= first["score"] + 8
        order = [1, 0] if prefer_sina else [0, 1]
        if _enabled:
            order.append(2)
        return tuple(i for i in order if _paused.get(i, 0) <= clock)


def set_enabled(value: bool):
    """Only controls automatic Eastmoney fallback in this process."""
    global _enabled
    if type(value) is not bool:
        raise ValueError("备用源开关须为布尔值")
    with _lock:
        _enabled = value


def enabled() -> bool:
    with _lock:
        return _enabled


def status() -> list[dict]:
    """Return detached, JSON-safe snapshots. No probes or disk access."""
    with _lock:
        rows = []
        for i, source in enumerate(NAMES):
            row = dict(
                source=source,
                enabled=i != 2 or _enabled,
                state="未检测",
                kind="",
                latency_ms=None,
                checked="",
                successes=0,
                failures=0,
                error="",
                retries=0,
            )
            data = _health.get(i, {})
            row.update({k: v for k, v in data.items() if not k.startswith("_")})
            row.update(_metrics(list(data.get("_recent", ()))))
            attempts = row["successes"] + row["failures"]
            row["success_rate"] = round(100 * row["successes"] / attempts, 1) if attempts else None
            if _paused.get(i, 0) > time.monotonic():
                row["state"] = "暂停请求"
            rows.append(row)
        return rows


def _record(
    index, kind, start, error="", pause=0, *, quote_day=None, retried=False, state="", end=None
):
    with _lock:
        row = _health.setdefault(index, dict(successes=0, failures=0, retries=0))
        row["failures" if error else "successes"] += 1
        row["retries"] += int(retried)
        end = time.monotonic() if end is None else end
        ms = max(0, round(1000 * (end - start)))
        sample = (end, not error, ms)
        row.setdefault("_recent", deque(maxlen=_WINDOW)).append(sample)
        if quote_day is not None and kind == "报价":
            if row.get("_day") != quote_day:
                row["_day"] = quote_day
                row["_quotes"] = deque(maxlen=_WINDOW)
            row["_quotes"].append(sample)
        row.update(
            kind=kind,
            checked=timing.now().isoformat(" ", timespec="seconds"),
            latency_ms=ms,
            state=state or ("异常" if error else "可用"),
            error=error[:160],
        )
        if pause:
            _paused[index] = max(_paused.get(index, 0), time.monotonic() + pause)


def _pause(cause):
    if not isinstance(cause, HTTPError) or cause.code not in (403, 429, 503):
        return 0
    pause = 90 if cause.code != 503 else 0
    retry = str((cause.headers or {}).get("Retry-After", "")).strip()
    if retry.isascii() and retry.isdigit() and len(retry) <= 9:
        return max(pause, int(retry))
    if retry:
        try:
            deadline = parsedate_to_datetime(retry)
            if deadline.tzinfo is not None:
                return max(pause, deadline.timestamp() - time.time())
        except (ValueError, TypeError, OSError, OverflowError):
            pass
    return pause


def _transient(cause):
    """Retry connection loss, DNS failures and selected HTTP errors. A full read timeout switches feeds."""
    if isinstance(cause, HTTPError):
        return cause.code == 408 or 500 <= cause.code < 600
    if isinstance(cause, URLError):
        reason = cause.reason
        return not isinstance(reason, (ssl.SSLError, FileNotFoundError, PermissionError))
    return isinstance(cause, (ConnectionError, HTTPException)) or (
        isinstance(cause, OSError)
        and cause.errno in (errno.ENETDOWN, errno.ENETUNREACH, errno.EHOSTUNREACH)
    )


def _error_label(exc):
    """Keep arbitrary exception payloads, proxy URLs and symbols out of the in-memory report."""
    cause = exc.__cause__
    if isinstance(cause, HTTPError):
        return f"HTTP {cause.code}"
    reason = getattr(cause, "reason", cause)
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "HTTPS 证书验证失败"
    if isinstance(reason, FileNotFoundError):
        return "请检查程序安装和证书配置"
    if isinstance(reason, TimeoutError) or "超时" in str(exc):
        return "超时"
    if isinstance(reason, (OSError, HTTPException)):
        return "网络或连接异常"
    if isinstance(reason, (ValueError, KeyError, IndexError, TypeError)):
        return "返回格式异常"
    return "请求失败"


def observe(index, kind, load, *, retry=False, valid=bool, quote_day=None, cancel=None):
    """Time each attempt until its reply is parsed. Never hold the lock during I/O or backoff."""
    from .feeds import FeedError

    for attempt in range(2 if retry else 1):
        with _lock:
            if _paused.get(index, 0) > time.monotonic():
                raise FeedError("服务商拒绝访问或限流，请稍后再试")
        start = time.monotonic()
        meta = dict(quote_day=quote_day, retried=bool(attempt))
        try:
            result = load()
            # Validation may wait for a slow local clock. That is not provider latency.
            meta["end"] = time.monotonic()
            usable = valid(result)
        except FeedError as exc:
            cause = exc.__cause__
            pause = _pause(cause)
            _record(index, kind, start, _error_label(exc), pause, **meta)
            if not retry or attempt or pause or not _transient(cause):
                raise
            if cancel is None:
                time.sleep(1)
            elif cancel.wait(1):
                raise InterruptedError("请求已暂停") from exc
            continue
        except (
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            OverflowError,
            AttributeError,
            RecursionError,
        ):
            _record(index, kind, start, "返回格式异常", **meta)
            raise
        if usable == "时效不符":
            _record(index, kind, start, "报价日期、时效或成交量不符", state="时效不符", **meta)
        elif usable == "盘前参考":
            _record(index, kind, start, state="盘前参考", **meta)
        elif not usable:
            _record(index, kind, start, "已响应，未返回有效数据", state="数据缺失", **meta)
        else:
            _record(index, kind, start, **meta)
        return result


def diagnose() -> str:
    """Check system trust and each provider independently, using only the SSE Composite."""
    from . import crosscheck, feeds

    symbol = "sh000001"
    lines = ["公开样本 · 上证指数（sh000001）"]
    try:
        context = ssl.create_default_context()
        count = context.cert_store_stats()["x509_ca"]
        lines.append(f"系统 HTTPS 信任库已加载 {count} 张 CA 证书，按系统设置校验证书与主机名。")
    except (OSError, ValueError):
        lines.append("系统证书库加载失败，请检查程序安装和本机证书。")
    quotes = {}
    for i, name in enumerate(NAMES):
        start = time.monotonic()
        try:
            page = feeds._page([symbol], i)
            q = page.get(symbol)
        except feeds.FeedError as exc:
            lines.append(f"{name} · 检查失败 · {exc}")
            continue
        elapsed = round(1000 * (time.monotonic() - start))
        detail = "已响应，缺少有效报价"
        clock = timing.now()
        ref = opening461.visible(getattr(page, "references", {}).get(symbol), clock)
        if ref:
            status = f"已撮合 {ref['matched']:.2f} 点" if "matched" in ref else "尚无开盘成交"
            detail = (
                f"{opening461.stage(clock)} · {status} · 昨收参考 {ref['prev']:.2f} 点 · {ref['time']}"
            )
        elif q:
            quotes[name] = q
            detail = f"{q['price']:.2f} 点 · {q['time']} · {timing.quality(q, timing.now(), 'live')}"
        lines.append(f"{name} · HTTPS 证书验证通过 · {elapsed} ms · {detail}")
    clock = timing.now()
    if opening461.stage(clock) and len(quotes) < 2:
        lines.append("盘前参考不参与实时报价一致性核对。")
    elif len(quotes) < 2:
        lines.append("可用报价不足两份，无法判断一致性。")
    for a, b in combinations(quotes, 2):
        label, reason = crosscheck._compare(quotes[a], quotes[b], clock)
        # Different ticks during continuous trading need not have the same price.
        # Keep the stricter crosscheck policy unchanged outside this connectivity report.
        if (
            label == "价格冲突"
            and timing.phase(clock) == timing.LIVE
            and quotes[a]["time"] != quotes[b]["time"]
        ):
            label = "采样时点不同"
            reason += "，请以同一时刻的价格核对"
        lines.append(f"{a} / {b} · {label} · {reason}")
    lines.append(f"北京时间 {clock:%Y-%m-%d %H:%M:%S} · 仅供诊断，不更新行情或监测。")
    return "\n".join(lines)
