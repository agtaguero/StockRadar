"""Per-symbol corporate actions and a read-only, price-only chart projection."""

import csv
import io
import json
import math
import re
from bisect import bisect_right
from datetime import date

from radar.base import quote_fields
from radar.base import sessions as trading
from radar.base.timing import now
from radar.market import quotes as feeds

OPERATIONS = {"adjust17", "importActions17", "deleteAction17"}
_FIELDS = ["kind", "date", "cash", "bonus", "transfer", "resume", "source"]
_KINDS = {"分红送转", "上市", "停牌"}
_LABEL = {"factors": "复权因子", "bonus": "分红送转", "listing": "上市日期"}


def setup(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS adjust_online17(
            code TEXT, kind TEXT, fetched TEXT NOT NULL, data TEXT NOT NULL,
            PRIMARY KEY(code,kind))""")
        db.execute("""CREATE TABLE IF NOT EXISTS actions17(
            code TEXT, kind TEXT, day TEXT, data TEXT NOT NULL,
            PRIMARY KEY(code,kind,day))""")


def _symbol(code):
    if not isinstance(code, str) or not re.fullmatch("[0-9]{6}", code):
        raise ValueError("仅支持六位 A 股代码")
    return quote_fields.symbol(code)


def _date(day):
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
        raise ValueError("日期须为 YYYY-MM-DD")
    if date.fromisoformat(day).year < 1990:
        raise ValueError("日期早于 A 股市场")
    return day


def _number(value, limit=100000):
    if isinstance(value, bool) or not 0 <= float(value) <= limit:
        raise ValueError("数值超出范围")
    return float(value)


def parse_factors(text, code):
    """Parse the named JSON literal as data. Never run feed JavaScript."""
    match = re.match(r"\s*var\s+" + _symbol(code) + r"hfq\s*=\s*", text)
    if not match:
        raise ValueError("复权数据代码不符")
    payload, _ = json.JSONDecoder().raw_decode(text, match.end())
    rows = payload["data"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 2000 or payload["total"] != len(rows):
        raise ValueError("复权因子条数异常")
    factors = {}
    for row in rows:
        if row["d"] == "1900-01-01":
            continue
        day = _date(row["d"])
        factor = _number(row["f"], 1e8)
        if not factor or day in factors:
            raise ValueError("复权因子无效或重复")
        factors[day] = factor
    if not factors or factors[min(factors)] != 1:
        raise ValueError("缺少后复权基准")
    return dict(sorted(factors.items()))


def _profile(text, code):
    if f"({code})公司资料" not in text:
        raise ValueError("公司资料代码不符")
    found = re.search(r"上市日期[：:]?</td>.{0,260}?(\d{4}-\d\d-\d\d)</", text, re.S)
    if not found:
        raise ValueError("上市日期缺失")
    return [dict(kind="上市", date=_date(found[1]), source="新浪财经 · 公司资料")]


def _dividends(text, code):
    if f"({code})分红配股" not in text:
        raise ValueError("分红资料代码不符")
    table = text.split('id="sharebonus_1"', 1)[1].split("</table>", 1)[0]
    if not all(field in table for field in ("每10股", "送股", "转增", "派息", "除权除息日", "</tbody>")):
        raise ValueError("分红表头异常")
    rows = []
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table, re.S):
        values = [v.strip() for v in re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S)]
        if len(values) < 7 or values[4] != "实施" or values[5] == "--":
            continue
        bonus, transfer, cash = map(_number, values[1:4])
        if bonus + transfer + cash:
            rows.append(
                dict(
                    kind="分红送转",
                    date=_date(values[5]),
                    cash=cash,
                    bonus=bonus,
                    transfer=transfer,
                    register=values[6],
                    notice=values[0] if re.fullmatch(r"\d{4}-\d\d-\d\d", values[0]) else "",
                    source="新浪财经 · 分红配股",
                )
            )
    if not rows or len(rows) > 1000:
        raise ValueError("无可核验的已实施方案")
    return rows


def fetch(code):
    """Worker only. Each successful feed can be cached independently."""
    symbol = _symbol(code)
    root = "https://vip.stock.finance.sina.com.cn/corp/go.php/"
    pages = {
        "factors": (f"https://finance.sina.com.cn/realstock/company/{symbol}/hfq.js", parse_factors),
        "bonus": (f"{root}vISSUE_ShareBonus/stockid/{code}.phtml", _dividends),
        "listing": (f"{root}vCI_CorpInfo/stockid/{code}.phtml", _profile),
    }
    data, errors = {}, []
    for kind, (url, parse) in pages.items():
        try:
            data[kind] = parse(feeds.get_text(url), code)
        except (feeds.FeedError, ValueError, TypeError, IndexError, KeyError, OverflowError) as exc:
            errors.append(_LABEL[kind] + "未更新（" + str(exc)[:80] + "）")
    if not data:
        raise feeds.FeedError("新浪财经获取失败，保留已有记录。" + "；".join(errors))
    return dict(code=code, fetched=now().isoformat(" ", "seconds"), data=data, errors=errors)


def save_online(db, result):
    code = result["code"]
    _symbol(code)
    updated = []
    with db:
        for key, rows in result["data"].items():
            if not rows or key not in _LABEL:
                raise ValueError("线上数据异常")
            db.execute(
                "INSERT OR REPLACE INTO adjust_online17 VALUES(?,?,?,?)",
                (code, key, result["fetched"], json.dumps(rows, allow_nan=False, ensure_ascii=False)),
            )
            updated.append(_LABEL[key])
    return f"{code} 新浪财经已更新" + "、".join(updated) + "。" + "；".join(result["errors"])


def _manual(row):
    kind, day = row["kind"], _date(row["date"])
    if kind not in _KINDS or not 1 <= len(row["source"]) <= 80:
        raise ValueError("类别无效或缺少来源（最多 80 字）")
    if any(ord(ch) < 32 for ch in row["source"]):
        raise ValueError("来源请填写单行文字")
    action = dict(kind=kind, date=day, source=row["source"], manual=True)
    values = {key: _number(row[key] or 0) for key in ("cash", "bonus", "transfer")}
    if kind == "分红送转":
        if not sum(values.values()) or not trading.is_session(date.fromisoformat(day)):
            raise ValueError("须填除权除息交易日和至少一项非零分配")
        action.update(values)
    elif sum(values.values()):
        raise ValueError("上市和停牌记录不可附带分配值")
    if row["resume"]:
        if kind != "停牌" or _date(row["resume"]) <= day:
            raise ValueError("复牌日须晚于停牌日")
        action["resume"] = row["resume"]
    return action


def import_actions(db, code, text):
    _symbol(code)
    if not isinstance(text, str) or not 0 < len(text) <= 128000:
        raise ValueError("请提供 1 至 128000 字符的 CSV")
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    if next(reader, None) != _FIELDS:
        raise ValueError("表头应为 " + ",".join(_FIELDS))
    batch = {}
    for n, row in enumerate(reader, 2):
        if not row:
            continue
        if len(row) != len(_FIELDS) or n > 501:
            raise ValueError(f"第 {n} 行须为七列，单次最多 500 条")
        try:
            action = _manual(dict(zip(_FIELDS, (s.strip() for s in row))))
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"第 {n} 行：{exc}") from exc
        key = (action["kind"], action["date"] if action["kind"] != "上市" else "")
        if key in batch:
            raise ValueError(f"第 {n} 行记录重复")
        batch[key] = action
    if not batch:
        raise ValueError("请填写记录")
    with db:
        db.executemany(
            "INSERT OR REPLACE INTO actions17 VALUES(?,?,?,?)",
            [(code, k, day, json.dumps(a, ensure_ascii=False)) for (k, day), a in batch.items()],
        )
    return len(batch)


def records(db, code):
    _symbol(code)
    data, stamps = {}, {}
    for key, stamp, body in db.execute(
        "SELECT kind,fetched,data FROM adjust_online17 WHERE code=?", (code,)
    ):
        data[key] = json.loads(body)
        stamps[key] = stamp
    items = [json.loads(r[0]) for r in db.execute("SELECT data FROM actions17 WHERE code=?", (code,))]
    items.extend(data.get("listing", []))
    items.extend(data.get("bonus", []))
    items.sort(key=lambda a: a["date"], reverse=True)
    return dict(events=items, factors=data.get("factors", {}), fetched=stamps)


def project(bars, factors, events, mode):
    """Apply supplied cumulative factors only to a copy of OHLC; derive missing jumps locally."""
    if mode not in {"qfq", "hfq"} or not bars:
        raise ValueError("请先加载个股日线，再选择前复权或后复权")
    first, last = bars[0]["date"], bars[-1]["date"]
    steps = {d: f for d, f in sorted(factors.items()) if d <= last}
    if steps and min(steps) > first:
        raise ValueError("因子起点晚于日线起点，无法完整复权")
    closes = {b["date"]: b["close"] for b in bars if b.get("finalized", True)}
    extra = {}
    for a in events:
        day = a["date"]
        if a["kind"] != "分红送转" or not first < day <= last or day in steps or day in extra:
            continue
        previous = str(trading.previous_session(date.fromisoformat(day)))
        price = closes.get(previous)
        if not price or price <= a["cash"] / 10:
            raise ValueError(f"{day} 缺少有效前收盘，无法推算除权因子")
        extra[day] = (1 + (a["bonus"] + a["transfer"]) / 10) / (1 - a["cash"] / 10 / price)
    if not steps and not extra:
        raise ValueError("暂无可用因子，请同步或补录区间内的分红送转")
    days = sorted(steps.keys() | extra.keys())
    scale, base, local = [], 1, 1
    for day in days:
        base = steps.get(day, base)
        local *= extra.get(day, 1)
        if not 0 < base * local < 1e12:
            raise ValueError("复权倍率异常，请核对记录")
        scale.append(base * local)
    anchor = scale[-1] if mode == "qfq" else 1
    result = []
    for row in bars:
        i = bisect_right(days, row["date"]) - 1
        ratio = (scale[i] if i >= 0 else 1) / anchor
        prices = {key: float(row[key]) * ratio for key in ("open", "close", "high", "low")}
        if not all(math.isfinite(p) and p > 0 for p in prices.values()):
            raise ValueError("日线价格异常")
        result.append(dict(row, **prices))
    return dict(
        bars=result, estimated=list(extra), anchor=last if mode == "qfq" else min(steps, default=first)
    )


def request(core, op, x):
    code = x["code"]
    _symbol(code)
    if code not in core.q:
        raise ValueError("请先加载该股票")
    if op == "importActions17":
        count = core.db.run(import_actions, code, x["csv"])
        return dict(message=f"{code} 已保存 {count} 条本地记录")
    if op == "deleteAction17":
        kind, day = x["kind"], _date(x["date"])
        with core.db.writing() as db:
            db.execute(
                "DELETE FROM actions17 WHERE code=? AND kind=? AND day=?",
                (code, kind, "" if kind == "上市" else day),
            )
        return dict(message="已移除本地记录")
    if op != "adjust17":
        raise ValueError("未知请求")
    info = core.db.read(records, code)
    mode = x.get("mode", "raw")
    if mode != "raw":
        info.update(project(core.detail(code)["bars"], info["factors"], info["events"], mode))
    return info
