"""Fixed checksums for economic outcomes, independent of market history or app state."""

from datetime import date
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from radar.base import sessions as trading
from radar.market import execution as execution16
from radar.market import snapshots as market50
from radar.research import price_tape as tape64
from radar.research import replay as replay64
from radar.research import selection as recommend50

CODE = "600000"
COSTS = dict(execution16.DEFAULT_COSTS)


def dates(n=48, first="2024-01-02"):
    session = date.fromisoformat(first)
    result = []
    for _ in range(n):
        result.append(session.isoformat())
        session = trading.next_session(session)
    return result


def bar(day, price=10, **more):
    return (
        dict(
            date=day,
            open=price,
            high=price,
            low=price,
            close=price,
            volume=80_000_000,
            amount=price * 80_000_000,
            name="样本",
        )
        | more
    )


def tape(*values, events=None, suspect=(), code=CODE):
    days = dates(len(values))
    series = tape64.Tape(code, days)
    for i, v in enumerate(values):
        if v == "停":
            series.halt(i)
        elif isinstance(v, dict):
            series.put(i, bar(days[i]) | v)
        elif v is not None:
            series.put(i, bar(days[i], v))
    series.prepare(events or {}, set(suspect))
    return series


def order(*values, costs=None, **kwargs):
    return replay64.outcomes(tape(*values, **kwargs), 0, (1,), costs or COSTS)[1]


class Trades(TestCase):
    def test_fen_hand_computation_and_cash_for_an_unfilled_order(self):
        with patch.object(execution16, "match", wraps=execution16.match) as execute:
            done = order(10, 10, 10.5)
        self.assertEqual([c.args[1] for c in execute.call_args_list], ["buy", "sell"])
        # 1,900 shares, pay 19,019 + 5.19, receive 19,931 - 15.17, unused cash uninvested.
        self.assertEqual(
            (done.state, done.qty, done.gross, done.net, done.end), ("closed", 1900, 95000, 89164, 2)
        )
        self.assertEqual((done.buy["cashFlow"], done.sell["cashFlow"]), (-19024.19, 19915.83))
        self.assertEqual((done.buy["fees"], done.sell["fees"]), (5.19, 15.17))
        self.assertEqual(order(10, 10, 10.5, costs=dict.fromkeys(COSTS, 0)).net, 100000)
        for prices, why in (((10, 11, 11), "涨停"), ((10, "停", 10), "停牌"), ((300, 300, 300), "不足")):
            r = order(*prices)
            self.assertEqual((r.state, r.qty, r.net, r.gross, r.end), ("rejected", 0, 0, 0, 2))
            self.assertIn(why, r.reason)

    def test_sell_delay_halt_and_incomplete_horizon(self):
        r = order(10, 10, 9, 9.4)
        self.assertEqual(
            (r.state, r.end, r.gross, r.net, r.sell["fees"]), ("closed", 3, -114000, -117830, 14.11)
        )
        r = order(10, 10, "停", "停", 10.5)
        self.assertEqual((r.state, r.end, r.gross, r.net), ("closed", 4, 95000, 89164))
        for values in ((10, 10), (10, 10, 9), (10, 10, "停", "停")):
            self.assertEqual(order(*values).state, "pending")
        still = order(10, 10, *(["停"] * 6), 10.5)
        self.assertEqual(
            (still.state, still.end, still.gross, still.net, still.sell), ("marked", 7, 0, -2419, None)
        )
        self.assertEqual(order(10, 10, *(["停"] * 5), 10.5).net, 89164)
        self.assertEqual(order(10, 10, 9, 8.1, 7.29, 6.56, 5.9, 5.31).net, -893519)

    def test_rights_registration_and_unverified_actions(self):
        action = dict(code=CODE, ex=dates()[2], cash=1, bonus=0, transfer=0, listed="")
        r = order(10, 10, 9.9, events={2: action})
        # 190 yuan cash entitlement cancels price gap. Ex-price 9.90, 14.60 exit fees.
        self.assertEqual((r.state, r.gross, r.net, r.sell["fees"]), ("closed", 0, -3879, 14.6))
        bonus = dict(action, cash=0, bonus=10, listed=dates()[3])
        r = order(10, 10, 5, 5.2, events={2: bonus})
        self.assertEqual((r.state, r.end, r.qty, r.gross), ("closed", 3, 3800, 76000))
        self.assertEqual(order(10, 9.9, 9.9, events={1: action}).gross, 0)
        self.assertEqual(order(10, 10, 9.9, suspect=(2,)).state, "rights")
        self.assertEqual(order(10, 10, {"exRight": True}).state, "rights")
        self.assertEqual(order(10, 10, {"prev": 9.8}).state, "rights")
        self.assertEqual(order(10, 10, 5).state, "rights")

    def test_missing_data_never_masquerades_as_a_halt_or_zero(self):
        for values in (
            (10, None, 10),
            (10, 10, None),
            (10, 10, {"volume": 0}),
            (10, 10, {"finalized": False}),
        ):
            r = order(*values)
            self.assertEqual(r.state, "gap")
            self.assertIsNone(r.net)
        series = tape(10, 10, 10, 10, None, 10, 10, 10)
        items = replay64.outcomes(series, 0, (1, 3, 5), COSTS)
        self.assertEqual([row.state for row in items.values()], ["closed", "gap", "gap"])
        other = order(10, 10, 10.5, code="688001")
        self.assertEqual(other.qty, 1997)
        self.assertFalse(
            execution16.match(
                CODE, "sell", dates()[3], bar(dates()[3]), bar(dates()[1]), qty=100, available=100
            )["ok"]
        )

    def test_measured_turnover_gate(self):
        historical = tape64.CALIBRATION
        self.assertTrue(tape64.acceptable(historical))
        for bad in (dict(n=99), dict(median=2.01), dict(p95=5.01)):
            self.assertFalse(tape64.acceptable(historical | bad))
        self.assertEqual(tape64.estimate(bar("2023-01-03", 10, high=11, low=9, amount=0)), 800_000_000)
        self.assertEqual(tape64.calibrate([bar("2022-01-04", 10)] * 102)["p95"], 0.0)


