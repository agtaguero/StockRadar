"""Validate job ownership and apply the results of a cloud simulation on the owner thread."""

from datetime import datetime, timedelta

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import cloud_jobs, cloud_policy
from radar.ai import decision_inputs as pilot50
from radar.ai import format_check as trial50
from radar.ai import market_inputs as scout50
from radar.ai import price_checks as levels50
from radar.backtest import five_sessions as session47
from radar.base import timing
from radar.base import usage as usage50
from radar.market import flow_evidence as flow50
from radar.market import snapshots as market50
from radar.market.snapshots import INDEX, stamp
from radar.research import company_profile as dossier50
from radar.research import screen_inputs


def _report_error(desk, s, t, name, reason, meta, *, status=0, retry_after=0):
    if name == cloud_jobs.SERIES:
        desk.degraded.update(("bars", "news", "funds"))
        paper50.event(s, t, "gap", "候选日线、资金或公告接口异常，本轮继续使用已核验资料")
        desk.commit(s)
        return
    if name == cloud_jobs.INPUTS:
        desk.inputs = {c: dict(r) for c, r in desk.early.items()}
        paper50.event(s, t, "gap", "补充资料不可用，仅使用有时间戳的公开报价")
        desk.commit(s)
        return
    if name == cloud_jobs.TICK and not meta.get("decision"):
        if desk.tick_error and (t - desk.tick_error).total_seconds() < 180:
            # Suppress the repeated notice only. Rejections and frozen positions are final.
            if meta.get("marked") or s.get("_events"):
                desk.commit(s)
            return
        desk.tick_error = t
    is_call = name == cloud_jobs.CALL
    s["today"]["errors"] += 1
    # Do not block marks or order expiry while observing the backoff.
    if is_call:
        s["errors"] += 1
    delay = 300 if name in (cloud_jobs.LIST, cloud_jobs.MARKET) else 90 if is_call else 45
    busy = is_call and status in (429, 503)
    if busy:
        delay = max(delay, retry_after)
    when = (cloud_policy.ceil_second(t) if is_call else t) + timedelta(seconds=delay)
    if busy:
        s["serviceWait"] = stamp(when)
        if when.date() > t.date() or when.time() >= session47.CUTOFF:
            s["today"]["modelStop"] = "服务等待时间超过今天的交易时段，今天只跟踪估值"
    if name != cloud_jobs.TICK or meta.get("decision"):
        s["retry"] = stamp(when)
    if is_call:
        reason = f"#{meta.get('number', s['serial'])} · {reason}"
        s["today"]["lastFailure"] = dict(
            time=stamp(t), stage=meta.get("stage"), text=reason, consecutive=s["errors"]
        )
    paper50.event(s, t, "error", reason, number=meta.get("number"), stage=meta.get("stage", name))
    permanent = 300 <= status < 400 or status in (400, 401, 403, 404, 405, 413, 415, 422)
    if is_call and (s["errors"] >= 3 or permanent or retry_after >= 86400):
        desk.pause(s, t, f"{reason}。已暂停，检查模型配置后可恢复")
    else:
        desk.commit(s)


