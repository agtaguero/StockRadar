"""Same-snapshot peer arithmetic. Never reuse a later tick as a group observation."""

import random
import statistics
import unittest
from datetime import timedelta

from radar.app import workspace_jobs
from radar.market import industry_groups as sector50
from radar.market import listings as listings50
from radar.market import snapshots as market50
from tests.unit import test_daily50 as daily
from tests.unit.test_daily50 import DATE, D, quote, snapshot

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

    def test_weekend_and_premarket_accept_only_the_last_confirmed_exchange_session(self):
        friday = D - timedelta(days=3, minutes=5)
        d, f = specimen(dict.fromkeys(CODES[:5], 10), day=friday)
        d["day"] = f["date"] = str(friday.date())
        d["profiles"][A]["listed"] = DATE
        f["phase"] = "上次收盘"
        for at in ("2026-12-12 14:01:00", "2026-12-13 16:20:00", "2026-12-14 09:29:59"):
            f["observed"] = at
            with self.subTest(observed=at):
                self.assertEqual(sector50.Snapshot(d, f).codes("J"), {B, C, D4, E})
        for at in ("2026-12-14 09:30:00", "2026-12-15 08:00:00", "bad", None):
            self.assertFalse(sector50._profiles(d, dict(f, observed=at)))
        self.assertFalse(sector50._profiles(d, dict(f, phase="盘中")))
        self.assertFalse(sector50._profiles(dict(d, complete=False), f))
        self.assertFalse(sector50._profiles(dict(d, source="用户标签"), f))
        self.assertFalse(sector50._profiles(dict(d, day="2026-12-10"), dict(f, date="2026-12-10")))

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
        self.finish(workspace_jobs.CACHE)
        self.core.db.watch(B, "自选")
        s = self.d.request("market50", dict(sector="J", scope="watch"))
        self.assertEqual(s["total"], 1)
        self.assertEqual(s["sector"]["count"], 5)
        self.assertEqual(s["rows"][0]["code"], B)
        self.assertNotIn("groups", s["badge"])
        self.assertNotIn("sectors", s["badge"])
        self.now += timedelta(seconds=10)
        self.d.cache_prices({B: quote(B, 9.8, t=self.now)})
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


class Eligible(unittest.TestCase):
    def test_complete_industry_packets_and_original_quote_do_not_use_private_labels(self):
        from threading import Event
        from unittest.mock import patch

        from radar.ai import cloud_engine as paper50
        from radar.ai import decision_inputs as pilot50
        from radar.ai import decision_protocol
        from radar.ai import market_inputs as scout50
        from radar.ai import report as report50
        from radar.base import timing
        from tests.unit.test_cloud50 import SYMBOLS, at, decision, directory, frame
        from tests.unit.test_cloud50 import quote as tick

        t = at()
        hidden = "私人组合记录"
        d = dict(
            directory(t),
            source=listings50.SOURCE,
            profiles={
                c: dict(industry=sector50.CATEGORIES[i % 19][1], full=hidden, listed="2000-01-01")
                for i, c in enumerate(SYMBOLS)
            },
        )
        f = dict(frame(t), source=listings50.SOURCE)
        target = SYMBOLS[0]
        # One otherwise valid peer is not eligible for the initial scan.
        f["quotes"][SYMBOLS[19]]["name"] = "ST样本"
        f["quotes"][target] = tick(t, target, 10.35, sector=hidden, peHint=1945288.123456)
        d["profiles"][SYMBOLS[12]]["industry"] = hidden
        with (
            patch.object(timing, "now", return_value=t),
            patch.object(market50, "fetch", return_value=f),
        ):
            _, scan, parts = scout50.sweep(d, 800, Event(), lambda *args: None)
        self.assertEqual(sum(x["count"] for x in scan["industries"].values()), len(SYMBOLS) - 2)
        self.assertEqual(scan["valid"], len(SYMBOLS) - 1)
        self.assertEqual(scan["industries"]["A"]["count"], len(SYMBOLS[::19]) - 1)
        scan["industries"]["A"].update(title=hidden, note=hidden)
        scan["industries"][hidden] = dict(count=5)
        seen = set()
        for index, part in enumerate(parts):
            packet = pilot50.scout_message(dict(scan, index=index), part)
            out = market50.dump(dict(packet, emptyReview=True))
            self.assertNotIn(hidden, out)
            self.assertLessEqual(len(out), 65536)
            for row in packet["rows"]:
                self.assertNotIn(row[0], seen)
                seen.add(row[0])
                if row[0] == SYMBOLS[12]:
                    self.assertEqual(row[-2:], [None, None])
                if row[0] == target:
                    original = packet
                    self.assertEqual(row[-2:], ["A", 3.5])
        self.assertEqual(seen, set(SYMBOLS) - {SYMBOLS[19]})
        pick = dict(code=target, why="同行差值3.5个百分点，报价相对强", basis=["industryGap", "pct"])
        chosen = decision_protocol.parse(market50.dump(dict(view="仅做观察", picks=[pick])), "scout", original)[
            "picks"
        ][0]
        self.assertEqual(chosen["origin"]["price"], 10.35)
        self.assertIn("其他", chosen["evidence"][0]["reference"])
        self.assertIn("A 农林牧渔", report50._proof(chosen))
        for bad in (dict(why="同行差值-1个百分点"), dict(basis=["industry", "price"])):
            with self.assertRaises(ValueError):
                decision_protocol.parse(
                    market50.dump(dict(view="待核实", picks=[dict(pick, **bad)])), "scout", original
                )
        chosen["why"] = chosen["origin"]["category"] = hidden
        s = paper50.new({}, {}, t)
        s["candidates"] = [chosen]
        n = t + timedelta(minutes=6)

        def current(clock, price, prev=10):
            q = tick(clock, target, price, prev)
            return pilot50.decision_message(s, {target: q}, clock, {})

        now = current(n, 10.8)
        self.assertNotIn(hidden, market50.dump(now))
        r = now["rows"][0]
        self.assertEqual(r["scanAt"], market50.stamp(t))
        self.assertEqual(r["scanPrice"], 10.35)
        self.assertEqual(r["sinceScanPct"], 4.348)
        self.assertEqual(r["industry"], "A 农林牧渔")
        self.assertNotIn("industryGap", r)
        ask = decision(target)
        ask["orders"][0].update(
            why="入围价10.35元，入围后涨幅4.35%", basis=["scanPrice", "sinceScanPct"]
        )
        result = decision_protocol.parse(market50.dump(ask), "decide", now)["orders"][0]
        self.assertEqual(result["evidence"][0]["asof"], market50.stamp(t))
        self.assertEqual(result["evidence"][1]["asof"], market50.stamp(n))
        self.assertIn("本次 10.8 元", report50._proof(result))
        ask["orders"][0].update(why="入围价10.57元")
        with self.assertRaises(ValueError):
            decision_protocol.parse(market50.dump(ask), "decide", now)
        for invalid in (
            current(t, 10.8),
            current(t - timedelta(seconds=3), 10.3),
            current(n, 10.8, 10.1),
            current(n + timedelta(days=1), 10.8),
        ):
            self.assertNotIn("sinceScanPct", invalid["rows"][0])
