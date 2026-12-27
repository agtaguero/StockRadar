"""Account marks for the five-session report. This is a local, read-only chart boundary."""

from radar.market.snapshots import INDEX


def capture(s, quotes, point, previous, count):
    """Keep each execution sample plus the last mark of a minute. Pin both drawdown endpoints."""
    track = s["trajectory"]
    meta = s.setdefault("traceMeta", dict(seq=len(track)))
    meta["seq"] += 1
    book = s["book"]
    latest = quotes.get(INDEX)
    current = latest and s["index"].get("asof") == latest["time"]
    record = dict(
        seq=meta["seq"],
        time=s["lastMark"],
        equity=point["equity"],
        rate=point["rate"],
        benchmark=point["benchmark"] if current else None,
        carried=sum(c not in quotes or c in s["frozen"] for c in book["holdings"]),
    )
    if len(book["trades"]) > count:
        record["fills"] = [count, len(book["trades"])]
    if point["equity"] == book["peak"]:
        # Use the last visit to the peak before a fall. Do not infer missing peaks for old books.
        meta["high"] = record
    if point["drawdown"] > previous:
        high = meta.get("high")
        meta["worst"] = dict(
            peak=high if high and high["equity"] == book["peak"] else None,
            peakValue=book["peak"],
            trough=record,
            rate=point["drawdown"],
        )
    if track and not track[-1].get("fills") and track[-1]["time"][:16] == record["time"][:16]:
        track[-1] = record
    else:
        track.append(record)


def extrema(s):
    """Return the stored peak/trough only when backed by the same ledger drawdown."""
    risk = s.get("traceMeta", {}).get("worst")
    if not risk or risk["rate"] != s["book"]["drawdown"]:
        return None
    high = risk["peak"]
    low = risk["trough"]
    return dict(
        start=high["time"] if high else "",
        initial=high is None and risk["peakValue"] == s["config"]["capital"] * 100,
        end=low["time"],
        peak=high["seq"] if high else None,
        trough=low["seq"],
        peakValue=risk["peakValue"],
        lowValue=low["equity"],
        drop=risk["peakValue"] - low["equity"],
        rate=risk["rate"],
        carried=bool(low["carried"] or (high and high["carried"])),
    )


def view(s):
    """Build compact chart data only on the report tab. All fills point to this experiment's evidence."""
    risk = extrema(s)
    points = {r.get("seq", i): r for i, r in enumerate(s["trajectory"], 1)}
    if risk:
        saved = s["traceMeta"]["worst"]
        for r in (saved["peak"], saved["trough"]):
            if r:
                points[r["seq"]] = r
    rows = []
    links = {}
    trades = s["book"]["trades"]
    for seq, r in sorted(points.items()):
        rows.append([seq, r["time"], r["equity"], r["rate"], r["benchmark"], r.get("carried")])
        if "fills" in r:
            first, end = r["fills"]
            links[str(seq)] = [
                {
                    key: t[key]
                    for key in (
                        "decision",
                        "time",
                        "code",
                        "name",
                        "side",
                        "qty",
                        "price",
                        "fees",
                        "cashFlow",
                    )
                }
                for t in trades[first:end]
            ]
    return dict(
        points=rows, links=links, worst=risk, legacy=any("seq" not in r for r in points.values())
    )
