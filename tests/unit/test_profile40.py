import tempfile
import unittest
from copy import deepcopy

from radar.app import core
from radar.portfolio import account as a
from radar.portfolio import execution_review as p

C = "600036"
D = "2026-11-30"
DATES = [D]
for _ in range(12):
    DATES.append(p.following(DATES[-1]))
PLAN = dict(lockId=1, zoneLow=9.5, zoneHigh=10.5, stop=9.8, target=11, days=4, strategy="策略一")


def bar(day, price=10):
    return dict(date=day, close=price, open=price, high=price, low=price, volume=100000, amount=1000000)


def stock():
    return {d: bar(d) for d in DATES}


def fill(i, side, price=10, **kw):
    base = dict(
        id=i + 1,
        code=C,
        date=DATES[i],
        name="测试",
        time="11:00:00",
        hasTime=True,
        side=side,
        qty=100,
        fee=500,
        gross=round(price * 10000),
        price=price,
        plan=PLAN,
        strategy="策略一",
        unknown=False,
        pnl=0 if side == "buy" else round((price - 10) * 100 - 10, 2),
        after=0 if side == "sell" else 100,
    )
    base.update(kw)
    return base


def report(data, actions=None, end=11):
    return p.analyze(actions or [fill(1, "buy"), fill(5, "sell")], data, {}, "", DATES[end])


def tags(r):
    return {x["key"] for x in r["evidence"]}


class Profile(unittest.TestCase):
    def test_split_plans_real_ledger(self):
        with tempfile.TemporaryDirectory() as folder:
            c = core.Core(folder)
            try:
                self.assertEqual(p.request(c, None, {})["rows"], [])
                _, s = a.preview(c, *a.fmt.mapped(a.sample()), "演示样例")
                a.commit(c, s, dict(token=s["token"], confirm=True))
                before = a.entries(c.db.connection)
                x = p.request(c, None, {})
                self.assertEqual(a.entries(c.db.connection), before)
                z = x["summary"]
                self.assertEqual([z[k] for k in ("count", "closed", "planned", "paired")], [4, 3, 3, 3])
                self.assertEqual(z["pnl"], 591.42)
                drift = next(g for g in x["guide"] if g["key"] == "drift")
                self.assertEqual((drift["count"], drift["pending"], z["deviations"]), (3, 1, 2))
                first, second = [r for r in x["rows"] if r["code"] == C][::-1]
                self.assertEqual(len(first["actions"]), 4)
                self.assertEqual(first["scenario"]["qty"], 600)
                self.assertNotEqual(first["plan"]["lockId"], second["plan"]["lockId"])
                self.assertIsNone(x["rows"][0]["net"])
                self.assertEqual(
                    {r["key"] for r in x["groups"]}, {"length", "regime", "industry", "strategy"}
                )
            finally:
                c.db.close()

    def test_no_plan_no_history(self):
        r = report({}, [fill(1, "buy", plan=None), fill(4, "sell")])
        self.assertNotIn("difference", r["scenario"])
        self.assertGreaterEqual(len(r["notes"]), 3)
        self.assertEqual(r["regime"], "样本不足")
        self.assertFalse(tags(r))

    def test_chase_drift_and_not_participating(self):
        r = report(stock(), [fill(1, "buy", 10.6), fill(4, "sell", 11)])
        self.assertEqual(tags(r), {"chase", "drift"})
        self.assertEqual(r["scenario"]["net"], 0)
        self.assertEqual(r["scenario"]["difference"], -r["pnl"])

    def test_no_early_on_partial_window(self):
        s = stock()
        s[DATES[6]] = bar(DATES[6], 10.5)
        self.assertNotIn("early", tags(report(s, end=9)))
        self.assertIn("early", tags(report(s, end=10)))
        del s[DATES[8]]
        self.assertNotIn("early", tags(report(s, end=10)))

    def test_stop_delay_and_locked_limit(self):
        s = stock()
        s[DATES[1]] = bar(DATES[1], 9.7)
        s[DATES[2]] = bar(DATES[2], 8.73)
        s[DATES[3]] = bar(DATES[3], 8.8)
        r = report(s)
        self.assertIn("delay", tags(r))
        self.assertEqual(r["scenario"]["exit"], DATES[3])
        self.assertEqual(len(r["scenario"]["skipped"]), 1)
        r = report(s, [fill(1, "buy"), fill(3, "sell")])
        self.assertNotIn("delay", tags(r))

    def test_expiry_following_open(self):
        r = report(stock())
        z = r["scenario"]
        self.assertEqual(z["trigger"], DATES[5])
        self.assertEqual(z["exit"], DATES[6])
        self.assertLess(z["net"], -10)
        self.assertNotIn("drift", tags(r))
        self.assertNotIn("net", report(stock(), end=5)["scenario"])

    def test_no_use_of_later_quotes(self):
        s = stock()
        a = report(s, end=6)
        s[DATES[7]] = bar(DATES[7], 12)
        self.assertEqual(a, report(s, end=6))

    def test_confirmation_or_missing_fees(self):
        for actions in (
            [fill(1, "buy", unknown=True), fill(5, "sell")],
            [fill(1, "buy"), fill(2, "buy", plan=dict(PLAN, lockId=2)), fill(5, "sell")],
            [fill(1, "buy"), fill(2, "bonus"), fill(5, "sell")],
            [fill(1, "opening"), fill(5, "sell")],
        ):
            self.assertNotIn("net", report(stock(), actions)["scenario"])

    def test_unclosed_excluded_from_net(self):
        r = report(stock(), [fill(1, "buy")])
        self.assertFalse(r["closed"])
        self.assertIn("drift", tags(r))
        z = p.summary([r])
        self.assertEqual(z["closed"], 0)
        self.assertIsNone(z["difference"])
        self.assertIsNone(z["avg"])

    def test_gap_no_stop_inference(self):
        s = stock()
        del s[DATES[2]]
        s[DATES[3]] = bar(DATES[3], 9.7)
        r = report(s)
        self.assertNotIn("delay", tags(r))
        self.assertNotIn("difference", r["scenario"])
        self.assertIn("缺少", r["scenario"]["state"])

    def test_same_day_uncertain_chronology(self):
        loss1 = report(stock(), [fill(0, "buy"), fill(1, "sell")])
        loss2 = report(stock(), [fill(1, "buy"), fill(2, "sell", hasTime=False)])
        opens = [report(stock(), [fill(i, "buy")]) for i in (2, 3, 4, 5)]
        rows = [loss1, loss2] + opens
        d = p.build(rows)
        self.assertNotIn("frequency", tags(opens[2]))
        self.assertIn("frequency", tags(opens[3]))
        self.assertEqual(next(r for r in d["guide"] if r["key"] == "frequency")["count"], 1)
        interrupted = deepcopy(rows)
        interrupted[1]["pnl"] = 10
        interrupted[-1]["evidence"] = []
        p.overtrade(interrupted)
        self.assertNotIn("frequency", tags(interrupted[-1]))
