"""Public announcements. Links are reconstructed locally. Cloud inputs are counters only."""

import re
from datetime import datetime, timedelta

from radar.base import timing
from radar.market import snapshots as market50
from radar.market import statements as statements28
from radar.market.snapshots import stamp

REFERENCE = re.compile(r"东方财富 · (AN[0-9]{12,25})")
CAUTION = re.compile(r"风险提示|行政处罚|立案调查|问询函|监管函|监管措施|停牌|退市|诉讼|责令改正|警示函")
RESULTS = re.compile(r"业绩预告|业绩快报|年度报告|季度报告|半年报|一季报|三季报|年报摘要")


def reference(code, r, clock):
    if not isinstance(r, dict) or r.get("code") != code or not isinstance(r.get("title"), str):
        return ""
    match = REFERENCE.fullmatch(str(r.get("source")))
    try:
        at = r.get("at") or r["date"] + " 00:00:00"
        tick = datetime.fromisoformat(at)
        if tick.tzinfo or stamp(tick) != at or tick > clock:
            return ""
        return match[1] if match else ""
    except (KeyError, TypeError, ValueError):
        return ""


def link(core, code, ref, doc):
    code = statements28.code_of(code)
    if (
        core.mode != "live"
        or not isinstance(ref, str)
        or not re.fullmatch(r"AN[0-9]{12,25}", ref)
        or doc not in ("detail", "pdf")
    ):
        raise ValueError("请选择联网资料中已核对的公告")
    news = market50.stored(core.db.connection, "news:" + code)
    if news.get("code") == code:
        now = timing.now()
        for item in news.get("rows", [])[:10]:
            if reference(code, item, now) == ref:
                if doc == "pdf":
                    return f"https://pdf.dfcfw.com/pdf/H2_{ref}_1.pdf"
                return f"https://data.eastmoney.com/notices/detail/{code}/{ref}.html"
    raise ValueError("未找到这份公告，可能已滚动更新。请刷新后重试")


def display(news, code, t):
    if news.get("code") != code:
        return {}
    return dict(
        news,
        rows=[
            dict(r, ref=reference(code, r, t))
            for r in news.get("rows", [])[:10]
            if isinstance(r, dict) and r.get("code") == code
        ],
    )


def summarize(news, code, t):
    """Count a recent, deduplicated sample. Absence of a response never implies zero events."""
    if not isinstance(news, dict) or news.get("code") != code:
        return {}
    try:
        viewed = datetime.fromisoformat(news["time"])
        if (
            viewed.tzinfo
            or stamp(viewed) != news["time"]
            or not timedelta(0) <= t - viewed <= timedelta(hours=4)
        ):
            return {}
    except (KeyError, TypeError, ValueError):
        return {}
    cutoff = str(viewed.date() - timedelta(days=6))
    titles = {}
    verified = set()
    for item in news.get("rows", [])[:10]:
        ref = reference(code, item, viewed)
        if not ref:
            continue
        verified.add(ref)
        if (item.get("at") or item["date"])[:10] >= cutoff:
            titles[ref] = item["title"]
    if not verified:
        return {}
    return dict(
        noticeAt=stamp(viewed),
        notices7=len(titles),
        caution7=sum(bool(CAUTION.search(title)) for title in titles.values()),
        earnings7=sum(bool(RESULTS.search(title)) for title in titles.values()),
    )
