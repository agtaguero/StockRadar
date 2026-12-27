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
