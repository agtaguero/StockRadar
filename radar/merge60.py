"""Compare user-selected groups. Preview references and decisions stay in native memory."""

import json
import secrets
import time
from collections import Counter, defaultdict
from contextlib import closing

from . import cockpit35, exchange60, maintenance, sql41, store, strategy54, timing

TTL = 600
PAGE = 14
EXPIRED = "预览已失效，请重新选择同步文件"
STALE = "所选资料在预览后已改变，未写入本次内容。请重新预览并核对差异"
STATES = {"add": "新增", "same": "相同", "conflict": "冲突"}
LAYOUTS = {
    "daily": "日常",
    "trade": "短线盯盘",
    "pilot": "AI 操盘",
    "research": "量化研究",
    "custom": "自定义",
}


def _summary(group, item, hide):
    if item is None:
        return "本机没有"
    if group == "watch":
        return item["group"] + (" · 备注 " + str(len(item["note"])) + " 字" if "note" in item else "")
    if group == "positions":
        return "金额和股数已隐藏" if hide else f"{item['qty']:,} 股 · 成本 {item['cost']:g} 元"
    if group == "layout":
        return LAYOUTS[item["workspace51"].get("layout", "daily")] + f" · 固定 {len(item['pins'])} 项"
    return f"{item['horizon']} · {len(item['factors'])} 因子 · {strategy54.digest(item)[:10]}"


def _identity(local):
    index = defaultdict(list)
    for fp, v in local.get("strategies", {}).items():
        index[v["name"]].append(fp)
    return index


def _compare(local, index, k, key, value):
    old = local[k].get(key)
    if old is not None and old == value:
        return "same", old, []
    if k == "strategies":
        ids = index.get(value["name"], [])
        return ("conflict", local[k][ids[-1]], sorted(ids)) if ids else ("add", None, [])
    return ("conflict" if old is not None else "add"), old, []


def _open(home, mode, *, write=False):
    if mode not in ("demo", "live"):
        raise ValueError("资料库无效")
    path = (home / f"{mode}.sqlite3").resolve().as_uri()
    db = sql41.connect(
        path + ("?mode=rw" if write else "?mode=ro"), uri=True, timeout=4, require_current=write
    )
    db.row_factory = sql41.Row
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    return closing(db)


def preview(home, mode, path, password):
    data = exchange60.load(home, mode, path, password)
    with _open(home, mode) as db:
        db.execute("BEGIN")
        return Review(db, mode, data)


