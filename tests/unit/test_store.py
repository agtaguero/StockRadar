import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from radar.market.store import Store

CODE = "000001"
START = datetime(2025, 3, 7, 10)


def tick(price=10, seconds=0, **changes):
    return {
        "code": CODE,
        "name": "示例",
        "price": price,
        "prev": 10,
        "time": str(START + timedelta(seconds=seconds)),
        "open": 10,
        "low": min(price, 10),
        "high": max(price, 10),
        "volume": 100,
        "amount": 1000,
        "source": "测试",
        **changes,
    }


def bar(day, close):
    return dict(date=day, open=close, high=close, low=close, close=close, volume=100)


class StoreTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "mode", "test.sqlite")
        self.db = Store(self.path)

    def tearDown(self):
        self.db.close()

    def reopen(self):
        self.db.close()
        self.db = Store(self.path)

    def test_lightweight_quote_scope_preserves_priority_and_exclusions(self):
        self.db.position("000002", 10, 100)
        self.db.watch("600000", "黑名单")
        self.db.watch("000004", "自选")
        self.db.watch("000002", "自选")
        self.db.rule("000003", "above", 9, 30)
        self.db.rule("000005", "below", 10, 30)
        with self.db.connection as db:
            db.execute("UPDATE rules SET enabled=0 WHERE code='000005'")
        subscriptions = [
            dict(code="000001", enabled=True),
            dict(code="000002"),
            dict(code="000005", enabled=False),
        ]
        codes, blocked = self.db.quote_codes(subscriptions)
        self.assertEqual(codes, ["000002", "000001", "000003", "000004"])
        self.assertEqual(blocked, {"600000"})

    def test_pending_reviews_match_archived_returns_including_provisional_slots(self):
        with self.db.connection as db:
            for code in ["000001", "000002", "000003", "000004"]:
                for style in ("短线", "波段"):
                    db.execute(
                        "INSERT INTO records VALUES(?,?,?,?,?,?)",
                        (code, "2025-04-01", style, "测试", 10, '{"strategy":"demo","score":75}'),
                    )
                count = {"000001": 21, "000002": 19, "000003": 22, "000004": 0}[code]
                for day in range(2, count + 2):
                    provisional = code == "000001" and day == 3 or code == "000003" and day == 22
                    db.execute(
                        "INSERT INTO bars(code,date,close,data,finalized) VALUES(?,?,?,?,?)",
                        (code, f"2025-04-{day:02d}", 10, "{}", int(not provisional)),
                    )
        expected = list(
            dict.fromkeys(r["code"] for r in self.db.snapshot()["records"] if r["returns"]["20"] is None)
        )
        self.assertEqual(expected, ["000004", "000002", "000001"])
        self.assertEqual(self.db.pending_reviews(), expected)

    def test_cache_uses_newest_dated_quote(self):
        self.db.save_quotes([tick(8, time=""), tick(9, time="")])
        self.assertEqual(self.db.quotes(), [tick(9, time="")])
        latest = tick(10.5, 3, sector="银行")
        self.db.save_quotes([tick(), latest, tick(12, 3), tick(13, 2), tick(14, time="")])
        self.reopen()
        self.assertEqual(self.db.quotes(), [latest])

    def test_bars_merge_by_date_with_separate_symbols(self):
        first, second = bar("2025-03-07", 9), bar("2025-03-10", 10)
        self.db.save_bars(CODE, [second, first])
        self.db.save_bars("600519", [second])
        revised = dict(second, close=11, high=11, amount=1234)
        self.db.save_bars(CODE, [revised])
        self.assertEqual(self.db.bars(CODE), [first, revised])
        self.assertEqual(self.db.bars("600519"), [second])

    def test_bar_limits_and_confirmed_history_do_not_count_intraday_data(self):
        first, second = bar("2025-03-07", 9), bar("2025-03-10", 10)
        live = dict(bar("2025-03-11", 11), finalized=False)
        self.db.save_bars(CODE, [second, live, first])
        self.db.save_bars("600519", [live])
        self.assertEqual(self.db.bars(CODE, 2), [second, live])
        self.assertEqual(self.db.bars(CODE, 0), [])
        self.assertEqual(self.db.bars("600519", 2), [live])
        for invalid in (-1, 1.5, True, 2**63):
            with self.assertRaises(ValueError):
                self.db.bars(CODE, invalid)
        self.assertEqual(self.db.history_info(), {CODE: (2, second["date"]), "600519": (0, "")})
        closed = bar(live["date"], 12)
        self.db.save_bars(CODE, [closed, live])
        self.reopen()
        self.assertEqual(self.db.bars(CODE, 1), [closed])
        self.assertEqual(self.db.history_info()[CODE], (3, closed["date"]))

    def test_bar_batch_rolls_back_if_confirmation_fails(self):
        live = dict(bar("2025-03-10", 10), finalized=False)
        self.db.save_bars(CODE, [live])
        with self.assertRaises(ValueError):
            self.db.save_bars(CODE, [bar(live["date"], 11), dict(live, high=float("nan"))])
        self.reopen()
        self.assertEqual(self.db.bars(CODE), [live])

    def test_watch_positions_and_settings(self):
        self.db.watch(CODE, "银行")
        self.db.watch(CODE, "观察", "关注'年报'")
        self.db.position(CODE, 10, 300)
        self.db.position(CODE, 11.23, 200)
        self.db.configure({"style": "短线", "notes": ["一", "二"], "notifications": False})
        self.db.configure({"style": "趋势"})
        self.reopen()
        self.assertEqual(
            self.db.settings(), {"style": "趋势", "notes": ["一", "二"], "notifications": False}
        )
        self.assertEqual(self.db.snapshot()["watch"], [dict(code=CODE, group="观察", note="关注'年报'")])
        self.assertEqual(self.db.snapshot()["positions"], [dict(code=CODE, cost=11.23, qty=200)])
        self.db.watch(CODE, "")
        self.db.position(CODE, 0, 0)
        self.assertFalse(any(self.db.snapshot().values()))

    def test_configuration_batch_rolls_back_on_error(self):
        self.db.configure({"style": "短线"})
        with self.assertRaises(ValueError):
            self.db.configure({"style": "趋势", "bad": float("nan")})
        self.assertEqual(self.db.settings(), {"style": "短线"})

    def test_thresholds_are_inclusive_and_cooldown_uses_exchange_time(self):
        self.db.rule(CODE, "gain", 2)
        self.db.rule(CODE, "above", 10.2)
        self.db.rule(CODE, "loss", 2)
        self.db.rule(CODE, "below", 9.8)
        self.assertEqual(len(self.db.evaluate([tick(10.2), tick(10.2)])), 2)
        self.reopen()
        self.assertEqual(self.db.evaluate([tick(11, 1799)]), [])
        self.assertEqual(len(self.db.evaluate([tick(10.2, 1800)])), 2)
        self.assertEqual(len(self.db.evaluate([tick(9.8, 1801)])), 2)
        self.assertEqual(self.db.evaluate([tick(10.5, 1798)]), [])
        self.assertEqual(len(self.db.snapshot()["alerts"]), 6)
        self.db.read_all()
        self.reopen()
        self.assertTrue(all(a["read"] for a in self.db.snapshot()["alerts"]))

    def test_drawdown_tracks_peak_even_during_cooldown(self):
        self.db.rule(CODE, "drawdown", 5, cooldown=1, initial_price=10)
        self.reopen()
        self.assertEqual(len(self.db.evaluate([tick(9.5, 1)])), 1)
        self.assertFalse(self.db.evaluate([tick(11, 2), tick(10, 30)]))
        self.reopen()
        self.db.rule(CODE, "drawdown", 6, cooldown=1)
        self.assertEqual(len(self.db.evaluate([tick(10, 61)])), 1)

    def test_drawdown_does_not_seed_from_yesterday_or_undated_cache(self):
        for timestamp in ("", "2025-03-06 15:00:00"):
            with self.subTest(timestamp=timestamp):
                self.db.save_quotes([tick(10, time=timestamp)])
                self.db.rule(CODE, "drawdown", 5)
                self.assertFalse(self.db.evaluate([tick(9.40)]))
                self.reopen()
                self.assertEqual(len(self.db.evaluate([tick(8.93, 1)])), 1)
                self.db.delete_rule(self.db.snapshot()["rules"][0]["id"])

    def test_editing_drawdown_preserves_peak_cooldown_and_enabled_state(self):
        self.db.rule(CODE, "drawdown", 5, cooldown=1)
        self.assertEqual(len(self.db.evaluate([tick(10), tick(9, 1)])), 1)
        rule_id = self.db.snapshot()["rules"][0]["id"]
        self.db.toggle(rule_id, False)
        self.db.rule(CODE, "drawdown", 8, cooldown=1, rule_id=rule_id, initial_price=8)
        self.assertFalse(self.db.snapshot()["rules"][0]["enabled"])
        self.db.toggle(rule_id, True)
        self.assertFalse(self.db.evaluate([tick(9, 60)]))
        self.assertEqual(len(self.db.evaluate([tick(9, 61)])), 1)

    def test_drawdown_peak_spans_muted_ticks_and_resets_when_recreated(self):
        self.db.rule(CODE, "drawdown", 5)
        rule_id = self.db.snapshot()["rules"][0]["id"]
        self.db.toggle(rule_id, False)
        self.assertFalse(self.db.evaluate([tick(11), tick(10, 1)]))
        self.db.toggle(rule_id, True)
        self.assertEqual(len(self.db.evaluate([tick(10, 2)])), 1)
        self.db.delete_rule(rule_id)
        self.db.rule(CODE, "drawdown", 5)
        self.assertFalse(self.db.evaluate([tick(10, 3)]))

    def test_invalid_suspended_and_stale_ticks_do_not_fire(self):
        self.db.rule(CODE, "above", 9, 0)
        invalid = [
            tick(0),
            tick(float("nan")),
            tick(float("inf")),
            tick(volume=0),
            tick(prev=0),
            tick(time=""),
            tick(time="2025-02-29 11:00:00"),
            tick(time="2025-03-07 10:00+00"),
            tick(suspended=True),
        ]
        self.assertFalse(self.db.evaluate(invalid))
        self.assertFalse(self.db.evaluate([tick(8, 5)]))
        self.assertFalse(self.db.evaluate([tick(10, 4), tick(10, 5)]))
        alerts = self.db.evaluate([tick(10, 6)])
        self.assertEqual(len(alerts), 1)
        self.assertEqual(self.db.snapshot()["alerts"], alerts)
        self.assertFalse(alerts[0]["read"])
        self.reopen()
        self.assertFalse(self.db.evaluate([tick(10, 6)]))

    def test_invalid_rule_and_position_do_not_change_state(self):
        for kind, threshold, cooldown in [
            ("invalid", 1, 30),
            ("gain", -1, 30),
            ("below", 0, 1),
            ("loss", float("nan"), 30),
            ("drawdown", 4, -1),
        ]:
            with self.assertRaises(ValueError):
                self.db.rule(CODE, kind, threshold, cooldown)
        for cost, qty in [(0, 10), (1, -10), (1, 3.5), (float("inf"), 100)]:
            with self.assertRaises(ValueError):
                self.db.position(CODE, cost, qty)
        self.assertFalse(any(self.db.snapshot().values()))

    def test_rule_upsert_toggle_and_delete(self):
        self.db.rule(CODE, "gain", 1)
        rule_id = self.db.snapshot()["rules"][0]["id"]
        self.db.rule(CODE, "gain", 2, 10)
        self.db.toggle(rule_id, False)
        self.assertEqual(
            self.db.snapshot()["rules"],
            [dict(id=rule_id, code=CODE, kind="gain", value=2, cooldown=10, enabled=False)],
        )
        self.assertFalse(self.db.evaluate([tick(11)]))
        self.db.toggle(rule_id, True)
        self.assertEqual(len(self.db.evaluate([tick(11, 1)])), 1)
        self.db.delete_rule(rule_id)
        self.assertFalse(self.db.snapshot()["rules"])
        self.assertEqual(len(self.db.snapshot()["alerts"]), 1)

    def test_rule_type_change_replaces_original_and_restarts_monitoring(self):
        self.db.rule(CODE, "above", 10)
        self.assertEqual(len(self.db.evaluate([tick()])), 1)
        rule_id = self.db.snapshot()["rules"][0]["id"]
        self.db.rule(CODE, "below", 9, rule_id=rule_id)
        self.reopen()
        self.assertEqual(
            self.db.snapshot()["rules"],
            [dict(id=rule_id, code=CODE, kind="below", value=9, cooldown=30, enabled=True)],
        )
        self.assertFalse(self.db.evaluate([tick(11, 1)]))
        self.assertEqual(len(self.db.evaluate([tick(9, 2)])), 1)
        self.db.rule(CODE, "drawdown", 5, rule_id=rule_id, initial_price=10)
        self.assertEqual(len(self.db.evaluate([tick(9, 3)])), 1)

    def test_invalid_or_conflicting_edits_leave_both_rules_intact(self):
        self.db.rule(CODE, "above", 10)
        self.db.rule(CODE, "below", 9)
        before = self.db.snapshot()
        rule_id = before["rules"][0]["id"]
        with self.assertRaisesRegex(ValueError, "已有"):
            self.db.rule(CODE, "below", 8, rule_id=rule_id)
        with self.assertRaisesRegex(ValueError, "不匹配"):
            self.db.rule("600519", "loss", 3, rule_id=rule_id)
        for invalid in (0, -1, True, 1.0, "1", 999, 2**63):
            with self.assertRaisesRegex(ValueError, "规则"):
                self.db.rule(CODE, "gain", 1, rule_id=invalid)
        self.reopen()
        self.assertEqual(self.db.snapshot(), before)

    def test_alert_history_is_bounded_and_newest_first(self):
        self.db.rule(CODE, "above", 10, cooldown=0)
        fired = self.db.evaluate(tick(seconds=i) for i in range(201))
        self.assertEqual(len(fired), 201)
        self.assertEqual(self.db.snapshot()["alerts"], fired[:0:-1])

    def test_record_is_immutable_and_returns_count_saved_sessions(self):
        signal = dict(style="短线", strategy="突破", score=72, reasons=["放量", "均线"])
        self.db.record(tick(), signal)
        self.db.record(tick(9, 100), dict(signal, strategy="回调", score=55))
        self.db.record(tick(11, 200), dict(signal, style="趋势"))
        self.db.save_bars(CODE, [bar("2025-03-07", 8), bar("2025-03-10", 9.8)])
        self.db.save_bars("600519", [bar("2025-03-11", 999)])
        self.reopen()
        records = self.db.snapshot()["records"]
        self.assertEqual(len(records), 2)
        original = next(r for r in records if r["style"] == "短线")
        self.assertEqual(
            original,
            dict(
                code=CODE,
                date="2025-03-07",
                name="示例",
                style="短线",
                strategy="突破",
                score=72,
                price=10,
                signal=signal,
                returns={"1": -2, "3": None, "5": None, "10": None, "20": None},
            ),
        )
        days = [START.date() + timedelta(days=i) for i in range(4, 31)]
        self.db.save_bars(
            CODE,
            [
                bar(d.isoformat(), 10 + n / 10)
                for n, d in enumerate((d for d in days if d.weekday() < 5), start=2)
            ],
        )
        self.db.record(tick(11, 3 * 86400), signal)
        records = self.db.snapshot()["records"]
        self.assertEqual(records[0]["date"], "2025-03-10")
        self.assertEqual(records[-1]["returns"], {"1": -2, "3": 3, "5": 5, "10": 10, "20": 20})

    def test_review_waits_for_the_close_and_never_skips_pending_sessions(self):
        self.db.record(tick(), dict(style="短线", strategy="突破", score=82))
        self.assertNotIn("pending", self.db.snapshot()["records"][0])
        live = dict(bar("2025-03-10", 9), finalized=False)
        self.db.save_bars(CODE, [live])
        first = self.db.snapshot()["records"][0]
        self.assertEqual(first["pending"], ["1"])
        self.assertIsNone(first["returns"]["1"])
        self.db.save_bars(CODE, [bar("2025-03-11", 12), bar("2025-03-12", 13)])
        self.reopen()
        delayed = self.db.snapshot()["records"][0]
        self.assertEqual(delayed["pending"], ["1", "3"])
        self.assertTrue(all(value is None for value in delayed["returns"].values()))
        self.db.save_bars(CODE, [bar(live["date"], 11)])
        final = self.db.snapshot()["records"][0]
        self.assertNotIn("pending", final)
        self.assertEqual(final["returns"], {"1": 10, "3": 30, "5": None, "10": None, "20": None})

    def test_snapshot_shares_price_windows_without_sharing_mutable_results(self):
        for style in ("短线", "波段"):
            self.db.record(tick(), dict(style=style, strategy="示例", score=80))
        self.db.save_bars(CODE, [bar("2025-03-10", 11)])
        queries = []
        self.db.connection.set_trace_callback(queries.append)
        self.db.snapshot()["records"][0]["returns"]["1"] = None
        self.db.save_bars("600519", [bar("2025-03-10", 99)])
        self.db.save_bars(CODE, [bar("2025-03-10", 11), dict(bar("2025-03-10", 8), finalized=False)])
        self.assertEqual([r["returns"]["1"] for r in self.db.snapshot()["records"]], [10, 10])
        self.assertEqual(sum("FROM bars" in sql for sql in queries), 1)
        self.db.save_bars(CODE, [bar("2025-03-10", 12)])
        self.assertEqual([r["returns"]["1"] for r in self.db.snapshot()["records"]], [20, 20])
