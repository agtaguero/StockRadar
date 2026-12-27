"""用固定行情核对每笔成交。保留不同账本各自的成本结转和可卖时点。"""

import unittest
from datetime import timedelta

from radar.ai import cloud_engine as paper50
from radar.backtest import daily_account as paper16
from radar.backtest import five_sessions as session47
from radar.backtest import lots as lots50
from radar.backtest import minute_engine as engine39
from radar.backtest import portfolio_book as book54
from radar.market.store import Store
from radar.portfolio import cash_ledger as ledger37
from tests.unit import test_cloud50 as cloud
from tests.unit import test_lab39 as minutes
from tests.unit import test_quant47 as local
from tests.unit.test_account37 import D, E, F, row
from tests.unit.test_lots50 import order
from tests.unit.test_strategy54 import DAYS, ZERO, frame, price_spec

CODE = "000001"


class FinancialContracts(unittest.TestCase):
    def test_half_cent_cost_on_partial_sale_and_exit(self):
        # 200 股成本 200001 分。卖一半时，预约、交割单和分批账本进一分，策略回放取偶。
        costs = dict(ZERO, minCommission=0.01)
        store = Store(":memory:", demo=True)
        self.addCleanup(store.close)
        paper16.setup(store.connection)
        store.save_bars(CODE, [frame(i)[CODE].bar for i in range(4)])

        def request(op, **params):
            return paper16.request(store.connection, "demo", op, params, today=DAYS[0])

        account = request("openPaper16", name="分摊", capital=10_000, costs=costs)["account"]["id"]
        book = book54.Book(price_spec(capital=10_000, maxWeight=50, costs=costs))
        book.close(DAYS[0], frame(0))
        orders = [("buy", 200, 799999), ("sell", 100, 899998), ("sell", 100, 999997)]
        for i, (side, qty, cash) in enumerate(orders, 1):
            request("orderPaper16", account=account, code=CODE, side=side, qty=qty)
            state = request("stepPaper16", account=account, days=1)
            book.place([book54.order(CODE, side, "分摊", qty=qty)])
            book.open(DAYS[i], frame(i))
            book.close(DAYS[i], frame(i))
            self.assertEqual(state["summary"]["cash"], cash / 100)
            self.assertEqual(book.cash, cash)

        personal = ledger37.validate(
            [
                row("deposit", amount=10_000),
                row("buy", D, 200, fee=0.01),
                row("sell", E, 100, fee=0.01),
                row("sell", F, 100, fee=0.01),
            ]
        )
        self.assertEqual([t["realized"] for t in reversed(state["trades"])], [0, -0.02, -0.01])
        self.assertEqual([t["pnl"] for t in personal.entries], [0, 0, -0.02, -0.01])
        self.assertEqual([t["pnl"] for t in book.trades], [-0.01, -0.02])
        self.assertEqual(personal.cash, 999997)

        buy = dict(
            code=CODE, qty=200, price=1000, cost=200001, entry=1, opened=DAYS[1] + " 09:31:00", path={}
        )
        left, _, cost, pnl = lots50.sell(lots50.add(None, buy, 1), 100, 1000, 1, DAYS[2])
        self.assertEqual((cost, pnl, left["cost"]), (100001, -2, 100000))
        closed, _, cost, pnl = lots50.sell(left, 100, 1000, 1, DAYS[3])
        self.assertEqual((cost, pnl, closed), (100000, -1, None))

    def test_minute_limit_down_then_two_exits(self):
        engine = engine39.Engine(minutes.PARAMS)
        engine.day(0, minutes.A, minutes.early(), 10)
        self.assertEqual((engine.cash, engine.qty, engine.available), (5_049_914, 4800, 0))
        rows = [
            minutes.minute(1, 8.55, day=minutes.B),
            minutes.minute(2, 9.50, 5000, minutes.B),
            minutes.minute(3, 9.51, day=minutes.B),
        ]
        engine.day(1, minutes.B, rows, 9.5)
        self.assertEqual(
            [(o["time"], o["qty"], o["cashFlow"], o["fees"]) for o in engine.orders],
            [
                ("2026-12-07 09:47:00", 4800, -49500.86, 12.86),
                ("2026-12-08 09:31:00", 0, 0, 0),
                ("2026-12-08 09:32:00", 200, 1894.03, 5.97),
                ("2026-12-08 09:33:00", 4600, 43712.75, 33.25),
            ],
        )
        self.assertEqual((engine.cash, engine.qty, engine.trades[0]["pnl"]), (9_610_592, 0, -3894.08))

    def test_dividend_and_bonus_release_on_separate_days(self):
        # 每 10 股分配额，按登记日 200 股折算为 0.5 分、17.5 股。
        event = dict(
            code=CODE,
            register=DAYS[1],
            ex=DAYS[2],
            paid=DAYS[3],
            listed=DAYS[4],
            cash=0.00025,
            bonus=0.5,
            transfer=0.375,
        )
        book = book54.Book(price_spec(capital=10_000), {CODE: {DAYS[2]: event}})
        book.close(DAYS[0], frame(0))
        book.place([book54.order(CODE, "buy", "登记", qty=200)])
        book.open(DAYS[1], frame(1))
        book.close(DAYS[1], frame(1))
        engine = engine39.Engine(
            dict(minutes.PARAMS, code=CODE, capital=10_000, allocation=25, costs=ZERO)
        )
        engine.signal(minutes.minute(1, day=DAYS[1]), "buy", "登记")
        engine.order(minutes.minute(2, day=DAYS[1]), 1, 10)
        for i, expected in enumerate(
            [(217, 17, 1, 800000), (217, 17, 0, 800001), (217, 0, 0, 800001)], 2
        ):
            engine.day(i, DAYS[i], [], 10, event if i == 2 else None)
            book.open(DAYS[i], frame(i))
            book.close(DAYS[i], frame(i))
            lot = book.lots[CODE]
            self.assertEqual((engine.qty, engine.frozen, engine.credit, engine.cash), expected)
            self.assertEqual((lot.quantity, lot.frozen, book.rights.receivable, book.cash), expected)

    def test_independent_intraday_books_rotate_at_the_same_quote(self):
        s = local.account(local.CODES, slots=1)
        for n, clock, price in [
            (1, "09:31:00", 10),
            (1, "10:00:00", 9.4),
            (2, "09:31:00", 9),
            (2, "09:32:00", 10.2),
            (2, "10:02:00", 10.3),
        ]:
            t = local.at(s["dates"][n - 1], clock)
            codes = local.CODES if n == 1 else local.CODES[::2]
            session47.observe(s, t, [local.quote(t, c, price) for c in codes])
        for key, first, last in [("ai", "600030", "600547"), ("factor", "600547", "600030")]:
            trades = s[key]["trades"]
            self.assertEqual(
                [(r["code"], r["qty"], r["fees"], r["cash"]) for r in trades],
                [(first, 9900, 2576, 87524), (first, 9900, 7667, 10167957), (last, 9700, 2575, 261682)],
            )
            p = s[key]["holdings"][last]
            self.assertEqual((p["price"], p["mark"], p["cost"], p["entry"]), (1021, 1030, 9906275, 2))

    def test_staged_sale_splits_one_fee_over_two_lots(self):
        s = paper50.new({"rebalance": 1, "slots": 1}, {}, cloud.at())

        def submit(clock, amount, qty=0, proposal=10, price=10):
            t = cloud.at(s["today"]["day"], clock)
            packet = cloud.packet(s, t, price=proposal)
            message = order("sell" if qty else "buy", amount, qty)
            count = len(s["book"]["trades"])
            s["serial"] += 1
            cloud.accept(s, t + timedelta(seconds=4), msg=message, data=packet)
            self.assertEqual(len(s["book"]["trades"]), count)
            final = t + timedelta(seconds=12)
            paper50.mark(s, final, [cloud.quote(final, price=price), cloud.quote(final, cloud.INDEX)])
            self.assertEqual(s["book"]["trades"][-1]["time"], str(final))

        submit("09:35:00", 10100)
        submit("10:00:00", 6100)
        end = cloud.at(hms="15:00:45")
        paper50.mark(s, end, [cloud.quote(end), cloud.quote(end, cloud.INDEX)])
        paper50.roll(s, end, confirmed=True)
        submit("09:40:00", 5100)
        submit("10:20:00", 0, 300, 10.50, 10.52)
        submit("10:30:00", 0, 900, 10.60, 10.55)
        trades = s["book"]["trades"]
        self.assertEqual([t["cash"] for t in trades], [8998490, 8397384, 7896379, 8211018, 9158635])
        sale = trades[-1]
        self.assertEqual((sale["fees"], sale["pnl"], sale["sellableAfter"]), (983, 46191, 400))
        self.assertEqual(
            [(p["qty"], p["cost"], p["fees"], p["pnl"]) for p in sale["allocations"]],
            [(700, 701057, 765, 35978), (200, 200369, 218, 10213)],
        )
