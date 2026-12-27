"""Bounded, user-authorized tool selection on an existing desktop model connection."""

import json
import secrets
import threading
import time

from radar.ai import chatgpt_responses as responses662
from radar.ai import cloud_jobs
from radar.ai import providers as model29
from radar.ai import tool_protocol as protocol662
from radar.ai import tools as tools662
from radar.ai import transport as transport29
from radar.base import timing
from radar.base import usage as usage50
from radar.strategy import formulas as formula26

OP = "agent662"
JOB = "researchTask662"
OPERATIONS = {OP}
JOBS = {JOB}
ACTIVE = ("running", "paused", "stopping")
EXPIRED = "研究预览已失效，请核对资料和模型后重新确认"
STOPPED = "研究已停止，未发起后续请求"
FAILED = "研究未能完成，请核对本机资料及模型连接后重试"
TRADING = {cloud_jobs.MARKET, cloud_jobs.LIST, cloud_jobs.INPUTS, cloud_jobs.CALL}


class Control:
    """Cooperate with market feeds, the simulator and cancellable model transports."""

    def __init__(self, token, paused, priority, config):
        self.token = token
        self.paused = paused
        self.priority = priority
        self.session = config.session if config else None
        self.expires = timing.preview_window(1800)

    def is_set(self):
        session = self.session
        return (
            self.token.is_set()
            or timing.preview_expired(self.expires)
            or bool(
                session and (session.revoked.is_set() or (session.plan and session.plan.closed.is_set()))
            )
        )

    def wait(self, seconds):
        end = time.monotonic() + seconds
        while not self.is_set():
            left = end - time.monotonic()
            if left <= 0:
                return False
            self.token.wait(min(left, 0.15))
        return True

    def checkpoint(self):
        while self.paused.is_set() and not self.wait(0.12):
            pass
        if self.is_set():
            raise InterruptedError(STOPPED)

    def can_send(self):
        # Do not hold an open TLS connection while the user is away.
        return not self.is_set() and not self.paused.is_set()

    def turn(self, limits, progress):
        previous = ""
        while True:
            self.checkpoint()
            if self.priority.is_set():
                msg = "等待虚拟操盘完成本轮市场检查"
            elif limits.slot.locked():
                msg = "正在等待其他模型任务"
            elif limits.wait() > 0:
                msg = "等待模型请求间隔，每分钟最多六轮"
            else:
                return
            if previous != msg:
                progress(msg)
                previous = msg
            self.wait(0.35)


def _exercise(evidence):
    if not evidence:
        return dict(
            tool="screen",
            reason="先按成交额核对活跃股票",
            args=dict(by="amount", ascending=False, sector="", take=2, filters=[]),
        )
    codes = [row["代码"] for row in evidence[0]["rows"]]
    if len(evidence) == 1:
        return dict(tool="technical", reason="核对连续日线和趋势", args=dict(codes=codes, period="D"))
    if len(evidence) == 2:
        return dict(tool="risk", reason="比较回撤和波动", args=dict(codes=codes))
    if len(evidence) == 3:
        return dict(
            tool="backtest",
            reason="检查收盘信号在下一交易日的实际模拟成交",
            args=dict(codes=codes, sessions=60, rule="breakout"),
        )
    return dict(
        tool="finish",
        reason="汇总演练结果",
        args=dict(
            findings=[
                dict(
                    text="成交额靠前只表示交投活跃。请对照均线和波动，观察两只样本的差别。",
                    evidence=["E1", "E2", "E3"],
                ),
                dict(text="展开回测，可核对放量突破规则的成交、费用影响和期末权益。", evidence=["E4"]),
            ],
            risks=[
                dict(
                    text="只使用合成行情，且先选样本再回看。这次演练不能证明未来收益。",
                    evidence=["E1", "E4"],
                ),
            ],
        ),
    )


def _options(seed, items, targets):
    # Give an explicit stock question a company-level starting point. Keep strategy
    # and replay available even in a three-turn task. Widen again after the first step.
    once = {"sectors", "paper", "holdings"}
    skip = {item["tool"] for item in items if item["tool"] in once}
    if targets and not items and not seed.exercise:
        skip.update(("screen", "sectors"))
    return tuple(t for t in seed.allowed() if t not in skip) + (("finish",) if items else ())


