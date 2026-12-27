"""Run the actual desktop desk against an in-memory provider. Never sign in or bill a user."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

from radar.ai import agent as agent662
from radar.ai import chatgpt_responses as responses662
from radar.ai import cloud_jobs
from radar.ai import providers as model29
from radar.ai import tool_protocol as protocol662
from radar.ai import tools as tools662
from radar.ai import transport as transport29
from radar.base import timing
from radar.strategy import formulas as formula26
from tests.support.planfixture662 import ACCESS, REFRESH, event, http, stream
from tests.unit.test_subscription662 import DeskCase
from tests.unit.test_tools662 import SCREEN, STRATEGY, SYMBOLS, conclusion, raw


class Research(DeskCase):
    def setUp(self):
        super().setUp()
        self.b.core.mode = "demo"
        self.b.core.q = {}
        self.agent = agent662.Desk(self.b)
        self.b.plus = SimpleNamespace(desks={model29: self.desk, agent662: self.agent})
        self.addCleanup(self.agent.detach)
        formula26.setup(self.db)
        self.db.executescript("""
            CREATE TABLE positions (code TEXT, cost REAL, qty INTEGER);
            INSERT INTO positions VALUES('600519',1234.4567,500);
            INSERT INTO positions VALUES('002463',45.6743,111);
            CREATE TABLE watch (code TEXT, group_name TEXT, note TEXT);
            INSERT INTO watch VALUES('002463','研究','内部昵称机密资料');
            INSERT INTO watch VALUES('600000','黑名单','别发出去');
        """)

    def op(self, action, **kw):
        return self.agent.request(agent662.OP, dict(action=action, **kw))

    def preview(self, **kw):
        return self.op("preview", **dict(dict(question="核对近期行情并说明风险。", steps=5), **kw))[
            "preview"
        ]

    def begin(self, **kw):
        preview = self.preview(**kw)
        self.op("start", ticket=preview["ticket"], confirm=True)
        return self.agent.task["id"]

    def perform(self):
        job = agent662.JOB
        token = self.b.jobs[job]

        def post(event, data):
            self.agent.receive(job, event, data, token)

        value = self.work[job](token, post)
        post("done", value)
        return self.agent.task

    def queue(self, *messages):
        self.routes.replies.extend(http(stream(m)) for m in messages)

    def test_exercise_while_model_is_disabled_and_late_repeat(self):
        with self.assertRaises(ValueError):
            self.preview()
        self.assertFalse(self.routes.sent)
        task = self.begin(exercise=True)
        with self.assertRaises(ValueError):
            self.begin()
        done = self.perform()
        self.assertEqual(done["status"], "done", done)
        self.assertEqual(len(done["items"]), 4)
        self.assertTrue(done["exercise"])
        self.assertFalse(self.routes.sent)
        with self.assertRaises(ValueError):
            self.op("clear", id="another-task")
        self.op("clear", id=task)
        self.assertIsNone(self.agent.task)

    def test_strict_subscription_selects_strategy_then_backtest_and_cites_no_out_of_band_data(self):
        plan = self.connect()
        action = self.begin(question="分析这两只股票的涨跌和策略适用性。")
        self.queue(
            raw("quote", dict(codes=SYMBOLS), "本轮特有目的说明"),
            raw("strategy", STRATEGY),
            raw("backtest", dict(codes=SYMBOLS, sessions=60, rule="draft")),
            raw("finish", conclusion("回测期末权益为 108508.77元。", "E3")),
        )
        with patch.object(transport29, "chat", side_effect=AssertionError):
            task = self.perform()
        self.assertEqual(task["status"], "done", task)
        self.assertEqual(task["turn"], 4)
        self.assertEqual([r["tool"] for r in task["items"]], ["quote", "strategy", "backtest"])
        self.assertEqual(task["draftId"], "E2")
        self.assertIn("108508.77元", str(task["summary"]))
        self.assertEqual(task["usage"]["reports"], 4)
        self.assertEqual(plan.status()["usage"]["calls"], 4)
        self.assertNotIn(agent662.JOB, self.b.jobs)
        self.assertEqual(len(self.routes.sent), 4)
        for n in range(4):
            host, headers, payload = self.routes.packet(n)
            self.assertEqual(host, "api.openai.com")
            self.assertTrue(headers[0].startswith("POST /v1/responses "))
            self.assertEqual(payload["text"]["format"]["type"], "json_schema")
            self.assertTrue(payload["text"]["format"]["strict"])
            question = json.loads(payload["input"][0]["content"])
            self.assertEqual(len(question["研究记录"]), n)
            self.assertNotIn("本轮特有目的说明", str(payload))
            for value in (
                "内部昵称机密资料",
                "别发出去",
                "1234.4567",
                "holdings",
                "paper",
                ACCESS,
                REFRESH,
            ):
                self.assertNotIn(value, str(payload))
            self.assertNotIn("tools", payload)
            self.assertNotIn("previous_response_id", payload)
            self.assertFalse(payload["store"])
            self.assertEqual("finish" in str(payload["text"]), bool(n))
        self.assertNotIn(ACCESS, str(self.b.send.call_args_list))
        self.assertNotIn(REFRESH, str(self.b.send.call_args_list))
        self.assertEqual(formula26.saved(self.db), [])
        for fields in (
            dict(id=action, evidence="E1", confirm=True),
            dict(id=action, evidence="E2", confirm=False),
            dict(id="unrelated", evidence="E2", confirm=True),
        ):
            with self.assertRaises(ValueError):
                self.op("saveDraft", name="明示保存", **fields)
        self.op("saveDraft", id=action, evidence="E2", confirm=True, name="明示保存", rule={"id": 9})
        stored = formula26.saved(self.db)
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["name"], "明示保存")
        self.assertEqual(stored[0]["stopLoss"], 6)
        with self.assertRaises(ValueError):
            self.op("saveDraft", id=action, evidence="E2", confirm=True, name="重复保存")
        self.assertEqual(len(formula26.saved(self.db)), 1)

    def test_private_scope_requires_preview_and_is_frozen_not_requeried(self):
        self.connect()
        preview = self.preview(holdings=True, watch=True)
        self.assertNotIn("别发出去", str(preview))
        self.assertNotIn("内部昵称", str(preview))
        self.assertEqual(preview["watch"], ["002463"])
        self.assertTrue(preview["holdings"])
        self.assertNotIn("1234.4567", str(preview))
        self.assertFalse(self.routes.sent)
        self.db.execute("DELETE FROM positions")
        self.op("start", ticket=preview["ticket"], confirm=True, question="覆盖问题", steps=8)
        self.queue(raw("holdings", {}), raw("screen", SCREEN), raw("finish", conclusion()))
        task = self.perform()
        self.assertEqual(task["status"], "done", task)
        self.assertEqual(task["question"], preview["question"])
        self.assertEqual(task["steps"], 5)
        rows = task["items"][0]["rows"]
        self.assertEqual(len(rows), 2)
        self.assertIn("%", str(rows))
        self.assertEqual([r["代码"] for r in task["items"][1]["rows"]], ["002463"])
        for i in range(3):
            data = self.routes.packet(i)[2]
            self.assertEqual("成本占比" in data["input"][0]["content"], i > 0)
            self.assertNotIn("内部昵称", str(data))
            self.assertNotIn("1234.4567", str(data))

    def test_tickets_one_use_discard_mode_lock_and_settings_invalidation(self):
        self.connect()
        for scenario in (
            "expired",
            "mismatch",
            "missing approval",
            "discard",
            "mode",
            "config",
            "detach",
        ):
            with self.subTest(scenario=scenario):
                before = self.preview()
                ticket = before["ticket"]
                if scenario == "expired":
                    with patch.object(timing, "preview_expired", return_value=True):
                        self.agent.poll()
                if scenario == "discard":
                    self.op("discard", ticket=ticket)
                if scenario == "mode":
                    self.b.core.mode = "live"
                if scenario == "config":
                    self.call("saveModel29", self.options())
                if scenario == "detach":
                    self.agent.detach()
                with self.assertRaisesRegex(ValueError, "预览已失效"):
                    self.op(
                        "start",
                        ticket="bad" if scenario == "mismatch" else ticket,
                        confirm=scenario != "missing approval",
                    )
                self.b.core.mode = "demo"
                with self.assertRaises(ValueError):
                    self.op("start", ticket=ticket, confirm=True)
                self.assertNotIn(agent662.JOB, self.b.jobs)
                self.assertFalse(self.routes.sent)

    def test_query_once_and_warn_if_only_one_of_the_named_stocks_has_cited_data(self):
        self.connect()
        self.begin(question="对比 600519 和 002463 的报价。", steps=5)
        self.queue(
            raw("quote", dict(codes=["600519"])),
            raw("quote", dict(codes=["600519"]), "同样的查询换个目的"),
            raw("finish", conclusion()),
        )
        task = self.perform()
        self.assertEqual(task["status"], "done", task)
        self.assertEqual(len(task["items"]), 1)
        self.assertEqual(task["summary"]["missing"], ["002463"])
        first = self.routes.packet(0)[2]
        self.assertNotIn('"screen"', json.dumps(first["text"]["format"]))
        self.assertEqual(json.loads(first["input"][0]["content"])["题中股票代码"], SYMBOLS)
        third = self.routes.packet(2)[2]
        self.assertEqual(
            third["text"]["format"]["schema"], protocol662.schema(("finish",), ("E1",))["schema"]
        )
        self.assertNotIn("同样的查询换个目的", str(third))

    def test_a_small_model_repeating_one_symbol_cannot_duplicate_the_lookup(self):
        self.connect()
        self.begin(steps=5, question="核对 002463 的估值和盈利。")
        self.queue(
            raw("fundamentals", dict(codes=["002463"])),
            raw("fundamentals", dict(codes=["002463"] * 5)),
            raw("finish", conclusion("请查看估值和财报。", "E1")),
        )
        task = self.perform()
        self.assertEqual(task["status"], "done", task)
        self.assertEqual([row["args"] for row in task["items"]], [{"codes": ["002463"]}])
        self.assertEqual(task["usage"]["reports"], 3)
        summary = self.routes.packet(2)[2]
        self.assertEqual(
            summary["text"]["format"]["schema"], protocol662.schema(("finish",), ("E1",))["schema"]
        )
        self.assertEqual(len(json.loads(summary["input"][0]["content"])["研究记录"]), 1)

    def test_missing_data_cannot_substantiate_a_report(self):
        self.connect()
        self.begin(steps=3)
        self.queue(raw("quote", dict(codes=["600999"])), raw("finish", conclusion()))
        task = self.perform()
        self.assertEqual(task["status"], "error", task)
        self.assertIn("没有取得可核对的记录", task["stage"])
        self.assertNotIn("summary", task)
        self.assertTrue(task["items"][0]["gaps"])

    def test_context_includes_only_once_available_private_tools_and_cited_stocks(self):
        self.connect()
        self.begin(steps=5, holdings=True, question="比较 600519 和 002463 在 20261225 的报价。")
        self.queue(
            raw("holdings", {}),
            raw("quote", dict(codes=["600519"])),
            raw("finish", conclusion(ref="E2")),
        )
        task = self.perform()
        self.assertEqual(task["status"], "done", task)
        self.assertEqual(task["summary"]["missing"], ["002463"])
        second = self.routes.packet(1)[2]
        self.assertNotIn('"holdings"', json.dumps(second["text"]["format"]))
        self.assertIn('"screen"', json.dumps(second["text"]["format"]))

    def test_ollama_only_receives_current_step_format_after_local_weight_check(self):
        config = model29._Config("ollama", "local:1b", "", "none", model29._Session(), model29._Limits())
        control = agent662.Control(threading.Event(), threading.Event(), threading.Event(), config)
        entry = dict(name=config.model, details=dict(format="gguf"))
        reply = raw("quote", dict(codes=SYMBOLS))
        with patch(
            "radar.ai.ollama._request",
            side_effect=[
                dict(models=[entry]),
                dict(entry, model_info=dict(architecture="qwen")),
                dict(done=True, message=dict(role="assistant", content=reply)),
            ],
        ) as route:
            self.assertEqual(agent662._ask(config, ("quote",), "核对报价", control, {}), reply)
        request = route.call_args.args[2]
        self.assertEqual(request["format"], protocol662.schema(("quote",))["schema"])
        self.assertNotIn("holdings", json.dumps(request))
        self.assertFalse(self.routes.sent)

    def test_bad_reference_can_only_retry_synthesis_once_within_bound(self):
        self.connect()
        self.begin(steps=5)
        self.queue(
            raw("screen", SCREEN),
            raw("finish", conclusion("目标高达 123456.557元", "E8")),
            raw("finish", conclusion()),
        )
        task = self.perform()
        self.assertEqual(task["status"], "done", task)
        third = self.routes.packet(2)[2]
        self.assertNotIn("123456.557", str(third))
        self.assertEqual(
            third["text"]["format"]["schema"], protocol662.schema(("finish",), ("E1",))["schema"]
        )
        self.assertEqual(len(self.routes.sent), 3)
        self.assertEqual(task["usage"]["inputTokens"], 42)

    def test_last_step_must_finish_and_two_bad_citations_block_synthesis(self):
        self.connect()
        for args in [
            [raw("finish", conclusion(ref="X1"))] * 2,
            [raw("quote", dict(codes=SYMBOLS)), raw("risk", dict(codes=SYMBOLS))],
        ]:
            action = self.begin(steps=3)
            self.queue(raw("screen", SCREEN), *args)
            task = self.perform()
            self.assertEqual(task["status"], "error")
            self.assertNotIn("summary", task)
            self.assertEqual(task["turn"], 3)
            self.assertTrue(task["items"])
            self.op("clear", id=action)
        self.assertEqual(len(self.routes.sent), 6)

    def test_rejects_unknown_or_unapproved_actions_no_action_or_output_replay(self):
        self.connect()
        for msg in (
            raw("holdings", {}),
            raw("paper", {}),
            raw("finish", conclusion()),
            raw("execute", dict(command="never-run-private")),
            raw("quote", dict(codes=SYMBOLS, url="https://invalid.test")),
        ):
            action = self.begin()
            self.queue(msg)
            with patch.object(tools662.Tools, "run", side_effect=AssertionError) as tool:
                result = self.perform()
                tool.assert_not_called()
            self.assertEqual(result["status"], "error")
            self.assertNotIn("never-run-private", str(result))
            self.assertNotIn("invalid.test", str(result))
            self.assertNotIn("summary", result)
            self.op("clear", id=action)

    def test_service_limit_after_one_round_never_falls_back(self):
        self.connect()
        self.begin()
        self.queue(raw("quote", dict(codes=SYMBOLS)))
        self.routes.replies.append(
            http(event("response.failed", dict(error=dict(code=responses662.LIMIT, message=REFRESH))))
        )
        with patch.object(transport29, "chat", side_effect=AssertionError) as fallback:
            result = self.perform()
            fallback.assert_not_called()
        self.assertEqual(result["status"], "error")
        self.assertEqual(len(result["items"]), 1)
        self.assertIn("用量", result["stage"])
        self.assertNotIn(REFRESH, str(result))
        self.assertFalse(self.desk.snapshot()["ready"])
        self.assertEqual(len(self.routes.sent), 2)

    def test_untrusted_local_error_not_displayed(self):
        self.connect()
        self.begin()
        with patch.object(tools662, "Tools", side_effect=OSError("/home/path/" + REFRESH)):
            task = self.perform()
        self.assertEqual(task["status"], "error")
        self.assertEqual(task["stage"], agent662.FAILED)
        self.assertFalse(self.routes.sent)

    def test_interrupted_after_completion_never_accept_late_reply(self):
        self.connect()
        action = self.begin()
        self.queue(raw("quote", dict(codes=SYMBOLS)), raw("finish", conclusion()))
        token = self.b.jobs[agent662.JOB]
        job = self.work[agent662.JOB]
        result = job(token, Mock())
        self.assertTrue(result["summary"])
        self.op("stop", id=action)
        self.agent.receive(agent662.JOB, "done", result, token)
        self.assertEqual(self.agent.task["status"], "stopped")
        self.assertNotIn("summary", self.agent.task)
        self.agent.detach()
        self.begin(exercise=True)
        self.agent.receive(agent662.JOB, "done", result, token)
        self.assertNotIn("summary", self.agent.task)
        self.assertEqual(self.agent.task["status"], "running")

    def test_pause_before_send_and_abort_while_paused_no_outbound(self):
        self.connect()
        key = self.begin()
        self.op("pause", id=key)
        self.assertTrue(self.agent.paused.is_set())
        seen = threading.Event()

        def run_worker():
            seen.set()
            return self.perform()

        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(run_worker)
            self.assertTrue(seen.wait(2))
            self.assertFalse(pending.done())
            self.op("stop", id=key)
            self.assertEqual(pending.result(3)["status"], "stopped")
        self.assertFalse(self.routes.sent)

    def test_pause_during_connect_defers_the_same_turn_without_sending_twice(self):
        plan = self.connect()
        key = self.begin()
        ready, go, blocked = (threading.Event() for _ in range(3))
        self.queue(raw("quote", dict(codes=SYMBOLS)), raw("finish", conclusion()))
        connect = transport29.HTTPSConnection.connect

        def delayed(conn):
            connect(conn)
            if not ready.is_set():
                conn.sock.close.side_effect = blocked.set
                ready.set()
                go.wait(3)

        with (
            patch.object(transport29.HTTPSConnection, "connect", delayed),
            ThreadPoolExecutor(1) as pool,
        ):
            pending = pool.submit(self.perform)
            try:
                self.assertTrue(ready.wait(3))
                self.op("pause", id=key)
                go.set()
                self.assertTrue(blocked.wait(3))
                self.assertFalse(pending.done())
                self.assertEqual(len(self.routes.sent), 1)
                self.assertEqual(self.routes.sent[0][1], b"")
                self.op("resume", id=key)
                task = pending.result(5)
                self.assertEqual(task["status"], "done", task)
                self.assertEqual(len(self.routes.sent), 3)
                self.assertEqual(len(task["items"]), 1)
                self.assertEqual(plan.status()["usage"]["calls"], 2)
            finally:
                self.b.jobs.get(agent662.JOB, threading.Event()).set()
                go.set()

    def test_pause_during_stream_holds_local_step_until_resume(self):
        self.connect()
        key = self.begin()
        reading = threading.Event()
        unblock = threading.Event()
        invoked = threading.Event()
        first = raw("quote", dict(codes=SYMBOLS))
        second = raw("finish", conclusion())

        def server(host, data):
            if not reading.is_set():
                reading.set()
                unblock.wait(2)
                return http(stream(first))
            return http(stream(second))

        self.routes.hook = server
        actual = tools662.Tools.run

        def mark(*args):
            invoked.set()
            return actual(*args)

        with patch.object(tools662.Tools, "run", mark), ThreadPoolExecutor(1) as pool:
            pending = pool.submit(self.perform)
            try:
                self.assertTrue(reading.wait(3))
                self.op("pause", id=key)
                unblock.set()
                self.assertFalse(invoked.wait(0.25))
                self.assertEqual(len(self.routes.sent), 1)
                self.op("resume", id=key)
                self.assertEqual(pending.result(5)["status"], "done")
                self.assertTrue(invoked.is_set())
            finally:
                self.b.jobs.get(agent662.JOB, threading.Event()).set()
                unblock.set()

    def test_explicit_model_revocation_and_lock_invalidate_active_worker(self):
        self.connect()
        self.begin()
        self.desk.disconnect_plan()
        task = self.perform()
        self.assertNotIn("summary", task)
        self.assertFalse(self.routes.sent)
        self.agent.detach()
        self.begin(exercise=True)
        job = self.work[agent662.JOB]
        token = self.b.jobs[agent662.JOB]
        self.agent.detach()
        self.assertTrue(token.is_set())
        result = job(token, Mock())
        self.agent.receive(agent662.JOB, "done", result, token)
        self.assertIsNone(self.agent.task)
        self.assertNotIn(agent662.JOB, self.b.jobs)

    def test_paper_scan_and_rate_limit_waits_are_interruptible(self):
        self.connect()
        self.b.jobs[cloud_jobs.MARKET] = threading.Event()
        action = self.begin()
        self.assertTrue(self.agent.priority.is_set())
        self.b.jobs.pop(cloud_jobs.MARKET)
        self.agent.poll()
        self.assertFalse(self.agent.priority.is_set())
        self.desk._limits.wait = Mock(return_value=30)
        started = threading.Event()
        self.b.send.side_effect = lambda **kw: started.set() if self.desk._limits.wait.called else None
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(self.perform)
            try:
                self.assertTrue(started.wait(3))
            finally:
                self.op("stop", id=action)
            self.assertEqual(pending.result(2)["status"], "stopped")
        self.assertFalse(self.routes.sent)
