import json
import sqlite3
import unittest
from collections import Counter
from copy import deepcopy
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from radar.base import sessions as trading
from radar.market import breadth, demo, sector_rotation
from radar.strategy import session_factors

DAY = "2025-12-17"
MATCH = DAY + " 09:25:00"
CLOCK = datetime.fromisoformat(DAY + " 09:29:59")


def quote(code="600001", price=10, sector="甲", **fields):
    return (
        dict(
            code=code,
            name="样本",
            source="新浪财经",
            sector=sector,
            price=price,
            open=price,
            high=price,
            low=price,
            prev=10,
            volume=1200,
            amount=price * 1200,
            time=DAY + " 15:00:00",
        )
        | fields
    )


class EnvironmentTests(unittest.TestCase):
    def test_matches_mood_and_sector_views_and_uses_one_history_read(self):
        sample = demo.quotes()
        bars = {q["code"]: demo.history(q["code"])[-60:] for q in sample}
        original = deepcopy((sample, bars))
        reads = Counter()

        def history(code):
            reads[code] += 1
            return bars.get(code)

        index = next(q for q in sample if q["code"] == "sh000300")
        data = session_factors.contexts(sample, history, benchmark=index)
        score = breadth.summarize(sample, bars.get)["score"]
        groups = sector_rotation.summarize(sample, bars.get)["sectors"]
        self.assertEqual(len(data), 48)
        self.assertEqual(max(reads.values()), 1)
        for i, group in enumerate(groups, 1):
            for j, code in enumerate(group["members"], 1):
                row = data[code]
                self.assertEqual((row["industryRank"], row["industryCount"]), (i, len(groups)))
                self.assertEqual((row["sectorRank"], row["sectorCount"]), (j, group["count"]))
                self.assertEqual(row["sectorChange"], group["change"])
                self.assertEqual((row["moodScore"], row["moodCount"]), (score, 48))
                self.assertIsNone(row["auction"])
                self.assertIsNotNone(row["benchmark20"])
        self.assertEqual((sample, bars), original)
        json.dumps(data, allow_nan=False)

    def test_member_and_sector_ties_use_competition_rank_and_midrank_score(self):
        sample = [
            quote("600001", 10.3),
            quote("600002", 10.3),
            quote("600003", 10),
            quote("600004", 10.2, "乙"),
            quote("600005", 10.2, "乙"),
            quote("600006", 9.9, "丙"),
            quote("600007", 9.9, "丙"),
            quote("600008", 11, "丁"),
            quote("600009", 11, "未知"),
        ]
        rows = session_factors.contexts(sample, lambda c: None)
        self.assertEqual(rows, session_factors.contexts(sample[::-1], None))
        self.assertEqual([rows[q["code"]]["sectorRank"] for q in sample[:3]], [1, 1, 3])
        self.assertEqual(rows["600001"]["sectorChange"], 2)
        for code in ("600001", "600004"):
            self.assertEqual((rows[code]["industryRank"], rows[code]["sectorScore"]), (1, 75))
        self.assertEqual((rows["600006"]["industryRank"], rows["600006"]["sectorScore"]), (3, 0))
        self.assertEqual(rows["600008"]["sectorCount"], 1)
        self.assertEqual(rows["600009"]["sectorCount"], 0)
        for code in ("600008", "600009"):
            self.assertEqual(rows[code]["sectorRank"], 0)
            self.assertIsNone(rows[code]["sectorChange"])
            self.assertIsNone(rows[code]["sectorScore"])
        only = session_factors.contexts(sample[:3], None)
        self.assertIsNone(only["600001"]["sectorScore"])
        self.assertIsNone(only["600001"]["moodScore"])
        tied = session_factors.contexts(sample[:5], None)
        self.assertEqual(tied["600001"]["sectorScore"], 50)

    def test_single_day_latest_valid_quotes_and_minimum_mood_coverage(self):
        sample = [quote(str(600000 + i)) for i in range(20)]
        noise = [
            quote("600000", 10.5, time=DAY + " 14:59:59"),
            quote("600020", time="2025-12-16 15:00:00"),
            quote("600021", time="2099-01-05 15:00:00"),
            quote("600022", time=MATCH),
            quote("600023", time=""),
            quote("600024", price=10.005),
            quote("600025", volume=0),
            quote("600026", suspended=True),
            quote("600027", quality="已过期"),
            quote("sh000300"),
            quote("920001"),
        ]
        self.assertEqual(session_factors.contexts([], None), {})
        self.assertIsNone(session_factors.contexts(sample[:-1] + noise, None)["600000"]["moodScore"])
        rows = session_factors.contexts(sample + noise, None)
        self.assertEqual(len(rows), 20)
        self.assertEqual(rows["600000"]["sectorChange"], 0)
        self.assertEqual(rows["600000"]["moodScore"], 50)

    def test_dated_market_classification_and_verified_csv_previous_session(self):
        sample = [quote("600001", sector="", source="本地 CSV"), quote("600519", sector="本地")]
        tags = {q["code"]: dict(sector="联网") for q in sample}
        market = dict(day=DAY, classifications=tags)
        previous = dict(date="2025-12-16", close=10, volume=200)
        rows = session_factors.contexts(sample, lambda c: [previous], market=market)
        self.assertEqual(rows["600001"]["sector"], "联网")
        self.assertEqual(rows["600519"]["sector"], "本地")
        both = session_factors.contexts(sample, lambda c: [previous], market=dict(market, all=True))
        self.assertEqual(both["600519"]["sectorCount"], 2)
        old = session_factors.contexts(
            sample, lambda c: [previous], market=dict(market, day="2025-12-16")
        )
        self.assertEqual(old["600001"]["sector"], "")
        for missing in (
            [],
            [previous, previous],
            [dict(previous, close=11)],
            [dict(previous, finalized=False)],
        ):
            with self.subTest(missing=missing):
                self.assertNotIn("600001", session_factors.contexts(sample, lambda c: missing))


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.index = quote("sh000300", 4200, time="2025-10-09 15:00:00")
        day = date(2025, 10, 9)
        self.bars = []
        for i in range(20):
            day = trading.previous_session(day)
            self.bars.insert(0, dict(date=str(day), close=4019 - i, volume=1000))

    def test_exact_20_sessions_over_holiday_ignore_today_and_future_candles(self):
        self.assertEqual(self.bars[-1]["date"], "2025-09-30")
        extra = [
            dict(date="2025-10-09", close=1000, volume=1000),
            dict(date="2025-10-10", close=9000, volume=1000),
        ]
        self.assertEqual(session_factors.benchmark20(self.index, self.bars + extra), 5)
        self.assertEqual(session_factors.benchmark20(dict(self.index, price=4000), self.bars), 0)
        self.assertIsNone(session_factors.benchmark20(self.index, self.bars[1:] + extra))
        self.assertIsNone(session_factors.benchmark20(self.index, self.bars + self.bars[-1:]))

    def test_incomplete_histories_and_unrelated_or_future_index_price_are_missing(self):
        for bad in (
            dict(volume=0),
            dict(finalized=False),
            dict(close=float("inf")),
            dict(suspended=True),
        ):
            with self.subTest(bad=bad):
                bars = deepcopy(self.bars)
                bars[5].update(bad)
                self.assertIsNone(session_factors.benchmark20(self.index, bars))
        stock = quote(time="2025-10-09 11:00:00")
        for index in (
            None,
            self.index,
            dict(self.index, time="2025-09-30 15:00:00"),
            dict(self.index, time=stock["time"], code="sh000001"),
            dict(self.index, time=stock["time"], quality="已过期"),
        ):
            rows = session_factors.contexts([stock], lambda c: self.bars, benchmark=index)
            self.assertIsNone(rows["600001"]["benchmark20"])
        index = dict(self.index, time=stock["time"])
        rows = session_factors.contexts([stock], lambda c: self.bars, benchmark=index)
        self.assertEqual(rows["600001"]["benchmark20"], 5)

    def test_closing_index_and_intraday_quotes_are_not_interchangeable(self):
        for stock, index, expected in (
            ("11:00:00", "10:58:00", 5),
            ("11:00:00", "10:57:59", None),
            ("11:00:00", "11:00:01", None),
            ("15:00:00", "14:59:59", None),
            ("15:00:00", "15:01:00", 5),
        ):
            with self.subTest(stock=stock, index=index):
                q = quote(time="2025-10-09 " + stock)
                b = dict(self.index, time="2025-10-09 " + index)
                rows = session_factors.contexts([q], lambda c: self.bars, benchmark=b)
                self.assertEqual(rows["600001"]["benchmark20"], expected)


