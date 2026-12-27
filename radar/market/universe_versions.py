"""收盘后股票池留档。三个池共用一个版本，仅读取代码和筛选依据。"""

from datetime import datetime

from radar.base import sessions as trading
from radar.base import timing
from radar.market import demo
from radar.market import statements as statements28

OPERATIONS = {"pool32", "capturePool32"}
_POOLS = ("local", "watch", "positions")
_PAGE = 20


def setup(db):
    """升级只建空表，旧自选和持仓无法证明过去的成员。"""
    db.execute("""CREATE TABLE IF NOT EXISTS pool32 (
        day TEXT NOT NULL, version INTEGER NOT NULL CHECK(version > 0),
        seen TEXT NOT NULL, source TEXT NOT NULL,
        growth INTEGER NOT NULL CHECK(growth IN (0,1)),
        tech INTEGER NOT NULL CHECK(tech IN (0,1)),
        local TEXT NOT NULL, watch TEXT NOT NULL, positions TEXT NOT NULL, blocked TEXT NOT NULL,
        PRIMARY KEY(day,version)
    ) WITHOUT ROWID""")


def _pool(pool):
    if pool not in _POOLS:
        raise ValueError("请选择本地股票、自选或手动持仓")
    return pool


def _beijing(t):
    return t.astimezone(timing.CST).replace(tzinfo=None) if t.tzinfo else t


def _time(mode, as_of=None):
    if mode not in ("demo", "live"):
        raise ValueError("无效的行情库")
    if as_of is None:
        as_of = demo.AS_OF if mode == "demo" else timing.now()
    if isinstance(as_of, tuple):  # 与 history30._clock 共用同一截止时刻
        as_of = as_of[0]
    if isinstance(as_of, str):
        as_of = datetime.fromisoformat(as_of)
    return _beijing(as_of).replace(microsecond=0)


def _unavailable(mode, t):
    if mode != "live":
        return "示例库使用合成历史，不能手动留档。"
    if not trading.verified(t.date()):
        return "请先到数据中心核验本年度交易日历。"
    if not trading.is_session(t.date()):
        return "今天休市，只能在交易日收盘后留档。"
    if t.hour < 15:
        return "请在北京时间 15:00 收盘后留档。"
    return ""


def _stock(code):
    return isinstance(code, str) and statements28.STOCK.fullmatch(code)


def _watch(db):
    watch = {c: group for c, group in db.execute("SELECT code,group_name FROM watch") if _stock(c)}
    return set(watch), {c for c, group in watch.items() if group == "黑名单"}


def unfiltered_members(db, pool, watch=None):
    """筛选前的成员。核查证券沿革时保留黑名单和未开启板块的代码。"""
    _pool(pool)
    if watch is None:
        watch, _ = _watch(db)
    if pool == "watch":
        return watch
    if pool == "positions":
        rows = db.execute("SELECT code FROM positions WHERE qty>0")
    else:
        # 与联合回测一致，报价和本地日线取并集。沿主键跳到下一代码，
        # 避免每次设置变动都遍历全库的日线。
        rows = db.execute("""SELECT code FROM (
            WITH RECURSIVE codes(code) AS (
                SELECT min(code) FROM bars
                UNION ALL
                SELECT (SELECT min(code) FROM bars WHERE code>codes.code)
                FROM codes WHERE code IS NOT NULL
            ) SELECT code FROM codes
        ) UNION ALL SELECT code FROM quotes""")
    return {c for (c,) in rows if _stock(c)}


def _reason(code, blocked, growth, tech):
    if code in blocked:
        return "黑名单"
    if not growth and code.startswith("30"):
        return "创业板未开启"
    if not tech and code.startswith("68"):
        return "科创板未开启"
    return ""


def _state(members, blocked, growth, tech, **meta):
    codes = {c for c in members if not _reason(c, blocked, growth, tech)}
    return dict(members=members, blocked=blocked, codes=codes, growth=growth, tech=tech, **meta)


