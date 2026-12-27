"""One requested stock page. Only validated article identifiers and text reach local storage."""

import hashlib
import html
import re
from datetime import datetime

from radar.base import quote_fields, timing
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from radar.market import statements as statements28

URL = "https://vip.stock.finance.sina.com.cn/corp/go.php/vCB_AllNewsStock/symbol/{}.phtml"
LIMIT = 40
TITLE = re.compile(r"<title>([^<>\r\n]{1,64})\(([0-9]{6})\)个股资讯_新浪财经_新浪网</title>")
SYMBOL = re.compile(r'\bvar page_symbol\s*=\s*"([a-z]{2}[0-9]{6})"\s*;')
RECORD = re.compile(
    r"""([0-9]{4}-[0-9]{2}-[0-9]{2})\s+([0-9]{2}:[0-9]{2})\s+"""
    r"""<a target=['"]_blank['"] href=['"](https://[a-z0-9./_-]{1,180})['"]>([^<>]{1,660})</a>"""
)
# Strict article paths only. Never open a supplied URL, a redirector, a query or an arbitrary host.
ARTICLES = {
    "finance": (
        "finance.sina.com.cn/",
        re.compile(r"(?:[a-z0-9_-]{1,24}/){1,5}([0-9]{4}-[0-9]{2}-[0-9]{2})/doc-[a-z0-9]{8,30}\.shtml"),
    ),
    "cj": ("cj.sina.cn/articles/view/", re.compile(r"[0-9]{4,14}/[a-z0-9]{7,32}")),
    "t": ("t.cj.sina.cn/articles/view/", re.compile(r"[0-9]{4,14}/[a-z0-9]{7,32}")),
    "c": ("c.sina.com.cn/article/", re.compile(r"[0-9]{4,14}/[a-z0-9]{7,32}")),
    "brief": ("wap.cj.sina.cn/pc/7x24/", re.compile(r"[0-9]{5,14}")),
}


def _text(value, limit):
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    return text if text.isprintable() and len(text) <= limit and not set(text).intersection("<>") else ""


def _valid(instant, end, *, minute=False):
    if not isinstance(instant, str) or len(instant) != (16 if minute else 19):
        return False
    try:
        tick = datetime.fromisoformat(instant)
        return not tick.tzinfo and tick <= end and market50.stamp(tick).startswith(instant)
    except ValueError:
        return False


def _article(site, key, at):
    if not isinstance(site, str) or site not in ARTICLES or not isinstance(key, str):
        return ""
    base, rule = ARTICLES[site]
    found = rule.fullmatch(key)
    if not found or site == "finance" and found[1] != at[:10]:
        return ""
    return "https://" + base + key


def parse(code, page, t):
    c = statements28.code_of(code)
    names = TITLE.findall(page)
    marker = '<div class="datelist"><ul>'
    if len(names) != 1 or names[0][1] != c or SYMBOL.findall(page) != [quote_fields.symbol(c)]:
        raise ValueError("资讯的证券标识不符")
    name = _text(html.unescape(names[0][0]), 32)
    if not name or page.count(marker) != 1:
        raise ValueError("无法核对资讯列表")
    block, end, _ = page.partition(marker)[2].partition("</ul>")
    if not end or len(block) > 60000:
        raise ValueError("资讯列表大小异常")
    rows = []
    for line in re.split(r"<br\s*/?>", block.replace("&nbsp;", " ")):
        found = RECORD.fullmatch(line.strip())
        if not found:
            continue
        day, hhmm, link, raw = found.groups()
        at, title = f"{day} {hhmm}", _text(html.unescape(raw), 270)
        if not title or not _valid(at, t, minute=True):
            continue
        for site, (base, _) in ARTICLES.items():
            key = link.removeprefix("https://" + base)
            if _article(site, key, at) == link:
                rows.append(dict(title=title, at=at, site=site, key=key))
                break
    if block.strip() and not rows:
        raise ValueError("无可核对的资讯")
    value = dict(code=c, name=name, time=market50.stamp(t), rows=rows)
    return _clean(value, c, t)


def fetch(code):
    c = statements28.code_of(code)
    page = feeds.get_text(URL.format(quote_fields.symbol(c)))
    return parse(c, page, timing.now())


def _clean(value, code, t):
    if not isinstance(value, dict) or value.get("code") != code or not _valid(value.get("time"), t):
        return {}
    observed = datetime.fromisoformat(value["time"])
    rows, name = value.get("rows"), _text(value.get("name"), 32)
    if not name or not isinstance(rows, list) or len(rows) > 80:
        return {}
    items = []
    for r in rows:
        if not isinstance(r, dict) or not _valid(r.get("at"), observed, minute=True):
            continue
        title = _text(r.get("title"), 270)
        if title and _article(r.get("site"), r.get("key"), r["at"]):
            items.append(dict(at=r["at"], title=title, site=r["site"], key=r["key"]))
    if rows and not items:
        return {}
    seen = set()
    unique = []
    for r in sorted(items, key=lambda r: r["at"], reverse=True):
        marker = r["site"], r["key"]
        if marker not in seen and r["title"] not in seen:
            unique.append(r)
            seen.update((marker, r["title"]))
    return dict(code=code, time=value["time"], name=name, rows=unique[:LIMIT])


def load(db, code, t):
    return _clean(market50.stored(db, "press:" + code), code, t)


def save(db, code, data):
    t = timing.now()
    data = _clean(data, code, t)
    if not data:
        raise ValueError("资讯资料无法核对")
    previous = load(db, code, t)
    if previous.get("time", "") > data["time"]:
        return "已有更新的资讯"
    if previous.get("rows") and not data["rows"]:
        return "未取得资讯，保留上次结果"
    market50.save(db, "press:" + code, data)
    return f"近 {len(data['rows'])} 条" if data["rows"] else "未检索到资讯"


def _ref(code, r):
    digest = market50.dump([code, r["site"], r["key"], r["at"], r["title"]])
    return hashlib.sha256(digest.encode()).hexdigest()[:24]


def view(db, code, t):
    data = load(db, code, t)
    if not data:
        return {}
    name = data["name"]
    return dict(
        data,
        rows=[
            dict(title=r["title"], at=r["at"], mentions=name in r["title"], ref=_ref(code, r))
            for r in data["rows"]
        ],
    )


def select(core, code, ref, *, material=False):
    code = statements28.code_of(code)
    if core.mode == "live" and isinstance(ref, str) and re.fullmatch("[0-9a-f]{24}", ref):
        for r in load(core.db.connection, code, timing.now()).get("rows", []):
            if _ref(code, r) == ref:
                if material:
                    return dict(
                        kind="新闻",
                        title=r["title"],
                        date=r["at"][:10],
                        source=f"新浪财经个股资讯 · {r['at']} · 仅标题 · {r['key'][-40:]}",
                        code=code,
                        body="",
                        sample=False,
                    )
                return _article(r["site"], r["key"], r["at"])
    raise ValueError("找不到这条资讯，列表可能已更新。请重新选择")