class AuctionTests(unittest.TestCase):
    header = "code,date,time,price,volume\n"
    line = "000001,2025-12-17,09:25:02,10.01,1200\n"

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "opening.csv")

    def write(self, text):
        self.path.write_text(text, encoding="utf-8-sig")
        return session_factors.import_auctions(self.db, self.path, CLOCK)

    def test_old_read_only_database_needs_no_migration_for_empty_results(self):
        self.db.execute("PRAGMA query_only=ON")
        self.assertEqual(session_factors.load_auctions(self.db, DAY), {})
        self.assertEqual(session_factors.auction_history(self.db, "600000"), {})

    def test_exchange_window_boundaries_and_timezone(self):
        q = quote(time=MATCH)
        for stamp in (
            DAY + " 09:24:59",
            DAY + " 09:30:00",
            "2025-12-20 09:27:00",
            "2025-10-01 09:27:00",
        ):
            with self.subTest(stamp=stamp):
                t = datetime.fromisoformat(stamp)
                self.assertFalse(session_factors.auction_window(t))
                self.assertEqual(session_factors.capture_auctions(self.db, [dict(q, time=stamp)], t), 0)
        utc = datetime(2025, 12, 17, 1, 25, tzinfo=timezone.utc)
        self.assertTrue(session_factors.auction_window(utc))
        self.assertEqual(session_factors.capture_auctions(self.db, [q], utc), 1)
        last = dict(q, time=str(CLOCK))
        self.assertEqual(session_factors.capture_auctions(self.db, [last, q], CLOCK), 1)
        self.assertEqual(session_factors.capture_auctions(self.db, [last], CLOCK), 0)
        self.assertEqual(session_factors.capture_auctions(self.db, [q], CLOCK), 0)
        row = session_factors.load_auctions(self.db, DAY)["600001"]
        self.assertEqual(row, dict(date=DAY, time=str(CLOCK), source="新浪财经", price=10, volume=1200))
        self.assertEqual(session_factors.auction_history(self.db, "600001"), {DAY: row})

    def test_capture_never_relabels_preopen_indications_stale_quotes_or_daily_bars(self):
        now = datetime.fromisoformat(DAY + " 09:26:00")
        for fields in (
            dict(time=DAY + " 09:24:59"),
            dict(time=DAY + " 09:26:01"),
            dict(time=DAY + " 09:30:00"),
            dict(time="2025-12-16 09:25:45"),
            dict(time="09:25:00"),
            dict(source="本地 CSV"),
            dict(source="模拟行情"),
            dict(source=None),
            dict(quality="已过期"),
            dict(code="sh000300"),
            dict(suspended=True),
            dict(price=10.001, open=10.001, high=10.001, low=10.001),
            dict(high=10.1),
            dict(open=9.99),
            dict(volume=0),
            dict(volume=100.5),
            dict(volume=True),
            dict(volume=float("nan")),
            dict(amount=0),
        ):
            with self.subTest(fields=fields):
                bad = quote(time=MATCH) | fields
                self.assertEqual(session_factors.capture_auctions(self.db, [bad, quote()], now), 0)
        self.assertEqual(session_factors.load_auctions(self.db, DAY), {})

    def test_csv_idempotent_explicit_corrections_survive_automatic_updates(self):
        q = quote("000001", time=MATCH, source="腾讯证券")
        self.assertEqual(session_factors.capture_auctions(self.db, [q], CLOCK), 1)
        other = "600001,2025-12-17,09:29:59,20,123\n000001,2025-12-16,09:25:00,10,400\n"
        self.assertEqual(self.write(self.header + self.line + other), 3)
        self.assertEqual(self.write(self.header + self.line + other), 0)
        self.assertEqual(self.write(self.header + self.line.replace("1200", "1300")), 1)
        self.assertEqual(session_factors.capture_auctions(self.db, [dict(q, time=str(CLOCK))], CLOCK), 0)
        loaded = session_factors.load_auctions(self.db, DAY)
        self.assertEqual(set(loaded), {"000001", "600001"})
        self.assertEqual(loaded["000001"]["volume"], 1300)
        self.assertEqual(loaded["000001"]["source"], "竞价 CSV")
        self.assertEqual(loaded["600001"]["price"], 20)
        self.assertEqual(set(session_factors.auction_history(self.db, "000001")), {DAY, "2025-12-16"})

    def test_csv_rejects_whole_file_on_any_bad_field_or_duplicate(self):
        self.write(self.header + self.line)
        before = session_factors.load_auctions(self.db, DAY)
        for invalid in (
            self.line,
            self.line.replace("000001", "1"),
            self.line.replace("000001", "920001"),
            self.line.replace(DAY, "2025-12-18"),
            self.line.replace(DAY, "2025-10-01"),
            self.line.replace("09:25:02", "09:24:59"),
            self.line.replace("09:25:02", "09:30:00"),
            self.line.replace("09:25:02", "09:25"),
            self.line.replace("10.01", "10.011"),
            self.line.replace("10.01", "nan"),
            self.line.replace("1200", "1.0"),
            self.line.replace("1200", "0"),
            self.line.replace("1200", "1200,0"),
            "600000,2025-12-17,09:28:00\n",
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "第 3 行"):
                    self.write(self.header + self.line.replace("1200", "1300") + invalid)
                self.assertEqual(session_factors.load_auctions(self.db, DAY), before)
        for text in ("", self.header, "code,date,price,volume\n", self.header.replace("time", "date")):
            with self.assertRaises(ValueError):
                self.write(text)
        with self.assertRaises(ValueError):
            self.path.write_text(self.header + self.line)
            session_factors.import_auctions(self.db, self.path, datetime.fromisoformat(MATCH))

    def test_untrusted_persisted_timestamps_are_rechecked(self):
        self.write(self.header + self.line)
        self.db.execute("UPDATE auctions15 SET time=?", (DAY + " 09:30:00",))
        self.assertEqual(session_factors.load_auctions(self.db, DAY), {})
        self.assertEqual(session_factors.auction_history(self.db, "000001"), {})

    def test_auction_facts_require_same_day_open_price_and_possible_cumulative_volume(self):
        q = quote()
        entry = dict(date=DAY, time=MATCH, price=10, volume=200)
        accepted = session_factors.contexts([q], None, auctions={"600001": entry})["600001"]["auction"]
        self.assertEqual(accepted, entry)
        self.assertIsNot(accepted, entry)
        trusted = dict(date=DAY, price=10, volume=200)
        self.assertIsNone(session_factors.auction_for(q, trusted))
        compact = session_factors.contexts([q], None, auctions={"600001": trusted})
        self.assertEqual(compact["600001"]["auction"], trusted)
        for invalid in (
            None,
            dict(entry, time=DAY + " 09:30:00"),
            dict(entry, time="09:24:59"),
            dict(entry, time="2025-12-16 09:25:00"),
            dict(entry, date="2025-12-16"),
            dict(entry, price=10.01),
            dict(entry, volume=1201),
            dict(entry, volume=-1),
            dict(entry, code="600002"),
            dict(entry, source="本地 CSV"),
            dict(trusted, source="本地 CSV"),
            dict(trusted, open=10, close=10),
        ):
            with self.subTest(invalid=invalid):
                self.assertIsNone(session_factors.auction_for(q, invalid))
        self.assertIsNone(session_factors.auction_for(dict(q, time=MATCH), dict(entry, time="09:25:01")))
        self.assertIsNone(session_factors.contexts([q], None)["600001"]["auction"])
