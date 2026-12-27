"""All signing tests use disposable test keys. Never open a publisher's private signing directory."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from radar.app import diagnostics as updates
from radar.base import release_signature as sig

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("stockradar_release", ROOT / "packaging/release.py")
release = importlib.util.module_from_spec(spec)
with patch.object(sys, "path", sys.path.copy()):
    spec.loader.exec_module(release)


def public_bytes(key):
    return key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )


class Authenticity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dir = self.root / "release"
        self.dir.mkdir()
        self.key = Ed25519PrivateKey.generate()
        self.patch = patch.object(sig, "PUBLIC_KEY", self.key.public_key().public_bytes_raw())
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.version = updates.VERSION
        self.names = sig.filenames(self.version)
        self.deb = self.dir / self.names[0]
        build = self.root / "data/DEBIAN"
        build.mkdir(parents=True)
        build.chmod(0o755)
        (build / "control").write_text(
            "Package: stockradar\nVersion: "
            + self.version
            + "\nSection: office\nArchitecture: amd64\nMaintainer: Test <build@example.invalid>\nDescription: offline fixture\n"
        )
        subprocess.run(
            ["dpkg-deb", "--build", "--root-owner-group", build.parent, self.deb],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        for name in self.names[1:]:
            (self.dir / name).write_bytes(b"%PDF-1.7 synthetic")
        self.files = release.metadata(self.dir, self.version)
        self.raw = release.build_manifest(self.files, "d" * 40, self.key)
        self.manifest = self.dir / release.MANIFEST
        self.sums = self.dir / "SHA256SUMS"
        self.sidecar = self.dir / (self.deb.name + ".sig")

    def test_signed_manifest_local_and_remote(self):
        self.assertFalse(updates.local(self.deb)["signed"])
        self.manifest.write_bytes(self.raw)
        self.assertTrue(updates.local(self.deb)["signed"])
        result = updates.local(self.manifest)
        self.assertTrue(result["signed"])
        self.assertFalse(result["verified"])
        self.assertEqual(result["direction"], "same")
        with patch.object(updates, "build_opener") as p:
            p.return_value.open.return_value.__enter__.return_value.read.return_value = self.raw
            self.assertTrue(updates.remote("https://example.invalid/release.json")["signed"])
        self.deb.write_bytes(self.deb.read_bytes() + b"changed")
        with self.assertRaises(ValueError):
            updates.local(self.deb)

    def test_identity_rotation_and_tampered_metadata(self):
        for key, value in (
            ("version", "9.99.1"),
            ("format", "none"),
            ("product", "other"),
            ("commit", "e" * 40),
            ("arch", "arm64"),
            ("signature", ""),
            ("sha256", "b" * 64),
            ("files", {}),
            ("fingerprint", "x"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                updates.manifest(json.dumps(json.loads(self.raw) | {key: value}))
        partial = json.loads(self.raw)
        del partial["signature"]
        with self.assertRaises(ValueError):
            updates.manifest(json.dumps(partial))
        with self.assertRaises(ValueError):
            updates.manifest(self.raw.replace(b"{", b'{"product":"StockRadar",', 1))
        with (
            patch.object(
                sig, "PUBLIC_KEY", Ed25519PrivateKey.generate().public_key().public_bytes_raw()
            ),
            self.assertRaises(ValueError),
        ):
            updates.manifest(self.raw)

    def test_raw_deb_signature_openssl_and_rejection(self):
        pub = self.root / "pub.pem"
        pub.write_bytes(public_bytes(self.key))
        self.sidecar.write_bytes(self.key.sign(self.deb.read_bytes()))
        self.assertTrue(updates.local(self.deb)["signed"])
        subprocess.run(
            [
                "openssl",
                "pkeyutl",
                "-verify",
                "-pubin",
                "-inkey",
                pub,
                "-rawin",
                "-in",
                self.deb,
                "-sigfile",
                self.sidecar,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        self.sidecar.write_bytes(b"0" * 64)
        with self.assertRaisesRegex(ValueError, "签名无效"):
            updates.local(self.deb)
        self.sidecar.unlink()
        self.sidecar.symlink_to(self.deb)
        with self.assertRaises(ValueError):
            updates.local(self.deb)

    def test_signed_checksums_and_legacy(self):
        self.sums.write_bytes(release.sums(self.files))
        result = updates.local(self.deb)
        self.assertTrue(result["verified"])
        self.assertFalse(result["signed"])
        (self.dir / "SHA256SUMS.sig").write_bytes(self.key.sign(self.sums.read_bytes()))
        self.assertTrue(updates.local(self.deb)["signed"])
        self.sums.write_bytes(self.sums.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "签名无效"):
            updates.local(self.deb)

    def test_sign_release_and_independent_verification(self):
        key = self.root / "key"
        key.write_bytes(
            self.key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        key.chmod(0o644)
        with self.assertRaises(ValueError):
            release.read_key(key, self.dir)
        key.chmod(0o600)
        with self.assertRaises(ValueError):
            release.read_key(key, self.root)
        mockroot = self.root / "checkout"
        (mockroot / "packaging").mkdir(parents=True)
        (mockroot / "packaging" / release.PUBLIC).write_bytes(public_bytes(self.key))
        self.sums.write_bytes(release.sums({n: self.files[n] for n in self.names[:-1]}))
        with (
            patch.object(release, "ROOT", mockroot),
            patch.object(release, "check_source", return_value="d" * 40),
            patch("builtins.print"),
        ):
            release.sign(self.dir, key)
            release.verify(self.dir)
            with self.assertRaises(ValueError):
                release.sign(self.dir, key)
            (self.dir / self.names[-1]).write_bytes(b"edited")
            with self.assertRaises(ValueError):
                release.verify(self.dir)
        self.assertEqual(
            {p.name for p in self.dir.iterdir()},
            set(self.names)
            | {"SHA256SUMS", "SHA256SUMS.sig", release.PUBLIC, release.MANIFEST, self.sidecar.name},
        )
        self.assertFalse(any(b"PRIVATE KEY" in p.read_bytes() for p in self.dir.iterdir()))

    def test_release_version_consistency(self):
        from tests.release.verify_release import VERSION
        from tests.upgrade.upgrade29 import TARGET

        self.assertEqual((VERSION, TARGET), (updates.VERSION, updates.VERSION))
        self.assertIn(
            "from radar.app.diagnostics import VERSION", (ROOT / "packaging/build-linux.sh").read_text()
        )
        self.assertIn("v" + updates.VERSION + "</span>", (ROOT / "ui/shared/app.js").read_text())
        for doc in (
            "README.md",
            "packaging/README.md",
            "packaging/LINUX.md",
            "packaging/print-guide.py",
        ):
            self.assertIn(updates.VERSION, (ROOT / doc).read_text(), doc)

    def test_pinned_key_and_source_policy(self):
        self.patch.stop()
        self.addCleanup(self.patch.start)
        public = (ROOT / "packaging" / release.PUBLIC).read_bytes()
        self.assertEqual(serialization.load_pem_public_key(public).public_bytes_raw(), sig.PUBLIC_KEY)
        for v in ("4.1", "00.0.0", "4/5/0", "../4.5.0", "+4.5.0"):
            with self.assertRaises(ValueError):
                sig.filenames(v)
        self.assertEqual(len(sig.fingerprint()), 64)
