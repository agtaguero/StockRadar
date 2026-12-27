"""Point-in-time research inputs, shared by the close report, security profile and cloud desk."""

import json
import math
from contextlib import closing, nullcontext
from datetime import date
from urllib.parse import urlencode

from radar.base import database as sql41
from radar.base import price_rules, timing
from radar.market import close_series as observations50
from radar.market import demo
from radar.market import feed_policy as sources17
from radar.market import flow_evidence as flow50
from radar.market import peer_valuation as value50
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.market import statements as statements28
from radar.market import watchlist_quality as quality30
from radar.market.snapshots import asof, check, stamp, stock


def close_quote(q, day, t, simulated):
    if not market50.valid(q) or q.get("adjusted") or not timing.confirmed(q, t, today=False):
        return False
    tick = q["time"]
    if tick[:10] != day or tick[11:] < "15:00:00":
        return False
    return q["source"] == demo.SOURCE if simulated else q.get("source") in (*sources17.NAMES, "本地 CSV")


def closing_quotes(db, frame, t, day, simulated):
    """Merge only exact-date closes. Do not overwrite a cached close with a live quote."""
    got = {}
    conflict = set()

    def add(c, q):
        if q.get("code") != c or not close_quote(q, day, t, simulated):
            return
        prev = got.get(c)
        if prev and prev["time"] == q["time"] and prev["price"] != q["price"]:
            conflict.add(c)
        if not prev or q["time"] > prev["time"] or (q["time"] == prev["time"] and "peHint" in q):
            got[c] = q

    for c, q in frame.get("quotes", {}).items():
        add(c, q)
    for code, raw in db.execute(
        "SELECT code,data FROM quotes WHERE time BETWEEN ? AND ?", (day + " 15:00:00", day + " 23:59:59")
    ):
        add(code, obj(raw))
    for code, tick in db.execute(
        "SELECT code,stamp FROM conflicts42 WHERE stamp BETWEEN ? AND ?", (day, day + " 23:59:59")
    ):
        if code in got and got[code]["time"] == tick:
            conflict.add(code)
    conflict.update(c for c, q in got.items() if q.get("priceConflict"))
    for code in conflict:
        got.pop(code, None)
    clean, checks = observations50.reconcile(db, day, got, conflict)
    if conflict:
        # Conflicts with no previous observation still explain an absent symbol.
        checks["conflictCodes"] = sorted(conflict)
    return clean, checks


def score_order(q):
    return (abs(market50.pct(q) - 1.5) * 0.08 - min(q["amount"] / 1e10, 1), -q["amount"], q["code"])


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and abs(value) <= 1e17


def _day(value):
    try:
        return date.fromisoformat(value).isoformat() == value
    except (TypeError, ValueError):
        return False


def read(path):
    return closing(sql41.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=4))


def obj(raw):
    try:
        row = json.loads(raw)
        return row if isinstance(row, dict) else {}
    except (TypeError, ValueError, RecursionError):
        return {}


def _suffix(db, code, until, limit):
    return db.execute(
        """SELECT date,data FROM bars WHERE code=? AND finalized=1 AND date<=?
           ORDER BY date DESC LIMIT ?""",
        (code, until, limit),
    )


def history_page(db, ordered, start, until, limit=61):
    """One short read snapshot for a page of indexed suffixes. Decode after unlocking."""
    # Respect a caller's existing transaction. Never hold a read lock while
    # processing the whole market, contacting a feed or waiting on another thread.
    with nullcontext() if db.in_transaction else db:
        if not db.in_transaction:
            db.execute("BEGIN")
        observed = observations50.series_batch(db, ordered, start, until)
        bars = {c: _suffix(db, c, until, limit).fetchall() for c in ordered}
    return {
        c: _history(db, c, until, limit, bars[c], public=False, observed=observed[c]) for c in ordered
    }


def history(db, code, until, limit=61, *, public=False, observed=None):
    """Read only the required suffix, dropping provisional, suspended and malformed bars."""
    return _history(
        db, code, until, limit, _suffix(db, code, until, limit), public=public, observed=observed
    )


def _history(db, code, until, limit, rows, *, public, observed):
    out = []
    for day, raw in rows:
        b = obj(raw)
        if (
            b.get("date") == day
            and _day(day)
            and not b.get("suspended")
            and not b.get("adjusted")
            and price_rules.positive(b.get("volume"))
            and price_rules.positive(b.get("close"))
            and (not public or b.get("source") in sources17.NAMES)
        ):
            out.append(b)
    return observations50.combine(db, code, until, limit, out, observed=observed)


