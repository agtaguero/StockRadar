"""Preflight the Linux package's local resources and release identifiers before freezing."""

import os
import re
import subprocess
import sys
import unittest
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

from radar.app.diagnostics import VERSION

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "ui"


class Resources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.files = []

    def handle_starttag(self, tag, attrs):
        props = dict(attrs)
        if tag == "link" and props.get("rel") == "stylesheet":
            self.files.append(props["href"])
        if tag == "script" and props.get("src") != "qrc:///qtwebchannel/qwebchannel.js":
            self.files.append(props["src"])


class ReleaseResources(unittest.TestCase):
    def test_complete_local_assets(self):
        page = Resources()
        page.feed((UI / "index.html").read_text(encoding="utf-8"))
        expected = [
            f.relative_to(UI).as_posix()
            for f in UI.rglob("*")
            if f.is_file() and f.suffix in (".css", ".js")
        ]
        self.assertEqual(Counter(page.files), Counter(expected))
        self.assertEqual(page.files[-1], "shared/app.js")

    def test_same_build_version(self):
        version = subprocess.check_output(
            ["bash", ROOT / "packaging/build-linux.sh", "--version"],
            text=True,
            env=dict(os.environ, PYTHON=sys.executable),
        ).strip()
        self.assertEqual(version, VERSION)
        for rel in (
            "README.md",
            "packaging/LINUX.md",
            "packaging/README.md",
            "packaging/THIRD-PARTY.md",
        ):
            with self.subTest(name=rel):
                self.assertIn(version, (ROOT / rel).read_text(encoding="utf-8").splitlines()[0])
        code = (UI / "shared/app.js").read_text(encoding="utf-8")
        self.assertIn(f"v{version}</span>", code)
        self.assertIn(f"StockRadar {version}", code)
        self.assertIn(
            f'VERSION = "{version}"',
            (ROOT / "tests/release/verify_release.py").read_text(encoding="utf-8"),
        )

    def test_current_plan_is_indexed_and_packaged(self):
        listing = subprocess.check_output(["bash", ROOT / "packaging/build-linux.sh", "--files"])
        files = set(listing.decode().rstrip("\0").split("\0"))
        version = VERSION.removesuffix(".0")
        index = (ROOT / "docs/ROADMAP.md").read_text(encoding="utf-8")
        self.assertIn("docs/ROADMAP.md", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertIn("AGENTS.md", files)
        self.assertIn("docs/ROADMAP.md", files)
        plans = {p.name for p in (ROOT / "docs").glob("plan-*.md")}
        for name in plans:
            self.assertIn("(" + name, index)
            self.assertIn(f"docs/{name}", files)
        rows = [row for row in index.splitlines() if f"| V{version} |" in row]
        self.assertTrue(any(any("(" + name in row for name in plans) for row in rows))

    def test_documentation_links_inside_package(self):
        # HTML-rendered repository links must work in place, as well as in the
        # documents copied to the top level of the two desktop distributions.
        docs = [*ROOT.glob("*.md"), *(ROOT / "packaging").glob("*.md"), *(ROOT / "docs").glob("*.md")]
        paths = {p.relative_to(ROOT).as_posix() for p in docs}
        paths.update(p.relative_to(ROOT).as_posix() for p in (ROOT / "docs/images").glob("*.png"))
        paths.add("packaging/dependencies.txt")
        installed = paths | {"LINUX.md", "THIRD-PARTY.md", "dependencies.txt"}
        cases = [(doc, doc.parent, paths) for doc in docs]
        cases.extend(
            (ROOT / "packaging" / name, ROOT, installed) for name in ("LINUX.md", "THIRD-PARTY.md")
        )
        for doc, base, targets in cases:
            for link in re.findall(r"\[[^\n\]]*\]\(([^)\n]+)\)", doc.read_text(encoding="utf-8")):
                if ":" in link or link.startswith("#"):
                    continue
                with self.subTest(name=doc.name, link=link, base=base):
                    rel = (base / link.partition("#")[0]).resolve().relative_to(ROOT).as_posix()
                    self.assertIn(rel, targets)
