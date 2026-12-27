"""The market-screen comparison is computed from acknowledged requests, never later picks."""

import json
import unittest
from threading import Event

from radar.ai import audit as audit50
from radar.ai import report as report50
from radar.app import workspace_jobs
from radar.base import timing
from radar.market.snapshots import dump, stamp
from radar.research import close_review as daily50
from radar.research import screen_comparison as contrast50
from tests.unit import test_cloud50 as fixture
from tests.unit.test_cloud50 import DAY, FIRST, LAST, PRIVATE, SYMBOLS, at, quote


def closing():
    t = at(hms="15:00:05")
    return {c: quote(t, c, 10.4 if c == LAST else 10.1, high=10.55, low=9.85) for c in SYMBOLS}


class Complete(unittest.TestCase):
    setUp = fixture.Integration.setUp
    patch = fixture.Integration.patch
    quotes = fixture.Integration.quotes
    configure = fixture.Integration.configure
    start = fixture.Integration.start
    chat = fixture.Integration.chat
    control = fixture.Integration.control
    turn = fixture.Integration.turn

    def run_screen(self, empty=False):
        self.empty = empty
        self.start()
        self.b.drain()
        for _ in range(17):
            self.turn()
        self.assertEqual(len(self.seen), len(SYMBOLS))
        self.now = at(hms="15:06:00")
        self.closes = closing()

    def outcome(self):
        return contrast50.calculate(self.db, DAY, self.closes, Event())[1]

    def record(self):
        frame = dict(
            quotes=self.closes,
            complete=True,
            observed=stamp(self.now),
            listed=len(SYMBOLS),
            date=DAY,
            phase=timing.CLOSED,
        )
        args = workspace_jobs.calculate(
            self.a.home / "live.sqlite3", frame, self.a.config, False, False, Event(), lambda *a: None
        )
        self.assertNotIn(PRIVATE, dump(args[2]["contrasts"]))
        return daily50.record(self.db, *args[:2], contrasts=args[2]["contrasts"])[0]

    def test_updated_after_1600_is_usable_only_once_visible_and_on_the_correct_day(self):
        self.run_screen()
        self.closes[LAST]["time"] = DAY + " 16:14:59"
        self.assertIsNone(self.outcome()["difference"])
        self.now = at(hms="16:14:58")
        self.assertIsNone(self.outcome()["difference"])
        self.now = at(hms="16:14:59")
        self.assertAlmostEqual(self.outcome()["difference"], 3)
        self.now = at("2026-12-15", "08:55:00")
        self.assertAlmostEqual(self.outcome()["difference"], 3)
        self.closes[LAST]["time"] = stamp(self.now)
        self.assertIsNone(self.outcome()["difference"])

    def test_full_database_round_trip_and_revision(self):
        self.run_screen()
        before = audit50.read(self.db)
        self.assertEqual(self.record()["revision"], 1)
        self.assertEqual(self.record()["revision"], 1)
        self.assertEqual(audit50.read(self.db), before)
        front = self.d.page()["contrasts"]
        self.assertEqual(front["days"], 1)
        s = front["rows"][0]
        self.assertEqual(s["issue"], "")
        self.assertEqual((s["matched"], s["selected"], s["wins"]), (len(SYMBOLS), 1, 1))
        self.assertAlmostEqual(s["difference"], 3)
        self.assertNotIn("batches", s)
        query = dict(id=1, revision=1, day=DAY)
        detail = self.d.request("screenCheck50", query)
        self.assertEqual(len(detail["batches"]), 9)
        b = next(r for r in detail["batches"] if r["picks"])
        self.assertEqual(b["picks"][0]["code"], LAST)
        self.assertAlmostEqual(b["picks"][0]["rate"], 4)
        self.assertAlmostEqual(b["baseline"], 1)
        orig = audit50.detail(self.db, dict(id=1, number=b["number"]))
        self.assertEqual(orig["item"]["answer"]["picks"][0]["code"], LAST)
        for change in (dict(id=2), dict(day="2026-12-13"), dict(revision=False)):
            with self.assertRaises(ValueError):
                self.d.request("screenCheck50", {**query, **change})
        self.closes[LAST]["price"] = 10.3
        self.assertEqual(self.record()["revision"], 2)
        new = self.d.page()["contrasts"]
        self.assertIsNone(new["average"])
        self.assertEqual(new["rows"][0]["matched"], len(SYMBOLS) - 1)
        self.assertEqual(self.d.request("screenCheck50", query), detail)
        self.now = at(hms="15:10:00")
        self.control("end")
        generated = report50.report(self.db, 1)
        self.assertIn("全市场初选对照", dump(generated))
        self.assertNotIn(PRIVATE, dump(generated))

    def test_exclusions_never_imply_outperformance(self):
        self.run_screen()
        self.closes[FIRST]["exRight"] = True
        self.closes[SYMBOLS[1]]["source"] = "本地 CSV"
        self.closes[SYMBOLS[2]]["time"] = DAY + " 14:59:59"
        self.closes[SYMBOLS[3]]["low"] = 10.02
        self.closes[SYMBOLS[3]]["open"] = 10.04
        self.closes[SYMBOLS[4]]["prev"] = 10.02
        del self.closes[LAST]
        s = self.outcome()
        self.assertIsNone(s["difference"])
        self.assertEqual(s["matched"], len(SYMBOLS) - 6)
        self.assertEqual(s["selected"], 1)
        self.assertEqual(sum(s["issues"].values()), 6)

    def test_empty_and_invalid_archive(self):
        self.run_screen(True)
        self.assertIn("未选", self.outcome()["issue"])
        key, raw = self.db.execute(
            "SELECT id,body FROM evidence50 WHERE kind='scout' ORDER BY id LIMIT 1"
        ).fetchone()
        row = json.loads(raw)
        row["answer"]["picks"] = [dict(code="999999")]
        with self.db:
            self.db.execute("UPDATE evidence50 SET body=? WHERE id=?", (dump(row), key))
        self.assertIn("核对", self.outcome()["issue"])
        with self.db:
            self.db.execute("DELETE FROM evidence50 WHERE kind='coverage'")
        self.assertEqual(contrast50.calculate(self.db, DAY, self.closes, Event()), {})

    def test_each_pick_gets_one_vote_against_its_own_peers(self):
        self.run_screen()
        responses = self.db.execute(
            """SELECT e.id,e.body,r.body FROM evidence50 e JOIN evidence50 r ON e.number=r.number
               AND e.owner=r.owner WHERE e.kind='scout' AND r.kind='request' ORDER BY e.id"""
        ).fetchall()
        selected = set()
        for seq, (pk, yes, req) in enumerate(responses):
            codes = [r[0] for r in json.loads(req)["request"]["rows"]]
            r = json.loads(yes)
            wanted = codes[:2] if seq == 0 else codes[:1] if seq == 1 else []
            selected.update(wanted)
            r["answer"]["picks"] = [dict(code=c) for c in wanted]
            self.db.execute("UPDATE evidence50 SET body=? WHERE id=?", (dump(r), pk))
            for c in codes:
                self.closes[c]["price"] = 10.3 if c in selected else 10.1 if seq == 0 else 10.4
        self.db.commit()
        s = self.outcome()
        self.assertAlmostEqual(s["benchmark"], 2)
        self.assertAlmostEqual(s["difference"], 1)
        self.assertEqual(s["wins"], 2)
        self.assertEqual(s["selected"], 3)

    def test_only_first_complete_attempt_and_each_accepted_request_once(self):
        self.run_screen()
        first = self.outcome()
        self.assertEqual(first["difference"], 3)
        # Incomplete retry at the end does not displace an earlier complete selection.
        self.db.execute("""INSERT INTO evidence50(owner,time,kind,number,heading,body)
                      SELECT owner,time,kind,number,heading,body FROM evidence50
                      WHERE kind='scan' ORDER BY id LIMIT 1""")
        self.assertEqual(self.outcome(), first)
        # A later completed run that deliberately picked no stocks also cannot replace it.
        previous = self.db.execute("""SELECT time,kind,number,heading,body FROM evidence50
                        WHERE kind IN ('request','scout','coverage') ORDER BY id""").fetchall()
        for t, k, n, h, raw in previous:
            e = json.loads(raw)
            if k == "scout":
                e["answer"]["picks"] = []
            self.db.execute(
                "INSERT INTO evidence50(owner,time,kind,number,heading,body) VALUES(1,?,?,?,?,?)",
                (t, k, n + 100 if n else None, h, dump(e)),
            )
        self.db.commit()
        self.assertEqual(self.outcome(), first)
        # Discarding the first completion lets the second one become the first complete screen.
        self.db.execute(
            "DELETE FROM evidence50 WHERE id=(SELECT MIN(id) FROM evidence50 WHERE kind='coverage')"
        )
        self.db.commit()
        second = self.outcome()
        self.assertEqual(second["selected"], 0)
        self.assertIn("未选", second["issue"])
        self.assertIsNone(second["difference"])
        # Duplicate acceptance breaks the original batch cardinality.
        row = self.db.execute(
            "SELECT id FROM evidence50 WHERE kind='coverage' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        self.db.execute("UPDATE evidence50 SET id=id+10 WHERE id=?", (row[0],))
        self.db.execute(
            """INSERT INTO evidence50(id,owner,time,kind,number,heading,body)
                      SELECT ?,owner,time,kind,number,heading,body FROM evidence50
                      WHERE kind='scout' ORDER BY id DESC LIMIT 1""",
            (row[0],),
        )
        self.db.commit()
        self.assertIn("核对", self.outcome()["issue"])
