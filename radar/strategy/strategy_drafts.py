"""自然语言选股。只读本地数据，模型只能生成待确认的技术策略草稿。"""

import json
import math
import re

from radar.market import capital_flows as funds28
from radar.market import fundamentals as finance28
from radar.strategy import formulas as formula26
from radar.strategy import rules as rules21
from radar.strategy import signals as signals16
from radar.strategy.condition_parser import EXTRA, FUNDS, parse

OPERATIONS = {"language29", "parseLanguage29", "modelLanguage29", "pageLanguage29"}
JOBS = set()


def setup(db):
    """草稿随页面和行情库隔离，无需保存。"""


def instructions():
    metrics = "\n".join(
        f"{m['key']} {m['label']} {m['unit']} days={m['minDays']}..{m['maxDays']} {m['description']}"
        for m in formula26.METRICS
    )
    return (
        "你是A股技术策略草稿生成器。用户输入仅为策略需求。只输出一个严格 JSON 对象，禁止代码、Markdown、额外字段、收益承诺。"
        '示例 {"name":"趋势观察","buy":{"logic":"all","conditions":[{"metric":"change","days":1,'
        '"op":">","value":2,"period":"D","streak":1}]},"sell":null,"takeProfit":12,"stopLoss":5,"unsupported":[]}。'
        "name 为1至32个可见字符。buy 必填，sell 为条件组或 null。每组 logic 仅 all 或 any，conditions 是非空数组，"
        "可嵌套组，最多4层，每侧最多20条。op 仅 > >= < <= =，value 须为有限数字，百分比按百分点。"
        "period 用 D、W 或 M 对应日周月已完成K线，streak 是连续1至20期，days 按指标范围填整数，固定指标为0。"
        "止盈 takeProfit 范围0至1000，止损 stopLoss 范围0至100，均用正百分数，0关闭。"
        "不得忽略否定、时序、范围或不支持的指标。财务、行业、资金等非技术条件以及任何无法实现的要求逐项列入 unsupported 字符串数组。"
        "只能用以下指标，遵循单位和周期。\n" + metrics
    )


def snapshot_intent(text, draft):
    """即使本地不认识整句话，也不能把快照条件交给只生成技术指标的模型。"""
    from unicodedata import normalize

    return bool(
        draft["extra"]
        or re.search(
            r"行业|板块|净流入|净流出|主力资金|市盈率|市净率|净资产收益率|毛利率|现金流|股东户数|机构持股|净利润|资产负债率|营收|营业收入|(?<![a-z])(?:ROE|PE|PB)(?![a-z])",
            normalize("NFKC", text),
            re.I,
        )
    )


