"""Order-independent handling of repeated provider records, through to order simulation."""

import itertools
import json
import sqlite3
import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from radar.ai import cloud_engine as paper50
from radar.ai import cloud_policy
from radar.ai import market_inputs as scout50
from radar.base import quote_fields, timing
from radar.base.data_access import ReadAccess
from radar.market import quote_decoders
from radar.market import quotes as feeds
from radar.market import snapshots as market50
from tests.support.opening_samples461 import at, wire
from tests.unit.test_cloud50 import FIRST, accept

CODE = "600519"
SYM = "sh" + CODE
AT = "10:05:07"
NEW = "10:05:08"
NOW = at("10:05:10")
STAMP = str(at(AT))


def row(clock=AT, price="10.30", *, sina=False, symbol=SYM, prev="10.20", **options):
    return wire(
        symbol,
        clock,
        matched=True,
        price=price,
        prev=prev,
        volume="2100" if sina else "21",
        sina=sina,
        **options,
    )


def east(clock, price=10.30):
    return dict(
        f12=CODE,
        f13=1,
        f14="测试",
        f2=price,
        f18=10.2,
        f15=10.4,
        f16=10.1,
        f17=10.2,
        f5=21,
        f6=21630,
        f124=int(at(clock).replace(tzinfo=feeds.CST).timestamp()),
    )


def page(records, source):
    if source == 2:
        body = json.dumps(dict(rc=0, data=dict(diff=records)))
        with patch.object(feeds, "get_text", return_value=body):
            return feeds._east_quotes([SYM], batch=True)
    return quote_decoders.parse_quotes("".join(records), [SYM], source)


def ladder(clock, *, quantity="20", pe="13", with_depth=True):
    fields = row(clock).split('"')[1].split("~")
    fields.extend(["0"] * 15)
    fields[38:40] = ["1.71", pe]
    for i in range(5):
        for direction in (-1, 1):
            pos = (9 if direction == -1 else 19) + i * 2
            fields[pos] = f"{10.3 + direction * (i + 1) / 100:.2f}" if with_depth else "0"
            fields[pos + 1] = quantity if with_depth else "0"
    return f'v_{SYM}="{"~".join(fields)}";'


