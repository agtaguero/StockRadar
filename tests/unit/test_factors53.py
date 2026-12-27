"""Cross-sectional factor invariants, causality and plain-language attribution."""

import json
import tempfile
import unittest
from datetime import datetime
from threading import Event
from unittest.mock import patch

from radar.app import core
from radar.app import research_desk as research52
from radar.base import timing
from radar.market import dataset as point52
from radar.market import fundamentals as finance28
from radar.market import snapshots as market50
from radar.strategy import factors as f
from tests.unit.test_history30 import report
from tests.unit.test_sim32 import DAYS
from tools.scale52 import seed


def sample(code, industry="制造", reason="", **values):
    return f.Sample(code, DAYS[0], code, industry, reason, True, values, {}, {}, "正常", None)


class Ranking(unittest.TestCase):
    def test_monotonic_ties_reversed_and_outlier(self):
        self.assertEqual(f.ranks(dict(a=3, b=3, c=3)), dict(a=50, b=50, c=50))
        self.assertEqual(f.ranks(dict(a=0, b=1, c=1, d=1e20)), dict(a=0, b=50, c=50, d=100))
        self.assertFalse(f.ranks({"a": 4}))
        spec = f.template("value")
        spec.update(
            factors=[dict(key="pe", weight=100, required=True, direction="low")],
            filters=[],
            minScore=0,
            limit=2,
        )
        rows = {k: sample(k, pe=v) for k, v in dict(c=10, a=3, b=10, d=40, e=float("nan")).items()}
        rows["x"] = sample("x", reason="已停牌", pe=0.1)
        ranked = f.rank(rows, spec, detail=True)
        self.assertEqual([x["code"] for x in ranked[:4]], list("abcd"))
        self.assertEqual([x["score"] for x in ranked[:4]], [100, 50, 50, 0])
        self.assertFalse(ranked[2]["picked"])
        self.assertTrue(ranked[2]["eligible"])
        self.assertEqual(sum(x["picked"] for x in ranked), 2)
        self.assertTrue(all(not x["eligible"] for x in ranked[-2:]))

    def test_missing_is_not_zero_and_required_gates(self):
        spec = f.template("balance")
        spec.update(minCoverage=20, minScore=0)
        rows = {"a": sample("a", ret20=4), "b": sample("b", ret20=0), "c": sample("c", roe=10)}
        a, b, c = f.rank(rows, spec, detail=True)
        self.assertEqual((a["score"], b["score"], c["score"]), (100, 0, None))
        self.assertEqual(a["coverage"], 20)
        self.assertTrue(b["eligible"])
        self.assertFalse(c["eligible"])
        self.assertTrue(all(x["missing"] for x in (a, b, c)))
        spec.update(filters=[dict(key="pe", op="<", value=20)])
        self.assertFalse(any(x["picked"] for x in f.rank(rows, spec)))

    def test_validation_prevents_duplicate_or_unbounded_weights(self):
        for k in f.TEMPLATES:
            v = f.template(k)
            self.assertGreaterEqual(len(v["factors"]), 3)
            self.assertEqual(v["version"], f.VERSION)
        for value in (True, float("nan"), -1, 0, 1e6):
            spec = f.template("balance")
            spec["factors"][0]["weight"] = value
            with self.assertRaises(ValueError):
                f.validate(spec)
        spec = f.template("value")
        spec["factors"][-1]["key"] = "roe"
        with self.assertRaisesRegex(ValueError, "重复"):
            f.validate(spec)

    def test_comparison_industry_and_breadth_do_not_use_excluded(self):
        rows = {
            "a": sample("a", ret5=3, ret1=1, pe=8),
            "b": sample("b", ret5=5, ret1=-2, pe=12),
            "c": sample("c", industry="未知", ret5=11, ret1=1, pe=80),
            "x": sample("x", reason="停牌", ret5=8, ret1=-1, pe=90),
        }
        f.cross_section(rows)
        self.assertEqual(rows["a"].features["industryPE"], -20)
        self.assertEqual(rows["b"].features["relative"], 1)
        self.assertAlmostEqual(rows["a"].features["breadth"], 200 / 3)
        self.assertNotIn("industry", rows["c"].features)
        self.assertEqual(f.environment(rows)["size"], 3)

    def test_dividends_adjust_for_bonus_and_never_look_ahead(self):
        events = {
            DAYS[0]: dict(cash=1, bonus=0, transfer=0),
            DAYS[1]: dict(cash=0, bonus=5, transfer=5),
            DAYS[2]: dict(cash=20, bonus=0, transfer=0),
        }
        self.assertEqual(f.cash_yield(events, DAYS[0], 10), 1)
        self.assertEqual(f.cash_yield(events, DAYS[1], 10), 0.5)
        self.assertIsNone(f.cash_yield(events, "2026-06-10", 10))

    def test_all_demo_attributions_add_up_and_only_summary_paged(self):
        with tempfile.TemporaryDirectory() as home:
            c = core.Core(home)
            try:
                x = point52.defaults(c)["form"]
                d = point52.Dataset(c.db.connection, c.mode, dict(x, start=x["end"]))
                for key in f.TEMPLATES:
                    raw = f.scan(d, dict(strategy=key))
                    json.dumps(raw, allow_nan=False)
                    self.assertEqual(raw["members"], 48)
                    page = research52.Result(raw)
                    self.assertNotIn("proof", page.page({})["rows"][0])
                    self.assertEqual(page.page(dict(filter="picked"))["total"], raw["picked"])
                    for i, row in enumerate(raw["rows"]):
                        self.assertIn("proof", page.detail(dict(row=i)))
                        if row["score"] is not None:
                            self.assertAlmostEqual(
                                row["score"],
                                sum(v["contribution"] or 0 for v in row["parts"]),
                                delta=0.001,
                            )
                        if not row["picked"]:
                            self.assertTrue(row["reason"])
            finally:
                c.db.close()


class Timeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.c, self.codes = seed(temp.name, 10, 5)
        self.addCleanup(self.c.db.close)
        self.db = self.c.db.connection

    def test_restatement_does_not_rewrite_rank(self):
        def read(day, **p):
            return research52.compute(
                self.c.home / "live.sqlite3",
                "live",
                "factors",
                dict(pool="local", start=day, end=day, strategy="value", **p),
                Event(),
                lambda *a: None,
            )

        before = read(DAYS[1])
        with patch("radar.base.timing.now", return_value=datetime.fromisoformat(DAYS[3] + " 18:00:00")):
            finance28._save(self.db, [report(DAYS[0], roe=8, code=c) for c in self.codes])
        self.assertEqual(read(DAYS[1])["rows"], before["rows"])
        self.assertFalse(read(DAYS[3], cutoff="17:59")["rows"][0]["proof"]["report"])
        self.assertTrue(read(DAYS[3])["rows"][0]["proof"]["report"])
        self.assertTrue(read(DAYS[1], basis="latest")["rows"][0]["proof"]["report"])

    def test_prior_close_archives_supply_history_not_members(self):
        with self.db, patch.object(market50, "MIN_LIST", 1):
            for i, d in enumerate(DAYS[:4]):
                symbols = ["600519", "600036"] if i < 3 else ["600519"]
                quotes = {
                    c: dict(
                        code=c,
                        name="合成",
                        price=10 + i * 0.1,
                        open=10,
                        high=11,
                        low=9.9,
                        volume=1200,
                        amount=12500,
                        prev=10,
                        time=d + " 15:00:00",
                    )
                    for c in symbols
                }
                frame = dict(
                    complete=True,
                    phase=timing.CLOSED,
                    listed=len(symbols),
                    observed=d + " 16:30:00",
                    quotes=quotes,
                )
                self.assertTrue(
                    point52.capture(
                        self.db,
                        dict(day=d, complete=True, names=dict.fromkeys(symbols, "合成")),
                        frame,
                        json.dumps(frame),
                    )
                )
        data = point52.Dataset(self.db, "live", dict(pool="market", start=DAYS[3], end=DAYS[3]))
        out = f.observations(data, {"ret3"})
        self.assertEqual(data.codes, ["600519"])
        self.assertAlmostEqual(out[DAYS[3]]["600519"].features["ret3"], 3)
