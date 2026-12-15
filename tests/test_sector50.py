"""Same-snapshot peer arithmetic. Never reuse a later tick as a group observation."""

import random
import statistics
import unittest
from datetime import timedelta

import test_daily50 as daily
from test_daily50 import DATE, D, quote, snapshot

from radar import listings50, market50, sector50, work50

CODES = [str(i) for i in range(600000, 600100)]
A, B, C, D4, E = CODES[:5]


def specimen(prices, *, day=D):
    names = {c: "样本" + c for c in prices}
    directory = dict(
        day=DATE,
        complete=True,
        source=listings50.SOURCE,
        names=names,
        profiles={
            c: dict(industry="J 金融业" if i % 2 else "金融业", listed="2020-01-03")
            for i, c in enumerate(prices)
        },
    )
    frame = dict(
        snapshot(*(quote(c, price=p, t=day, name=names[c]) for c, p in prices.items())),
        source=listings50.SOURCE,
        complete=True,
    )
    return directory, frame


class Exchange(unittest.TestCase):
    def test_small_groups_even_and_odd_no_self_and_ties(self):
        for n in (3, 4, 5):
            d, f = specimen(dict(zip(CODES[:n], [10.5, 10.2, 10.2, 9.9, 9][:n], strict=True)))
            g = sector50.Snapshot(d, f)
            if n < 4:
                self.assertFalse(g.members)
                self.assertFalse(g.profile(A))
                continue
            self.assertEqual(g.summary["J"]["count"], n)
            self.assertEqual(g.summary["J"]["up"], 3)
            self.assertEqual(g.comparison(B)["rank"], 2)
            self.assertEqual(g.comparison(C)["rank"], 2)
            self.assertEqual(g.comparison(D4)["rank"], 4)
            self.assertEqual(g.comparison(A)["other"], 2 if n == 4 else 0.5)
            self.assertEqual(g.comparison(A)["gap"], 3 if n == 4 else 4.5)
            self.assertEqual({q["code"] for q in g.profile(B)["examples"]}, set(CODES[:n]) - {B})
            self.assertEqual(g.codes("J"), set(CODES[:n]))

    def test_indices_and_sources_not_interchangeable(self):
        d, f = specimen(dict.fromkeys(CODES, 10))
        for invalid in (
            dict(day="2026-12-13"),
            dict(complete=False),
            dict(source="私人标签"),
            dict(profiles={}),
        ):
            self.assertFalse(sector50.Snapshot(dict(d, **invalid), f).members)
        self.assertFalse(sector50.Snapshot(d, dict(f, date="2026-12-15")).members)
        self.assertFalse(sector50.Snapshot(d, dict(f, source="本地")).members)
        d["profiles"][A]["industry"] = "自定义投资组合"
        d["profiles"][B]["listed"] = "2020-02-30"
        d["profiles"][C]["industry"] = ["金融业"]
        f["quotes"][D4]["priceConflict"] = True
        f["quotes"][E]["preview"] = True
        f["quotes"][CODES[5]]["time"] = "2026-12-13 15:00:00"
        f["quotes"][CODES[6]]["source"] = "CSV"
        f["quotes"][CODES[7]]["suspended"] = True
        f["quotes"][CODES[8]]["code"] = A
        f["quotes"][CODES[9]]["time"] = "2026-12-14 15:05:10"
        s = sector50.Snapshot(d, f, eligible=set(CODES[:-1]))
        self.assertEqual(s.codes("J"), set(CODES[10:-1]))

    def test_off_hours_separates_quote_day_from_directory_and_excludes_not_yet_listed(self):
        d, f = specimen(dict.fromkeys(CODES[:5], 10))
        d["profiles"][A]["listed"] = "2026-12-15"
        d["day"] = f["date"] = "2026-12-15"
        f.update(observed="2026-12-15 08:00:00", phase="上次收盘")
        s = sector50.Snapshot(d, f)
        self.assertEqual(s.codes("J"), {B, C, D4, E})
        self.assertEqual(s.profile(C)["directoryDay"], "2026-12-15")
        self.assertEqual(s.profile(C)["at"][:10], DATE)

    def test_exclusion_matches_brute_force_with_ties(self):
        rng = random.Random(500)
        for n in (4, 5, 6, 13, 14, 45, 96, 99, 100):
            d, f = specimen({c: rng.randrange(950, 1050) / 100 for c in CODES[:n]})
            s = sector50.Snapshot(d, f)
            for c in CODES[:n]:
                values = [market50.pct(q) for code, q in f["quotes"].items() if code != c]
                pct = market50.pct(f["quotes"][c])
                r = s.comparison(c)
                self.assertAlmostEqual(r["other"], statistics.median(values))
                self.assertEqual(r["rank"], 1 + sum(v > pct for v in values))
                self.assertAlmostEqual(r["gap"], pct - statistics.median(values))


class ExchangeDesk(unittest.TestCase):
    setUp = daily.App.setUp
    launch = daily.App.launch
    finish = daily.App.finish

    def test_live_price_can_change_without_rewriting_comparison(self):
        d, f = specimen({A: 10.8, B: 10.6, C: 10.4, D4: 9.9, E: 10.1})
        self.d.offer(d, f)
        self.finish(work50.CACHE)
        self.core.db.watch(B, "自选")
        s = self.d.request("market50", dict(sector="J", scope="watch"))
        self.assertEqual(s["total"], 1)
        self.assertEqual(s["sector"]["count"], 5)
        self.assertEqual(s["rows"][0]["code"], B)
        self.assertNotIn("groups", s["badge"])
        self.assertNotIn("sectors", s["badge"])
        self.now += timedelta(seconds=10)
        self.d._cache_prices({B: quote(B, 9.8, t=self.now)})
        p = self.d.request("profile50", dict(code=B))
        self.assertEqual(p["quote"]["price"], 9.8)
        self.assertEqual(p["peers"]["rank"], 2)
        self.assertEqual(p["peers"]["pct"], 6)
        self.assertEqual(p["peers"]["other"], 2.5)
        self.assertEqual(p["peers"]["gap"], 3.5)
        self.assertFalse(self.d.request("market50", dict(sector="L"))["rows"])
        for invalid in ("股票", "A 农林牧渔", ["J"], 23):
            with self.assertRaises(ValueError):
                self.d.request("market50", dict(sector=invalid))
