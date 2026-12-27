"""Train/validation fences, fallback and matching. No real account, device or network."""

import copy
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from radar.app import core
from radar.app import research_desk as research52
from radar.backtest import portfolio_book as book54
from radar.backtest import ridge as learning47
from radar.backtest import walk_forward as ml
from radar.market import dataset as point52


def toy(day, j, *, change=1, medium=2):
    return SimpleNamespace(
        day=day,
        name=str(j),
        industry="行业",
        member=True,
        reason="",
        opening="",
        features=dict(
            ret1=change * j,
            ret5=medium,
            ret20=-j,
            ma10=j,
            volumeRatio=1,
            volatility=j,
            draw=0,
            amount=12,
        ),
        bar=dict(open=10, volume=1, close=10),
    )


def panel(n=37):
    days = [str(i + 100) for i in range(n)]
    rows = {d: {str(i): toy(d, i) for i in range(12)} for d in days}
    x, b = {}, {}
    for d, t in rows.items():
        x[d], b[d] = ml.encode(t, ml.PRICE)
    y = {d: {c: int(c) for c in v} for d, v in x.items()}
    return days, rows, x, b, y


class ModelChecks(unittest.TestCase):
    def test_no_overlap_and_unseen_data(self):
        days, _, x, b, y = panel()
        for h in [1, 3, 5]:
            p = ml.normalize(dict(horizon=h))
            r, beta = ml.fold(days, 27, 37, x, b, y, p)
            self.assertTrue(r["used"])
            self.assertEqual(5, r["positive"])
            self.assertLess(r["labelEnd"], r["validationStart"])
            self.assertLess(r["validationEnd"], r["first"])
            self.assertEqual(len(beta), 9)
            self.assertAlmostEqual(1, r["correlation"])
            # Poison every label that would have read even a single holdout price.
            z = copy.deepcopy(y)
            for d in days[27 - h - 1 :]:
                z[d] = None
            self.assertEqual((r, beta), ml.fold(days, 27, 37, x, b, z, p))

    def test_inverted_validation_blocks_publication(self):
        days, _, x, b, y = panel()
        for d in days[20:25]:
            y[d] = {c: -v for c, v in y[d].items()}
        r, beta = ml.fold(days, 27, 37, x, b, y, ml.normalize({}))
        self.assertFalse(r["used"])
        self.assertIsNone(beta)
        self.assertLess(r["correlation"], 0)
        self.assertEqual(r["positive"], 0)
        self.assertIn("不足", r["reason"])
        y[days[20]] = {}
        r, _ = ml.fold(days, 27, 37, x, b, y, ml.normalize({}))
        self.assertIn("缺少", r["reason"])
        self.assertFalse(r["used"])

    def test_cold_start_broad_missing_and_rolling(self):
        days, rows, x, b, y = panel()
        r, beta = ml.fold(days, 5, 10, x, b, y, ml.normalize({}))
        self.assertIsNone(beta)
        self.assertEqual(r["training"], 0)
        row = rows[days[0]]
        missing, base = ml.encode(row, ml.BROAD)
        self.assertFalse(missing)
        self.assertEqual(base, b[days[0]])
        for k in ml.STYLES:
            v = ml.select(k, base, missing, None, ml.state(row), r)
            self.assertTrue(v["fallback"])
            self.assertEqual(v["rank"], base)
            self.assertEqual(v["limit"], 5)
        self.assertEqual(ml.state({})["label"], "资料不足")
        r, _ = ml.fold(days, 32, 37, x, b, y, ml.normalize(dict(lookback=20)))
        self.assertEqual(r["trainDays"], 20)
        self.assertEqual(r["training"], 20 * 12)

    def test_state_adjusts_positions_and_sum(self):
        d = "0"
        for change, medium, label, cap in [
            (1, 1, "多数走强", 5),
            (1, -1, "涨跌分化", 4),
            (-1, -1, "弱势防守", 2),
            (1, -3, "弱势防守", 2),
        ]:
            row = {str(j): toy(d, j, change=change, medium=medium) for j in range(14)}
            env = ml.state(row)
            self.assertEqual((label, cap), (env["label"], env["limit"]))
            x, b = ml.encode(row, ml.PRICE)
            beta = [0, 1, 0, 0, 0, 0, 0, 0, 0]
            a = ml.select("adaptive", b, x, beta, env, {})
            self.assertEqual(a["limit"], cap)
            self.assertEqual(ml.select("ridge", b, x, beta, env, {})["limit"], 5)
            vals = ml._position_scores(d, row, ml.PRICE, a, x, b, env, beta, "adaptive", d)
            self.assertEqual(sum(v["picked"] for v in vals), cap)
            for v in vals:
                self.assertAlmostEqual(v["score"], sum(v["mix"].values()))
                self.assertAlmostEqual(
                    learning47._predict(beta, x[v["code"]]),
                    v["intercept"] + sum(f["contribution"] for f in v["parts"]),
                )
            self.assertTrue(
                ml.select("adaptive", b, dict(list(x.items())[:6]), beta, env, {})["fallback"]
            )

    def test_execution_and_label_embargo(self):
        d, rows, x, _, _ = panel(12)
        data = SimpleNamespace(days=d, token=None)
        self.assertEqual(list(ml.targets(data, rows, x, 3, {}, 8)), d[:4])
        code = "0"
        self.assertEqual(ml.future_label(code, d, 0, rows, 1, {}), 0)
        self.assertIsNone(ml.future_label(code, d, 0, rows, 1, {d[1]: {}}))
        for day, field, val in [(1, "open", 11), (2, "open", 9), (1, "volume", 0), (2, "prev", 12)]:
            with patch.dict(rows[d[day]][code].bar, {field: val}):
                self.assertIsNone(ml.future_label(code, d, 0, rows, 1, {}))
        rows[d[1]][code].opening = "停牌"
        self.assertIsNone(ml.future_label(code, d, 0, rows, 1, {}))

    def test_low_quality_inputs(self):
        for overrides in [
            dict(horizon=True),
            dict(holdout=3),
            dict(lookback=0),
            dict(pack=["x"]),
            dict(style=""),
            dict(capital=999),
            dict(basis="latest"),
            dict(costs={"slippageBps": -1}),
        ]:
            with self.assertRaises(ValueError):
                ml.normalize(overrides)
        for samples in [[], [("", "", (), 1)], [("", "", (1,), 1), ("", "", (1, 2), 1)]]:
            with self.assertRaises(ValueError):
                learning47._fit(samples)


