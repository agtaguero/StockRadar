"""Read the same bundled, offline reference as the Markdown distribution."""

import sys
from pathlib import Path

OPERATIONS = {"manual41"}


def guide():
    root = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parents[1]
    )
    try:
        blocks = (root / "docs" / "USER-GUIDE.md").read_text(encoding="utf-8").split("\n## ")[1:]
        chapters = []
        for block in blocks:
            heading, entry, *lines = (s.rstrip() for s in block.splitlines() if s.strip())
            group, title = heading.split(" · ", 1)
            if not entry.startswith("入口　") or not lines:
                raise ValueError
            pages = entry.removeprefix("入口　").split("、")
            chapters.append(dict(group=group, title=title, pages=pages, lines=lines))
        if not chapters:
            raise ValueError
    except (OSError, ValueError) as err:
        raise ValueError("内置手册缺失或不完整，请检查安装包中的 docs/USER-GUIDE.md。") from err
    return dict(chapters=chapters)


def request(core, op, x):
    if op in OPERATIONS:
        return guide()
    raise ValueError("未知手册操作")
