"""Allowlisted project files used by Linux, Windows and the source archive.

Keep this stdlib-only. A build must also work from the released source tarball
without a Git checkout. check_tree.py compares the list with the staged index.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAYERS = ("base", "market", "strategy", "backtest", "portfolio", "research", "ai", "workers", "app")
PAGES = (
    "workspace",
    "market",
    "stocks",
    "portfolio",
    "screening",
    "backtests",
    "practice",
    "simulation",
    "reports",
    "assistant",
    "data",
    "settings",
)
# Only reviewed demo captures can be published.
IMAGES = """
assistant chart curve ideas overview picker practice review scorecard screener tools week
plan60-Design-Privacy plan60-Design-Strategy plan60-Design-Tools plan60-Workbench-Explain
plan60-Workbench-Floating plan60-Workbench-Market plan60-Workbench-Settings
""".split()
FILES = {
    "": """
        .gitattributes .gitignore AGENTS.md CHANGELOG.md CONTRIBUTING.md PRIVACY.md README.md
        SECURITY.md main.py pyproject.toml requirements.txt
    """,
    ".github": "PULL_REQUEST_TEMPLATE.md",
    ".github/ISSUE_TEMPLATE": "bug.yml config.yml feature.yml",
    ".github/workflows": "ci.yml release.yml windows.yml",
    "packaging": """
        LINUX.md README.md StockRadar-release.pem StockRadar.spec THIRD-PARTY.md build-linux.sh
        check_tree.py ci-linux.sh com.github.agtaguero.stockradar.policy dependencies.txt
        install-deb.py layout.py print-guide.py publish.py release.py requirements-build.txt
        requirements-test.txt stockradar.desktop
    """,
    "packaging/licenses": "Chromium.txt ICU-73.2.txt SQLCipher.txt",
    "packaging/windows": """
        NOTICE.txt README.txt StockRadar.manifest StockRadar.rc build.py distribute.py launch.py
        launcher.c legacy.txt lock.json ownership.py runtime.py setup.nsi system.txt wincheck.py
    """,
    "ui": "index.html icon.svg",
    "tests/fixtures": "ledger_inputs_6_6_2.json ledger_expected_6_6_2.json",
}
CODE = {
    "radar": ("py",),
    **{f"radar/{layer}": ("py",) for layer in LAYERS},
    "docs": ("md",),
    "ui/shared": ("js", "css"),
    **{f"ui/pages/{page}": ("js", "css") for page in PAGES},
}
TESTS = (
    "tests",
    "tests/unit",
    "tests/desktop",
    "tests/integration",
    "tests/release",
    "tests/support",
    "tests/upgrade",
    "tools",
)


def _collect(root, folders):
    for directory, extensions in folders.items():
        base = root / directory
        if not base.exists():
            continue
        if base.is_symlink() or base.resolve() != base:
            raise ValueError(f"构建目录含链接 {directory}")
        for item in base.iterdir():
            if item.suffix.removeprefix(".") in extensions and re.fullmatch(
                r"[\w-][\w.-]*", item.name, re.ASCII
            ):
                yield item.relative_to(root).as_posix()


def _checked(root, names):
    seen = set()
    for name in sorted(names):
        item = root / name
        if not item.is_file() or item.is_symlink() or item.resolve() != item:
            raise ValueError(f"发行文件缺失或含链接 {name}")
        if name.casefold() in seen:
            raise ValueError(f"不兼容 Windows 的重复路径 {name}")
        seen.add(name.casefold())
        yield name


def desktop_files(root=ROOT):
    """Shared application sources and resources, relative to the repository."""
    root = root.resolve()
    names = [f"docs/images/{image}.png" for image in IMAGES]
    names.extend("ui/" + name for name in FILES["ui"].split())
    names.extend(_collect(root, CODE))
    return tuple(_checked(root, names))


def source_files(root=ROOT):
    root = root.resolve()
    names = list(desktop_files(root))
    for folder, files in FILES.items():
        if folder != "ui":
            names.extend((Path(folder) / name).as_posix() for name in files.split())
    names.extend(_collect(root, {path: ("py",) for path in TESTS}))
    return tuple(_checked(root, names))


if __name__ == "__main__":
    for path in source_files():
        sys.stdout.buffer.write(path.encode("utf-8") + b"\0")
