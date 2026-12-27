"""Traceable event calendar and opt-in rotation through watched CNINFO issuers."""

import json
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from radar.base import channels as channels34
from radar.base import database as sqlite3
from radar.base import import_files, timing
from radar.base.symbols import STOCK
from radar.market import cninfo as news29
from radar.portfolio import account as account37

JOB = "notices38"
JOBS = {JOB}
OPERATIONS = {
    JOB,
    "calendar38",
    "stop38",
    "enable38",
    "save38",
    "read38",
    "verify38",
    "void38",
    "import38",
    "history38",
}
POLICY = ".notices38.json"
RULES = (
    ("风险警示与退市", r"\*?ST(?:[^a-z]|$)|风险警示|终止上市|退市|撤销.*警示"),
    ("监管立案", r"立案|监管|处罚|问询函|警示函|调查通知|纪律处分"),
    ("停复牌", r"停牌|复牌|停复牌"),
    ("诉讼仲裁", r"诉讼|仲裁|起诉|判决|法院|执行裁定"),
    ("股东减持", r"减持|被动减持"),
    ("限售解禁", r"限售|解禁|上市流通"),
    ("股份质押", r"质押|解除冻结|司法冻结"),
    ("业绩预告与快报", r"业绩预告|业绩快报|扭亏|预亏|业绩预增|业绩预减"),
    ("财报预约", r"预约披露|预约.*报告|延期披露|年度报告|半年报|季度报告|年报|季报|中报"),
    ("股份回购", r"回购"),
    ("分红送转", r"股息|派息|分红|分派|权益分派|转增|利润分配|送股|除权"),
    ("重大合同", r"合同|中标|订单|签署.*协议"),
    ("资产重组", r"重组|重大资产|资产置换|吸收合并|收购"),
)
CATEGORIES = [k for k, _ in RULES] + ["其他事项"]
HIGH = set(CATEGORIES[:7])
HEADERS = dict(
    code="证券代码",
    title="公告标题",
    disclosed="披露日期",
    event="事件日期",
    source="来源",
    category="类别",
    ref="事件编号",
    url="原文链接",
    note="核对备注",
)


def setup(db):
    with db:
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        for statement in (
            "CREATE TABLE IF NOT EXISTS notices38(id INTEGER PRIMARY KEY,ref TEXT,version INTEGER,stamp TEXT,body TEXT,seen INTEGER DEFAULT 0,UNIQUE(ref,version))",
            "CREATE INDEX IF NOT EXISTS notice_latest38 ON notices38(ref,id)",
            "CREATE TABLE IF NOT EXISTS check38(code TEXT PRIMARY KEY,stamp TEXT,due TEXT,failures INTEGER,state TEXT)",
            "CREATE TABLE IF NOT EXISTS reminded38(id INTEGER,stamp TEXT,kind TEXT,PRIMARY KEY(id,stamp,kind))",
        ):
            db.execute(statement)


def categories(title):
    return [kind for kind, pattern in RULES if re.search(pattern, title, re.I)] or [CATEGORIES[-1]]


def _day(raw, label, optional=False):
    if optional and not raw:
        return ""
    try:
        d = date.fromisoformat(str(raw))
        if not 1990 <= d.year <= 2100:
            raise ValueError
        return str(d)
    except (ValueError, TypeError):
        raise ValueError(label + "无效，请使用 YYYY-MM-DD") from None


def plain(s, n=250, required=False):
    if (
        not isinstance(s, str)
        or len(s) > n
        or (required and not s.strip())
        or any(not c.isprintable() and c not in "\n\t　" for c in s)
    ):
        raise ValueError("公告标题或来源为空、含特殊字符，或内容过长")
    return s.strip()


