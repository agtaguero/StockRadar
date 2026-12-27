"""Only retained virtual fills and the original decision samples may inform the next review."""

import sqlite3
import unittest
from copy import deepcopy
from datetime import timedelta

from radar.ai import audit as trade_audit
from radar.ai import (
    cloud_engine,
    decision_inputs,
    decision_protocol,
    fact_checks,
    position_evidence,
    report,
    research_chat,
)
from radar.market.snapshots import dump, stamp
from tests.unit import test_lots50
from tests.unit.test_cloud50 import FIRST, LAST, PRIVATE, SYMBOLS, accept, at, decision, packet, quote


class Thesis(unittest.TestCase):
    def setUp(self):
        self.t = at()
        self.s = cloud_engine.new({}, {}, self.t)
        self.s["serial"] = 1
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        trade_audit.setup(self.db)

    def purchase(self, code=FIRST):
        t = self.t
        extra = {code: dict(roe=12.2, reportDay="2026-09-30", reportPublished="2026-10-31")}
        data = decision_inputs.decision_message(self.s, {code: quote(t, code, note=PRIVATE)}, t, extra)
        msg = decision(code)
        msg["orders"][0].update(basis=["price", "pct", "roe"], why=PRIVATE, risk=PRIVATE)
        accept(self.s, t, msg=msg, data=data)
        now = t + timedelta(seconds=10)
        cloud_engine.mark(self.s, now, [quote(now, code)])
        self.assertEqual(len(self.s["book"]["trades"]), 1)
        return self.s["book"]["holdings"][code]

    def test_bought_evidence_is_distinct_and_cannot_replace_missing_current_data(self):
        lot = self.purchase()
        later = at(hms="09:47:00")
        cloud_engine.mark(self.s, at(hms="09:41:00"), [quote(at(hms="09:41:00"), price=10.8)])
        rows = cloud_engine.mark(self.s, later, [quote(later, price=10.26), quote(later, LAST)])
        before = deepcopy(self.s)
        p = decision_inputs.decision_message(self.s, rows, later, {})
        self.assertEqual(self.s, before)
        self.assertNotIn(PRIVATE, dump(p))
        self.assertNotIn("path", dump(p))
        self.assertNotIn("reason", dump(p))
        self.assertNotIn("heldPeak", p["rows"][1])
        self.assertEqual(len(p["entryChecks"]), 1)
        record = p["entryChecks"][0]
        self.assertEqual(record["lotCount"], 1)
        check = record["anchors"][0]
        self.assertEqual(check["remaining"], lot["qty"])
        self.assertEqual(check["fillYuan"], lot["price"] / 100)
        self.assertEqual(check["basis"][0]["value"], 10)
        self.assertEqual(
            check["basis"][2], dict(field="roe", value=12.2, asof="2026-09-30", published="2026-10-31")
        )
        row = p["rows"][0]
        self.assertEqual((row["heldPeak"], row["heldTrough"], row["fromHeldPeakPct"]), (10.8, 10, -5))
        self.assertEqual(row["heldPeakAt"], stamp(at(hms="09:41:00")))
        self.assertEqual(row["heldTroughAt"], check["opened"])
        self.assertNotIn("roe", row)
        item = position_evidence.compare(p, decision_protocol.DECISION_UNITS)[0]
        self.assertEqual(item["pairs"][0]["current"], 10.26)
        self.assertNotIn("current", item["pairs"][2])

        def parse(fields, why):
            msg = decision(FIRST, "sell", 0)
            msg["orders"][0].update(basis=fields, why=why)
            return decision_protocol.parse(dump(msg), "decide", p)["orders"][0]

        data = parse(["heldPeak", "fromHeldPeakPct"], "持仓采样高点10.80元，现价较持仓采样高点-5%")
        self.assertIn("未必可成交", data["evidence"][0]["reference"])
        self.assertEqual(data["evidence"][0]["asof"], row["heldPeakAt"])
        for fields, why in (
            (["price", "roe"], "买入时ROE可查"),
            (["price", "entryChecks"], "核对以前的依据"),
            (["price", "heldPeak"], "持仓采样高点10.79元"),
            (["price", "fromHeldPeakPct"], "现价较持仓采样高点为正"),
            (["price", "heldTrough"], "持仓采样低点9元"),
        ):
            with self.subTest(why=why), self.assertRaises(ValueError):
                parse(fields, why)
        self.assertNotIn("entryChecks", decision_protocol.SCOUT)
        self.assertIn("entryChecks", decision_protocol.DECIDE)

    def test_older_than_ten_fills_and_frozen_stale_missing_omitted(self):
        self.purchase()
        t = at(hms="10:00:00")
        # Test the transport allowlist independently of the ledger, which is verified separately.
        events = self.s["book"]["trades"]
        events += [dict(events[0], code=c, decision=i + 2) for i, c in enumerate(SYMBOLS[1:12])]
        events[0]["evidence"][0].update(label=PRIVATE, reference=PRIVATE, comparison=dict(note=PRIVATE))
        msg = packet(self.s, t)
        self.assertFalse(any(a["code"] == FIRST for a in msg["activity"]))
        self.assertEqual(msg["entryChecks"][0]["anchors"][0]["decision"], 1)
        self.assertNotIn(PRIVATE, dump(msg))
        self.assertNotIn("entryChecks", packet(self.s, t, code=LAST))
        for seconds in (-2, 121):
            ticks = {FIRST: quote(t - timedelta(seconds=seconds))}
            self.assertNotIn("entryChecks", decision_inputs.decision_message(self.s, ticks, t, {}))
        self.s["frozen"][FIRST] = PRIVATE
        p = packet(self.s, t)
        self.assertNotIn("entryChecks", p)
        self.assertNotIn(PRIVATE, dump(p))

    def test_unsupported_old_or_malformed_proofs_are_skipped_not_echoed(self):
        self.purchase()
        t = at(hms="10:00:00")
        trade = self.s["book"]["trades"][0]
        original = deepcopy(trade)
        for patch in (
            dict(field=PRIVATE),
            dict(value=PRIVATE),
            dict(value=True),
            dict(value=float("inf")),
            dict(value=19.22),
            dict(asof="2026-12-15"),
            dict(asof="2026-12-11"),
            dict(asof="2026-12-14 09:31:09"),
            dict(asof="2026-12-14 09:31:10+08:00"),
            dict(asof=PRIVATE),
        ):
            with self.subTest(patch=patch):
                trade["evidence"][0] = dict(original["evidence"][0], **patch)
                self.assertNotIn("entryChecks", packet(self.s, t))
        trade.update(deepcopy(original))
        trade["evidence"][-1]["published"] = "2026-12-15"
        self.assertNotIn("entryChecks", packet(self.s, t))
        trade.update(deepcopy(original))
        del trade["evidence"]
        self.assertNotIn("entryChecks", packet(self.s, t))

    def test_each_item_requires_its_original_time_basis(self):
        self.purchase()
        t = at(hms="10:00:00")
        trade = self.s["book"]["trades"][0]
        for field, right, wrong in (
            ("pct5", "2026-12-11", "2026-12-10"),
            ("flowWan", "2026-12-11", "2026-12-14"),
            ("pe", "2026-12-11", "2026-12-11 14:59:00"),
            ("roe", "2026-09-30", "2026-09-30 14:30:00"),
            ("notices7", "2026-12-14 09:00:00", "2026-12-11 15:35:00"),
            ("liveMainWan", "2026-12-14 09:31:01", "2026-12-14 09:30:10"),
            ("scanPrice", "2026-12-14 09:31:02", "2026-12-11 13:20:00"),
            ("heldPeak", "2026-12-11 14:58:00", "2026-12-11"),
        ):
            with self.subTest(field=field):
                fact = dict(field=field, value=2, asof=right, published="2026-10-31")
                trade["evidence"][-1] = fact
                record = packet(self.s, t)["entryChecks"][0]["anchors"][0]["basis"][-1]
                self.assertEqual(record["asof"], right)
                self.assertEqual("published" in record, field == "roe")
                fact["asof"] = wrong
                self.assertNotIn("entryChecks", packet(self.s, t))

    def test_old_broken_samples_neither_crash_nor_invent_a_range(self):
        pos = self.purchase()
        row = dict(price=10, heldPeak=11, heldPeakAt=stamp(self.t))
        fact = fact_checks.describe("heldPeak", "高点", row, {}, "decide", None)
        self.assertNotIn("reference", fact)
        for path in (None, {"high": None}, {"last": 1}, {}, []):
            with self.subTest(path=path):
                rows = [dict(code=FIRST, at=pos["asof"], price=10)]
                pos["path"] = path
                position_evidence.attach(
                    self.s, rows, decision_protocol.DECISION_UNITS, at(hms="09:32:00"), 120
                )
                self.assertNotIn("heldPeak", rows[0])

    def test_clipping_first_omits_whole_context_but_preserves_cash_and_quotes(self):
        self.purchase()
        t = at(hms="10:00:00")
        p = packet(self.s, t)
        before = deepcopy(p)
        p["padding"] = "x" * (65720 - len(dump(p)))
        out = decision_inputs._fit(p)
        self.assertIn("entryChecks", out["omitted"])
        self.assertNotIn("entryChecks", out)
        self.assertLessEqual(len(dump(out)), 65536)
        for key in ("rows", "cash", "positions"):
            self.assertEqual(before[key], out[key])

    def test_audit_pages_and_export_have_only_the_correct_original_pairs(self):
        s = self.s
        self.purchase(LAST)
        later = at(hms="10:00:00")
        ticks = cloud_engine.mark(s, later, [quote(later, c, price=10.2) for c in [*SYMBOLS[:27], LAST]])
        extra = {LAST: dict(roe=14.8, reportDay="2026-09-30", reportPublished="2026-12-10")}
        p = decision_inputs.decision_message(s, ticks, later, extra)
        s["serial"] = 2
        accept(s, later, msg=decision(LAST, "sell", 0), data=p)
        self.assertEqual(s["today"]["rejected"], 1)  # T+1 remains independent
        cloud_engine.control(s, "end", later + timedelta(seconds=40))
        trade_audit.save(self.db, s)

        def audit(number=2, page=1):
            return trade_audit.detail(self.db, dict(id=s["id"], number=number, page=page))

        self.assertEqual(audit(1)["entries"], [])
        first = audit()
        self.assertEqual(first["pages"], 2)
        self.assertNotIn(LAST, [x["code"] for x in first["item"]["request"]["rows"]])
        self.assertEqual(first["entries"], audit(page=2)["entries"])
        pair = first["entries"][0]["pairs"][2]
        self.assertEqual((pair["current"], pair["publication"]), (14.8, "2026-12-10"))
        self.assertEqual(pair["published"], "2026-10-31")
        text = research_chat.markdown(report.report(self.db, s["id"]))
        for label in ("回看买入判断 #1", "买入时 12.2", "本次 14.8", "2026-12-10"):
            self.assertIn(label, text)

    def test_fifo_extremes_start_at_oldest_remaining_buy(self):
        test = test_lots50.Staged()
        try:
            test.setUp()
            a = test.execute("09:35:00", 6100)
            spike = test.when("09:42:00")
            cloud_engine.mark(test.s, spike, [quote(spike, price=10.95)])
            b = test.execute("10:00:00", 6100)
            c = test.execute("10:20:00", 6100)

            def at_time(hms):
                now = test.when(hms)
                ticks = cloud_engine.mark(test.s, now, [quote(now)])
                return decision_inputs.decision_message(test.s, ticks, now, {})

            mid = at_time("10:31:00")
            self.assertEqual(mid["entryChecks"][0]["lotCount"], 3)
            self.assertEqual(
                [x["decision"] for x in mid["entryChecks"][0]["anchors"]], [a["decision"], c["decision"]]
            )
            self.assertEqual(mid["rows"][0]["heldPeak"], 10.95)
            test.close(10)
            test.execute("09:48:00", 0, a["qty"] + 100)
            out = at_time("09:58:00")
            record = out["entryChecks"][0]
            self.assertEqual(record["lotCount"], 2)
            self.assertEqual(record["anchors"][0]["decision"], b["decision"])
            self.assertEqual(record["anchors"][0]["remaining"], b["qty"] - 100)
            self.assertEqual(out["rows"][0]["heldPeak"], 10)
            self.assertNotIn("originalCost", dump(out))
            test.execute("10:02:00", 0, b["qty"] + c["qty"] - 100)
            self.assertNotIn("entryChecks", at_time("10:10:00"))
        finally:
            test.doCleanups()
