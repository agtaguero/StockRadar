"""Verify an exercise's link to the immutable recommendations available before its first open."""

from datetime import date, datetime

from radar.base import price_rules
from radar.base import sessions as trading
from radar.market import close_series as observations50
from radar.market import inputs as research50
from radar.market import snapshots as market50

HORIZONS = ("short", "swing", "long")
KEYS = {"day", "revision", "kind"}


def edition(db, ref):
    if (
        not isinstance(ref, dict)
        or set(ref) != KEYS
        or not research50._day(ref["day"])
        or ref["kind"] not in HORIZONS
        or type(ref["revision"]) is not int
        or not 1 <= ref["revision"] <= 10**8
    ):
        raise ValueError("请选择入选日期、版本和推荐周期")
    row = db.execute(
        "SELECT created,body FROM closes50 WHERE day=? AND revision=?", (ref["day"], ref["revision"])
    ).fetchone()
    if not row:
        raise ValueError("找不到这一版推荐，请重新选择")
    report = research50.obj(row[1])
    group = report.get("groups", {}).get(ref["kind"], {})
    picks = group.get("picks")
    if (
        report.get("day") != ref["day"]
        or report.get("created") != row[0]
        or not isinstance(picks, list)
        or not 1 <= len(picks) <= 5
        or not all(
            isinstance(p, dict) and market50.stock(p.get("code")) and price_rules.price_fen(p.get("price"))
            for p in picks
        )
        or len({p["code"] for p in picks}) != len(picks)
    ):
        raise ValueError("当前版本没有可对照的完整入选名单")
    return row[0], picks


def _publication(day, made):
    selected = date.fromisoformat(day)
    if not trading.automatic(selected):
        return "", "入选交易日未核验"
    following = trading.next_session(selected)
    if not trading.automatic(following):
        return "", "下一交易日历未核验"
    try:
        if (
            len(made) != 19
            or market50.stamp(datetime.fromisoformat(made)) != made
            or made < day + " 15:00:00"
        ):
            raise ValueError()
    except (ValueError, TypeError):
        return "", "版本生成时间异常"
    if made >= str(following) + " 09:30:00":
        return "", "这一版在次日开盘后补算，当时还看不到这份名单"
    return str(following), ""


def _contested(db, picks, start, end):
    for p in picks:
        for d, _, _, _, _, bad in observations50.window(db, p["code"], start, end):
            if bad:
                return f"{p['code']} 在 {d} 存在收盘记录冲突，不能据此关联练习"
    return ""


def validate(db, ref, codes, start, end):
    made, picks = edition(db, ref)
    first, issue = _publication(ref["day"], made)
    if issue:
        raise ValueError(issue)
    if sorted(p["code"] for p in picks) != sorted(codes) or start != first:
        raise ValueError("请按推荐名单和首个交易日练习，或先解除关联")
    if not trading.automatic(date.fromisoformat(end)):
        raise ValueError("请缩短练习，结束日未经交易所日历核验")
    if issue := _contested(db, picks, ref["day"], end):
        raise ValueError(issue)


def attach(core, ref, snap, size, warmup):
    """Attach only an exact match, never a caller-supplied security label or price."""
    created, picks = edition(core.db.connection, ref)
    start, issue = _publication(ref["day"], created)
    if issue:
        raise ValueError(issue)
    assets = snap.get("basket", [snap])
    if sorted(p["code"] for p in picks) != sorted(a["code"] for a in assets) or any(
        len(a["bars"]) != warmup + size or a["bars"][warmup]["date"] != start for a in assets
    ):
        raise ValueError("请按推荐名单和首个交易日练习，或先解除关联")
    if any(not trading.automatic(date.fromisoformat(b["date"])) for b in assets[0]["bars"][warmup:]):
        raise ValueError("训练中有日期未经交易所日历核验")
    prices = {p["code"]: price_rules.price_fen(p["price"]) for p in picks}
    if any(price_rules.price_fen(a["bars"][warmup - 1]["close"]) != prices[a["code"]] for a in assets):
        raise ValueError("训练日线与原版入选收盘价不一致，请核对后重试")
    if issue := _contested(core.db.connection, picks, ref["day"], assets[0]["bars"][-1]["date"]):
        raise ValueError(issue)
    snap["origin"] = dict(ref)
