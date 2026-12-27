"""One pricing date and one disclosed industry classification at a time."""

import json
import math
import re
from collections import defaultdict
from statistics import median
from urllib.parse import urlencode

from radar.base import timing
from radar.market import quotes as feeds
from radar.market import statements as statements28
from radar.market.snapshots import MAX_LIST, asof, check, stamp, stock

PAGE = 500
SMALL = 40
PROVIDER = "东方财富"
FIELDS = "SECURITY_CODE,SECURITY_NAME_ABBR,TRADE_DATE,BOARD_CODE,PE_TTM,PB_MRQ,BOARD_NAME"


def _read(day, page, only):
    query = f"(TRADE_DATE='{day}')"
    if only:
        names = ",".join(f'"{x}"' for x in sorted(only))
        query += f"(SECURITY_CODE in ({names}))"
    params = dict(
        reportName=statements28.REPORTS["value"][0],
        columns=FIELDS,
        sortColumns="SECURITY_CODE",
        sortTypes=1,
        pageSize=PAGE,
        pageNumber=page,
        filter=query,
        source="WEB",
        client="WEB",
    )
    obj = json.loads(feeds.get_text(statements28.URL + urlencode(params)))
    if (
        not isinstance(obj, dict)
        or obj.get("success") is not True
        or not isinstance(obj.get("result"), dict)
    ):
        raise ValueError("估值表暂时不可用")
    return obj["result"]


def fetch(day, codes, token, post):
    """Validate the entire pagination chain before handing any values to the database owner."""
    allowed = {c for c in codes if stock(c)}
    if not allowed:
        return {}
    only = allowed if len(allowed) <= SMALL else None
    total, prev, page = None, "", 1
    values, sectors, names = {}, {}, {}
    while True:
        check(token)
        if page > 1 and token.wait(0.85):
            raise InterruptedError
        result = _read(day, page, only)
        check(token)
        t = timing.now()
        if day != asof(t):
            raise ValueError("已跨收盘日，请重新核对估值")
        n, pages, items = result.get("count"), result.get("pages"), result.get("data")
        if (
            type(n) is not int
            or not 1 <= n <= MAX_LIST
            or type(pages) is not int
            or pages != math.ceil(n / PAGE)
            or (total is not None and n != total)
            or only
            and n > len(only)
            or not isinstance(items, list)
            or len(items) != min(PAGE, n - (page - 1) * PAGE)
        ):
            raise ValueError("估值分页或记录数有变，已保留原资料")
        total = n
        seen = stamp(t)
        for raw in items:
            c = raw.get("SECURITY_CODE") if isinstance(raw, dict) else None
            if (
                not isinstance(c, str)
                or not re.fullmatch(r"[0-9]{6}", c)
                or c <= prev
                or only
                and c not in only
                or raw.get("TRADE_DATE") not in (day, day + " 00:00:00")
            ):
                raise ValueError("估值表存在重复、错序或异日记录")
            prev = c
            if c not in allowed:
                continue
            board = raw.get("BOARD_CODE")
            if not isinstance(board, str) or not re.fullmatch(r"[0-9]{1,12}", board):
                continue
            try:
                row = statements28._public("value", raw, seen)
            except (ValueError, KeyError, TypeError, AttributeError, IndexError):
                continue
            sector = row.get("industry")
            if not sector:
                continue
            if sectors.setdefault(board, sector) != sector or names.setdefault(sector, board) != board:
                raise ValueError("同行业代码或名称有冲突，暂不合并")
            values[c] = row
        post("progress", f"核对 {day} 估值 · 第 {page} / {pages} 页 · 有效 {len(values):,} 只")
        if page >= pages:
            return values
        page += 1


def industry_rows(db, period, cutoff, provider, industry=None):
    """One scan per cloud decision batch, one category per local stock view."""
    where = ""
    args = [period, cutoff, provider]
    if industry is not None:
        where = " AND json_extract(data,'$.industry')=?"
        args.append(industry)
    rows = db.execute(
        """SELECT code,data FROM finance28
        WHERE kind='value' AND period=? AND observed<=? AND json_valid(data)
          AND json_extract(data,'$.source')=?"""
        + where,
        args,
    )
    for c, data in rows:
        r = json.loads(data)
        if (
            isinstance(r, dict)
            and r.get("period") == period
            and r.get("code") == c
            and r.get("source") == provider
            and r.get("kind") == "value"
            and stock(c)
            and isinstance(r.get("industry"), str)
            and r["industry"]
        ):
            yield r


def comparison(value, rows):
    """Use positive multiples only. Ties count half toward a relative rank."""
    others = [
        r
        for r in rows
        if r["code"] != value["code"]
        and r["period"] == value["period"]
        and r["industry"] == value["industry"]
        and r["source"] == value["source"]
    ]
    info = dict(count=len(others), examples=sorted(others, key=lambda r: r["code"])[:8], rank={})
    for key in ("pe", "pb"):
        vals = [x for r in others if type(x := r.get(key)) in (int, float) and 0 < x <= 1e16]
        n = len(vals)
        info[key] = dict(n=n, median=median(vals) if vals else None)
        v = value.get(key)
        if n >= 3 and type(v) in (float, int) and 0 < v <= 1e16:
            info["rank"][key] = round(
                100 * sum(1 if x < v else 0.5 if x == v else 0 for x in vals) / n, 1
            )
    return info


def add_peers(db, t, finance, result):
    day = asof(t)
    wanted = {
        c: v
        for c, group in finance.items()
        if (v := group.get("value"))
        and v.get("industry")
        and v.get("source") == PROVIDER
        and v["period"] == day
    }
    if not wanted:
        return
    groups = defaultdict(list)
    for r in industry_rows(db, day, stamp(t), PROVIDER):
        groups[r["industry"]].append(r)
    for c, v in wanted.items():
        peers = comparison(v, groups[v["industry"]])
        for key in ("pe", "pb"):
            if key in peers["rank"]:
                result[c].update(
                    {
                        key + "PeerCount": peers[key]["n"],
                        key + "PeerMedian": round(peers[key]["median"], 3),
                        key + "Percentile": peers["rank"][key],
                    }
                )
