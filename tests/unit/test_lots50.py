"""Optional, model-directed staged orders. No network or account is used."""

import json
import random
import sqlite3
import unittest
from copy import deepcopy
from datetime import timedelta

from radar.ai import audit as audit50
from radar.ai import cloud_engine as paper50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import format_check as trial50
from radar.backtest import holding_review as holding50
from radar.backtest import lots as lots50
from radar.market.snapshots import INDEX, dump
from tests.unit import test_impact50 as impact
from tests.unit.test_cloud50 import FIRST, LAST, at, decision, packet, quote


def order(side="buy", amount=10100, qty=0, code=FIRST):
    msg = decision(code, side, amount)
    msg["orders"][0]["sellQty"] = qty
    return msg


class Controls(unittest.TestCase):
    def test_both_formats_are_strict_and_independent(self):
        simple = trial50.sample()
        staged = trial50.sample(rebalance=True)
        self.assertTrue(staged["rebalance"])
        self.assertNotIn("rebalance", simple)
        self.assertEqual(staged["rows"][0]["step"], 100)
        for value in ("0", -1, 2, True, [], None):
            with self.assertRaises(ValueError):
                pilot50.configuration(dict(rebalance=value))
        for enabled in (True, False):
            for levels in (True, False):
                prompt = decision_protocol.prompt("decide", levels=levels, rebalance=enabled)
                self.assertEqual("sellQty" in prompt, enabled)
                self.assertEqual("不加仓" in prompt, not enabled)
                self.assertNotIn("{rules}", prompt)
                self.assertNotIn("{qty}", prompt)
                schema = decision_protocol.schema("gpt-4o-mini", "decide", levels=levels, rebalance=enabled)[
                    "schema"
                ]
                self.assertEqual("levels" in schema["required"], levels)
                fields = schema["properties"]["orders"]["items"]
                self.assertEqual("sellQty" in fields["required"], enabled)
                self.assertEqual(set(fields["required"]), set(fields["properties"]))
        c = simple["rows"][0]["code"]
        for msg, data in (
            (order(code=c), simple),
            (decision(c), staged),
            (order(qty=100, code=c), staged),
            (order("sell", 1, 100, c), staged),
            *((order("sell", 0, n, c), staged) for n in (0, 2.1, -1, "100", True, 10**9 + 1)),
        ):
            with self.subTest(orders=msg["orders"]), self.assertRaises(ValueError):
                decision_protocol.parse(dump(msg), "decide", data)
        for msg in (order(code=c), order("sell", 0, 100, c)):
            parsed = decision_protocol.parse(dump(msg), "decide", staged)
            self.assertEqual(parsed["orders"][0]["sellQty"], msg["orders"][0]["sellQty"])

    def test_no_silent_switch_after_authorization(self):
        s = paper50.new({}, {}, at())
        p = packet(s, at())
        a = decision_protocol.parse(dump(decision()), "decide", p)
        for m, obj in (
            (dict(p, rebalance=True), a),
            (p, dict(a, orders=[dict(a["orders"][0], sellQty=0)])),
        ):
            with self.assertRaises(ValueError):
                paper50.accept(s, obj, m, at())
        self.assertEqual(s["today"]["decisions"], 0)
        self.assertEqual(s["book"]["cash"], 10000000)

    def test_star_market_small_remainder_and_invalid_fills(self):
        position = dict(
            code="688981",
            qty=505,
            cost=505300,
            lots=[
                dict(
                    opened="2026-12-14 09:50:00",
                    entry=1,
                    decision=1,
                    qty=251,
                    cost=251100,
                    price=1000,
                    path={},
                ),
                dict(
                    opened="2026-12-15 09:50:00",
                    entry=2,
                    decision=2,
                    qty=254,
                    cost=254200,
                    price=1000,
                    path={},
                ),
            ],
        )
        day = "2026-12-15"
        for invalid in (True, None, 1, 100, 199, 201.0, 252, 405):
            with self.assertRaises(ValueError):
                lots50.sell(position, invalid, 1033, 501, day)
        after, parts, basis, pnl = lots50.sell(position, 201, 1033, 501, day)
        self.assertEqual(after["qty"], 304)
        self.assertEqual(basis + after["cost"], position["cost"])
        self.assertEqual(pnl, parts[0]["pnl"])
        self.assertEqual(lots50.available(after, day), 50)
        self.assertEqual(lots50.validate_sale(after, 50, day), "")
        self.assertEqual(lots50.validate_sale(after, 49, day), lots50.INVALID)
        after["cost"] += 1
        with self.assertRaisesRegex(ValueError, "批次"):
            lots50.available(after, day)

    def test_cent_conservation_across_splits_and_combined_sales(self):
        rng = random.Random(891029)
        for _ in range(240):
            lots = []
            for i in range(1, rng.randint(3, 13)):
                qty = rng.randint(2, 10) * 100
                price = rng.randint(120, 100000)
                lots.append(
                    dict(
                        decision=i,
                        entry=1,
                        qty=qty,
                        cost=qty * price + 505,
                        price=price,
                        opened=f"2026-12-14 10:{i:02d}:00",
                        path={},
                    )
                )
            paid = sum(p["cost"] for p in lots)
            position = dict(code=FIRST, qty=sum(p["qty"] for p in lots), cost=paid, lots=lots)
            received = total = 0
            while position:
                qty = rng.randint(1, position["qty"] // 100) * 100
                price, fees = rng.randint(110, 120000), rng.randint(501, 1307)
                copy = deepcopy(position)
                after, entries, cost, pnl = lots50.sell(position, qty, price, fees, "2026-12-15")
                self.assertEqual(copy, position)
                self.assertEqual(sum(r["qty"] for r in entries), qty)
                self.assertEqual(sum(r["fees"] for r in entries), fees)
                self.assertEqual(cost + (after or {}).get("cost", 0), position["cost"])
                self.assertEqual(entries[0]["decision"], position["lots"][0]["decision"])
                received += qty * price - fees
                total += pnl
                position = after
            self.assertEqual(total, received - paid)


class Staged(unittest.TestCase):
    when = impact.HoldingStill.when
    close = impact.HoldingStill.close
    export = impact.HoldingStill.export

    def setUp(self):
        self.s = paper50.new({"rebalance": 1, "slots": 1}, {}, at())
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        audit50.setup(self.db)
        self.prev = 10

    def execute(self, hms, amount, qty=0, *, proposal=10, fill=10, code=FIRST, blocked=()):
        s = self.s
        t = self.when(hms)
        tick = packet(s, t, code, price=proposal, prev=self.prev)
        msg = order("sell" if qty else "buy", amount, qty, code)
        tick_copy = deepcopy(tick)
        data = decision_protocol.parse(dump(msg), "decide", tick)
        before = len(s["book"]["trades"])
        s["serial"] += 1
        paper50.accept(s, data, tick, t + timedelta(seconds=4), sources={code: "腾讯证券"})
        final = t + timedelta(seconds=12)
        paper50.mark(
            s,
            final,
            [quote(final, code, price=fill, prev=self.prev), quote(final, INDEX)],
            blocked=blocked,
        )
        self.assertEqual(tick_copy, tick)
        self.assertFalse(s["pending"])
        self.reconcile()
        return s["book"]["trades"][-1] if len(s["book"]["trades"]) > before else None

    def reconcile(self):
        book = self.s["book"]
        cash = 10000000 + sum(t["cashFlow"] for t in book["trades"])
        self.assertEqual(book["cash"], cash)
        self.assertGreaterEqual(cash, 0)
        for holding in book["holdings"].values():
            self.assertEqual(sum(batch["qty"] for batch in holding["lots"]), holding["qty"])
            self.assertEqual(sum(batch["cost"] for batch in holding["lots"]), holding["cost"])
        value = paper50.summary(self.s)
        self.assertEqual(value["equity"] - 10000000, value["floating"] + value["realized"])
        self.assertEqual(sum(p["net"] for p in holding50.summarize(self.s)), value["pnl"])

    def test_even_balanced_corruption_cannot_overwrite_a_saved_book(self):
        self.execute("09:36:10", 10100)
        self.execute("09:45:10", 5100)
        self.close(10)
        self.execute("10:05:00", 0, 1100)
        audit50.save(self.db, self.s)
        persisted = audit50.read(self.db)
        for error in ("fees", "decision", "price", "qty", "sale", "order", "missing"):
            state = deepcopy(persisted)
            book = state["book"]
            position = book["holdings"][FIRST]
            parts = book["trades"][-1]["allocations"]
            if error == "fees":
                parts[0]["fees"] += 1
                parts[1]["fees"] -= 1
            elif error == "sale":
                parts[0]["pnl"] += 1
            elif error == "order":
                parts.reverse()
            elif error == "missing":
                position["lots"][0].pop("decision")
            else:
                position["lots"][0][error] += 1
                if error == "qty":
                    position["qty"] += 1
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, "批次"):
                audit50.save(self.db, state)
            self.assertEqual(audit50.read(self.db), persisted)

    def test_only_existing_names_can_be_increased_at_capacity(self):
        original = self.execute("09:36:10", 10100)
        self.assertEqual(original["qty"], 1000)
        self.assertEqual(original["sellableAfter"], 0)
        self.assertEqual(self.execute("09:47:00", 4500)["qty"], 400)
        self.assertIsNone(self.execute("10:06:00", 4300, code=LAST))
        self.assertIn("仓位上限", self.s["message"])
        self.assertIsNone(self.execute("10:18:00", 0, 100))
        self.assertIn("T+1", self.s["message"])
        self.assertIsNone(self.execute("10:45:00", 3200, blocked=[FIRST]))
        self.assertIn("黑名单", self.s["message"])
        self.assertIsNone(self.execute("11:00:00", 16000))
        self.assertIn("剩余额度", self.s["message"])
        self.assertEqual(self.s["today"]["rejected"], 4)

    def test_new_price_on_the_fill_tick_can_block_an_addition(self):
        self.execute("09:36:10", 10100)
        before = deepcopy(self.s["book"])
        p = packet(self.s, self.when("09:47:00"), price=10)
        cap = p["positions"][FIRST]["extraYuan"]
        self.assertLess(cap, 20000)
        self.assertIsNone(self.execute("09:50:00", cap, fill=10.14))
        self.assertIn("剩余额度", self.s["message"])
        self.assertEqual(before["cash"], self.s["book"]["cash"])
        self.assertEqual(before["trades"], self.s["book"]["trades"])
        next_packet = packet(self.s, self.when("10:00:00"), price=10.14)
        self.assertEqual(next_packet["positions"][FIRST]["extraYuan"], 19860)
        self.assertEqual(next_packet["previous"]["orders"][0]["result"], "追加额度不足")

    def test_add_then_sell_t1_through_five_closes_export_and_reload(self):
        a = self.execute("09:35:00", 10100)
        b = self.execute("10:00:00", 6100)
        day1 = self.close(10)
        self.assertEqual(day1["count"], 2)
        day2 = self.when("09:39:00")
        self.assertEqual(packet(self.s, day2)["positions"][FIRST]["sellableQty"], 1600)
        c = self.execute("09:40:00", 5100)
        self.assertEqual(c["afterQty"], 2100)
        self.assertEqual(c["sellableAfter"], 1600)
        data = packet(self.s, self.when("09:50:00"))
        self.assertEqual(data["positions"][FIRST]["sellableQty"], 1600)
        self.assertIn("minBuy", data["rows"][0])
        self.assertNotIn("lots", dump(data))
        self.assertIsNone(self.execute("10:00:00", 0, 1700))
        self.assertIn(lots50.UNAVAILABLE, self.s["message"])
        self.assertIsNone(self.execute("10:12:00", 0, 101))
        self.assertIn(lots50.INVALID, self.s["message"])
        d = self.execute("10:20:00", 0, 300, proposal=10.5, fill=10.52)
        e = self.execute("10:30:00", 0, 900, proposal=10.6, fill=10.55)
        self.assertEqual(d["beforeQty"], 2100)
        self.assertEqual(d["afterQty"], 1800)
        self.assertEqual(e["sellableAfter"], 400)
        parts = e["allocations"]
        self.assertEqual([p["decision"] for p in parts], [a["decision"], b["decision"]])
        self.assertEqual([p["qty"] for p in parts], [700, 200])
        self.assertEqual(sum(p["fees"] for p in parts), e["fees"])
        self.assertEqual(d["invested"] + parts[0]["cost"], -a["cashFlow"])
        self.assertEqual(d["allocations"][0]["path"]["last"]["time"], d["time"])
        self.assertEqual(parts[-1]["path"]["last"]["time"], e["time"])
        prev = packet(self.s, self.when("10:45:00"))["previous"]
        self.assertEqual(prev["orders"][0]["sellQty"], 900)
        final = self.execute("11:02:00", 0, 400, proposal=10.28, fill=10.27)
        self.assertEqual(final["sellableAfter"], 0)
        self.assertEqual(final["invested"] + parts[1]["cost"], -b["cashFlow"])
        self.assertIsNone(self.execute("13:10:00", 0, 100))
        self.assertIn("T+1", self.s["message"])
        two = self.close(10.38)
        self.assertEqual(two["count"], 4)
        self.assertFalse(two["issue"])
        self.assertEqual(sum(p["net"] for p in two["rows"]), two["net"])
        paper50.control(self.s, "pause", self.when("09:33:00"))
        audit50.save(self.db, self.s)
        self.s = audit50.read(self.db, self.s["id"])
        self.assertEqual(json.loads(dump(self.s)), self.s)
        paper50.control(self.s, "resume", self.when("09:34:00"))
        self.assertEqual(self.s["book"]["holdings"][FIRST]["cost"], -c["cashFlow"])
        full = self.execute("09:50:00", 0, 500, proposal=10.15, fill=10.15)
        self.assertEqual(full["invested"], -c["cashFlow"])
        self.assertFalse(self.s["book"]["holdings"])
        self.close(10.26)
        self.execute("09:50:00", 5100, proposal=10.22, fill=10.2)
        self.close(10.3)
        self.execute("09:50:00", 0, 200, proposal=10.1, fill=10.1)
        self.close(10.12)
        self.reconcile()
        w = self.s["weekly"]
        self.assertEqual(w["result"]["exits"], 5)
        self.assertEqual(w["days"], 5)
        self.assertTrue(all(p["gap"] is None and not p["best"] for p in w["paths"] if p.get("split")))
        self.assertEqual(sum(p["pnl"] for p in w["attribution"]), w["result"]["pnl"])
        text = self.export()
        for label in ("分批调仓", "卖出 900 股", "本次分摊", "期末持仓"):
            self.assertIn(label, text)
