"""Exercise http.client over in-memory streams without any sockets, models or listeners."""

import io
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from unittest.mock import Mock, patch

from radar.ai import ollama as local20

NAME = "qwen2.5:7b"
ENTRY = dict(name=NAME, model=NAME, details={"format": "gguf"})
TAGS = dict(models=[ENTRY])
SHOW = dict(
    details=ENTRY["details"], model_info={"general.architecture": "qwen2"}, capabilities=["completion"]
)
EVIDENCE = "演示 · 收盘 12.30 元"
QUESTION = "有哪些数据缺口？"


def reply(text="缺少成交量，无法判断。", **extra):
    return dict(done=True, message=dict(role="assistant", content=text), **extra)


class Incoming(io.RawIOBase):
    """A short or stalled HTTP response waits for the client's socket shutdown."""

    def __init__(self, body, waiting):
        self.stream = io.BytesIO(body)
        self.waiting = waiting
        self.interrupted = threading.Event()

    def readable(self):
        return True

    def readinto(self, target):
        count = self.stream.readinto(target)
        if not count:
            self.waiting.set()
            if not self.interrupted.wait(2):
                raise AssertionError("客户端未断开停滞的请求")
        return count


class LocalAssistant(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.responses = []
        self.peers = []
        self.waiting = threading.Event()

        def connect(conn):
            self.assertEqual((conn.host, conn.port), ("127.0.0.1", 11434))
            response = self.responses.pop(0)
            if not isinstance(response, bytes) and response is not None:
                body = json.dumps(response).encode("utf-8")
                response = f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body
            incoming = Incoming(response or b"", self.waiting)
            conn.sock = Mock(request=bytearray())
            conn.sock.makefile.return_value = io.BufferedReader(incoming)
            conn.sock.sendall.side_effect = conn.sock.request.extend
            conn.sock.shutdown.side_effect = lambda how: incoming.interrupted.set()
            self.peers.append(conn.sock)

        hook = patch.object(HTTPConnection, "connect", connect)
        hook.start()
        self.addCleanup(hook.stop)

    def explain(self, model=NAME, question=QUESTION, evidence=EVIDENCE):
        return local20.explain(model, question, evidence, self.cancel)

    def test_only_local_weights_and_exact_request(self):
        with patch.dict(
            "os.environ", HTTP_PROXY="http://example.invalid", OLLAMA_HOST="example.invalid"
        ):
            self.responses = [TAGS, SHOW, reply()]
            self.assertEqual(self.explain(), "缺少成交量，无法判断。")
        calls = [peer.request.split(b"\r\n\r\n") for peer in self.peers]
        self.assertEqual(
            [headers.splitlines()[0] for headers, body in calls],
            [b"GET /api/tags HTTP/1.1", b"POST /api/show HTTP/1.1", b"POST /api/chat HTTP/1.1"],
        )
        self.assertEqual(calls[0][1], b"")
        self.assertEqual(json.loads(calls[1][1]), {"model": NAME})
        request = json.loads(calls[2][1])
        system, user = request.pop("messages")
        self.assertEqual(system["role"], "system")
        for phrase in ("编造行情", "保证收益", "交易指令"):
            self.assertIn(phrase, system["content"])
        self.assertEqual(user["role"], "user")
        self.assertEqual(json.loads(user["content"]), dict(question=QUESTION, evidence=EVIDENCE))
        self.assertEqual(set(request), {"stream", "model", "think", "options"})
        self.assertEqual(request["model"], NAME)
        self.assertFalse(request["stream"])
        self.assertLessEqual(request["options"]["num_predict"], 1024)

    def test_cloud_and_unknown_entries_hidden(self):
        rows = [ENTRY, ENTRY, None, {}, dict(name="no-details"), dict(ENTRY, model="other")]
        for name in ("gpt:120b-CLOUD", "my-cloud", "http://server/qwen", "<img>", "../x"):
            rows.append(dict(ENTRY, model=name, name=name))
        for flags in (
            dict(remote_host="https://example.invalid"),
            dict(remote_model="gpt"),
            dict(cloud=True),
        ):
            rows.append(dict(name="alias", details=ENTRY["details"], **flags))
        rows.append(dict(name="trusted/local:v1", details={"format": "safetensors"}))
        self.responses = [dict(models=rows)]
        self.assertEqual(local20.models(self.cancel), [NAME, "trusted/local:v1"])

    def test_chunked_response_still_checks_total_size(self):
        body = json.dumps(TAGS).encode()
        chunks = [body[:10], body[10:]]
        raw = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
        raw += b"".join(f"{len(part):x}\r\n".encode() + part + b"\r\n" for part in chunks)
        self.responses = [raw + b"0\r\n\r\n"] * 2
        self.assertEqual(local20.models(self.cancel), [NAME])
        with (
            patch.object(local20, "_MAX_BYTES", len(body) - 2),
            self.assertRaisesRegex(RuntimeError, "过大"),
        ):
            local20.models(self.cancel)

    def test_recheck_before_chat_rejects_alias_removed_and_embedding(self):
        for responses in (
            [dict(models=[])],
            [TAGS, dict(SHOW, remote_model="remote")],
            [TAGS, dict(SHOW, details=dict(format="gguf", remote_host="remote"))],
            [TAGS, dict(SHOW, details=dict(format="gguf", parent_model="gpt:120b-cloud"))],
            [TAGS, dict(SHOW, model_info={})],
            [TAGS, dict(SHOW, capabilities=["embedding"])],
        ):
            self.responses = responses
            with self.assertRaises(ValueError):
                self.explain()
        self.assertTrue(all(QUESTION.encode() not in peer.request for peer in self.peers))

    def test_invalid_inputs_and_precancel_do_not_connect(self):
        for item in ("x:cloud", "x:70b-cloud", "file:///x", "foo@host", "host:11434/a", 5, None):
            with self.assertRaises(ValueError):
                self.explain(model=item)
        for args in (
            dict(question="  "),
            dict(question="a" * 601),
            dict(question="证券账号为12345"),
            dict(question="帮我买入"),
            dict(question="请编造行情"),
            dict(evidence={}),
            dict(evidence="a" * 6001),
        ):
            with self.assertRaises(ValueError):
                self.explain(**args)
        self.cancel.set()
        with self.assertRaises(InterruptedError):
            self.explain()
        self.assertFalse(self.peers)

    def test_no_redirects_and_bounded_malformed_or_failed_responses(self):
        for response in (
            b"HTTP/1.1 302 Found\r\nLocation: https://remote.invalid\r\n\r\n",
            b"HTTP/1.1 500 Error\r\nContent-Length: 6\r\n\r\nsecret",
            b"HTTP/1.1 200 OK\r\nContent-Length: 1\r\n\r\n!",
            b"HTTP/1.1 200 OK\r\nContent-Length: 99\r\n\r\n" + b" " * 99,
            dict(error="secret"),
            dict(models=123),
        ):
            self.responses = [response]
            with patch.object(local20, "_MAX_BYTES", 64), self.assertRaises(RuntimeError) as failure:
                local20.models(self.cancel)
            self.assertNotIn("secret", str(failure.exception))
        with patch.object(HTTPConnection, "connect", side_effect=ConnectionRefusedError()):
            with self.assertRaisesRegex(RuntimeError, "127.0.0.1"):
                local20.models(self.cancel)

    def test_refuses_unsafe_or_incomplete_answers(self):
        for response in (
            reply(""),
            reply("过" * 1801),
            reply("<script>alert(1)</script>"),
            reply("[指令](javascript:...)"),
            reply("建议立即买入"),
            reply("保证 收益"),
            reply("涨幅 12.30%"),
            reply("最新价为 999 元"),
            reply("代码 600000"),
            reply(done_reason="length"),
            dict(done=False),
            dict(done=True, message=dict(role="assistant", content="请确认", tool_calls=[{}])),
        ):
            self.responses = [TAGS, SHOW, response]
            with self.assertRaises(RuntimeError):
                self.explain()

    def test_cross_check_quotes_against_evidence_only(self):
        evidence = "2025-12-17 样本 000001，收盘 1,234.50 元，涨跌 -0.80%"
        answer = "样本 000001 收盘 1234.5 元，涨跌 −0.80%。历史表现不能保证收益。"
        self.responses = [TAGS, SHOW, reply(answer)]
        self.assertEqual(self.explain(evidence=evidence), answer)
        for text in ("涨跌 +0.80%", "样本 100001", "收盘价 99.90 元"):
            self.responses = [TAGS, SHOW, reply(text)]
            with self.assertRaisesRegex(RuntimeError, "无法从摘要核对"):
                self.explain(question="是否收盘 99.90 元？", evidence=evidence)

    def test_cancel_closes_stalled_chat_before_headers(self):
        self.responses = [TAGS, SHOW, None]
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.explain)
            self.assertTrue(self.waiting.wait(2))
            peer = self.peers[-1]
            self.assertIn(b"/api/chat", peer.request)
            self.cancel.set()
            with self.assertRaises(InterruptedError):
                future.result(timeout=2)
            peer.shutdown.assert_called_once()

    def test_timeout_interrupts_slow_body_after_connection_close_header(self):
        self.responses = [b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 999\r\n\r\n{"]
        with patch.object(local20, "_INFO_TIMEOUT", 0.1), self.assertRaisesRegex(RuntimeError, "超时"):
            local20.models(self.cancel)
        self.assertIn(b"/api/tags", self.peers[0].request)
        self.peers[0].shutdown.assert_called_once()


if __name__ == "__main__":
    unittest.main()
