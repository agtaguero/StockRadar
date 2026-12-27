"""Shared offline business logic on Windows. Use the packaged runtime, or --source for a checkout."""

import argparse
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path


def file_owner(source):
    """Reuse the release check's setup on GitHub's disposable, elevated runner only.

    New files there belong to the Administrators group and StockRadar rightly refuses them.
    """
    if not source or os.environ.get("GITHUB_ACTIONS") != "true":
        return nullcontext()
    from windows_release46 import runner_file_owner

    return runner_file_owner()


def full_temporary_path():
    """TEMP can use an 8.3 alias such as RUNNER~1, while StockRadar resolves it to the full path.

    Tests inject faults by comparing paths. With an alias those faults would silently never fire.
    """
    folder = str(Path(tempfile.gettempdir()).resolve())
    os.environ.update(TEMP=folder, TMP=folder)
    tempfile.tempdir = folder


def desktop_samples(base):
    """Use separate native windows after the hosted source suite, never in an installed app."""
    from windows_release46 import DAILY_VIEWPORT

    width, height = DAILY_VIEWPORT
    env = dict(os.environ, SR_TEST_WIDTH=str(width), SR_TEST_HEIGHT=str(height), SR_DAILY_ROUNDS="20")
    # The unit tests use offscreen Qt. Measure the hosted Windows desktop separately.
    env["QT_QPA_PLATFORM"] = "windows"
    env.pop("QTWEBENGINE_DISABLE_SANDBOX", None)
    for script, flags in (
        ("desktop_plan662.py", ()),
        ("desktop_agent662.py", ()),
        ("assistant_performance662.py", ()),
        ("daily_performance65.py", ()),
        ("window_scale64.py", ("--quick", "--trace")),
    ):
        print("Windows desktop", script, *flags, flush=True)
        subprocess.run(
            [sys.executable, "-B", "-X", "utf8", base / script, *flags],
            env=env,
            cwd=base.parent,
            timeout=210,
            check=True,
        )


def run():
    source = "--source" in sys.argv[1:]
    if source:
        # Continuous integration checks each commit before any package exists.
        app = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(app))
    else:
        import launch

        launch.prepare()
        app = Path(sys.executable).resolve().parents[1] / "app"
    import radar

    if os.name != "nt" or not Path(radar.__file__).resolve().is_relative_to(app):
        raise RuntimeError("请用可信 Windows 发行包的 runtime/python.exe 运行")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-libs", type=Path, help="可选，仅供测试的 xlwt 所在目录")
    parser.add_argument("--source", action="store_true", help="检查当前源码，仅用于持续集成")
    parser.add_argument("tests", nargs="*", help="用例或模块名，默认运行全部共享的离线模块")
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    # The embedded interpreter uses an isolated ._pth. Make both test import
    # forms work, after importing radar from the release, never from checkout.
    sys.path.insert(0, str(base))
    sys.path.append(str(base.parent))
    if args.test_libs:
        if not (args.test_libs / "xlwt" / "__init__.py").is_file():
            parser.error("--test-libs 目录下缺少 xlwt")
        sys.path.append(str(args.test_libs.resolve()))
    full_temporary_path()
    linux_release = {"test_release_assets", "test_signature45"}
    names = args.tests or sorted(
        file.stem for file in base.glob("test_*.py") if file.stem not in linux_release
    )
    with file_owner(source), tempfile.TemporaryDirectory(prefix="sr-suite-") as tmp:
        os.environ["STOCKRADAR_HOME"] = tmp
        suite = unittest.defaultTestLoader.loadTestsFromNames(names)
        print(sys.version, "Windows tests", suite.countTestCases(), flush=True)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if not Path(radar.__file__).resolve().is_relative_to(app):
            raise RuntimeError("加载的不是发行包中的 radar")
        if not result.wasSuccessful():
            return 1
        if (
            source
            and not args.tests
            and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        ):
            desktop_samples(base)
        return 0


if __name__ == "__main__":
    sys.exit(run())
