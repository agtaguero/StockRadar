"""Separate ETF and BSE price browser. Network workers never touch the active store."""

import json
import re
from datetime import date, datetime
from functools import lru_cache
from random import Random

from radar.base import sessions as trading
from radar.base import timing
from radar.market import demo, quote_decoders
from radar.market import feed_policy as sources17
from radar.market import quotes as feeds

JOB = "assetQuote25"
JOBS = {JOB}
OPERATIONS = {
    "assets25",
    "assetAdd25",
    "assetRemove25",
    "assetRefresh25",
    "assetStop25",
    "assetCatalog25",
}
LIMIT = 120
SEEDS = {
    "510300": "沪深300ETF华泰柏瑞",
    "159915": "创业板ETF易方达",
    "510050": "上证50ETF华夏",
    "159919": "沪深300ETF嘉实",
    "510500": "中证500ETF南方",
    "588000": "科创50ETF华夏",
    "159901": "深证100ETF易方达",
    "512880": "证券ETF国泰",
    "518880": "黄金ETF华安",
    "159949": "创业板50ETF华安",
    "513100": "纳指ETF国泰",
    "159941": "纳指ETF广发",
    "511010": "国债ETF国泰",
    "560010": "中证1000ETF广发",
    "920185": "贝特瑞",
    "920001": "纬达光电",
    "920002": "万达轴承",
    "920982": "锦波生物",
    "920799": "艾融软件",
    "920047": "诺思兰德",
    "920368": "连城数控",
    "920808": "曙光数创",
    "920493": "并行科技",
    "920077": "吉林碳谷",
    "920489": "佳先股份",
    "920819": "颖泰生物",
    "920008": "成电光信",
    "920000": "安徽凤凰",
}
# Never infer a migration by changing the first three digits. Suffixes can collide.
ALIASES = {
    "835185": "920185",
    "873001": "920001",
    "832982": "920982",
    "830799": "920799",
    "430047": "920047",
    "835368": "920368",
    "872808": "920808",
    "839493": "920493",
    "836077": "920077",
    "430489": "920489",
    "833819": "920819",
    "832000": "920000",
    "834599": "920599",
    "838402": "920402",
    "836826": "920826",
    "834770": "920770",
    "870204": "920204",
    "871753": "920753",
    "836263": "920263",
    "831726": "920726",
}
OLD = {v: k for k, v in ALIASES.items()}
MARKETS = (
    ("sh", ("51", "520", "526", "530", "551", "56", "58")),
    ("sz", ("158", "159")),
    ("bj", ("920", "430", "83", "87", "88")),
)
NODES = {"etf": "etf_hq_fund", "bj": "hs_bjs"}


def symbol(value):
    match = isinstance(value, str) and re.fullmatch(
        r"(sh|sz|bj)?([0-9]{6})(?:\.(sh|sz|bj))?", value.lower().strip()
    )
    if match:
        prefix, digits, suffix = match.groups()
        for market, starts in MARKETS:
            if digits.startswith(starts) and prefix in (None, market) and suffix in (None, market):
                return market + ALIASES.get(digits, digits)
    raise ValueError("请输入沪深 ETF 或北交所股票的六位代码")


