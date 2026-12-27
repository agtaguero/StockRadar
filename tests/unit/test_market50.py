"""Partial page updates do not change ranks or turn a page change into a network loop."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import ANY, patch

from radar.app.market_desk import CACHE, DETAIL, VIEW
from radar.base import timing
from radar.market import quotes as feeds
from radar.market import snapshots, statements
from radar.market.snapshots import stamp
from radar.research import company_profile
from tests.unit import test_daily50 as example
from tests.unit.test_daily50 import DATE, P, S, quote, snapshot


class Visible(unittest.TestCase):
    setUp = example.App.setUp
    launch = example.App.launch
    finish = example.App.finish

    def start(self):
        self.now = datetime.fromisoformat(DATE + " 10:00:10")
        self.d.cfg["enabled"] = False
        f = snapshot(
            quote(S, 10.8, t=self.now, name="贵州茅台"), quote(P, 10.2, t=self.now, name="平安银行")
        )
        self.d.offer(dict(names={S: "贵州茅台", P: "平安银行"}), f)
        self.finish(CACHE)

    def view(self, codes, full=False):
        self.d.request("watchQuotes50", dict(codes=codes, detail=full))
        self.d.poll(self.now)

    def test_local_rows_open_sort_and_filter_without_loading_the_dictionary(self):
        self.core.q = {
            S: quote(S, name="贵州茅台"),
            P: quote(P, name="平安银行"),
            "600010": quote("600010", name="测试1 2"),
            "600012": quote("600012", name="预存缩写", initials="別名799"),
        }

        def codes(**params):
            return [r["code"] for r in self.d.request("market50", params)["rows"]]

        with patch.object(snapshots, "initials", side_effect=AssertionError("cold pinyin on UI")):
            self.assertEqual(codes(by="code"), sorted(self.core.q))
            self.assertEqual(codes(by="pct", order="asc", page=2), sorted(self.core.q))
            self.assertEqual(codes(term="０００００１"), [P])
            self.assertEqual(codes(term="799"), ["600012"])
            self.assertEqual(codes(term="12", by="code"), ["600010", "600012"])
            self.assertEqual(codes(term="贵州"), [S])
            self.assertEqual(codes(term="银行"), [P])

    def test_opening_legacy_quotes_requests_only_the_dictionary_once(self):
        self.core.q = {P: quote(P, name="平安银行", initials="PAYH")}
        with patch.object(snapshots.name_initials, "warm") as warm:
            self.d.detach()
            self.d.attach()
            warm.assert_not_called()
            self.core.q[S] = quote(S, name="贵州茅台")
            self.d.detach()
            self.d.attach()
            self.d.attach()
            self.d.request("market50", dict(term="60"))
            self.d.request("market50", dict(term="601"))
            warm.assert_called_once_with()

    def test_local_search_matches_eager_index_with_hints_and_replaced_quotes(self):
        self.core.q = {
            S: quote(S, name="重庆钢铁"),
            P: quote(P, name="平安银行"),
            "600010": quote("600010", name="*ST示例 B"),
            "600012": quote("600012", name="预存缩写", initials="  Mixed6 "),
            "600014": quote("600014", name="Ａ12中 国"),
        }

        def check_terms():
            eager = {
                c: snapshots.entry(q["name"], q, snapshots.normal(q.get("initials")) or None)
                for c, q in self.core.q.items()
            }
            for term in (
                "",
                "cqgt",
                "PAYH",
                "平安",
                "银行",
                "6000",
                "12",
                "６",
                "stslb",
                "中国",
                "Ａ12中",
                "mixed6",
                "YCSX",
                "ZZ",
                "重庆",
                "*ST",
                "贵州",
                "gzmt",
            ):
                with self.subTest(term=term):
                    query = dict(term=term, by="code")
                    expected = snapshots.page(eager, query, self.now, latest=self.core.q.get)
                    got = self.d.request("market50", query)
                    self.assertEqual(
                        [r["code"] for r in got["rows"]], [r["code"] for r in expected["rows"]]
                    )

        check_terms()
        self.core.q[S] = quote(S, name="贵州茅台")
        check_terms()

    def test_snapshot_ranks_and_personal_scope(self):
        self.start()
        self.now += timedelta(seconds=5)
        self.view([S, P])
        with patch.object(
            feeds, "fetch_quotes", return_value=[quote(S, 9.5, t=self.now, name="贵州茅台")]
        ):
            self.finish(VIEW)
        result = self.d.request("market50", dict(by="pct", side="up"))
        self.assertEqual([r["code"] for r in result["rows"]], [S, P])
        first = result["rows"][0]
        self.assertEqual(first["change"], -5)
        self.assertGreater(first["time"], first["rankedAt"])
        self.assertTrue(result["badge"]["issues"][VIEW])
        self.core.db.watch(S, "自选", "绝非行情数据")
        self.core.db.watch(P, "黑名单", "我的笔记")
        self.core.db.position(P, 12.0, 200)
        self.core.db.position("600000", 9.9, 400)
        found = self.d.request("market50", dict(scope="watch"))
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["rows"][0]["code"], S)
        self.assertNotIn("绝非行情数据", str(found))
        held = self.d.request("market50", dict(scope="held", by="code"))
        self.assertEqual(held["total"], 2)
        self.assertEqual(held["rows"][-1]["quality"], "无报价")
        with self.assertRaises(ValueError):
            self.d.request("market50", dict(scope="SQL"))
        self.assertFalse(self.core.q)

    def test_market_outage_preserves_only_a_still_fresh_snapshot(self):
        self.now = datetime.fromisoformat(DATE + " 10:01:00")
        directory = dict(names={P: "平安银行", S: "贵州茅台"})

        def take(rows):
            f = dict(snapshot(*rows), phase=timing.LIVE, observed=stamp(self.now))
            self.d.offer(directory, f)
            self.finish(CACHE)

        take([quote(S, t=self.now), quote(P, t=self.now)])
        self.d.focussed = [P]
        self.now += timedelta(seconds=30)
        take([quote(P, 10.1, t=self.now)])
        self.assertEqual(self.d.summary["count"], 2)
        self.assertEqual(self.d.quote(P)["price"], 10.1)
        self.assertIn("保留", str(self.d.issues))
        self.now += timedelta(seconds=130)
        take([quote(P, 10.2, t=self.now)])
        self.assertEqual(self.d.summary["count"], 1)
        self.assertEqual(self.d.quote(P)["price"], 10.2)

    def test_switch_aborts_stale_response_and_first_next_visible_tick_refreshes(self):
        self.start()
        self.view([S])
        old = self.b.jobs[VIEW]
        self.view([S])
        self.assertIs(old, self.b.jobs[VIEW])
        self.now += timedelta(seconds=5)
        self.view([P])
        self.assertTrue(old.is_set())
        self.d.receive(VIEW, "done", [quote(S, 9.0, t=self.now)], old)
        self.assertNotIn(S, self.d.prices)
        with patch.object(
            feeds, "fetch_quotes", return_value=[quote(P, 10.6, t=self.now), quote(S, t=self.now)]
        ):
            self.finish(VIEW)
        self.assertEqual(list(self.d.prices), [P])
        self.assertNotIn(VIEW, self.d.issues)
        self.view([P])
        self.assertFalse(self.b.jobs)
        self.now += timedelta(seconds=5)
        self.view([P], True)
        with patch.object(
            feeds, "fetch_quotes", return_value=[quote(P, 10.2, t=self.now - timedelta(seconds=10))]
        ) as call:
            self.finish(VIEW)
        call.assert_called_once_with([P], book=P, cancel=ANY)
        self.assertEqual(self.d.quote(P)["price"], 10.6)
        self.view([S])
        self.assertNotIn(VIEW, self.b.jobs)
        self.now += timedelta(seconds=5)
        self.d.poll(self.now)
        self.d.receive(VIEW, "error", "网络暂不可用", self.b.jobs[VIEW])
        self.assertIn(VIEW, self.d.issues)
        self.view([])
        self.assertFalse(self.b.jobs)
        self.assertNotIn(VIEW, self.d.issues)
        self.assertEqual(self.d.prices[P]["time"], stamp(self.now - timedelta(seconds=10)))

    def test_quote_cache_is_bounded_to_eight_pages_and_does_not_extend_core(self):
        self.start()
        for i in range(10):
            self.now += timedelta(seconds=5)
            codes = [f"60{n:04d}" for n in range(30 * i, 30 * i + 30)]
            self.view(codes)
            self.d.receive(VIEW, "done", [quote(c, t=self.now) for c in codes], self.b.jobs[VIEW])
        self.assertEqual(len(self.d.prices), 240)
        self.assertNotIn("600000", self.d.prices)
        self.assertFalse(self.core.q)

    def test_section_update_is_limited_and_preserves_local_import(self):
        original = dict(example.series()[8], source="本地 CSV", note="手动核对")
        self.core.save_bars(S, [original])

        def one(k, *args):
            return {"quote": quote(), "bars": example.series()}[k]

        with patch.object(company_profile, "_part", side_effect=one) as call:
            self.d.request("updateProfile50", dict(code=S, group="trend"))
            self.finish(DETAIL)
            self.assertCountEqual([a.args[0] for a in call.call_args_list], ["quote", "bars"])
            self.assertEqual(self.core.bars(S)[8], original)
            self.assertEqual(len(self.core.bars(S)), 61)
            self.assertFalse(self.db.execute("SELECT 1 FROM bars32 WHERE version>1 LIMIT 1").fetchone())
        with patch.object(
            company_profile, "_part", return_value={"rows": [example.report()], "partial": []}
        ) as call:
            self.d.request("updateProfile50", dict(code=S, group="report"))
            self.finish(DETAIL)
            self.assertEqual(call.call_count, 1)
            self.assertEqual(call.call_args.args[0], "finance")
            self.assertEqual(set(self.d.sections), {"quote", "bars", "finance"})
            self.assertEqual(
                self.d.request("profile50", dict(code=S))["finance"]["metrics"]["roe"], 16.3
            )
        with self.assertRaisesRegex(ValueError, "资料"):
            self.d.request("updateProfile50", dict(code=S, group=[]))

    def test_two_pass_close_after_history_counts_only_inserted_days(self):
        for early_bars in (True, False):
            with self.subTest(early_bars=early_bars):
                code = S if early_bars else P
                rows = example.series(code)
                self.core.db.save_bars(code, rows[:6])
                self.d.request("updateProfile50", dict(code=code, group="trend"))
                token = self.b.jobs[DETAIL]
                events = [("bars", rows, ""), ("quote", quote(code), "")]
                for event in events if early_bars else events[::-1]:
                    self.d.receive(DETAIL, "section", event, token)
                self.d.receive(DETAIL, "done", code, token)
                self.assertEqual(self.d.sections["bars"], "核对 61 根，补充 55 根")
                self.assertEqual(len(self.core.bars(code)), 61)
                self.assertEqual(self.core.bars(code)[-1]["date"], DATE)

    def test_report_before_slow_metrics_each_written_once_on_the_owner_thread(self):
        report = dict(
            SECURITY_CODE=S,
            SECURITY_NAME_ABBR="公司",
            REPORT_DATE="2026-09-30",
            CURRENCY="CNY",
            NOTICE_DATE="2026-10-22",
            ROEJQ=11,
        )
        value = dict(report, BOARD_NAME="行业", BOARD_CODE="123", TRADE_DATE=DATE, PE_TTM=5)
        other = dict(value, SECURITY_CODE=P, PE_TTM=6)
        payloads = [[report, dict(report, SECURITY_CODE=P)], [value], [], [], [], [other]]
        writes = []
        results = []

        def post(event, arg):
            self.d.receive(DETAIL, event, arg, token)
            if event == "financeBatch":
                page = self.d.request("profile50", dict(code=S))
                results.append((arg[0], page["finance"]["metrics"]["roe"]))
                self.assertEqual(page["active"], S)
                self.assertEqual(page["sections"]["finance"], "请求中")

        with (
            patch.object(statements, "_read", side_effect=payloads),
            patch.object(
                company_profile.fundamentals, "_save", wraps=company_profile.fundamentals._save
            ) as save,
        ):
            self.d.request("updateProfile50", dict(code=S, group="report"))
            token = self.b.jobs[DETAIL]
            answer = self.pending[DETAIL](token, post)
            self.d.receive(DETAIL, "done", answer, token)
            writes = [r for call in save.call_args_list for r in call.args[1]]
        self.assertEqual(results, [("财报", 11), ("估值", 11), ("同行估值", 11)])
        self.assertEqual([r["code"] for r in writes], [S, S, P])
        self.assertEqual(self.d.sections["finance"], "更新 3 条，3 项未取全")
        self.assertFalse(self.d.request("profile50", dict(code=S))["active"])

    def test_partial_financial_records_survive_cancellation_without_late_writes(self):
        self.d.request("updateProfile50", dict(code=S, group="report"))
        token = self.b.jobs[DETAIL]
        self.d.receive(DETAIL, "financeBatch", ("财报", [example.report(S)]), token)
        self.d.request("stopWork50", dict(name=DETAIL))
        self.d.receive(DETAIL, "financeBatch", ("财报", [example.report(S, roe=0)]), token)
        self.d.receive(DETAIL, "done", S, token)
        profile = self.d.request("profile50", dict(code=S))
        self.assertEqual(profile["finance"]["metrics"]["roe"], 16.3)
        self.assertEqual(profile["sections"]["finance"], "已停止")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM history30").fetchone()[0], 1)

    def test_invalid_bars_overwrite_nothing_mismatched_close_and_pending_auction(self):
        bars = example.series()
        changed = dict(bars[10], close=bars[10]["close"] + 0.01, source="本地 CSV")
        self.core.save_bars(S, [changed])
        self.assertIn("冲突", company_profile.save(self.core, S, "bars", bars))
        self.assertEqual(self.core.bars(S), [changed])
        for broken in (
            [dict(bars[2], code=S)],
            [dict(bars[3], source="未知")],
            list(reversed(bars)),
            [bars[2], bars[2]],
        ):
            self.assertIn("未通过", company_profile.save(self.core, P, "bars", broken))
            self.assertFalse(self.core.bars(P))
        self.assertIn("待确认", company_profile.save(self.core, P, "bars", bars))
        self.assertEqual(len(self.core.bars(P)), 60)

    def test_same_second_conflict_is_visible_and_not_used_for_depth_or_closing_bar(self):
        self.start()
        a = quote(S, 10.8, t=self.now, depth={"bids": [], "asks": []})
        b = quote(S, 10.3, t=self.now)
        self.d.prices[S] = b
        self.assertEqual(self.d.request("market50", dict(term=S))["rows"][0]["quality"], "报价冲突")
        with self.assertRaisesRegex(ValueError, "冲突"):
            self.d.request("adopt50", dict(code=S))
        self.now = example.D
        a["time"] = b["time"] = stamp(self.now)
        company_profile.save(self.core, S, "quote", a)
        self.assertIn("冲突", company_profile.save(self.core, S, "quote", b))
        self.d.prices.clear()
        d = self.d.request("profile50", dict(code=S))
        self.assertNotIn("depth", d["quote"])
        self.assertEqual(d["quote"]["quality"], "报价冲突")
        self.assertTrue(any("冲突" in flag for flag in d["flags"]))
        self.assertIn("待确认", company_profile.save(self.core, S, "bars", example.series()))
        self.assertEqual(len(self.core.bars(S)), 60)
        with self.assertRaises(ValueError):
            company_profile.save(self.core, S, "quote", quote(t=self.now + timedelta(seconds=2)))

    def test_detail_keeps_following_prices_while_other_sections_wait(self):
        self.start()
        self.d.request("updateProfile50", dict(code=S))
        token = self.b.jobs[DETAIL]
        self.view([S], True)
        self.assertNotIn(VIEW, self.b.jobs)  # direct quote request already in progress
        self.now += timedelta(seconds=1)
        self.d.receive(DETAIL, "section", ("quote", quote(S, 10.6, t=self.now), ""), token)
        self.view([S], True)
        self.assertNotIn(VIEW, self.b.jobs)
        self.now += timedelta(seconds=90)
        self.view([S], True)
        depth = dict(bids=[dict(price=10.49, qty=1200)], asks=[dict(price=10.51, qty=700)])
        with patch.object(feeds, "fetch_quotes", return_value=[quote(S, 10.5, t=self.now, depth=depth)]):
            self.finish(VIEW)
        self.assertIs(self.b.jobs[DETAIL], token)
        self.assertEqual(self.d.sections["finance"], "请求中")
        self.assertEqual(
            self.d.request("profileTicks50", dict(codes=[S]))["items"][0]["quote"]["depth"], depth
        )
        self.assertEqual(self.d.request("profile50", dict(code=S))["quote"]["price"], 10.5)
        self.now += timedelta(seconds=130)
        self.view([S], True)
        self.d.receive(VIEW, "error", "断线", self.b.jobs[VIEW])
        packet = self.d.request("profileTicks50", dict(codes=[S]))
        self.assertEqual(packet["items"][0]["quote"]["quality"], timing.STALE)
        self.assertTrue(packet["items"][0]["priceFlags"])
        self.d.request("stopWork50", dict(name=DETAIL))
        self.assertFalse(self.b.jobs)

    def test_compare_and_visible_deltas_exclude_unneeded_data(self):
        self.start()
        self.core.db.watch(S, "自选", "个人计划")
        self.core.db.save_bars(S, example.series())
        self.now += timedelta(seconds=10)
        self.d.cache_prices({S: quote(S, 10.50, t=self.now, depth=dict(asks=[], bids=[]))})
        whole = self.d.request("profile50", dict(code=S))
        with patch.object(
            company_profile.fundamentals, "_peers", side_effect=AssertionError("unneeded peer table")
        ):
            group = self.d.request("compare50", dict(codes=[S, P]))["items"][0]
            for key in ("name", "tech", "industry", "board", "flags"):
                self.assertEqual(group[key], whole[key])
            self.assertEqual(group["finance"]["metrics"], whole["finance"]["metrics"])
            for key in ("chart", "company", "localFacts", "news"):
                self.assertNotIn(key, group)
            self.assertNotIn("depth", group["quote"])
        self.assertIn("depth", whole["quote"])
        self.assertTrue(whole["tech"])
        with patch.object(company_profile, "page", side_effect=AssertionError("unneeded whole page")):
            tick = self.d.request("profileTicks50", dict(codes=[P, S]))
            self.assertEqual([r["code"] for r in tick["items"]], [P, S])
            self.assertEqual(tick["items"][1]["quote"]["price"], 10.50)
            self.assertNotIn("个人计划", str(tick))
            self.assertNotIn("depth", tick["items"][1]["quote"])
        for bad in [None, [], [S] * 2, [P, "/"], [S, {}], [f"{n:06}" for n in range(1, 7)]]:
            with self.assertRaises(ValueError):
                self.d.request("profileTicks50", dict(codes=bad))

    def test_visible_only_conflict_survives_redundant_snapshot(self):
        self.start()
        self.now += timedelta(seconds=20)
        q = quote(S, 10.2, t=self.now, depth=dict(asks=[], bids=[]))
        self.d.cache_prices({S: q})
        self.d.cache_prices({S: quote(S, 10.3, t=self.now)})
        self.d.cache_prices({S: q})
        tick = self.d.request("profileTicks50", dict(codes=[S]))["items"][0]
        self.assertEqual(tick["quote"]["price"], 10.2)
        self.assertNotIn("depth", tick["quote"])
        self.assertIn("冲突", tick["quote"]["quality"])
        with self.assertRaisesRegex(ValueError, "冲突"):
            self.d.request("adopt50", dict(code=S))
        self.now += timedelta(seconds=2)
        self.d.cache_prices({S: quote(S, 10.4, t=self.now)})
        self.assertEqual(
            self.d.request("profileTicks50", dict(codes=[S]))["items"][0]["quote"]["quality"],
            timing.LIVE,
        )


class SortedQuotes(unittest.TestCase):
    def setUp(self):
        self.now = datetime.fromisoformat(DATE + " 10:00:10")
        self.codes = [str(600000 + n) for n in range(67)]
        self.rows = {
            c: quote(
                c,
                10 + i / 100,
                t=self.now,
                open=10 + i / 100,
                low=9 + i / 100,
                high=11 + i / 100,
                volume=1_000_000 + 100 * i,
                amount=10_000_000 + 1000 * i,
                capYi=200 + i,
                peHint=-30 + i,
                pbHint=1 + i / 100,
                turnoverPct=i / 10,
            )
            for i, c in enumerate(self.codes[:-1])
        }
        self.directory = dict(names={c: "示例" for c in self.codes})

    def query(self, **opts):
        return snapshots.page(
            snapshots.index(self.directory, self.rows), opts, self.now, latest=self.rows.get
        )

    def order(self, **opts):
        return [r["code"] for p in range(1, 4) for r in self.query(page=p, **opts)["rows"]]

    def test_ascending_descending_all_pages_including_unquoted_at_end(self):
        for field in (
            "price",
            "pct",
            "amount",
            "volume",
            "open",
            "high",
            "low",
            "turnoverPct",
            "capYi",
            "peHint",
            "pbHint",
        ):
            with self.subTest(by=field):
                self.assertEqual(self.order(by=field, order="asc"), self.codes)
                self.assertEqual(self.order(by=field), self.codes[-2::-1] + self.codes[-1:])
        self.assertEqual(self.order(by="fall"), self.codes)
        self.assertEqual(self.order(by="code"), self.codes)
        self.assertEqual(self.order(by="code", order="desc"), self.codes[::-1])
        for opts in (dict(by="unknown"), dict(order="up"), dict(order=1), dict(by=[])):
            with self.assertRaises(ValueError):
                self.query(**opts)

    def test_missing_extension_stable_ties_and_unit_conflict(self):
        a, b, c = self.codes[:3]
        self.rows[a]["peHint"] = self.rows[b]["peHint"] = 12
        self.rows[c].pop("peHint")
        self.rows[a]["volume"] //= 100
        for direction in ("asc", "desc"):
            order = self.order(by="peHint", order=direction)
            self.assertEqual(order[-2:], [c, self.codes[-1]])
            self.assertEqual(order.index(a) + 1, order.index(b))
            self.assertEqual(self.order(by="volume", order=direction)[-2:], [a, self.codes[-1]])
        self.assertTrue(self.query(by="code")["rows"][0]["volumeConflict"])
        self.assertFalse(self.query(by="code")["rows"][1].get("volumeConflict"))

    def test_new_quotes_do_not_move_the_snapshot_or_supply_old_extensions(self):
        first = self.codes[0]
        revised = dict(
            self.rows[first],
            time=stamp(self.now + timedelta(seconds=3)),
            volume=3_000_000,
            amount=30_000_000,
        )
        revised.pop("peHint")
        result = snapshots.page(
            snapshots.index(self.directory, self.rows),
            dict(by="volume", order="asc"),
            self.now + timedelta(seconds=4),
            latest=lambda c: revised if c == first else self.rows[c],
        )
        row = result["rows"][0]
        self.assertEqual(row["code"], first)
        self.assertGreater(row["time"], row["rankedAt"])
        self.assertNotIn("peHint", row)
        self.assertEqual(row["volume"], 3_000_000)
