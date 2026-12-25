"""Opt-in annual SSE holiday notices. Network jobs never mutate the active calendar."""

import json
import os
import re
import tempfile
from datetime import date, timedelta
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import timing, trading

_SITE = "https://www.sse.com.cn"
_INDEX = "/disclosure/dealinstruc/closed/list/"
_NOTICE = re.compile(r"/disclosure/announcement/general/c/c_([0-9]{8})_[0-9]{6,10}\.shtml")
_TITLE = "关于上海证券交易所{}年部分节假日休市安排的通知"
_NUMBER = r"上证(?:公告|函)〔{}〕[0-9]{{1,5}}号"
_MAX_BYTES = 256 * 1024
_ONE = timedelta(days=1)
_DAY = r"(?:[0-9]{4}年)?[0-9]{1,2}月[0-9]{1,2}日（星期[一二三四五六日]）"
_PERIOD = re.compile(
    rf"（([一二三四五六七])）([^：]{{2,8}})：({_DAY})(?:至({_DAY}))?休市，({_DAY})起照常开市。"
    rf"(?:另外，({_DAY}(?:、{_DAY}){{0,3}})为周末休市。)?"
)
_FESTIVALS = ["元旦", "春节", "清明节", "劳动节", "端午节"]
_MONTHS = {
    "元旦": (1,),
    "春节": (1, 2),
    "清明节": (4,),
    "劳动节": (4, 5),
    "端午节": (5, 6),
    "中秋节": (9, 10),
    "国庆节": (9, 10),
    "国庆节、中秋节": (9, 10),
    "中秋节、国庆节": (9, 10),
}


def _require(ok):
    if not ok:
        raise ValueError("休市公告校验失败")


class _Page(HTMLParser):
    """Extract only the SSE list links, article heading and notice paragraphs."""

    def __init__(self, html):
        super().__init__()
        self.sections = []
        self.tag = self.text = ""
        self.links = []
        self.headings = []
        self.paragraphs = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div":
            self.sections.append((attrs.get("id") or attrs.get("class") or "").strip())
        elif tag == "a" and "sse_list_1" in self.sections:
            self.link = (attrs.get("title", ""), attrs.get("href", ""))
            self.tag, self.text = tag, ""
        elif (tag == "h2" and "article-infor" in self.sections) or (
            tag == "p" and "allZoom" in self.sections
        ):
            self.tag, self.text = tag, ""

    def handle_data(self, data):
        if self.tag:
            self.text += data

    def handle_endtag(self, tag):
        if tag == "div" and self.sections:
            self.sections.pop()
        if tag != self.tag:
            return
        value = "".join(self.text.split())
        if tag == "a":
            self.links.append((*self.link, value))
        elif tag == "h2":
            self.headings.append(value)
        elif tag == "p" and value:
            self.paragraphs.append(value)
        self.tag = ""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _fetch(path):
    _require(path == _INDEX or _NOTICE.fullmatch(path))
    url = _SITE + path
    request = Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) StockRadar/1.7", "Referer": _SITE + "/"},
    )
    with build_opener(_NoRedirect()).open(request, timeout=6) as response:
        _require(response.status == 200 and response.geturl() == url)
        data = response.read(_MAX_BYTES + 1)
    _require(0 < len(data) <= _MAX_BYTES)
    return data.decode("utf-8-sig")


def _published(year, path):
    match = _NOTICE.fullmatch(path)
    _require(match)
    stamp = match[1]
    printed = date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:]))
    _require(printed.year == year - 1 and printed.month in (11, 12) and printed <= timing.now().date())
    return printed


def _find(year, html):
    links = _Page(html).links
    _require(any("休市安排" in name for name, _, _ in links))
    title = _TITLE.format(year)
    matches = [(name, path, text) for name, path, text in links if title in (name, text)]
    if not matches:
        return None
    _require(len(matches) == 1)
    name, path, text = matches[0]
    _require(name == text == title)
    _published(year, path)
    return path


def _day(year, printed):
    parts = re.findall(r"[0-9]+", printed)
    result = date(int(parts[0]) if len(parts) == 3 else year, int(parts[-2]), int(parts[-1]))
    _require("一二三四五六日"[result.weekday()] == printed[-2])
    return result


def _periods(year, lines):
    names, ranges = [], []
    previous = date(year, 1, 1) - _ONE
    for order, line in enumerate(lines):
        match = _PERIOD.fullmatch(line)
        _require(match and order < 7 and match[1] == "一二三四五六七"[order])
        _, name, first, last, reopen, weekends = match.groups()
        start, end, resume = (_day(year, item) for item in (first, last or first, reopen))
        if start.year != year:
            # A New Year's notice can begin on the preceding December weekend.
            _require(name == "元旦" and 0 < (date(year, 1, 1) - start).days <= 2)
            while start.year != year:
                _require(start.weekday() >= 5)
                start += _ONE
        _require(previous < start <= end and end.year == year and (end - start).days <= 11)
        _require(start.month in _MONTHS.get(name, ()))
        for festival, month in (("元旦", 1), ("劳动节", 5), ("国庆节", 10)):
            if festival in name:
                _require(start <= date(year, month, 1) <= end)
        expected = end + _ONE
        while expected.weekday() >= 5:
            expected += _ONE
        _require(resume == expected)
        if weekends:
            for extra in weekends.split("、"):
                _require(_day(year, extra).weekday() >= 5)
        previous = end
        names.append(name)
        ranges.append((name, start.strftime("%m-%d"), end.strftime("%m-%d")))
    _require(
        names[:5] == _FESTIVALS
        and names[5:] in (["中秋节", "国庆节"], ["国庆节、中秋节"], ["中秋节、国庆节"])
    )
    return tuple(ranges)


