"""Anonymous first-look practice on archived decision inputs. Read-only, never invokes a model."""

import json
import math
import secrets
from datetime import datetime, time

from radar.ai import audit, decision_protocol
from radar.ai import example as demo_session
from radar.backtest import five_sessions
from radar.market import snapshots
from radar.research import screen_inputs

OP = "pickLesson50"
LIMIT = decision_protocol.MAX_ORDERS
# No strings from a provider or a model, dates, ranks, holdings, or subsequent quotes in a question.
FIELDS = (
    "price",
    "pct",
    "amountYi",
    "rangePct",
    "turnoverPct",
    "openPct",
    "location",
    "pct5",
    "pct20",
    "volRatio",
    "peHint",
    "pbHint",
    "roe",
    "profitGrowth",
    "liveMainWan",
    "flowWan",
    "debt",
    "revenueGrowth",
    "margin",
    "drawdown60",
    "ma20",
)
INVALID = "首轮选股档案不完整或不一致"
EXPIRED = "这次练习已结束或题目已变，请重新打开"


def _valid(condition):
    if not condition:
        raise ValueError(INVALID)


def _at(value, day):
    t = datetime.fromisoformat(value)
    _valid(not t.tzinfo and value == snapshots.stamp(t) and value[:10] == day)
    return t


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _indexed(rows):
    _valid(isinstance(rows, list))
    out = {}
    for row in rows:
        code = row["code"]
        _valid(snapshots.stock(code) and code not in out)
        out[code] = row
    return out


def _basis(order, row):
    # Only carry numeric claims with their original timing into the answer.
    names = order["basis"]
    _valid(isinstance(names, list) and 2 <= len(names) <= 4 and len(set(names)) == len(names))
    facts = order["evidence"]
    _valid([fact["field"] for fact in facts] == names)
    results = []
    for fact in facts:
        k = fact["field"]
        _valid(k in decision_protocol.DECISION_UNITS and _number(row[k]) and row[k] == fact["value"])
        results.append(
            dict(label=decision_protocol.DECISION_UNITS[k], value=row[k], asof=fact.get("asof", ""))
        )
    return results


def _pair(day, records, example):
    """Check membership and price against the original decision, never today's library."""
    choice = day["choice"]
    d = day["day"]
    now = _at(choice["now"], d)
    _valid(len(records) == 2 and all(r["number"] == choice["number"] for r in records))
    events = {r["kind"]: r for r in records}
    dec, comp = events["decision"], events["compare"]
    accepted = _at(dec["time"], d)
    packet, answer = dec["request"], dec["answer"]
    _valid(
        comp["choice"] == choice
        and choice["day"] == d
        and packet["now"] == choice["now"]
        and now <= accepted
    )
    _valid(all(isinstance(answer[k], str) and answer[k].strip() for k in ("view", "risk")))
    held = packet["positions"]
    _valid(isinstance(held, dict))
    inputs = _indexed(packet["rows"])
    orders = _indexed(answer["orders"])
    endings = _indexed(comp["rows"])
    _valid(
        0 < len(endings) <= screen_inputs.MAX_RESEARCH
        and len(endings) == choice["buy"]["total"] + choice["other"]["total"]
    )
    _valid(orders.keys() <= inputs.keys() and len(orders) <= LIMIT)
    _valid(isinstance(day["closes"], list))
    rows = []
    for code, record in endings.items():
        r = inputs[code]
        tick = _at(r["at"], d)
        _valid(
            code not in held
            and (
                time(9, 30) <= tick.time() < time(11, 30)
                or time(13) <= tick.time() < five_sessions.CUTOFF
            )
            and tick <= now
            and 0 <= (accepted - tick).total_seconds() <= screen_inputs.STALE_SECONDS
        )
        _valid(r["at"] == record["at"] and r["name"] == record["name"] and r["price"] == record["start"])
        _valid(
            _number(r["price"]) and r["price"] > 0 and isinstance(r["name"], str) and r["name"].strip()
        )
        order = orders.get(code, {})
        _valid(not order or order.get("side") in ("buy", "sell"))
        buy = order.get("side") == "buy"
        if buy:
            _valid(all(isinstance(order[k], str) and order[k].strip() for k in ("why", "risk")))
        _valid(record["buy"] is buy)
        close = record["close"]
        rate = None
        if close is not None:
            end = _at(record["priceTime"], d)
            _valid(
                code in day["closes"]
                and _number(close)
                and close > 0
                and end.hour >= 15
                and isinstance(record["source"], str)
                and record["source"]
            )
            rate = round(100 * (close / r["price"] - 1), 6)
        _valid(rate == record["rate"])
        # Only these primitive observations can be sent to the anonymous view.
        given = {k: r[k] for k in FIELDS if _number(r.get(k))}
        given["time"] = r["at"][11:]
        rows.append(
            dict(
                given=given,
                name=r["name"],
                code="" if example else code,
                buy=buy,
                close=close,
                rate=rate,
                source=record["source"] if rate is not None else "",
                closeTime=record["priceTime"] if rate is not None else "",
                why=order.get("why", "") if buy else "",
                risk=order.get("risk", "") if buy else "",
                facts=_basis(order, r) if buy else [],
            )
        )
    for flag, key in [(True, "buy"), (False, "other")]:
        group = [r["rate"] for r in rows if r["buy"] is flag]
        prices = [v for v in group if v is not None]
        saved = choice[key]
        _valid(len(group) == saved["total"] and len(prices) == saved["count"])
        _valid(sum(v > 0 for v in prices) == saved["up"])
        _valid((round(math.fsum(prices) / len(prices), 4) if prices else None) == saved["rate"])
    secrets.SystemRandom().shuffle(rows)
    return dict(
        day=d,
        number=choice["number"],
        now=choice["now"],
        rows=rows,
        view=answer["view"],
        risk=answer["risk"],
    )


