"""Resolve test entry points from the tag that owns the Windows binaries.

Through 6.6.2 every script lived under tests/. Later tags use packages. Keep the
legacy selection and order, including its feature probes for early releases.
"""

import re

LINUX_ONLY = {"test_release_assets", "test_signature45"}
# These checks first shipped after the last release with numeric test names.
NEW_SHARED = ("test_cloud_schedule", "test_job_routes", "test_layout", "test_schema")


class TagTests:
    def __init__(self, tests):
        self.tests = tests
        self.grouped = any((tests / name).is_dir() for name in ("unit", "desktop", "release", "upgrade"))

    def folder(self, group):
        if not self.grouped:
            return self.tests
        if group == "tools":
            return self.tests.parent / group
        return self.tests / group

    def path(self, group, name):
        return self.folder(group) / (name + ".py")

    def has(self, group, name):
        """A missing legacy feature is expected on early tags only."""
        path = self.path(group, name)
        if self.grouped and not path.is_file():
            raise ValueError(f"标签缺少测试入口 {path}")
        return path.is_file()

    def module(self, group, name):
        if not self.grouped:
            return name
        if group == "tools":
            return f"tools.{name}"
        return f"tests.{group}.{name}"

    def shared(self):
        """Source checkout, or a manual run of all shared modules."""
        names = [
            self.module("unit", p.stem)
            for p in sorted(self.folder("unit").glob("test_*.py"))
            if p.stem not in LINUX_ONLY
        ]
        if not names:
            raise ValueError("未发现共享单元测试")
        return names

    def release_units(self):
        if not self.has("unit", "test_update46"):
            return []
        names = ["test_update46", "test_publishing46"]
        for name in ("test_opening461", "test_quant47", "test_input471"):
            if self.has("unit", name):
                names.append(name)
        names.extend(recent_suites(self.tests, "test"))
        if self.has("unit", "test_cloud50"):
            names.extend(["test_replay23", "test_language29"])
        if self.grouped:
            names.extend(NEW_SHARED)
        return [self.module("unit", name) for name in names]

    def release_desktop(self):
        """Native UI, standalone timings and package-only flows, all in separate processes."""
        names = [
            "desktop_release45",
            "desktop_update46",
            "desktop_clock606",
            "desktop_chart451",
            "desktop_opening461",
            "desktop_quant47",
            "desktop_input471",
            *recent_suites(self.tests, "desktop"),
        ]
        if self.has("desktop", "desktop_options63"):
            names.extend(["desktop_quality30", "desktop_schedule31", "desktop_collector41", "desktop_replay32"])
            if self.has("desktop", "desktop_density65"):
                names.append("desktop_cockpit35")
        names.extend(["desktop_replay23", "desktop_language29"])
        for name in names:
            if self.has("desktop", name):
                yield self.module("desktop", name), ()
        timings = []
        if self.has("desktop", "desktop_runtime60"):
            timings.extend(["chart_performance451", "input_performance471"])
        for name in [*timings, "assistant_performance662"]:
            if self.has("tools", name):
                yield self.module("tools", name), ()
        if self.has("release", "windows_payload45"):
            check = self.module("release", "windows_payload45")
            yield check, ("flow",)
            if self.has("unit", "test_updates63"):
                yield check, ("workers",)


def recent_suites(tests, kind):
    """Shared 5.0–6.6 scripts, excluding older patch numbers like chart451."""
    folder = TagTests(tests).folder({"test": "unit", "desktop": "desktop"}[kind])
    return [
        module.stem
        for module in sorted(folder.glob(kind + "_*.py"))
        if re.search(r"(?<!\d)(5[0-9]|6[0-6]|631|662)$", module.stem)
    ]


def installed_script(name):
    """For embedded python -I. The checkout may supply fixtures only after resolving the app."""
    return f"""
import os, runpy, sys, launch
from importlib.util import find_spec
from pathlib import Path
launch.prepare()
app = Path(sys.executable).resolve().parents[1] / "app"
for package in ("radar", "main"):
    if not Path(find_spec(package).origin).resolve().is_relative_to(app):
        raise RuntimeError("Expected installed " + package)
tests = Path(os.environ["SR_TESTS"]).resolve()
name = {name!r}
root = tests.parent if "." in name else tests
sys.path.append(str(root))
if Path(find_spec(name).origin).resolve() != root.joinpath(*name.split(".")).with_suffix(".py"):
    raise RuntimeError("Expected tag tests " + name)
runpy.run_module(name, run_name="__main__")
"""