class Review:
    def __init__(self, db, mode, data):
        exchange60.validate(data)
        if data["mode"] != mode:
            raise ValueError("资料库不一致")
        self.mode = mode
        self.created = data["created"]
        self.notes = data["notes"]
        self.groups = list(data["items"])
        self.entries = []
        self.selected = set()
        local = exchange60.read(db, self.groups, self.notes)
        index = _identity(local)
        for name in exchange60.ORDER:
            for key, value in data["items"].get(name, {}).items():
                state, old, others = _compare(local, index, name, key, value)
                self.entries.append(
                    dict(
                        number=len(self.entries),
                        key=key,
                        group=name,
                        value=value,
                        old=old,
                        others=others,
                        state=state,
                        title=(
                            value["name"]
                            if name == "strategies"
                            else "首页与快捷入口"
                            if name == "layout"
                            else key
                        ),
                    )
                )
        self.counts = Counter(i["state"] for i in self.entries)
        self.token = secrets.token_urlsafe(24)
        self.start = time.monotonic()
        self.wall = time.time()

    def remaining(self):
        # Across desktop suspend Linux's monotonic clock can pause.
        wall = time.time() - self.wall
        if wall < -5 or not self.token:
            return 0
        return max(0, int(TTL - max(time.monotonic() - self.start, wall)))

    def verify(self, mode, token):
        if not self.remaining() or self.mode != mode or self.token != token:
            raise ValueError(EXPIRED)

    def summary(self):
        selected = Counter(self.entries[i]["group"] for i in self.selected)
        conflicts = sum(self.entries[i]["state"] == "conflict" for i in self.selected)
        return dict(selected=len(self.selected), replace=conflicts, parts=dict(selected))

    def change(self, op, x):
        if op == "none":
            self.selected.clear()
        elif op == "new":
            category = x.get("group", "all")
            if category != "all" and category not in self.groups:
                raise ValueError("资料分类不正确")
            if x.get("kind", "diff") not in ("diff", "add", "all"):
                return
            term = x.get("term", "").strip().casefold()
            self.selected.update(
                row["number"]
                for row in self.entries
                if row["state"] == "add"
                and category in ("all", row["group"])
                and term in row["title"].casefold()
            )
        elif op == "toggle":
            i = x.get("number")
            if (
                type(i) is not int
                or not 0 <= i < len(self.entries)
                or self.entries[i]["state"] == "same"
            ):
                raise ValueError("请选择有差异的记录")
            if type(x.get("checked")) is not bool:
                raise ValueError("请明确选择")
            if x["checked"]:
                self.selected.add(i)
            else:
                self.selected.discard(i)
        elif op != "page":
            raise ValueError("请选择有效操作")

    def detail(self, row, hide):
        # Only send explicit, single-row requests to the local renderer. Never
        # expand concealed balances or send all notes in a list response.
        data = dict(number=row["number"], group=row["group"], title=row["title"])
        if row["group"] == "positions" and hide:
            return dict(**data, hidden=True)
        if row["group"] == "strategies":
            from . import factors53, point52

            data["fields"] = factors53.FIELDS
            data["pools"] = point52.POOLS
        return dict(**data, before=row["old"], after=row["value"])

    def page(self, mode, x, hide=False):
        self.verify(mode, x.get("token"))
        group = x.get("group", "all")
        kind = x.get("kind", "diff")
        page = x.get("page", 0)
        term = x.get("term", "")
        inspect = x.get("inspect")
        if (
            type(page) is not int
            or page < 0
            or (group != "all" and group not in self.groups)
            or kind not in ("all", "diff", "add", "same", "conflict", "selected")
            or not isinstance(term, str)
            or len(term) > 40
            or inspect is not None
            and (type(inspect) is not int or x.get("action", "page") != "page")
        ):
            raise ValueError("请核对分类、关键词与页码")
        self.change(x.get("action", "page"), x)
        term = term.strip().casefold()
        rows = [
            r
            for r in self.entries
            if group in ("all", r["group"])
            and (
                kind in ("all", r["state"])
                or (kind == "diff" and r["state"] != "same")
                or (kind == "selected" and r["number"] in self.selected)
            )
            and (not term or term in r["title"].casefold())
        ]
        pages = max(1, (len(rows) + PAGE - 1) // PAGE)
        page = min(page, pages - 1)
        visible = rows[page * PAGE : (page + 1) * PAGE]
        detail = None
        if inspect is not None:
            target = next((r for r in visible if r["number"] == inspect), None)
            if target is None:
                raise ValueError("请从当前页选择要查看的记录")
            detail = self.detail(target, hide)
        displayed = []
        for row in visible:
            name = row["group"]
            old = row["old"]
            new = row["value"]
            label = STATES[row["state"]]
            if name == "strategies" and row["state"] == "conflict":
                label = "同名另存"
            elif name == "watch" and old and self.notes and old["note"] != new["note"]:
                label = "备注有异"
            displayed.append(
                dict(
                    number=row["number"],
                    title=row["title"],
                    state=row["state"],
                    label=label,
                    group=name,
                    before=_summary(name, old, hide),
                    after=_summary(name, new, hide),
                    checked=row["number"] in self.selected,
                )
            )
        return dict(
            token=self.token,
            created=self.created,
            remaining=self.remaining(),
            groups=self.groups,
            notes=self.notes,
            count=dict(self.counts),
            rows=displayed,
            detail=detail,
            additions=sum(i["state"] == "add" and i["number"] not in self.selected for i in rows),
            page=page,
            pages=pages,
            term=term,
            kind=kind,
            group=group,
            total=len(rows),
            **self.summary(),
        )

    def apply(self, home, mode, token, stamp):
        self.verify(mode, token)
        if not self.selected:
            raise ValueError("请先勾选要合并的记录")
        chosen = [self.entries[i] for i in sorted(self.selected)]
        # Reserve the writer before taking the backup, leaving other readers
        # free to finish. No write is allowed before the safety copy succeeds.
        with _open(home, mode, write=True) as db, db:
            db.execute("BEGIN IMMEDIATE")
            local = exchange60.read(db, self.groups, self.notes)
            idx = _identity(local)
            for row in chosen:
                state, old, others = _compare(local, idx, row["group"], row["key"], row["value"])
                if (
                    state != row["state"]
                    or old != row["old"]
                    or others != row["others"]
                    or state == "same"
                ):
                    raise ValueError(STALE)
            safety = maintenance.safety_copy(home, mode)
            self.verify(mode, token)
            writes = store.StagedWrites(db)
            for row in chosen:
                _write(writes, row, stamp)
            if not db.in_transaction:
                raise RuntimeError("同步事务提前结束")
        self.token = ""
        return dict(
            **self.summary(), backup=safety.name, time=timing.now().isoformat(" ", timespec="seconds")
        )


def _write(db, row, stamp):
    k, code, v = row["group"], row["key"], row["value"]
    if k == "watch":
        if "note" in v:
            note = v["note"]
        else:
            existing = db.execute("SELECT note FROM watch WHERE code=?", (code,)).fetchone()
            note = existing[0] if existing else ""
        store.write_watch(db, code, v["group"], note)
        if v["group"] == "黑名单":
            db.execute("UPDATE alert_rules26 SET matched=NULL,last='',note='' WHERE code=?", (code,))
    elif k == "positions":
        store.write_position(db, code, v["cost"], v["qty"], stamp=stamp)
    elif k == "layout":
        local = cockpit35.preferences(db)
        box = local.get("workspace51", {}).get("box")
        out = {**local, **v, "workspace51": dict(v["workspace51"])}
        if box:
            out["workspace51"]["box"] = box
        db.execute("INSERT OR REPLACE INTO pref35 VALUES(1,?)", (json.dumps(out, ensure_ascii=False),))
    elif k == "strategies":
        strategy54.save(db, v)
    else:
        raise ValueError("未知同步类型")
