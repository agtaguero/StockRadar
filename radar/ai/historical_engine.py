"""Frozen, non-interactive historical environments for local and cloud decisions.

Preparing a case does no network I/O. Release the read connection before the
first request. A preview and its execution share exactly one immutable snapshot.
"""

from dataclasses import dataclass

from radar.ai import anonymous_protocol as blind
from radar.backtest import portfolio_book as book54
from radar.market import dataset as point52
from radar.market import execution as execution16
from radar.market import inputs as research50
from radar.strategy import expressions as expr54
from radar.strategy import factors
from radar.strategy import formulas as formula26
from radar.strategy import versions as strategy

CHOICES = {"fixed": "固定规则 · 本机回放", "sample": "协议演练 · 不联网", "cloud": "云模型 · 逐日操盘"}
SELECTION = {"short": "公开指标预筛 · 最多 40 只", "all": "全部可用股票 · 分组评审"}
PUBLIC = set(blind.FEATURES.values())
MAX_CELLS = 150000


def available(db):
    fixed = {f"built-{k}": v["name"] for k, v in factors.TEMPLATES.items()}
    fixed.update(
        {
            f"saved-{r['id']}": f"我的 · {r['name']} v{r['revision']} (#{r['id']})"
            for r in strategy.saved(db)
        }
    )
    fixed.update({f"rule-{r['id']}": "策略工坊 · " + r["name"] for r in formula26.saved(db)})
    return fixed


def local_spec(db, key, pool, capital, costs):
    if not isinstance(key, str) or key not in available(db):
        raise ValueError("请选择已保存或内置的固定规则")
    kind, val = key.split("-", 1)
    rule = None
    if kind == "saved":
        version = strategy.load(db, int(val))
        spec = version["spec"]
        if spec["pool"] != pool or spec["capital"] != capital or spec["costs"] != costs:
            raise ValueError("我的策略须沿用保存时的范围、资金和费用。需要修改时请另存版本。")
    else:
        spec = strategy.build(val if kind == "built" else "balance", pool)
        spec.update(capital=capital, costs=costs)
        if kind == "rule":
            rule = next(v for v in formula26.saved(db) if v["id"] == int(val))
            spec.update(
                name=rule["name"],
                stopLoss=rule["stopLoss"],
                takeProfit=rule["takeProfit"],
                rotate=False,
                rebalance=1,
                hold=0,
            )
    return dict(spec=strategy.validate(spec), rule=rule, fingerprint=strategy.digest(rule or spec))


def parameters(db, x, *, plan=False):
    if not isinstance(x, dict):
        raise ValueError("请先设定实验参数")
    kind = x.get("kind", "fixed")
    pool = x.get("pool", "market")
    capital = x.get("capital", 100000)
    selection = x.get("selection", "short")
    if kind not in tuple(CHOICES) or selection not in tuple(SELECTION):
        raise ValueError("请核对实验类型和候选范围")
    if kind != "fixed" and pool != "market":
        raise ValueError("逐日协议只接受沪深收盘留档，禁止使用自选、持仓或个人名单")
    if type(capital) is not int or not 1000 <= capital <= 100_000_000:
        raise ValueError("虚拟资金为 1,000 至一亿元的整数")
    p = dict(
        kind=kind,
        selection=selection,
        pool=pool,
        capital=capital,
        cutoff="23:59",
        status="known",
        start=x.get("start"),
        end=x.get("end"),
        basis="strict",
        costs=execution16.validate_costs(x.get("costs")),
    )
    if kind == "fixed":
        if x.get("useSaved") is True:
            fixed = x.get("fixed")
            if (
                not isinstance(fixed, str)
                or not fixed.startswith("saved-")
                or fixed not in available(db)
            ):
                raise ValueError("已保存的策略版本不存在")
            v = strategy.load(db, int(fixed.split("-")[1]))["spec"]
            pool, capital = v["pool"], v["capital"]
            p.update(pool=pool, capital=capital, costs=v["costs"])
        p["local"] = local_spec(db, x.get("fixed", "built-balance"), pool, capital, p["costs"])
        p.update({k: p["local"]["spec"][k] for k in ("cutoff", "status")})
        p["fixed"] = x.get("fixed", "built-balance")
    else:
        for k, default, a, b in (
            ("calls", 20, 1, 2000),
            ("tokens", 100000, 1000, 50_000_000),
            ("rateIn", 0, 0, 100000),
            ("rateOut", 0, 0, 100000),
        ):
            value = 0 if plan and k in ("rateIn", "rateOut") else x.get(k, default)
            if (
                not factors.valid_number(value)
                or k in ("calls", "tokens")
                and type(value) is not int
                or not a <= value <= b
            ):
                raise ValueError("请核对调用次数、令牌上限和百万令牌价格")
            p[k] = value
        if plan:
            p["plan"] = True
        if kind == "cloud" and not plan and (p["rateIn"] <= 0 or p["rateOut"] <= 0):
            raise ValueError("请填写当前服务商输入和输出的每百万令牌价格，供本机估算")
        p["sample"] = kind == "sample"
    return p