class Records(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.core = core.Core(t.name)
        self.addCleanup(self.core.db.close)
        self.db = self.core.db.connection
        self.x = ml.home(self.core)["form"]

    def test_archive_hides_large_fields_and_reopens(self):
        d = point52.Dataset(self.db, "demo", self.x)
        r = ml.research(d, self.x)
        ml.save(self.db, r)
        self.assertEqual(r, ml.restore(self.db, r["runId"]))
        self.assertEqual(ml.recent(self.db)[0]["fingerprint"], r["fingerprint"])
        self.assertNotIn("_blob", r)
        view = research52.Result(r)
        self.assertNotIn("_books", view.info)
        self.assertNotIn("parts", view.page({})["rows"][0])
        self.assertEqual(len(view.detail({"row": 0})["parts"]), 8)
        self.assertEqual(len(r["daily"]), 10)
        self.assertTrue(all(x["signal"] < x["date"] for b in r["_books"].values() for x in b["orders"]))
        self.assertEqual(set(r["metrics"]), {"base", "ridge", "adaptive"})
        self.assertEqual(len(r["folds"]), 5)
        self.assertEqual(len([f for f in r["folds"] if f["heldOut"]]), 1)
        for bad in [True, -1, 0, "1", 500000]:
            with self.assertRaises(ValueError):
                ml.restore(self.db, bad)

    def test_mutating_final_quote_cannot_change_earlier_decisions_or_training(self):
        x = dict(self.x, style="adaptive")
        d = point52.Dataset(self.db, "demo", x)
        left = ml.compute(d, x)
        stream = book54.stream

        def poisoned(data, *args, **kwargs):
            for day, row in stream(data, *args, **kwargs):
                if day == data.days[-1]:
                    for s in row.values():
                        s.features["ret20"] = -s.features.get("ret20", 0)
                        s.features["ret1"] = -9
                        if s.bar:
                            s.bar = dict(s.bar, close=1.0)
                yield day, row

        with patch.object(book54, "stream", poisoned):
            right = ml.compute(d, x)
        self.assertNotEqual(left["fingerprint"], right["fingerprint"])
        self.assertEqual(left["folds"][:-1], right["folds"][:-1])
        self.assertEqual(left["daily"][:-1], right["daily"][:-1])
        for k in ["coefficients", "check", "used", "training", "labelEnd"]:
            self.assertEqual(left["final"][k], right["final"][k])
        for name, b in left["_books"].items():
            trial = right["_books"][name]
            for k in ["curve", "decisions"]:
                self.assertEqual(b[k][:-1], trial[k][:-1])

    def test_short_period_and_gaps(self):
        d = point52.Dataset(self.db, "demo", self.x)
        d.missing = [d.days[1]]
        with self.assertRaisesRegex(ValueError, "缺档"):
            ml.compute(d, self.x)
        d.days = d.days[-10:]
        with self.assertRaisesRegex(ValueError, "保留期"):
            ml.compute(d, self.x)