def chart_data(rows, day):
    """Require a contiguous window through day. No forward filling across suspensions."""
    expected = day
    usable = []
    for b in reversed(rows):
        if b["date"] > expected:
            continue
        if (
            b["date"] != expected
            or not b.get("finalized", True)
            or b.get("suspended")
            or not price_rules.positive(b.get("volume"))
            or not price_rules.positive(b.get("close"))
        ):
            break
        if (
            usable
            and usable[-1].get("prev") is not None
            and (not (cents := price_rules.price_fen(usable[-1]["prev"])) or cents != price_rules.price_fen(b["close"]))
        ):
            break
        usable.append(b)
        if b.get("exRight") or len(usable) >= 61:
            break
        expected = price_rules.previous_session_iso(expected)
    if not usable:
        return {}
    last = usable[0]
    price = last["close"]
    out = dict(seriesDay=last["date"], seriesClose=last["close"], depth=len(usable))
    for n in (5, 10, 20, 60):
        if len(usable) >= n:
            out[f"ma{n}"] = round(sum(x["close"] for x in usable[:n]) / n, 3)
        if len(usable) > n:
            base = usable[n]["close"]
            out[f"pct{n}"] = round((price / base - 1) * 100, 2)
    if len(usable) >= 6:
        out["volRatio"] = round(5 * last["volume"] / sum(x["volume"] for x in usable[1:6]), 3)
    if len(usable) >= 60:
        out["drawdown60"] = round((price / max(x["close"] for x in usable[:60]) - 1) * 100, 2)
    return out


def financials(db, codes, t, *, public=False, close_only=False):
    """Restrict to statements already observed and published, and to dated valuations."""
    latest = {}
    day = asof(t)
    disclosure_day = day if close_only else str(t.date())
    for section in range(0, len(codes), 350):
        chunk = codes[section : section + 350]
        sql = f"""SELECT code,kind,period,data FROM finance28
                  WHERE code IN ({",".join("?" for _ in chunk)}) AND kind IN ('value','report')
                  AND observed<=? AND period<=? AND (notice IS NULL OR notice<=?)
                  ORDER BY period DESC"""
        for c, kind, d, raw in db.execute(sql, (*chunk, stamp(t), day, disclosure_day)):
            if kind in latest.get(c, {}):
                continue
            r = obj(raw)
            if (
                r.get("code") != c
                or r.get("kind") != kind
                or r.get("period") != d
                or not _day(d)
                or (r.get("noticeAt") or "") > stamp(t)
                or (public and r.get("source") != "东方财富")
                or kind == "report"
                and (not _day(r.get("notice")) or r["notice"] > disclosure_day)
            ):
                continue
            latest.setdefault(c, {})[kind] = r
    return latest


def flows(db, codes, until, *, public=False):
    out = {}
    codes = tuple(codes)
    for offset in range(0, len(codes), 350):
        chunk = codes[offset : offset + 350]
        marks = ",".join("?" for _ in chunk)
        rows = db.execute(
            f"""SELECT code,data,imported FROM funds28 WHERE kind='stock'
                AND code IN ({marks}) AND day=? AND reason=''""",
            (*chunk, until),
        ).fetchall()
        for c, raw, imported in rows:
            r = obj(raw)
            if (
                r.get("code") == c
                and r.get("day") == until
                and number(r.get("main"))
                and (not public or (not imported and r.get("source") == "东方财富"))
            ):
                out[c] = r
    # The query can return primary-key order. Keep the caller's candidate order.
    return {c: out[c] for c in codes if c in out}


# The report currency is CNY. The model sees amounts in 100 million yuan.
DISCLOSURE_UNITS = {
    "revenueYi": "累计营业总收入（亿元）",
    "parentProfitYi": "累计归母净利润（亿元）",
    "coreProfitYi": "累计扣非归母净利润（亿元）",
    "coreGrowth": "扣非归母净利润同比（%）",
    "basicEps": "基本每股收益（元）",
    "bookPerShare": "期末每股净资产（元）",
}


def merge_finance(extras, data, t):
    for code, group in data.items():
        if code not in extras:
            continue
        row = extras[code]
        for kind, fields, when in (
            ("report", ("roe", "profitGrowth", "debt", "margin", "revenueGrowth"), "reportDay"),
            ("value", ("pe", "pb"), "valuationDay"),
        ):
            r = group.get(kind)
            if not r or not _day(r.get("period")):
                continue
            if kind == "report" and (
                not quality30.report_target(t.date()) <= r["period"] <= asof(t)
                or not _day(r.get("notice"))
                or not r["period"] <= r["notice"] <= str(t.date())
                or (r.get("noticeAt") or "") > stamp(t)
            ):
                continue
            if kind == "value" and r["period"] != asof(t):
                continue
            if row.get(when, "") > r["period"]:
                continue
            nums = {k: round(r[k], 3) for k in fields if number(r.get(k))}
            if kind == "report":
                if row.get(when) == r["period"] and row.get("reportPublished", "") > r["notice"]:
                    continue
                if number(r.get("cashflow")):
                    nums["operatingCashYi"] = round(r["cashflow"] / 1e8, 4)
                for key, value in statements28.supplement(r).items():
                    if key in statements28.REPORT_AMOUNTS:
                        nums[key + "Yi"] = round(value / 1e8, 10)
                    else:
                        nums[key] = round(value, 6)
                # Never carry a missing amount or ratio across revisions.
                for k in (*fields, "operatingCashYi", *DISCLOSURE_UNITS, when, "reportPublished"):
                    row.pop(k, None)
            if nums:
                if kind == "report":
                    row["reportPublished"] = r["notice"]
                row.update(nums, **{when: r["period"]})


