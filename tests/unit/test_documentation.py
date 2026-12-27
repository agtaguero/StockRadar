"""Offline navigation and distribution checks for the project's Markdown and UI."""

import posixpath
import re
import runpy
import unittest
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
ANCHOR = re.compile(r"""<a\s+(?:id|name)=["']([^"']+)["']""", re.IGNORECASE)


def local_target(page, href):
    url = urlsplit(href)
    if url.scheme or url.netloc:
        return None
    path = posixpath.join(posixpath.dirname(page), unquote(url.path)) if url.path else page
    return posixpath.normpath(path), unquote(url.fragment)


def markdown(page):
    """Read inline links, explicit IDs and GitHub-style headings used by the guides."""
    links = []
    explicit, headings = set(), set()
    fence = None
    for number, line in enumerate((ROOT / page).read_text(encoding="utf-8").splitlines(), 1):
        if marker := re.match(r"^ {0,3}(```|~~~)", line):
            if not fence:
                fence = marker[1]
            elif marker[1] == fence:
                fence = None
            continue
        if fence:
            continue
        if heading := re.match(r"^ {0,3}#{1,6}\s+(.+)", line):
            title = unescape(LINK.sub(r"\1", heading[1])).strip().lower()
            # Keep both spaces around a removed separator, e.g. "快速上手 · 第一次打开".
            base = re.sub(r"[^\w -]", "", title).replace(" ", "-")
            slug, suffix = base, 0
            while slug in headings:
                suffix += 1
                slug = f"{base}-{suffix}"
            headings.add(slug)
        content = re.sub(r"`[^`]*`", "", line)
        explicit.update(ANCHOR.findall(content))
        for _, href in LINK.findall(content):
            if target := local_target(page, href):
                links.append((number, *target))
    return explicit | headings, links


class InterfaceAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.files = set()

    def handle_starttag(self, tag, attrs):
        attribute = {"script": "src", "link": "href"}.get(tag)
        href = dict(attrs).get(attribute)
        if href and (target := local_target("ui/index.html", href)):
            self.files.add(target[0])


class Documentation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        layout = runpy.run_path(str(ROOT / "packaging/layout.py"))
        cls.source = set(layout["source_files"]())
        cls.desktop = set(layout["desktop_files"]())
        # A file missed by the packager must still be visible to the check.
        cls.pages = {}
        for folder in (ROOT, ROOT / "docs", ROOT / "packaging"):
            for file in folder.glob("*.md"):
                if file.name.startswith("."):
                    continue
                name = file.relative_to(ROOT).as_posix()
                cls.pages[name] = markdown(name)

    def test_local_links_and_section_targets(self):
        for page, (_, links) in self.pages.items():
            for line, target, fragment in links:
                with self.subTest(page=page, line=line, target=target, fragment=fragment):
                    self.assertTrue(target in self.source, f"Missing local file {target}")
                    if fragment:
                        self.assertTrue(target in self.pages, f"Missing page {target}")
                        self.assertTrue(
                            fragment in self.pages[target][0], f"Missing section #{fragment}"
                        )

    def test_guides_reachable_from_project_and_documentation_indexes(self):
        guides = {name for name in self.pages if name.startswith("docs/")}
        for start in ("README.md", "docs/README.md"):
            with self.subTest(start=start):
                seen = set()
                pending = [start]
                while pending:
                    page = pending.pop()
                    if page in seen:
                        continue
                    seen.add(page)
                    pending.extend(
                        target for _, target, _ in self.pages[page][1] if target in self.pages
                    )
                self.assertFalse(guides - seen, sorted(guides - seen))

    def test_offline_assets_and_upgrade_in_source_and_desktop_packages(self):
        ui = InterfaceAssets()
        ui.feed((ROOT / "ui/index.html").read_text(encoding="utf-8"))
        ui.close()
        required = {"ui/index.html", "ui/icon.svg", "docs/USER-GUIDE.md", "docs/UPGRADING.md"}
        required.update(ui.files)
        required.update(name for name in self.pages if name.startswith("docs/"))
        for _, links in self.pages.values():
            required.update(target for _, target, _ in links if target.startswith("docs/images/"))
        for name, files in (("source", self.source), ("desktop", self.desktop)):
            with self.subTest(package=name):
                self.assertFalse(required - files, sorted(required - files))
