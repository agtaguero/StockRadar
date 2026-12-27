"""Offline fixtures for the public channel. The release private key is never needed."""

import base64
import hashlib
import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from radar.app import diagnostics as safety41
from radar.app import releases as u
from radar.app import update_controller as updater46
from radar.base import channels as channels34
from radar.base import host as host45
from radar.base import release_signature as sig

CDN = (
    "https://release-assets.githubusercontent.com/github-production-release-asset/1494884865/" + "a" * 36
)


def fixture(key, payload, windows, version="9.0.8"):
    item = dict(bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest())
    data = dict(
        product="StockRadar",
        version=version,
        arch="amd64",
        sha256=item["sha256"],
        format=sig.FORMAT,
        fingerprint=sig.fingerprint(),
        commit="b" * 40,
        files=dict.fromkeys(sig.filenames(version, windows=windows), item),
    )
    if windows:
        data["platform"] = "windows"
    data["signature"] = base64.b64encode(key.sign(sig.canonical(data))).decode()
    return json.dumps(data)


class Response(io.BytesIO):
    def __init__(self, data, headers=None, status=200):
        super().__init__(data)
        self.status = status
        self.headers = headers if headers is not None else {"Content-Length": str(len(data))}


class Channel(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.stop = threading.Event()
        self.key = Ed25519PrivateKey.generate()
        self.enterContext(patch.object(sig, "PUBLIC_KEY", self.key.public_key().public_bytes_raw()))
        self.payload = b"demo" * 90000
        self.manifest = fixture(self.key, self.payload, host45.WINDOWS)

    def download(self, raw=None, progress=lambda i: None, index=0):
        return u.download(self.folder, raw or self.manifest, host45.WINDOWS, index, self.stop, progress)

    def test_https_and_version_binding(self):
        for windows in (False, True):
            route = u.ReleaseRedirect(u.CHANNELS[windows])
            start = route.url
            versioned = start.replace("latest/download", "download/v9.0.8")
            req = Request(start, headers={"Authorization": "test"})
            forwarded = route.redirect_request(req, None, 302, "", {}, versioned)
            self.assertEqual(forwarded.full_url, versioned)
            self.assertIsNone(forwarded.get_header("Authorization"))
            cdn = route.redirect_request(forwarded, None, 302, "", {}, CDN + "?example=1")
            self.assertEqual(cdn.full_url, CDN + "?example=1")
            with self.assertRaises(ValueError):
                route.redirect_request(cdn, None, 302, "", {}, CDN)
            for newurl in [
                versioned.replace("https:", "http:"),
                versioned.replace("agtaguero", "other"),
                versioned.replace("9.0.8", "9.0.9-rc1"),
                versioned + "?url=other",
                versioned.replace("github.com", "github.com.example.com"),
                versioned.replace("github.com", "guest@github.com"),
                CDN,
            ]:
                with self.subTest(url=newurl), self.assertRaises(ValueError):
                    u.ReleaseRedirect(route.name).redirect_request(req, None, 302, "", {}, newurl)
            for target in (
                CDN.replace("1494884865", "1111"),
                CDN + "#frag",
                CDN.replace(".com", ".com.net"),
            ):
                with self.assertRaises(ValueError):
                    u.ReleaseRedirect(route.name, "9.0.8").redirect_request(
                        forwarded, None, 302, "", {}, target
                    )

    def test_signed_channel_both_platforms(self):
        for windows in (False, True):
            raw = fixture(self.key, self.payload, windows)
            for tag in ("9.0.8", "9.0.9"):

                def fake(route):
                    route.version = tag
                    from unittest.mock import Mock

                    return Mock(open=lambda req, timeout: Response(raw.encode()))

                with patch.object(u, "build_opener", side_effect=fake):
                    if tag == "9.0.8":
                        self.assertEqual(u.latest(windows, self.stop), raw)
                    else:
                        with self.assertRaisesRegex(ValueError, "标签"):
                            u.latest(windows, self.stop)
            with self.assertRaisesRegex(ValueError, "当前系统"):
                u.read_manifest(raw, not windows)
        with (
            patch.object(u.platform, "machine", return_value="arm64"),
            self.assertRaisesRegex(ValueError, "amd64"),
        ):
            u.latest(False, self.stop)

    def test_no_legacy_downgrades_or_local_file_selection(self):
        legacy = {k: v for k, v in json.loads(self.manifest).items() if k in sig.LEGACY}
        with patch.object(u, "build_opener") as network:
            for raw in (
                json.dumps(legacy),
                self.manifest.replace("9.0.8", "9.0.9"),
                fixture(self.key, self.payload, host45.WINDOWS, safety41.VERSION),
                fixture(self.key, self.payload, host45.WINDOWS, "4.0.0"),
                fixture(self.key, self.payload, not host45.WINDOWS),
            ):
                with self.assertRaises(ValueError):
                    self.download(raw)
            for idx in (True, False, -1, 2, "0", "../file", None):
                with self.assertRaises(ValueError):
                    self.download(index=idx)
            network.assert_not_called()
        self.assertFalse((self.folder / "updates").exists())

    def test_reuse_and_recheck_on_both_formats(self):
        for idx in (0, 1):
            counts = []
            with patch.object(u, "build_opener") as opener:
                opener.return_value.open.return_value = Response(self.payload)
                path = self.download(progress=counts.append, index=idx)
                self.assertEqual(path.name, u.packages("9.0.8", host45.WINDOWS)[idx])
                self.assertEqual(path.read_bytes(), self.payload)
                self.assertEqual(counts[-1], len(self.payload))
                self.assertEqual(counts, sorted(counts))
                self.assertEqual(self.download(index=idx), path)
                self.assertEqual(opener.return_value.open.call_count, 1)
                url = opener.return_value.open.call_args.args[0].full_url
                self.assertEqual(url, f"{u.RELEASES}/download/v9.0.8/{path.name}")
            path.write_bytes(b"?" + self.payload[1:])
            item = json.loads(self.manifest)["files"][path.name]
            with self.assertRaisesRegex(ValueError, "变动"):
                u.verify_file(path, item)
            with patch.object(u, "build_opener") as opener:
                opener.return_value.open.return_value = Response(self.payload)
                self.assertEqual(self.download(index=idx), path)
                self.assertEqual(path.read_bytes(), self.payload)

    def test_corrupt_truncated_oversized_and_cancelled(self):
        for reply in [
            Response(self.payload + b"x", {}),
            Response(self.payload[:-1], {}),
            Response(b"x" + self.payload[1:]),
            Response(b"test"),
            Response(self.payload, {"Content-Encoding": "gzip"}),
            Response(self.payload, status=206),
        ]:
            with patch.object(u, "build_opener") as opener, self.assertRaises(ValueError):
                opener.return_value.open.return_value = reply
                self.download()
        with patch.object(u, "build_opener") as opener, self.assertRaises(u.Cancelled):
            opener.return_value.open.return_value = Response(self.payload)
            self.download(progress=lambda total: self.stop.set())
        self.assertFalse(list(f for f in self.folder.rglob("*") if f.is_file()))

    def test_interrupt_and_write_failure_close_before_cleanup(self):
        # Enforce Windows sharing semantics on Linux too, including failed fsync.
        opened = {}
        original = tempfile.NamedTemporaryFile
        unlink = Path.unlink

        def create(**kwargs):
            handle = original(**kwargs)
            opened[Path(handle.name)] = handle
            return handle

        def remove(path, **kwargs):
            if path in opened:
                self.assertTrue(opened[path].closed)
            return unlink(path, **kwargs)

        with (
            patch.object(tempfile, "NamedTemporaryFile", create),
            patch.object(Path, "unlink", remove),
            patch.object(u, "build_opener") as opener,
        ):
            opener.return_value.open.side_effect = OSError("offline")
            with self.assertRaisesRegex(ValueError, "连接"):
                self.download()
            with patch.object(u.os, "fsync", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(OSError, "disk full"):
                    u.atomic_write(self.folder, "manifest.json", b"test")
            self.assertEqual(len(opened), 2)
            self.assertFalse(any(path.exists() for path in opened))
            self.assertFalse((self.folder / "manifest.json").exists())

    def test_failure_messages_do_not_echo_requests(self):
        for issue in (
            OSError("private_info"),
            HTTPError("https://example.org/?private_info", 403, "private_info", {}, None),
        ):
            with patch.object(u, "build_opener") as opener:
                opener.return_value.open.side_effect = issue
                with self.assertRaises(ValueError) as err:
                    u.latest(host45.WINDOWS, self.stop)
                self.assertNotIn("private_info", str(err.exception))
        with patch.object(u, "build_opener") as opener, self.assertRaises(ValueError):
            opener.return_value.open.return_value = Response(b" " * 65537, {})
            u.latest(host45.WINDOWS, self.stop)

    @unittest.skipIf(os.name == "nt", "Windows reparse points covered by file permission tests")
    def test_folder_and_output_cannot_be_symlinks(self):
        outside = self.folder / "external"
        outside.mkdir(mode=0o700)
        link = self.folder / "updates"
        link.symlink_to(outside)
        with self.assertRaises(ValueError):
            self.download()
        link.unlink()
        path, _, _ = u.destination(self.folder, self.manifest, host45.WINDOWS, 0, create=True)
        target = outside / "keep"
        target.write_text("unchanged")
        path.symlink_to(target)
        with self.assertRaises(ValueError):
            self.download()
        self.assertEqual(target.read_text(), "unchanged")

    def test_daily_throttle_and_opt_out(self):
        path = self.folder / u.PREFS
        values = updater46.settings(path)
        now = 1900000000
        self.assertTrue(updater46.due(values, now))
        values["attempt"] = now
        channels34.write(path, values)
        self.assertFalse(updater46.due(updater46.settings(path), now + 86399))
        self.assertTrue(updater46.due(updater46.settings(path), now + 86400))
        values["enabled"] = False
        channels34.write(path, values)
        self.assertFalse(updater46.due(updater46.settings(path), now + 86400))
        channels34.write(path, dict(enabled="true"))
        with self.assertRaises(ValueError):
            updater46.settings(path)
