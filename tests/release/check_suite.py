"""Compare current discovery with the signed 6.6.2 tree without executing any legacy code.

This CI check needs the pinned Git history. Normal unittest discovery, including
from a source archive, does not. Never import a desktop or soak entry to list it.
"""

import ast
import hashlib
import io
import subprocess
import sys
import tarfile
import unittest
from collections import Counter
from pathlib import Path
from pkgutil import resolve_name
from tempfile import TemporaryDirectory

from tests.release.windows_selection import TagTests
from tests.upgrade.upgrade29 import BASELINES, ROOT

# Sorted module.class.method + LF, captured by discovery in the signed tree.
OLD_DISCOVERY = "6f76a9c39ea5a3bc3d357991995dfa30b31ef79691217a47ba95f9f17569ef4d"
# Windows source order, installation order, then UI entry + arguments, joined by LF.
OLD_WINDOWS = "e3abf1a1b8506f2ce6c314b47ecf6b273ed376e68a57749e86e0306819ec8a39"


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def baseline(files):
    """Read only the declarations. Empty filenames suffice to exercise the flat Windows selector."""
    raw = subprocess.check_output(["git", "archive", BASELINES["6.6.2"], "tests"], cwd=ROOT)
    ids = set()
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for member in archive:
            path = Path(member.name)
            if path.suffix != ".py":
                continue
            check(path.parent == Path("tests") and member.isfile(), member.name)
            (files / path.name).touch()
            if not path.name.startswith("test_"):
                continue
            tree = ast.parse(archive.extractfile(member).read(), filename=member.name)
            for cls in tree.body:
                if isinstance(cls, ast.ClassDef):
                    ids.update(
                        f"{path.stem}.{cls.name}.{method.name}"
                        for method in cls.body
                        if isinstance(method, ast.FunctionDef) and method.name.startswith("test")
                    )
    data = "\n".join(sorted(ids)) + "\n"
    check(
        len(ids) == 1812 and hashlib.sha256(data.encode()).hexdigest() == OLD_DISCOVERY, "基线用例不符"
    )
    return ids


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item.id()


def discovery():
    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / "tests/unit"), top_level_dir=str(ROOT))
    check(not loader.errors, "\n".join(loader.errors))
    ids = Counter()
    prefix = "tests.unit."
    for name in cases(suite):
        check(name.startswith(prefix), f"单元测试来源异常 {name}")
        ids[name.removeprefix(prefix)] += 1
    duplicates = [name for name, n in ids.items() if n > 1]
    check(not duplicates, f"重复运行 {duplicates}")
    modules = {name.split(".")[0] for name in ids}
    unit = ROOT / "tests/unit"
    for path in (ROOT / "tests").rglob("test_*.py"):
        check(path.parent == unit, f"单测不在发现目录 {path}")
    expected = {p.stem for p in unit.glob("*.py") if p.name != "__init__.py"}
    check(modules == expected, f"未正确发现测试模块 {sorted(modules ^ expected)}")
    return set(ids)


def check_imports():
    # A fixture imported by both bare name and package path can duplicate class state
    # even if the test runner only schedules the test case once.
    for name, module in list(sys.modules.items()):
        path = getattr(module, "__file__", None)
        if not path or name == "__main__":
            continue
        file = Path(path).resolve()
        if not any(file.is_relative_to(ROOT / folder) for folder in ("tests", "tools")):
            continue
        source = file.parent if file.name == "__init__.py" else file.with_suffix("")
        check(name == ".".join(source.relative_to(ROOT).parts), f"夹具导入名不一致 {name} · {file}")


def check_patch_targets():
    """Find dangling dotted names even in branches exercised on the other platform."""
    targets = {}
    for folder in (ROOT / "tests", ROOT / "tools"):
        for path in folder.rglob("*.py"):
            for call in ast.walk(ast.parse(path.read_bytes())):
                if not isinstance(call, ast.Call) or not call.args:
                    continue
                func = call.func
                if not (
                    isinstance(func, ast.Name)
                    and func.id == "patch"
                    or isinstance(func, ast.Attribute)
                    and func.attr == "patch"
                ):
                    continue
                arg = call.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    if arg.value.startswith(("radar.", "main.")):
                        targets.setdefault(arg.value, f"{path.relative_to(ROOT)}:{arg.lineno}")

    for name, location in targets.items():
        if name.startswith("radar.base.windows.") and sys.platform != "win32":
            # The Windows host depends on msvcrt. Check its declaration without loading it.
            module = ast.parse((ROOT / "radar/base/windows.py").read_bytes())
            declared = {n.name for n in module.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))}
            check(name.removeprefix("radar.base.windows.") in declared, f"{location} 缺少 {name}")
        else:
            try:
                resolve_name(name)
            except (AttributeError, ImportError, ValueError) as exc:
                raise AssertionError(f"{location} 找不到测试替换目标 {name}") from exc
    print(f"Checked {len(targets)} named application patch targets")


def windows(tree):
    def short(name):
        if tree.grouped:
            path = ROOT.joinpath(*name.split(".")).with_suffix(".py")
            check(path.is_file(), f"Windows 测试入口不存在 {name}")
        return name.split(".")[-1]

    return (
        [short(name) for name in tree.shared()],
        [short(name) for name in tree.release_units()],
        [" ".join((short(name), *args)) for name, args in tree.release_desktop()],
    )


def check_windows(files):
    old = windows(TagTests(files))
    data = "\n".join(old[0] + old[1] + old[2])
    check(hashlib.sha256(data.encode()).hexdigest() == OLD_WINDOWS, "6.6.2 Windows 测试选择不符")
    current = windows(TagTests(ROOT / "tests"))
    for before, after in zip(old, current):
        required = set(before)
        check(len(after) == len(set(after)), "Windows 测试重复")
        check([n for n in after if n in required] == before, "Windows 用例遗漏或顺序变化")
    print("Windows source, release, desktop and package runs", *(len(group) for group in current))


def main():
    with TemporaryDirectory(prefix="sr-suite-") as folder:
        files = Path(folder)
        old = baseline(files)
        counts = Counter(
            file.stem
            for group in ("tests", "tools")
            for file in (ROOT / group).rglob("*.py")
            if file.name != "__init__.py"
        )
        missing = [file.stem for file in files.glob("*.py") if counts[file.stem] != 1]
        check(not missing, f"旧版测试入口缺少或重名 {sorted(missing)}")
        for name in files.glob("soak_*.py"):
            check((ROOT / "tools" / name.name).is_file(), f"长测入口缺失 tools.{name.stem}")
        check_windows(files)
        current = discovery()
        check_imports()
        check_patch_targets()
        check(old <= current, f"遗漏旧版用例 {sorted(old - current)}")
        print(f"{len(current)} unique tests, including all {len(old)} from 6.6.2")


if __name__ == "__main__":
    main()
