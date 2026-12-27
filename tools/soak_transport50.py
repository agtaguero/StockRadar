"""Optional accelerated desktop week over authenticated loopback TLS, without outside access.

QT_QPA_PLATFORM=offscreen python -m tools.soak_transport50 --days 5 --speed 24
Add --rebalance to repeat the same round trip with staged entries and partial exits.
Add --outages to inject a 429 and an unsupported trade justification each day.
Alternatively, use --slow to delay valid replies, including one timeout per day.
--slow --speed 1 --days 1 uses the real 90-second client deadline.
Add --encrypted to exercise an encrypted profile and verify persisted results.
All market observations, generated decisions, credentials and reported token counts are fixtures.
The timer, Qt renderer, model client, message framing, scheduling and ledger are the real components.
"""

import argparse
import json
import os
import socket
import tempfile
import threading
import traceback
from collections import Counter, defaultdict
from datetime import timedelta
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import patch

from radar.ai import audit as audit50
from radar.ai import capabilities as modelprofile50
from radar.ai import decision_inputs as pilot50
from radar.ai import decision_protocol
from radar.ai import transport as transport29
from radar.market import snapshots as market50
from tests.integration.cloud_transport50 import HOST, PATH, Reply, temporary_server_cert
from tests.unit.test_cloud50 import PRIVATE, SECRET, SYMBOLS, decision
from tools.soak_desktop50 import Trial


class Stub(Reply):
    protocol_version = "HTTP/1.1"

    mime = "application/json; charset=utf-8"

    def authorized(self, trial):
        assert self.path == PATH and self.client_address[0] == HOST
        assert self.headers.get("Authorization") == "Bearer " + SECRET
        return True

    def pack(self, answer):
        return market50.dump(answer).encode()

    def do_POST(self):
        trial = self.server.trial
        self.late = False
        try:
            if not self.authorized(trial):
                return
            assert self.headers.get("Content-Type") == "application/json"
            length = int(self.headers["Content-Length"])
            assert 0 < length < 320000
            raw = self.rfile.read(length)
            assert len(raw) == length and PRIVATE.encode() not in raw and SECRET.encode() not in raw
            request = json.loads(raw.decode())
            answer = trial.answer(request)
            trial.bytes_sent += length
            if trial.slow:
                self.late = trial.delay_reply(request, answer)
            if answer is None:
                self.send_response(429)
                self.send_header("Content-Length", "0")
                self.send_header("Retry-After", "180")
                self.send_header("Connection", "close")
                self.end_headers()
                return
            outgoing = self.pack(answer)
            chunked = trial.model.calls % 2 == 0
            trial.responses_by_kind["chunked" if chunked else "sized"] += 1
            self.send_response(200)
            self.send_header("Content-Type", self.mime)
            self.send_header("Connection", "close")
            if chunked:
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                # Split even inside multibyte characters. The application must decode the full body.
                for i in range(0, len(outgoing), 43):
                    block = outgoing[i : i + 43]
                    self.wfile.write(f"{len(block):x}\r\n".encode() + block + b"\r\n")
                self.wfile.write(b"0\r\n\r\n")
            else:
                self.send_header("Content-Length", str(len(outgoing)))
                self.end_headers()
                self.wfile.write(outgoing)
        except Exception as exc:
            if self.late and isinstance(exc, OSError):
                # A client that stopped waiting can already have closed this TLS socket.
                self.close_connection = True
                return
            # A later count mismatch must not hide an assertion inside the test server.
            where = traceback.extract_tb(exc.__traceback__, limit=-1)[0]
            trial.problem = (
                f"local TLS fixture failed at request {sum(trial.counts.values())}: "
                f"{type(exc).__name__} in {where.name} line {where.lineno}"
            )
            print(trial.problem, flush=True)
            self.close_connection = True
            self.send_error(500)


