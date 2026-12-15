"""Build both Windows x64 packages on Linux. No profile search, installation or publishing."""

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

import runtime

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from radar import initials50, signature45
from radar.safety41 import VERSION

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ZIP, EXE = signature45.filenames(VERSION, windows=True)
BASE = ZIP.removesuffix(".zip")
NOTICE = {"LGPL-3", "GPL-3", "LGPL-2.1", "Apache-2.0", "OFL-1.1"}


def execute(command, tmp):
    subprocess.run(
        command,
        cwd=tmp,
        env=dict(os.environ, XDG_CONFIG_HOME=str(tmp / "config"), XDG_CACHE_HOME=str(tmp / "cache")),
        check=True,
    )


def launchers(root, tmp):
    cc = os.getenv("CC", "x86_64-w64-mingw32-gcc")
    rc = os.getenv("RC", "x86_64-w64-mingw32-windres")
    text = (HERE / "StockRadar.rc").read_text(encoding="utf-8")
    manifest = HERE / "StockRadar.manifest"
    if f'"{VERSION}.0"' not in manifest.read_text() or f'"{VERSION}"' not in text:
        raise ValueError("资源文件与应用版本不一致")
    shutil.copyfile(manifest, tmp / manifest.name)
    execute(["inkscape", ROOT / "ui/icon.svg", "-w", "256", "-h", "256", "-o", "icon.png"], tmp)
    execute(
        [
            shutil.which("magick") or "convert",
            "icon.png",
            "-define",
            "icon:auto-resize=256,128,64,48,32,24,16",
            "StockRadar.ico",
        ],
        tmp,
    )
    for name, flags in (("StockRadar.exe", []), ("StockRadarCheck.exe", ["-DSELF_CHECK"])):
        (tmp / "app.rc").write_text(text.replace("APP_NAME", f'"{name}"'), encoding="utf-8")
        execute(
            [
                rc,
                "--preprocessor=" + cc,
                "--preprocessor-arg=-E",
                "--preprocessor-arg=-xc",
                "--preprocessor-arg=-DRC_INVOKED",
                "-i",
                "app.rc",
                "-o",
                "icon.o",
                "-O",
                "coff",
            ],
            tmp,
        )
        execute(
            [
                cc,
                "-Os",
                "-s",
                "-municode",
                "-mwindows",
                "-Wall",
                "-Wextra",
                *flags,
                "-Wl,--dynamicbase,--nxcompat,--high-entropy-va,--no-insert-timestamp",
                "-o",
                root / name,
                HERE / "launcher.c",
                "icon.o",
            ],
            tmp,
        )


def sources():
    """Explicit whitelist shared with the independent release checker."""
    result = {
        "app/main.py": ROOT / "main.py",
        **{f"app/{name}.md": ROOT / f"{name}.md" for name in ("README", "CHANGELOG", "CONTRIBUTING", "SECURITY", "PRIVACY")},
        "app/launch.py": HERE / "launch.py",
        "app/wincheck.py": HERE / "wincheck.py",
        "app/packaging/README.md": ROOT / "packaging/README.md",
        "app/packaging/LINUX.md": ROOT / "packaging/LINUX.md",
        "app/packaging/THIRD-PARTY.md": ROOT / "packaging/THIRD-PARTY.md",
        "StockRadar-release.pem": ROOT / "packaging/StockRadar-release.pem",
        "licenses/lock.json": HERE / "lock.json",
    }
    for pattern in ("radar/*.py", "docs/*.md", "docs/images/*.png", "ui/*.html", "ui/*.css", "ui/*.js", "ui/*.svg"):
        for item in sorted(ROOT.glob(pattern)):
            result["app/" + item.relative_to(ROOT).as_posix()] = item
    for name in ("Chromium", "ICU-73.2", "SQLCipher"):
        result[f"licenses/{name}.txt"] = ROOT / f"packaging/licenses/{name}.txt"
    for name in ("LINUX.md", "THIRD-PARTY.md", "dependencies.txt"):
        result["app/" + name] = ROOT / "packaging" / name
    return result


def windows_text(source, target):
    text = source.read_text(encoding="utf-8").replace("\n", "\r\n")
    target.write_bytes(text.encode("utf-8-sig"))