def sample(book, code=CODE):
    line = book.add(code)
    for i, d in enumerate(book.days):
        price = round(10 + 0.02 * i, 2) if i < 21 else 10.7
        line.put(i, bar(d, price, open=10.4 if i == 21 else price, low=price - 0.30, high=price + 0.01))
    line.prepare()
    return line


class Signals(TestCase):
    def test_only_frozen_rules_and_only_through_signal_day(self):
        book = tape64.Book(dates())
        example = sample(book)
        with (
            patch.object(recommend50, "universe", wraps=recommend50.universe) as u,
            patch.object(recommend50, "select", wraps=recommend50.select) as s,
        ):
            first = replay64.signals(book, 21, Event())
        self.assertEqual((u.call_count, s.call_count), (1, 1))
        self.assertEqual(s.call_args.args[2:], ({}, {}))
        self.assertEqual(first.picks, {"short": [CODE], "swing": [CODE]})
        self.assertEqual(first.eligible, [CODE])
        for i in range(22, len(book.days)):
            example.put(i, bar(book.days[i], 5.0))
        example.prepare()
        self.assertEqual(first, replay64.signals(book, 21, Event()))
        example.put(18, bar(book.days[18], 10.36, finalized=False))
        example.prepare()
        self.assertFalse(replay64.signals(book, 21, Event()).picks["swing"])

    def test_large_universe_bounds_temporary_scoring_without_changing_winners(self):
        book = tape64.Book(dates())
        # Mixed ties and missing series across several batch boundaries. The
        # latest eligible code wins on price, identical grades resolve by code.
        for i in reversed(range(1180)):
            line = sample(book, f"60{i:04d}")
            price = round(10.7 + 0.02 * (i % 8), 2) if i < 1179 else 10.96
            line.put(21, bar(book.days[21], price, open=10.4, low=10.33, high=price + 0.01))
            if i % 6 == 2:
                line.state[10] = tape64.INVALID
            line.prepare()
        choose = recommend50.select
        sizes = []

        def bounded(quotes, *args):
            sizes.append(len(quotes))
            return choose(quotes, *args)

        with (
            patch.object(recommend50, "universe", wraps=recommend50.universe) as universe,
            patch.object(recommend50, "select", side_effect=bounded),
        ):
            result = replay64.signals(book, 21, Event())
        eligible, _ = recommend50.universe(*universe.call_args.args)
        reference = choose(eligible, {c: replay64._series(book.stocks[c], 21) for c in eligible}, {}, {})
        self.assertEqual(result.eligible, sorted(eligible))
        self.assertEqual(len(eligible), 1180)
        for k in ("short", "swing"):
            self.assertEqual(result.picks[k], [row["code"] for row in reference[k]["picks"]])
        self.assertLessEqual(max(sizes), 512)
        self.assertGreater(len(sizes), 2)

    def test_scope_board_flags_clock_and_cutoff(self):
        book = tape64.Book(dates())
        a = sample(book)
        sample(book, "300001")
        sample(book, "688001")
        sample(book, market50.INDEX)
        book.blocked.add(CODE)
        self.assertFalse(replay64.signals(book, 21, Event()).eligible)
        book.blocked.clear()
        a.put(21, bar(book.days[21], 10.7, amount=0))
        a.prepare()
        self.assertEqual(replay64.signals(book, 21, Event()).estimated, 1)
        book.calibration = dict(tape64.CALIBRATION, n=1)
        self.assertFalse(replay64.signals(book, 21, Event()).eligible)
        book.calibration = dict(tape64.CALIBRATION, through=book.days[22])
        self.assertFalse(replay64.signals(book, 21, Event()).eligible)
        a.put(21, bar(book.days[21], 10.7, name="*ST 样本"))
        a.prepare()
        self.assertFalse(replay64.signals(book, 21, Event()).eligible)
        stop = Event()
        stop.set()
        with self.assertRaises(InterruptedError):
            replay64.signals(book, 21, stop)
