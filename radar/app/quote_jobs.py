"""Collect the quote universe on the owner thread, then read feeds in a cancellable job."""

import threading
import time
from datetime import datetime

from radar.backtest import daily_account as paper16
from radar.base import error_log as errorlog
from radar.base import sessions as trading
from radar.base.job_policy import BLOCKING
from radar.base.symbols import INDICES, STOCK, UNIVERSE
from radar.base.timing import CLOSED, phase
from radar.market import opening as opening461
from radar.market import quotes as feeds
from radar.market import trading_events
from radar.portfolio import plans as plan19
from radar.strategy import strategy_alerts as alerts26
from radar.strategy import subscriptions as watch18


def active_codes(listing, tracked, config, excluded):
    """The undated market snapshot is an independent ranking input only."""
    eligible = {
        q["code"]: q["amount"]
        for q in listing
        if STOCK.fullmatch(q["code"])
        and not any(k in q["name"].upper() for k in ("ST", "退"))
        and q["code"] not in excluded
        and (config["growth"] or not q["code"].startswith("30"))
        and (config["tech"] or not q["code"].startswith("68"))
    }
    priority = [c for c in tracked if c in eligible]
    return list(dict.fromkeys(priority + sorted(eligible, key=eligible.get, reverse=True)))[:60]


