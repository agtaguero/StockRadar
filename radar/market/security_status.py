"""Point-in-time security status and memberships. All dates and times use Beijing time."""

import csv
import io
import json
import secrets
from datetime import date, datetime, timedelta
from pathlib import Path

from radar.base.quote_fields import SECTORS
from radar.market import demo
from radar.market import disclosures as history30
from radar.market import minute_archive as archive25
from radar.market import statements as fmt
from radar.market import universe_versions as pool32

JOBS = set()
OPERATIONS = {"facts41", "stageFacts41", "writeFacts41", "voidFacts41", "legacyFacts41"}
FIELDS = dict(
    listed="上市状态",
    name="证券简称",
    st="风险标记",
    industry="行业",
    theme="概念",
    trade="交易状态",
    report="财务披露",
)
CHOICES = dict(
    listed=["上市", "退市", "未上市"],
    st=["正常", "ST", "*ST", "退市整理"],
    trade=["交易", "停牌", "复牌"],
    theme=["纳入", "移出"],
)
REQUIRED = ("listed", "st", "trade")
MODES = dict(
    off="沿用原回测",
    known="当时档案 · 排除已知限制",
    strict="当时档案 · 三项齐全",
    published="披露重建 · 含后来补录",
)
HEADER = ["证券代码", "生效日", "类型", "内容", "概念名称", "披露时间", "来源"]
KEYS = ["code", "day", "kind", "value", "slot", "published", "source"]
LIMIT = 5000


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS facts41(
        id INTEGER PRIMARY KEY, code TEXT NOT NULL, day TEXT NOT NULL,kind TEXT NOT NULL,
        slot TEXT NOT NULL,value TEXT NOT NULL,published TEXT NOT NULL,source TEXT NOT NULL,
        seen TEXT NOT NULL,version INTEGER NOT NULL,void INTEGER NOT NULL,
        UNIQUE(code,day,kind,slot,version))""")
    db.execute("CREATE INDEX IF NOT EXISTS facts41_seen ON facts41(code,seen)")


def _time(value):
    day, exact = fmt.disclosure(value)
    if not day:
        raise ValueError("请提供披露日期或时间")
    return (
        datetime.fromisoformat(exact).isoformat(" ")
        if exact
        else str(date.fromisoformat(day) + timedelta(days=1)) + " 00:00:00"
    )


def normalize(x, clock):
    code = fmt.code_of(x.get("code"))
    key = x.get("kind")
    if not isinstance(key, str):
        raise ValueError("请选择变更类型")
    kind = next((k for k, v in FIELDS.items() if v == key), key)
    if kind not in FIELDS:
        raise ValueError("未知的变更类型")
    day = fmt._day(x.get("day"))
    value = fmt._text(x.get("value"), 60)
    if kind in CHOICES and value not in CHOICES[kind]:
        raise ValueError(FIELDS[kind] + "仅支持 " + "、".join(CHOICES[kind]))
    slot = fmt._text(x.get("slot"), 40) if kind == "theme" else ""
    source = fmt._text(x.get("source"), 180)
    public, exact = fmt.disclosure(x.get("published"))
    if not public or public > clock[:10] or (exact and _time(exact) > clock):
        raise ValueError("请填写当前行情库时间内的实际披露时间")
    if kind == "report" and (day[5:] not in fmt.PERIOD_ENDS or day > public):
        raise ValueError("财务披露的生效日应填报告期末，不能晚于披露日")
    if day > str(date.fromisoformat(clock[:10]) + timedelta(days=366)):
        raise ValueError("生效日距当前行情库超过一年")
    return dict(
        code=code, day=day, kind=kind, value=value, slot=slot, published=exact or public, source=source
    )


def _key(r):
    return r["code"], r["day"], r["kind"], r["slot"]


def _latest(db, row):
    cur = db.execute(
        "SELECT * FROM facts41 WHERE code=? AND day=? AND kind=? AND slot=? ORDER BY version DESC LIMIT 1",
        _key(row),
    )
    rec = cur.fetchone()
    return dict(zip((k[0] for k in cur.description), rec)) if rec else None


def _put(db, item, clock, void=False):
    last = _latest(db, item)
    if (last or {}).get("version", 0) != item["base"]:
        raise ValueError("当前档案已变化，请重新预览")
    if last and last["seen"] > clock:
        raise ValueError("本机时钟早于已有记录")
    db.execute(
        """INSERT INTO facts41(code,day,kind,value,slot,published,source,seen,version,void)
                 VALUES(:code,:day,:kind,:value,:slot,:published,:source,:seen,:version,:void)""",
        dict(item, seen=clock, version=item["base"] + 1, void=int(void)),
    )


def _sample(code):
    stock = next((v for v in demo._UNIVERSE if v.code == code), None)
    if not stock:
        return []
    common = "2024-12-31"
    types = [
        ("listed", "上市", ""),
        ("name", stock.name, ""),
        ("industry", SECTORS.get(code, "演示行业"), ""),
        ("trade", "交易", ""),
        ("st", "正常", ""),
        ("theme", "纳入", "演示观察组"),
    ]
    values = [(k, v, s, common, common) for k, v, s in types]
    values.extend([("report", "第三季度报告", "", "2025-09-30", "2025-10-29")])
    if code == "600036":
        values.extend(
            [
                ("theme", "移出", "演示观察组", "2025-12-10", "2025-12-09"),
                ("name", "演示旧称", "", "2024-07-01", "2024-06-30"),
            ]
        )
    return [
        dict(
            code=code,
            day=day,
            kind=key,
            value=value,
            slot=slot,
            published=stamp,
            seen=stamp + " 19:00:00",
            source="内置合成示例",
            version=0,
            void=0,
            id=None,
        )
        for key, value, slot, day, stamp in values
    ]


def _auto(db, code):
    """Reuse only actual disclosure dates preserved in financial archives."""
    for period, seen, version, raw in db.execute(
        "SELECT period,seen,version,data FROM history30 WHERE code=? AND kind='report' ORDER BY period,version",
        (code,),
    ):
        try:
            item = json.loads(raw)
            public = item.get("noticeAt") or item.get("notice")
            if not public:
                continue
            _time(public)
            yield dict(
                code=code,
                day=period,
                kind="report",
                value="财报 · " + period,
                slot="",
                published=public,
                seen=seen,
                source=str(item.get("source") or "财务历史档案")[:180],
                version=version,
                id=None,
                void=0,
            )
        except (ValueError, AttributeError, TypeError, OverflowError):
            continue


def records(db, mode, code, clock, *, execution=False):
    rows = _sample(code) if mode == "demo" else []
    if not execution:
        rows.extend(_auto(db, code))
    query = "SELECT * FROM facts41 WHERE code=? AND seen<=?"
    if execution:
        query += " AND kind IN ('listed','name','trade','st','industry')"
    cur = db.execute(query + " ORDER BY id", (code, clock))
    labels = [f[0] for f in cur.description]
    rows.extend(dict(zip(labels, item)) for item in cur)
    for r in rows:
        r["available"] = _time(r["published"])
        r["strictAt"] = max(r["seen"], r["available"])
    return rows


def active(rows, day, cutoff, method="known"):
    """Choose only versions that could have been observed at cutoff, then apply effective dates."""
    picked = {}
    for row in rows:
        time = row["available"] if method == "published" else row["strictAt"]
        if row["day"] <= day and time <= cutoff:
            picked[_key(row)] = row
    result = {}
    for r in picked.values():
        if r["void"]:
            continue
        kind = r["kind"]
        key = kind + ":" + r["slot"] if kind == "theme" else kind
        if key not in result or result[key]["day"] < r["day"]:
            result[key] = r
    return result


def restriction(visible, method):
    """Selling special securities without reliable daily price limits remains unsupported."""
    for k, allowed in (("listed", ("上市",)), ("trade", ("交易", "复牌")), ("st", ("正常",))):
        if k in visible and visible[k]["value"] not in allowed:
            return False, "证券沿革 · " + visible[k]["value"] + " · " + visible[k][
                "day"
            ] + " · " + visible[k]["source"]
    missing = [FIELDS[k] for k in REQUIRED if k not in visible]
    if missing and method == "strict":
        return None, "沿革缺少" + "、".join(missing)
    if missing:
        return True, "沿革缺少" + "、".join(missing) + "，只查已知限制"
    return True, "已上市、正常交易且无风险标记"


def point(rows, day, clock, method, *, opening=False):
    at = min(day + (" 09:25:00" if opening else " 23:59:59.999999"), clock)
    selected = active(rows, day, at, method)
    passed, why = restriction(selected, method)
    label = " · ".join(
        f"{FIELDS[k]} {r['value']}（{r['day']}，{r['source']}，披露 {r['published']}，首见 {r['seen']}）"
        for k, r in sorted(selected.items())
        if k in REQUIRED + ("industry", "name")
    )
    factor = dict(
        label="证券沿革",
        path=MODES[method],
        op="核对",
        value="上市 / 风险 / 交易",
        passed=passed,
        reason=why,
        asOf=label,
    )
    return selected, factor


def coverage(rows, code, day, at, method, *, detail=False):
    selected = active(rows, day, at, method)
    passed, why = restriction(selected, "strict")
    entry = {k: v["value"] for k, v in selected.items() if not k.startswith("theme:")}
    themes = [r["slot"] for k, r in selected.items() if k.startswith("theme:") and r["value"] == "纳入"]
    member = any(k.startswith("theme:") for k in selected)
    fields = len(entry) + int(member)
    later = sum(r["strictAt"] > at for r in selected.values())
    complete = all(k in entry for k in REQUIRED)
    basis = "事后重建" if later else "缺少关键状态" if not complete else "三项可核对"
    result = dict(
        code=code,
        **entry,
        themes=sorted(themes),
        hasTheme=member,
        reportDay=selected.get("report", {}).get("published", ""),
        fields=fields,
        complete=complete,
        later=later,
        passed=passed,
        why=why,
        basis=basis,
    )
    if detail:
        result["details"] = []
        for r in sorted(rows, key=lambda r: (r["day"], r["seen"], r["version"]), reverse=True):
            k = r["kind"] + ":" + r["slot"] if r["kind"] == "theme" else r["kind"]
            tag = (
                "已采用"
                if selected.get(k) is r
                else "已撤销"
                if r["void"]
                else "未生效"
                if r["day"] > day
                else "披露未可用"
                if r["available"] > at
                else "当时未入库"
                if r["seen"] > at and method != "published"
                else "历史版本"
            )
            result["details"].append(dict(r, status=tag))
    return result


def page(c, x):
    return c.db.read(_page, c.mode, x)


def _page(db, mode, x):
    clock = history30._clock(mode)[0]
    day = fmt._day(x.get("day") or clock[:10])
    if day > clock[:10]:
        raise ValueError("查询日期晚于当前库时间")
    at = min(day + " 23:59:59.999999", clock)
    method = x.get("method", "known")
    if method not in ("known", "published"):
        raise ValueError("请选择档案时间口径")
    scope = x.get("scope", "watch")
    if scope not in ("watch", "positions", "local", "archive"):
        raise ValueError("请选择核查范围")
    code = fmt.code_of(x.get("code")) if x.get("code") else ""
    if code:
        codes = [code]
    elif scope == "archive":
        codes = sorted(
            {
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT code FROM facts41 UNION SELECT code FROM history30 WHERE kind='report'"
                )
            }
            | ({s.code for s in demo._UNIVERSE} if mode == "demo" else set())
        )
    else:
        values = pool32.unfiltered_members(db, scope)
        if mode == "demo" and scope == "local":
            values.update(s.code for s in demo._UNIVERSE)
        codes = sorted(values)
    if len(codes) > 8000:
        raise ValueError("范围超过 8000 只，请指定代码或使用自选")
    result = [
        coverage(records(db, mode, k, clock), k, day, at, method, detail=bool(code)) for k in codes
    ]
    return dict(
        rows=result,
        count=len(result),
        complete=sum(r["complete"] for r in result),
        later=sum(r["later"] > 0 for r in result),
        fields=sum(r["fields"] for r in result),
        kinds=FIELDS,
        choices=CHOICES,
        header=HEADER,
        today=clock[:10],
        demo=mode == "demo",
        scope=scope,
        code=code,
        day=day,
        method=method,
    )


def parse(path):
    p = Path(path)
    if p.suffix.lower() != ".csv" or not p.is_file() or p.stat().st_size > 5 * 1024 * 1024:
        raise ValueError("请选择 5 MiB 内的 CSV 文件")
    with p.open("rb") as f:
        data = f.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise ValueError("文件过大")
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            content = data.decode("gb18030")
        except UnicodeDecodeError:
            raise ValueError("文件应使用 UTF-8 或 GB18030 编码") from None
    reader = csv.reader(io.StringIO(content), strict=True)
    try:
        if next(reader, None) != HEADER:
            raise ValueError("请按页面说明核对 CSV 表头和列顺序")
        rows = []
        for row in reader:
            if not any(row):
                continue
            if len(rows) >= LIMIT:
                raise ValueError(f"每批最多 {LIMIT} 条变更")
            if len(row) != len(HEADER):
                raise ValueError(f"第 {reader.line_num} 行列数有误")
            rows.append((reader.line_num, dict(zip(KEYS, (s.strip() for s in row)))))
        return rows
    except csv.Error as exc:
        raise ValueError(f"第 {reader.line_num} 行格式有误") from exc


class Desk:
    def __init__(self, b):
        self.b = b
        self.pending = None

    def stage_csv(self, path):
        return self.stage(parse(path))

    def stage(self, rows):
        self.pending = None
        c = self.b.core
        return c.db.read(self._stage, rows, history30._clock(c.mode)[0])

    def _stage(self, db, rows, clock):
        pending = []
        used = set()
        skipped = 0
        for i, raw in rows:
            try:
                row = normalize(raw, clock)
                if _key(row) in used:
                    raise ValueError("同批多条同日同类型记录，请分批修订")
                used.add(_key(row))
                last = _latest(db, row)
                if last and not last["void"] and all(last[k] == row[k] for k in KEYS):
                    skipped += 1
                    continue
                row["base"] = last["version"] if last else 0
                pending.append(row)
            except ValueError as exc:
                raise ValueError(f"第 {i} 行 · {exc}") from None
        if not pending:
            raise ValueError("没有可写入的新记录，请检查重复项或先补充资料")
        self.pending = (secrets.token_hex(16), pending)
        return dict(token=self.pending[0], rows=pending, skipped=skipped)

    def request(self, op, x):
        c = self.b.core
        store = c.db
        if op == "facts41":
            return page(c, x)
        if op == "stageFacts41":
            return self.stage([(1, x)])
        if op == "legacyFacts41":
            code = fmt.code_of(x.get("code"))
            rows = store.read(archive25.states, code)[0]
            # Old state files do not prove when the information became known.
            day = history30._clock(c.mode)[0][:10]
            return self.stage(
                [
                    (
                        i,
                        dict(
                            code=code,
                            day=r["day"],
                            kind="trade" if r["kind"] in ("停牌", "复牌") else "listed",
                            published=day,
                            value=r["kind"],
                            source="旧记录转入 · 核对日代披露 · " + r["source"],
                        ),
                    )
                    for i, r in enumerate(rows, 1)
                ]
            )
        if x.get("confirm") is not True:
            raise ValueError("请核对后确认变更")
        clock = history30._clock(c.mode)[0]
        if op == "writeFacts41":
            if not self.pending or self.pending[0] != x.get("token"):
                raise ValueError("预览已失效，请重新核对")
            with store.writing() as db:
                for row in self.pending[1]:
                    _put(db, row, clock)
            n = len(self.pending[1])
            self.pending = None
            return dict(message=f"已写入 {n} 条证券沿革")
        if op == "voidFacts41":
            key = x.get("id")
            if type(key) is not int or not 0 < key < 2**53:
                raise ValueError("请选择有效版本")
            with store.writing() as db:
                row = db.execute("SELECT * FROM facts41 WHERE id=?", (key,)).fetchone()
                if not row or row["void"]:
                    raise ValueError("该版本无法撤销")
                item = dict(row)
                item.update(base=item["version"], published=clock)
                _put(db, item, clock, True)
            return dict(message="已追加撤销版本，保留原记录")
        raise ValueError("未知沿革操作")
