"""Frozen daily and stock research reports for one local quote database."""

import hashlib
import html
import json
import os
import re
import tempfile
from datetime import date
from pathlib import Path

from radar.base import sessions as trading
from radar.base import timing
from radar.base.symbols import STOCK


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS reviews20 (
        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, day TEXT NOT NULL, created TEXT NOT NULL,
        title TEXT NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL UNIQUE)""")


def _dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


def _id(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("请选择有效的复盘记录")
    return value


def archive(db, before=None):
    cursor = 2**63 - 1 if before is None else _id(before)
    rows = [
        dict(row)
        for row in db.execute(
            """SELECT id,kind,day,created,title FROM reviews20
        WHERE id<? ORDER BY id DESC LIMIT 31""",
            (cursor,),
        )
    ]
    return dict(items=rows[:30], more=len(rows) > 30)


def read(db, key):
    row = db.execute("SELECT payload,digest FROM reviews20 WHERE id=?", (_id(key),)).fetchone()
    if not row:
        raise ValueError("复盘记录已不存在，请刷新列表")
    raw, digest = row
    if hashlib.sha256(raw.encode()).hexdigest() != digest:
        raise ValueError("复盘内容与保存时不符，请检查备份")
    return json.loads(raw)


def remove(db, key):
    with db:
        if not db.execute("DELETE FROM reviews20 WHERE id=?", (_id(key),)).rowcount:
            raise ValueError("该复盘记录已删除")


def annotated(report, note):
    if not isinstance(note, str) or len(note) > 2000 or "\0" in note:
        raise ValueError("复盘笔记最多 2000 字")
    return dict(report, note=note.strip())


def save(db, report):
    if not report.get("day"):
        raise ValueError("尚无有效行情，暂不能保存复盘")
    raw = _dump(report)
    digest = hashlib.sha256(raw.encode()).hexdigest()
    with db:
        db.execute(
            """INSERT INTO reviews20(kind,day,created,title,payload,digest)
            VALUES(?,?,?,?,?,?) ON CONFLICT(digest) DO NOTHING""",
            (report["kind"], report["day"], str(timing.now())[:19], report["title"], raw, digest),
        )
        return db.execute("SELECT id FROM reviews20 WHERE digest=?", (digest,)).fetchone()[0]


def resolve(core, query):
    """Extract explicit tickers or unambiguous local stock names, at most two."""
    if not isinstance(query, str) or len(query) > 160 or not query.strip():
        raise ValueError("请输入股票名称、代码或复盘问题")
    query = query.strip()
    matches = []
    for m in re.finditer(r"(?<![0-9])[0-9]{6}(?![0-9])", query):
        c = m.group()
        if not STOCK.fullmatch(c) or c not in core.q:
            raise ValueError(f"请先在顶部搜索并加载 {c} 的沪深 A 股行情")
        matches.append((m.start(), c))
    for c, q in core.q.items():
        if not STOCK.fullmatch(c):
            continue
        name = q.get("name", "").strip()
        if len(name) > 1 and name in query:
            matches.append((query.index(name), c))
    if not matches:
        names = [
            (c, q.get("name", ""))
            for c, q in core.q.items()
            if STOCK.fullmatch(c) and query.casefold() == (q.get("initials") or "").casefold()
        ]
        if len(names) > 1:
            raise ValueError("首字母匹配多只股票，请改用完整代码")
        if names:
            matches.append((0, names[0][0]))
    codes = list(dict.fromkeys(c for _, c in sorted(matches)))
    if len(codes) > 2:
        raise ValueError("一次最多比较两只股票")
    if codes:
        return codes, "stocks"
    for topic, words in (
        ("risk", ("持仓", "风险", "风控", "仓位", "止损", "回撤", "计划")),
        ("trades", ("成交记录", "交易日志", "盈亏", "交易总结", "错在哪")),
        ("sectors", ("板块", "行业", "热点", "轮动")),
        ("short", ("短线", "突破", "异动")),
        ("swing", ("波段", "趋势股")),
        ("market", ("大盘", "市场", "行情", "复盘", "指数", "涨跌", "情绪", "收盘")),
    ):
        if any(s in query for s in words):
            return [], topic
    raise ValueError(
        "未识别股票或主题。可输入 600519、两只股票的名称，或询问板块、短线、波段和持仓风险。"
    )


def daily(core, brief, ledger, account):
    data = account["risk"]
    active = [p for p in account["plans"] if p["status"] != "已结束"]
    plans = [
        {
            k: p.get(k)
            for k in ("code", "name", "strategy", "status", "zoneLow", "zoneHigh", "stop", "target")
        }
        for p in active[:40]
    ]
    day = brief["day"]
    following = trading.next_session(date.fromisoformat(day)) if day else None
    return dict(
        kind="daily",
        title="每日复盘",
        day=day,
        mode=core.mode,
        market=brief,
        generated=str(timing.now())[:19],
        phase=brief["phase"],
        next=str(following) if following else "",
        verified=bool(following and trading.verified(following)),
        plans=plans,
        active=len(active),
        ledger=ledger,
        risk={k: data[k] for k in ("day", "totalPct", "warnings", "notes")},
        positions=len(data["positions"]),
    )


def stocks(core, results):
    date_set = {s["day"] for s in results if s.get("day")}
    comparable = len(date_set) == 1 and all(s.get("available") and not s.get("blocked") for s in results)
    return dict(
        kind="stocks",
        mode=core.mode,
        generated=str(timing.now())[:19],
        title=" 与 ".join(s["name"] + " " + s["code"] for s in results),
        day=max(date_set, default=""),
        stocks=results,
        comparable=comparable,
    )


def number(value, suffix=""):
    return f"{value:,.2f}{suffix}" if isinstance(value, (int, float)) else "暂无"


def evidence(report):
    """Only a small, explicit allowlist. Never serialize private ledger, risk, note or plans."""
    lines = ["模拟数据，仅供练习" if report["mode"] == "demo" else "本地联网行情快照", report["day"]]
    if report["kind"] == "daily":
        m = report["market"]
        lines.extend(
            [
                m["summary"],
                f"时段 {m['phase']}，最后有效报价 {m['last']}，有效样本 {m['count']} / {m['total']} 只。",
            ]
        )
        for i in m["indices"]:
            lines.append(f"{i['name']} {number(i['price'])}，涨跌 {number(i['change'], '%')}")
        for title, key in (("相对较强板块", "strong"), ("相对较弱板块", "weak")):
            lines.append(
                title
                + "　"
                + (
                    "，".join(
                        f"{r['name']} {number(r['change'], '%')}（{r['count']} 只）" for r in m[key][:5]
                    )
                    or "数据不足"
                )
            )
        for style, key in (("短线", "short"), ("波段", "swing")):
            lines.append(f"{style}候选　共 {len(m[key])} 只")
            for s in m[key]:
                lines.append(
                    f"{s['name']} {s['code']} · {s['strategy']} · {s['score']} 分 · {s['trigger']}"
                )
        lines.extend([m["pickNote"], *m["notes"]])
    else:
        for s in report["stocks"]:
            lines.extend(
                [
                    f"{s['name']} {s['code']}　{s['quality']}　{s['time']}　{s['source']}",
                    s["summary"],
                    s["trend"],
                ]
            )
            if s["available"]:
                m = s["metrics"]
                lines.extend(
                    [
                        f"支撑参考 {number(m['support'])} 元，上方参考 {number(m['resistance'])} 元，失效参考 {number(m['stop'])} 元。",
                        m.get("ratioSource"),
                    ]
                )
            lines.extend(s["strengths"] + s["risks"] + s["gaps"])
            for item in s["signals"]:
                if item["available"]:
                    lines.append(
                        f"{item['strategy']} · {item['status']} · {item['score']} 分 · {item['trigger']}"
                    )
    return "\n".join(str(t) for t in lines if t)


def markdown(report):
    def escape(text):
        value = html.escape(str(text), quote=False)
        return re.sub(r"([\\*_`\[\]#|!>~])", r"\\\1", value)

    title = escape(report["title"])
    lines = [f"# 观潮 · {title}", "", f"生成时间 {report['generated']}（北京时间）", ""]
    lines.extend("- " + escape(v) for v in evidence(report).splitlines())
    if report["kind"] == "daily":
        r, g = report["risk"], report["ledger"]
        lines += [
            "",
            "## 手动账户与计划",
            "",
            f"- {r['day']} · {report['positions']} 只持仓，总仓位 {number(r['totalPct'], '%')}",
        ]
        lines.extend("- " + escape(note) for note in r["warnings"] + r["notes"])
        for p in report["plans"]:
            lines.append(
                "- "
                + escape(
                    f"{p['code']} {p['name']} · {p['strategy']} · {p['status']} · 关注 {number(p['zoneLow'])} 至 {number(p['zoneHigh'])} 元 · 失效 {number(p['stop'])} 元 · 目标 {number(p['target'])} 元"
                )
            )
        if report["active"] > len(report["plans"]):
            lines.append("- 仅列出前 40 份未结束计划")
        if g["count"]:
            lines += [
                "",
                "## 手工交易日志累计",
                "",
                f"- 已平仓 {g['count']} 笔，已实现盈亏 {number(g['pnl'])} 元，胜率 {number(g['winRate'], '%')}",
            ]
    else:
        for s in report["stocks"]:
            lines += ["", "## " + escape(s["name"]) + " · 技术参考", ""]
            for name, key in (
                ("5 日均线", "ma5"),
                ("20 日均线", "ma20"),
                ("60 日均线", "ma60"),
                ("支撑", "support"),
                ("上方参考", "resistance"),
                ("失效参考", "stop"),
            ):
                lines.append(f"- {name}　{number(s['metrics'].get(key))} 元")
    if report.get("note"):
        lines += ["", "## 我的笔记", "", *("> " + escape(row) for row in report["note"].splitlines())]
    lines += ["", "仅供研究。报价时点、样本范围和数据缺口会影响判断，评分不代表上涨概率。", ""]
    return "\n".join(lines)


def export(report, path):
    dest = Path(path)
    if dest.suffix.lower() != ".md":
        raise ValueError("请选择 Markdown 文件（.md）")
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False, mode="w", encoding="utf-8") as f:
        tmp = Path(f.name)
        try:
            f.write(markdown(report))
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