def validate_url(value):
    if not value:
        return ""
    try:
        info = urlsplit(value)
        if (
            not isinstance(value, str)
            or len(value) > 600
            or info.scheme != "https"
            or info.netloc
            not in (
                "www.cninfo.com.cn",
                "static.cninfo.com.cn",
                "www.sse.com.cn",
                "www.szse.cn",
                "disc.static.szse.cn",
            )
            or "\\" in value
            or info.fragment
            or not re.fullmatch(r"[A-Za-z0-9.:_/%?=+&~-]+", value)
        ):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValueError("只接受巨潮资讯或沪深交易所的 HTTPS 原文地址") from None
    return value


def normalize(x):
    code = plain(x.get("code", ""), 6, True)
    if not STOCK.fullmatch(code):
        raise ValueError("请填写沪深 A 股六位代码")
    title = plain(x.get("title", ""), 300, True)
    source = plain(x.get("source", ""), 150, True)
    event = _day(x.get("event"), "事件日期", True)
    disclosed = _day(x.get("disclosed"), "披露日期", True)
    if not disclosed and not event:
        raise ValueError("至少填写一个有依据的日期")
    category = x.get("category", "")
    if category and category not in CATEGORIES:
        raise ValueError("事件类别无效")
    ref = (
        plain(x.get("ref", ""), 90)
        or import_files.digest([title, source, disclosed, event if not disclosed else ""])[:30]
    )
    return dict(
        code=code,
        title=title,
        source=source,
        event=event,
        disclosed=disclosed,
        at="",
        categories=[category] if category else categories(title),
        url=validate_url(x.get("url", "")),
        ref="local/" + code + "/" + ref,
        note=plain(x.get("note", ""), 600),
        auto=False,
        void=False,
    )


def external(code, org, rows):
    valid = news29._parse(rows, code, org)
    source = {r.get("announcementId"): r for r in rows}
    result = []
    for item in valid:
        number = item["source"].split()[-1]
        raw = source[number]
        if raw.get("secCode") != code or raw.get("orgId") != org:
            continue
        title = plain(re.sub(r"</?em>", "", item["title"], flags=re.I), 300, True)
        stamp = datetime.fromtimestamp(raw["announcementTime"] / 1000, timing.CST)
        day = item["date"]
        url = "https://www.cninfo.com.cn/new/disclosure/detail?" + urlencode(
            dict(stockCode=code, announcementId=number, orgId=org, announcementTime=day)
        )
        pdf = raw.get("adjunctUrl") or ""
        if re.fullmatch(r"finalpage/\d{4}-\d{2}-\d{2}/" + number + r"\.pdf", pdf, re.I):
            url = "https://static.cninfo.com.cn/" + pdf
        result.append(
            dict(
                code=code,
                title=title,
                source=item["source"],
                event="",
                disclosed=day,
                at=stamp.strftime("%H:%M:%S") if stamp.time() != datetime.min.time() else "",
                categories=categories(title),
                url=validate_url(url),
                ref="cninfo/" + code + "/" + number,
                note="",
                auto=True,
                void=False,
            )
        )
    return result


def fetch(code, token):
    try:
        org = news29._org(code)
        if token.is_set():
            return []
        doc = news29._load(
            "hisAnnouncement/query",
            dict(
                stock=f"{code},{org}",
                tabName="fulltext",
                pageNum=1,
                pageSize=10,
                column="sse" if code.startswith("6") else "szse",
                category="",
                searchkey="",
                seDate="",
                isHLtitle="true",
            ),
        )
        rows = doc["announcements"]
        if rows is None and doc.get("totalRecordNum") == 0:
            return []
        return external(code, org, rows)
    except (KeyError, TypeError, ValueError, OSError, OverflowError, AttributeError, RuntimeError):
        raise ValueError("巨潮资讯暂不可用或未匹配该证券") from None


def _row(db, key):
    if type(key) is not int or not 0 < key < 2**63:
        raise ValueError("请选择事件")
    saved = db.execute("SELECT ref,version,body FROM notices38 WHERE id=?", (key,)).fetchone()
    if not saved:
        raise ValueError("未找到该事件")
    return saved[0], saved[1], json.loads(saved[2])


