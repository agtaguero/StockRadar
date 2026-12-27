"""Interpret workspace commands using the current page, selection and active library."""

import time

from radar.ai import decision_inputs as pilot50
from radar.ai import market_inputs as scout50
from radar.app.workspace_jobs import (
    BARS,
    BULK,
    CACHE,
    CLOSE,
    DEEP,
    DETAIL,
    EXTRA,
    POOL,
    TRACK,
    VIEW,
    WIDE,
)
from radar.base import timing
from radar.market import data_center as center17
from radar.market import foreground_refresh as viewport50
from radar.market import industry_groups as sector50
from radar.market import rankings as board50
from radar.market import snapshots as market50
from radar.market import statements as statements28
from radar.market.snapshots import stock
from radar.research import close_downloads as expand50
from radar.research import close_review as daily50
from radar.research import close_schedule as closeplan50
from radar.research import company_profile as dossier50
from radar.research import follow_up as track50
from radar.research import intraday_timeline as timeline50
from radar.research import price_downloads as supplement50
from radar.research import published_ideas as ideas50
from radar.research import selection_history as shortlist58


def _adopt(desk, c):
    c = statements28.code_of(c)
    if desk.simulated and c not in desk.b.core.q:
        raise ValueError("示例库没有这只股票")
    q = desk.quote(c)
    if q.get("priceConflict") or dossier50.price_conflict(desk.db, c, q.get("time")):
        raise ValueError("同秒报价冲突，请等下一笔报价后再试")
    if not market50.valid(q):
        raise ValueError("暂缺有效报价，请先在个股资料中更新行情")
    if not desk.simulated and q is not desk.b.core.q.get(c):
        desk.b.core.accept([dict(q)], evaluate=False)
    if c not in desk.b.core.q:
        raise ValueError("行情尚未核实，暂不能加入。请刷新后重试")
    return dict(code=c, state=desk.snapshot())


def _peek(desk, c, t):
    """Ephemeral prices are only for display, never a source for adoption or research."""
    q = desk.quote(c)
    new = desk.pending_prices.get(c)
    if not new or not market50.current(new, t):
        return q
    if (q.get("time") or "") >= new["time"]:
        if q.get("time") == new["time"] and q.get("price") != new["price"]:
            return dict(q, priceConflict=True)
        return q
    if dossier50.price_conflict(desk.db, c, new["time"]):
        return q
    return dict(new, preview=True)


def _market(desk, x):
    scope = x.get("scope", "all")
    if scope not in ("all", "watch", "held"):
        raise ValueError("请选择行情范围")
    if scope == "all":
        indexed = desk.indexed.copy()
        wanted = None
    else:
        sql = (
            "SELECT code FROM watch WHERE group_name <> '黑名单'"
            if scope == "watch"
            else "SELECT code FROM positions WHERE qty>0"
        )
        wanted = {c for (c,) in desk.db.execute(sql) if stock(c)}
        indexed = {c: desk.indexed[c] for c in wanted if c in desk.indexed}
    # Rows absent from the directory (including locally imported codes) still belong in search.
    for c in wanted if wanted is not None else desk.b.core.q:
        if c in indexed or not stock(c):
            continue
        q = desk.b.core.q.get(c)
        old = desk.local_index.get(c)
        if not old or old[3] is not q:
            n = q["name"] if q else "暂缺名称"
            hint = market50.normal((q or {}).get("initials"))
            desk.local_index[c] = market50.entry(n, q, hint)
        indexed[c] = desk.local_index[c]
    group = x.get("sector", "")
    if group:
        if not isinstance(group, str) or group not in sector50.TITLES:
            raise ValueError("请选择交易所行业门类")
        codes = desk.sectors.codes(group)
        indexed = {c: indexed[c] for c in codes if c in indexed}
    t = timing.now()
    preview = (
        x.get("preview") is True
        and desk.pending_prices
        and WIDE in desk.b.jobs
        and desk.preview_phase == market50.phase_key(t)
        and not desk.simulated
    )
    result = market50.page(
        indexed,
        x,
        t,
        latest=(lambda c: _peek(desk, c, t)) if preview else desk.quote,
        demo=desk.simulated,
    )
    for r in result["rows"]:
        desk.with_activity(r, t)
    return dict(
        result,
        demo=desk.simulated,
        badge=desk.badge(),
        sectors={k: v["title"] for k, v in desk.sectors.summary.items()},
        sector=desk.sectors.summary.get(group) if group else None,
    )