def _group(rows, indices):
    prices = [rows[i]["rate"] for i in indices if rows[i]["rate"] is not None]
    return dict(
        total=len(indices),
        priced=len(prices),
        mean=round(math.fsum(prices) / len(indices), 4)
        if prices and len(prices) == len(indices)
        else None,
    )


def _rounds(db, key):
    demo = key is None
    if demo:
        days, events = demo_session.practice()
    else:
        data = audit.read(db, key)
        status = db.execute("SELECT status FROM experiments50 WHERE id=?", (key,)).fetchone()[0]
        if status not in ("finished", "ended") or data.get("status") != status:
            raise ValueError("请在实验结束后再练习，不使用进行中的实验")
        days = data.get("daily")
        _valid(isinstance(data.get("dates"), list))
    _valid(isinstance(days, list) and len(days) <= 5)
    available = []
    for day in days:
        try:
            choice = day.get("choice")
            if not choice:
                continue
            n = choice["number"]
            _valid(type(n) is int and 0 < n <= 2**53 - 1)
            if demo:
                records = [
                    r for r in events if r.get("number") == n and r["kind"] in ("compare", "decision")
                ]
            else:
                _valid(day["day"] in data["dates"])
                records = []
                for stamp, kind, body in db.execute(
                    """SELECT time,kind,body FROM evidence50 WHERE owner=? AND number=?
                       AND kind IN ('decision','compare') LIMIT 3""",
                    (key, n),
                ):
                    rec = json.loads(body)
                    _valid(stamp == rec["time"] and kind == rec["kind"])
                    records.append(rec)
            pair = _pair(day, records, demo)
            _valid(not available or pair["day"] > available[-1]["day"])
            available.append(pair)
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            # Never replace missing or conflicting evidence with a different decision.
            continue
    if not available:
        raise ValueError("没有可核对的首轮候选。需要已结算、含未持有候选及原始判断的交易日")
    return available, len(days) - len(available)


class Lesson:
    """One ephemeral exercise per desktop. No disk state, no user text in the protocol."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.ticket = None
        self.rounds = []
        self.results = []
        self.at = 0
        self.skipped = 0
        self.example = False

    def _question(self):
        self.ticket = secrets.token_urlsafe(18)
        return dict(
            ticket=self.ticket,
            example=self.example,
            total=len(self.rounds),
            step=self.at + 1,
            skipped=self.skipped,
            limit=LIMIT,
            rows=[dict(r["given"]) for r in self.rounds[self.at]["rows"]],
        )

    def _answer(self, x):
        selected = x["selected"]
        day = self.rounds[self.at]
        rows = day["rows"]
        if (
            not isinstance(selected, list)
            or len(selected) > LIMIT
            or any(type(i) is not int or not 0 <= i < len(rows) for i in selected)
            or len(set(selected)) != len(selected)
            or x["skip"] is not (not selected)
        ):
            raise ValueError("请选择一至五只，或明确选择本次不选")
        peer = {i for i, r in enumerate(rows) if r["buy"]}
        mine, model = _group(rows, selected), _group(rows, peer)
        delta = None
        if mine["mean"] is not None and model["mean"] is not None:
            delta = round(mine["mean"] - model["mean"], 4)
        result = dict(
            day=day["day"], mine=mine, model=model, common=len(peer.intersection(selected)), delta=delta
        )
        self.results.append(result)
        pairs = [r["delta"] for r in self.results if r["delta"] is not None]
        return dict(
            day=day["day"],
            now=day["now"],
            number=day["number"],
            view=day["view"],
            risk=day["risk"],
            rows=[dict(r, chosen=i in selected) for i, r in enumerate(rows)],
            scores=list(self.results),
            comparable=len(pairs),
            mean=round(math.fsum(pairs) / len(pairs), 4) if pairs else None,
        )

    def request(self, db, x):
        if not isinstance(x, dict):
            raise ValueError(EXPIRED)
        if set(x) == {"example"} and x["example"] is True or set(x) == {"id"} and type(x["id"]) is int:
            self.reset()
            self.example = "example" in x
            self.rounds, self.skipped = _rounds(db, x.get("id"))
            return self._question()
        if not self.ticket or x.get("ticket") != self.ticket:
            raise ValueError(EXPIRED)
        if set(x) == {"ticket", "close"} and x["close"] is True:
            self.reset()
            return {}
        if len(self.results) == self.at and set(x) == {"ticket", "selected", "skip"}:
            return self._answer(x)
        if (
            len(self.results) > self.at
            and set(x) == {"ticket", "next"}
            and x["next"] is True
            and self.at + 1 < len(self.rounds)
        ):
            self.at += 1
            return self._question()
        raise ValueError(EXPIRED)