def receive(desk, name, event, arg, token):
    if name == trial50.JOB:
        if desk.attached and desk.b.core.mode == "live" and not desk.locked():
            desk.trial.receive(event, arg, token, desk.models.current)
        elif token is desk.b.jobs.get(name):
            desk.trial.reset()
        return
    if token is not desk.b.jobs.get(name) or name not in desk.tasks:
        return
    if event == "progress":
        if not token.is_set():
            desk.progress[name] = str(arg)[:100]
            desk.b.send(cloudProgress50=desk.progress.copy(), cloudBadge50=desk.badge())
        return
    if event in ("feature", "notice", "fund"):
        if (
            token.is_set()
            or name != cloud_jobs.SERIES
            or not desk.attached
            or desk.locked()
            or not desk.auth
            or desk.b.core.mode != "live"
            or not desk.models.current(desk.auth)
            or desk.tasks[name][1] != str(timing.now().date())
        ):
            return
        c, item = arg
        if c not in desk.tasks[name][3]["codes"]:
            return
        if event == "fund":
            info = flow50.evidence(item, c, market50.asof(timing.now()))
            if not info:
                return
            try:
                if not desk.db.execute(
                    "SELECT 1 FROM funds28 WHERE code=? AND day=? AND kind='stock' AND reason=''",
                    (c, item["day"]),
                ).fetchone():
                    dossier50.save(desk.b.core, c, "stock", [item])
                    desk.b.send(profileChanged50=c)
            except Exception:
                desk.fail_closed()
            item = info
        if event in ("feature", "fund"):
            scout50.merge_features(desk.early.setdefault(c, {}), item)
            if desk.inputs is not None:
                scout50.merge_features(desk.inputs.setdefault(c, {}), item)
        else:
            try:
                dossier50.save(desk.b.core, c, "news", item)
                desk.b.send(profileChanged50=c)
            except Exception:
                desk.fail_closed()
        return
    key, day, phase, meta = desk.tasks.pop(name)
    desk.b.jobs.pop(name, None)
    desk.progress.pop(name, None)
    try:
        if token.is_set() or not desk.attached or key != desk.active or desk.b.core.mode != "live":
            return
        s = audit50.read(desk.db, active=True)
        t = timing.now()
        if not s or s["status"] != "running" or s["id"] != key:
            return
        if desk.locked() or not desk.models.current(desk.auth):
            problem = (
                desk.models.snapshot()["reason"] if desk.auth and desk.auth.provider == "chatgpt" else ""
            )
            desk.pause(s, t, problem or "应用已锁定或本轮授权已失效，未继续操作")
            return
        if s["today"]["day"] != day or str(t.date()) != day or stamp(t) < s["clock"]:
            return
        if name not in (
            cloud_jobs.LIST,
            cloud_jobs.SERIES,
            cloud_jobs.CALL,
        ) and phase != session47.window(t):
            return
        if name == cloud_jobs.MONEY:
            desk.flows.receive(arg if event == "done" else ({}, False), t)
        elif event != "done":
            _report_error(desk, s, t, name, str(arg)[:200], meta)
        elif name == cloud_jobs.LIST:
            desk.directory = arg
            market50.save(desk.db, "directory", arg)
        elif name == cloud_jobs.MARKET:
            _start_scan(desk, s, t, *arg)
        elif name == cloud_jobs.SERIES:
            if arg:
                desk.degraded.update(arg)
                labels = "、".join({"bars": "日线", "news": "公告", "funds": "资金"}[k] for k in arg)
                paper50.event(s, t, "gap", f"连续未取得候选{labels}，本次初选停止补此项")
                desk.commit(s)
            cloud_jobs.enrich_early(desk, s, t)
        elif name == cloud_jobs.INPUTS:
            for code, row in desk.early.items():
                if code in arg:
                    scout50.merge_features(arg[code], row)
            desk.inputs = arg
            paper50.event(
                s,
                t,
                "enrich",
                f"候选及持仓 {len(arg)} 只，财报 {sum('roe' in x for x in arg.values())} 只，已确认日线 {sum('pct20' in x for x in arg.values())} 只，上次收盘资金 {sum('flowWan' in x for x in arg.values())} 只，公告概况 {sum('notices7' in x for x in arg.values())} 只",
            )
            desk.commit(s)
        elif name == cloud_jobs.TICK:
            mark(desk, s, t, arg, meta)
        elif name == cloud_jobs.CALL:
            _answer(desk, s, t, arg, meta)
    except Exception:
        desk.fail_closed()
        return
    finally:
        desk.notify()


def _start_scan(desk, s, t, frame, scan, parts):
    if cloud_policy.elapsed(t, scan["observed"]) > screen_inputs.STALE_SECONDS:
        _report_error(desk, s, t, cloud_jobs.MARKET, "市场报价已过期，待重新获取", {})
        return
    if s["config"].get("strictCoverage") and scan["valid"] < market50.MIN_LIST:
        scan.update(shortfall=True, abandoned=True)
        s.update(scan=scan, rescan=False, retry=stamp(t + timedelta(minutes=15)))
        paper50.event(
            s,
            t,
            "coverage",
            f"要求有效股票至少 5,000 只，本次仅 {scan['valid']:,} 只。未发送初选，"
            + cloud_policy.next_check(s["retry"]),
            scan=scan.copy(),
        )
        desk.commit(s)
        if hasattr(desk.b.plus, "offer"):
            desk.b.plus.offer(desk.directory, frame)
        return
    if s["today"]["callsLeft"] < len(parts) + 1:
        cloud_jobs.scan_shortfall(desk, s, t, len(parts))
        return
    desk.cancel_tasks(cloud_jobs.SERIES, cloud_jobs.MONEY)
    desk.flows.clear()
    desk.parts = parts
    desk.picks = []
    desk.early = {}
    desk.attempted = set()
    desk.degraded = set()
    desk.flow_budget = flow50.MAX_PUBLIC
    desk.inputs = None
    s.update(scan=scan, rescan=False, retry="")
    paper50.event(
        s,
        t,
        "scan",
        f"沪深 {scan['listed']} 只 · 有效 {scan['valid']} 只 · {scan['parts']} 批",
        scan=scan.copy(),
    )
    desk.commit(s)
    if hasattr(desk.b.plus, "offer"):
        desk.b.plus.offer(desk.directory, frame)


