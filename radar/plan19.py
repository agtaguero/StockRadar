"""交易计划、仓位估算和本地风控提醒。任何操作均不会提交真实或模拟委托。"""

import json
from contextlib import contextmanager

from . import execution16, factors15, multi15, paper16, risk19

OPERATIONS = {"plan19", "draft19", "savePlan19", "deletePlan19", "saveRisk19", "size19"}
_STATES = ("观察中", "已确认", "持有中", "已结束")
_ORDER = ("条件满足", "等待确认", "持续观察", "风险升高")


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS plans19 (
        id INTEGER PRIMARY KEY AUTOINCREMENT, account INTEGER NOT NULL, data TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS plans19_owner ON plans19(account,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS risk19 (
        account INTEGER PRIMARY KEY, data TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS notices19 (
        account INTEGER NOT NULL, day TEXT NOT NULL, event TEXT NOT NULL,
        message TEXT NOT NULL, PRIMARY KEY (account,day,event))""")


@contextmanager
def _atomic(db):
    db.execute("SAVEPOINT plan19_request")
    try:
        yield
        db.execute("RELEASE plan19_request")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK TO plan19_request")
            db.execute("RELEASE plan19_request")
        raise


def _plans(account):
    return [
        dict(json.loads(raw), id=key)
        for key, raw in account.db.execute(
            "SELECT id,data FROM plans19 WHERE account=? ORDER BY id DESC", (account.key,)
        )
    ]


def _signals(account, code, q):
    from . import panorama, screen15

    core, db, day = account.core, account.db, account.day
    auctions = factors15.load_auctions(db, day)
    if account.paper:
        series = risk19._bars(db, code, day, 60)
        bars = [series[d] for d in sorted(series)]
        index = risk19._bars(db, "sh000300", day, 21)
        ctx = dict(
            benchmark20=factors15.benchmark20(account.quote("sh000300"), index.values()),
            auction=factors15.auction_for(q, auctions.get(code)),
        )
    else:
        sample = panorama.select_sample(core.q.values(), core.mode, account.clock)

        def history(c):
            if c in (code, "sh000300"):
                return screen15._history(db, c, day)
            # 其他个股仅为情绪评分提供昨板依据。连续板高度不参与评分。
            result = []
            for stamp, raw, final in db.execute(
                """SELECT date,data,finalized FROM bars WHERE code=? AND date<?
                   ORDER BY date DESC LIMIT 2""",
                (c, day),
            ):
                bar = paper16._object(raw)
                if bar.get("date") == stamp:
                    result.append(dict(bar, finalized=bool(final)))
            return result[::-1]

        bars = history(code)
        contexts = factors15.contexts(
            sample,
            history,
            benchmark=account.quote("sh000300"),
            auctions=auctions,
            market=core.market_info,
        )
        ctx = contexts.get(code, {})
    return multi15.evaluate(q, bars, ctx, core.weights15)


def _draft(account, code, strategy):
    execution16.minimum(code)
    q = account.quote(code)
    obj = dict(
        id=None,
        code=code,
        name=q.get("name") or account.core.q.get(code, {}).get("name") or code,
        status=_STATES[0],
        time=q.get("time", ""),
        price=q.get("price"),
        note="",
        updated="",
        rr=None,
    )
    if strategy == "自定义":
        return dict(
            obj,
            strategy=strategy,
            zoneLow=None,
            zoneHigh=None,
            entry=q.get("price"),
            stop=None,
            target=None,
            days=5,
            confirm="",
            risks="",
            source="手动填写",
            signalStatus="",
            score=None,
        )
    if strategy and strategy not in multi15.STRATEGIES:
        raise ValueError("请选择已有策略或自定义计划")
    if not q or not q.get("prev"):
        raise ValueError("缺同日有效报价或相邻昨收，请刷新、补齐日线或使用自定义计划")
    options = [s for s in _signals(account, code, q) if not strategy or s["strategy"] == strategy]
    valid = [s for s in options if s["available"]]
    if not valid:
        raise ValueError((options[0]["missing"] or "缺少有效信号") + "。可选择其他策略或自定义计划")
    s = min(valid, key=lambda item: (_ORDER.index(item["status"]), -item["score"]))
    low, high, stop, target = [round(s[k] * 100) for k in ("zoneLow", "zoneHigh", "stop", "resistance")]
    # 保留原形态失效价，关注区间与失效线重叠时收窄下沿。
    low = max(stop + 1, low)
    if high < low:
        raise ValueError("关注区间已失效，请检查行情或使用自定义计划")
    entry = (low + high + 1) // 2
    notes = list(s["risks"])
    source = s["ratioSource"]
    if target <= high:
        target = max(high + 1, entry + 2 * (entry - stop))
        source = "阻力未高于区间，目标按两倍风险距离估算并高于区间"
        notes.append("原阻力位未高于关注区间，须另核目标空间")
    if s["status"] != "条件满足":
        notes.append("当前信号未确认，价格进入关注区间仍须复核")
    if account.paper:
        notes.append("按账户日重算，未还原历史行业和情绪截面")
    notes.append("跳空、跌停和 T+1 可能使失效价无法执行")
    obj.update(
        strategy=s["strategy"],
        zoneLow=low / 100,
        zoneHigh=high / 100,
        entry=entry / 100,
        stop=stop / 100,
        target=target / 100,
        days=5 if s["style"] == "短线" else 20,
        confirm=s["trigger"],
        risks="。".join(notes),
        source=f"{s['style']} · 初始目标参考 · {source}",
        signalStatus=s["status"],
        score=s["score"],
        rr=round((target - entry) / (entry - stop), 2),
    )
    return obj


def _plan_id(key):
    if type(key) is not int or not 0 < key < 2**63:
        raise ValueError("请选择有效的交易计划")
    return key


def _drafts(account):
    # 用户编辑期间可能刷新行情。保留生成时的依据，随当前 Store 关闭而丢弃。
    store = account.core.db
    if not hasattr(store, "_drafts19"):
        store._drafts19 = {}
    return store._drafts19


def _draft_key(account, plan):
    return account.key, plan["code"], plan["strategy"], plan["time"]


def _save(account, plan):
    if not isinstance(plan, dict):
        raise ValueError("计划格式无效")
    key = plan.get("id")
    if key is not None:
        row = account.db.execute(
            "SELECT data FROM plans19 WHERE account=? AND id=?", (account.key, _plan_id(key))
        ).fetchone()
        if not row:
            raise ValueError("该账户中没有此计划")
        saved = json.loads(row[0])
        if plan.get("code") != saved["code"] or plan.get("strategy") != saved["strategy"]:
            raise ValueError("修改股票或策略需另建计划")
    elif all(isinstance(plan.get(k), str) for k in ("code", "strategy", "time")) and (
        seed := _drafts(account).get(_draft_key(account, plan))
    ):
        saved = seed.copy()
    else:
        saved = _draft(account, plan.get("code"), plan.get("strategy", "自定义"))
        if saved["strategy"] != "自定义" and plan.get("time", saved["time"]) != saved["time"]:
            raise ValueError("行情日期或时间已变化，请重新生成计划")
    keys = ("stop", "zoneLow", "entry", "zoneHigh", "target")
    stop, low, entry, high, target = [risk19.cents(plan.get(k), "各项价格") for k in keys]
    if not stop < low <= entry <= high < target:
        raise ValueError("须满足失效价 < 区间下限 ≤ 计划价 ≤ 区间上限 < 目标价")
    for k, price in zip(keys, (stop, low, entry, high, target)):
        saved[k] = price / 100
    for k, title in (("confirm", "确认条件"), ("risks", "主要风险"), ("note", "备注")):
        value = plan.get(k, "")
        if (
            not isinstance(value, str)
            or (not value.strip() and k != "note")
            or len(value) > 1000
            or any(not c.isprintable() and c not in "\r\n\t　" for c in value)
        ):
            raise ValueError(f"{title}请填写有效文本，最多 1000 字")
        saved[k] = value.strip()
    days, state = plan.get("days"), plan.get("status", _STATES[0])
    if type(days) is not int or not 1 <= days <= 250 or state not in _STATES:
        raise ValueError("计划状态无效或持有天数超出 1 至 250 个交易日")
    saved.update(
        days=days,
        status=state,
        rr=round((target - entry) / (entry - stop), 2),
        updated=account.clock.isoformat(" ", timespec="seconds"),
    )
    raw = paper16._dump(saved)
    if key is None:
        return account.db.execute(
            "INSERT INTO plans19(account,data) VALUES(?,?)", (account.key, raw)
        ).lastrowid
    account.db.execute("UPDATE plans19 SET data=? WHERE id=? AND account=?", (raw, key, account.key))
    return key


def request(core, op, x):
    if op not in OPERATIONS or not isinstance(x, dict):
        raise ValueError("未知的交易计划操作或参数无效")
    db = core.db.connection
    with _atomic(db):
        a = risk19.Account(core, x.get("account", 0))
        message, saved_id = "", None
        if op == "draft19":
            plan = _draft(a, x.get("code"), x.get("strategy", ""))
            cache = _drafts(a)
            cache[_draft_key(a, plan)] = plan.copy()
            if len(cache) > 32:
                cache.pop(next(iter(cache)))
            return dict(plan=plan)
        if op == "size19":
            return a.size(x, _plans(a))
        if op == "savePlan19":
            saved_id = _save(a, x.get("plan"))
            message = "交易计划已保存"
        elif op == "deletePlan19":
            if not db.execute(
                "DELETE FROM plans19 WHERE id=? AND account=?", (_plan_id(x.get("id")), a.key)
            ).rowcount:
                raise ValueError("该账户中没有此计划")
            message = "交易计划已删除"
        elif op == "saveRisk19":
            a.settings = risk19.settings(x.get("settings"), a.settings)
            if a.key:
                a.settings["equity"] = None
            db.execute("INSERT OR REPLACE INTO risk19 VALUES(?,?)", (a.key, paper16._dump(a.settings)))
            message = "已保存当前账户的风险设置"
        plans = _plans(a)
        accounts = [dict(id=0, name="手动持仓", day=risk19._manual_day(core, a.clock))]
        accounts.extend(
            dict(r)
            for r in db.execute(
                "SELECT id,name,day FROM paper16_accounts WHERE mode=? ORDER BY id DESC", (core.mode,)
            )
        )
        return dict(
            account=a.key,
            accounts=accounts,
            notices=[
                r[0]
                for r in db.execute(
                    "SELECT message FROM notices19 WHERE account=? ORDER BY rowid DESC LIMIT 30",
                    (a.key,),
                )
            ],
            plans=plans,
            settings=a.settings,
            risk=a.evaluate(plans),
            costs=a.costs,
            strategies=list(multi15.STRATEGIES),
            message=message,
            savedId=saved_id,
        )


def follow_codes(core):
    a = risk19.Account(core, 0)
    if not a.settings["enabled"]:
        return []
    return sorted({p["code"] for p in _plans(a) if p["status"] != "已结束"})


def alerts(core):
    """同一账户、估值日、规则只通知一次。仅关联已加载个股的提醒进入旧版触发记录。"""
    db = core.db.connection
    out = []
    with _atomic(db):
        for key, raw in db.execute(
            """SELECT r.account,r.data FROM risk19 r LEFT JOIN paper16_accounts a
            ON a.id=r.account WHERE r.account=0 OR a.mode=?""",
            (core.mode,),
        ):
            if not json.loads(raw).get("enabled"):
                continue
            a = risk19.Account(core, key)
            a.evaluate(_plans(a))
            label = "模拟账户 " + a.paper["name"] if key else "手动持仓"
            for event, text, code in a.events:
                message = f"{label} {a.day} {text}"
                if not db.execute(
                    "INSERT OR IGNORE INTO notices19 VALUES(?,?,?,?)", (key, a.day, event, message)
                ).rowcount:
                    continue
                out.append(message)
                # 账户整体事件没有可跳转个股，只列入本账户的风险通知。
                if code in core.q:
                    db.execute(
                        "INSERT INTO alerts(code,time,message) VALUES(?,?,?)",
                        (code, a.clock.isoformat(" ", timespec="seconds"), message),
                    )
    return out