def _current(db, pool, growth, tech):
    watch, blocked = _watch(db)
    return _state(unfiltered_members(db, pool, watch), blocked, growth, tech)


def current_db(db, pool, growth, tech):
    """在回测的同一只读事务中构造当前基准。"""
    return _current(db, pool, growth, tech)["codes"]


def current(core, pool):
    return core.db.read(current_db, pool, core.config["growth"], core.config["tech"])


def capture(core, t, *, manual=False):
    """只留档观察当日。相同内容不改写时间，同一秒的变化也有独立版本。"""
    t = _beijing(t)
    if _unavailable(core.mode, t):
        return False
    day, seen = str(t.date()), t.isoformat(" ", timespec="seconds")
    db = core.db.connection
    growth, tech = bool(core.config["growth"]), bool(core.config["tech"])
    # 连接自身和其他连接的变更分别由 total_changes、data_version 标记。
    # 只缓存已提交的检查，切库、跨日、回滚或写入失败后均会重新读取。
    external = db.execute("PRAGMA data_version").fetchone()[0]
    key = (db, day, growth, tech, external)
    outer = db.in_transaction
    cached = getattr(core, "_pool32_checked", None)
    if (
        not manual
        and not outer
        and cached
        and cached[:2] == (key, db.total_changes)
        and seen >= cached[2]
    ):
        return False

    db.execute("SAVEPOINT pool32_capture")
    try:
        latest = db.execute(
            """SELECT day,version,seen,growth,tech,local,watch,positions,blocked
               FROM pool32 ORDER BY day DESC,version DESC LIMIT 1"""
        ).fetchone()
        if latest and seen < latest[2]:
            raise ValueError("系统时间早于已有股票池档案，请核对时钟")
        watch, blocked = _watch(db)
        groups = [unfiltered_members(db, pool, watch) for pool in _POOLS]
        data = (growth, tech, *(",".join(sorted(codes)) for codes in (*groups, blocked)))
        same_day = latest and latest[0] == day
        changed = not same_day or latest[3:] != data
        if changed:
            version = latest[1] + 1 if same_day else 1
            source = "手动留档" if manual else "自动留档"
            db.execute(
                "INSERT INTO pool32 VALUES(?,?,?,?,?,?,?,?,?,?)",
                (day, version, seen, source, *data),
            )
        db.execute("RELEASE pool32_capture")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK TO pool32_capture")
            db.execute("RELEASE pool32_capture")
        raise
    if not outer:
        core._pool32_checked = (key, db.total_changes, seen if changed else latest[2])
    return changed


def _demo(day, pool):
    """固定合成路径，不使用可能已由用户编辑的示例库自选或持仓。"""
    for version in (2, 1) if day == "2025-12-15" else (1,):
        after = day > "2025-12-15" or version == 2
        watch = {"600519", "600036", "002463", "601899", "600276", "002475", "300308", "002594"}
        if day <= "2025-12-12":
            watch.add("000001")
        blocked = {"600036"} if after else set()
        if pool == "local":
            members = {s.code for s in demo._UNIVERSE if _stock(s.code)}
        elif pool == "watch":
            members = watch
        else:
            members = {"600519", "600036", "002594"}
            if day >= "2025-11-03":
                members.add("002463")
        if pool != "positions":
            if after:
                members.add("600580")
            else:
                members.discard("600580")
        yield _state(
            members,
            blocked,
            growth=day >= "2025-10-09",
            tech=day >= "2025-11-03",
            day=day,
            version=version,
            source="合成演示",
            seen=day + (" 15:00:00" if version == 1 else " 16:00:00"),
        )


def _visible(day, seen, clock):
    # 无法核验的时间不能作为当日证据，包括次日才生成的补档。
    try:
        stamp = datetime.fromisoformat(seen)
        return (
            stamp.isoformat(" ", timespec="seconds") == seen
            and str(stamp.date()) == day
            and seen <= clock
            and stamp.tzinfo is None
            and not _unavailable("live", stamp)
        )
    except (TypeError, ValueError):
        return False