def content(root, guide):
    for name, path in sources().items():
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(ROOT):
            raise ValueError(f"非普通发行文件 {name}")
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    for name in NOTICE:
        shutil.copyfile(Path("/usr/share/common-licenses") / name, root / f"licenses/{name}.txt")
    windows_text(HERE / "README.txt", root / "README.txt")
    windows_text(HERE / "NOTICE.txt", root / "licenses/NOTICE.txt")
    if guide is None:
        return  # Uncompressed staging directory for first-time manual capture.
    with guide.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise ValueError("请提供 Windows 手册 PDF")
    shutil.copyfile(guide, root / "StockRadar-Guide.pdf")


def inventory(root):
    paths = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
    seen = set()
    for name in paths:
        if (
            (root / name).is_symlink()
            or len(name) > 180
            or not name.isascii()
            or any(c in name for c in '\r\n"$:*?<>|\\')
            or name.lower() in seen
        ):
            raise ValueError("Windows 文件名非法或重复 " + name)
        seen.add(name.lower())
    return paths


def installer(root, tmp, target, paths):
    # Generate exact file removals and remove *empty* directories from the
    # leaves upward. Never recursively remove the install location or profile.
    body = ["!macro cleanPayload base"]
    for name in [*paths, "Uninstall.exe", "StockRadar.install"]:
        body.append('  Delete "$' + "{base}\\" + str(PureWindowsPath(name)) + '"')
    dirs = {p.relative_to(root) for p in root.rglob("*") if p.is_dir()}
    # WebEngine may create this directory at first run. RMDir only removes
    # an empty folder, preserving any user-managed language packs.
    dirs.add(Path("runtime/site-packages/PySide6/resources/locales"))
    for path in sorted(dirs, reverse=True):
        body.append('  RMDir "$' + "{base}\\" + str(PureWindowsPath(path)) + '"')
    body.extend(['  RMDir "$' + '{base}"', "!macroend"])
    (tmp / "owned.nsh").write_text("\n".join(body) + "\n", encoding="utf-8")
    shutil.copyfile(HERE / "setup.nsi", tmp / "setup.nsi")
    size = sum((root / name).stat().st_size for name in paths)
    execute(
        [
            "makensis",
            "-V2",
            "-INPUTCHARSET",
            "UTF8",
            "-DVERSION=" + VERSION,
            "-DKIB=" + str((size + 1023) // 1024),
            "-DPAYLOAD=" + str(root),
            "-DOUTPUT=" + str(target),
            "setup.nsi",
        ],
        tmp,
    )
    runtime.pe_info(target)


def build(output, cache, guide, download):
    if output.exists() and any(output.iterdir()):
        raise ValueError("请选择空的发行目录")
    files = runtime.inputs(cache, download)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="stockradar-win-", dir=output) as tmp:
        tmp = Path(tmp)
        root = tmp / "StockRadar"
        content(root, guide)
        launchers(root, tmp)
        system = runtime.stage(root, files)
        initials50.build(root / "runtime/site-packages/pypinyin")
        known = set((HERE / "system.txt").read_text().splitlines())
        if system - known:
            raise ValueError(f"意外的 Windows DLL 依赖 {system - known}")
        names = inventory(root)
        (root / "FILES.sha256").write_text(
            "".join(f"{runtime.digest(root / name)}  {name}\n" for name in names), encoding="utf-8"
        )
        names.append("FILES.sha256")
        if guide is None:
            root.rename(output / root.name)
            print("仅供手册截图和功能测试，尚未生成可分发的 ZIP 或安装程序。")
            return
        print("构建 x64 安装程序", len(names), "files", flush=True)
        installer(root, tmp, tmp / EXE, names)
        print("构建 ZIP", flush=True)
        with zipfile.ZipFile(tmp / ZIP, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for name in sorted(names):
                z.write(root / name, "StockRadar/" + name)
        for name in (ZIP, EXE):
            (tmp / name).rename(output / name)
            print(runtime.digest(output / name), name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--guide", type=Path, help="与当前版本配套的 Windows 图文手册 PDF")
    mode.add_argument("--stage-for-guide", action="store_true", help="先生成仅供截图的测试目录")
    parser.add_argument("--download", action="store_true", help="仅下载 lock.json 内缺少的文件")
    args = parser.parse_args()
    build(args.output.resolve(), args.cache.resolve(), args.guide and args.guide.resolve(), args.download)
