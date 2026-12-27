"""Opt-in annual SSE holiday notices. Network jobs never mutate the active calendar."""

import json
import os
import re
import tempfile
import time
from datetime import date
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

from radar.base import holidays as holidays66
from radar.base import sessions as trading
from radar.base import timing
from radar.market import bar_inputs

_SITE = "https://www.sse.com.cn"
_INDEX = "/disclosure/dealinstruc/closed/list/"
_NOTICE = re.compile(r"/disclosure/announcement/general/c/c_([0-9]{8})_[0-9]{6,10}\.shtml")
_TITLE = "关于上海证券交易所{}年部分节假日休市安排的通知"
_NUMBER = r"上证(?:公告|函)〔{}〕[0-9]{{1,5}}号"
_MAX_BYTES = 256 * 1024
_DAY = r"(?:[0-9]{4}年)?[0-9]{1,2}月[0-9]{1,2}日（星期[一二三四五六日]）"
_PERIOD = re.compile(
    rf"（([一二三四五六七])）([^：]{{2,8}})：({_DAY})(?:至({_DAY}))?休市，({_DAY})起照常开市。"
    rf"(?:另外，({_DAY}(?:、{_DAY}){{0,3}})为周末休市。)?"
)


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
    _require(holidays66.weekday(result) == printed[-4:-1])
    return result


def _periods(year, lines):
    records = []
    for order, line in enumerate(lines):
        match = _PERIOD.fullmatch(line)
        _require(match and order < 7 and match[1] == "一二三四五六七"[order])
        _, name, first, last, reopen, weekends = match.groups()
        start, end, resume = (_day(year, item) for item in (first, last or first, reopen))
        if weekends:
            for extra in weekends.split("、"):
                _require(_day(year, extra).weekday() >= 5)
        records.append((name, start, end, resume))
    try:
        return holidays66.validate(year, records)
    except ValueError:
        raise ValueError("休市公告校验失败") from None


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


_INVALID = (ValueError, TypeError, KeyError, RecursionError, AssertionError, OverflowError)


def _entry(home, year):
    file = _cache(home, year)
    try:
        _require(not file.is_symlink() and file.is_file())
        with file.open("rb") as stream:
            blob = stream.read(2 * _MAX_BYTES + 1)
        _require(len(blob) <= 2 * _MAX_BYTES)
        entry = json.loads(blob)
        _require(isinstance(entry, dict))
        return entry
    except (OSError, *_INVALID):
        return {}


def _manual(year, entry):
    try:
        _require(isinstance(entry, dict) and set(entry) == {"source", "year", "workers", "periods"})
        _require(entry["source"] == "manual66" and type(entry["year"]) is int and entry["year"] == year)
        _require(type(entry["workers"]) is bool)
        return holidays66.parse(year, entry["periods"]), entry["workers"]
    except _INVALID:
        return None


def _official(year, entry):
    try:
        _require(isinstance(entry["path"], str) and isinstance(entry["html"], str))
        return _parse(year, entry["path"], entry["html"])
    except _INVALID:
        return None


def _schedules(home):
    """Read one consecutive chain. A provisional year never advances the SSE cursor."""
    official, manual = {}, {}
    for year in range(trading.BUILTIN_END + 1, timing.now().year + 2):
        entry = _entry(home, year)
        if not manual and (parsed := _official(year, entry)):
            official[year] = parsed
        elif tentative := _manual(year, entry):
            manual[year] = tentative
        else:
            break
    return official, manual


def _candidate(home, year, official, manual):
    if type(year) is not int or year > timing.now().year + 1:
        return False
    first = trading.BUILTIN_END + len(official) + 1
    if year in manual:
        return True
    return year == first + len(manual) and not _official(year, _entry(home, year))


def editor(home):
    official, manual = _schedules(home)
    first = trading.BUILTIN_END + len(official) + 1
    following = first + len(manual)
    choices = [
        dict(year=y, periods=holidays66.rows(periods), workers=workers, removable=y == following - 1)
        for y, (periods, workers) in manual.items()
    ]
    if _candidate(home, following, official, manual):
        choices.append(dict(year=following, periods=[], workers=False, removable=False))
    comparisons = []
    # A newer release can also bring the formerly entered schedule as a built-in.
    for year, periods in reversed({**trading._RANGES, **official}.items()):
        entry = _entry(home, year)
        prior = _manual(year, entry.get("replacedManual", entry))
        if prior:
            comparisons.append(dict(year=year, changes=holidays66.changes(prior[0], periods)))
    return dict(first=first, following=following, choices=choices, comparisons=comparisons)