def launch(bridge, name, code, *, retry, clock):
    """One cancellable job per category. Workers never touch the primary DB or widgets."""
    core = bridge.core
    if core.mode != "live":
        return
    if "quality" in bridge.jobs:
        raise ValueError("请先结束日线检查或修复")
    if name in ("scan", "refresh", "market") and BLOCKING.intersection(bridge.jobs):
        raise ValueError("正在更新行情，请等待完成或先暂停")
    if name == "detail":
        if "refresh30" in bridge.jobs:
            raise ValueError("正在更新关注数据，请稍后再获取个股行情")
        if not (code in INDICES or STOCK.fullmatch(code or "")):
            raise ValueError("请输入沪深 A 股六位代码")
        if name in bridge.jobs:
            bridge.jobs.pop(name).set()
    if name in bridge.jobs:
        return
    tracked, excluded, follow = [], set(), []
    if name not in {"detail", "market"}:
        subs = core.lifecycle.subscriptions()
        subs.extend(r for r in watch18.listing(core) if r["state"] != "黑名单暂停")
        tracked, excluded = core.db.quote_codes(subs)
        tracked.extend(plan19.follow_codes(core))
        tracked.extend(alerts26.codes(core))
        if name == "refresh":
            follow = core.db.pending_reviews()
            follow.extend(paper16.follow_codes(core.db.connection))
    codes = list(dict.fromkeys([*INDICES, *tracked, *UNIVERSE, *follow]))
    config = core.config.copy()
    token = threading.Event()
    t = clock()
    closing = name == "refresh" and phase(t) == CLOSED
    if closing:
        if retry and bridge.close_schedule.pending:
            codes = sorted(bridge.close_schedule.pending)
        bridge.close_schedule.begin(t, codes)
    elif retry and bridge.bell.pending:
        codes = [c for c in codes if c in bridge.bell.pending]
    period = opening461.stage(t)
    preview = {} if period and name in ("tick", "detail", "refresh") else None
    previous = str(trading.previous_session(t.date()))
    if preview is not None:
        shown = [*bridge.opening.codes, code] if name == "detail" else codes
        bridge.opening.prepare(core, t, shown)
        halted = bridge.opening.halted
    else:
        halted = trading_events.trading_halts(core.db.connection, [code] if name == "detail" else codes, t)
    bridge.jobs[name] = token
    if name in ("tick", "refresh"):
        bridge.last_tick = time.monotonic()
        bridge.bell.begin(t, name, [c for c in codes if c not in halted], token, retry=retry)
    recent_list = (
        bridge.market_list
        if bridge.list_time and 0 <= (t - datetime.fromisoformat(bridge.list_time)).total_seconds() < 300
        else []
    )
    bridge.send(jobs=list(bridge.jobs))

    def post(event, arg=None):
        if not token.is_set():
            bridge.received.emit((name, token, event, arg))

    def work():
        try:
            selected = codes
            listing = recent_list
            if name == "market" or (name == "scan" and not listing):
                listing = []
                for batch in feeds.iter_market():
                    if token.is_set():
                        return
                    batch = [q for q in batch if STOCK.fullmatch(q["code"])]
                    listing.extend(batch)
                    post("market", batch)
                    if listing and len(listing) % 600 < len(batch):
                        post("partial")
                    post("progress", f"核对成交额 · 已接收 {len(listing)} 条沪深报价")
                if not listing:
                    raise feeds.FeedError("未收到沪深列表，无法筛选")
                post("listing", listing)
                if name == "market":
                    post("done", f"已取得 {len(listing)} 条沪深列表快照，未标日期的报价仅用于浏览")
                    return
            if name == "scan":
                selected = active_codes(listing, tracked, config, excluded)
                if not selected:
                    raise ValueError("没有符合设置的活跃股")
                selected = ["sh000300", *selected]
            if name == "detail":
                selected = [code]
            quote_error = ""
            try:
                quotes = (
                    feeds.fetch_quotes(selected, preview=preview)
                    if preview is not None
                    else feeds.fetch_quotes(selected)
                )
            except feeds.FeedError as exc:
                if name == "detail" and code in halted:
                    raise feeds.FeedError(f"{halted[code]} · {exc}") from exc
                if preview is None or name == "tick":
                    raise
                # A missing morning snapshot need not prevent reading last session's bars.
                quotes, quote_error = [], str(exc)
                post("warning", quote_error)
            if preview is not None:
                post("preview", preview)
            if quotes:
                post("quotes", quotes)
            good = {q["code"]: q for q in quotes}
            received = good.keys() | (preview or {}).keys()
            missing = set(selected) - received
            known = len(missing.intersection(halted))
            summary = f"已收到 {len(received)} / {len(selected)} 条" + (
                "盘前数据" if preview is not None else "报价"
            )
            if known:
                summary += f" · {known} 项登记停牌或退市"
            if len(missing) > known:
                summary += f" · {len(missing) - known} 项报价缺失"
            if name == "refresh" and retry and not closing:
                summary = "开盘补查 · " + summary
            if name == "tick":
                post("done", summary)
                return
            todo = [c for c in selected if c in good or preview is not None]
            failures = 0
            for i, c in enumerate(todo, 1):
                if preview is not None:
                    current = clock()
                    if current.date() != t.date() or opening461.stage(current) != period:
                        break
                if token.wait(0.42 if name != "detail" else 0):
                    return
                post("progress", f"正在获取日线  {i} / {len(todo)}")
                try:
                    rows = feeds.fetch_history(c, include_source=True)
                    if preview is not None:
                        rows = [r for r in rows if r["date"] <= previous]
                    if rows:
                        post("bars", (c, rows, good.get(c, {}), closing))
                    else:
                        failures += 1
                except feeds.FeedError:
                    failures += 1
                    if quote_error and failures == i and i >= 2:
                        break
                    if name == "detail":
                        post("warning", "未取到日线，已保留缓存")
                if (c in INDICES or name == "detail") and c in good and not token.is_set():
                    try:
                        post("intra", (c, feeds.fetch_intraday(c)))
                    except feeds.FeedError:
                        post("intra", (c, []))
                if i % 20 == 0:
                    post("partial")
            suffix = f" · {failures} 项日线缺失" if failures else ""
            if quote_error:
                summary = quote_error + " · 已尝试单独读取上次收盘"
            post(
                "done",
                code if name == "detail" else summary + suffix,
            )
        except Exception as e:
            errorlog.record(e)
            post("error", str(e) or "网络请求失败")

    threading.Thread(target=work, daemon=True, name=name).start()
