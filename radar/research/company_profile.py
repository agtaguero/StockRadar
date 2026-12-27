"""Fast cached security dossier, updated section by section on explicit request."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from queue import SimpleQueue
from urllib.parse import urlencode

from radar.backtest import intraday_flows as liveflow50
from radar.backtest import order_book as depth50
from radar.base import price_rules, timing
from radar.market import announcements as notice50
from radar.market import articles as press50
from radar.market import capital_flows as funds28
from radar.market import demo, trading_events
from radar.market import feed_policy as sources17
from radar.market import flow_reports as flowfeeds28
from radar.market import fundamentals as finance28
from radar.market import inputs as research50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.market import statements as statements28
from radar.market import volume_units as volume50
from radar.market import watchlist_quality as quality30
from radar.market.bar_inputs import valid_bar
from radar.market.snapshots import check, stamp
from radar.research import price_downloads as supplement50
from radar.research import selection_evidence as evidence58

SECTIONS = {
    "quote": "行情与盘口",
    "bars": "日线",
    "company": "公司概况",
    "stock": "个股资金",
    "finance": "财报与同行",
    "news": "最近公告",
    "press": "相关资讯",
    "margin": "融资融券",
    "dragon": "龙虎榜",
}

GROUPS = {
    "quick": ("quote",),
    "trend": ("quote", "bars"),
    "report": ("finance",),
    "funds": ("stock", "margin", "dragon"),
    "news": ("company", "news"),
    "press": ("press",),
    "all": tuple(SECTIONS),
}


def _text(value, limit=200):
    if not isinstance(value, str):
        return ""
    return " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())[:limit]


def company(code):
    c = statements28.code_of(code)
    fields = "SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR,ORG_NAME,EM2016,PROVINCE,LISTING_DATE,FOUND_DATE,MAIN_BUSINESS,ORG_PROFILE"
    params = dict(
        reportName="RPT_F10_BASIC_ORGINFO",
        columns=fields,
        filter=f'(SECURITY_CODE="{c}")',
        pageNumber=1,
        pageSize=1,
        source="WEB",
        client="WEB",
    )
    raw = json.loads(feeds.get_text(statements28.URL + urlencode(params)))
    data = (raw.get("result") or {}).get("data", [])
    if (
        not raw.get("success")
        or not isinstance(data, list)
        or len(data) != 1
        or not isinstance(data[0], dict)
    ):
        raise ValueError("公司信息不可用")
    r = data[0]
    if (
        r.get("SECURITY_CODE") != c
        or r.get("SECUCODE") != c + (".SH" if c.startswith("6") else ".SZ")
        or not _text(r.get("ORG_NAME"))
    ):
        raise ValueError("公司代码或名称不符")
    info = dict(
        code=c,
        full=_text(r["ORG_NAME"]),
        industry=_text(r.get("EM2016")),
        province=_text(r.get("PROVINCE"), 30),
        business=_text(r.get("MAIN_BUSINESS"), 500),
        intro=_text(r.get("ORG_PROFILE"), 900),
        source="东方财富",
        observed=stamp(timing.now()),
    )
    for k, f in (("listed", "LISTING_DATE"), ("founded", "FOUND_DATE")):
        day = _text(r.get(f), 10)
        info[k] = day if research50._day(day) and day <= info["observed"][:10] else ""
    return info


def announcements(code):
    """Read ten public headline records only. Never forward remote HTML or executable links."""
    c = statements28.code_of(code)
    params = dict(sr=-1, page_size=10, page_index=1, ann_type="A", stock_list=c)
    data = json.loads(
        feeds.get_text("https://np-anotice-stock.eastmoney.com/api/security/ann?" + urlencode(params))
    )
    rows = data["data"]["list"]
    if not isinstance(rows, list) or len(rows) > 10:
        raise ValueError("公告响应异常")
    now = stamp(timing.now())
    good = {}
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("codes"), list):
            continue
        ref = _text(r.get("art_code"), 40)
        title = _text(r.get("title_ch") or r.get("title"), 280)
        issued = _text(r.get("notice_date"), 10)
        displayed = _text(r.get("display_time"), 19)
        if (
            not re.fullmatch(r"AN[0-9]{12,25}", ref)
            or not title
            or not research50._day(issued)
            or not any(isinstance(x, dict) and x.get("stock_code") == c for x in r["codes"])
        ):
            continue
        if displayed:
            try:
                if stamp(datetime.fromisoformat(displayed)) != displayed or displayed > now:
                    continue
            except ValueError:
                continue
        elif issued > now[:10]:
            continue
        kind = next(
            (_text(x.get("column_name"), 40) for x in r.get("columns", []) if isinstance(x, dict)), ""
        )
        good[ref] = dict(
            kind=kind or "公告",
            title=title,
            code=c,
            date=issued,
            at=displayed,
            source="东方财富 · " + ref,
        )
    if rows and not good:
        raise ValueError("本批公告未通过证券与时点核对")
    return dict(
        code=c, rows=sorted(good.values(), key=lambda r: r["at"] or r["date"], reverse=True), time=now
    )


def _part(k, c, t, token, on_finance=None):
    check(token)
    if k == "quote":
        empty = {}
        rows = feeds.fetch_quotes([c], book=c, no_trades=empty)
        q = next((q for q in rows if q["code"] == c and market50.valid(q)), None)
        at = timing.now()
        idle = market50.no_trade(empty.get(c), c, at)
        if idle and not market50.current(q, at):
            return dict(noTrade=idle)
        return q
    if k == "bars":
        return feeds.fetch_history(c, 320, include_source=True)
    if k == "company":
        return company(c)
    if k == "news":
        return announcements(c)
    if k == "press":
        return press50.fetch(c)
    if k == "finance":
        return statements28.fetch(c, token, lambda *_: None, on_batch=on_finance)
    if k in ("stock", "margin", "dragon"):
        result, error = flowfeeds28.fetch(k, c, market50.asof(t), token, lambda *_: None)
        if (
            not result
            and k == "stock"
            and error
            and not any(x in error for x in ("401", "403", "429"))
            and not token.wait(1.1)
        ):
            result, error = flowfeeds28.fetch(k, c, market50.asof(t), token, lambda *_: None)
        if not result and error:
            raise feeds.FeedError(error)
        return result
    raise ValueError("无此资料")


def sections(group, t):
    # A manual in-session money check also needs an independent quote when
    # foreground polling has been disabled or this ticker has just been opened.
    if group == "funds" and liveflow50.open_now(t):
        return ("quote", *GROUPS[group])
    return GROUPS[group]


def download(c, t, token, post, *, group="all", parts=None, incremental=False):
    """Post data as each source finishes. Do not let a failing source suppress other sections."""
    statements28.code_of(c)
    wanted = sections(group, t) if parts is None else parts
    # Keep all bridge messages on this one thread, including incremental financial
    # records. The final section marker must come after its last partial batch.
    inbox = SimpleQueue()

    def received(label, rows):
        inbox.put((label, rows))

    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="sr-research") as pool:
        tasks = {}
        streamed = 0
        for k in wanted:
            extra = (received,) if incremental and k == "finance" else ()
            job = pool.submit(_part, k, c, t, token, *extra)
            tasks[job] = k
            job.add_done_callback(inbox.put)
        while tasks:
            future = inbox.get()
            check(token)
            if isinstance(future, tuple):
                streamed += len(future[1])
                post("financeBatch", future)
                continue
            part = tasks.pop(future)
            try:
                result = future.result()
                check(token)
                if not result:
                    raise ValueError("缺少数据")
                if part == "finance" and streamed:
                    result = dict(result, rows=result["rows"][streamed:])
                post("section", (part, result, ""))
            except feeds.FeedError as exc:
                issue = str(exc).replace(c + " · ", "")[:96]
                post("section", (part, None, issue or "来源暂不可用"))
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                IndexError,
                RuntimeError,
            ):
                post("section", (part, None, "未取得有效记录，沿用已有资料"))
    return c


def price_conflict(db, c, tick):
    return bool(
        tick
        and db.execute(
            "SELECT 1 FROM conflicts42 WHERE code=? AND stamp=? LIMIT 1", (c, tick)
        ).fetchone()
    )


def _close_issue(db, code, day):
    row = db.execute(
        "SELECT price,source FROM observations50 WHERE day=? AND code=? AND conflict=1",
        (day, code),
    ).fetchone()
    if row:
        source = row[1] if row[1] in (*sources17.NAMES, "本地 CSV") else "原始记录"
        return f"{day} 收盘记录冲突 · 首次记录 {row[0]:.2f} 元（{source}）"
    return ""


def _bars(core, c, rows, counts):
    t = timing.now()
    q = core.q.get(c, {})
    if price_conflict(core.db.connection, c, q.get("time")) or not market50.current(q, t):
        q = {}
    if (
        not isinstance(rows, list)
        or len(rows) > 320
        or any(
            not valid_bar(b, c) or b.get("source") not in sources17.NAMES or b.get("adjusted")
            for b in rows
        )
        or any(a["date"] >= b["date"] for a, b in zip(rows, rows[1:]))
    ):
        return "日线证券、来源或量价未通过核对"
    bars = [b for b in timing.finalize_series(rows, q, t) if b["finalized"]]
    if not bars:
        return "暂无已确认日线"
    if not supplement50.agrees(core.db.connection, c, bars):
        return "与已确认收盘有冲突，保留已有日线"
    counts["bars"] = added = counts.get("bars", 0) + supplement50.save(core, c, bars)
    pending = (
        "，当日待确认"
        if rows[-1]["date"] == str(t.date()) and bars[-1]["date"] != rows[-1]["date"]
        else ""
    )
    return f"核对 {len(bars)} 根，补充 {added} 根{pending}"


def save(core, c, key, data, *, counts=None):
    counts = {} if counts is None else counts
    db = core.db.connection
    if key == "quote":
        if (
            data["code"] != c
            or not market50.valid(data)
            or data.get("source") not in sources17.NAMES
            or data.get("adjusted")
        ):
            raise ValueError("报价或来源不符")
        t = timing.now()
        tick = data.get("time")
        if (
            not research50._day((tick or "")[:10])
            or stamp(datetime.fromisoformat(tick)) != tick
            or tick > stamp(t)
        ):
            raise ValueError("报价日期或时间无法核对")
        core.accept([data], evaluate=False)
        if price_conflict(db, c, tick):
            return "同秒报价冲突，沿用先到价"
        if core.q.get(c, {}).get("time", "") > tick:
            return "已有更新的报价"
        return timing.quality(data, t, "live")
    if key == "bars":
        return _bars(core, c, data, counts)
    if key == "finance":
        n = counts.get("finance", 0)
        if data["rows"]:
            n += finance28._save(db, data["rows"])
        counts["finance"] = n
        missing = len(data["partial"])
        return f"更新 {n} 条" + (f"，{missing} 项未取全" if missing else "")
    if key in ("stock", "margin", "dragon"):
        if any(r["code"] != c or r["kind"] != key for r in data):
            raise ValueError("代码不符")
        n = funds28._save(db, data, False)
        return f"更新 {n} 条"
    if key == "press":
        return press50.save(db, c, data)
    if key in ("news", "company") and data.get("code") == c:
        if key == "news":
            previous = market50.stored(db, f"news:{c}")
            if previous.get("time", "") > data.get("time", ""):
                return "已有更新的公告记录"
            data = dict(
                data,
                rows=[
                    r
                    for r in data.get("rows", [])
                    if r["code"] == c and (r.get("at") or r["date"]) <= stamp(timing.now())
                ],
            )
            if not data["rows"] and previous.get("rows"):
                return "本次未检索到新公告，沿用已有资料"
        market50.save(db, f"{key}:{c}", data)
        return "已更新" if key == "company" else f"近 {len(data['rows'])} 份"
    raise ValueError("资料项不匹配")


def _funds(core, c, day):
    result = {}
    for k in ("stock", "margin", "dragon"):
        rows = funds28._series(core, k, c, day)
        result[k] = rows[:5] if k == "stock" else rows[:2]
    return result


def ticker(core, c, q, t, *, name=""):
    """Refresh quote and tradability together without re-reading historical and company tables."""
    quote = {}
    if market50.valid(q) and q.get("code") == c:
        quote = {k: q[k] for k in (*market50.LIVE_FIELDS, "sector", "depth") if k in q}
        quote.update(quality=timing.quality(q, t, core.mode), change=market50.pct(q))
    flags = []
    if q.get("priceConflict") or price_conflict(core.db.connection, c, quote.get("time")):
        flags.append("同秒报价冲突，暂不采用盘口，请等下一笔报价")
        quote["quality"] = "报价冲突"
        quote.pop("depth", None)
    elif core.mode == "live" and quote.get("quality") in (timing.CLOSED, timing.PREVIOUS):
        if issue := _close_issue(core.db.connection, c, quote["time"][:10]):
            flags.append(issue)
            quote["quality"] = "报价冲突"
            quote.pop("depth", None)
    if quote.get("quality") in (timing.UNDATED, timing.STALE, None):
        flags.append("缺少当前交易时段的有效报价")
    if not flags and core.mode == "live":
        if volume50.unit_conflict(quote):
            flags.append("成交量与成交额单位冲突，均价不可用，请换源核对")
        else:
            quote.update(volume50.average(quote))
    unusual = price_rules.name_warning(quote.get("name") or name or c)
    if quote.get("exRight") or unusual:
        flags.append(unusual or "除权除息")
    if core.mode != "demo":
        flags.extend(trading_events.trading_halts(core.db.connection, [c], t).values())
    if core.mode == "live" and not flags and (book := depth50.snapshot(quote)):
        quote["bookStats"] = book
    return dict(code=c, quote=quote, priceFlags=flags)


def page(core, c, q, directory, *, compare=False):
    c = statements28.code_of(c)
    simulate = core.mode == "demo"
    if simulate and c not in core.q:
        raise ValueError("示例库中没有这只股票")
    t = datetime.fromisoformat(demo.AS_OF) if simulate else timing.now()
    day = market50.asof(t)
    db = core.db.connection
    meta = market50.stored(db, "company:" + c)
    identity = directory.get("profiles", {}).get(c)
    listing = {}
    if not simulate and identity:
        listing = dict(
            identity,
            source="上交所" if c.startswith("6") else "深交所",
            observed=directory.get("observed", directory["day"]),
        )
        if not meta.get("full"):
            meta = listing
    finance = finance28._view(core, c, include_peers=not compare)
    funds = dict(stock=funds28._series(core, "stock", c, day)[:1]) if compare else _funds(core, c, day)
    rows = research50.history(db, c, day, 61 if compare else 120)
    tech = research50.chart_data(rows, day)
    fallback = finance["name"] or directory.get("names", {}).get(c) or c
    live = ticker(core, c, q, t, name=fallback)
    quote = live["quote"]
    name = quote.get("name") or fallback
    flags = []
    if not simulate and (issue := _close_issue(db, c, day)):
        flags.append(issue)
    if tech.get("depth", 0) < 21:
        flags.append("截至最近收盘的连续日线不足 21 根")
    if not funds.get("stock") or funds["stock"][0]["day"] != day:
        flags.append(f"缺 {day} 收盘资金记录")
    latest = finance["latest"]
    if latest["report"].get("period", "") < quality30.report_target(t.date()) or not latest[
        "report"
    ].get("notice"):
        flags.append("缺近期有披露日的财报")
    flags.extend(finance["alerts"])
    basic = dict(
        code=c,
        name=name,
        quote=quote,
        known=c in core.q,
        board=market50.classify(c),
        day=day,
        observed=stamp(t),
        demo=simulate,
        tech=tech,
        industry=(latest["value"].get("industry") if latest["value"].get("period") == day else "")
        or meta.get("industry")
        or finance["metrics"].get("industry")
        or quote.get("sector", ""),
        flows=funds,
        flags=list(dict.fromkeys(live["priceFlags"] + flags)),
        infoFlags=flags,
    )
    figures = statements28.supplement(latest["report"])
    if compare:
        # A cross-stock table needs neither full announcement text nor a per-stock peer scan.
        quote.pop("depth", None)
        return dict(
            **basic,
            finance=dict(
                metrics=finance["metrics"],
                figures=figures,
                latest={k: dict(period=latest[k].get("period")) for k in ("report", "value")},
            ),
        )
    local_facts = [
        dict(day=when, title=title)
        for when, title in db.execute(
            "SELECT saved,title FROM events29 WHERE code=? ORDER BY id DESC LIMIT 5", (c,)
        )
    ]
    result = dict(
        **basic,
        company=meta,
        listing=listing,
        chart=[dict(day=r["date"], close=r["close"], volume=r["volume"]) for r in rows],
        barSource=rows[-1].get("source") or ("模拟" if simulate else "本地") if rows else "",
        finance=dict(
            metrics=finance["metrics"],
            latest=latest,
            figures=figures,
            trend=finance["groups"]["report"],
            peers=finance["peers"],
            historical=finance["historical"],
        ),
        news=notice50.display(market50.stored(db, "news:" + c), c, t),
        press={} if simulate else press50.view(db, c, t),
        localFacts=local_facts,
    )
    result["evidence58"] = evidence58.profile(result, t)
    return result
