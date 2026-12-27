"""Apply workspace results and persist complete snapshots on the owner thread."""

from radar.app.workspace_jobs import BARS, CACHE, CLOSE, DEEP, DETAIL, EXTRA, POOL, TRACK, VIEW, WIDE
from radar.backtest import intraday_flows as liveflow50
from radar.base import timing
from radar.market import capital_flows as funds28
from radar.market import dataset as point52
from radar.market import foreground_refresh as viewport50
from radar.market import fundamentals as finance28
from radar.market import rankings as board50
from radar.market import snapshots as market50
from radar.research import close_review as daily50
from radar.research import close_schedule as closeplan50
from radar.research import follow_up as track50
from radar.research import intraday_timeline as timeline50
from radar.research import price_downloads as supplement50


def _save_frame(db, frame, body, listing="", *, directory=None):
    with db:
        if listing:
            market50.write_payload(db, "directory", frame["observed"], listing)
        names = ["snapshot"]
        if frame["phase"] in (timing.CLOSED, timing.PREVIOUS):
            names.append("closing")
        for k in names:
            market50.write_payload(db, k, frame["observed"], body)
        if directory:
            point52.capture(db, directory, frame, body)


def _received_frame(desk, arg, *, listing=""):
    directory, frame, indexed, body, summary, sectors = arg
    if desk.frame.get("observed", "") > frame.get("observed", ""):
        return False
    if body:
        if (
            frame.get("phase") in (timing.LIVE, timing.NOON)
            and frame.get("phase") == desk.frame.get("phase")
            and summary.get("count", 0) < desk.summary.get("count", 0) * 0.8
            and market50.headline(desk.summary, timing.now()).get("quality") == frame["phase"]
        ):
            desk.issues[WIDE] = f"本次只核实 {summary.get('count', 0):,} 只，保留上一次仍有效的行情快照"
            desk.cache_prices({c: q for c, q in frame["quotes"].items() if c in desk.focussed})
            return False
        if (
            frame.get("phase") in (timing.CLOSED, timing.PREVIOUS)
            and desk.frame.get("phase") in (timing.CLOSED, timing.PREVIOUS)
            and desk.frame.get("quotes")
            and len(frame["quotes"]) < len(desk.frame["quotes"])
        ):
            prev = max(q["time"][:10] for q in desk.frame["quotes"].values())
            now = max(q["time"][:10] for q in frame["quotes"].values())
            if prev == now:
                desk.issues[WIDE] = "本次收盘覆盖较少，保留上次收盘快照"
                return False
        _save_frame(desk.db, frame, body, listing, directory=directory)
    desk.frame, desk.indexed, desk.directory = frame, indexed, directory
    desk.personal_cache.clear()
    desk.sectors = sectors
    desk.summary = summary
    return True


def received_close(desk, arg):
    report, got, extra = arg
    if not desk.simulated and report["day"] != market50.asof(timing.now()):
        desk.requested = ""
        raise ValueError("跨过收盘日，已忽略旧结果。请重新生成")
    if extra["reports"]:
        finance28._save(desk.db, extra["reports"])
    if extra.get("flows"):
        funds28._save(desk.db, extra["flows"], False)
    saved, note = daily50.record(
        desk.db,
        report,
        got,
        contrasts=extra.get("contrasts"),
        trail=extra.get("trail"),
        archive59=extra.get("archive59"),
    )
    # Conflicts can invalidate observations even when a smaller new report is discarded.
    desk.cancel(TRACK)
    desk.tracking.clear()
    desk.card = daily50.digest(saved)
    if report["online"] and desk.cfg["network"]:
        desk.set_plan(closeplan50.after(desk.plan, saved, timing.now()))
    return f"{saved['day']} · {note} · {saved['market']['n']:,} 只收盘样本"