def _days(db, mode, clock):
    if mode == "demo":
        return [d for d in reversed(demo._DAYS) if d + " 15:00:00" <= clock]
    rows = db.execute(
        "SELECT day,seen FROM pool32 WHERE day<=? ORDER BY day DESC,version DESC", (clock[:10],)
    )
    return list(dict.fromkeys(d for d, seen in rows if _visible(d, seen, clock)))


def bounds(core):
    days = core.db.read(_days, core.mode, str(_time(core.mode)))
    return {
        pool: dict(days=len(days), first=days[-1] if days else "", last=days[0] if days else "")
        for pool in _POOLS
    }


def _decode(raw):
    if raw == "":
        return set()
    codes = raw.split(",") if isinstance(raw, str) else []
    if not codes or not all(map(_stock, codes)):
        raise ValueError("股票池档案中的代码损坏，无法核验")
    return set(codes)


def _versions(db, mode, pool, days, clock, cancel=None, *, latest_only=False):
    """按日期、同日版本倒序，联算只展开每个交易日可见的最后一版。"""
    _pool(pool)
    if cancel is not None and cancel.is_set():
        raise InterruptedError("读取股票池已取消")
    if not days:
        return
    if mode == "demo":
        for day in sorted(days.intersection(demo._DAYS), reverse=True):
            if cancel is not None and cancel.is_set():
                raise InterruptedError("读取股票池已取消")
            for row in _demo(day, pool):
                if row["seen"] <= clock:
                    yield row
                    if latest_only:
                        break
        return
    # pool 已通过白名单校验。按代码列独立读取，不展开其他池。
    rows = db.execute(
        f"""SELECT day,version,seen,source,growth,tech,{pool},blocked FROM pool32
            WHERE day BETWEEN ? AND ? AND seen<=? ORDER BY day DESC,version DESC""",
        (min(days), max(days), clock),
    )
    previous = None
    for day, version, seen, source, growth, tech, raw, blocked in rows:
        if cancel is not None and cancel.is_set():
            raise InterruptedError("读取股票池已取消")
        if day == previous or day not in days or not _visible(day, seen, clock):
            continue
        if latest_only:
            previous = day
        yield _state(
            _decode(raw),
            _decode(blocked),
            bool(growth),
            bool(tech),
            day=day,
            version=version,
            seen=seen,
            source=source,
        )


def snapshots_db(db, mode, pool, days, cancel=None, *, as_of=None, max_codes=None):
    """按日取该日已知的最后一版。缺档无键，确已留档的空池保留空集合。"""
    clock = str(_time(mode, as_of))
    dates = {statements28._day(d) for d in days}
    result = {}
    for row in _versions(db, mode, pool, dates, clock, cancel, latest_only=True):
        if max_codes is not None and len(row["codes"]) > max_codes:
            raise ValueError(
                f"{row['day']} 合格成员 {len(row['codes'])} 只，超过 {max_codes} 只上限，"
                "请缩短区间或选择较小的股票池"
            )
        result[row["day"]] = row
    return dict(reversed(result.items()))


def snapshots(core, pool, days, cancel=None, *, as_of=None, max_codes=None):
    return core.db.read(snapshots_db, core.mode, pool, days, cancel, as_of=as_of, max_codes=max_codes)


