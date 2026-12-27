"""Optional five-day ChatGPT subscription exercise with a local TLS and SSE fixture.

Run with QT_QPA_PLATFORM=offscreen python -m tools.soak_subscription662
All grant rotations, quote observations, model outputs and usage receipts are synthetic.
The app's provider, desktop timer, ledger, partial-fill and daily review paths are real.
"""

import argparse
import json
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from radar.ai import audit as audit50
from radar.ai import chatgpt_responses as responses662
from radar.ai import chatgpt_session as subscription662
from radar.ai import decision_protocol
from radar.market import snapshots as market50
from tests.support.planfixture662 import ACCESS, CLIENT, MODEL, REFRESH, connected, stream, tokens
from tools.soak_transport50 import HOST, Stub, Wired


class SubscriptionStub(Stub):
    mime = "text/event-stream; charset=utf-8"

    def authorized(self, trial):
        assert self.client_address[0] == HOST
        if self.path == "/api/accounts/oauth/token":
            assert not self.headers.get("Authorization")
            assert self.headers["Content-Type"] == "application/x-www-form-urlencoded"
            length = int(self.headers["Content-Length"])
            assert 1 <= length < 2000
            fields = parse_qs(self.rfile.read(length).decode())
            assert fields == dict(
                client_id=[CLIENT],
                resource=[responses662.RESOURCE],
                grant_type=["refresh_token"],
                refresh_token=[trial.refresh],
            )
            trial.rotations += 1
            trial.access = ACCESS + str(trial.rotations)
            trial.refresh = REFRESH + str(trial.rotations)
            body = market50.dump(tokens(access_token=trial.access, refresh_token=trial.refresh)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            return False
        assert self.path == "/v1/responses"
        assert self.headers["Accept"] == "text/event-stream"
        assert self.headers["Authorization"] == "Bearer " + trial.access
        return True

    def pack(self, answer):
        text = answer["choices"][0]["message"]["content"]
        usage = answer["usage"]
        return stream(
            text,
            usage=dict(input_tokens=usage["prompt_tokens"], output_tokens=usage["completion_tokens"]),
        )


class Subscription(Wired):
    handler = SubscriptionStub

    def configure_model(self):
        profile = self.desk.models
        self.rotations = 0
        self.access, self.refresh = ACCESS, REFRESH
        self.subscription = profile.access.plan = connected()
        profile.request(
            "saveModel29",
            dict(
                provider="chatgpt",
                model=MODEL,
                enabled=True,
                cloud=True,
                consent=True,
                session=self.subscription.id,
            ),
        )
        assert profile.snapshot()["ready"] and not profile.snapshot()["hasKey"]

    def reply(self, *args, **kwargs):
        self.problem = "The subscription must never fall back to Chat Completions"
        raise AssertionError(self.problem)

    def fake_services(self, stack):
        super().fake_services(stack)
        destination = urlsplit(self.url)
        local = {
            k: f"https://{HOST}:{destination.port}" + urlsplit(v).path
            for k, v in responses662._ROUTES.items()
        }
        stack.enter_context(patch.dict(responses662._ROUTES, local))
        stack.enter_context(
            patch.object(
                subscription662, "time", SimpleNamespace(monotonic=self.elapsed, time=time.time)
            )
        )

    def answer(self, payload):
        assert payload["model"] == MODEL and payload["store"] is False and payload["stream"] is True
        assert set(payload) == {"model", "store", "stream", "instructions", "input", "text"}
        assert ACCESS not in str(payload) and REFRESH not in str(payload)
        assert len(payload["input"]) == 1
        user = payload["input"][0]
        assert user["role"] == "user"
        data = json.loads(user["content"])
        stage = "scout" if "part" in data else "decide"
        staged = self.rebalance and stage == "decide"
        assert bool(data.get("rebalance")) == staged
        assert payload["instructions"] == decision_protocol.prompt(stage, rebalance=staged)
        target = decision_protocol.schema(
            MODEL, stage, empty_review=data.get("emptyReview") is True, rebalance=staged
        )
        assert payload["text"] == dict(format={"type": "json_schema", **target})
        messages = [dict(role="system", content=payload["instructions"]), user]
        return self.decide(dict(messages=messages), data, stage, staged)

    def check(self):
        if self.now() >= self.end:
            s = audit50.read(self.desk.db)
            assert s["model"]["provider"] == "chatgpt"
            assert s["config"]["capital"] == 100000
            assert self.rotations >= self.days
            usage = self.subscription.status()["usage"]
            assert usage["calls"] == sum(self.counts.values())
            assert usage["reports"] == sum(x["reports"] for x in s["daily"])
            for table in ("evidence50", "experiments50"):
                for (body,) in self.desk.db.execute("SELECT body FROM " + table):
                    assert ACCESS not in body and REFRESH not in body
            print("verified simulated subscription", self.rotations, "rotations", usage, flush=True)
        super().check()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speed", type=int, default=24, choices=range(1, 61))
    parser.add_argument("--days", type=int, default=5, choices=(1, 2, 5))
    parser.add_argument("--outages", action="store_true")
    parser.add_argument("--encrypted", action="store_true")
    parser.add_argument("--lists", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        job = Subscription(args.speed, args.days, rebalance=True, outages=args.outages)
        job.lists = args.lists
        job.run(Path(tmp), encrypted=args.encrypted)
