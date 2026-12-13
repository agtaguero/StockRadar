"""Latest disclosed fundamentals. Offline views never trigger a provider request."""

import json
from collections import defaultdict
from functools import lru_cache
from random import Random
from statistics import median

from . import demo, history30, sectors, timing
from . import statements28 as source

JOB = "financeFetch28"
JOBS = {JOB}
OPERATIONS = {"finance28", "financeImport28", "financeRefresh28", "financeStop28"}


def setup(db):
    db = getattr(db, "connection", db)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS finance28(
            code TEXT, kind TEXT, period TEXT, notice TEXT, observed TEXT, data TEXT NOT NULL,
            PRIMARY KEY(code, kind, period))""")
        db.execute("CREATE INDEX IF NOT EXISTS finance28_by_day ON finance28(kind,period)")


def _save(db, rows):
    count = 0
    with history30.write(db) as seen:
        for r in rows:
            saved = db.execute(
                """INSERT INTO finance28 VALUES(?,?,?,?,?,?)
                ON CONFLICT(code,kind,period) DO UPDATE SET notice=excluded.notice,
                    observed=excluded.observed,data=excluded.data
                WHERE COALESCE(json_extract(excluded.data,'$.noticeAt'),excluded.notice,'')
                    >= COALESCE(CASE WHEN json_valid(finance28.data)
                        THEN json_extract(finance28.data,'$.noticeAt') END,finance28.notice,'')
                    AND excluded.observed>=finance28.observed""",
                (
                    r["code"],
                    r["kind"],
                    r["period"],
                    r["notice"],
                    r["observed"],
                    json.dumps(r, ensure_ascii=False, allow_nan=False),
                ),
            )
            if saved.rowcount:
                history30.append(db, r, seen, r["source"].startswith("CSV · "))
                count += 1
    return count


@lru_cache(maxsize=1)
def _samples():
    rows = []
    for q in demo.quotes():
        code = q["code"]
        if not source.STOCK.fullmatch(code):
            continue
        rng = Random("finance28-" + code)
        base = dict(code=code, name=q["name"], source="本地合成", observed=demo.AS_OF)
        rows.append(
            dict(
                base,
                kind="value",
                period=demo.AS_OF[:10],
                notice=None,
                industry=q["sector"],
                pe=round(rng.uniform(8, 43), 2),
                pb=round(rng.uniform(0.7, 6), 2),
            )
        )
        baseline = rng.uniform(10, 70)
        count = rng.randrange(80000, 360000)
        ratio = rng.uniform(15, 65)
        for year in (2024, 2025):
            for i, end in enumerate(source.PERIOD_ENDS):
                if year == 2025 and i == 3:
                    break
                notice = f"{year + 1}-03-26" if i == 3 else f"{year}-" + ("04-23", "08-24", "10-25")[i]
                data = dict(base, period=f"{year}-{end}", notice=notice)
                margin = round(baseline + rng.uniform(-3, 3), 2)
                if code == "600519":
                    margin = (85.6, 86.78, 87.4, 86.1, 85.5, 84.6, 84.1)[(year - 2024) * 4 + i]
                rows.append(
                    dict(
                        data,
                        kind="report",
                        roe=round(rng.uniform(1.4, 6.5) * (i + 1), 2),
                        revenueGrowth=round(rng.uniform(-8, 35), 2),
                        profitGrowth=round(rng.uniform(-25, 43), 2),
                        cashflow=int(rng.uniform(-1, 58) * (i + 1) * 1e8),
                        debt=round(rng.uniform(15, 79), 2),
                        margin=margin,
                    )
                )
                count = int(count * rng.uniform(0.93, 1.07))
                ratio += rng.uniform(-2, 2)
                rows.extend(
                    [
                        dict(data, kind="holders", holders=count),
                        dict(data, kind="institution", institution=round(ratio, 2)),
                    ]
                )
        rows.append(
            dict(
                base,
                kind="forecast",
                period="2025-12-31",
                notice="2025-12-10",
                forecast="预计全年归母净利润同比增长 8% 至 15%。此为合成示例。",
            )
        )
    return rows


def _load(core, codes):
    codes = set(codes)
    if core.mode == "demo":
        return [r for r in _samples() if r["code"] in codes]
    db = core.db.connection
    rows = []
    now = timing.now().isoformat(" ", timespec="seconds")
    keys = sorted(codes)
    for i in range(0, len(keys), 400):
        chunk = keys[i : i + 400]
        args = ",".join("?" for _ in chunk)
        rows.extend(
            json.loads(d)
            for (d,) in db.execute(
                f"SELECT data FROM finance28 WHERE code IN ({args}) AND observed<=? AND (notice IS NULL OR notice<=?)",
                (*chunk, now, now[:10]),
            )
        )
    return rows


def _group(rows):
    result = {k: [] for k in source.KINDS}
    for r in rows:
        result[r["kind"]].append(r)
    for rs in result.values():
        rs.sort(key=lambda r: r["period"], reverse=True)
        del rs[12:]
    return result


def _delta(rows, key, percentage=False, yearly=False):
    if len(rows) < 2 or rows[0].get(key) is None:
        return None
    first = rows[0]
    previous = rows[1]
    if yearly:
        day = str(int(first["period"][:4]) - 1) + first["period"][4:]
        previous = next((r for r in rows if r["period"] == day), {})
    x, y = first[key], previous.get(key)
    if y is None:
        return None
    return round((x - y) / y * 100 if percentage else x - y, 8)


def _metrics(groups, industry):
    values = {
        key: (groups[kind] or [{}])[0].get(key)
        for kind, fields in source.FIELDS.items()
        if kind != "forecast"
        for key in fields
    }
    values.update(
        industry=values["industry"] or industry,
        marginChange=_delta(groups["report"], "margin", yearly=True),
        holderChange=_delta(groups["holders"], "holders", percentage=True),
        institutionChange=_delta(groups["institution"], "institution"),
    )
    return values


def _industry(core, code):
    q = core.q.get(code, {})
    return sectors.classify(code, q.get("name"), q.get("sector"))[0]


def metrics(core, codes):
    """Batch, read-only, percent numbers. Unknown measures remain None."""
    rows = defaultdict(list)
    codes = {s for s in codes if isinstance(s, str) and source.STOCK.fullmatch(s)}
    for r in _load(core, codes):
        rows[r["code"]].append(r)
    return {s: _metrics(_group(rows[s]), _industry(core, s)) for s in codes}


def _peers(core, value):
    peers = []
    if value and value.get("industry"):
        if core.mode == "demo":
            rows = [r for r in _samples() if r["kind"] == "value"]
        else:
            rows = (
                json.loads(d)
                for (d,) in core.db.connection.execute(
                    "SELECT data FROM finance28 WHERE kind='value' AND period=? AND observed<=?",
                    (value["period"], timing.now().isoformat(" ", timespec="seconds")),
                )
            )
        peers = [
            r
            for r in rows
            if r["code"] != value["code"]
            and r["industry"] == value["industry"]
            and r["period"] == value["period"]
            and r["source"] == value["source"]
        ]
    output = dict(count=len(peers), examples=sorted(peers, key=lambda p: p["code"])[:8])
    for key in ("pe", "pb"):
        vals = [p[key] for p in peers if p.get(key) is not None and p[key] > 0]
        output[key] = dict(n=len(vals), median=median(vals) if vals else None)
    return output


def _alerts(m):
    checks = (
        ("roe", lambda x: x < 0, "加权 ROE 为负"),
        ("revenueGrowth", lambda x: x <= -10, "营业总收入同比下降至少 10%"),
        ("profitGrowth", lambda x: x <= -20, "归母净利润同比下降至少 20%"),
        ("debt", lambda x: x >= 70, "资产负债率达到 70% 或以上"),
        ("cashflow", lambda x: x < 0, "经营现金流净额为负"),
        ("marginChange", lambda x: x <= -3, "毛利率同比下降至少 3 个百分点"),
    )
    alerts = [label for key, test, label in checks if m[key] is not None and test(m[key])]
    return alerts, sum(m[key] is not None for key, _, _ in checks)


def _view(core, code):
    groups = _group(_load(core, [code]))
    latest = {k: (v or [{}])[0] for k, v in groups.items()}
    m = _metrics(groups, _industry(core, code))
    peers = _peers(core, latest["value"])
    alerts, checked = _alerts(m)
    row = max(latest.values(), key=lambda r: r.get("observed", ""))
    return dict(
        code=code,
        name=core.q.get(code, {}).get("name") or row.get("name", ""),
        demo=core.mode == "demo",
        metrics=m,
        groups=groups,
        peers=peers,
        alerts=alerts,
        checked=checked,
        latest=latest,
        historical=bool(
            latest["forecast"]
            and latest["report"]
            and latest["forecast"]["period"] <= latest["report"]["period"]
        ),
    )


def _formatted(value, unit):
    if value is None:
        return None
    if unit == "户":
        return f"{value}户"
    if unit == "亿元":
        value /= 1e8
    return f"{value:.2f}{unit}"


def evidence(core, code):
    if not isinstance(code, str) or not source.STOCK.fullmatch(code):
        return {}
    d = _view(core, code)
    latest, m, peers = d["latest"], d["metrics"], d["peers"]
    forecast = latest["forecast"].get("forecast")
    result = {
        "估值来源": latest["value"].get("source"),
        "财报来源": latest["report"].get("source"),
        "股东来源": latest["holders"].get("source"),
        "机构来源": latest["institution"].get("source"),
        "预告来源": latest["forecast"].get("source"),
        "估值日": latest["value"].get("period"),
        "行业": m["industry"] or None,
        "同行PE中位数": _formatted(peers["pe"]["median"], "倍"),
        "同行PB中位数": _formatted(peers["pb"]["median"], "倍"),
        "报告期": latest["report"].get("period"),
        "公告日": latest["report"].get("notice"),
        "股东统计日": latest["holders"].get("period"),
        "股东公告日": latest["holders"].get("notice"),
        "机构报告期": latest["institution"].get("period"),
        "机构公告日": latest["institution"].get("notice"),
        "机构采集时间": latest["institution"].get("observed"),
        "业绩预告": ("历史预告 · " + forecast if d["historical"] else forecast),
        "预告报告期": latest["forecast"].get("period"),
        "预告公告日": latest["forecast"].get("notice"),
        "财务风险预警": ("、".join(d["alerts"]) or f"已核验 {d['checked']}/6 项，未触发")
        if d["checked"]
        else None,
        "来源": " / ".join(dict.fromkeys(r["source"] for r in latest.values() if r)) or None,
    }
    for label, key, unit in (
        ("PE(TTM)", "pe", "倍"),
        ("PB(MRQ)", "pb", "倍"),
        ("ROE", "roe", "%"),
        ("营收增长率", "revenueGrowth", "%"),
        ("净利润增长率", "profitGrowth", "%"),
        ("资产负债率", "debt", "%"),
        ("经营现金流", "cashflow", "亿元"),
        ("毛利率", "margin", "%"),
        ("毛利率同比变化", "marginChange", "个百分点"),
        ("股东人数", "holders", "户"),
        ("股东人数变化", "holderChange", "%"),
        ("机构持仓", "institution", "%"),
        ("机构持仓变化", "institutionChange", "个百分点"),
    ):
        result[label] = _formatted(m[key], unit)
    return result


def request(core, op, x):
    if op == "finance28":
        d = _view(core, source.code_of(x.get("code", "600519")))
        d.update(
            templates={
                k: dict(name=v, header=",".join(source.header(k))) for k, v in source.KINDS.items()
            }
        )
        return d
    if op == "financeImport28" and core.mode == "live":
        rows = source.parse_csv(x.get("kind"), x.get("csv"))
        count = _save(core.db.connection, rows)
        return dict(code=rows[0]["code"], message=f"已写入 {count}/{len(rows)} 条 · 跳过较旧公告")
    raise ValueError("请在联网库选择有效的财务操作")


class Desk:
    def __init__(self, b):
        self.b = b
        self.owner = None
        self.progress = ""

    def request(self, op, x):
        b = self.b
        if not isinstance(x, dict):
            raise ValueError("请检查参数")
        if op == "financeStop28":
            if JOB in b.jobs:
                b.jobs[JOB].set()
            return dict(jobs=list(b.jobs))
        if op == "finance28":
            return dict(
                request(b.core, op, x),
                busy=JOB in b.jobs,
                progress=self.progress if JOB in b.jobs else "",
            )
        if JOB in b.jobs:
            raise ValueError("请等待财务更新完成")
        if op != "financeRefresh28":
            return request(b.core, op, x)
        if b.core.mode != "live":
            raise ValueError("模拟库只使用合成样例")
        code = source.code_of(x.get("code"))
        self.owner = b.core.db
        self.progress = f"{code} · 正在连接东方财富"
        return b.hub.run(JOB, lambda token, post: source.fetch(code, token, post))

    def receive(self, name, event, data, token):
        b = self.b
        if name != JOB or b.jobs.get(name) is not token:
            return
        if event == "progress":
            if not token.is_set():
                self.progress = str(data)
                b.send(financeProgress28=self.progress)
            return
        del b.jobs[name]
        error = ""
        note = ""
        if token.is_set() or self.owner is not b.core.db:
            note = "已停止，本次未写入"
        elif event != "done":
            error = str(data)
        else:
            try:
                n = _save(b.core.db.connection, data["rows"])
                note = f"财务及同行缓存已写入 {n} 条" + "".join(" · " + s for s in data["partial"])
            except Exception as exc:
                error = f"财务缓存未保存 · {exc}"
        self.owner = None
        self.progress = ""
        if error:
            b.services.record_error(error)
        b.send(financeDone28=True, financeNote28=note, financeError28=error, jobs=list(b.jobs))