def _page(core, old, new, code, show, page):
    before, after = old["codes"], new["codes"]
    added, removed = after - before, before - after
    candidates = {
        "all": old["members"] | new["members"],
        "eligible": before,
        "excluded": old["members"] - before,
        "changed": added | removed,
    }[show]
    if code:
        candidates = candidates.intersection({code})
    total = len(candidates)
    pages = max(1, (total + _PAGE - 1) // _PAGE)
    page = min(page, pages)
    ordered = sorted(candidates, key=lambda c: (c not in added and c not in removed, c))

    def reason(row, c, absent):
        if c not in row["members"]:
            return absent
        return _reason(c, row["blocked"], row["growth"], row["tech"])

    rows = [
        dict(
            code=c,
            name=core.q.get(c, {}).get("name", ""),
            member=c in old["members"],
            eligible=c in before,
            reason=reason(old, c, "当时不在池中"),
            currentMember=c in new["members"],
            current=c in after,
            currentReason=reason(new, c, "已移出"),
            change="仅历史可选" if c in removed else "仅当前可选" if c in added else "",
        )
        for c in ordered[(page - 1) * _PAGE : page * _PAGE]
    ]
    return dict(added=len(added), removed=len(removed), rows=rows, page=page, pages=pages, total=total)


def _summary(row):
    return dict(
        version=row["version"],
        seen=row["seen"],
        source=row["source"],
        growth=row["growth"],
        tech=row["tech"],
        eligible=len(row["codes"]),
        members=len(row["members"]),
    )


def request(core, op, x):
    if not isinstance(op, str) or op not in OPERATIONS or not isinstance(x, dict):
        raise ValueError("请选择股票池档案操作")
    pool = _pool(x.get("pool", "watch"))
    page, show = x.get("page", 1), x.get("filter", "all")
    code, day, version = x.get("code", ""), x.get("day", ""), x.get("version")
    if type(page) is not int or page < 1 or show not in ("all", "changed", "eligible", "excluded"):
        raise ValueError("请核对股票池筛选条件和页码")
    if code != "" and not _stock(code):
        raise ValueError("请填写六位沪深股票代码")
    if version is not None and (type(version) is not int or version < 1):
        raise ValueError("请选择有效的股票池版本")
    mode, db = core.mode, core.db.connection
    t = _time(mode)
    today = str(t.date())
    if day != "" and statements28._day(day) > today:
        raise ValueError("查询日不能晚于今天")
    hint = _unavailable(mode, t)
    if not hint and db.execute("PRAGMA query_only").fetchone()[0]:
        hint = "当前数据库只读，不能留档。"
    if not hint:
        newest = db.execute("SELECT seen FROM pool32 ORDER BY day DESC,version DESC LIMIT 1").fetchone()
        if newest and str(t) < newest[0]:
            hint = "系统时间早于已有股票池档案，请核对时钟。"
    message = ""
    if op == "capturePool32":
        if hint:
            raise ValueError(hint)
        if day not in ("", today) or version is not None or set(x) - {"day", "pool"}:
            raise ValueError("只能按本机当前时间留档今天的股票池")
        changed = capture(core, t, manual=True)
        message = "已保存今天的三个股票池。" if changed else "成员和筛选设置未变，保留原版本。"
        day = today
    days = _days(db, mode, str(t))
    if not day:
        closed = t.hour >= 15 and trading.is_session(t.date())
        day = days[0] if days else today if closed else str(trading.previous_session(t.date()))
    revisions = list(_versions(db, mode, pool, {day}, str(t)))
    old = next((r for r in revisions if version is None or r["version"] == version), None)
    if version is not None and not old:
        raise ValueError("该日没有可核验的指定版本")
    new = _current(db, pool, core.config["growth"], core.config["tech"])
    result = dict(
        pool=pool,
        day=day,
        today=today,
        first=days[-1] if days else "",
        last=days[0] if days else "",
        days=days,
        versions=[_summary(r) for r in revisions],
        current=len(new["codes"]),
        code=code,
        filter=show,
        demo=mode == "demo",
        canCapture=not hint,
        captureHint=hint or "按当前北京时间留档今天的三个股票池，成员和筛选设置不变时去重。",
        missing=old is None,
        message=message,
    )
    if old is None:
        return dict(
            result,
            message="当日未留档，不能推断当时的成员。",
            version=None,
            source="",
            seen="",
            growth=None,
            tech=None,
            eligible=None,
            members=None,
            added=None,
            removed=None,
            rows=[],
            page=1,
            pages=1,
            total=0,
        )
    return dict(result, **_summary(old), **_page(core, old, new, code, show, page))
