"""Read-only task materials. No model can choose a URL, database, path, SQL query or Python name."""

import collections
import json
import re
from datetime import datetime, timedelta

from radar.base import timing
from radar.market import announcements as company_announcements
from radar.market import (
    articles,
    capital_flows,
    demo,
    feed_policy,
    flow_evidence,
    fundamentals,
    industry_groups,
    inputs,
    snapshots,
)
from radar.market import quotes as feeds
from radar.market.bar_inputs import signal_bar
from radar.research import company_profile
from radar.strategy import classic as strategy


def _clock(mode):
    return datetime.fromisoformat(demo.AS_OF) if mode == "demo" else timing.now()


def _number(x):
    return inputs.number(x)


def _safe_name(name):
    return (
        name
        if isinstance(name, str) and re.fullmatch(r"[\u3400-\u9fff0-9a-zA-Z*·\-Ａ-Ｚａ-ｚ ]{1,24}", name)
        else ""
    )


def _quote(raw, code, t, example):
    if (
        not isinstance(raw, dict)
        or raw.get("code") != code
        or not snapshots.valid(raw)
        or raw.get("adjusted")
        or raw.get("preview")
        or raw.get("priceConflict")
        or raw.get("conflict")
        or (not example and raw.get("source") not in feed_policy.NAMES)
    ):
        return {}
    try:
        stamp = datetime.fromisoformat(raw["time"])
        if stamp.tzinfo or stamp > t or snapshots.stamp(stamp) != raw["time"]:
            return {}
    except (TypeError, ValueError, KeyError):
        return {}
    result = {
        k: raw[k] for k in ("price", "prev", "amount", "open", "high", "low", "volume", "time", "code")
    }
    result.update(name=_safe_name(raw.get("name")), source="合成示例" if example else raw["source"])
    if example:
        result["sector"] = _safe_name(raw.get("sector"))
    for k in ("peHint", "pbHint", "turnoverPct"):
        if _number(raw.get(k)):
            result[k] = raw[k]
    return result


def _reports(records, codes, t, example):
    found = {}
    for row in records:
        code, kind = row.get("code"), row.get("kind")
        if (
            code not in codes
            or kind not in ("value", "report")
            or not inputs._day(row.get("period"))
            or (not example and row.get("source") != "东方财富")
            or not isinstance(row.get("observed"), str)
            or row["observed"] > snapshots.stamp(t)
        ):
            continue
        if row["period"] <= snapshots.asof(t) and row["period"] > found.get(code, {}).get(kind, {}).get(
            "period", ""
        ):
            found.setdefault(code, {})[kind] = row
    return found


def supplement(code, kind, t, cancel):
    """Only predefined quote, history, filings, finance and flow endpoints. Never persist the result."""
    if kind not in ("bars", "finance", "stock", "news", "press") or (
        not snapshots.stock(code) and not (kind == "bars" and code == snapshots.INDEX)
    ):
        raise ValueError("不支持的研究资料")
    if code == snapshots.INDEX:
        return feeds.fetch_history(code, 320, include_source=True)
    return company_profile._part(kind, code, t, cancel)