class PriceIntegrity(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(feeds.sources17, "_paused", {}))
        self.enterContext(patch.object(feeds.sources17, "_record"))

    def test_three_providers_and_all_orders(self):
        for source in (0, 1, 2):

            def record(clock, value="10.30"):
                return east(clock, float(value)) if source == 2 else row(clock, value, sina=source)

            old = record("10:05:06")
            current = record(AT)
            different = record(AT, "10.20")
            latest = record(NEW, "10.31")
            for sequence in itertools.permutations([old, current, current]):
                got = page(sequence, source)
                self.assertFalse(got.conflicts)
                self.assertEqual(got[SYM]["time"], STAMP)
            for extra in ([old], [old, latest]):
                for sequence in itertools.permutations([current, different, *extra]):
                    got = page(sequence, source)
                    self.assertEqual(got.conflicts, {(SYM, STAMP)})
                    if latest in sequence:
                        self.assertEqual(got[SYM]["price"], 10.31)
                    else:
                        self.assertFalse(got)
                        self.assertFalse(got.books)
            self.assertFalse(page([current, different, current], source))

    def test_volume_prev_and_empty_conflicts_are_not_confirmations(self):
        for source in (0, 1):
            first = row(sina=source)
            for other in (
                row(sina=source, prev="10.21"),
                wire(SYM, AT, matched=True, volume="18", sina=source),
                wire(SYM, AT, price="10.20", sina=source),
            ):
                for pair in ((first, other), (other, first)):
                    got = page(pair, source)
                    self.assertFalse(got)
                    self.assertFalse(got.books)
                    self.assertFalse(got.no_trades)
                    self.assertEqual(got.conflicts, {(SYM, STAMP)})
            latest = wire(SYM, NEW, price="10.20", sina=source)
            for records in ((first, latest), (latest, first)):
                got = page(records, source)
                self.assertIn(SYM, got.no_trades)
                self.assertNotIn(SYM, got)

    def test_extensions_cannot_migrate_from_a_different_tick_or_book(self):
        base = ladder(AT)
        for other in (ladder(NEW, pe="", with_depth=False), row(NEW)):
            for pair in ((base, other), (other, base)):
                got = page(pair, 0)
                self.assertEqual(got[SYM]["time"], str(at(NEW)))
                self.assertNotIn("peHint", got[SYM])
                self.assertFalse(quote_decoders.order_book(*got.books[SYM]))
        for records in itertools.permutations((base, base, ladder(AT, quantity="21"))):
            got = page(records, 0)
            self.assertNotIn(SYM, got.books)
            self.assertEqual(got[SYM]["peHint"], 13)
        for records in itertools.permutations((base, base, ladder(AT, pe="20"))):
            got = page(records, 0)
            self.assertNotIn("peHint", got[SYM])
            self.assertEqual(got[SYM]["turnoverPct"], 1.71)
            self.assertEqual(quote_decoders.order_book(*got.books[SYM])["asks"][0]["qty"], 2000)

    def test_fallback_cannot_restore_the_bad_timestamp(self):
        conflict = row() + row(price="10.21")
        for clock in ("10:05:06", AT, NEW):
            reports = set()
            other = row(symbol="sz002463")
            with (
                patch.object(feeds, "providers", return_value=[0, 1]),
                patch.object(feeds, "get_text", side_effect=[conflict + other, row(clock, sina=True)]),
                patch.object(feeds, "now", return_value=NOW),
            ):
                quotes = feeds.fetch_quotes([CODE, "002463"], conflicts=reports)
            self.assertEqual(reports, {(CODE, STAMP)})
            self.assertEqual(
                {r["code"] for r in quotes}, {"002463", CODE} if clock == NEW else {"002463"}
            )
        with (
            patch.object(feeds, "providers", return_value=[0]),
            patch.object(feeds, "get_text", return_value=conflict),
            patch.object(feeds, "now", return_value=NOW),
            self.assertRaisesRegex(feeds.FeedError, "同一时刻"),
        ):
            feeds.fetch_quotes([CODE])

    def test_stale_and_empty_carry_are_removed_when_another_provider_contradicts(self):
        for prior in (row("09:45:00"), wire(SYM, AT, price="10.20")):
            conflict = row(sina=True) + row(price="10.25", sina=True)
            reports, empty = set(), {}
            with (
                patch.object(feeds, "providers", return_value=[0, 1]),
                patch.object(feeds, "get_text", side_effect=[prior, conflict]),
                patch.object(feeds, "now", return_value=NOW),
            ):
                output = feeds.fetch_quotes([CODE], conflicts=reports, no_trades=empty)
            self.assertEqual(reports, {(CODE, STAMP)})
            self.assertFalse(empty)
            self.assertFalse(output)

    def test_contradictory_indicative_values_do_not_hide_last_close(self):
        preview = {}
        indicative = wire(SYM) + wire(SYM, bid="10.27", ask="10.27")
        yesterday = row("15:00:00", sina=True).replace("2026-12-14", "2026-12-11")
        with (
            patch.object(feeds, "providers", return_value=[0, 1]),
            patch.object(feeds, "get_text", side_effect=[indicative, yesterday + wire(SYM, sina=True)]),
            patch.object(feeds, "now", return_value=at("09:19:30")),
        ):
            got = feeds.fetch_quotes([CODE], preview=preview)
        self.assertEqual(got[0]["time"], "2026-12-11 15:00:00")
        self.assertFalse(preview)

    def test_market_retry_and_preview_agree_on_conflicts(self):
        names = {CODE: "主样本", **{f"0000{i:02d}": "样本" for i in range(1, 10)}}
        listing = dict(names=names, source="样本", day="2026-12-14")
        clean = "".join(row(symbol=quote_fields.symbol(c)) for c in names if c != CODE)
        conflict = row() + row(price="10.22")
        for clock in ("10:05:06", AT, NEW):
            changes = []
            with (
                patch.object(feeds, "providers", return_value=[0]),
                patch.object(feeds, "get_text", side_effect=[clean + conflict, row(clock)]) as get,
                patch.object(feeds, "now", return_value=NOW),
                patch.object(timing, "now", return_value=NOW),
            ):
                snapshot = market50.fetch(
                    listing, Event(), preview=lambda k, d: changes.append(d), spacing=0
                )
            self.assertEqual(get.call_count, 2)
            self.assertIn(CODE, changes[0])
            self.assertIsNone(changes[0][CODE])
            self.assertEqual(snapshot["checkup"]["conflicts"], int(clock != NEW))
            self.assertEqual(CODE in snapshot["quotes"], clock == NEW)
            self.assertEqual(changes[-1][CODE], snapshot["quotes"].get(CODE))

    def test_contradiction_of_ai_input_cancels_pending_before_next_mark(self):
        sym = quote_fields.symbol(FIRST)
        t = at(AT)
        raw = row(symbol=sym, price="10.00", prev="10.00")
        disputed = raw + row(symbol=sym, price="10.03", prev="10.00")
        clean = wire(sym, NEW, matched=True, volume="21000", price="10.01", prev="10.00").replace(
            "21630", "21021000"
        )
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE watch (code,group_name)")
        core = SimpleNamespace(db=ReadAccess(db), q={})
        for body in (disputed, disputed + clean, clean + disputed, clean):
            s = paper50.new({}, {}, t)
            accept(s, t)
            self.assertEqual(len(s["pending"]), 1)
            with (
                patch.object(feeds, "providers", return_value=[0]),
                patch.object(feeds, "get_text", return_value=body),
                patch.object(feeds, "now", return_value=NOW),
                patch.object(cloud_policy.trading_events, "trading_halts", return_value={}),
                patch.object(cloud_policy.dossier50, "price_conflict", return_value=False),
            ):
                ticks = scout50.quotes([FIRST], Event(), None)
                accepted, conflicts = cloud_policy.account_quotes(core, s, ticks, NOW)
            self.assertEqual(FIRST in accepted, clean in body)
            self.assertEqual((FIRST, STAMP) in conflicts, disputed in body)
            self.assertFalse(s["pending"])
            self.assertEqual(len(s["book"]["trades"]), int(body == clean))
            if body != clean:
                self.assertIn("同秒冲突", s["message"])