@dataclass(slots=True)
class World:
    meta: dict
    days: list
    index: dict
    rows: dict
    events: dict
    fingerprint: str
    ids: blind.Identifiers
    bins: dict
    program: object = None
    legacy: dict | None = None


def _legacy(data, rule):
    lengths = [formula26._max_daily(v) for v in (rule["buy"], rule.get("sell")) if v]
    n = 251 if None in lengths else max(2, max(lengths))
    if n > 251:
        raise ValueError("该工坊策略预热超过 251 日，请在原策略回测中验证")
    result = {d: {} for d in data.days}
    for p in data.points(n):
        if not p.usable or not p.bars:
            continue
        series = formula26.prepare_series(p.bars, p.day)
        match = series.evaluate(rule, p.day)
        sell = series.evaluate(rule, p.day, "sell") if rule["sell"] else {}
        result[p.day][p.code] = (match["available"], match["matched"], sell.get("matched", False))
    return result


def prepare(path, mode, settings, token, post, extra=()):
    days = point52.span(settings["start"], settings["end"], point52.history30._clock(mode)[1])
    if not 2 <= len(days) <= 60:
        raise ValueError("逐日实验为 2 至 60 个交易日，最后一天结算")
    with research50.read(path) as db:
        data = point52.Dataset(db, mode, settings, token, lambda s: post("progress", s))
        if data.missing:
            raise ValueError(
                f"{data.missing[0]} 等 {len(data.missing)} 天没有当时的成员档案，请先到数据体检选择连续区间"
            )
        if not data.codes or len(data.codes) * len(data.days) > MAX_CELLS:
            raise ValueError("需有效成员，单次不超过 15 万个股票交易日")
        events, _ = book54.events_for(data)
        local = settings.get("local")
        fields = set(PUBLIC) | set(extra)
        program = legacy = None
        if local:
            spec = local["spec"]
            program = expr54.Program(spec["custom"])
            fields |= factors.inputs(spec) | program.inputs | {g["key"] for g in spec["exits"]}
            if local["rule"]:
                legacy = _legacy(data, local["rule"])
        rows = dict(book54.stream(data, fields, events, program))
        index = data.benchmark()
        meta = data.metadata
    day_hash = []
    ids = blind.Identifiers()
    buckets = {}
    meta["counts"] = []
    for d in days:
        point52.check(token)
        active = {c: s for c, s in rows[d].items() if s.member}
        public = blind.features(active, ids)
        buckets[d] = public
        meta["counts"].append(dict(day=d, members=len(active), eligible=len(public)))
        if not public:
            raise ValueError(f"{d} 没有可用的收盘样本，无法逐日实验")
        # Hash the underlying common public data, not private formulas or ephemeral IDs.
        day_hash.append(
            strategy.digest(
                [
                    (
                        c,
                        s.reason,
                        s.industry,
                        s.bar,
                        {k: v for k, v in s.features.items() if k in PUBLIC},
                        s.opening,
                    )
                    for c, s in active.items()
                ]
            )
        )
    fingerprint = strategy.digest(
        [days, day_hash, index, events, settings["pool"], settings["cutoff"], settings["status"]]
    )
    return World(meta, days, index, rows, events, fingerprint, ids, buckets, program, legacy)


def preview(world, p):
    meta = world.meta
    if p["kind"] == "fixed":
        spec = p["local"]["spec"]
        return dict(
            meta=meta,
            fingerprint=world.fingerprint,
            name=spec["name"],
            spec=spec,
            original=p["local"]["rule"],
            kind="fixed",
            cap=0,
            rule=p["local"]["fingerprint"],
            legacy=bool(p["local"]["rule"]),
        )
    mode = p["selection"]
    size = [len(world.bins[d]) for d in world.days[:-1]]
    cap = sum(blind.upper(n, mode) for n in size)
    if p["sample"]:
        p["calls"] = max(cap, p["calls"])
    features = world.bins[world.days[0]]
    first = blind.bins(features, mode, {})
    stage = "scout" if len(first) > blind.FINAL else "decide"
    packet = blind.request(1, stage, first[: blind.BATCH], features, dict(cash=100, positions={}))
    # Conservative planning estimate, explicitly not a hard billing cap.
    estimated = round(
        cap
        * (p["rateIn"] * (1000 + min(max(size), blind.BATCH) * 42) + p["rateOut"] * 2048)
        / 1_000_000,
        5,
    )
    return dict(
        meta=meta,
        fingerprint=world.fingerprint,
        kind=p["kind"],
        capital=p["capital"],
        costs=p["costs"],
        cap=cap,
        calls=p["calls"],
        tokens=p["tokens"],
        rateIn=p["rateIn"],
        rateOut=p["rateOut"],
        estimate=None if p.get("plan") else estimated,
        selection=mode,
        system=blind.SYSTEM,
        first=strategy.canonical(packet),
        limit=None if p.get("plan") else 2048,
        allowed=p["sample"] or cap <= p["calls"],
    )


