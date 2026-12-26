"""The upload allowlist is constrained by signatures, the source tag and explicit public filenames."""

import hashlib
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from test_update46 import fixture

from radar import safety41, update46
from radar import signature45 as sig

ROOT = Path(__file__).resolve().parents[1]


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "packaging" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


publish = script("publish")
audit = script("check_tree")


class Publication(unittest.TestCase):
    def test_public_links_and_channel(self):
        # A development milestone must link to the most recently shipped packages.
        # Once the release is cut, the changelog, build and download versions must agree.
        log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        version = re.search(r"(?m)^## (\d+\.\d+\.\d+) · ", log).group(1)
        self.assertEqual(update46.CHANNELS, publish.ALIASES)
        self.assertEqual(update46.RELEASES, f"https://github.com/{publish.REPO}/releases")
        page = (ROOT / "README.md").read_text(encoding="utf-8")
        if log.split("## ", 1)[1].startswith("开发中 · "):
            self.assertIn(f"{safety41.VERSION} 开发版", page.splitlines()[0])
            self.assertIn(f"当前正式版 {version}", page.splitlines()[0])
            self.assertGreater(
                tuple(map(int, safety41.VERSION.split("."))), tuple(map(int, version.split(".")))
            )
        else:
            self.assertEqual(version, safety41.VERSION)
            self.assertNotIn("开发版", page.splitlines()[0])
        self.assertEqual(set(re.findall(r"/releases/download/v([0-9.]+)/", page)), {version})
        self.assertIn(update46.RELEASES + "/latest", page)
        self.assertNotIn("downloads-v", page)
        for windows in (False, True):
            for name in update46.packages(version, windows):
                self.assertIn(f"{update46.RELEASES}/download/v{version}/{name}", page)
        for image in ("chart", "screener", "overview", "picker", "review", "ideas", "scorecard"):
            name = f"docs/images/{image}.png"
            self.assertIn(name, page)
            self.assertEqual(audit.policy(name, (ROOT / name).read_bytes()), "")

    def test_sensitive_content_detected_without_echoing_it(self):
        examples = (
            b"-----BEGIN " + b"PRIVATE KEY-----",
            b"ghp_" + b"X" * 40,
            b"version https://git-lfs.github.com/spec/v1\n",
            b"\0database",
            b"x" * (audit.MAX + 1),
        )
        for value in examples:
            result = audit.policy("radar/module.py", value)
            self.assertTrue(result)
            self.assertNotIn(value, result.encode())
        self.assertFalse(
            audit.policy(
                "packaging/" + publish.PUBLIC, (ROOT / "packaging" / publish.PUBLIC).read_bytes()
            )
        )

    def test_draft_is_append_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "expected.zip"
            path.write_bytes(b"fixture")
            asset = dict(
                name=path.name,
                state="uploaded",
                size=path.stat().st_size,
                digest="sha256:" + sig.digest(path),
            )
            tag = "v9.0.8"
            draft = dict(tag_name=tag, draft=True, prerelease=False, assets=[asset])
            self.assertEqual(publish.missing([path], draft, tag), [])
            self.assertEqual(publish.missing([path], draft | {"assets": []}, tag), [path])
            self.assertFalse(
                publish.missing([path], draft | {"draft": False}, tag, allow_published=True)
            )
            for change in (
                {"draft": False},
                {"prerelease": True},
                {"tag_name": "v9.0.7"},
                {"assets": [asset, asset]},
                {"assets": [asset | {"name": "extra.pem"}]},
                {"assets": [asset | {"state": "pending"}]},
                {"assets": [asset | {"size": 0}]},
                {"assets": [asset | {"digest": "sha256:" + "f" * 64}]},
            ):
                with self.assertRaises(ValueError):
                    publish.missing([path], draft | change, tag)

    def test_proofs_bind_both_platforms_to_same_git_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            key = Ed25519PrivateKey.generate()
            self.enterContext(patch.object(sig, "PUBLIC_KEY", key.public_key().public_bytes_raw()))
            self.enterContext(patch.object(publish, "ROOT", folder))
            (folder / "packaging").mkdir()
            pub = key.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
            (folder / "packaging" / publish.PUBLIC).write_bytes(pub)
            version = "9.0.8"
            docs = []
            for win, name in zip((False, True), publish.manifests(version)):
                body = b"fixture"
                raw = fixture(key, body, win)
                (folder / name).write_text(raw, encoding="ascii")
                docs.append(json.loads(raw))
                for item in docs[-1]["files"]:
                    (folder / item).write_bytes(body)
            (folder / publish.PUBLIC).write_bytes(pub)
            records, names = publish.tables(version, docs)
            for name, raw in records.items():
                (folder / name).write_bytes(raw)
            for name in names:
                (folder / name).write_bytes(key.sign((folder / name.removesuffix(".sig")).read_bytes()))
            proof = publish.proofs(version, folder, folder)
            with patch.object(publish, "command", return_value=b"b" * 40):
                result, checks = publish.validate(proof, folder)
                self.assertEqual(result, docs)
                self.assertIn(publish.PUBLIC, checks)
                with self.assertRaises(ValueError):
                    publish.validate(proof | {"manifests": proof["manifests"][::-1]}, folder)
            with patch.object(publish, "command", return_value=b"f" * 40), self.assertRaises(ValueError):
                publish.validate(proof, folder)
            self.assertIn(
                hashlib.sha256(b"fixture").hexdigest().encode(),
                publish.pointer(next(iter(result[0]["files"].values()))),
            )