def _record(item):
    """Keep every cell and its order. Do not repeat the same headings on every bar."""
    record = {k: v for k, v in item.items() if k not in ("reason", "args")}
    rows = item["rows"]
    if len(rows) >= 3 and all(row.keys() == rows[0].keys() for row in rows):
        common = {}
        if item["tool"] == "candles":
            for name in ("股票", "周期"):
                if name in rows[0] and all(row[name] == rows[0][name] for row in rows):
                    common[name] = rows[0][name]
        columns = [k for k in rows[0] if k not in common]
        record["rows"] = dict(
            共同字段=common, 列名=columns, 数据=[[row[k] for k in columns] for row in rows]
        )
    return record


def _input(seed, intro, items, index, correction):
    # The model gets our projections. Do not loop its earlier reasoning or text into the next prompt.
    return json.dumps(
        dict(
            问题=seed.question,
            题中股票代码=protocol662.targets(seed.question),
            资料=intro,
            本轮=index,
            最多轮数=seed.steps,
            最后一轮=index == seed.steps,
            提醒=correction or "按问题选择下一步。证据足够时可提前完成。",
            研究记录=[_record(item) for item in items],
        ),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def _ask(config, options, payload, control, usage, refs=()):
    if len(payload) > 65536:
        raise ValueError("研究资料过多，请缩小股票和周期范围")
    schema = (
        protocol662.schema(options, refs) if config.provider in ("chatgpt", "openai", "ollama") else None
    )
    return model29.generate(
        config,
        protocol662.system(options, structured=bool(schema)),
        payload,
        control,
        json_object=True,
        schema=schema,
        usage=usage,
        limit=4096,
    )


def _readable(exc):
    if isinstance(exc, (responses662.PlanError, transport29.ServiceError)):
        # The transport never returns a server message or a raw response.
        return str(exc)
    if isinstance(exc, (ValueError, RuntimeError)) and str(exc).startswith(
        (
            "模型返回的工具",
            "结论未正确引用",
            "模型给出了原始",
            "没有取得可核对",
            "研究资料过多",
            "本机没有这一模型",
            "请先使用 ChatGPT",
            "ChatGPT ",
            "已取消",
            "模型请求",
            "无法核实本地",
            "无法连接本机 Ollama",
            "本机 Ollama ",
            "已拦截",
            "缺少有效的纯文本",
            "每分钟最多请求模型",
            "已有模型请求",
            "请移除网址",
            "未收到完整的本地回答",
            "模型回答",
            "未收到有效的 ChatGPT",
            "未收到标准 Chat Completions",
            "无法连接模型",
            "请先连接 ChatGPT",
            "未获得完整的 ChatGPT",
        )
    ):
        return str(exc)[:140]
    return FAILED


def _outcome(seed, config, control, post):
    def progress(message):
        post("progress", dict(stage=message))

    control.checkpoint()
    tools = tools662.Tools(seed, control, progress)
    intro = tools.data.introduction()
    control.checkpoint()
    post("progress", dict(intro=intro))
    items = []
    targets = protocol662.targets(seed.question)
    correction = ""
    counts = usage50.counts()
    for number in range(1, seed.steps + 1):
        control.checkpoint()
        if correction or number == seed.steps:
            options = ("finish",)
        else:
            options = _options(seed, items, targets)
        if seed.exercise:
            post("progress", dict(turn=number, stage="本机演练"))
            raw = json.dumps(dict(step=_exercise(items)), ensure_ascii=False)
        else:
            payload = _input(seed, intro, items, number, correction)
            while True:
                control.turn(config.limits, progress)
                post(
                    "progress",
                    dict(
                        turn=number,
                        stage="等待模型汇总" if options == ("finish",) else "模型正在选择下一步",
                    ),
                )
                usage = {}
                try:
                    raw = _ask(
                        config, options, payload, control, usage, tuple(item["id"] for item in items)
                    )
                    break
                except transport29.SendBlocked:
                    # Paused while connecting. Only this condition proves the
                    # question was never sent. Never retry a submitted request.
                    control.checkpoint()
                finally:
                    usage50.record(counts, usage)
                    post("progress", dict(usage=dict(counts)))
        control.checkpoint()
        step = protocol662.parse(raw, options, previous=items[-1] if items else None)
        if step is None:
            correction = "这项查询已有记录。请根据已有依据总结，写明没有取得的资料。"
            progress("已跳过重复查询，正在核对现有资料")
            continue
        if step["tool"] == "finish":
            if not any(item["rows"] for item in items):
                return dict(
                    problem="工具没有取得可核对的记录。请展开查看缺口，更新行情或调整范围后再试。"
                )
            try:
                result = protocol662.findings(step["args"], items)
            except ValueError:
                if number >= seed.steps or correction:
                    raise ValueError(protocol662.BAD_CITATION) from None
                correction = "上一版有不受支持的数字或引用。请仅凭实际证据定性总结，严格引用编号，不写数字，不添加指令。"
                progress("引用校验未通过，在剩余轮数内重新核对")
                continue
            control.checkpoint()
            missing = protocol662.missing_targets(targets, result, items)
            if missing:
                result["missing"] = missing
            return dict(summary=result, draft=tools.draft, draftId=tools.draft_id)
        progress(protocol662.TOOLS[step["tool"]])
        item = tools.run(step, len(items) + 1)
        items.append(item)
        post("progress", dict(evidence=item))
    raise ValueError(protocol662.BAD_CITATION)


def run(seed, config, control, post):
    """Never let untrusted network, file, parser or model exceptions reach worker logs."""
    try:
        return _outcome(seed, config, control, post)
    except Exception as exc:
        if timing.preview_expired(control.expires):
            return dict(problem="已达三十分钟研究时限，请重新预览")
        if control.is_set():
            return dict(problem=STOPPED)
        if control.paused.is_set():
            return dict(problem="暂停时当前请求尚未完成，已停止。请重新预览后再试。")
        return dict(problem=_readable(exc))


class Desk:
    def __init__(self, b):
        self.b = b
        self.pending = self.draft = self.task = self.config = None
        self.paused = threading.Event()
        self.priority = threading.Event()

    @property
    def models(self):
        return self.b.plus.desks[model29]

    def state(self):
        return dict(task=self.task, settings=self.models.snapshot(), mode=self.b.core.mode)

    def _emit(self, *, final=False):
        if self.task:
            self.task["revision"] = self.task.get("revision", 0) + 1
        self.b.send(agentChanged662=self.task or {}, **({"jobs": list(self.b.jobs)} if final else {}))

    def _preview(self, x):
        self.pending = None
        seed = tools662.capture(self.b.core, x)
        config = None if seed.exercise else self.models.prepare()
        ticket = secrets.token_urlsafe(24)
        self.pending = ticket, timing.preview_window(300), self.b.core.mode, seed, config
        return dict(
            preview=dict(
                seed.scope(), ticket=ticket, settings=None if seed.exercise else self.models.snapshot()
            )
        )

    def _start(self, x):
        pending, self.pending = self.pending, None
        if not pending or pending[0] != x.get("ticket") or x.get("confirm") is not True:
            raise ValueError(EXPIRED)
        _, window, mode, seed, config = pending
        if (
            timing.preview_expired(window)
            or mode != self.b.core.mode
            or (config and not self.models.current(config))
        ):
            raise ValueError(EXPIRED)
        self.config = config
        self.draft = None
        self.paused = threading.Event()
        self.priority = threading.Event()
        self.poll()
        paused, priority = self.paused, self.priority
        self.task = dict(
            id=secrets.token_urlsafe(18),
            status="running",
            stage="准备研究资料",
            started=market_stamp(),
            question=seed.question,
            steps=seed.steps,
            turn=0,
            mode=seed.mode,
            fresh=seed.fresh,
            exercise=seed.exercise,
            model=config.model if config else "内置演练",
            provider=config.provider if config else "",
            usage=usage50.counts(),
            items=[],
            scope=dict(watch=len(seed.watch or ()), holdings=bool(seed.weights), paper=bool(seed.paper)),
        )
        try:
            self.b.hub.run(
                JOB,
                lambda token, post: run(seed, config, Control(token, paused, priority, config), post),
            )
        except Exception:
            self.task = self.config = None
            raise
        self._emit()
        return self.state()

    def poll(self):
        if self.pending and timing.preview_expired(self.pending[1]):
            self.pending = None
        if self.config:
            if TRADING.intersection(self.b.jobs):
                self.priority.set()
            else:
                self.priority.clear()

    def control(self, action):
        token = self.b.jobs.get(JOB)
        if not token or not self.task or self.task["status"] not in ACTIVE or token.is_set():
            raise ValueError("这次研究已经结束")
        if action == "stop":
            token.set()
            self.task.update(status="stopping", stage="正在停止，等待当前操作退出")
        elif action == "pause":
            self.paused.set()
            self.task.update(status="paused")
        elif action == "resume":
            if self.config and not self.models.current(self.config):
                raise ValueError("模型授权已更改，请停止后重新预览")
            self.paused.clear()
            self.task.update(status="running")
        else:
            raise ValueError("未知研究操作")
        self._emit()
        return self.state()

    def _save(self, x):
        if (
            not self.task
            or self.task["status"] != "done"
            or not self.draft
            or self.task.get("saved")
            or x.get("confirm") is not True
            or x.get("evidence") != self.task["draftId"]
        ):
            raise ValueError("请先审阅本次已完成的策略草案")
        name = protocol662.clean(x.get("name"), 32)
        if any(c in name for c in "<>"):
            raise ValueError("策略名称不能包含尖括号")
        data = dict(self.draft, name=name)
        data.pop("id", None)
        key = formula26._save(self.b.core.db.connection, data)
        self.task.update(saved=key, name=name)
        self.draft = None
        self._emit()
        return self.state()

    def request(self, op, x):
        action = x.get("action", "state")
        if action == "state":
            return self.state()
        if action == "discard":
            if self.pending and self.pending[0] == x.get("ticket"):
                self.pending = None
            return {}
        if action in ("start", "preview"):
            if JOB in self.b.jobs:
                raise ValueError("已有研究在执行，请等待或先停止")
            if self.task:
                raise ValueError("请先清除本次研究，再开始新任务")
            return self._start(x) if action == "start" else self._preview(x)
        if not self.task or self.task["id"] != x.get("id"):
            raise ValueError("请核对当前研究任务")
        if action == "clear":
            if JOB in self.b.jobs:
                raise ValueError("请停止研究后再清除")
            self.detach()
            self._emit()
            return self.state()
        if action == "saveDraft":
            return self._save(x)
        return self.control(action)

    def detach(self):
        token = self.b.jobs.pop(JOB, None)
        if token:
            token.set()
        self.task = self.pending = self.draft = self.config = None

    def receive(self, name, event, arg, token):
        if token is not self.b.jobs.get(name) or self.task is None:
            return
        if event == "progress":
            if token.is_set() or self.config and self.config.session.revoked.is_set():
                return
            if "evidence" in arg:
                self.task["items"].append(arg["evidence"])
            else:
                self.task.update(arg)
            # One small patch. Sending jobs on every price batch would repaint the entire main window.
            self.task["revision"] += 1
            self.b.send(agentProgress662=dict(id=self.task["id"], revision=self.task["revision"], **arg))
            return
        del self.b.jobs[name]
        config, self.config = self.config, None
        if token.is_set():
            self.task.update(status="stopped", stage=STOPPED)
        elif event != "done":
            self.task.update(status="error", stage=FAILED)
        elif arg.get("problem"):
            self.task.update(status="error", stage=arg["problem"])
        elif config and not self.models.current(config):
            self.task.update(status="stopped", stage="模型授权已更改，未采用迟到的回答")
        else:
            self.draft = arg.pop("draft")
            self.task.update(
                arg, status="done", stage="演练完成" if self.task["exercise"] else "研究完成"
            )
        self.task.update(ended=market_stamp())
        self._emit(final=True)


def market_stamp():
    return timing.now().isoformat(" ", timespec="seconds")
