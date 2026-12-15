"""Optional accelerated desktop week over authenticated loopback TLS, without outside access.

QT_QPA_PLATFORM=offscreen PYTHONPATH=. python tests/soak_transport50.py --days 5 --speed 24
Add --rebalance to repeat the same round trip with staged entries and partial exits.
All market observations, generated decisions, credentials and reported token counts are fixtures.
The timer, Qt renderer, model client, message framing, scheduling and ledger are the real components.
"""

import argparse
import json
import os
import socket
import tempfile
import threading
from collections import Counter, defaultdict
from datetime import timedelta
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import patch

from cloud_transport50 import HOST, PATH, Reply, temporary_server_cert
from soak_desktop50 import Trial
from test_cloud50 import PRIVATE, SECRET, SYMBOLS, decision

from radar import audit50, market50, modelprofile50, pilot50, transport29


class Stub(Reply):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        trial = self.server.trial
        try:
            assert self.path == PATH and self.client_address[0] == HOST
            assert self.headers.get("Authorization") == "Bearer " + SECRET
            assert self.headers.get("Content-Type") == "application/json"
            length = int(self.headers["Content-Length"])
            assert 0 < length < 320000
            raw = self.rfile.read(length)
            assert len(raw) == length and PRIVATE.encode() not in raw and SECRET.encode() not in raw
            answer = trial.answer(json.loads(raw.decode()))
            outgoing = market50.dump(answer).encode()
            chunked = trial.model.calls % 2 == 0
            trial.responses_by_kind["chunked" if chunked else "sized"] += 1
            trial.bytes_sent += length
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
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
            trial.problem = (
                f"local TLS fixture failed at request {sum(trial.counts.values())}: {type(exc).__name__}"
            )
            self.close_connection = True
            self.send_error(500)


class Wired(Trial):
    def __init__(self, speed, days, rebalance=False):
        super().__init__(speed, days)
        self.rebalance = rebalance
        self.plan.update(rebalance=int(rebalance))
        self.codes = defaultdict(set)
        self.counts = Counter()
        self.responses_by_kind = Counter()
        self.bytes_sent = 0
        self.entries = {}
        self.checked = Counter()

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
        target = pilot50.schema(
            payload["model"], stage, empty_review=data.get("emptyReview") is True, rebalance=staged
        )
        assert payload["response_format"] == dict(type="json_schema", json_schema=target)
        assert payload["reasoning_effort"] == ("none" if stage == "scout" else "low")
        day = str(self.now().date())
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
        self.counts[day] += 1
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
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        server = stack.enter_context(HTTPServer((HOST, 0), Stub))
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

    def check(self):
        if self.now() >= self.end:
            session = audit50.read(self.desk.db)
            assert len(self.counts) == self.days and len(self.responses_by_kind) == 2
            assert self.checked["anchors"] > 0 and self.checked["overnight"] >= 5 * (self.days - 1)
            assert self.checked["partial"] == (2 * (self.days - 1) if self.rebalance else 0)
            print("cross-checked purchase evidence", dict(self.checked), flush=True)
            for day in session["daily"]:
                assert self.codes[day["day"]] == set(SYMBOLS)
                assert self.counts[day["day"]] == day["calls"] == day["reports"]
                assert day["inputTokens"] == 30000 * day["calls"]
                assert day["outputTokens"] == 500 * day["calls"]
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
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        Wired(args.speed, args.days, args.rebalance).run(Path(tmp))
