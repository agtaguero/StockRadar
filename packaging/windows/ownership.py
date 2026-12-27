"""Generate NSIS removals from reviewed install paths, never from the user's disk."""

import hashlib
import re
from collections import defaultdict
from pathlib import Path, PurePosixPath, PureWindowsPath

PREVIOUS = Path(__file__).with_name("legacy.txt")
# Canonical LF, one path per line. Each [version] adds only the paths first
# shipped in that Windows ZIP. An empty section is a real, supported version.
# All 23 inventories are cumulative, including the Windows-only files of 4.5.0.
INVENTORY = "de4f965704a567dfa27a9ce4901522fb93d052e9b6d395bd912d9b5a4220231a"
INSTALLER = ("Uninstall.exe", "StockRadar.install")
EMPTY_DIRS = ("runtime/site-packages/PySide6/resources/locales",)


def releases(listing=PREVIOUS):
    """Require review of the exact version boundaries as well as the filenames."""
    text = listing.read_text(encoding="ascii")
    if hashlib.sha256(text.encode("ascii")).hexdigest() != INVENTORY:
        raise ValueError("旧版程序路径清单异常")
    entries = {}
    for row in text.splitlines():
        if match := re.fullmatch(r"\[([0-9]+\.[0-9]+\.[0-9]+)\]", row):
            entries[match[1]] = group = []
        else:
            group.append(row)
    return entries


def _removals(files, *, extra_dirs=()):
    directories = defaultdict(set)
    children = defaultdict(set)
    for path in files:
        item = PurePosixPath(path)
        directories[item.parent].add(item.name)
    for folder in list(directories) + [PurePosixPath(p) for p in extra_dirs]:
        while folder != folder.parent:
            children[folder.parent].add(folder)
            folder = folder.parent

    def visit(folder, indent):
        # Enter only a normal directory, including at the root. Missing paths
        # and reparse points cannot authorize removal of anything below them.
        name = "${base}" + ("\\" + str(PureWindowsPath(folder)) if folder.parts else "")
        yield indent + f"""System::Call 'kernel32::GetFileAttributesW(w "{name}") i.r8'"""
        yield indent + "IntOp $8 $8 & 0x410"
        yield indent + "${If} $8 = 0x10"
        for child in sorted(children[folder]):
            yield from visit(child, indent + "  ")
        for entry in sorted(directories[folder]):
            yield indent + f'  Delete "{name}\\{entry}"'
        yield indent + f'  RMDir "{name}"'
        yield indent + "${EndIf}"

    yield from visit(PurePosixPath("."), "  ")


def script(paths):
    # Only a failed stage, the matching uninstaller or a same-version upgrade
    # can use the current inventory. Never apply it to an older directory.
    lines = [
        "!macro cleanPayload base",
        *_removals([*paths, *INSTALLER], extra_dirs=EMPTY_DIRS),
        "!macroend",
        "!macro cleanPrevious base marker",
        "  StrCpy $9 0",
    ]
    editions = releases()
    for index, version in enumerate(editions, 1):
        lines.extend(
            [
                f'  ${{If}} ${{marker}} S== "StockRadar {version}"',
                f"    StrCpy $9 {index}",
                "  ${EndIf}",
            ]
        )
    # Remove later additions first so the original directories are empty by
    # the last pass. Unknown versions leave $9 at zero and retain every file.
    for index, files in reversed(list(enumerate(editions.values(), 1))):
        if not files:
            continue
        lines.append(f"  ${{If}} $9 >= {index}")
        if index == 1:
            lines.extend(_removals([*files, *INSTALLER], extra_dirs=EMPTY_DIRS))
        else:
            lines.extend(_removals(files))
        lines.append("  ${EndIf}")
    lines.extend(["!macroend", ""])
    return "\n".join(lines)