def setup(db):
    db = getattr(db, "connection", db)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS assets25(
            code TEXT PRIMARY KEY, name TEXT NOT NULL, listed TEXT, watched INTEGER NOT NULL DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS asset_ticks25(
            code TEXT, closing INTEGER, stamp TEXT NOT NULL, data TEXT NOT NULL,
            PRIMARY KEY(code,closing))""")
        db.execute("""CREATE TABLE IF NOT EXISTS asset_bars25(
            code TEXT, day TEXT, data TEXT NOT NULL, PRIMARY KEY(code,day))""")
        db.executemany("INSERT OR IGNORE INTO assets25(code,name) VALUES(?,?)", SEEDS.items())


@lru_cache(maxsize=32)
def _sample(code):
    """Stable local fixtures, confined to the demo database and its fixed clock."""
    rng = Random(int(code))
    fund = symbol(code)[:2] != "bj"
    n = 3 if fund else 2
    last = rng.uniform(1.5, 5) if fund else rng.uniform(8, 65)
    scale = 0.015 if fund else 0.038
    days = [date.fromisoformat(demo.AS_OF[:10])]
    while len(days) < LIMIT:
        days.append(trading.previous_session(days[-1]))
    rows = []
    for day in reversed(days):
        op = round(last * (1 + rng.uniform(-scale / 3, scale / 3)), n)
        last = round(op * (1 + rng.uniform(-scale, scale)), n)
        high = round(max(op, last) * (1 + scale * rng.random() / 2), n)
        low = round(min(op, last) * (1 - scale * rng.random() / 2), n)
        volume = rng.randint(10000, 98000) * (10000 if fund else 100)
        rows.append(
            dict(
                date=str(day), open=op, close=last, low=low, high=high, volume=volume, source="本地合成"
            )
        )
    r = rows[-1]
    q = dict(
        code=code,
        name=SEEDS[code],
        price=last,
        prev=rows[-2]["close"],
        time=demo.AS_OF,
        amount=round((op + last) / 2 * volume, 2),
        **{k: r[k] for k in ("open", "low", "high", "volume", "source")},
    )
    return q, rows


def _usable(q, clock):
    stamp = datetime.fromisoformat(q["time"])
    return (
        stamp <= clock
        and q["volume"] > 0
        and q["amount"] > 0
        and trading.is_session(stamp.date())
        and timing.quality(q, clock, "live")
        in (timing.PREVIOUS, timing.CLOSED, timing.LIVE, timing.NOON)
    )


def _catalog(tab, token, post):
    """Sina node ticktime has no date. Use only exchange, code and name."""
    found = {}
    for page in range(1, 61):
        if token.is_set() or (page > 1 and token.wait(0.5)):
            return {}
        post("progress", f"正在读取新浪名录 · 第 {page} 页 · 已识别 {len(found)} 只")
        url = (
            f"{feeds.SINA_LIST}Market_Center.getHQNodeData?page={page}&num=80"
            f"&sort=symbol&asc=1&node={NODES[tab]}&symbol=&_s_r_a=page"
        )
        try:
            rows = feeds.market_page(url, page)
        except feeds.FeedError as exc:
            raise feeds.FeedError(f"名录第 {page} 页读取失败，请稍后重试") from exc
        if not isinstance(rows, list) or len(rows) > 80:
            raise feeds.FeedError("新浪名录格式异常")
        size = len(found)
        for row in rows:
            try:
                code, name = row["code"], row["name"].strip()
                full = symbol(code)
                if (
                    full == row["symbol"]
                    and code == full[2:]
                    and 1 <= len(name) <= 32
                    and full.startswith("bj") == (tab == "bj")
                ):
                    found[code] = name
            except (ValueError, TypeError, KeyError, AttributeError):
                continue
        if not found or (rows and size == len(found)):
            raise feeds.FeedError("新浪名录为空或分页重复")
        if len(rows) < 80:
            return dict(catalog=found)
    raise feeds.FeedError("名录超过分页上限，已停止读取")


def _history(full, provider):
    def load():
        if provider == 0:
            url = f"{feeds.TENCENT}fqkline/get?param={full},day,,,{LIMIT},"
            raw = json.loads(feeds.get_text(url))["data"][full]["day"]
        else:
            url = f"{feeds.SINA_KLINE}?symbol={full}&scale=240&ma=no&datalen={LIMIT}"
            raw = json.loads(feeds.get_text(url))
        return feeds.daily_bars(raw, provider)[-LIMIT:]

    return sources17.observe(provider, "日线", load)


def _fetch(codes, focus, token, post):
    quotes, errors, rows = {}, [], []
    for provider in (0, 1):
        missing = [symbol(c) for c in codes if c not in quotes]
        if token.is_set() or not missing:
            break
        name = sources17.NAMES[provider]
        post("progress", f"{name} · 正在核对 {len(missing)} 只报价")
        try:
            batch = feeds.quote_page(missing, provider)
            clock = timing.now()
            for full in missing:
                q = batch.get(full)
                if q and q["code"] == full[2:] and _usable(q, clock):
                    quotes[q["code"]] = q
        except feeds.FeedError as exc:
            errors.append(f"{name} · {exc}")
    if not quotes:
        raise feeds.FeedError("未取得符合交易时点的报价，已保留缓存。" + " ".join(errors)[:220])
    if focus in quotes:
        q = quotes[focus]
        for provider in (0, 1):
            if token.is_set():
                return {}
            name = sources17.NAMES[provider]
            post("progress", f"{name} · 正在读取 {focus} 不复权日线")
            try:
                raw = _history(symbol(focus), provider)
                clock = timing.now()
                # Only previous sessions. A dated closing tick supplies the last bar.
                rows = [
                    dict(r, source=name)
                    for r in raw
                    if r["date"] < q["time"][:10] and r["date"] < str(clock.date()) and r["volume"] > 0
                ]
                if rows:
                    break
            except (feeds.FeedError, *quote_decoders.PARSE_ERRORS):
                continue
    return dict(quotes=quotes, focus=focus, bars=rows, count=len(codes))


def _save(db, result):
    clock = timing.now()
    with db:
        if "catalog" in result:
            entries = result["catalog"]
            stamp = clock.isoformat(" ", timespec="seconds")
            db.executemany(
                """INSERT INTO assets25(code,name,listed) VALUES(?,?,?)
                ON CONFLICT(code) DO UPDATE SET name=excluded.name, listed=excluded.listed""",
                ((c, n, stamp) for c, n in entries.items()),
            )
            return f"新浪名录已更新 {len(entries)} 只 · 报价需另行刷新"
        saved = 0
        for code, q in result["quotes"].items():
            if not _usable(q, clock):
                continue
            closing = int(timing.confirmed(q, clock, today=False))
            prior = db.execute(
                "SELECT stamp FROM asset_ticks25 WHERE code=? AND closing=?", (code, closing)
            ).fetchone()
            # Some quote servers return an earlier close for single-code requests.
            # Keep the newer tick, but still fill the previously missing history.
            if prior and prior[0] > q["time"]:
                closing = 0
            else:
                saved += 1
                db.execute("INSERT OR IGNORE INTO assets25(code,name) VALUES(?,?)", (code, q["name"]))
                db.execute(
                    "INSERT OR REPLACE INTO asset_ticks25 VALUES(?,?,?,?)",
                    (code, closing, q["time"], json.dumps(q, allow_nan=False)),
                )
            rows = list(result["bars"]) if code == result["focus"] else []
            if closing:
                rows.append(
                    dict(
                        date=q["time"][:10],
                        close=q["price"],
                        **{k: q[k] for k in ("open", "low", "high", "volume", "amount", "source")},
                    )
                )
            db.executemany(
                "INSERT OR REPLACE INTO asset_bars25 VALUES(?,?,?)",
                ((code, r["date"], json.dumps(r, allow_nan=False)) for r in rows[-LIMIT:]),
            )
            db.execute(
                """DELETE FROM asset_bars25 WHERE code=? AND day NOT IN
                (SELECT day FROM asset_bars25 WHERE code=? ORDER BY day DESC LIMIT ?)""",
                (code, code, LIMIT),
            )
    message = f"报价已更新 {saved} / {result['count']} 只"
    if saved < result["count"]:
        message += " · 缺失或过期的报价保留缓存"
    if not result["bars"]:
        message += " · 未取得所选证券的历史日线"
    return message


def _view(core, x):
    db, simulated = core.db.connection, core.mode == "demo"
    clock = datetime.fromisoformat(demo.AS_OF) if simulated else timing.now()
    tab, query = x.get("tab", "etf"), x.get("query", "")
    if tab not in ("etf", "bj", "watch") or not isinstance(query, str) or len(query) > 40:
        raise ValueError("请检查名录或搜索词")
    query = query.strip().lower()
    try:
        requested = symbol(query)[2:] if query else None
    except ValueError:
        requested = None
    active = symbol(x["code"])[2:] if x.get("code") else ""
    if requested:
        query = requested
        if tab != "watch":
            tab = "bj" if symbol(requested).startswith("bj") else "etf"
    items, counts, listed = [], dict(watch=0, bj=0, etf=0), ""
    cached = {}
    if not simulated:
        for code, raw in db.execute("SELECT code,data FROM asset_ticks25 ORDER BY stamp"):
            q = json.loads(raw)
            if _usable(q, clock) or timing.confirmed(q, clock, today=False):
                cached[code] = q
    for code, name, updated, watch in db.execute(
        "SELECT code,name,listed,watched FROM assets25 ORDER BY rowid"
    ):
        market = symbol(code)[:2]
        group = "bj" if market == "bj" else "etf"
        counts[group] += 1
        counts["watch"] += watch
        if tab != group and not (tab == "watch" and watch):
            continue
        listed = max(listed, updated or "")
        q = _sample(code)[0] if simulated else cached.get(code)
        old = OLD.get(code, "")
        if query and query not in f"{market}{code} {name} {old} {(q or {}).get('name', '')}".lower():
            continue
        if q:
            q = dict(
                q, quality=timing.quality(q, clock, core.mode), pct=100 * (q["price"] / q["prev"] - 1)
            )
        items.append(
            dict(
                code=code,
                market=market,
                name=q["name"] if q else name,
                old=old,
                watched=bool(watch),
                quote=q,
            )
        )
    if tab != "watch" and not simulated and requested and not items:
        items.append(
            dict(
                code=requested,
                market=symbol(requested)[:2],
                old=OLD.get(requested, ""),
                name="待核验代码",
                watched=False,
                quote=None,
                unlisted=True,
            )
        )
    page = x.get("page", 0)
    if type(page) is not int or page < 0:
        raise ValueError("页码错误")
    page = min(page, max(0, (len(items) - 1) // 30))
    rows = items[page * 30 : page * 30 + 30]
    focus = next((r["code"] for r in rows if r["code"] == active), rows[0]["code"] if rows else "")
    bars = []
    if focus:
        if simulated:
            bars = _sample(focus)[1]
        else:
            cutoff = (
                clock.date()
                if timing.phase(clock) == timing.CLOSED
                else trading.previous_session(clock.date())
            )
            bars = [
                json.loads(raw)
                for day, raw in db.execute(
                    "SELECT day,data FROM asset_bars25 WHERE code=? AND day<=? ORDER BY day",
                    (focus, str(cutoff)),
                )
                if trading.is_session(date.fromisoformat(day))
            ]
    return dict(
        tab=tab,
        rows=rows,
        total=len(items),
        counts=counts,
        listed=listed,
        focus=focus,
        bars=bars,
        demo=simulated,
        page=page,
        pages=(len(items) + 29) // 30,
        session=trading.describe(clock.date())["label"],
    )


def request(core, op, x):
    if not isinstance(x, dict):
        raise ValueError("请检查行情参数")
    if op == "assets25":
        return _view(core, x)
    if op not in ("assetAdd25", "assetRemove25"):
        raise ValueError("未知行情操作")
    code = symbol(x.get("code"))[2:]
    db = core.db.connection
    with db:
        if not db.execute(
            "UPDATE assets25 SET watched=? WHERE code=?", (int(op == "assetAdd25"), code)
        ).rowcount:
            raise ValueError("请先刷新报价核验此代码")
    return dict(code=code, watched=op == "assetAdd25")


class Desk:
    def __init__(self, bridge):
        self.b = bridge
        self.progress = ""
        self.owner = None

    def request(self, op, x):
        b = self.b
        if not isinstance(x, dict):
            raise ValueError("请检查行情参数")
        if op == "assetStop25":
            if JOB in b.jobs:
                b.jobs[JOB].set()
            return dict(jobs=list(b.jobs))
        if op not in ("assetRefresh25", "assetCatalog25"):
            result = request(b.core, op, x)
            return dict(result, busy=JOB in b.jobs, progress=self.progress if JOB in b.jobs else "")
        if b.core.mode != "live":
            raise ValueError("示例数据仅使用本地合成样例")
        if JOB in b.jobs:
            raise ValueError("请等待本次刷新完成")
        tab = x.get("tab", "etf")
        if op == "assetCatalog25":
            if tab not in ("bj", "etf"):
                raise ValueError("请选择 ETF 或北交所名录")

            def work(token, post):
                return _catalog(tab, token, post)
        else:
            focus = symbol(x.get("code"))[2:]
            raw = x.get("codes", [focus])
            if not isinstance(raw, list) or len(raw) > 30:
                raise ValueError("每次最多刷新 30 只证券")
            codes = list(dict.fromkeys([focus] + [symbol(c)[2:] for c in raw]))
            if len(codes) > 30:
                raise ValueError("每次最多刷新 30 只证券")

            def work(token, post):
                return _fetch(codes, focus, token, post)

        self.owner = b.core.db
        self.progress = "正在连接行情源"
        return b.hub.run(JOB, work)

    def receive(self, name, event, data, token):
        b = self.b
        if b.jobs.get(name) is not token:
            return
        if event == "progress":
            if not token.is_set():
                self.progress = str(data)
                b.send(assetProgress25=self.progress)
            return
        del b.jobs[name]
        self.progress = ""
        error = ""
        if token.is_set() or self.owner is not b.core.db:
            message = "已停止，本次刷新未写入"
        elif event != "done":
            message, error = "", str(data)
        else:
            try:
                message = _save(b.core.db.connection, data)
            except Exception as exc:
                message, error = "", f"缓存未保存 · {exc}"
        self.owner = None
        if error:
            b.services.record_error(error)
        b.send(assetDone25=True, assetNote25=message, assetError25=error, jobs=list(b.jobs))