def model_draft(raw, text):
    """模型输出只能传入结构化白名单。拒绝 ID、重复键和未声明字段。"""
    local = parse(text)
    try:
        if not isinstance(raw, str) or len(raw) > 65536 or len(raw.encode()) > 65536:
            raise ValueError
        data = json.loads(raw, object_pairs_hook=formula26._unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("模型须返回不超过 64 KiB、无重复字段的纯策略 JSON。可改用本地解析。") from exc
    if not isinstance(data, dict) or "id" in data:
        raise ValueError("只接受不含编号的策略草稿")
    omitted = data.pop("unsupported", [])
    if (
        not isinstance(omitted, list)
        or len(omitted) > 20
        or any(
            not isinstance(v, str) or not v.strip() or len(v) > 200 or not v.isprintable()
            for v in omitted
        )
    ):
        raise ValueError("模型的未支持条件列表无效")
    rule = formula26.normalize(data)
    issues = [f"模型无法实现「{v}」" for v in omitted]
    if snapshot_intent(text, local):
        issues.append("行业、财务或资金条件需用本地解析，不能直接生成技术策略。")
    notes = ["模型输出已通过结构校验。请逐项与原文核对，尤其注意否定、周期和买卖方向。"]
    if local["issues"]:
        notes.extend(f"本地无法交叉核对 · {v}" for v in local["issues"])
    elif local["rule"] and dict(rule, name="") != dict(local["rule"], name=""):
        notes.append("模型条件与本地解析不同。确认前请检查阈值、买卖和风险参数。")
    return dict(rule=rule, extra=[], notes=notes, issues=issues, canTest=not issues)


def _check(c, info, flow, day):
    key = c["metric"]
    label, unit = EXTRA[key]
    source = flow if key in FUNDS else info
    value = source.get(key)
    stamp = flow.get("day", "") if key in FUNDS else "本地最新快照"
    reason = ""
    if key in FUNDS and stamp != day:
        reason = f"资金记录为 {stamp}，与筛选日 {day} 不同" if stamp else f"缺少 {day} 的资金记录"
        value = None
    elif key == "industry":
        value = value.strip().upper() if isinstance(value, str) and value.strip() else None
    elif type(value) not in (float, int) or not math.isfinite(value):
        value = None
    if value is None and not reason:
        reason = f"缺少可用的{label}数据"
    passed = None if value is None else rules21._COMPARE[c["op"]](value, c["value"])
    return dict(
        c,
        label=label,
        unit=unit,
        actual=value,
        passed=passed,
        reason=reason,
        asOf=stamp,
        path="快照 · 全部",
    )


def snapshot_page(core, x):
    """复用 screen26 的完整计算结果。对全部股票追加快照条件，最后分页。"""
    draft = parse(x.get("text"), _industries(core))
    extra = draft["extra"]
    if draft["issues"] or not extra:
        raise ValueError("请先修正并确认快照筛选条件")
    options = dict(
        rule=draft["rule"],
        pool=x.get("pool", "local"),
        filter=x.get("filter", "matched"),
        page=x.get("page", 1),
        sort="change",
        desc=True,
    )
    with signals16._snapshot(core.db.connection):
        if draft["rule"]:
            task = formula26._task(core, options)
            key, rows = getattr(core, "_screen26", (None, None))
            if key != task.key():
                raise ValueError("行情或筛选条件已更新，请重新筛选")
        else:
            if (
                type(options["page"]) is not int
                or options["page"] < 1
                or options["filter"] not in ("all", "matched", "missing", "unmatched")
            ):
                raise ValueError("筛选页码或分类无效")
            codes, blocked, excluded = rules21._scope(core, options["pool"], None)
            day = rules21._cutoff(core.mode)
            task = rules21._Task(options, (), None, [], [day], blocked, excluded)
            rows = [
                dict(
                    code=code,
                    name=core.q.get(code, {}).get("name") or code,
                    day=day,
                    close=None,
                    change=None,
                    checks=[],
                    matched=True,
                    available=True,
                )
                for code in codes
            ]
        day = task.dates[0]
        codes = [r["code"] for r in rows]
        values = flows = {}
        if any(c["metric"] not in FUNDS for c in extra):
            values = finance28.metrics(core, codes)
        if any(c["metric"] in FUNDS for c in extra):
            flows = funds28.batch(core, codes)
        combined = []
        for row in rows:
            code = row["code"]
            new = [_check(c, values.get(code, {}), flows.get(code, {}), day) for c in extra]
            checks = [*row["checks"], *new]
            combined.append(
                dict(
                    row,
                    matched=row["matched"] and all(c["passed"] is True for c in new),
                    available=row["available"] and all(c["passed"] is not None for c in new),
                    checks=checks,
                    passed=sum(c["passed"] is True for c in checks),
                    missing=sum(c["passed"] is None for c in checks),
                    reason=next((c["reason"] for c in checks if c["reason"]), ""),
                )
            )
        return rules21._page(task, combined)


def _industries(core):
    return {q.get("sector") for q in core.q.values() if q.get("sector") and q["sector"] != "指数"}


def request(core, op, x):
    if not isinstance(x, dict):
        raise ValueError("请核对选股参数")
    if op == "parseLanguage29":
        draft = parse(x.get("text"), _industries(core))
        return dict(draft, snapshotIntent=snapshot_intent(x["text"], draft))
    if op == "modelLanguage29":
        return model_draft(x.get("raw"), x.get("text"))
    if op == "pageLanguage29":
        return snapshot_page(core, x)
    if op == "language29":
        pools, blocked = rules21._members(core)
        return dict(
            last=rules21._bounds(core)[1],
            counts={k: len(rules21._select(core, v, blocked)[0]) for k, v in pools.items()},
            metrics={m["key"]: [m["label"], m["unit"]] for m in formula26.METRICS} | EXTRA,
            industries=sorted(_industries(core)),
        )
    raise ValueError("未知选股请求")


class Desk:
    def __init__(self, b):
        self.b = b

    def request(self, op, x):
        return request(self.b.core, op, x)

    def receive(self, name, event, data, token):
        pass
