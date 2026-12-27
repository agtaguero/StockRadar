"""Same opt-in scopes and business checks over the independent Responses route."""

import json
import unittest
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import chatgpt_responses as responses662
from radar.ai import decision_protocol
from radar.ai import format_check as trial50
from radar.ai import providers as model29
from radar.ai import research_chat as assistant29
from radar.ai import transport as transport29
from radar.strategy import strategy_drafts as language29
from radar.strategy.condition_parser import parse
from tests.support.planfixture662 import ACCESS, MODEL, REFRESH, Routes, connected, event, http, stream
from tests.unit import test_assistant29 as report
from tests.unit import test_cloud50 as market


class Wire(unittest.TestCase):
    def attach(self):
        self.account = self.b.plus.desks[model29].access
        self.plan = self.account.plan = connected()
        self.routes = Routes()
        patched = self.routes.stub()
        patched.start()
        self.addCleanup(patched.stop)
        self.addCleanup(self.account.detach)
        self.profile = dict(
            provider="chatgpt", model=MODEL, session=self.plan.id, enabled=True, cloud=True, consent=True
        )
        block = patch.object(transport29, "chat", side_effect=AssertionError("wrong billing path"))
        self.fallback = block.start()
        self.addCleanup(block.stop)
        self.addCleanup(self.fallback.assert_not_called)


class Reports(Wire):
    build = report.Assistant.build
    capture = report.Assistant.capture
    finish = report.Assistant.finish

    def test_guide_report_event_and_strategy_match_previews_and_local_validators(self):
        report.Assistant.setUp(self)
        self.attach()
        self.d.report["private_notes"] = market.PRIVATE
        self.call("saveModel29", self.profile)
        rule = parse("涨幅>0，止损5%")["rule"]
        for n, (query, answer) in enumerate(
            (
                (self.query, "[E1] 请核对样本与时间。"),
                (dict(purpose="guide", question="可以做什么？"), "[E1] 仅做研究和模拟。"),
                (dict(purpose="event", text="公司披露年度报告。"), "请阅读原公告并核对披露日期。"),
                (dict(purpose="strategy", text="涨幅>0，止损5%"), json.dumps(rule, ensure_ascii=False)),
            )
        ):
            self.routes.replies.append(http(stream(answer)))
            preview = self.call("previewAI29", query)
            self.assertEqual(n, len(self.routes.sent))
            self.assertNotIn(market.PRIVATE, str(preview))
            self.call("confirmAI29", dict(ticket=preview["ticket"], approved=True, user="禁止覆盖"))
            result = self.finish(assistant29.MODEL)
            self.assertEqual(result, answer)
            _, headers, payload = self.routes.packet(n)
            self.assertTrue(headers[0].startswith("POST /v1/responses "))
            self.assertEqual(payload["instructions"], preview["system"])
            self.assertEqual(payload["input"], [dict(role="user", content=preview["user"])])
            self.assertNotIn("text", payload)
            self.assertFalse(payload["store"])
        self.assertEqual(language29.model_draft(result, query["text"])["rule"], rule)
        self.assertEqual(self.plan.status()["usage"]["reports"], 4)
        self.assertFalse(self.b.plus.desks[model29].paper.snapshot()["enabled"])


class Paper(Wire):
    patch = market.Integration.patch
    quotes = market.Integration.quotes
    chat = market.Integration.chat
    configure = market.Integration.configure
    start = market.Integration.start
    turn = market.Integration.turn

    def setUp(self):
        market.Integration.setUp(self)
        self.attach()
        self.configure()

    def respond(self, host, raw):
        payload = json.loads(raw.split(b"\r\n\r\n", 1)[1])
        self.assertEqual(host, "api.openai.com")
        self.assertTrue(raw.startswith(b"POST /v1/responses "))
        self.assertEqual(set(payload), {"input", "instructions", "model", "store", "stream", "text"})
        self.assertNotIn(market.PRIVATE, str(payload))
        self.assertNotIn("持仓观察", str(payload))
        user = payload["input"][0]
        data = json.loads(user["content"])
        self.b.requests.append(data)
        if "part" in data:
            stage = "scout"
            codes = [r[0] for r in data["rows"]]
            self.seen.extend(codes)
            picks = (
                [dict(code=market.LAST, why="量价可复核", basis=["pct", "price"])]
                if market.LAST in codes
                else []
            )
            answer = dict(view="比较振幅与换手", picks=picks)
        else:
            stage = "decide"
            self.actions.append(data)
            answer = (
                market.decision(market.LAST)
                if data["day"] == 1
                else market.decision(market.LAST, "sell", 0)
                if data["day"] == 2
                else market.decision(orders=[], next=45)
            )
        self.assertEqual(
            payload["text"], dict(format={"type": "json_schema", **decision_protocol.schema(MODEL, stage)})
        )
        self.assertEqual(payload["instructions"], decision_protocol.prompt(stage))
        return http(stream(market.dump(answer), usage=dict(input_tokens=1000, output_tokens=200)))

    def test_full_five_day_contract_without_api(self):
        self.routes.hook = self.respond
        self.assertFalse(self.b.plus.desks[model29].snapshot()["enabled"])
        market.Integration.test_five_days_all_symbols_decisions_subsequent_fills_and_audit(self)
        self.assertEqual(self.plan.status()["usage"]["calls"], 50)
        self.assertEqual(len(self.routes.sent), 50)
        for (body,) in self.db.execute(
            "SELECT body FROM evidence50 UNION ALL SELECT body FROM experiments50"
        ):
            self.assertNotIn(ACCESS, body)
            self.assertNotIn(REFRESH, body)

    def test_quota_before_first_decision_pauses_and_never_replays(self):
        self.routes.replies.append(
            http(event("response.failed", dict(error=dict(code=responses662.LIMIT, message=REFRESH))))
        )
        self.start()
        self.b.drain()
        for _ in range(18):
            self.turn()
        state = audit50.read(self.db)
        self.assertEqual(len(self.routes.sent), 1)
        self.assertEqual(state["status"], "paused", state["message"])
        self.assertIn("用量", state["message"])
        self.assertNotIn(REFRESH, str(state))
        self.assertFalse(state["book"]["trades"])
        self.assertFalse(state["pending"])
        self.assertIsNone(self.d.auth)
        self.assertFalse(self.d.models.snapshot()["ready"])

    def test_trial_and_logout_cannot_start_a_round(self):
        self.routes.replies.append(http(stream(market.dump(market.decision(orders=[], next=45)))))
        view = self.d.request(trial50.PREVIEW, {})
        self.assertEqual(self.routes.sent, [])
        self.d.request(trial50.JOB, dict(check=view["check"], costs=True, confirm=True))
        self.b.drain()
        self.assertEqual(len(self.routes.sent), 1)
        self.assertTrue(self.d.trial.report)
        self.assertIsNone(audit50.read(self.db))
        preview = self.d.request("previewCloud50", {})
        self.account._change()
        with self.assertRaises(ValueError):
            self.d.request("authorizeCloud50", dict(check=preview["check"], costs=True, confirm=True))
        self.assertIsNone(audit50.read(self.db))
