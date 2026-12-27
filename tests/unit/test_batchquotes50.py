"""A prefetched quote batch must behave exactly like a streaming transaction."""

import random
import secrets
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from radar.base import database as sql41
from radar.market import store
from tests.unit.test_store import tick


class BatchQuotes(unittest.TestCase):
    def compare(self, encrypted):
        source = random.Random(177)
        if encrypted:
            sql41.activate(secrets.token_bytes(32))
            self.addCleanup(sql41.activate, None)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        streaming = store.Store(Path(tmp.name) / "stream.sqlite")
        batch = store.Store(Path(tmp.name) / "batch.sqlite")
        self.addCleanup(streaming.close)
        self.addCleanup(batch.close)
        codes = [str(600000 + i) for i in range(1100)]
        previous = [tick(code=c) for c in codes[::3]]
        incoming = [tick(10.25, 2, code=c) for c in codes]
        # Include a late print, a repair, a repeated stock, an older quote and a same-time conflict.
        for i in range(1600):
            c = source.choice(codes)
            part = source.randrange(6)
            extras = [
                dict(suspended=True),
                dict(volume=0),
                dict(time=""),
                dict(source="本地 CSV"),
                {},
                {},
            ][part]
            incoming.append(tick(10 + source.randrange(5) / 100, source.randrange(6), code=c, **extras))
        incoming.extend(
            [
                tick(11, 10, code=codes[-1], volume=0),
                tick(11, 10, code=codes[-1]),
                tick(12, 10, code=codes[-1]),
            ]
        )
        for db in [streaming, batch]:
            db.save_quotes(iter(previous))
        self.assertEqual(streaming.save_quotes(iter(incoming)), batch.save_quotes(incoming))
        self.assertEqual(streaming.quotes(), batch.quotes())
        command = "SELECT * FROM conflicts42 ORDER BY id"
        conflicts = list(map(tuple, batch.connection.execute(command)))
        self.assertTrue(conflicts)
        self.assertEqual(list(map(tuple, streaming.connection.execute(command))), conflicts)
        self.assertEqual(batch.quotes()[-1]["price"], 11)
        self.assertEqual(batch.quotes()[-1]["volume"], 100)
        if not encrypted:
            queries = []
            batch.connection.set_trace_callback(queries.append)
            try:
                batch.save_quotes(tuple(incoming))
            finally:
                batch.connection.set_trace_callback(None)
            self.assertEqual(
                sum(q.startswith("SELECT ") and "FROM quotes WHERE" in q for q in queries), 3
            )
        before = batch.quotes()
        with self.assertRaises(TypeError):
            batch.save_quotes(
                [tick(11, 11, code=c) for c in codes] + [tick(20, 15, code=codes[0], unknown=object())]
            )
        self.assertEqual(batch.quotes(), before)
        self.assertFalse(batch.connection.in_transaction)

    def test_regular(self):
        self.compare(False)

    def test_encrypted(self):
        self.compare(True)
