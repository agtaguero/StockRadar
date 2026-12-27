"""Blind replay of the common historical inputs of a completed experiment.

The full market and identity map are private. Each committed decision persists
a very small past slice (held names and requested orders only). Rebuilding a
book after a restart is therefore bounded by the user's own actions, not by
the number of names in the original market. There is no model transport here.
"""

import hashlib
import json
import secrets
from types import SimpleNamespace

from radar.ai import anonymous_protocol, historical_engine, historical_trials
from radar.backtest import portfolio_book, run_history
from radar.base import timing
from radar.market import dataset, inputs
from radar.strategy import versions

PAGE = 16
SORT = tuple(anonymous_protocol.LABELS)
REASONS = {
    "trend": "跟随趋势",
    "strength": "观察短期强弱",
    "value": "估值与经营",
    "flow": "跟踪资金",
    "control": "控制风险",
    "review": "等待更多证据",
    "mix": "调整组合",
}
MAX_ORDERS = 20


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS scenarios59(
        source INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL, body BLOB NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS frames59(
        source INTEGER NOT NULL, step INTEGER NOT NULL, body BLOB NOT NULL,
        PRIMARY KEY(source,step)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS drills59(
        id INTEGER PRIMARY KEY, source INTEGER NOT NULL, parent INTEGER, updated TEXT NOT NULL,
        step INTEGER NOT NULL, count INTEGER NOT NULL, score TEXT, seed TEXT NOT NULL, path BLOB NOT NULL)""")


def ident(k):
    if type(k) is not int or not 0 < k < 2**53:
        raise ValueError("所选练习或实验编号无效")
    return k


def stamp():
    return timing.now().isoformat(" ", timespec="seconds")


def home(db):
    sources = [
        dict(
            id=r["id"],
            kind=historical_engine.CHOICES[r["kind"]],
            first=r["first"],
            last=r["last"],
            scope=r["scope"],
            name=r["name"],
        )
        for r in historical_trials.recent(db, 200)
        if r["state"] == "done" and r["kind"] in historical_engine.CHOICES
    ]
    query = "SELECT id,source,parent,updated,step,count,score FROM drills59 ORDER BY id DESC LIMIT 100"
    rounds = [
        dict(id=i, source=k, parent=p, updated=t, step=a, count=b, score=json.loads(s) if s else None)
        for i, k, p, t, a, b, s in db.execute(query)
    ]
    return dict(
        sources=sources,
        rounds=rounds,
        labels=anonymous_protocol.LABELS,
        fields=list(SORT),
        reasons=REASONS,
    )


def _selection(original, world, d, lookup):
    available = {world.ids.map[k]: v for k, v in world.bins[d].items()}
    if original.get("selection") == "short" and len(available) > anonymous_protocol.SHORT:
        # The protocol breaks level ties by its original, randomly assigned IDs.
        # Re-assigning those IDs today would create a slightly different universe.
        if not all(c in lookup for c in available):
            raise ValueError("旧对照缺少原始预筛编号，不能复原同一名单。请选完整实验")
        mapped = {lookup[c]: values for c, values in available.items()}
        eligible = {original["aliases"][k] for k in anonymous_protocol.bins(mapped, "short", {})}
        return {c: r for c, r in available.items() if c in eligible}
    return available


def prepare(path, mode, source, token, post):
    """Worker only. Verify the original common-data digest before freezing local frames."""
    source = ident(source)
    with inputs.read(path) as db:
        row = db.execute("SELECT state FROM experiments55 WHERE id=?", (source,)).fetchone()
        if not row or row[0] != "done":
            raise ValueError("只能从已完整结算的实验开始")
        r = historical_trials.archived(db, source)
        meta = r["meta"]
        if r["state"] != "done" or not r["ledger"] or meta["mode"] != mode or meta["basis"] != "strict":
            raise ValueError("原记录缺少完整的当时行情和账本")
        if db.execute(
            "SELECT 1 FROM scenarios59 WHERE source=? AND fingerprint=?", (source, r["fingerprint"])
        ).fetchone():
            return dict(source=source, fingerprint=r["fingerprint"])
    p = r["parameters"]
    # Build the common public view without re-running a private strategy or model.
    data = {k: p[k] for k in ("start", "end", "basis", "pool", "cutoff", "status")}
    world = historical_engine.prepare(path, mode, data, token, post)
    if world.fingerprint != r["fingerprint"]:
        raise ValueError("现有历史资料与原实验摘要不一致，不能按相同条件练习。请另开一轮实验")
    if r["kind"] == "fixed":
        rules = {
            k: p["local"]["spec"][k]
            for k in ("capital", "costs", "maxPositions", "maxWeight", "industryCap")
        }
    else:
        rules = dict(
            capital=p["capital"], costs=p["costs"], maxPositions=5, maxWeight=20, industryCap=40
        )
    archive = dict(
        days=world.days,
        events={c: a for c, a in world.events.items() if a},
        index=world.index,
        rules=rules,
        kind=r["kind"],
        selection=r["selection"],
        fingerprint=r["fingerprint"],
    )
    mapping = {v: k for k, v in r["aliases"].items()}
    frames = []
    for n, d in enumerate(world.days):
        dataset.check(token)
        post("progress", f"校验匿名练习资料 · {n + 1} / {len(world.days)}")
        choices = _selection(r, world, d, mapping) if n < len(world.days) - 1 else {}
        # Retain non-members too for any positions which leave the next day's pool.
        frame = {}
        for c, item in world.rows[d].items():
            frame[c] = [
                item.name,
                item.industry,
                item.member,
                item.reason,
                item.opening,
                item.bar,
                choices.get(c),
            ]
        frames.append(run_history.pack(frame))
    return dict(
        source=source, fingerprint=r["fingerprint"], meta=run_history.pack(archive), frames=frames
    )


def _new(db, source, count, parent=None):
    return db.execute(
        """INSERT INTO drills59(source,parent,updated,step,count,seed,path)
            VALUES(?,?,?,0,?,?,?)""",
        (source, parent, stamp(), count, secrets.token_hex(16), run_history.pack([])),
    ).lastrowid


def begin(db, case):
    k = case["source"]
    with db:
        if "meta" in case:
            db.execute("INSERT INTO scenarios59 VALUES(?,?,?)", (k, case["fingerprint"], case["meta"]))
            db.executemany(
                "INSERT INTO frames59 VALUES(?,?,?)", ((k, i, v) for i, v in enumerate(case["frames"]))
            )
        meta = _scenario(db, k)
        if case["fingerprint"] != meta["fingerprint"]:
            raise ValueError("原实验已变动，请检查存档")
        return _new(db, k, len(meta["days"]) - 1)


def _scenario(db, source):
    row = db.execute("SELECT body FROM scenarios59 WHERE source=?", (source,)).fetchone()
    if not row:
        raise ValueError("找不到原练习资料")
    return run_history.unpack(row[0])


def _frame(db, k, step):
    row = db.execute("SELECT body FROM frames59 WHERE source=? AND step=?", (k, step)).fetchone()
    if not row:
        raise ValueError("原练习缺少交易日，已停止")
    return run_history.unpack(row[0])


def _alias(seed, c):
    # New per-attempt names. Do not leak the experiment's cloud aliases or stock codes.
    b = hashlib.sha256((seed + c).encode()).digest()
    return "".join(chr(65 + i % 26) for i in b[:9])


def _load(db, key):
    row = db.execute(
        "SELECT source,parent,step,count,seed,path FROM drills59 WHERE id=?", (ident(key),)
    ).fetchone()
    if not row:
        raise ValueError("找不到练习，请检查资料库")
    source, parent, step, count, seed, path = row
    meta = _scenario(db, source)
    moves = run_history.unpack(path)
    if len(moves) != step or step > count or len(meta["days"]) != count + 1:
        raise ValueError("练习进度和历史记录不一致")
    return SimpleNamespace(
        id=key,
        source=source,
        parent=parent,
        step=step,
        count=count,
        seed=seed,
        moves=moves,
        meta=meta,
        frame=_frame(db, source, step),
    )


def _apply(book, meta, step, frame):
    d = meta["days"][step]
    rows = {
        c: SimpleNamespace(name=v[0], industry=v[1], member=v[2], reason=v[3], opening=v[4], bar=v[5])
        for c, v in frame.items()
    }
    book.open(d, rows)
    book.close(d, rows, meta["index"].get(d))


def _needed(book):
    return set(book.lots) | {r["code"] for r in book.queue}


def _subset(frame, codes):
    return {c: frame[c] for c in sorted(codes) if c in frame}


def _restore(game):
    meta = game.meta
    book = portfolio_book.Book(meta["rules"], meta["events"])
    for j, turn in enumerate(game.moves):
        _apply(book, meta, j, turn["used"])
        book.place(turn["orders"], note=turn["reason"])
    before = _needed(book)
    _apply(book, meta, game.step, _subset(game.frame, before))
    return book, before


def _paginate(public, x):
    order = x.get("order", "trend")
    reverse = x.get("desc", True)
    page = x.get("page", 0)
    term = x.get("term", "")
    if (
        order not in SORT
        or type(reverse) is not bool
        or type(page) is not int
        or page < 0
        or not isinstance(term, str)
        or len(term) > 18
    ):
        raise ValueError("请核对排行与页码")
    term = term.strip().upper()
    index = SORT.index(order)

    candidates = public["candidates"]
    total = len(candidates)
    if term:
        candidates = [item for item in candidates if term in item["key"]]
    sign = -1 if reverse else 1
    candidates.sort(key=lambda a: (a["bins"][index] is None, sign * (a["bins"][index] or 0), a["key"]))
    pages = max(1, (len(candidates) + PAGE - 1) // PAGE)
    page = min(page, pages - 1)
    return dict(
        public["summary"],
        order=order,
        desc=reverse,
        term=term,
        pages=pages,
        page=page,
        total=total,
        matched=len(candidates),
        rows=candidates[page * PAGE : (page + 1) * PAGE],
    )


def _anonymous(game, book):
    groups = {}

    def key(c):
        return _alias(game.seed, c)

    def sector(name):
        if name not in groups:
            groups[name] = "同组 " + _alias(game.seed, "industry-" + name)[:5] if name else "未知组"
        return groups[name]

    def row(c):
        v = game.frame.get(c)
        return dict(key=key(c), bucket=sector(v[1] if v else ""), bins=v[6] if v else None)

    candidates = [row(c) for c, v in game.frame.items() if v[6] and c not in book.lots]
    held = [
        dict(
            row(c),
            weight=portfolio_book.percent(lot.value, book.equity),
            days=lot.age,
            change=portfolio_book.percent(lot.value + lot.dividends - lot.cost, lot.cost),
            missing=lot.price_date != book.day,
        )
        for c, lot in book.lots.items()
    ]
    updates = [
        dict(key=key(r["code"]), side=r["side"], ok=r["ok"])
        for r in book.orders
        if r["date"] == book.day
    ]
    # A very narrow public surface. In particular no ledger, ticker, calendar,
    # company data, order text, forecast or reference outcome before settlement.
    summary = dict(
        id=game.id,
        step=game.step,
        count=game.count,
        done=False,
        held=held,
        updates=updates,
        nav=book.curve[-1]["returnPct"],
        cash=portfolio_book.percent(book.cash, book.equity),
        rules=game.meta["rules"],
    )
    return dict(summary=summary, candidates=candidates)


def _settled(db, game, book, x):
    book.place([], note="末日结算")
    result = book.result()
    other = historical_trials.archived(db, game.source)
    if other["fingerprint"] != game.meta["fingerprint"]:
        raise ValueError("原实验记录已变更")
    reference = other["ledger"]
    mine = result["metrics"]
    theirs = reference["metrics"]
    ok = not (mine["stale"] or theirs["stale"])
    turns = []
    for j, v in enumerate(result["decisions"][:-1]):
        d = game.meta["days"][j]
        day = game.meta["days"][j + 1]
        original = reference["decisions"][j]
        if original["day"] != d:
            raise ValueError("原实验交易日不一致，无法比较")

        def orders(decision):
            return [dict(code=o["code"], side=o["side"], why=o["why"]) for o in decision["orders"]]

        turns.append(
            dict(
                day=d,
                next=day,
                mine=orders(v),
                note=v["note"],
                other=orders(original),
                otherNote=original.get("note", ""),
                pnl=result["curve"][j + 1]["returnPct"],
                original=reference["curve"][j + 1]["returnPct"],
            )
        )
    return dict(
        id=game.id,
        parent=game.parent,
        step=game.step,
        count=game.count,
        done=True,
        source=game.source,
        kind=historical_engine.CHOICES[other["kind"]],
        first=game.meta["days"][0],
        last=game.meta["days"][-1],
        fingerprint=game.meta["fingerprint"],
        metrics=mine,
        reference=theirs,
        curve=result["curve"],
        turns=turns,
        comparable=ok,
        gap=round(mine["returnPct"] - theirs["returnPct"], 6) if ok else None,
        names={_alias(game.seed, c): c for c in {o["code"] for o in result["orders"]}},
        ledger=run_history.table(result, x.get("tab", "orders"), x.get("page", 0)),
    )


def view(db, x, cache=None):
    # Keep at most one anonymous day, never a second raw frame. The study
    # service owns the cache and clears it when switching/locking libraries.
    key = ident(x.get("id"))
    if cache and cache["id"] == key:
        status = db.execute("SELECT seed,step FROM drills59 WHERE id=?", (key,)).fetchone()
        if status and tuple(status) == cache["stamp"]:
            return _paginate(cache["public"], x)
    if cache is not None:
        cache.clear()
    g = _load(db, key)
    book, _ = _restore(g)
    if g.step == g.count:
        return _settled(db, g, book, x)
    public = _anonymous(g, book)
    if cache is not None:
        cache.update(id=g.id, stamp=(g.seed, g.step), public=public)
    return _paginate(public, x)


def _why(x):
    tag = x.get("tag")
    note = x.get("note", "")
    if (
        tag not in tuple(REASONS)
        or not isinstance(note, str)
        or len(note) > 220
        or any(not c.isprintable() and c not in "\n\t　" for c in note)
    ):
        raise ValueError("请记录决策依据，补充说明最多 220 字")
    return REASONS[tag] + (" · " + note.strip() if note.strip() else "")


def advance(db, x, cache=None):
    game = _load(db, x.get("id"))
    if type(x.get("step")) is not int or game.step != x["step"] or game.step >= game.count:
        raise ValueError("进度已改变，请重新打开练习，不能重复提交")
    reason = _why(x)
    commands = x.get("orders")
    if not isinstance(commands, list) or len(commands) > MAX_ORDERS:
        raise ValueError(f"每天最多 {MAX_ORDERS} 条指令")
    book, before = _restore(game)
    book_codes = {c for c, v in game.frame.items() if v[6]} | set(book.lots)
    lookup = {_alias(game.seed, c): c for c in book_codes}
    if len(lookup) != len(book_codes):
        raise ValueError("匿名编号冲突，请重新开始")
    orders = []
    chosen = set()
    for entry in commands:
        if not isinstance(entry, dict) or not isinstance(entry.get("key"), str):
            raise ValueError("请检查选择的匿名股票")
        code = lookup.get(entry["key"])
        if not code or code in chosen:
            raise ValueError("请选择未重复的可用编号")
        chosen.add(code)
        side = entry.get("side")
        if side == "sell" and code in book.lots:
            orders.append(portfolio_book.order(code, "sell", reason))
        elif side == "buy" and code not in book.lots and game.frame[code][6]:
            size = entry.get("size")
            if type(size) is not int or not 1 <= size <= game.meta["rules"]["maxWeight"]:
                raise ValueError("拟买入比例超出原实验限制")
            orders.append(portfolio_book.order(code, "buy", reason, size=size))
        else:
            raise ValueError("只能买候选或卖出已有持仓")
    game.moves.append(dict(orders=orders, reason=reason, used=_subset(game.frame, before | chosen)))
    new_step = game.step + 1
    score = None
    if new_step == game.count:
        game.frame = _frame(db, game.source, new_step)
        game.step = new_step
        final, _ = _restore(game)
        score = versions.canonical(final.result()["metrics"])
    with db:
        updated = db.execute(
            """UPDATE drills59 SET step=?,updated=?,path=?,score=? WHERE id=? AND step=?""",
            (new_step, stamp(), run_history.pack(game.moves), score, game.id, x["step"]),
        )
        if updated.rowcount != 1:
            raise ValueError("练习进度已更新")
    return view(db, dict(id=game.id), cache)


def retry(db, key):
    old = _load(db, key)
    if old.step != old.count:
        raise ValueError("请先完成练习再重练")
    with db:
        return _new(db, old.source, old.count, old.id)