def store(db, row, t, *, expected=None):
    prior = db.execute(
        "SELECT version,body FROM notices38 WHERE ref=? ORDER BY version DESC LIMIT 1", (row["ref"],)
    ).fetchone()
    version = 0
    if prior:
        version = prior[0]
        old = json.loads(prior[1])
        if (
            row["auto"]
            and expected is None
            and all(old[k] == row[k] for k in ("title", "disclosed", "at", "source", "url"))
        ):
            return False
        if old == row:
            return False
    if expected is not None and expected != version:
        raise ValueError("事件已有新版本，请刷新后再操作")
    db.execute(
        "INSERT INTO notices38(ref,version,stamp,body) VALUES(?,?,?,?)",
        (row["ref"], version + 1, str(t)[:19], account37.dump(row)),
    )
    return True


def material(path):
    p = Path(path)
    if not p.is_file() or p.is_symlink() or p.suffix.lower() != ".csv" or p.stat().st_size > 2 * 1024**2:
        raise ValueError("请使用小于 2 MiB 的 CSV")
    lines = list(import_files.csv_rows(p.read_bytes()))
    if not lines or len(lines) > 2001 or len(lines) < 2:
        raise ValueError("请选择 1 至 2000 条记录")
    mapping = {title: key for key, title in HEADERS.items()}
    cols = [mapping.get(str(k).strip()) for k in lines[0]]
    if not {"code", "title", "source"} <= set(cols):
        raise ValueError("缺少证券代码、公告标题或来源")
    result = []
    for idx, d in enumerate(lines[1:], 2):
        if not d:
            continue
        try:
            result.append(normalize({k: v.strip() for k, v in zip(cols, d) if k}))
        except ValueError as e:
            raise ValueError(f"第 {idx} 行 · {e}") from None
    if not result:
        raise ValueError("未发现有效行")
    return result


def demo_rows():
    cases = [
        ("600036", "大股东减持计划", "2025-12-19"),
        ("002463", "限售股份解禁提示", "2025-12-18"),
        ("600519", "关于收到监管函的公告", ""),
        ("002475", "年度报告预约披露", "2025-12-26"),
        ("600276", "股份回购进展", "2025-12-22"),
        ("600580", "重大合同中标", "2025-12-16"),
    ]
    return [
        normalize(
            dict(code=c, title="【虚构】" + t, disclosed="2025-12-16", event=d, source="离线合成样例")
        )
        for c, t, d in cases
    ]


def targets(db):
    held = {r[0] for r in db.execute("SELECT code FROM positions")} | account37.codes(db)
    watched = {r[0] for r in db.execute("SELECT code FROM watch WHERE group_name!='黑名单'")}
    return held, watched


def agenda(db, today, *, include_void=False):
    held, watched = targets(db)
    rows = []
    for key, version, stamp, body, seen in db.execute(
        "SELECT id,version,stamp,body,seen FROM notices38 WHERE id IN (SELECT MAX(id) FROM notices38 GROUP BY ref) ORDER BY id DESC"
    ):
        r = json.loads(body)
        if r["void"] and not include_void:
            continue
        due = (date.fromisoformat(r["event"]) - today).days if r["event"] else None
        high = bool(HIGH.intersection(r["categories"]))
        own = r["code"] in held
        near = due is not None and 0 <= due <= 7
        priority = 0 if own and high else 1 if high or (own and near) else 2 if near else 3
        rows.append(
            dict(
                r,
                id=key,
                version=version,
                stamp=stamp,
                seen=bool(seen),
                held=own,
                watched=r["code"] in watched,
                high=high,
                due=due,
                near=near,
                priority=priority,
            )
        )
    return sorted(
        rows,
        key=lambda r: (
            r["void"],
            not (r["high"] and r["held"] and not r["seen"] or r["near"]),
            r["priority"],
            r["seen"],
            r["due"] if r["near"] else 1000,
            -r["id"],
        ),
    )


