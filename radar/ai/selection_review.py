"""Ex-post checks on the original decision universe. These data never feed the model."""

from datetime import datetime
from math import fsum

from radar.backtest import five_sessions as session47
from radar.research import screen_inputs

RULE = (
    "仅比较当天首次有效判断时尚未持有的候选。从提供给模型的价格到当日确认收盘等权计算，"
    "按有无买入意向分组，含未成交委托。忽略费用、滑点及后续操作。缺值不补，覆盖不全或任一组为空时不比较。"
)


def freeze(session, packet, decision, t):
    """Freeze once, before any order validation. Do not cherry-pick a later, better entry."""
    if session["today"]["decisions"]:
        return
    wanted = {o["code"] for o in decision["orders"] if o["side"] == "buy"}
    held = set(session["book"]["holdings"])
    sample = {}
    for r in packet["rows"]:
        when = datetime.fromisoformat(r["at"])
        if (
            r["code"] in held
            or when.date() != t.date()
            or session47.window(when) != "live"
            or not session["since"] <= r["at"] <= packet["now"]
            or not 0 <= (t - when).total_seconds() <= screen_inputs.STALE_SECONDS
        ):
            continue
        sample[r["code"]] = dict(
            code=r["code"], name=r["name"], start=r["price"], at=r["at"], buy=r["code"] in wanted
        )
    session["sample"] = dict(number=session["serial"], now=packet["now"], rows=sample)


def needs(session):
    return set(session.get("sample", {}).get("rows", {}))


def score(session):
    sample = session.pop("sample", None)
    if not sample:
        return None, []
    today = session["today"]
    rows = []
    for c, row in sample["rows"].items():
        last = session["observations"].get(c)
        close = None
        if (
            not row.get("issue")
            and last
            and c in today["closes"]
            and last["time"][:10] == today["day"]
            and last["time"][11:] >= "15:00:00"
        ):
            close = last["price"]
        rows.append(
            dict(
                row,
                close=close,
                priceTime=last["time"] if close else "",
                source=last["source"] if close else "",
                rate=(round(100 * (close / row["start"] - 1), 6) if close else None),
            )
        )

    def group(buy):
        entries = [r["rate"] for r in rows if r["buy"] == buy]
        valid = [v for v in entries if v is not None]
        return dict(
            total=len(entries),
            count=len(valid),
            up=sum(x > 0 for x in valid),
            rate=round(fsum(valid) / len(valid), 4) if valid else None,
        )

    choice, others = group(True), group(False)
    ok = all(x["count"] and x["count"] == x["total"] for x in (choice, others))
    return dict(
        day=today["day"],
        number=sample["number"],
        now=sample["now"],
        buy=choice,
        other=others,
        difference=round(choice["rate"] - others["rate"], 4) if ok else None,
    ), rows


def compact(s, result):
    days = s["daily"]
    return dict(
        model=s["model"].get("model", ""),
        provider=s["model"].get("providerName", ""),
        capital=s["config"]["capital"],
        days=len(days),
        observed=sum(bool(d["decisions"]) for d in days),
        gaps=sum(bool(d["notes"]) for d in days),
        lastSeen=s["clock"],
        **{
            k: result[k]
            for k in ("rate", "drawdown", "excess", "fees", "count", "benchmark", "realized", "floating")
        },
    )