def cloud_inputs(path, codes, t, token):
    """No user watch lists, CSV text, notes, personal account data or event bodies."""
    day = asof(t)
    result = {}
    with read(path) as db:
        finance = financials(db, codes, t, public=True)
        flow = flows(db, codes, day, public=True)
        for c in codes:
            check(token)
            result[c] = chart_data(history(db, c, day, public=True), day)
            if c in flow:
                result[c].update(flow50.evidence(flow[c], c, day))
        merge_finance(result, finance, t)
        value50.add_peers(db, t, finance, result)
    return result


REPORT_BATCH = 40


class Truncated(ValueError):
    """Do not accept only some of the filing revisions for the requested symbols."""


def latest_reports(codes, t):
    """One small read-only public request for shortlisted names. Never substitute missing dates."""
    return period_reports(codes, quality30.report_target(t.date()))


def period_reports(codes, period):
    if not codes or len(codes) > REPORT_BATCH or not all(stock(c) for c in codes):
        raise ValueError("请核对财报批次和股票代码")
    if not _day(period) or period[5:] not in statements28.PERIOD_ENDS:
        raise ValueError("请使用完整报告期")
    symbols = ",".join(f'"{c}"' for c in codes)
    query = f"""(REPORT_DATE='{period}')(SECURITY_CODE in ({symbols}))"""
    columns = [
        "SECURITY_CODE",
        "SECURITY_NAME_ABBR",
        "REPORT_DATE",
        "NOTICE_DATE",
        "CURRENCY",
        *[field[1] for field in statements28.FIELDS["report"].values()],
        *[field[1] for field in statements28.REPORT_EXTRA.values()],
    ]
    params = dict(
        reportName=statements28.REPORTS["report"][0],
        sortColumns="SECURITY_CODE",
        sortTypes=1,
        columns=",".join(columns),
        pageSize=min(REPORT_BATCH, len(codes) * 2),
        pageNumber=1,
        filter=query,
        source="WEB",
        client="WEB",
    )
    response = json.loads(feeds.get_text(statements28.URL + urlencode(params)))
    if (
        not isinstance(response, dict)
        or not response.get("success")
        or not isinstance(response.get("result"), dict)
    ):
        return []
    rows = response["result"].get("data")
    if not isinstance(rows, list) or len(rows) > params["pageSize"]:
        return []
    expected = response["result"].get("count", len(rows))
    if type(expected) is not int or expected != len(rows):
        raise Truncated("本页没有列出所有披露版本")
    now = stamp(timing.now())
    reports = []
    for row in rows:
        try:
            parsed = statements28._public("report", row, now)
        except (ValueError, TypeError, KeyError, AttributeError, IndexError):
            continue
        if parsed["code"] in codes and parsed["period"] == period and parsed.get("notice"):
            reports.append(parsed)
    return statements28.versions(reports)


class Reports(dict):
    limited = False


def enrich(codes, t, token, *, group=20, progress=lambda msg: None, halt_on_limit=False):
    """Avoid unbounded retries when a provider declines group queries."""
    reports = Reports()
    misses = 0
    for i in range(0, len(codes), group):
        check(token)
        if i and token.wait(0.60):
            raise InterruptedError
        batch = codes[i : i + group]
        progress(f"公开财报 · {min(i + group, len(codes))} / {len(codes)}")
        try:
            rows = latest_reports(batch, t)
        except Truncated:
            if len(batch) <= 20:
                rows = []
            else:
                # Only split a verified pagination overflow, never retry a rate limit here.
                check(token)
                if token.wait(0.60):
                    raise InterruptedError
                smaller = enrich(
                    batch, t, token, group=20, progress=progress, halt_on_limit=halt_on_limit
                )
                rows = list(smaller.values())
                reports.limited = getattr(smaller, "limited", False)
        except feeds.FeedError as exc:
            if any(k in str(exc) for k in ("HTTP 401", "HTTP 403", "HTTP 429", "HTTP 503")):
                reports.limited = True
                if halt_on_limit:
                    raise
                progress("财报接口请求受限，保留已核验字段")
                break
            rows = []
        except (ValueError, KeyError, TypeError, OSError):
            rows = []
        check(token)
        for row in rows:
            reports[row["code"]] = row
        misses = 0 if rows else misses + 1
        if misses >= 2 or reports.limited:
            reports.limited = True
            break
    return reports


def latest(db, day, known):
    """Merge daily cached public data for browsing without modifying a watch list or the bars table."""
    merged = dict(known)
    for c, raw in db.execute("SELECT code,data FROM quotes WHERE time>=?", (day,)):
        q = obj(raw)
        if (
            q.get("code") == c
            and market50.valid(q)
            and q.get("time", "") > merged.get(c, {}).get("time", "")
        ):
            merged[c] = q
    return merged