def notify(db, t):
    notices = []
    with db:
        for r in agenda(db, t.date()):
            if not (
                (r["near"] and r["due"] in (0, 1, 3, 7))
                or (not r["seen"] and r["high"] and r["held"] and r["stamp"][:10] == str(t.date()))
            ):
                continue
            kind = ("今日" if not r["due"] else str(r["due"]) + " 日后") if r["near"] else "请核对"
            if db.execute(
                "INSERT OR IGNORE INTO reminded38 VALUES(?,?,?)", (r["id"], str(t.date()), kind)
            ).rowcount:
                notices.append(dict(message=f"{r['code']} · {kind} · {r['title']}"))
    return notices


def policy(c):
    p = channels34.read(c.home / POLICY) if c.mode == "live" else {}
    return dict(
        enabled=p.get("enabled") is True,
        hours=p.get("hours", 6) if p.get("hours") in (2, 6, 12, 24) else 6,
    )


def queue(db, t, manual=False):
    held, watched = targets(db)
    checks = {r[0]: r[1:] for r in db.execute("SELECT code,stamp,due,failures FROM check38")}
    candidates = []
    for code in held | watched:
        if not STOCK.fullmatch(code):
            continue
        stamp, due, failures = checks.get(code, ("", "", 0))
        if not manual and due > str(t):
            continue
        candidates.append(
            (code not in held if not manual else bool(stamp), stamp, code not in held, code)
        )
    return [k for _, _, _, k in sorted(candidates)][:6]


def accept(db, t, code, rows, hours):
    ok = rows is not None
    failure = db.execute("SELECT failures FROM check38 WHERE code=?", (code,)).fetchone()
    count = 0 if ok else 1 + (failure[0] if failure else 0)
    wait = hours * 60 if ok else min(360, 10 * 2 ** min(count - 1, 6))
    with db:
        changed = sum(store(db, r, t) for r in rows or [])
        db.execute(
            "INSERT OR REPLACE INTO check38 VALUES(?,?,?,?,?)",
            (
                code,
                str(t)[:19],
                str(t + timedelta(minutes=wait))[:19],
                count,
                f"已查 {len(rows)} 条 · 新增或修订 {changed} 条" if ok else "访问失败，保留已有记录",
            ),
        )
    return changed


def view(c):
    t = account37.clock(c)
    held, watched = c.db.read(targets)
    return dict(
        demo=c.mode == "demo",
        today=str(t.date()),
        categories=CATEGORIES,
        policy=policy(c),
        targets=len(held | watched),
        held=len(held),
        rows=c.db.read(agenda, t.date(), include_void=True),
        checks=[dict(r) for r in c.db.rows("SELECT * FROM check38 ORDER BY stamp DESC LIMIT 150")],
        columns=list(HEADERS.values()),
    )


def link(db, key):
    ref, _, r = _row(db, key)
    url = validate_url(r.get("url"))
    if not url:
        raise ValueError("请先补充原文链接")
    return url