def fixed_decision(world, day, p, book, token):
    local = p["local"]
    spec = local["spec"]
    rows = world.rows[day]
    if not local["rule"]:
        ranked = factors.rank(rows, spec, fields=world.program.fields, token=token)
        if p.get("contest") and p["selection"] == "short":
            common = {world.ids.map[k] for k in blind.bins(world.bins[day], "short", {})}
            ranked = [v for v in ranked if v["code"] in common]
            for i, v in enumerate(ranked):
                if v["eligible"]:
                    v.update(picked=i < spec["limit"], rank=i + 1)
        complete = any(v["score"] is not None and v["coverage"] >= spec["minCoverage"] for v in ranked)
        book54.fixed(book, rows, spec, ranked, complete=complete, fields=world.program.fields)
        return complete
    decisions = world.legacy[day]
    orders = []
    for c, lot in sorted(book.lots.items()):
        why = book54.risk(lot, day, spec)
        if not why and decisions.get(c, (False, False, False))[2]:
            why = "已保存的工坊退出条件成立"
        if why:
            lot.pending = why
            orders.append(book54.order(c, "sell", why))
    # Technical rules have no inherent cross-sectional ordering.
    for c in sorted(
        c for c, a in decisions.items() if a[1] and c not in book.lots and not rows[c].reason
    )[:10]:
        orders.append(book54.order(c, "buy", "工坊入场成立 · 同日按代码取前十"))
    book.place(orders, note="" if orders else "本日没有可执行的工坊信号")
    return any(v[0] for v in decisions.values())


def run(world, p, token, post, ask=None):
    sample = p["kind"] == "sample"
    local = p.get("local")
    agent = None if local else blind.Agent(p, world.ids, ask)
    spec = (
        local["spec"]
        if local
        else dict(capital=p["capital"], costs=p["costs"], maxPositions=5, maxWeight=20, industryCap=40)
    )
    book = book54.Book(spec, world.events)
    ok = 0
    state = "done"
    problem = ""
    rejected = []
    for i, day in enumerate(world.days):
        try:
            point52.check(token)
            if hasattr(token, "checkpoint"):
                token.checkpoint()
            post("progress", f"第 {i + 1} / {len(world.days)} 日 · 核对成交与收盘证据")
            rows = world.rows[day]
            book.open(day, rows)
            book.close(day, rows, world.index.get(day))
            if i + 1 == len(world.days):
                book.place([], note="末日结算，不再请求次日操作")
            elif local:
                ok += fixed_decision(world, day, p, book, token)
            else:
                orders, note, count = agent.decide(world.bins[day], i + 1, book)
                book.place(orders, note=note, considered=count)
                ok += 1
        except blind.Rejected as exc:
            rejected.append(dict(day=day, reason=str(exc)))
            book.place([], note="回答未采用 · " + str(exc), invalid=True)
            if len(rejected) >= 3:
                state = "partial"
                problem = "本轮累计三次无效回答，已停止请求"
                break
        except (InterruptedError, blind.Budget) as exc:
            state = "stopped" if isinstance(exc, InterruptedError) else "budget"
            problem = "已停止，保留已完成的账本" if state == "stopped" else str(exc)
            break
    if state == "done" and ok != len(world.days) - 1:
        state = "partial"
        problem = "有未回答或不能评分的交易日，结果不完整"
    result = book.result() if book.curve else None
    return dict(
        meta=world.meta,
        fingerprint=world.fingerprint,
        kind=p["kind"],
        state=state,
        issue=problem,
        ready=ok,
        rejected=rejected,
        sample=sample,
        selection=p["selection"] if not local or p.get("contest") else "",
        usage=agent.stats if agent else blind.totals(),
        audit=agent.audit if agent else [],
        aliases=world.ids.map if agent or (p.get("contest") and p["selection"] == "short") else {},
        ledger=result,
        parameters=p,
    )