def profile(desk, c):
    s = dossier50.page(desk.b.core, c, desk.quote(c), desk.directory)
    t = timing.now()
    desk.with_activity(s, t)
    desk.money.apply(s, t)
    return dict(
        s,
        peers=desk.sectors.profile(c),
        sections=desk.sections.copy() if c == desk.section_code else {},
        reading=desk.reader.automatic,
        active=desk.section_code if DETAIL in desk.b.jobs else "",
    )


def _follow(desk, x):
    codes = x.get("codes", [])
    personal = x.get("personal", "")
    column = x.get("column", "")
    if (
        not isinstance(codes, list)
        or personal not in ("", "star", "wallet")
        or personal
        and (x.get("ranking") or x.get("detail"))
        or not isinstance(column, str)
        or column
        and (column not in desk.reader.columns or x.get("detail") is not True)
        or type(x.get("ranking", False)) is not bool
        or x.get("ranking")
        and x.get("detail") is True
        or len(codes) > 30
        or not all(stock(c) for c in codes)
        or x.get("detail") is True
        and len(codes) != 1
        or (x.get("timeline") is True or x.get("funds") is True)
        and x.get("detail") is not True
        or x.get("timeline") is True
        and x.get("funds") is True
    ):
        raise ValueError("只可跟踪当前行情页或单只股票")
    codes = list(dict.fromkeys(codes))
    if personal:
        codes = viewport50.personal_codes(desk.b.core, personal, codes) if desk.rate.seconds else []
    full = codes[0] if x.get("detail") is True else ""
    if set(desk.focussed) != set(codes) or full != desk.full or personal != desk.personal_page:
        desk.cancel(VIEW)
        desk.issues.pop(VIEW, None)
        desk.rate.changed = True
    desk.focussed = codes
    desk.full = full
    desk.personal_page = personal
    desk.viewport = time.monotonic()
    if desk.reader.visit(full, column):
        desk.stop_reading()
    desk.board.visit(x.get("ranking") is True)
    desk.line.focus(full if x.get("timeline") is True else "")
    desk.money.focus(full if x.get("funds") is True else "")
    if desk.money.focused:
        desk.money.poll(timing.now())
    if desk.rate.seconds and desk.rate.changed and codes:
        desk.price_poll(timing.now(), entering=True)
    return dict(watching=len(desk.focussed))


def _compare(desk, x):
    codes = x.get("codes", [])
    if not isinstance(codes, list) or not 2 <= len(codes) <= 5 or not all(stock(c) for c in codes):
        raise ValueError("请选择 2 至 5 只股票进行对照")
    if len(set(codes)) != len(codes):
        raise ValueError("请不要重复选择")
    return dict(
        items=[
            desk.with_activity(
                dossier50.page(desk.b.core, c, desk.quote(c), desk.directory, compare=True),
                timing.now(),
            )
            for c in codes
        ]
    )


def _add_personal(desk, x):
    added = desk.entries.insert(desk, x)
    message = f"已添加 {len(added)} 只" + ("自选股" if x["kind"] == "watch" else "持仓")
    try:
        desk.complete_personal(added)
    except Exception as exc:
        desk.b.services.record_error(exc)
        message += "，行情待补充"
    if hasattr(desk.b, "capture_pool"):
        desk.b.capture_pool(timing.now())
    if x["kind"] == "position" and hasattr(desk.b, "check_risk"):
        desk.b.check_risk()
    return dict(added=len(added), message=message, state=desk.snapshot())