class Desk:
    def __init__(self, b):
        self.b = b
        self.next = 0
        self.alerted = 0
        self.refresh = 0
        self.changed = 0
        self.failed = 0
        self.preview = None

    def poll(self, t):
        if self.b.core.mode != "live":
            return
        try:
            if time.monotonic() >= self.alerted:
                self.alerted = time.monotonic() + 60
                self.b.notify(self.b.core.db.run(notify, t))
            if JOB in self.b.jobs or time.monotonic() < self.refresh:
                return
            self.refresh = time.monotonic() + 90
            if policy(self.b.core)["enabled"] and time.monotonic() >= self.next:
                self.start(t, False)
        except (ValueError, sqlite3.Error, OSError):
            self.b.services.record_error("事件日历暂不可更新，已保留已有记录")

    def start(self, t, manual):
        b = self.b
        if b.core.mode != "live":
            raise ValueError("示例库不能联网更新")
        if time.monotonic() < self.next or JOB in b.jobs:
            raise ValueError("请等待上一批公告检查完成")
        codes = b.core.db.read(queue, t, manual=manual)
        if not codes:
            if manual:
                raise ValueError("请先添加自选或持仓")
            return
        self.next = time.monotonic() + 30
        self.changed = self.failed = 0

        def work(token, post):
            for i, code in enumerate(codes):
                if token.is_set() or (i and token.wait(5)):
                    break
                try:
                    rows = fetch(code, token)
                except ValueError:
                    rows = None
                if token.is_set():
                    break
                post("issuer", (code, rows))

        b.hub.run(JOB, work)

    def receive(self, name, event, arg, token):
        b = self.b
        if name != JOB or token is not b.jobs.get(name):
            return
        if event == "issuer":
            if token.is_set():
                return
            code, rows = arg
            self.changed += b.core.db.run(accept, timing.now(), code, rows, policy(b.core)["hours"])
            self.failed += rows is None
            b.send(progress="公告检查 · " + code)
            return
        del b.jobs[name]
        self.alerted = 0
        state = (
            "公告检查已停止"
            if token.is_set()
            else "公告检查未完成"
            if event != "done"
            else f"公告新增或修订 {self.changed} 条，失败 {self.failed} 只"
        )
        b.send(jobs=list(b.jobs), notice38=state, progress="")

    def prepare(self, path):
        self.preview = None
        items = material(path)
        self.preview = (import_files.digest(items), items)
        return dict(token=self.preview[0], items=items)

    def request(self, op, x):
        b = self.b
        c = b.core
        t = account37.clock(c)
        if op == JOB:
            self.start(t, True)
        elif op == "stop38":
            if JOB in b.jobs:
                b.jobs[JOB].set()
        elif op == "enable38":
            if c.mode != "live":
                raise ValueError("示例库不启用联网更新")
            if str(x.get("hours")) not in ("2", "6", "12", "24"):
                raise ValueError("请选择更新间隔")
            enabled = x.get("enabled") is True
            channels34.write(c.home / POLICY, dict(enabled=enabled, hours=int(x["hours"])))
            self.refresh = 0
            if not enabled and JOB in b.jobs:
                b.jobs[JOB].set()
        elif op == "read38":
            with c.db.writing() as db:
                db.execute(
                    "UPDATE notices38 SET seen=? WHERE id=?", (int(x.get("seen") is True), x.get("id"))
                )
        elif op == "save38":
            r = normalize(x)
            with c.db.writing() as db:
                store(db, r, t)
        elif op == "import38":
            if x.get("sample") is True and c.mode == "demo":
                items = demo_rows()
            elif self.preview and x.get("token") == self.preview[0] and x.get("confirm") is True:
                items = self.preview[1]
            else:
                raise ValueError("请先预览并确认导入")
            with c.db.writing() as db:
                for r in items:
                    store(db, r, t)
            self.preview = None
        elif op in ("verify38", "void38"):
            ref, version, r = c.db.read(_row, x.get("id"))
            if op == "verify38":
                r.update(
                    event=_day(x.get("event"), "事件日期", True), note=plain(x.get("note", ""), 600)
                )
                if not r["event"] and not r["disclosed"]:
                    raise ValueError("请保留至少一个有依据的日期")
                if not r["note"]:
                    raise ValueError("请写明核对日期的依据")
            else:
                if x.get("confirm") is not True:
                    raise ValueError("请确认撤回")
                r["void"] = True
            with c.db.writing() as db:
                store(db, r, t, expected=version)
        elif op == "history38":
            with c.db.reading() as db:
                ref, _, r = _row(db, x.get("id"))
                return dict(
                    versions=[
                        dict(json.loads(body), version=n, stamp=stamp)
                        for n, stamp, body in db.execute(
                            "SELECT version,stamp,body FROM notices38 WHERE ref=? ORDER BY version DESC",
                            (ref,),
                        )
                    ]
                )
        return dict(**view(c), busy=JOB in b.jobs)
