import io
import json
import ssl
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from radar.app import core
from radar.app import diagnostics as s
from radar.market import maintenance
from radar.portfolio import workspace as cockpit35
from tests.support.file_permissions45 import assert_private


def manifest(**kwargs):
    return json.dumps(
        dict(product="StockRadar", version="4.10.0", arch="amd64", sha256="b" * 64) | kwargs
    ).encode()


@patch.object(s.host45, "WINDOWS", False)  # These fixtures model legacy Linux releases.
class Update(unittest.TestCase):
    def test_version_order(self):
        with patch.object(s, "VERSION", "4.9.0"):
            self.assertIn("更高", s.manifest(manifest())["result"])
        with patch.object(s, "VERSION", "5.0.0"):
            self.assertIn("较旧", s.manifest(manifest())["result"])
        future = f"{int(s.VERSION.split('.')[0]) + 1}.0.0"
        self.assertIn("更高", s.manifest(manifest(version=future))["result"])
        self.assertIn("相同", s.manifest(manifest(version=s.VERSION))["result"])
        self.assertIn("较旧", s.manifest(manifest(version="3.2.0"))["result"])
        for raw in (
            b"junk",
            b"[]",
            manifest(version="4.2"),
            manifest(sha256="abc"),
            manifest(product="another"),
            manifest(arch="arm64"),
        ):
            with self.assertRaises(ValueError):
                s.manifest(raw)

    def test_explicit_https_no_secrets(self):
        with patch.object(s, "build_opener") as opener:
            for url in [
                "http://example.invalid",
                "https://secret@example.invalid",
                "https://example.invalid?key=test",
                "",
                None,
            ]:
                with self.assertRaises(ValueError):
                    s.remote(url)
            opener.assert_not_called()
            opener.return_value.open.return_value = io.BytesIO(manifest())
            self.assertEqual(s.remote("https://example.invalid/version.json")["version"], "4.10.0")
            self.assertNotIn("cookie", str(opener.return_value.open.call_args).lower())
            opener.return_value.open.return_value = io.BytesIO(b"0" * 65537)
            with self.assertRaises(ValueError):
                s.remote("https://example.invalid/version.json")
            opener.return_value.open.side_effect = OSError("secret")
            with self.assertRaises(ValueError) as err:
                s.remote("https://example.invalid/version.json")
            self.assertNotIn("secret", str(err.exception))

    def test_local_deb_and_checksums(self):
        with tempfile.TemporaryDirectory() as h:
            root = Path(h)
            pkg = root / "stockradar.deb"
            pkg.write_bytes(b"offline fixture")
            data = root / "release.json"
            data.write_bytes(manifest())
            self.assertEqual(s.local(data)["version"], "4.10.0")
            with patch.object(
                subprocess, "run", return_value=SimpleNamespace(stdout="stockradar 3.2.0 amd64")
            ) as cmd:
                verify = s.local(pkg)
                self.assertFalse(verify["verified"])
                self.assertNotIn("-i", cmd.call_args.args[0])
                (root / "SHA256SUMS").write_text(verify["sha256"] + "  " + pkg.name + "\n")
                self.assertTrue(s.local(pkg)["verified"])
                pkg.write_bytes(b"tamper")
                with self.assertRaisesRegex(ValueError, "不一致"):
                    s.local(pkg)


class LocalHealth(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "private-dir"
        self.c = core.Core(self.home)
        self.addCleanup(lambda: self.c.db.close())
        self.b = SimpleNamespace(
            core=self.c,
            jobs={},
            services=SimpleNamespace(
                faults=[
                    dict(
                        detail="网络 https://local.invalid/test?credential=abc 600036 私密目录 /home/user/private-dir"
                    )
                ]
            ),
        )

    def test_positive_log_allowlist(self):
        r = s.reduced(self.b)
        target = self.home.parent / "file.json"
        s.export(target, self.home, r)
        raw = target.read_text()
        for v in ("private-dir", "600036", "credential", "abc", "invalid", "私密", "/home/user"):
            self.assertNotIn(v, raw)
        self.assertEqual(json.loads(raw)["issues"], {"网络与证书": 1})
        self.assertEqual(json.loads(raw)["errors"], [])
        self.assertGreater(json.loads(raw)["writeWait"]["calls"], 0)
        assert_private(self, target)
        with self.assertRaises(ValueError):
            s.export(target, self.home, r)
        with self.assertRaises(ValueError):
            s.export(self.home / "file.json", self.home, r)

    def test_backup_health_and_https_error(self):
        d = s.summary(self.b)
        self.assertGreater(d["space"]["total"], 0)
        self.assertFalse(s.inspect(self.home, "demo")[-1]["ok"])
        path = maintenance.create_backup(self.home, "demo")
        self.assertTrue(s.inspect(self.home, "demo")[-1]["ok"])
        with path.open("r+b") as stream:
            stream.seek(-1, 2)
            stream.write(bytes([path.read_bytes()[-1] ^ 1]))
        self.assertFalse(s.inspect(self.home, "demo")[-1]["ok"])
        with patch.object(ssl, "create_default_context", side_effect=OSError("failed")):
            self.assertFalse(s.health(self.home)[1]["ok"])

    def test_idle_layout_and_isolation(self):
        db = self.c.db.connection
        data = dict(
            nav="pinned",
            quick=["vault41", "star", "facts41", "", "market", "account37"],
            finder="j",
            prioritize=True,
        )
        cockpit35.save(db, data)
        self.assertEqual(cockpit35.preferences(db)["quick"], data["quick"])
        self.c.switch("live")
        self.assertEqual(cockpit35.preferences(self.c.db.connection)["nav"], "daily")
        self.c.switch("demo")
        self.assertEqual(self.c.state()["preferences35"]["finder"], "j")
        for args in (dict(quick=["missing"]), dict(finder="foo"), dict(nav=False)):
            with self.assertRaises(ValueError):
                cockpit35.save(self.c.db.connection, args)
        self.assertEqual(s.timeout(self.home), 15)
        s.idle(self.home, 30)
        self.assertEqual(s.timeout(self.home), 30)
        with self.assertRaises(ValueError):
            s.idle(self.home, 17)
