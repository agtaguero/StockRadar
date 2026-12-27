"""Immutable, local-only strategy versions and the shared scan definition."""

import copy
import hashlib
import json
import re

from radar.base import timing
from radar.market import dataset as point52
from radar.market import execution as execution16
from radar.strategy import condition_parser as parse29
from radar.strategy import expressions as expr54
from radar.strategy import factors
from radar.strategy import formulas as formula26

VERSION = "5.4.0"
FILE_ID = "StockRadar.strategy/1"
OPERATIONS = {
    "strategies54",
    "textStrategy54",
    "checkStrategy54",
    "saveStrategy54",
    "loadStrategy54",
    "diffStrategy54",
}


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS strategy54(
      id INTEGER PRIMARY KEY, family INTEGER NOT NULL, revision INTEGER NOT NULL,
      parent INTEGER, name TEXT NOT NULL, fingerprint TEXT NOT NULL, created TEXT NOT NULL, body TEXT NOT NULL,
      UNIQUE(family, revision))""")


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def build(key="balance", pool="local"):
    t = factors.template(key)
    keep = ("name", "horizon", "factors", "filters", "minScore", "minCoverage", "limit")
    return dict(
        {k: t[k] for k in keep},
        version=VERSION,
        pool=pool,
        status="known",
        cutoff="23:59",
        industryName="",
        custom=[],
        exits=[],
        entryLogic="all",
        exitLogic="any",
        stopLoss=6,
        takeProfit=0,
        maxPositions=5,
        maxWeight=20,
        industryCap=40,
        rebalance=5,
        hold=20,
        rotate=True,
        costs=execution16.DEFAULT_COSTS.copy(),
        capital=100000,
    )


def _check_text(s, n):
    return isinstance(s, str) and len(s) <= n and (not s or s == s.strip() and s.isprintable())


def validate(raw):
    if not isinstance(raw, dict) or set(raw) != set(build()) or raw.get("version") != VERSION:
        raise ValueError("策略字段或结构版本不符，请先转换到当前格式")
    if not _check_text(raw["name"], 36) or not raw["name"]:
        raise ValueError("策略名称需要 1 至 36 字")
    if raw["horizon"] not in ("短线", "波段", "长线") or not _check_text(raw["industryName"], 32):
        raise ValueError("请核对周期和行业名称")
    if (
        not isinstance(raw["pool"], str)
        or raw["pool"] not in point52.POOLS
        or raw["status"] not in ("known", "strict")
    ):
        raise ValueError("请核对股票范围及状态要求")
    if not isinstance(raw["cutoff"], str) or not re.fullmatch(
        r"(?:1[5-9]|2[0-3]):[0-5]\d", raw["cutoff"]
    ):
        raise ValueError("截止时间需在北京时间 15:00 至 23:59 之间")
    program = expr54.Program(raw["custom"])
    factors.validate(raw, program.fields)
    for side in ("entryLogic", "exitLogic"):
        if raw[side] not in ("all", "any"):
            raise ValueError("入选或退出条件须选择全部或任一")
    if type(raw["rotate"]) is not bool:
        raise ValueError("请核对调仓退出选项")
    for k, lo, hi, label in (
        ("maxPositions", 1, 50, "持仓数"),
        ("maxWeight", 1, 100, "单股上限"),
        ("industryCap", 1, 100, "行业上限"),
        ("rebalance", 1, 250, "调仓间隔"),
        ("hold", 0, 650, "持有上限"),
        ("capital", 1000, 100000000, "初始资金"),
    ):
        if type(raw[k]) is not int or not lo <= raw[k] <= hi:
            raise ValueError(f"{label}需要 {lo} 至 {hi} 的整数")
    for k, hi in (("stopLoss", 100), ("takeProfit", 1000)):
        if not factors.valid_number(raw[k]) or not 0 <= raw[k] <= hi:
            raise ValueError(f"止损在 0 至 100 之间，止盈在 0 至 1000 之间，当前上限 {hi}")
    if not isinstance(raw["costs"], dict) or set(raw["costs"]) != set(execution16.DEFAULT_COSTS):
        raise ValueError("请核对完整的交易费用")
    costs = execution16.validate_costs(raw["costs"])
    if costs != raw["costs"]:
        raise ValueError("最低佣金请精确到分")
    factors.validate(dict(raw, filters=raw["exits"]), program.fields)
    for a in raw["factors"]:
        if set(a) != {"key", "weight", "direction", "required"}:
            raise ValueError("请核对因子参数")
    for a in raw["filters"] + raw["exits"]:
        if set(a) != {"key", "op", "value"}:
            raise ValueError("请核对进出场条件")
    return copy.deepcopy(raw)


def export_json(spec):
    spec = validate(spec)
    return json.dumps(
        dict(type=FILE_ID, strategy=spec, sha256=digest(spec)),
        ensure_ascii=False,
        allow_nan=False,
        indent=2,
    )


def import_json(raw):
    if not isinstance(raw, bytes) or len(raw) > 65536:
        raise ValueError("策略文件上限为 64 KB")
    try:
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=formula26._unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("请导入 UTF-8 编码、无重复字段的策略 JSON") from exc
    if not isinstance(obj, dict) or set(obj) != {"type", "strategy", "sha256"} or obj["type"] != FILE_ID:
        raise ValueError("文件不是支持的多因子策略格式")
    spec = validate(obj["strategy"])
    if obj["sha256"] != digest(spec):
        raise ValueError("策略校验不一致，文件可能已被改动")
    return spec


def _convert(t):
    if (
        not isinstance(t, dict)
        or "metric" not in t
        or t.get("period", "D") != "D"
        or t.get("streak", 1) != 1
    ):
        raise ValueError("多周期、连续或嵌套条件请在原策略工坊使用")
    k, val, n = t["metric"], t["value"], t.get("days", 0)
    alias = {
        "change": "ret" + str(n),
        "bias": "ma" + str(n),
        "priceCross": "cross" + str(n),
        "close": "price",
    }
    if k == "amount":
        val = round(val * 1e8, 6)
    if k == "breakout" and n == 20:
        k = "peak"
    k = alias.get(k, k)
    if k not in factors.FIELDS or (k == "volumeRatio" and n != 5) or k == "industry":
        raise ValueError(f"暂不支持直接映射 {t['metric']} {n or ''}，请在原工坊查看或改用本地公式")
    return dict(key=k, op=t["op"], value=val)


def parse(text):
    """Never drop a clause. Only apply this entire patch after explicit review."""
    parsed = parse29.parse(text)
    issues = list(parsed["issues"])
    notes = list(parsed["notes"])
    if parsed["extra"] and issues == ["请至少提供一条买入条件。"]:
        # The older parser requires a technical entry for a sell or stop.
        # A sentinel allows extra-only entries, but must never become a gate.
        merged = parse29.parse("涨幅大于0%，" + text) if len(text) <= 590 else {}
        if merged.get("rule") and not merged["issues"] and merged["rule"]["buy"]["logic"] == "all":
            merged["rule"]["buy"]["conditions"].pop(0)
            parsed = merged
            issues = []
            notes = list(parsed["notes"])
    rule = parsed["rule"] or {}
    patch = dict(
        filters=[],
        exits=[],
        entryLogic="all",
        exitLogic="all",
        industryName="",
        stopLoss=rule.get("stopLoss", 0),
        takeProfit=rule.get("takeProfit", 0),
    )
    for src, dst, logic in (("buy", "filters", "entryLogic"), ("sell", "exits", "exitLogic")):
        block = rule.get(src) or {}
        patch[logic] = block.get("logic", "all")
        for t in block.get("conditions", []):
            try:
                patch[dst].append(_convert(t))
            except ValueError as exc:
                issues.append(str(exc))
    if patch["entryLogic"] == "any" and parsed["extra"]:
        issues.append("混合「或」与财务或资金条件需要拆分，避免改变条件范围")
    for t in parsed["extra"]:
        if t["metric"] == "industry":
            if patch["industryName"] or t["op"] != "=":
                issues.append("仅能限定一个行业全名")
            else:
                patch["industryName"] = t["value"]
        else:
            try:
                patch["filters"].append(_convert(t))
            except ValueError as exc:
                issues.append(str(exc))
    if not patch["filters"] and not patch["industryName"]:
        issues.append("至少输入一个可转换的入选条件")
    if len(patch["filters"]) > 20 or len(patch["exits"]) > 20:
        issues.append("每侧不能超过 20 条条件")
    return dict(text=text, patch=patch, issues=list(dict.fromkeys(issues)), notes=notes)


def _item(row):
    value = dict(row)
    if "body" in value:
        spec = validate(json.loads(value.pop("body")))
        if digest(spec) != value["fingerprint"]:
            raise ValueError("策略版本与保存的摘要不符，请核对本机资料")
        value["spec"] = spec
    return value


def load(db, key):
    if type(key) is not int or key <= 0:
        raise ValueError("请指定已保存的策略版本")
    row = db.execute("SELECT * FROM strategy54 WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("该版本在当前资料库不存在")
    return _item(row)


def saved(db):
    return [
        _item(r)
        for r in db.execute(
            "SELECT id,family,revision,parent,name,fingerprint,created FROM strategy54 ORDER BY id DESC"
        )
    ]


def save(db, raw, parent=None):
    spec = validate(raw)
    fingerprint = digest(spec)
    with db:
        index = db.execute("SELECT coalesce(max(id),0)+1 FROM strategy54").fetchone()[0]
        if index > 2000:
            raise ValueError("当前库已保存 2000 个版本，请先导出整理")
        family, version = index, 1
        if parent is not None:
            prior = load(db, parent)
            family = prior["family"]
            version = db.execute(
                "SELECT max(revision)+1 FROM strategy54 WHERE family=?", (family,)
            ).fetchone()[0]
            if prior["fingerprint"] == fingerprint:
                raise ValueError("与当前版本完全相同，无需重复保存")
        db.execute(
            "INSERT INTO strategy54 VALUES(?,?,?,?,?,?,?,?)",
            (
                index,
                family,
                version,
                parent,
                spec["name"],
                fingerprint,
                timing.now().isoformat(" ", timespec="seconds"),
                canonical(spec),
            ),
        )
    return load(db, index)


def comparison(db, a, b):
    versions = [load(db, key) for key in (a, b)]
    left, right = (v["spec"] for v in versions)
    return dict(
        left=versions[0],
        right=versions[1],
        changes=[dict(field=k, previous=left[k], current=right[k]) for k in left if left[k] != right[k]],
    )


def request(core, op, x):
    if op == "strategies54":
        defaults = point52.defaults(core)
        return dict(
            **defaults,
            catalog=factors.catalog(),
            versions=core.db.read(saved),
            presets={k: build(k, defaults["form"]["pool"]) for k in factors.TEMPLATES},
        )
    if op == "textStrategy54":
        return parse(x.get("text"))
    if op == "checkStrategy54":
        spec = validate(x.get("spec"))
        return dict(fingerprint=digest(spec), spec=spec)
    if op == "saveStrategy54":
        return core.db.run(save, x.get("spec"), x.get("parent"))
    if op == "loadStrategy54":
        return core.db.read(load, x.get("id"))
    if op == "diffStrategy54":
        return core.db.read(comparison, x.get("before"), x.get("after"))
    raise ValueError("未知策略操作")


def prepare(db, x, *, strict=False):
    record = load(db, x.get("id"))
    spec = record["spec"]
    args = {k: spec[k] for k in ("pool", "cutoff", "status")}
    args.update(
        start=x.get("start"),
        end=x.get("end"),
        basis="strict" if strict else x.get("basis", "strict"),
        strategy=spec,
        identity={k: v for k, v in record.items() if k != "spec"},
    )
    return args


def scan(data, x):
    spec = validate(x["strategy"])
    program = expr54.Program(spec["custom"])
    r = factors.report(data, spec, fields=program.fields, custom=program.apply, extra=program.inputs)
    r.update(identity=x["identity"], fields=program.fields)
    return r
