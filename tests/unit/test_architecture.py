"""Guard shipped imports, layer direction, reachability and file boundaries."""

import ast
import graphlib
import re
import unittest
from importlib.util import resolve_name
from pathlib import Path

from radar.base.launch_paths import LAYERS

ROOT = Path(__file__).resolve().parents[2]


def imports(path, module, modules):
    """Include ordinary, function-local and conditional package imports."""
    for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
        if isinstance(node, ast.Import):
            targets = [item.name for item in node.names]
        elif isinstance(node, ast.ImportFrom):
            prefix = resolve_name("." * node.level + (node.module or ""), module.rpartition(".")[0])
            targets = (
                [prefix] if prefix in modules else [prefix + "." + item.name for item in node.names]
            )
        else:
            continue
        for item in node.names:
            if (
                item.asname
                and re.search(r"\d+$", item.asname)
                and any(target.startswith("radar.") for target in targets)
            ):
                raise AssertionError(f"{module}:{node.lineno} 请使用业务名称替代 {item.asname}")
        for target in targets:
            if target == "main" or target.startswith("radar."):
                if target not in modules:
                    raise AssertionError(f"{module}:{node.lineno} 未登记的模块 {target}")
                yield target


class ProductionLayout(unittest.TestCase):
    def test_layering_and_reachability(self):
        files = {"main": ROOT / "main.py"}
        levels = {"main": len(LAYERS)}
        for path in sorted((ROOT / "radar").rglob("*.py")):
            parts = path.relative_to(ROOT).with_suffix("").parts
            if path.name == "__init__.py":
                tree = ast.parse(path.read_bytes())
                self.assertEqual(len(tree.body), int(ast.get_docstring(tree) is not None), path)
                continue
            self.assertEqual(len(parts), 3, path)
            self.assertRegex(path.stem, "^[a-z][a-z_]*$", path)
            self.assertTrue(path.with_name("__init__.py").is_file(), path)
            name = ".".join(parts)
            files[name] = path
            levels[name] = LAYERS.index(parts[1])
        self.assertEqual(set(levels.values()), set(range(len(LAYERS) + 1)))
        graph = {name: set(imports(path, name, files)) for name, path in files.items()}
        for name, targets in graph.items():
            for target in targets:
                self.assertLessEqual(levels[target], levels[name], f"反向依赖 {name} → {target}")
        try:
            graphlib.TopologicalSorter(graph).prepare()
        except graphlib.CycleError as exc:
            self.fail("循环依赖 " + " → ".join(exc.args[1]))
        pending, reachable = ["main"], set()
        while pending:
            name = pending.pop()
            if name not in reachable:
                reachable.add(name)
                pending.extend(graph[name] - reachable)
        self.assertEqual(set(files) - reachable, set(), "有模块无法从程序入口到达")

    def test_raw_connection_boundaries(self):
        # Keep a shrinking inventory for old feature-owned transactions and snapshots.
        # New consumers should ask Store for a reader, a write block or a savepoint.
        raw = set(
            """
            ai.quant_controller ai.session_controller
            app.backtest_service app.close_screen app.core app.file_actions
            app.market_desk app.review_service backtest.screening_service
            market.corporate_actions market.history_versions market.universe_versions
            market.watchlist_quality market.watchlist_refresh
            portfolio.account portfolio.blind_replay portfolio.exercise portfolio.workspace
            research.assessment research.close_downloads research.company_profile
            strategy.formulas strategy.rules strategy.strategy_drafts workers.reliability
        """.split()
        )
        self.assertLessEqual(len(raw), 30)
        direct = set()
        private = set()
        for path in [ROOT / "main.py", *(ROOT / "radar").rglob("*.py")]:
            text = path.read_bytes()
            if b"connection" not in text and b"_db" not in text:
                continue
            name = ".".join(path.relative_to(ROOT).with_suffix("").parts).removeprefix("radar.")
            for node in ast.walk(ast.parse(text)):
                if isinstance(node, ast.Attribute):
                    attr = node.attr
                elif (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "getattr"
                    and len(node.args) > 1
                    and isinstance(node.args[1], ast.Constant)
                ):
                    attr = node.args[1].value
                else:
                    continue
                if attr == "connection":
                    direct.add(name)
                if attr == "_db":
                    private.add(name)
        self.assertEqual(direct, raw)
        self.assertEqual(private, {"base.data_access", "market.store", "strategy.signal_lifecycle"})

    def test_source_boundaries(self):
        sources = [ROOT / "main.py", *(ROOT / "radar").rglob("*.py")]
        for pattern in ("*.js", "*.css"):
            for path in (ROOT / "ui").rglob(pattern):
                parts = path.relative_to(ROOT / "ui").parts
                self.assertTrue(
                    (len(parts) == 2 and parts[0] == "shared")
                    or (len(parts) == 3 and parts[0] == "pages"),
                    path,
                )
                self.assertFalse(re.search(r"\d", path.stem), path)
                sources.append(path)
        for path in sources:
            self.assertLessEqual(len(path.read_bytes().splitlines()), 800, str(path.relative_to(ROOT)))