class Materials:
    def __init__(self, seed, cancel, progress):
        self.path, self.example = seed.path, seed.mode == "demo"
        self.cancel, self.progress = cancel, progress
        self.fresh = seed.fresh and not self.example
        self.notes = []
        self.fetched = set()
        self._series, self._financial, self._flows = {}, {}, {}
        self._dummy_reports = None
        self._details = {}
        self._extra_codes = set()
        self.anchor = _clock(seed.mode)
        if self.example:
            directory, frame = {}, dict(quotes={q["code"]: q for q in demo.quotes()})
        else:
            with inputs.read(self.path) as db:
                directory = snapshots.stored(db, "directory")
                frame = snapshots.stored(db, "snapshot")
            if self.fresh:
                self.progress("核对公开名录与市场行情")
                listing = snapshots.for_quotes(directory, {}, cancel, progress, retry_profiles=True)
                snapshots.check(cancel)
                updated = snapshots.fetch(listing, cancel, progress)
                if not updated.get("quotes"):
                    raise ValueError("没有取得可核对的最新行情，未请求模型")
                directory, frame = listing, updated
                self.anchor = timing.now()
        if directory.get("source") == snapshots.BACKUP_LIST:
            self.notes.append(snapshots.MISSING_INDUSTRIES)
        self.day = snapshots.asof(self.anchor)
        self.as_of = snapshots.stamp(self.anchor)
        names = directory.get("names", {})
        found = set(re.findall(r"(?<!\d)(?:00|30|60|68)[0-9]{4}(?!\d)", seed.question))
        self.quotes, self.sectors = {}, {}
        quotes = frame.get("quotes", {})
        profiles = industry_groups._profiles(directory, frame)
        self.listed = len(names) if directory.get("complete") else 0
        for i, (code, raw) in enumerate(quotes.items()):
            if i % 200 == 0:
                snapshots.check(cancel)
            if not snapshots.stock(code) or not (q := _quote(raw, code, self.anchor, self.example)):
                continue
            self.quotes[code] = q
            self.sectors[code] = q.get("sector") or industry_groups.industry(
                profiles.get(code), q["time"][:10]
            )
            if q["name"] and len(q["name"]) >= 2 and q["name"] in seed.question:
                found.add(code)
        # A personal quote is looked up only for an explicitly mentioned or authorized ticker.
        watch = seed.watch
        allowed = set(watch or ()) | found | set(seed.holding_codes)
        for code in () if self.example else allowed:
            if (q := _quote(seed.quotes.get(code), code, self.anchor, self.example)) and (
                code not in self.quotes or q["time"] > self.quotes[code]["time"]
            ):
                self.quotes[code] = q
                self.sectors[code] = industry_groups.industry(profiles.get(code), q["time"][:10])
        self.named = sorted(c for c in found if snapshots.stock(c))[:8]
        self.allowed = set(self.quotes) | {c for c in names if snapshots.stock(c)}
        if not self.example:
            self.allowed.update(c for c in allowed if snapshots.stock(c))
        self.restricted = set(watch) if watch is not None else None
        if self.restricted is not None:
            self.allowed &= self.restricted | found | set(seed.holding_codes)
        day = max((q["time"][:10] for q in self.quotes.values()), default="")
        self.quote_day = day
        self.pool = sorted(
            c
            for c, q in self.quotes.items()
            if q["time"][:10] == day
            and (self.restricted is None or c in self.restricted)
            and not strategy._excluded(q)
            and q["name"]
        )
        self.covered = len(self.quotes)
        self.source = (
            "合成示例"
            if self.example
            else "、".join(sorted({q["source"] for q in self.quotes.values()}))
        )
        if not self.example and (not self.listed or self.covered < 5000 or not frame.get("complete")):
            self.notes.append("覆盖不足或名录不完整，不能代表全市场。")
        if self.restricted is not None:
            self.notes.append(f"仅筛选已授权自选范围，共 {len(watch)} 只。")
        if not day:
            self.notes.append("尚无可用市场快照。可更新行情或指定单只股票查询本地资料。")
        elif self.example:
            self.notes.append("行情和基本面为合成示例，不能推断真实市场表现。")
        elif day < self.day or any(
            timing.quality(q, self.anchor, "live") in (timing.STALE, timing.UNDATED)
            for q in self.quotes.values()
        ):
            self.notes.append("存在旧报价，请按资料时间理解，不能视为实时行情。")

    def introduction(self):
        return {
            "资料": "合成示例" if self.example else ("联网更新" if self.fresh else "本机已存公开资料"),
            "截至": self.as_of,
            "报价日": self.quote_day or "缺失",
            "最近收盘日": self.day,
            "名录数": self.listed or "未知",
            "可用报价": self.covered,
            "筛选范围": len(self.pool),
            "问题提及": [self.label(c) for c in self.named],
            "限制": self.notes,
        }

    def label(self, c):
        q = self.quotes.get(c, {})
        return " ".join(v for v in (c, q.get("name")) if v)

    def check(self):
        self.cancel.checkpoint()

    def fetch(self, c, kind):
        if not self.fresh:
            return None
        key = c, kind
        if key in self._details:
            return self._details[key]
        if len(self.fetched) >= 18 or (len(self._extra_codes) >= 7 and c not in self._extra_codes):
            return None
        self._extra_codes.add(c)
        self.fetched.add(key)
        self.check()
        self.progress(f"补充 {c} 的公开资料 · {len(self.fetched)}/18")
        try:
            data = supplement(c, kind, timing.now(), self.cancel)
        except InterruptedError:
            raise
        except (OSError, ValueError, RuntimeError, TypeError, KeyError, IndexError, feeds.FeedError):
            data = None
        self.check()
        self._details[key] = data
        return data

    def bars(self, code):
        if code in self._series:
            return self._series[code]
        self.check()
        if self.example:
            cached, conflicts = demo.history(code), set()
        else:
            with inputs.read(self.path) as db:
                cached = inputs.history(db, code, self.day, 640, public=True)
                conflicts = {
                    r[0]
                    for r in db.execute(
                        "SELECT day FROM observations50 WHERE code=? AND day<=? AND conflict=1 ORDER BY day DESC LIMIT 640",
                        (code, self.day),
                    )
                }
        rows = {}
        for raw in cached:
            # A stand-alone close observation lacks an open, high and low. Do not invent a bar.
            if not raw.get("observed") and raw["date"] <= self.day:
                rows[raw["date"]] = raw
        if self.fresh and (not rows or max(rows) < self.day or len(rows) < 160):
            extra = self.fetch(code, "bars")
            if isinstance(extra, list):
                for row in timing.finalize_series(extra, self.quotes.get(code, {}), self.anchor):
                    day = row["date"]
                    if (
                        not row["finalized"]
                        or day > self.day
                        or row.get("source") not in feed_policy.NAMES
                    ):
                        continue
                    if day in rows and row["close"] != rows[day]["close"]:
                        conflicts.add(day)
                    rows.setdefault(day, row)
        bars = []
        sources = set()
        for day in sorted(rows):
            row = rows[day]
            if day in conflicts or not (bar := signal_bar(code, day, row["close"], json.dumps(row))):
                continue
            if bar.get("prev") is not None and not _number(bar["prev"]):
                continue
            bar.pop("name", None)
            bars.append(bar)
            sources.add("合成示例" if self.example else row["source"])
        self._series[code] = (bars, sorted(sources))
        return self._series[code]

    def financial(self, codes, *, detail=False):
        wanted = set(codes).difference(self._financial)
        if wanted:
            if self.example:
                if self._dummy_reports is None:
                    self._dummy_reports = fundamentals._samples()
                records = _reports(self._dummy_reports, wanted, self.anchor, True)
            else:
                with inputs.read(self.path) as db:
                    records = inputs.financials(db, sorted(wanted), self.anchor, public=True)
            items = {k: {} for k in wanted}
            inputs.merge_finance(items, records, self.anchor)
            self._financial.update(items)
        if detail and self.fresh:
            for code in codes:
                current = self._financial[code]
                if current.get("reportDay") and current.get("valuationDay"):
                    continue
                result = self.fetch(code, "finance")
                if isinstance(result, dict):
                    now = timing.now()
                    records = _reports(result.get("rows", []), {code}, now, False)
                    inputs.merge_finance(self._financial, records, now)
        return {c: self._financial[c] for c in codes if self._financial[c]}

    def flow(self, codes, *, detail=False):
        wanted = set(codes).difference(self._flows)
        if wanted:
            if self.example:
                records = {c: capital_flows._sample("stock", c) for c in wanted if c in self.quotes}
                latest = {
                    c: row[0] for c, row in records.items() if row and row[0].get("day") == self.day
                }
            else:
                with inputs.read(self.path) as db:
                    latest = inputs.flows(db, wanted, self.day, public=True)
            for c in wanted:
                r = latest.get(c, {})
                self._flows[c] = r if self.example or flow_evidence.evidence(r, c, self.day) else {}
        if detail and self.fresh:
            for c in codes:
                if not self._flows[c]:
                    rows = self.fetch(c, "stock")
                    if isinstance(rows, list):
                        self._flows[c] = next(
                            (r for r in rows if flow_evidence.evidence(r, c, self.day)), {}
                        )
        return {c: self._flows[c] for c in codes if self._flows[c]}

    def events(self, c):
        if self.example:
            return {}
        with inputs.read(self.path) as db:
            news = snapshots.stored(db, "news:" + c)
            press = articles.load(db, c, self.anchor)
        announcements = company_announcements.summarize(news, c, self.anchor)
        if self.fresh:
            if not announcements:
                announcements = company_announcements.summarize(self.fetch(c, "news"), c, timing.now())
            if candidate := self.fetch(c, "press"):
                press = articles._clean(candidate, c, timing.now()) or press
        facts = {
            label: announcements[k]
            for k, label in (
                ("noticeAt", "公告核对时间"),
                ("notices7", "近七日公告"),
                ("caution7", "风险关键词"),
                ("earnings7", "业绩关键词"),
            )
            if k in announcements
        }
        if press.get("rows"):
            checked = datetime.fromisoformat(press["time"])
            if self.anchor - checked > timedelta(hours=4):
                return facts
            cutoff = snapshots.stamp(checked - timedelta(days=7))
            titles = [
                r["title"] for r in press["rows"] if r["at"] >= cutoff and r["at"] <= press["time"]
            ]
            facts.update(
                {
                    "资讯核对时间": press["time"],
                    "近七日资讯样本": len(titles),
                    "监管或诉讼相关": sum(bool(company_announcements.CAUTION.search(s)) for s in titles),
                    "财报预告相关": sum(bool(company_announcements.RESULTS.search(s)) for s in titles),
                }
            )
        return facts

    def sectors_view(self):
        groups = collections.defaultdict(list)
        flow = self.flow(self.pool) if self.quote_day >= self.day else {}
        for c in self.pool:
            if name := self.sectors.get(c):
                groups[name].append(c)
        rows = []
        for name, codes in groups.items():
            values = [self.quotes[c] for c in codes]
            flows = [flow[c]["main"] for c in codes if c in flow]
            amount = sum(q["amount"] for q in values)
            rows.append(
                {
                    "行业": name,
                    "股票数": len(codes),
                    "上涨数": sum(q["price"] > q["prev"] for q in values),
                    "平均涨跌": f"{sum(snapshots.pct(q) for q in values) / len(values):.2f}%",
                    "成交额": f"{amount / 1e8:.2f}亿元",
                    "有资金数据": len(flows),
                    "主力净额": f"{sum(flows) / 1e4:.2f}万元" if flows else "缺失",
                }
            )
        return sorted(rows, key=lambda r: (-r["股票数"], r["行业"]))[:10]
