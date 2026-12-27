import json
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from radar.backtest import daily_account
from radar.market import demo, execution
from radar.market.store import Store

D0, D1, D2, D3, D4, D5 = (f"2025-12-{d}" for d in (11, 12, 15, 16, 17, 18))
A, B = "000001", "600000"
ZERO = dict.fromkeys(execution.DEFAULT_COSTS, 0)


def bar(day, opening=10, close=None, **extra):
    if close is None:
        close = opening
    return dict(
        date=day,
        open=opening,
        high=max(opening, close),
        low=min(opening, close),
        close=close,
        volume=10_000_000,
        **extra,
    )


class PaperAccount(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.sqlite3"
        self.reopen()
        self.mode = "demo"
        self.now = D0

    def reopen(self):
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.db = self.store.connection
        daily_account.setup(self.db)

    def call(self, op="paper16", **data):
        result = daily_account.request(self.db, self.mode, op, data, today=self.now)
        json.dumps(result, allow_nan=False)
        return result

    def save(self, *days, code=A):
        self.store.save_bars(code, [bar(d) if isinstance(d, str) else d for d in days])

    def create(self, **kwargs):
        return self.call("openPaper16", **dict(dict(name="动量策略", capital=10000), **kwargs))

    def order(self, **kwargs):
        return self.call("orderPaper16", **dict(dict(account=1, code=A, side="buy", qty=100), **kwargs))

    def step(self, days=1, **kwargs):
        return self.call("stepPaper16", **dict(dict(account=1, days=days), **kwargs))

    def cancel(self, key, account=1):
        return self.call("cancelPaper16", account=account, id=key)

    def test_empty_accounts_and_demo_default_no_future_prices(self):
        self.assertIsNone(self.call()["account"])
        self.assertEqual(self.call()["starts"], [])
        self.store.save_quotes(demo.quotes())
        self.save(*demo.history(A))
        self.save(*demo.history("sh000300"), code="sh000300")
        s = self.call()
        self.assertEqual(len(s["starts"]), 160)
        self.assertEqual(s["defaultStart"], "2025-10-22")
        self.assertEqual(s["accounts"], [])
        self.assertEqual(s["defaultCosts"], execution.DEFAULT_COSTS)
        opened = self.create()
        self.assertEqual(
            opened["symbols"],
            [
                dict(
                    code=A,
                    name="平安银行",
                    day="2025-10-22",
                    price=demo.history(A)[-41]["close"],
                    minimum=100,
                    step=100,
                )
            ],
        )
        self.assertEqual(len(opened["curve"]), 1)
        for n in (5, 20, 0):
            self.step(n)
        end = self.call()
        self.assertEqual([p["day"] for p in end["curve"]], s["starts"][-41:])
        self.assertFalse(end["clock"]["canStep"])
        self.assertFalse(end["clock"]["canOrder"])
        self.assertEqual(self.step()["curve"], end["curve"])
        with self.assertRaises(ValueError):
            self.order()

    def test_input_and_account_guards(self):
        self.save(D0, D1)
        for kwargs in (
            dict(name=" "),
            dict(name="\x00"),
            dict(name="文" * 25),
            dict(capital=True),
            dict(capital=float("nan")),
            dict(capital=200.005),
            dict(capital=100_000_001),
            dict(capital=99),
            dict(start=D2),
            dict(costs={"other": 5}),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.create(**kwargs)
        self.create(name="Ｘ策略")
        with self.assertRaisesRegex(ValueError, "已开户"):
            self.create(name=" x策略 ")
        self.create(name="第二账户")
        self.assertEqual(self.call()["account"]["id"], 2)
        self.assertEqual(self.call(account=1)["account"]["name"], "Ｘ策略")
        for kwargs in (
            dict(code=1),
            dict(code="sh000001"),
            dict(code=B),
            dict(side="short"),
            dict(qty=True),
            dict(qty=0),
            dict(qty=1),
            dict(qty=100.1),
            dict(qty="100"),
            dict(strategy="a" * 31),
            dict(strategy=1),
            dict(account=True),
            dict(account=0),
            dict(account=None),
            dict(account=2**65),
            dict(day=D1),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.order(**kwargs)
        for n in (True, False, 2, -1, "1", 1.5, None):
            with self.assertRaises(ValueError):
                self.step(n)
        with self.assertRaises(ValueError):
            self.call("stepPaper16", days=1)
        self.order()
        with self.assertRaises(ValueError):
            self.cancel(1, account=2)
        self.assertEqual(self.step(account=2)["orders"], [])
        self.assertEqual(self.call(account=1)["summary"]["pending"], 1)
        self.mode = "live"
        self.assertIsNone(self.call()["account"])
        with self.assertRaises(ValueError):
            self.call(account=1)

    def test_cash_freeze_buy_t_plus_one_sale_and_fees(self):
        self.save(D0, D1, D2)
        self.create()
        s = self.order(strategy="回调")
        self.assertEqual(s["summary"]["frozen"], 1006.01)
        self.assertEqual(s["summary"]["available"], 8993.99)
        self.assertEqual(s["summary"]["equity"], 10000)
        self.assertEqual(s["trades"], [])
        with self.assertRaisesRegex(ValueError, "T\\+1"):
            self.order(side="sell")
        self.store.close()
        self.reopen()
        self.assertEqual(self.call()["orders"], s["orders"])
        self.assertEqual(self.cancel(1)["summary"]["available"], 10000)
        with self.assertRaises(ValueError):
            self.cancel(1)
        self.order(strategy="右侧突破", price=1, target=D0)
        s = self.step(day=D0)
        self.assertEqual(s["positions"][0]["todayQty"], 100)
        self.assertEqual(s["positions"][0]["cost"], 10.0601)
        self.assertEqual(s["summary"]["pnl"], -6.01)
        self.assertEqual(s["summary"]["unrealized"], -6.01)
        self.assertEqual(
            s["trades"][0],
            dict(
                id=2,
                code=A,
                name=A,
                day=D1,
                side="buy",
                qty=100,
                strategy="右侧突破",
                open=10,
                price=10.01,
                amount=1001,
                commission=5,
                stamp=0,
                transfer=0.01,
                fees=5.01,
                slippage=1,
                cashFlow=-1006.01,
                realized=0,
            ),
        )
        with self.assertRaisesRegex(ValueError, "日期已变化"):
            self.step(day=D0)
        s = self.order(side="sell")
        self.assertEqual(s["orders"][0]["target"], D2)
        self.assertEqual(s["positions"][0]["frozen"], 100)
        self.assertEqual(s["positions"][0]["available"], 0)
        with self.assertRaises(ValueError):
            self.order(side="sell")
        self.assertEqual(self.cancel(3)["positions"][0]["available"], 100)
        self.order(side="sell")
        s = self.step(0)
        self.assertEqual(s["trades"][0]["day"], D2)
        self.assertEqual(s["trades"][0]["stamp"], 0.5)
        self.assertEqual(s["trades"][0]["cashFlow"], 993.49)
        self.assertEqual(s["positions"], [])
        self.assertEqual(s["summary"]["cash"], 9987.48)
        self.assertEqual(s["summary"]["pnl"], -12.52)
        self.assertEqual(s["summary"]["realized"], -12.52)
        self.assertEqual(s["summary"]["unrealized"], 0)
        self.assertEqual(s["summary"]["fees"], 10.52)
        self.assertEqual(s["summary"]["slippage"], 2)
        self.assertEqual(
            [r["status"] for r in s["orders"]], ["filled", "cancelled", "filled", "cancelled"]
        )
        self.assertEqual([p["equity"] for p in s["curve"]], [10000, 9993.99, 9987.48])
        self.assertEqual(self.db.execute("SELECT count(*) FROM positions").fetchone()[0], 0)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_partial_sales_basis_and_same_open_buys(self):
        self.save(D0, D1, D2, D3)
        self.create()
        self.order(qty=300)
        self.step()
        self.order()
        self.order(side="sell")
        with self.assertRaises(ValueError):
            self.order(side="sell", qty=300)
        s = self.step()
        self.assertEqual(s["positions"][0]["qty"], 300)
        self.assertEqual(s["positions"][0]["todayQty"], 100)
        self.assertEqual(s["summary"]["realized"], -9.19)
        self.order(side="sell", qty=300)
        s = self.step()
        self.assertEqual(s["positions"], [])
        self.assertEqual(s["summary"]["realized"], s["summary"]["pnl"])
        self.assertAlmostEqual(s["summary"]["pnl"], sum(t["cashFlow"] for t in s["trades"]))

    def test_opening_gap_protects_other_pending_buy(self):
        self.save(D0, bar(D1, 10.5))
        self.save(D0, D1, code=B)
        self.create(capital=2000, costs=ZERO)
        self.order()
        self.order(code=B)
        with self.assertRaisesRegex(ValueError, "预算不足"):
            self.order()
        s = self.step()
        self.assertEqual(s["orders"][1]["status"], "rejected")
        self.assertIn("预算不足", s["orders"][1]["reason"])
        self.assertEqual([t["code"] for t in s["trades"]], [B])
        self.assertEqual(s["summary"]["frozen"], 0)
        self.assertEqual(s["summary"]["cash"], 1000)
        self.assertEqual(s["summary"]["equity"], 2000)

    def test_open_limit_rejections_release_cash_and_shares(self):
        self.save(D0, bar(D1, 11, 10), D2, bar(D3, 9, 10))
        self.create()
        self.order()
        s = self.step()
        self.assertIn("涨停", s["orders"][0]["reason"])
        self.assertEqual(s["summary"]["available"], 10000)
        self.order()
        self.step()
        self.order(side="sell")
        s = self.step()
        self.assertIn("跌停", s["orders"][0]["reason"])
        self.assertEqual(len(s["trades"]), 1)
        self.assertEqual(s["positions"][0]["available"], 100)

    def test_science_board_lot_and_final_odd_lot_sale(self):
        code = "688981"
        self.save(D0, D1, D2, D3, code=code)
        s = self.create()
        self.assertEqual((s["symbols"][0]["minimum"], s["symbols"][0]["step"]), (200, 1))
        with self.assertRaises(ValueError):
            self.order(code=code, qty=199)
        self.order(code=code, qty=201)
        self.step()
        with self.assertRaises(ValueError):
            self.order(code=code, side="sell", qty=1)
        self.order(code=code, side="sell", qty=200)
        self.assertEqual(self.step()["positions"][0]["available"], 1)
        self.order(code=code, side="sell", qty=1)
        self.assertEqual(self.step()["positions"], [])

    def test_bad_bar_or_special_name_never_used_as_decision_price(self):
        self.save(D0, D1)
        self.save(bar(D0, suspended=True), code="000002")
        self.save(bar(D0, exRight=True), code="000003")
        self.save(bar(D0, adjusted=True), code="000004")
        self.save(bar(D0, name="*ST风险"), code="000005")
        self.save(bar(D0, 10.001), code="000006")
        self.save(bar(D0, code=A), code="000007")
        self.save(bar(D0, finalized=False), code="000008")
        self.save(D0, code="000009")
        self.save(D0, code="000010")
        self.save(D0, code="000011")
        self.save(D0, code="000012")
        with self.db:
            self.db.execute("UPDATE bars SET data='{' WHERE code='000009'")
            self.db.execute("UPDATE bars SET close=9 WHERE code='000010'")
            self.db.execute(
                "UPDATE bars SET data=? WHERE code='000011'", (json.dumps(bar(D0, finalized=False)),)
            )
            self.db.execute("UPDATE bars SET data=? WHERE code='000012'", (json.dumps(bar(D1)),))
        self.store.save_quotes([dict(code=A, name="银行", time=D1 + " 15:00:00", price=999)])
        s = self.create()
        self.assertEqual([(v["code"], v["price"]) for v in s["symbols"]], [(A, 10)])
        with self.assertRaises(ValueError):
            self.order(code="000005")
        self.assertEqual(self.order()["orders"][0]["reserved"], 1006.01)

    def test_holiday_and_preclose_date_do_not_use_future_candles(self):
        self.mode = "live"
        self.now = "2025-10-04"
        self.save("2025-09-30", "2025-10-09")
        self.create()
        s = self.order(target="2025-09-30", today="2025-09-29")
        self.assertEqual(s["clock"]["reference"], "2025-09-30")
        self.assertEqual(s["orders"][0]["day"], self.now)
        self.assertEqual(s["orders"][0]["target"], "2025-10-09")
        self.now = "2025-10-09 14:59:59"
        self.assertFalse(self.step()["trades"])
        self.now = "2025-10-09 15:00:00"
        self.assertEqual(self.step()["trades"][0]["day"], "2025-10-09")

    def test_missing_never_defers_fills_or_skips_valid_data(self):
        self.save(D0, bar(D1, 10.9, finalized=False), D2)
        self.save(D0, D1, D2, code=B)
        self.create()
        self.order()
        self.order(code=B)
        with self.assertRaises(ValueError):
            self.step(skipMissing=D1)
        s = self.step(0)
        self.assertEqual(s["blocked"]["codes"], [A])
        self.assertEqual(s["blocked"]["day"], D1)
        self.assertEqual(s["trades"], [])
        self.assertEqual(s["clock"]["day"], D0)
        self.assertFalse(s["clock"]["canOrder"])
        self.assertFalse(s["orders"][0]["canCancel"])
        with self.assertRaises(ValueError):
            self.cancel(1)
        with self.assertRaises(ValueError):
            self.step(skipMissing=D2)
        with self.assertRaises(ValueError):
            self.step(5, skipMissing=D1)
        self.store.close()
        self.reopen()
        self.assertEqual(self.call()["blocked"], s["blocked"])
        s = self.step(skipMissing=D1)
        self.assertIsNone(s["blocked"])
        self.assertEqual(s["curve"][-1]["missing"], [A])
        self.assertIn("缺失", s["orders"][1]["reason"])
        self.assertEqual(s["orders"][1]["status"], "rejected")
        self.assertEqual([t["code"] for t in s["trades"]], [B])
        self.save(D1)
        self.assertEqual(self.step()["trades"], s["trades"])

    def test_skip_after_repair_must_fill_and_revisions_do_not_rewrite_history(self):
        self.save(D0, D2)
        self.create()
        self.order()
        self.assertEqual(self.step()["blocked"]["day"], D1)
        self.save(bar(D1, 10.2, 10.3))
        s = self.step(skipMissing=D1)
        self.assertEqual(s["trades"][0]["open"], 10.2)
        self.assertEqual(s["positions"][0]["price"], 10.3)
        self.save(bar(D1, 10.05, 10.1))
        self.store.close()
        self.reopen()
        changed = self.call()
        for key in ("trades", "positions", "curve", "summary", "orders"):
            self.assertEqual(s[key], changed[key])

    def test_missing_holdings_keep_prior_mark_only_with_confirmation(self):
        self.save(D0, D1, bar(D2, code=B), D3)
        self.create()
        self.order()
        self.step()
        s = self.step(5)
        self.assertEqual(s["blocked"]["day"], D2)
        s = self.step(skipMissing=D2)
        self.assertTrue(s["positions"][0]["stale"])
        self.assertEqual(s["positions"][0]["day"], D1)
        self.assertEqual(s["summary"]["marketValue"], 1000)
        with self.assertRaises(ValueError):
            self.order(side="sell")
        self.assertFalse(self.step()["positions"][0]["stale"])

    def test_live_beijing_weekend_and_expired_order_guard(self):
        self.mode = "live"
        self.now = datetime(2025, 12, 12, 6, 59, 59, tzinfo=timezone.utc)
        self.save(D0, D1, D2, D3)
        with self.assertRaisesRegex(ValueError, "今天"):
            self.create(start=D0)
        s = self.create()
        self.assertEqual(s["starts"], [D1])
        self.assertEqual(s["clock"]["latest"], D0)
        self.assertFalse(s["clock"]["canOrder"])
        self.assertEqual(s["symbols"], [])
        with self.assertRaisesRegex(ValueError, "收盘"):
            self.order(today=D0)
        self.now = datetime(2025, 12, 12, 7, tzinfo=timezone.utc)
        self.assertTrue(self.call()["clock"]["canOrder"])
        self.now = date(2025, 12, 13)
        s = self.order()
        self.assertEqual(s["orders"][0]["day"], "2025-12-13")
        self.assertEqual(s["orders"][0]["target"], D2)
        self.assertEqual(s["symbols"][0]["day"], D1)
        self.assertIn(D2, self.step()["message"])
        self.now = D2 + " 08:30:00"
        self.assertFalse(self.call()["orders"][0]["canCancel"])
        with self.assertRaises(ValueError):
            self.cancel(1)
        self.assertEqual(self.step()["trades"], [])
        self.now = D2
        with self.assertRaisesRegex(ValueError, "历史日期"):
            self.order(day=D1)
        s = self.step()
        self.assertEqual(s["clock"]["latest"], D2)
        self.assertEqual(s["trades"][0]["day"], D2)
        self.assertTrue(s["clock"]["canOrder"])

    def test_live_no_data_and_unconfirmed_bar_wait_for_close(self):
        self.mode = "live"
        self.now = "2025-12-14"
        self.assertFalse(self.create()["clock"]["canOrder"])
        self.save(D1, bar(D2, finalized=False))
        self.order()
        self.now = D2
        s = self.step()
        self.assertIn(D2, s["message"])
        self.assertFalse(s["clock"]["canStep"])
        self.assertEqual(s["summary"]["pending"], 1)
        self.assertFalse(s["orders"][0]["canCancel"])
        with self.assertRaises(ValueError):
            self.step(skipMissing=D2)
        self.save(D2)
        self.assertEqual(self.step()["trades"][0]["day"], D2)

    def test_refresh_codes_follow_all_live_open_orders_and_holdings_only(self):
        self.save(D0, D1, D2)
        self.save(D0, D1, D2, code=B)
        self.create()
        self.order()
        self.assertEqual(daily_account.follow_codes(self.db), [])
        self.mode = "live"
        self.create()
        self.create(name="第二账户")
        self.order(account=2, code=B)
        self.order(account=3)
        self.order(account=3, code=B)
        self.assertEqual(daily_account.follow_codes(self.db), [A, B])
        self.cancel(3, account=3)
        self.assertEqual(daily_account.follow_codes(self.db), [B])
        self.cancel(4, account=3)
        self.assertEqual(daily_account.follow_codes(self.db), [B])
        self.now = D1
        self.step(account=2)
        self.assertEqual(daily_account.follow_codes(self.db), [B])
        self.order(account=2, code=B, side="sell")
        self.assertEqual(daily_account.follow_codes(self.db), [B])
        self.now = D2
        self.step(account=2)
        self.assertEqual(daily_account.follow_codes(self.db), [])

    def test_unverified_calendar_warns_without_inventing_data(self):
        self.mode = "live"
        self.now = "2028-03-01"
        self.save(self.now)
        s = self.create()
        self.assertIn("推算", s["clock"]["warning"])
        self.order()
        self.assertEqual(self.step()["trades"], [])

    def test_nested_transaction_rolls_back_failure_only(self):
        self.save(D0, D1)
        self.create()
        before = self.order()
        self.db.execute("BEGIN")
        self.db.execute("INSERT INTO settings VALUES ('test','true')")
        with patch.object(daily_account, "_snapshot", side_effect=sqlite3.OperationalError("disk full")):
            with self.assertRaises(sqlite3.OperationalError):
                self.step()
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.db.execute("SELECT count(*) FROM settings").fetchone()[0], 1)
        self.db.rollback()
        self.assertEqual(self.call()["orders"], before["orders"])
        self.assertEqual(self.call()["trades"], [])
        self.assertEqual(len(self.step()["trades"]), 1)