class Wired(Trial):
    handler = Stub

    def __init__(self, speed, days, rebalance=False, outages=False, slow=False):
        super().__init__(speed, days)
        self.rebalance = rebalance
        self.plan.update(rebalance=int(rebalance))
        self.codes = defaultdict(set)
        self.counts = Counter()
        self.responses_by_kind = Counter()
        self.bytes_sent = 0
        self.entries = {}
        self.checked = Counter()
        self.outages = outages
        self.slow = slow
        self.faults = {}
        if outages:
            self.expected_errors = 2
            self.missing_bills = 1
        if slow:
            self.expected_errors = self.missing_bills = 1

    def delay_reply(self, request, answer):
        data = json.loads(request["messages"][1]["content"])
        day = str(self.now().date())
        if "part" in data:
            self.delay(12 + 4 * (data["part"] % 6))
            return False
        first = data["rows"][0]["at"]
        if day not in self.faults:
            response = json.loads(answer["choices"][0]["message"]["content"])
            assert response["orders"]
            self.faults[day] = dict(first=first, number=sum(self.counts.values()), sent=data["now"])
            self.delay(102)
            print("delayed order sent after deadline", self.now(), flush=True)
            return True
        row = self.faults[day]
        if "retried" not in row:
            assert first > row["first"] and "formatReminder" not in data
            row["retried"] = data["now"]
            print("new observation after timeout", row, flush=True)
        self.delay(10 + 6 * (self.model.calls % 7))
        return False

    def inject(self, data, day, stage):
        """Fail one batch and the first decision, then verify the next eligible request."""
        if day not in self.faults:
            assert stage == "scout" and data["part"] == 1 and "formatReminder" not in data
            self.faults[day] = dict(
                busy=self.now(), batch=data["rows"], number=sum(self.counts.values())
            )
            self.model.calls += 1
            return True, None
        record = self.faults[day]
        if "retried" not in record:
            assert stage == "scout" and data["part"] == 1 and "formatReminder" not in data
            assert record.pop("batch") == data["rows"]
            record["retried"] = (self.now() - record["busy"]).total_seconds()
            print("measured service retry", day, record["retried"], flush=True)
            assert record["retried"] >= 180
        if stage == "decide" and "invalid" not in record:
            assert "formatReminder" not in data
            self.model.calls += 1
            record.update(invalid=self.now(), old=data["rows"][0]["at"], nr=self.model.calls)
            obj = decision(data["rows"][0]["code"], next=9, rescan=False)
            order = obj["orders"][0]
            if self.rebalance:
                order.update(sellQty=0)
            order.update(why=PRIVATE, basis=["price", "absent"])
            return True, dict(
                choices=[
                    dict(
                        finish_reason="stop", message=dict(role="assistant", content=market50.dump(obj))
                    )
                ],
                usage=dict(prompt_tokens=30000, completion_tokens=500),
            )
        if stage == "decide" and "corrected" not in record:
            record["corrected"] = (self.now() - record["invalid"]).total_seconds()
            print("measured decision retry", day, record["corrected"], flush=True)
            assert record["corrected"] >= 90 and data["rows"][0]["at"] > record["old"]
            assert data["formatReminder"] == pilot50.REMINDERS["proof"]
        else:
            assert "formatReminder" not in data
        return False, None

    def verify_entries(self, data):
        """The fixture holds at most two lots per code. Verify against previous wire payloads."""
        references = data.get("entryChecks", [])
        assert {x["code"] for x in references} == set(data["positions"])
        rows = {row["code"]: row for row in data["rows"]}
        fills = {(a["code"], a["time"]): a for a in data["activity"] if a["action"] == "buy"}
        for ref in references:
            code = ref["code"]
            row = rows[code]
            anchors = ref["anchors"]
            assert len(anchors) == ref["lotCount"] <= 2
            assert sum(a["remaining"] for a in anchors) == data["positions"][code]["qty"]
            assert row["heldTrough"] <= row["price"] <= row["heldPeak"]
            assert round(100 * (row["price"] / row["heldPeak"] - 1), 3) == row["fromHeldPeakPct"]
            for anchor in anchors:
                fill = fills[code, anchor["opened"]]
                assert anchor["fillYuan"] == fill["price"] and 0 < anchor["remaining"] <= fill["qty"]
                old = self.entries[code, anchor["decision"]]
                assert anchor["basis"] == [
                    dict(field=k, value=old[k], asof=old["at"]) for k in ("price", "pct")
                ]
                assert old["at"] < anchor["opened"] <= row["at"] <= data["now"]
                self.checked["anchors"] += 1
                self.checked["overnight"] += int(anchor["opened"][:10] < row["at"][:10])
                self.checked["partial"] += int(anchor["remaining"] != fill["qty"])

    def answer(self, payload):
        system, user = payload["messages"]
        assert system["role"] == "system" and user["role"] == "user"
        assert payload["model"] == modelprofile50.DEFAULT
        assert payload.get("max_completion_tokens") == 2048 and not payload["stream"]
        data = json.loads(user["content"])
        stage = "scout" if "part" in data else "decide"
        staged = self.rebalance and stage == "decide"
        assert bool(data.get("rebalance")) == staged
        target = decision_protocol.schema(
            payload["model"], stage, empty_review=data.get("emptyReview") is True, rebalance=staged
        )
        assert payload["response_format"] == dict(type="json_schema", json_schema=target)
        assert payload["reasoning_effort"] == ("none" if stage == "scout" else "low")
        return self.decide(payload, data, stage, staged)

    def decide(self, payload, data, stage, staged):
        day = str(self.now().date())
        self.counts[day] += 1
        if self.outages:
            injected, reply = self.inject(data, day, stage)
            if injected:
                return reply
        if stage == "scout":
            assert data["day"] == day
            assert not set(data) & {"entryChecks", "activity", "positions", "account"}
            selected = self.codes[day]
            batch = {row[0] for row in data["rows"]}
            assert len(batch) == len(data["rows"]) and not batch.intersection(selected)
            selected.update(batch)
        else:
            assert self.codes[day] == set(SYMBOLS)
            self.verify_entries(data)
        response = super().reply(self.url, SECRET, payload, threading.Event())
        if staged:
            response["choices"][0]["message"]["content"] = market50.dump(self.staged(data))
        if stage == "decide":
            rows = {row["code"]: row for row in data["rows"]}
            for order in json.loads(response["choices"][0]["message"]["content"])["orders"]:
                if order["side"] == "buy":
                    self.entries[order["code"], sum(self.counts.values())] = rows[order["code"]]
        return response

    @staticmethod
    def staged(data):
        held = data["positions"]
        names = sorted(held)
        orders = []

        def buy(c):
            item = decision(c, amount=12000)["orders"][0]
            orders.append(dict(item, sellQty=0))

        if any(p["sellableQty"] for p in held.values()):
            assert all(p["sellableQty"] >= 1000 for p in held.values())
            for i, c in enumerate(names):
                # Sell 300 from two older batches and the entire third position.
                # The second exit will consume each remaining pair of FIFO lots.
                qty = 300 if len(names) == 3 and i < 2 else held[c]["sellableQty"]
                orders.append(dict(decision(c, "sell", 0)["orders"][0], sellQty=qty))
        elif not held:
            for c in sorted(q["code"] for q in data["rows"])[-3:]:
                buy(c)
        elif all(held[c]["extraYuan"] >= 12000 for c in names):
            assert len(held) == 3 and not any(p["sellable"] for p in held.values())
            for c in names[:2]:
                buy(c)
        return decision(orders=orders, next=9, rescan=False)

    def reply(self, address, key, payload, cancel):
        assert address == "https://api.openai.com/v1/chat/completions" and key == SECRET
        return self.wire(self.url, SECRET, payload, cancel)

    def fake_services(self, stack):
        connect, self.wire = socket.create_connection, transport29.chat
        super().fake_services(stack)
        if self.slow and self.speed != 1:
            # Simulated time and wall-clock HTTP deadlines must progress together.
            stack.enter_context(patch.object(transport29, "_TIMEOUT", transport29._TIMEOUT / self.speed))
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        server = stack.enter_context(HTTPServer((HOST, 0), self.handler))
        server.trial = self
        lifetime = timedelta(seconds=self.period * self.days / self.speed + 180)
        context, cert = temporary_server_cert(folder, lifetime)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        self.url = f"https://{HOST}:{server.server_port}{PATH}"
        stack.enter_context(patch.dict(os.environ, {"SSL_CERT_FILE": cert}))

        def local_only(address, *args, **kw):
            if address != (HOST, server.server_port):
                self.outside.append("socket")
                raise AssertionError("only the test fixture is allowed")
            return connect(address, *args, **kw)

        stack.enter_context(patch.object(socket, "create_connection", local_only))
        worker = threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True)
        worker.start()
        stack.callback(worker.join, 5)
        stack.callback(server.shutdown)

    def verify_usage(self, session, day):
        """Each accepted usage receipt must map to a single reserved request."""
        date = day["day"]
        rows = self.desk.db.execute(
            "SELECT kind,number FROM evidence50 WHERE owner=? AND substr(time,1,10)=? "
            "AND kind IN ('request','usage','error') ORDER BY id",
            (session["id"], date),
        )
        ids = defaultdict(list)
        for kind, number in rows:
            ids[kind].append(number)
        missing = set(ids["request"]) - set(ids["usage"])
        expected = {self.faults[date]["number"]} if self.missing_bills else set()
        counts = dict(
            day=date,
            received=self.counts[date],
            reserved=day["calls"],
            reported=day["reports"],
            errors=ids["error"],
            missing=sorted(missing),
        )
        print("usage by request", counts, flush=True)
        assert self.counts[date] == day["calls"] == day["reports"] + self.missing_bills, counts
        assert len(ids["request"]) == len(set(ids["request"])) == day["calls"], counts
        assert len(ids["usage"]) == len(set(ids["usage"])) == day["reports"], counts
        assert set(ids["usage"]) <= set(ids["request"]) and missing == expected, counts
        assert day["inputTokens"] == 30000 * day["reports"]
        assert day["outputTokens"] == 500 * day["reports"]

    def check(self):
        assert not self.problem, self.problem
        if self.now() >= self.end:
            session = audit50.read(self.desk.db)
            assert len(self.counts) == self.days and len(self.responses_by_kind) == 2
            assert self.checked["anchors"] > 0 and self.checked["overnight"] >= 5 * (self.days - 1)
            assert self.checked["partial"] == (2 * (self.days - 1) if self.rebalance else 0)
            print("cross-checked purchase evidence", dict(self.checked), flush=True)
            for day in session["daily"]:
                assert self.codes[day["day"]] == set(SYMBOLS)
                self.verify_usage(session, day)
                if self.slow:
                    late = self.faults[day["day"]]
                    assert late["sent"] < late["retried"]
                    assert all(t["decision"] != late["number"] for t in session["book"]["trades"])
                    assert "lastFailure" not in day and day["errors"] == 1
                if self.outages:
                    record = self.faults[day["day"]]
                    assert record["corrected"] >= 90 and record["retried"] >= 180
                    assert not any(t["decision"] == record["nr"] for t in session["book"]["trades"])
                    assert "lastFailure" not in day and day["errors"] == 2
                    print(
                        "verified delays", day["day"], record["retried"], record["corrected"], flush=True
                    )
            if self.outages:
                assert all(
                    PRIVATE not in raw and SECRET not in raw
                    for (raw,) in self.desk.db.execute("SELECT body FROM evidence50")
                )
            if self.rebalance:
                trades = session["book"]["trades"]
                sales = [r for r in trades if r["side"] == "卖出"]
                assert sum(len(t["allocations"]) == 2 for t in sales) == 2 * (self.days - 1)
                assert sum(t["afterQty"] > 0 for t in sales) == 2 * (self.days - 1)
                assert all(t["sellableAfter"] == 0 for t in trades if t["side"] == "买入")
                if self.days == 5:
                    study = audit50.same_plan(self.desk.db, session["id"])
                    assert study["totals"]["included"] == 1, study["rows"]
                    assert all(d["impact"]["net"] is not None for d in session["daily"])
                print("staged order checks passed", len(sales), "sales", flush=True)
            print(
                "synthetic HTTPS",
                dict(self.counts),
                dict(self.responses_by_kind),
                self.bytes_sent,
                "request bytes",
                flush=True,
            )
        super().check()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speed", type=int, default=24, choices=range(1, 61))
    parser.add_argument("--days", type=int, default=5, choices=(1, 2, 5))
    parser.add_argument("--rebalance", action="store_true")
    fault = parser.add_mutually_exclusive_group()
    fault.add_argument("--outages", action="store_true")
    fault.add_argument("--slow", action="store_true")
    parser.add_argument("--encrypted", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        Wired(args.speed, args.days, args.rebalance, args.outages, args.slow).run(
            Path(tmp), encrypted=args.encrypted
        )