def _parse(year, path, html):
    printed = _published(year, path)
    page = _Page(html)
    _require(page.headings == [_TITLE.format(year)])
    lines = page.paragraphs
    # The 2025 notice was numbered 上证公告, the 2026 one 上证函 with a line of address before
    # the text. Allow these openings. Everything that decides a date stays exact below.
    _require(len(lines) >= 12 and re.fullmatch(_NUMBER.format(printed.year), lines[0]))
    start = next((i for i, p in enumerate(lines) if p.rstrip("：") == "一、休市安排"), 0)
    _require(2 <= start <= 4)
    _require(sum(f"现将{year}年部分节假日休市安排通知如下" in p for p in lines[1:start]) == 1)
    _require(lines[-2:] == ["上海证券交易所", f"{printed.year}年{printed.month}月{printed.day}日"])
    boundary = next((i for i, p in enumerate(lines) if p.startswith("二、")), 0)
    _require(boundary > start + 1 and all("休市" not in p for p in lines[boundary:]))
    return _periods(year, lines[start + 1 : boundary])


def _cache(home, year):
    return Path(home) / f"sse-calendar-{year}.json"


def _read(home):
    extensions = {}
    for year in range(trading.BUILTIN_END + 1, timing.now().year + 2):
        file = _cache(home, year)
        try:
            _require(not file.is_symlink() and file.is_file())
            with file.open("rb") as stream:
                blob = stream.read(2 * _MAX_BYTES + 1)
            _require(len(blob) <= 2 * _MAX_BYTES)
            entry = json.loads(blob)
            _require(isinstance(entry["path"], str) and isinstance(entry["html"], str))
            extensions[year] = _parse(year, entry["path"], entry["html"])
        except (OSError, ValueError, TypeError, KeyError, RecursionError, AssertionError):
            break
    return extensions


def next_year():
    year = trading.BUILTIN_END + 1
    while trading.verified(date(year, 1, 1)):
        year += 1
    return year


def wanted(t):
    """Annual notices appear in December. Also catch up after a missed year boundary."""
    year = next_year()
    return year <= t.year or (year == t.year + 1 and t.month == 12)


def load(home):
    """Offline startup/GUI-thread activation. Never access the network here."""
    trading._install(_read(home))


class Watcher:
    """Each standalone process has separate Python caches. Read only after a local change."""

    def __init__(self, home):
        self.home = home
        self.last = None
        self.refresh()

    def refresh(self):
        files = []
        for year in range(trading.BUILTIN_END + 1, timing.now().year + 2):
            try:
                info = _cache(self.home, year).lstat()
            except OSError:
                break
            files.append((year, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
        if files == self.last:
            return False
        load(self.home)
        from . import quality

        quality._session.cache_clear()
        self.last = files
        return True


def _save(target, path, html):
    blob = json.dumps({"path": path, "html": html}, ensure_ascii=False).encode()
    _require(len(blob) <= 2 * _MAX_BYTES)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        staging = Path(temp.name)
        try:
            temp.write(blob)
            temp.flush()
            os.fsync(temp.fileno())
            temp.close()
            os.replace(staging, target)
        finally:
            staging.unlink(missing_ok=True)


def update(home) -> str:
    """Fetch one missing annual notice on demand. The GUI then calls load(home)."""
    year = trading.BUILTIN_END + len(_read(home)) + 1
    unchanged = f"现有日历未变，{year} 年仍按周一至周五推算。"
    if year > timing.now().year + 1:
        return f"已核验至 {year - 1} 年，{year} 年暂按周一至周五推算。"
    try:
        path = _find(year, _fetch(_INDEX))
        if not path:
            return f"上交所公开目录暂未查到 {year} 年度休市安排。" + unchanged
        html = _fetch(path)
        periods = _parse(year, path, html)
    except (OSError, HTTPException):
        return "上交所公告访问失败，请检查网络与系统证书。" + unchanged
    except (ValueError, TypeError, RecursionError, AssertionError):
        return "上交所年度公告来源或内容未通过校验。" + unchanged
    try:
        _save(_cache(home, year), path, html)
    except (OSError, ValueError):
        return "无法保存年度休市公告，请检查本地存储。" + unchanged
    return f"已核验并保存上交所 {year} 年度休市安排，共 {len(periods)} 段。"
