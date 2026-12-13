"""Stage a fixed CPython x64 embeddable distribution without running setup scripts."""

import hashlib
import json
import shutil
import sys
import zipfile
from contextlib import ExitStack
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
PYD = {
    "QtCore",
    "QtGui",
    "QtWidgets",
    "QtNetwork",
    "QtPrintSupport",
    "QtWebChannel",
    "QtWebEngineCore",
    "QtWebEngineWidgets",
}
PLUGINS = {
    "platforms/qwindows.dll",
    "iconengines/qsvgicon.dll",
    "styles/qmodernwindowsstyle.dll",
    "imageformats/qsvg.dll",
    "imageformats/qico.dll",
    "imageformats/qjpeg.dll",
    "imageformats/qgif.dll",
    "imageformats/qwebp.dll",
    "tls/qschannelbackend.dll",
    "networkinformation/qnetworklistmanager.dll",
}


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def inputs(cache, download):
    """No transitive resolution, indexes or fallback to unverified archives."""
    cache.mkdir(exist_ok=True, parents=True)
    files = {}
    for row in json.loads((HERE / "lock.json").read_text(encoding="utf-8")):
        name, url, sha = row["name"], row["url"], row["sha256"]
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.netloc not in {"www.python.org", "files.pythonhosted.org"}
            or name != Path(name).name
            or not parsed.path.endswith("/" + name)
            or name in files
        ):
            raise ValueError("无效的依赖来源")
        file = cache / name
        if not file.exists() and download:
            print("获取并核对", name, flush=True)
            with NamedTemporaryFile(dir=cache, delete=False) as temp:
                dest = Path(temp.name)
                try:
                    with urlopen(url, timeout=120) as response:
                        shutil.copyfileobj(response, temp)
                    temp.close()
                    if digest(dest) != sha:
                        raise ValueError("下载校验失败 " + name)
                    dest.replace(file)
                finally:
                    dest.unlink(missing_ok=True)
        if file.is_symlink() or not file.is_file() or digest(file) != sha:
            raise ValueError("缺少依赖或 SHA-256 不一致 " + name)
        files[name] = file
    return files


def selected(name):
    path = PurePosixPath(name)
    root = path.parts[0]
    if ".dist-info" in root:
        return "licen" in name.lower() or path.name in {"METADATA", "COPYING", "WHEEL", "NOTICE"}
    if root == "shiboken6":
        return path.suffix in {".py", ".pyd", ".dll"}
    if root != "PySide6":
        return "tests" not in path.parts and path.suffix not in {".pyc", ".pyo", ".pyi", ".h", ".c"}
    if len(path.parts) == 2:
        return (
            path.suffix == ".py"
            or path.name in {"QtWebEngineProcess.exe", "opengl32sw.dll"}
            or path.suffix == ".pyd"
            and path.stem in PYD
            or path.name.startswith(("msvcp140", "vcruntime140", "concrt140"))
            and path.suffix == ".dll"
        )
    if path.parts[1] == "resources":
        return not name.endswith(".debug.bin")
    if path.parts[1] == "plugins":
        return str(path.relative_to("PySide6/plugins")) in PLUGINS
    if path.parts[1] == "translations":
        return path.name in {
            "qtbase_zh_CN.qm",
            "qtwebengine_zh_CN.qm",
            "en-US.pak",
            "zh-CN.pak",
            "zh-TW.pak",
        }
    return False


def copy_member(z, name, folder):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
        raise ValueError("非安全归档路径")
    target = folder / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.read_bytes() != z.read(name):
            raise ValueError("依赖文件冲突 " + name)
        return target
    with z.open(name) as source, target.open("xb") as output:
        shutil.copyfileobj(source, output, length=1024**2)
    return target


def pe_info(path):
    import pefile

    with pefile.PE(str(path), fast_load=True) as image:
        if image.FILE_HEADER.Machine != 0x8664 or image.OPTIONAL_HEADER.Magic != 0x20B:
            raise ValueError(f"非 x64 PE 文件 {path.name}")
        image.parse_data_directories(
            directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]]
        )
        return {x.dll.decode("ascii").lower() for x in getattr(image, "DIRECTORY_ENTRY_IMPORT", [])}


def stage(root, files):
    runtime = root / "runtime"
    packages = runtime / "site-packages"
    libraries = {}
    with ExitStack() as opened:
        for name, file in files.items():
            if name.startswith("pefile-"):
                # Build-only, not in the application. Loaded after hash verification.
                sys.path.insert(0, str(file))
                continue
            z = opened.enter_context(zipfile.ZipFile(file))
            for member in z.namelist():
                if member.endswith("/"):
                    continue
                if name.startswith("python-"):
                    if member not in {"python313._pth", "python.cat", "pythonw.exe"}:
                        copy_member(z, member, runtime)
                    continue
                path = PurePosixPath(member)
                if path.parent == PurePosixPath("PySide6") and path.suffix == ".dll":
                    libraries[path.name.lower()] = z, member
                if selected(member):
                    copy_member(z, member, packages)
        # Resolve the actual Qt PE imports recursively. Missing DLLs must be
        # Windows system components or API set contracts, never another Qt install.
        pending = [p for p in root.rglob("*") if p.suffix.lower() in {".exe", ".pyd", ".dll"}]
        present = {p.name.lower() for p in pending}
        system = set()
        while pending:
            file = pending.pop()
            for lib in sorted(pe_info(file)):
                if lib in libraries:
                    z, name = libraries[lib]
                    if not (packages / name).exists():
                        pending.append(copy_member(z, name, packages))
                        present.add(lib)
                elif lib not in present and not lib.startswith(("api-ms-", "ext-ms-")):
                    system.add(lib)
        required = {"python313.dll", "qt6webenginecore.dll", "qtwebengineprocess.exe", "qwindows.dll"}
        if required - present:
            raise ValueError(f"缺少核心组件 {required - present}")
    (runtime / "python313._pth").write_bytes(b"python313.zip\r\n.\r\nsite-packages\r\n../app\r\n")
    print("Windows system imports", " ".join(sorted(system)))
    (root / "licenses/Windows-DLLs.txt").write_text("\n".join(sorted(system)) + "\n")
    return system