def _stamp(target):
    try:
        info = target.lstat()
    except FileNotFoundError:
        return None
    if target.is_symlink() or not target.is_file():
        raise ValueError("日历文件异常，请检查本机存储")
    return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def draft(home, x):
    year = x.get("year")
    official, manual = _schedules(home)
    if not _candidate(home, year, official, manual):
        raise ValueError("该年度已核验或不可录入，请刷新交易日历")
    workers = x.get("workers", False)
    withdraw = x.get("withdraw", False)
    if type(workers) is not bool or type(withdraw) is not bool:
        raise ValueError("日历许可参数无效")
    if withdraw:
        if not manual or year != max(manual):
            raise ValueError("请先撤回最后一个手动年度")
        periods = manual[year][0]
        workers = False
    else:
        periods = holidays66.parse(year, x.get("periods"))
    preview = dict(
        year=year, workers=workers, withdraw=withdraw, periods=holidays66.preview(year, periods)
    )
    value = (
        dict(source="withdrawn", year=year)
        if withdraw
        else dict(source="manual66", year=year, workers=workers, periods=holidays66.rows(periods))
    )
    return preview, (value, _stamp(_cache(home, year)))


def apply_draft(home, proposal):
    value, expected = proposal
    year = value["year"]
    target = _cache(home, year)
    official, manual = _schedules(home)
    if not _candidate(home, year, official, manual) or expected != _stamp(target):
        raise ValueError("日历已变化，请重新校验日期")
    withdrawing = value["source"] == "withdrawn"
    if withdrawing and (not manual or year != max(manual)):
        raise ValueError("请先撤回最后一个手动年度")
    try:
        _save(target, value, expected)
    except OSError:
        raise ValueError("无法保存日历，请检查本地存储") from None
    if withdrawing:
        return f"已撤回 {year} 年手动日历。"
    return f"已保存 {year} 年日历。{holidays66.LABEL}。"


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
    official, manual = _schedules(home)
    trading._install(
        {**official, **{y: periods for y, (periods, _) in manual.items()}},
        {y: workers for y, (_, workers) in manual.items()},
    )


class Watcher:
    """Each standalone process has separate Python caches. Read only after a local change."""

    def __init__(self, home):
        self.home = home
        self.last = None
        self.refresh()

    def _stamps(self):
        files = []
        for year in range(trading.BUILTIN_END + 1, timing.now().year + 2):
            try:
                info = _cache(self.home, year).lstat()
            except OSError:
                break
            files.append((year, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
        return files

    def current(self):
        # In-flight requests must not outlive a revoked, provisional year.
        return self.last == self._stamps()

    def refresh(self):
        files = self._stamps()
        if files == self.last:
            return False
        load(self.home)
        bar_inputs.session.cache_clear()
        self.last = files
        return True


class _CalendarChanged(ValueError):
    """The file is newer than the preview or the pending SSE request."""


def _publish(staging, target, expected, background):
    # A Windows reader can deny delete sharing while the data center refreshes.
    # Retry only the atomic replace, only on the SSE worker. Never unlink the old file.
    delays = (0, 0.01, 0.02, 0.04, 0.08, 0.10) if background else (0,)
    for attempt, delay in enumerate(delays, 1):
        if delay:
            time.sleep(delay)
        if _stamp(target) != expected:
            raise _CalendarChanged("日历已变化，请重新校验日期")
        try:
            os.replace(staging, target)
            return
        except OSError as exc:
            if attempt == len(delays) or getattr(exc, "winerror", None) not in (5, 32, 33):
                raise


def _save(target, value, expected, *, background=False):
    blob = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    _require(len(blob) <= 2 * _MAX_BYTES)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        staging = Path(temp.name)
        try:
            temp.write(blob)
            temp.flush()
            os.fsync(temp.fileno())
            temp.close()
            _publish(staging, target, expected, background)
        finally:
            staging.unlink(missing_ok=True)


def update(home) -> str:
    """Fetch one missing annual notice on demand. The GUI then calls load(home)."""
    official, manual = _schedules(home)
    year = trading.BUILTIN_END + len(official) + 1
    unchanged = (
        f"保留 {year} 年日历。{holidays66.LABEL}。"
        if year in manual
        else f"现有日历未变，{year} 年仍按周一至周五推算。"
    )
    if year > timing.now().year + 1:
        return f"已核验至 {year - 1} 年，{year} 年暂按周一至周五推算。"
    target = _cache(home, year)
    try:
        expected = _stamp(target)
    except (OSError, ValueError):
        return "无法读取年度日历，请检查本地存储。" + unchanged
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
        entry = dict(path=path, html=html)
        note = ""
        if year in manual:
            old, enabled = manual[year]
            entry["replacedManual"] = dict(
                source="manual66", year=year, workers=enabled, periods=holidays66.rows(old)
            )
            changes = holidays66.changes(old, periods)
            note = "已替换手动日历。" + ("。".join(changes) if changes else "休市区间一致。")
        _save(target, entry, expected, background=True)
    except _CalendarChanged:
        return f"{year} 年日历已变化，保留本地改动。请重新核验。"
    except (OSError, ValueError):
        return "无法保存年度休市公告，请检查本地存储。" + unchanged
    return f"已核验并保存上交所 {year} 年度休市安排，共 {len(periods)} 段。" + note
