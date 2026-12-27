"""Generate NSIS removals from reviewed install paths, never from the user's disk."""

import re
from collections import defaultdict
from pathlib import Path, PurePosixPath, PureWindowsPath

# Union of flat application code and Markdown shipped by v4.5.0 through v6.6.2.
# v6.6.2 (688bd3a) contains the entire set. Never expand it with globs at install time.
PREVIOUS = Path(__file__).with_name("legacy.txt")
OLD_FILE = re.compile(r"(?:radar/[\w-]+\.py|ui/[\w-]+\.(?:css|js)|docs/[\w.-]+\.md)", re.ASCII)


def retired_files(current, listing=PREVIOUS):
    paths = listing.read_text(encoding="ascii").splitlines()
    if paths != sorted(set(paths)) or not all(OLD_FILE.fullmatch(p) for p in paths):
        raise ValueError("旧版程序路径清单异常")
    return {"app/" + name for name in paths}.difference(current)


def _macro(name, files, extra_dirs=()):
    directories = defaultdict(set)
    children = defaultdict(set)
    for path in files:
        item = PurePosixPath(path)
        directories[item.parent].add(item.name)
    for folder in list(directories) + [PurePosixPath(p) for p in extra_dirs]:
        while folder != folder.parent:
            children[folder.parent].add(folder)
            folder = folder.parent

    lines = [f"!macro {name} base"]

    def visit(folder, indent):
        # Do not traverse a junction or a user-supplied symlink inside a program folder.
        for child in sorted(children[folder]):
            directory = "${base}\\" + str(PureWindowsPath(child))
            lines.append(
                indent + f"""System::Call 'kernel32::GetFileAttributesW(w "{directory}") i.r8'"""
            )
            lines.append(indent + "IntOp $8 $8 & 0x400")
            lines.append(indent + "${If} $8 == 0")
            visit(child, indent + "  ")
            lines.append(indent + f'  RMDir "{directory}"')
            lines.append(indent + "${EndIf}")
        for entry in sorted(directories[folder]):
            lines.append(indent + 'Delete "${base}\\' + str(PureWindowsPath(folder / entry)) + '"')

    visit(PurePosixPath("."), "  ")
    lines.extend(['  RMDir "${base}"', "!macroend"])
    return "\n".join(lines)


def script(paths):
    # The legacy set is only used on the renamed, previously installed version.
    # Neither the failed staging area nor the uninstaller owns any of those names.
    payload = [*paths, "Uninstall.exe", "StockRadar.install"]
    return "\n".join(
        [
            _macro("cleanPrevious", retired_files(paths)),
            _macro("cleanPayload", payload, ["runtime/site-packages/PySide6/resources/locales"]),
            "",
        ]
    )
