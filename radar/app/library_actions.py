"""Validated changes to the active library, also used by headless clients."""

from radar.app import routes as routes66
from radar.base.preferences import POOLS, numeric
from radar.base.symbols import INDICES, STOCK
from radar.base.timing import fresh
from radar.base.transactions import atomic
from radar.market.store import write_watch
from radar.portfolio import workspace as cockpit35
from radar.strategy import classic as strategy
from radar.strategy import strategy_alerts as alerts26


def _validate(core, op, data):
    code = data.get("code")
    # An unpriced entry must be explicitly bound to the selected personal record.
    # It cannot create a quote or serve as the basis of a rule or subscription.
    personal = op in ("watch", "position")
    manual = "manualCode50" in data
    if manual and not (
        personal
        and core.mode == "live"
        and isinstance(code, str)
        and STOCK.fullmatch(code)
        and data["manualCode50"] == code
    ):
        raise ValueError("请在联网库重新核对要记录的沪深股票代码")
    if personal and not isinstance(code, str):
        raise ValueError("请输入沪深股票代码")
    if op in ("watch", "position", "rule", "detail", "study", "subscribe") and code not in core.q:
        # Delisted holdings and watch entries must remain removable.
        removing = (op == "watch" and data.get("group") == "") or (
            op == "position" and data.get("qty") in (0, "0")
        )
        if removing:
            table = "watch" if op == "watch" else "positions"
            if not core.db.connection.execute(f"SELECT 1 FROM {table} WHERE code=?", (code,)).fetchone():
                raise ValueError("请先选择或加载股票")
        elif not manual:
            raise ValueError("请先选择或加载股票")
    if op in ("watch", "position", "rule", "subscribe") and code in INDICES:
        raise ValueError("请选择个股")


def _watch(core, op, data, clock):
    if data["group"] not in (*POOLS, ""):
        raise ValueError("无效分组")
    core.revision15 += 1
    connection = core.db.connection
    with atomic(connection):
        write_watch(connection, data["code"], data["group"], str(data.get("note", ""))[:300])
        if data["group"] == "黑名单":
            alerts26.reset_blocked(connection, data["code"])


def _position(core, op, data, clock):
    manual = "manualCode50" in data
    if manual and (
        type(data.get("qty")) not in (float, int, str) or type(data.get("cost")) not in (float, int, str)
    ):
        raise ValueError("请填写每股成本和持股数")
    qty = float(data["qty"])
    if not qty.is_integer() or not 0 <= qty <= 1e9 or manual and not qty:
        raise ValueError("持股数必须是非负整数")
    now = clock()
    core.db.position(
        data["code"],
        numeric(data["cost"]),
        int(qty),
        stamp=cockpit35.day_of(core, now) + " " + str(now.time())[:8],
    )


def _rule(core, op, data, clock):
    code = data["code"]
    q = core.q[code]
    seed = q["price"] if core.mode == "demo" or (fresh(q, clock()) and q.get("volume", 0) > 0) else None
    core.db.rule(
        code,
        data["kind"],
        numeric(data["value"]),
        int(numeric(data["cooldown"], 1440)),
        rule_id=data.get("id"),
        create_only=data.get("createOnly") is True,
        initial_price=seed,
        initial_time=q.get("time"),
    )
    if core.mode == "demo":
        core.db.evaluate([q])


def _subscription(core, op, data, clock):
    if op == "subscribe":
        core.lifecycle.subscribe(data["code"], data["style"], close_only=bool(data.get("closeOnly")))
    elif op == "toggleStrategy":
        core.lifecycle.toggle(int(data["id"]), bool(data["enabled"]))
    else:
        core.lifecycle.remove(int(data["id"]))
    core._subscribed = {r["code"] for r in core.lifecycle.subscriptions() if r["enabled"]}
    if op == "subscribe":
        core.observe(data["code"])


def _study(core, op, data, clock):
    code = data["code"]
    return strategy.study(core.q[code], core.bars(code), data["style"], int(data["minScore"]))


# Handlers take the current core and clock at call time, never a saved profile.
OPERATIONS = routes66.build(
    (("watch",), _watch),
    (("settings",), lambda core, op, x, clock: core.configure(x)),
    (("position",), _position),
    (("rule",), _rule),
    (("subscribe", "toggleStrategy", "removeStrategy"), _subscription),
    (("toggle",), lambda core, op, x, clock: core.db.toggle(int(x["id"]), bool(x["enabled"]))),
    (("delete",), lambda core, op, x, clock: core.db.delete_rule(int(x["id"]))),
    (("read",), lambda core, op, x, clock: core.db.read_all()),
    (("detail",), lambda core, op, x, clock: core.detail(x["code"])),
    (("study",), _study),
)


def apply(core, op, data, *, prepare, clock):
    _validate(core, op, data)
    if op not in OPERATIONS:
        raise ValueError("未知操作")
    result = OPERATIONS[op](core, op, data, clock)
    if op in ("detail", "study"):
        return result
    return core.state(prepare=prepare)
