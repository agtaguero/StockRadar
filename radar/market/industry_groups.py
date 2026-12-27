"""Comparable exchange categories on one complete market or eligible initial scan.

This module never reads a database, a user tag or a private portfolio.
"""

from collections import defaultdict
from datetime import date, datetime
from statistics import median

from radar.base import timing
from radar.market import listings as listings50
from radar.market import snapshots as market50

# Preserve the exchanges' broad categories. Never merge a vendor's narrower segments here.
CATEGORIES = (
    ("A 农林牧渔", "农、林、牧、渔业"),
    ("B 采矿业", "采矿业"),
    ("C 制造业", "制造业"),
    ("D 水电煤气", "电力、热力、燃气及水生产和供应业"),
    ("E 建筑业", "建筑业"),
    ("F 批发零售", "批发和零售业"),
    ("G 运输仓储", "交通运输、仓储和邮政业"),
    ("H 住宿餐饮", "住宿和餐饮业"),
    ("I 信息技术", "信息传输、软件和信息技术服务业"),
    ("J 金融业", "金融业"),
    ("K 房地产", "房地产业"),
    ("L 商务服务", "租赁和商务服务业"),
    ("M 科研服务", "科学研究和技术服务业"),
    ("N 公共环保", "水利、环境和公共设施管理业"),
    ("O 居民服务", "居民服务、修理和其他服务业"),
    ("P 教育", "教育"),
    ("Q 卫生", "卫生和社会工作"),
    ("R 文化传播", "文化、体育和娱乐业"),
    ("S 综合", "综合"),
)
INDUSTRIES = {label: short for short, full in CATEGORIES for label in (short, full)}
TITLES = {short[0]: short for short, _ in CATEGORIES}


def industry(profile, day):
    if not isinstance(profile, dict) or not isinstance(profile.get("industry"), str):
        return ""
    listed = profile.get("listed")
    if isinstance(listed, str) and "1989-01-01" <= listed <= day:
        try:
            if date.fromisoformat(listed).isoformat() == listed:
                return INDUSTRIES.get(profile["industry"], "")
        except ValueError:
            pass
    return ""


def _profiles(directory, frame):
    day = directory.get("day")
    if not (
        frame.get("complete") is True
        and directory.get("complete") is True
        and directory.get("source") == frame.get("source") == listings50.SOURCE
        and day == frame.get("date")
        and isinstance(directory.get("profiles"), dict)
    ):
        return {}
    try:
        observed = datetime.fromisoformat(frame["observed"])
    except (KeyError, TypeError, ValueError):
        return {}
    if observed.tzinfo is not None:
        return {}
    # for_quotes() dates a close-only exchange directory to the latest
    # completed session. On weekends its date differs from acquisition time.
    if day == str(observed.date()) or (
        frame.get("phase") == timing.PREVIOUS
        and timing.phase(observed) == timing.PREVIOUS
        and day == market50.asof(observed)
    ):
        return directory["profiles"]
    return {}


def _excluding(ordered, index):
    """Median after removing one member, in O(1) from the sorted list. 3 others minimum."""
    size = len(ordered) - 1
    if size < 3:
        return None
    left = (size - 1) // 2
    right = size // 2
    a = ordered[left + (left >= index)]["pct"]
    b = ordered[right + (right >= index)]["pct"]
    return round((a + b) / 2, 4)


class Snapshot:
    def __init__(self, directory, frame, *, eligible=None):
        self.members = {}
        self.groups = {}
        self.summary = {}
        self.observed = frame.get("observed", "")
        self.day = directory.get("day", "")
        profiles = _profiles(directory, frame)
        if not profiles:
            return
        try:
            now = datetime.fromisoformat(self.observed)
        except (TypeError, ValueError):
            return
        if now.tzinfo:
            return
        buckets = defaultdict(list)
        names = directory["names"]
        for code, q in frame.get("quotes", {}).items():
            if not market50.stock(code) or code not in names or q.get("code") != code:
                continue
            if eligible is not None and code not in eligible:
                continue
            if q.get("priceConflict") or q.get("preview") or not market50.current(q, now):
                continue
            group = industry(profiles.get(code), q["time"][:10])
            if group:
                buckets[group[0]].append(
                    dict(code=code, pct=market50.pct(q), at=q["time"], name=q["name"])
                )
        for key, group in sorted(buckets.items()):
            group.sort(key=lambda x: (-x["pct"], x["code"]))
            first = min(r["at"] for r in group)
            last = max(r["at"] for r in group)
            if len(group) < 4 or first[:10] != last[:10]:
                continue
            self.groups[key] = group
            changes = [r["pct"] for r in group]
            self.summary[key] = dict(
                key=key,
                title=TITLES[key],
                count=len(group),
                up=sum(v > 0 for v in changes),
                down=sum(v < 0 for v in changes),
                median=round(median(changes), 4),
                first=first,
                last=last,
            )
            for i, item in enumerate(group):
                if not i or changes[i] != changes[i - 1]:
                    rank = i + 1
                self.members[item["code"]] = (key, i, rank)

    def comparison(self, c):
        if c not in self.members:
            return None
        key, i, rank = self.members[c]
        group = self.groups[key]
        other = _excluding(group, i)
        q = group[i]
        return dict(
            key=key, pct=q["pct"], at=q["at"], rank=rank, other=other, gap=round(q["pct"] - other, 4)
        )

    def profile(self, c):
        comp = self.comparison(c)
        if not comp:
            return {}
        key = comp["key"]
        rows = self.groups[key]
        # Show each other company at most once, even in very small categories.
        sample = [r for r in rows[:4] if r["code"] != c][:3]
        tail = [r for r in reversed(rows[-4:]) if r["code"] != c and r not in sample][:3]
        return dict(
            comp,
            observed=self.observed,
            directoryDay=self.day,
            summary=self.summary[key],
            examples=sample + tail[::-1],
            source=listings50.SOURCE,
        )

    def codes(self, key):
        return {r["code"] for r in self.groups.get(key, ())}