def request(desk, op, x):
    if op == "previewPersonal50":
        return desk.entries.preview(desk, x)
    if op == "insertPersonal50":
        return _add_personal(desk, x)
    if op == "work50":
        return desk.badge()
    if op == "market50":
        return _market(desk, x)
    if op == "profile50":
        return profile(desk, statements28.code_of(x.get("code")))
    if op == timeline50.JOB:
        return desk.line.request(x)
    if op == "profileTicks50":
        codes = x.get("codes")
        if (
            not isinstance(codes, list)
            or not 1 <= len(codes) <= 5
            or not all(stock(c) for c in codes)
            or len(set(codes)) != len(codes)
        ):
            raise ValueError("只可刷新一到五只不同股票")
        t = timing.now()
        rows = [
            dossier50.ticker(
                desk.b.core, c, desk.quote(c), t, name=desk.directory.get("names", {}).get(c)
            )
            for c in codes
        ]
        for row in rows:
            desk.with_activity(row, t)
        if len(rows) == 1:
            desk.money.apply(rows[0], t)
        else:
            for row in rows:
                row["quote"].pop("depth", None)
                row["quote"].pop("bookStats", None)
        return dict(day=market50.asof(t), items=rows)
    if op == "compare50":
        return _compare(desk, x)
    if op == "ideaTape50":
        return ideas50.page(desk, x, timing.now())
    if op == "review50":
        return dict(daily50.page(desk.db, x), badge=desk.badge())
    if op == "shortlist58":
        return shortlist58.page(desk.db, x)
    if op == TRACK:
        n = track50.duration(x)
        desk.cancel(TRACK)
        desk.issues.pop(TRACK, None)
        version = track50.revision(desk.db)
        if version is None:
            raise ValueError("请先保存一份收盘复盘")
        cached = desk.tracking.get((version, n))
        if cached is None:
            path = desk.path

            def run(token, post):
                return version, track50.calculate(path, n, token)

            desk.run_job(TRACK, "正在核对历史发布版本与收盘数据", run)
        return dict(badge=desk.badge(), ready=cached)
    if op == "watchQuotes50":
        return _follow(desk, x)
    if op == "autoProfile50":
        if desk.simulated:
            raise ValueError("请先切换到联网行情")
        desk.reader.set(desk.db, x.get("enabled"))
        if not desk.reader.enabled:
            desk.stop_reading()
        return desk.badge()
    if op == "readVisible50":
        if desk.reader.target == (x.get("code"), x.get("column")):
            desk.read_visible(timing.now())
            return dict(wait=desk.reader.delay_ms())
        return {}
    if op == "rankingRate50":
        return desk.board.set(x.get("minutes"))
    if op == "visibleRate50":
        if desk.simulated:
            raise ValueError("请先切换到联网行情")
        desk.rate.set(desk.db, x.get("seconds"))
        if desk.personal_page and not desk.rate.seconds:
            _follow(desk, {})
        desk.send(viewportChanged50=True)
        return desk.badge()
    if op == "adopt50":
        result = _adopt(desk, x.get("code"))
        if "idea" in x:
            result["idea"] = ideas50.reminder(desk, x["idea"], result["code"], timing.now())
        return result
    if op == "stopWork50":
        name = x.get("name")
        if name == board50.JOB:
            return desk.board.set(0)
        if name not in {*BULK, DETAIL, TRACK}:
            raise ValueError("请选择可停止的任务")
        active = name in desk.b.jobs
        desk.cancel(name)
        if active and name in (WIDE, CLOSE) and not desk.simulated:
            day = daily50.due(timing.now())
            if desk.cfg["network"] and (
                desk.review_after or name == CLOSE or desk.plan.get("status") == "running"
            ):
                desk.set_plan(closeplan50.stopped(desk.plan, day))
            if name == CLOSE:
                desk.redo = None
                desk.requested = day
        if name == WIDE:
            desk.review_after = False
        if name == EXTRA:
            desk.expansion.finish(desk.db, "stopped")
        if name == DETAIL:
            desk.reader.pending = False
            desk.sections = {k: v if v != "请求中" else "已停止" for k, v in desk.sections.items()}
        desk.issues[name] = "股票池检查已停止" if name == POOL else "更新已停止，保留已完成的资料"
    elif op == "cancelRetry50":
        if (
            desk.simulated
            or desk.plan.get("status") != "retry"
            or desk.plan.get("day") != daily50.due(timing.now())
        ):
            raise ValueError("当前没有待补查的收盘任务")
        desk.set_plan(closeplan50.stopped(desk.plan, desk.plan["day"]))
    elif op == "schedule50":
        if desk.simulated or any(type(x.get(k)) is not bool for k in ("network", "enabled")):
            raise ValueError("请在联网行情中选择复盘方式")
        expand = x.get("expand", False)
        if (
            type(expand) is not bool
            or expand
            and not (x["enabled"] and x["network"] and x.get("confirmExpansion") is True)
        ):
            raise ValueError("请先确认全市场复盘后的自动补资料范围")
        cfg = dict(enabled=x["enabled"], network=x["enabled"] and x["network"], expand=expand)
        center17.write(desk.db, "review50", cfg)
        desk.cfg = cfg
        desk.requested = ""
        if not expand and desk.expansion.running():
            desk.cancel(EXTRA)
            desk.expansion.finish(desk.db, "stopped")
        if not cfg["network"]:
            if desk.plan.get("status") in ("running", "retry"):
                desk.set_plan(closeplan50.stopped(desk.plan, desk.plan["day"]))
            if desk.review_after:
                desk.cancel(WIDE)
            desk.review_after = False
            desk.cancel(CLOSE)
    elif op == POOL:
        if desk.simulated:
            raise ValueError("请先切换至联网行情")
        if set(desk.b.jobs) & {*BULK, "cloudMarket50", "cloudList50"}:
            raise ValueError("请等待正在进行的市场任务完成，或先停止该任务")
        batch = scout50.check_batch(x.get("batch", pilot50.DEFAULTS["batch"]))
        previous = desk.directory
        desk.pool_check = None
        desk.run_job(
            POOL,
            "正在核对沪深清单",
            lambda token, post: scout50.check_pool(previous, batch, token, post),
        )
    elif op == "updateMarket50":
        desk.refresh_market(review=x.get("review") is True, names_only=x.get("namesOnly") is True)
    elif op == "refreshClose50":
        if x.get("online") is True:
            if desk.simulated or timing.phase(timing.now()) not in (timing.CLOSED, timing.PREVIOUS):
                raise ValueError("请在交易日收盘后或开盘前更新全市场收盘。盘中可查看已有复盘")
            desk.refresh_market(review=True)
        else:
            desk.start_review(False)
    elif op == "updateProfile50":
        if desk.simulated:
            raise ValueError("请在联网行情中更新")
        c = statements28.code_of(x.get("code"))
        group = "quick" if x.get("quick") is True else x.get("group", "all")
        if not isinstance(group, str) or group not in dossier50.GROUPS:
            raise ValueError("请选择要更新的个股资料")
        t = timing.now()
        desk.update_profile(c, t, dossier50.sections(group, t))
    elif op == "deepenBars50":
        scope = x.get("scope")
        if (
            desk.simulated
            or x.get("confirm") is not True
            or scope not in supplement50.SCOPES
            or set(desk.b.jobs) & {CACHE, *BULK}
        ):
            raise ValueError("请先结束当前任务并确认补充日线的范围")
        cfg = {k: desk.b.core.config[k] for k in ("growth", "tech")}
        desk.added = 0
        path, frame, t = desk.path, desk.frame, timing.now()
        desk.run_job(
            BARS,
            "核对最近收盘和已存日线",
            lambda token, post: supplement50.run(path, frame, cfg, t, scope, token, post),
        )
    elif op == "deepen50":
        if desk.simulated or x.get("confirm") is not True or set(desk.b.jobs) & {CACHE, *BULK}:
            raise ValueError("请先完成收盘更新并确认批量下载近期财报")
        scope = x.get("scope", "reports")
        if scope not in ("values", "reports", "all"):
            raise ValueError("请选择补齐财报或行业估值")
        codes = sorted(c for c in desk.directory.get("names", {}) if stock(c))
        path, t = desk.path, timing.now()
        if (
            not codes
            or not desk.directory.get("complete")
            or desk.directory.get("day") not in (market50.asof(t), str(t.date()))
        ):
            raise ValueError("请先更新沪深全市场清单")
        desk.saved = dict(report=0, value=0)
        desk.run_job(
            DEEP,
            "核对财报与估值覆盖",
            lambda token, post: expand50.financials(path, codes, t, token, post, scope),
        )
    else:
        raise ValueError("未知工作台操作")
    if op in ("stopWork50", "schedule50") and WIDE not in desk.b.jobs:
        desk.send(previewQuotes50=True)
    else:
        desk.send()
    return desk.badge()