def mark(desk, s, t, rows, meta):
    valid, conflicts = cloud_policy.account_quotes(desk.b.core, s, rows, t)
    early = s["decisionDue"] > stamp(t)
    signal = None
    if early and meta["decision"] == levels50.requested(s, t):
        signal = levels50.check(s, t, valid, conflicts)
    if not valid or (meta["decision"] and not (valid.keys() - {INDEX})):
        _report_error(
            desk,
            s,
            t,
            cloud_jobs.TICK,
            "暂无有效新报价，未下单。将重新检查行情",
            dict(meta, marked=True),
        )
        return
    desk.tick_error = None
    if (
        meta["decision"]
        and paper50.live(s, t)
        and not s["pending"]
        and not cloud_jobs.limited(desk, s, t)
    ):
        if early and not signal:
            desk.commit(s)
            return
        packet = pilot50.decision_message(
            s, valid, t, desk.inputs or {}, trigger=signal, flows=desk.flows
        )
        cloud_jobs.request_decision(
            desk, s, t, "decide", packet, sources={k: q["source"] for k, q in valid.items()}
        )
    else:
        desk.commit(s)


def _answer(desk, s, t, arg, meta):
    answer, error, usage = arg.answer, arg.error, arg.usage
    number = meta["number"]
    if number != s["serial"]:
        return
    today = s["today"]
    today["outputChars"] += arg.size
    usage50.record(today, usage)
    if usage:
        paper50.event(
            s,
            t,
            "usage",
            f"#{number} 服务用量 · 输入 {usage['inputTokens']:,} · 输出 {usage['outputTokens']:,} token",
            number=number,
            usage=usage,
        )
    late = not paper50.live(s, t) or t >= pilot50.session_end(datetime.fromisoformat(s["lastCall"]))
    if error:
        if not late and (guide := pilot50.reminder(arg.size, error)):
            desk.reminder = (meta["marker"], guide)
        _report_error(
            desk, s, t, cloud_jobs.CALL, error, meta, status=arg.status, retry_after=arg.retry_after
        )
        return
    if late:
        info = "已记录服务用量" if usage else "未收到服务用量"
        paper50.event(
            s,
            t,
            "expire",
            f"#{number} 回答已跨交易时段，{info}，未采纳这次判断",
            number=number,
            stage=meta["stage"],
        )
        desk.commit(s)
        return
    packet = meta["packet"]
    if meta["stage"] == "scout":
        scan = s["scan"]
        if cloud_policy.elapsed(t, scan["observed"]) > pilot50.BATCH_LIFE:
            cloud_policy.cancel_scan(s, t)
            desk.commit(s)
            return
        if packet["part"] != scan["index"] + 1:
            return
        scan["index"] += 1
        scan["seen"] += len(packet["rows"])
        today["maxSeen"] = max(today["maxSeen"], scan["seen"])
        names = {r[0]: r[1] for r in packet["rows"]}
        desk.picks.extend(dict(p, number=number, name=names[p["code"]]) for p in answer["picks"])
        paper50.event(
            s,
            t,
            "scout",
            f"第 {scan['index']} 批 · 入围 {len(answer['picks'])} 只 · {answer['view']}",
            number=number,
            answer=answer,
        )
        if scan["index"] == scan["parts"]:
            if scan["seen"] != scan["valid"]:
                raise ValueError("初选未覆盖所有批次")
            today["scans"] += 1
            scan["completed"] = stamp(t)
            s["candidates"] = desk.picks
            desk.parts = []
            desk.picks = []
            paper50.event(
                s,
                t,
                "coverage",
                f"云端已完成 {scan['seen']} 只初选，保留 {len(s['candidates'])} 只",
                scan=scan.copy(),
            )
            if not s["candidates"] and not s["book"]["holdings"]:
                cloud_policy.empty_answer(s, t, answer)
    else:
        try:
            for match in packet.get("priceTrigger", {}).get("matches", []):
                if cloud_policy.price_conflict(
                    desk.b.core, match["code"], match["sample"], match["first"]
                ) or cloud_policy.price_conflict(
                    desk.b.core, match["code"], match["confirmed"], match["current"]
                ):
                    raise ValueError("提前复查的报价发生同秒冲突，已放弃本次判断")
            paper50.accept(s, answer, packet, t, sources=meta.get("sources"))
        except ValueError as exc:
            _report_error(desk, s, t, cloud_jobs.CALL, str(exc), meta)
            return
        desk.last_tick = None
    s.update(retry="", errors=0)
    today.pop("lastFailure", None)
    desk.commit(s)
    if meta["stage"] == "scout":
        cloud_jobs.enrich_early(desk, s, t)