def receive(desk, name, event, arg, token):
    if token is not desk.b.jobs.get(name) or token.is_set() or not desk.attached:
        return
    try:
        if name == DETAIL and desk.reader.automatic and not desk.readable():
            desk.stop_reading()
            return
        if name == board50.JOB:
            desk.board.receive(event, arg, timing.now(), _received_frame)
            return
        if event == "progress":
            desk.progress[name] = str(arg)[:120]
            desk.b.send(workProgress50=desk.progress.copy())
            return
        if name == liveflow50.JOB:
            desk.money.receive(event, arg)
            return
        if name == timeline50.JOB:
            desk.line.receive(event, arg)
            return
        if name == DETAIL and event == "financeBatch":
            desk.finance_batch(arg)
            return
        if name == DETAIL and event == "section":
            desk.section(arg)
            return
        if name == WIDE and event == "previews":
            phase, updates = arg
            if not desk.names_only and phase == market50.phase_key(timing.now()):
                desk.preview_phase = phase
                for c, q in updates.items():
                    if q:
                        desk.pending_prices[c] = q
                    else:
                        desk.pending_prices.pop(c, None)
                codes, full = desk.visible()
                if not full and any(c in updates for c in codes):
                    desk.b.send(previewQuotes50=True)
            return
        if name == WIDE and event == "listing":
            directory, indexed, body = arg
            with desk.db:
                market50.write_payload(desk.db, "directory", market50.stamp(timing.now()), body)
            desk.directory, desk.indexed = directory, indexed
            desk.send(workChanged50="listing")
            return
        if name == EXTRA and event in ("bars", "reports"):
            desk.expansion.write(desk.b.core, event, arg)
            return
        if name == CLOSE and event == "bars":
            supplement50.save(desk.b.core, *arg)
            return
        if name == BARS and event == "bars":
            desk.added += int(bool(supplement50.save(desk.b.core, *arg)))
            return
        if name == DEEP and event == "reports":
            desk.saved[arg[0]["kind"]] += finance28._save(desk.db, arg)
            return
        if event not in ("done", "error"):
            return
        desk.b.jobs.pop(name, None)
        desk.progress.pop(name, None)
        if name == WIDE:
            desk.clear_previews()
        if name == DETAIL:
            desk.reader.automatic = False
        if event == "error":
            if name == VIEW:
                desk.rate.received(timing.now(), False, str(arg))
            desk.retry(name)
            desk.issues[name] = str(arg)[:220]
            if name == EXTRA:
                desk.expansion.finish(desk.db, "failed", ["补资料未完成，已保留核实的批次"])
            if name == WIDE:
                desk.review_after = False
            desk.send(workChanged50=name)
            return
        extra = {}
        if name == POOL:
            desk.pool_check = arg
        elif name in (CACHE, WIDE):
            if arg is not None and _received_frame(desk, arg):
                if desk.complete_personal(desk.frame.get("quotes")):
                    extra["state"] = desk.snapshot()
            if name == WIDE and desk.review_after:
                desk.review_after = False
                if timing.phase(timing.now()) in (timing.CLOSED, timing.PREVIOUS):
                    desk.start_review(True)
                else:
                    desk.retry(WIDE)
        elif name == EXTRA:
            desk.expansion.finish(
                desk.db, "partial" if arg["issues"] else "done", arg["issues"], arg.get("needed")
            )
            if desk.expansion.changed() and desk.expansion.state["day"] == market50.asof(timing.now()):
                desk.start_review(False, expansion=desk.expansion.state)
        elif name == TRACK:
            version, result = arg
            if version != track50.revision(desk.db):
                raise ValueError("复盘刚刚更新，请重新统计")
            desk.tracking[version, result["n"]] = result
            extra["past50"] = result
        elif name == CLOSE:
            extra["reviewNote50"] = received_close(desk, arg)
        elif name == DETAIL:
            extra["profileChanged50"] = desk.section_code
            extra["state"] = desk.snapshot()
        elif name == BARS:
            if arg["stopped"]:
                desk.issues[BARS] = "连续三次未取得日线，已停止。保留已完成的日线，下次可继续"
            extra["reportNote50"] = (
                f"日线新增 {desk.added:,} 只，已齐全 {arg['ready']:,} 只，"
                f"未通过或未写入 {arg['missing'] + arg['fetched'] - desk.added:,} 只，"
                f"自选与持仓缺可用收盘 {arg['absent']:,} 只"
            )
            if desk.added:
                desk.start_review(False)
        elif name == DEEP:
            if arg["issues"]:
                desk.issues[DEEP] = "。".join(arg["issues"])
            labels = dict(value="行业估值", report="近期财报")
            extra["reportNote50"] = " · ".join(
                f"{labels[k]}补齐 {desk.saved[k]:,} / {n:,} 只" if n else f"{labels[k]}已齐全"
                for k, n in arg["needed"].items()
            )
            if any(desk.saved.values()):
                desk.start_review(False)
        elif name == VIEW:
            t = timing.now()
            wanted = set(desk.visible()[0])
            if not viewport50.active(desk.b, t) or not wanted:
                return
            fresh = {q["code"]: q for q in arg if market50.current(q, t) and q["code"] in wanted}
            desk.issues.pop(VIEW, None)
            if len(fresh) < len(wanted):
                desk.issues[VIEW] = (
                    f"本次未取得 {len(wanted) - len(fresh)} / {len(wanted)} 只的有效报价，请核对时间与来源"
                )
            desk.rate.received(t, bool(fresh))
            desk.cache_prices(fresh)
            if not desk.personal_page and desk.complete_personal(fresh):
                extra["state"] = desk.snapshot()
            desk.send(viewportChanged50=True, **extra)
            return
        desk.send(workChanged50=name, **extra)
    except Exception as exc:
        desk.cancel(name)
        desk.issues[name] = (
            str(exc)[:150] if isinstance(exc, ValueError) else "任务未完成，请检查资料与磁盘空间"
        )
        try:
            if name == EXTRA:
                desk.expansion.finish(desk.db, "failed", ["无法保存补充资料，请检查本机存储"])
            desk.retry(name)
        except Exception:
            desk.issues[name] = "无法保存自动复盘状态，请检查磁盘空间或手动更新"
        desk.b.services.record_error(desk.issues[name])
        desk.send(workChanged50=name)
