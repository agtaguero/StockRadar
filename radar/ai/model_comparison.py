"""Paired historical trials. Shared observations, isolated decision state and cash."""

import json
import secrets
import statistics
import threading
from dataclasses import replace

from radar.ai import anonymous_protocol, historical_engine
from radar.ai import historical_trials as lab
from radar.backtest import portfolio_book
from radar.base import timing, usage
from radar.base.job_policy import BLOCKING
from radar.market import dataset, execution
from radar.strategy import expressions, factors
from radar.strategy import versions as strategy

PREVIEW = "contestPreview56"
JOB = "contestRun56"
JOBS = {PREVIEW, JOB}
OPERATIONS = {"contest56", "preview56", "run56", "pause56", "stop56", "discard56", "report56"}
RULES = dict(maxWeight=20, industryCap=40, maxPositions=5, cutoff="23:59", status="known", pool="market")
LIMIT = 5


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS contests56(
        id INTEGER PRIMARY KEY, created TEXT NOT NULL, body TEXT NOT NULL)""")


def periods(start, end, last, rounds):
    if type(rounds) is not int or not 1 <= rounds <= LIMIT:
        raise ValueError("请选择 1 至 5 轮连续、互不交叉的区间")
    length = len(dataset.span(start, end, last))
    if not 2 <= length <= 60:
        raise ValueError("每轮需要 2 至 60 个交易日")
    result = [(start, end)]
    for _ in range(rounds - 1):
        a = result[-1][0]
        result.append((dataset.previous(a, length), dataset.previous(a, 1)))
    return result[::-1]


def configure(core, profiles, x):
    include = x.get("fixed", [])
    if (
        not isinstance(include, list)
        or not 1 <= len(include) <= 3
        or not all(isinstance(k, str) and k.startswith(("built-", "saved-")) for k in include)
    ):
        raise ValueError("请选择 1 至 3 个固定策略，首个作为对照")
    slots = x.get("slots", [])
    if not isinstance(slots, list) or not all(k in lab.SLOTS for k in slots):
        raise ValueError("请选择云模型")
    if len(set(slots + include)) != len(slots + include):
        raise ValueError("同一策略或模型不得重复参试")
    if type(x.get("sample", False)) is not bool or x.get("sample") and slots:
        raise ValueError("离线协议演练不能与真实云模型混排")
    if slots and core.mode != "live":
        raise ValueError("示例库不能调用云端模型")
    base = dict(
        start=x.get("start"),
        end=x.get("end"),
        capital=x.get("capital", 100000),
        selection=x.get("selection", "all"),
        costs=execution.validate_costs(x.get("costs")),
        pool="market",
        calls=x.get("calls", 20),
        tokens=x.get("tokens", 100000),
    )
    dates = periods(
        base["start"], base["end"], dataset.disclosures._clock(core.mode)[1], x.get("rounds", 1)
    )
    participants = []
    extra = set()
    seen = set()
    for key in include:
        p = core.db.read(historical_engine.parameters, dict(base, kind="fixed", fixed=key))
        v = p["local"]["spec"]
        if any(v[k] != value for k, value in RULES.items()):
            raise ValueError(
                "固定策略须用沪深全市场、已知限制、23:59 截止、最多 5 只、单股 20%、行业 40%"
            )
        signature = strategy.digest({k: t for k, t in v.items() if k not in ("name", "horizon")})
        if signature in seen:
            raise ValueError("所选规则的有效参数重复")
        seen.add(signature)
        extra |= (
            factors.inputs(v) | expressions.Program(v["custom"]).inputs | {g["key"] for g in v["exits"]}
        )
        participants.append((key, v["name"], p, None))
    if x.get("sample"):
        participants.append(
            (
                "sample",
                "演练 · 预设逻辑",
                core.db.read(historical_engine.parameters, dict(base, kind="sample")),
                None,
            )
        )
    rates = x.get("rates", {})
    if not isinstance(rates, dict):
        raise ValueError("请核对各服务的价格")
    for key in slots:
        profile = profiles.get(key)
        if not profile or not profile.current():
            raise ValueError("请先启用历史模型 " + key)
        sig = (profile.meta["model"].casefold(), profile.meta["endpoint"].casefold())
        if sig in seen:
            raise ValueError("同一服务同一模型只允许参试一次")
        seen.add(sig)
        plan = profile.meta["provider"] == "chatgpt"
        rate = {} if plan else rates.get(key)
        if not isinstance(rate, dict):
            raise ValueError("请核对每个账户的模型价格")
        p = core.db.read(
            historical_engine.parameters,
            dict(base, kind="cloud", rateIn=rate.get("input"), rateOut=rate.get("output")),
            plan=plan,
        )
        participants.append((key, key + " · " + profile.meta["model"], p, profile))
    if len(participants) < 2:
        raise ValueError("至少再选择一条固定策略或一个模型")
    return dict(base=base, dates=dates, participants=participants, extra=extra)


def weighted(world, selection):
    """Frictionless daily close-to-close market yardstick. Never hide a missing return."""
    value = 1.0
    missing = 0
    cells = 0
    for day, nxt in zip(world.days, world.days[1:]):
        candidates = anonymous_protocol.bins(world.bins[day], selection, {})
        if not candidates:
            return dict(returnPct=None, missing=missing, observations=cells)
        changes = []
        for alias in candidates:
            c = world.ids.map[alias]
            current = world.rows[nxt].get(c)
            before = world.rows[day][c].bar.get("close")
            after = current.bar.get("close") if current else None
            if not before or not after or current.opening or not current.bar.get("volume"):
                missing += 1
                continue
            event = world.events.get(c, {}).get(nxt)
            if event:
                after = after * (1 + (event["bonus"] + event["transfer"]) / 10) + event["cash"] / 10
            changes.append(after / before)
        cells += len(candidates)
        if changes:
            value *= statistics.fmean(changes)
    return dict(
        returnPct=None if missing else round(100 * (value - 1), 6), missing=missing, observations=cells
    )


def prepare(path, mode, params, token, post):
    actors = params["participants"]
    worlds = []
    rounds = []
    cap = 0
    budget = {k: 0 for k, _, _, profile in actors if profile}
    cells = 0
    for i, (start, end) in enumerate(params["dates"]):
        dataset.check(token)
        post("progress", f"准备同一轮资料 · {i + 1} / {len(params['dates'])}")
        base = params["base"]
        common = dict(base, **RULES, basis="strict")
        common.update(start=start, end=end)
        world = historical_engine.prepare(path, mode, common, token, post, params["extra"])
        cells += world.meta["codes"] * len(world.days)
        if cells > historical_engine.MAX_CELLS:
            raise ValueError("多轮合计最多 15 万个股票交易日，请缩短区间或减少轮数")
        worlds.append(world)
        index = world.index
        comparison = (
            portfolio_book.percent(index[end] - index[start], index[start])
            if index.get(start) and index.get(end)
            else None
        )
        sizes = [len(world.bins[d]) for d in world.days[:-1]]
        needed = sum(anonymous_protocol.upper(n, base["selection"]) for n in sizes)
        cap += needed
        first = None
        for k, _, p, profile in actors:
            if not profile and p["kind"] != "sample":
                continue
            preview = historical_engine.preview(world, dict(p))
            first = preview["first"]
            if profile:
                budget[k] += preview["estimate"] or 0
        rounds.append(
            dict(
                start=start,
                end=end,
                days=len(world.days),
                fingerprint=world.fingerprint,
                eligible=min(sizes),
                index=comparison,
                equal=weighted(world, base["selection"]),
                needed=needed,
                first=first,
            )
        )
    people = []
    for k, name, p, profile in actors:
        details = dict(key=k, name=name, kind=p["kind"])
        if profile:
            details.update(
                profile=profile.meta,
                calls=cap,
                estimate=None if p.get("plan") else round(budget[k], 6),
                input=p["rateIn"],
                output=p["rateOut"],
            )
        if p["kind"] == "fixed":
            details.update(hash=p["local"]["fingerprint"], spec=p["local"]["spec"])
        people.append(details)
    comparable = not budget or cap <= base["calls"]
    preview = dict(
        rounds=rounds,
        actors=people,
        base=base,
        allowed=comparable,
        profiles=len(budget),
        system=anonymous_protocol.SYSTEM if any(v["first"] for v in rounds) else "",
        cap=cap,
        mode=mode,
    )
    return worlds, preview


def private_view(world, p):
    if not p.get("local"):
        return world
    # Only modify this participant's feature dictionaries. Public bins were frozen first.
    program = expressions.Program(p["local"]["spec"]["custom"])
    if not program.trees:
        return replace(world, program=program)
    rows = {}
    for day, items in world.rows.items():
        out = rows[day] = {}
        for c, s in items.items():
            features = s.features.copy()
            program.apply(features)
            out[c] = replace(s, features=features)
    return replace(world, rows=rows, program=program)


def alignment(base):
    return strategy.digest(dict(base=base, rules=RULES))


def reserve(db, preview, actors, worlds):
    body = dict(
        mode=preview["mode"],
        actors=[{k: v for k, v in a.items() if k != "spec"} for a in preview["actors"]],
        rounds=[{k: v for k, v in r.items() if k != "first"} for r in preview["rounds"]],
        base=preview["base"],
        runs=[],
    )
    with db:
        key = db.execute(
            "INSERT INTO contests56(created,body) VALUES(?,?)",
            (timing.now().isoformat(" ", timespec="seconds"), "{}"),
        ).lastrowid
        for i, world in enumerate(worlds):
            for actor, name, p, profile in actors:
                summary = lab.summary(world, p, profile)
                summary.update(
                    contest=key,
                    actor=actor,
                    round=i,
                    selection=p["selection"],
                    constraints=alignment(preview["base"]),
                )
                rid = lab.reserve(db, summary)
                body["runs"].append(dict(id=rid, actor=actor, round=i))
        db.execute("UPDATE contests56 SET body=? WHERE id=?", (strategy.canonical(body), key))
    return key, body


def _delta(x, y):
    return round(x - y, 6) if x is not None and y is not None else None


def compare(body, items):
    """Only the same uncontaminated paired rounds contribute to aggregate statistics."""
    results = []
    seen = set()
    rounds = body["rounds"]
    participants = body["actors"]
    count = len(participants)
    for idx, description in enumerate(rounds):
        rows = [dict(i) for i in items if i["round"] == idx]
        mapping = {k["actor"]: k for k in rows}
        unique = (description["start"], description["end"])
        issues = []
        if any(not (b < unique[0] or a > unique[1]) for a, b in seen):
            issues.append("重复或交叉区间")
        seen.add(unique)
        if (
            len(rows) != count
            or len(mapping) != count
            or any(p["key"] not in mapping for p in participants)
        ):
            issues.append("缺少或重复账户")
        for item in rows:
            if (
                item["first"] != unique[0]
                or item["last"] != unique[1]
                or item["fingerprint"] != description["fingerprint"]
                or item["capital"] != body["base"]["capital"]
                or item["selection"] != body["base"]["selection"]
                or item["mode"] != body["mode"]
                or item.get("constraints") != alignment(body["base"])
            ):
                issues.append("输入条件不一致")
            if item["state"] != "done" or not item.get("metrics"):
                issues.append("存在失败、停止或未完成的账户")
            elif item["metrics"].get("stale"):
                issues.append("存在未确认的持仓价格")
        base = (mapping.get(participants[0]["key"], {}).get("metrics") or {}).get("returnPct")
        for item in rows:
            value = (item.get("metrics") or {}).get("returnPct")
            item["vsBase"] = _delta(value, base) if not issues else None
            item["vsIndex"] = _delta(value, description["index"])
            item["vsEqual"] = _delta(value, description["equal"]["returnPct"])
        results.append(
            dict(description, issues=list(dict.fromkeys(issues)), paired=not issues, items=rows)
        )
    groups = []
    for a in participants:
        k = a["key"]
        paired = [i for row in results if row["paired"] for i in row["items"] if i["actor"] == k]
        every = [r for r in items if r["actor"] == k]
        returns = [r["metrics"]["returnPct"] for r in paired]
        delta = [r["vsBase"] for r in paired]
        u = [r.get("usage") or {} for r in every]
        groups.append(
            dict(
                key=k,
                paired=len(paired),
                attempts=len(every),
                failed=sum(r["state"] != "done" for r in every),
                avg=round(statistics.fmean(returns), 6) if returns else None,
                stability=round(statistics.pstdev(returns), 6) if len(returns) >= 2 else None,
                drawdown=max((r["metrics"]["maxDrawdown"] for r in paired), default=None),
                excess=round(statistics.fmean(delta), 6) if delta else None,
                wins=sum(v > 0 for v in delta),
                ties=delta.count(0),
                losses=sum(v < 0 for v in delta),
                calls=sum(v.get("attempted", 0) for v in u),
                missed=sum(v.get("errors", 0) for v in u),
                reported=sum(v.get("reports", 0) for v in u),
                cost=None
                if (a.get("profile") or {}).get("provider") == "chatgpt"
                else round(sum(v.get("estimated") or 0 for v in u), 6),
            )
        )
    return dict(results=results, stats=groups, paired=sum(r["paired"] for r in results))


def recent(db):
    result = []
    for key, created, raw in db.execute(
        "SELECT id,created,body FROM contests56 ORDER BY id DESC LIMIT 50"
    ):
        body = json.loads(raw)
        result.append(
            dict(
                id=key,
                created=created,
                rounds=len(body["rounds"]),
                actors=len(body["actors"]),
                selection=body["base"]["selection"],
                start=body["rounds"][0]["start"],
                end=body["rounds"][-1]["end"],
            )
        )
    return result


def report(db, key):
    if type(key) is not int or key < 1:
        raise ValueError("选择对照报告")
    row = db.execute("SELECT body FROM contests56 WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("本库没有这次对照记录")
    body = json.loads(row[0])
    items = []
    for item in body["runs"]:
        r = db.execute("SELECT state,summary FROM experiments55 WHERE id=?", (item["id"],)).fetchone()
        if r:
            items.append(dict(json.loads(r[1]), id=item["id"], state=r[0]))
    return dict(
        id=key, actors=body["actors"], base=body["base"], mode=body["mode"], **compare(body, items)
    )


def run(worlds, participants, body, token, post, paused):
    spent = {k: dict(attempted=0, **usage.counts()) for k, _, _, p in participants if p}
    # No unbounded retries or per-round budget resets. One failure cannot mutate another portfolio.
    accounts = {a[0]: a for a in participants}
    disabled = set()
    for item in body["runs"]:
        k, _, p, profile = accounts[item["actor"]]
        world = worlds[item["round"]]
        label = f"第 {item['round'] + 1} 轮 · {k}"

        def progress(event, message, prefix=label):
            post(event, prefix + " · " + message)

        settings = dict(p, start=world.days[0], end=world.days[-1], contest=True)
        state, info, blob = "error", dict(issue="实验未能完成，未采用未核对的回答"), None
        try:
            if token.is_set() or profile and not profile.current():
                raise InterruptedError
            while paused.is_set() and not token.wait(0.08):
                pass
            if token.is_set():
                raise InterruptedError
            if profile:
                stats = spent[k]
                settings["calls"] -= stats["attempted"]
                settings["tokens"] -= stats["inputTokens"] + stats["outputTokens"]
                if (
                    k in disabled
                    or stats["attempted"] > stats["reports"]
                    or settings["calls"] <= 0
                    or settings["tokens"] <= 0
                ):
                    raise anonymous_protocol.Budget("本模型无剩余额度、用量不全或先前出现服务异常")
            elif settings["kind"] == "sample":
                settings["calls"] = max(
                    1,
                    sum(
                        anonymous_protocol.upper(len(world.bins[d]), settings["selection"])
                        for d in world.days[:-1]
                    ),
                )
            view = private_view(world, settings)
            r, blob = lab.run(view, settings, token, progress, paused, profile)
            state = r["state"]
            info = dict(metrics=r.get("metrics"), usage=r["usage"], issue=r["issue"], ready=r["ready"])
            if profile:
                usage.record(spent[k], r["usage"])
                spent[k]["attempted"] += r["usage"]["attempted"]
                if state in ("partial", "budget", "stopped"):
                    disabled.add(k)
        except InterruptedError:
            state, info = "stopped", dict(issue="已停止，未开始或未完整执行")
        except anonymous_protocol.Budget as exc:
            state, info = "budget", dict(issue=str(exc))
        except Exception:
            disabled.add(k)
        post("account", (item["id"], state, info, blob))


class Desk:
    def __init__(self, b):
        self.b = b
        self.paused = threading.Event()
        self.active = self.issue = self.progress = ""
        self.owner = self.ticket = self.prepared = self.preview = self.params = None
        self.key = None

    @property
    def profiles(self):
        return self.b.plus.desks[lab].profiles

    def discard(self):
        self.ticket = self.prepared = self.preview = self.params = None

    def detach(self):
        for name in JOBS:
            if name in self.b.jobs:
                self.b.jobs[name].set()
        self.paused.clear()
        self.discard()

    def home(self):
        store = self.b.core.db
        data = dataset.defaults(self.b.core)
        if self.ticket and timing.preview_expired(self.ticket[1]):
            self.discard()
            self.issue = "预览已过期，请重新核对"
        return dict(
            **data,
            selections=historical_engine.SELECTION,
            providers=lab.providers(self.b),
            slots=lab.SLOTS,
            states=lab.STATES,
            profiles={k: r.meta for k, r in self.profiles.items() if r.current()},
            fixed={
                k: v
                for k, v in store.read(historical_engine.available).items()
                if not k.startswith("rule-")
            },
            items=store.read(recent),
            active=self.active,
            issue=self.issue,
            progress=self.progress,
            paused=self.paused.is_set(),
            preview=self.preview,
            latest=self.key if not self.active else None,
            costs=execution.DEFAULT_COSTS,
        )

    def request(self, op, x):
        b = self.b
        if op == "contest56":
            return self.home()
        if op == "report56":
            return b.core.db.read(report, x.get("id"))
        if op == "stop56":
            if self.active in b.jobs:
                b.jobs[self.active].set()
            self.paused.clear()
            return self.home()
        if op == "pause56" and self.active == JOB:
            if x.get("paused") is True:
                self.paused.set()
            elif x.get("paused") is False:
                self.paused.clear()
            return self.home()
        if op == "discard56" and not self.active:
            self.discard()
            self.issue = ""
            return self.home()
        if self.active or set(b.jobs) & BLOCKING or b.services.scanner_active():
            raise ValueError("当前有计算或维护任务，请稍后再试")
        if op == "preview56":
            self.discard()
            self.key = None
            self.issue = ""
            self.owner = b.core.db
            mode = b.core.mode
            path = b.core.home / f"{mode}.sqlite3"
            self.params = params = configure(b.core, self.profiles, x)
            self.active = PREVIEW
            self.progress = "核对各轮范围、共同输入与用量"
            try:
                return b.hub.run(PREVIEW, lambda t, post: prepare(path, mode, params, t, post))
            except Exception:
                self.active = ""
                raise
        if op == "run56":
            worlds, preview, ticket, params = self.prepared, self.preview, self.ticket, self.params
            self.discard()
            if (
                not ticket
                or ticket[0] != x.get("ticket")
                or timing.preview_expired(ticket[1])
                or self.owner is not b.core.db
                or x.get("confirm") is not True
                or not preview["allowed"]
            ):
                raise ValueError("请重新预览，核对轮次、调用上限和账户设置")
            actors = params["participants"]
            for k, _, _, profile in actors:
                if profile and (
                    x.get("cost") is not True
                    or x.get("privacy") is not True
                    or self.profiles.get(k) is not profile
                    or not profile.current()
                ):
                    raise ValueError("云服务配置已变更或授权不完整，请重新预览")
            self.key, body = b.core.db.run(reserve, preview, actors, worlds)
            self.active = JOB
            self.progress = "各账户已分开，依次执行"
            self.paused.clear()
            try:
                return b.hub.run(JOB, lambda t, post: run(worlds, actors, body, t, post, self.paused))
            except Exception:
                self.active = ""
                raise
        raise ValueError("无法在当前状态执行该对照操作")

    def receive(self, name, event, value, token):
        b = self.b
        if name != self.active or token is not b.jobs.get(name):
            return
        if event == "progress":
            if self.owner is b.core.db and not token.is_set():
                self.progress = str(value)[:120]
                b.send(contestProgress56=self.progress)
            return
        if event == "account" and self.owner is b.core.db:
            key, state, fields, blob = value
            prior = self.owner.one("SELECT summary FROM experiments55 WHERE id=?", (key,))
            if prior:
                entry = json.loads(prior[0])
                if entry.get("contest") == self.key:
                    self.owner.run(lab.finish, key, state, dict(entry, **fields), blob)
            return
        if event not in ("done", "error"):
            return
        self.active = self.progress = ""
        self.paused.clear()
        del b.jobs[name]
        if self.owner is not b.core.db:
            return
        if event == "error" or (name == PREVIEW and token.is_set()):
            self.issue = (
                ("已停止" if token.is_set() else str(value)[:200])
                if name == PREVIEW
                else "实验中断，已保留未完成账户"
            )
            self.discard()
        elif name == PREVIEW:
            self.prepared, self.preview = value
            self.ticket = (secrets.token_urlsafe(24), timing.preview_window(lab.TTL))
            self.preview["ticket"] = self.ticket[0]
        b.send(contestReady56=name, jobs=list(b.jobs))
