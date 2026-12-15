"""Maturity, no hindsight, independently verifiable prices, gaps and compressed history."""

import copy
import sqlite3
import unittest
from datetime import date, datetime
from threading import Event

from test_daily50 import P, S, quote

from radar import daily50, observations50, research50, track50, trading
from radar.market50 import INDEX

START = date(2024, 12, 31)


def following(start, count):
    for _ in range(count):
        start = trading.next_session(start)
        yield start


class Observations(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        daily50.setup(self.db)
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE bars(code TEXT,date TEXT,finalized INTEGER,data TEXT)""")

    def publish(
        self,
        day=START,
        price=10,
        prev=10,
        *,
        index=4000,
        previous=4000,
        extra=None,
        created=None,
        revision=0,
        picks=None,
        method=None,
    ):
        time = datetime.fromisoformat(f"{day} 15:10:00")
        data = {P: quote(P, 7, t=time, prev=7)}
        if price is not None:
            data[S] = quote(S, price, time, prev=prev, **(extra or {}))
        if index is not None:
            data[INDEX] = quote(INDEX, index, time, prev=previous)
        report = dict(
            day=str(day),
            created=created or str(time),
            series=revision,
            groups=dict(
                short=dict(
                    picks=picks
                    if picks is not None
                    else [dict(code=S, price=price)]
                    if day == START
                    else []
                )
            ),
            market=dict(n=len(data), indexes=[data[INDEX]] if index is not None else []),
        )
        if method is not None:
            report["method"] = method
        daily50.record(self.db, report, data)

    def view(self, revision=1):
        return daily50.page(self.db, dict(day=str(START), revision=revision))["report"]

    def pick(self):
        return self.view()["groups"]["short"]["picks"][0]

    def test_year_of_returns_first_revision_and_reduced_tape(self):
        self.publish()
        before = self.view()
        self.assertEqual(before["tracking"]["targets"][0]["day"], "2025-01-02")
        self.assertNotIn("follow", self.pick())
        for i, d in enumerate(following(START, 250), 1):
            self.publish(
                d,
                round(10 + i * 0.01, 2),
                round(10 + (i - 1) * 0.01, 2),
                index=4000 + i,
                previous=3999 + i,
            )
        p = self.pick()
        self.assertEqual([r["n"] for r in p["windows"]], [1, 5, 20, 60, 120, 250])
        self.assertEqual([r["change"] for r in p["windows"]], [0.1, 0.5, 2, 6, 12, 25])
        self.assertEqual(p["windows"][-1]["excess"], 18.75)
        self.assertEqual(p["windows"][-1]["source"], "腾讯证券")
        self.assertEqual(self.view()["created"], before["created"])
        self.assertIn("follow", self.pick())
        self.assertNotIn(
            "follow", self.db.execute("SELECT body FROM closes50 ORDER BY day LIMIT 1").fetchone()[0]
        )
        self.assertEqual(len(research50.history(self.db, S, str(d), 300)), 251)
        self.assertEqual(len(research50.history(self.db, P, str(d), 300)), observations50.KEEP)
        self.assertEqual(
            research50.chart_data(research50.history(self.db, S, str(d)), str(d))["depth"], 61
        )

    def test_gaps_and_missing_benchmark(self):
        self.publish()
        days = list(following(START, 5))
        for n, d in enumerate(days):
            self.publish(d, None if n == 2 else 10, index=None if n == 0 else 4000)
        one, five = self.pick()["windows"]
        self.assertIsNone(one["excess"])
        self.assertIsNone(one["benchmark"])
        self.assertEqual(one["change"], 0)
        self.assertIn("缺收盘", one["benchmarkIssue"])
        self.assertIn(str(days[2]), five["issue"])
        self.assertIsNone(five["change"])
        self.assertIsNone(five["excess"])
        rows = research50.history(self.db, S, str(days[4]))
        self.assertEqual(research50.chart_data(rows, str(days[4]))["depth"], 2)

    def test_announced_late_or_revised_late(self):
        self.publish(created="2025-01-02 09:29:59")
        self.publish(created="2025-01-02 09:30:00", revision=1)
        self.publish(date(2025, 1, 2), 10.1)
        p = self.view(2)["groups"]["short"]["picks"][0]
        self.assertIsNone(p["follow"]["change"])
        self.assertIn("开盘", p["follow"]["issue"])
        self.assertEqual(self.pick()["follow"]["change"], 1)

    def test_ex_date_and_conflicts_are_not_drawdowns(self):
        d = date(2025, 1, 2)
        self.publish()
        self.publish(d, 8, extra={"exRight": True})
        self.assertIn("除权", self.pick()["follow"]["issue"])
        self.assertIsNone(self.pick()["follow"]["change"])
        self.publish(d, 9, revision=1)
        self.assertIn("冲突", self.pick()["follow"]["issue"])
        self.assertIsNone(self.pick()["follow"]["price"])
        self.assertEqual([r["date"] for r in research50.history(self.db, S, str(d))], [str(START)])

    def test_discontinuity_and_unverified_holiday(self):
        self.publish()
        self.publish(date(2025, 1, 2), 9.1, prev=9)
        self.assertIn("昨收", self.pick()["follow"]["issue"])
        r = research50.history(self.db, S, "2025-01-02")
        self.assertEqual(research50.chart_data(r, "2025-01-02")["depth"], 1)
        snap = copy.deepcopy(self.view())
        snap["day"] = f"{trading.BUILTIN_END + 3}-12-31"
        observations50.attach(self.db, snap)
        self.assertFalse(any(a["day"] for a in snap["tracking"]["targets"]))

    def test_imported_prices_never_become_cloud_material(self):
        self.publish(extra={"source": "本地 CSV"})
        self.assertFalse(research50.history(self.db, S, str(START), public=True))
        self.assertEqual(len(research50.history(self.db, P, str(START), public=True)), 1)

    def test_mixed_scores_keep_the_version_on_each_preopen_list(self):
        a, b = list(following(START, 2))
        self.publish()
        self.publish(a, method=2, picks=[dict(code=S, price=10)])
        self.publish(a, method=3, created=f"{b} 11:00:00")
        self.publish(b, method=3)
        data = track50.analyze(self.db, 1, Event())
        self.assertEqual(data["methods"], [1, 2])
        self.assertEqual([r["method"] for r in data["rows"]], [2, 1])

    def test_history_chooses_each_last_preopen_edition_independently(self):
        a, b, c, d = list(following(START, 4))
        self.publish(picks=[])
        self.publish(created=f"{a} 09:29:59", revision=1, picks=[dict(code=S, price=10)])
        self.publish(created=f"{a} 09:30:00", revision=2, picks=[])
        self.publish(a, 10.50, index=4040, picks=[dict(code=P, price=7), dict(code=S, price=10.50)])
        self.publish(
            b,
            10.29,
            prev=10.50,
            index=4040,
            previous=4040,
            created=f"{c} 09:30:00",
            picks=[dict(code=S, price=10.29)],
        )
        self.publish(d, 10.29, prev=10.29, index=4060, previous=4040)
        x = track50.analyze(self.db, 1, Event())
        self.assertEqual(x["unavailable"], 2)
        self.assertEqual(x["pending"], dict(n=1, start=str(d), end=str(trading.next_session(d))))
        rows = x["rows"]
        self.assertEqual(rows[0]["status"], "缺当日复盘")
        self.assertIn("未发布", rows[1]["status"])
        self.assertEqual(rows[3]["revision"], 2)
        self.assertEqual(rows[3]["groups"]["short"]["change"], 5)
        self.assertEqual(rows[2]["groups"]["short"]["change"], -1)
        g = x["groups"]["short"]
        self.assertEqual(
            [g[k] for k in ("days", "complete", "paired", "positive", "above", "codes", "appearances")],
            [2, 2, 2, 1, 1, 2, 3],
        )
        self.assertEqual((g["average"], g["median"], g["excess"]), (2, 2, 1.5))
        self.assertIsNone(x["groups"]["long"]["average"])
        self.assertEqual(x["groups"]["long"]["blank"], 2)

    def test_group_with_missing_member_not_counted_or_implicitly_reweighted(self):
        a, b = list(following(START, 2))
        self.publish(picks=[dict(code=P, price=7), dict(code=S, price=10)])
        self.publish(a, None, index=4200, picks=[dict(code=P, price=7)])
        self.publish(b, index=None)
        x = track50.analyze(self.db, 1, Event())
        g = x["groups"]["short"]
        self.assertEqual((g["days"], g["complete"], g["paired"]), (2, 1, 0))
        self.assertIsNone(g["excess"])
        first = x["rows"][-1]["groups"]["short"]
        self.assertEqual(first["valid"], 1)
        self.assertIsNone(first["change"])
        self.assertIn("缺收盘", first["issue"])
        self.assertIn("缺收盘", x["rows"][0]["benchmarkIssue"])
        self.assertIsNone(track50.analyze(self.db, 5, Event())["groups"]["short"]["average"])

    def test_rolling_verified_window_and_link_to_older_publication(self):
        self.publish()
        for k, d in enumerate(following(START, 309)):
            self.publish(d, 10, picks=[dict(code=S, price=10)])
        d = track50.analyze(self.db, 250, Event())
        self.assertEqual(
            (len(d["rows"]), d["pending"]["n"], d["groups"]["short"]["complete"]), (60, 250, 60)
        )
        target = d["rows"][-1]
        archive = daily50.page(self.db, dict(day=target["day"], revision=target["revision"]))
        self.assertEqual(archive["days"][-1]["day"], str(START))
        self.assertEqual(archive["report"]["revision"], 1)
        self.assertEqual(d["groups"]["short"]["above"], 0)
        self.assertEqual(d["groups"]["short"]["codes"], 1)
        recent = track50.analyze(self.db, 1, Event())
        self.assertEqual(len(recent["rows"]), 60)
        self.assertGreater(recent["rows"][-1]["day"], str(START))

    def test_rollup_requires_verified_duration_and_supports_cancel(self):
        for n in (None, True, 0, 4, 9999, "5", [5]):
            with self.assertRaises(ValueError):
                track50.duration(dict(n=n))
        with self.assertRaisesRegex(ValueError, "复盘"):
            track50.analyze(self.db, 5, Event())
        token = Event()
        token.set()
        with self.assertRaises(InterruptedError):
            track50.analyze(self.db, 5, token)
        self.publish(date(trading.BUILTIN_END + 4, 12, 30))
        with self.assertRaisesRegex(ValueError, "日历"):
            track50.analyze(self.db, 1, Event())
