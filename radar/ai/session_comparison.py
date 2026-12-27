"""Local comparison of like-for-like, disjoint five-session paper books.

Only the small stored summaries are consulted, never the historical request bodies.
"""

from hashlib import sha256
from json import dumps, loads
from math import isfinite
from statistics import median

from radar.ai import capabilities as modelprofile50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import evaluation as evaluate50

LIMIT = 200
# Increment when portfolio rules, decision inputs or market filters change materially.
RULES = 1
FINAL = ("finished", "ended")


def signature(model, cfg):
    if not all(model.get(k) for k in ("provider", "model", "endpoint")):
        return ""
    # Never include the provider credential or the user's unrelated research settings.
    terms = [
        RULES,
        model["provider"],
        model["model"],
        model["endpoint"],
        cfg,
        pilot50.REMINDERS,
        decision_protocol.SCOUT,
        decision_protocol.prompt(
            "decide",
            levels=bool(cfg.get("priceReview")),
            rebalance=bool(cfg.get("rebalance")),
        ),
        [modelprofile50.effort(model["provider"], model["model"], k) for k in ("scout", "decide")],
    ]
    return sha256(dumps(terms, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def compact(s, result):
    token = s.get("terms")
    if not token or s["status"] not in FINAL:
        return {}
    days = s["daily"]
    issues = []
    if token != signature(s["model"], s["config"]):
        issues.append("规则变化")
    if s["status"] == "ended":
        issues.append("提前结束")
    elif len(days) != 5 or [d["day"] for d in days] != s["dates"]:
        issues.append("结算不齐")
    else:
        checks = (
            ("采样不足", lambda d: not evaluate50.observed(d)),
            ("缺判断", lambda d: not d["decisions"]),
            ("缺初选", lambda d: not d["scans"] or d["maxSeen"] <= 0),
            ("收盘不可比", lambda d: bool(d.get("comparisonIssue"))),
        )
        if s["config"].get("strictCoverage"):
            checks += (("未达门槛", lambda d: d["maxSeen"] < 5000),)
        for label, missing in checks:
            if n := sum(missing(d) for d in days):
                issues.append(f"{label} {n} 日")
        if result["excess"] is None and not any(d.get("comparisonIssue") for d in days):
            issues.append("缺基准对照")
    choice = [(d.get("choice") or {}).get("difference") for d in days]
    return dict(
        terms=token,
        issues=issues,
        errors=sum(d["errors"] for d in days),
        minimum=min((d["maxSeen"] for d in days), default=0),
        differences=[v for v in choice if v is not None],
    )


def visible(raw):
    """Keep local cohort identifiers out of the UI, even in the generic archive view."""
    details = loads(raw or "{}")
    details.pop("repeat", None)
    return details


def _median(values):
    return round(median(values), 4) if values else None


def _totals(rows):
    valid = [r for r in rows if not r["issues"]]
    values = [value for r in valid for value in r.pop("differences")]
    for r in rows:
        r.pop("differences", None)
    return dict(
        included=len(valid),
        profitable=sum(r["rate"] > 0 for r in valid),
        ahead=sum(r["excess"] > 0 for r in valid),
        idle=sum(r["count"] == 0 for r in valid),
        rate=_median([r["rate"] for r in valid]),
        excess=_median([r["excess"] for r in valid]),
        worst=max((r["drawdown"] for r in valid), default=None),
        comparedDays=len(values),
        pickedBetter=sum(v > 0 for v in values),
        difference=_median(values),
    )


_QUERY = """SELECT e.id,e.first,e.last,e.status,s.summary FROM experiments50 AS e
            LEFT JOIN scores50 AS s ON s.owner=e.id WHERE e.status IN ('finished','ended')"""


def compare(db, key):
    records = db.execute(_QUERY + " ORDER BY e.id DESC LIMIT ?", (LIMIT,)).fetchall()
    added = not any(r[0] == key for r in records)
    if added:
        selected = db.execute(_QUERY + " AND e.id=?", (key,)).fetchone()
        if not selected:
            raise ValueError("请选择已经归档的实验")
        records.append(selected)
    data = [(i, f, end, state, loads(raw or "{}")) for i, f, end, state, raw in records]
    anchor = next(r[-1] for r in data if r[0] == key)
    terms = anchor.get("repeat", {}).get("terms")
    if not terms:
        return dict(id=key, issue="该轮没有可核对的方案记录，可在实验档案中逐轮查看。")
    # The earliest eligible period wins an overlap. Do not select based on its return.
    rows, legacy, latest = [], 0, ""
    for i, first, end, state, info in sorted(data, key=lambda r: (r[1], r[0])):
        group = info.get("repeat") or {}
        if not group.get("terms"):
            legacy += 1
            continue
        if group["terms"] != terms:
            continue
        issues = list(group["issues"])
        values = {k: info.get(k) for k in ("rate", "excess", "drawdown", "count", "fees")}
        if not issues and (
            state != "finished"
            or info.get("days") != 5
            or any(type(v) not in (int, float) or not isfinite(v) for v in values.values())
        ):
            issues.append("缺完整摘要")
        if not issues:
            if first <= latest:
                issues.append("日期重叠")
            else:
                latest = end
        rows.append(
            dict(
                id=i,
                first=first,
                last=end,
                issues=issues,
                minimum=group["minimum"],
                errors=group["errors"],
                differences=group["differences"],
                **values,
            )
        )
    return dict(
        id=key,
        model=anchor["model"],
        capital=anchor["capital"],
        searched=len(data),
        extra=added,
        legacy=legacy,
        totals=_totals(rows),
        rows=list(reversed(rows)),
    )
