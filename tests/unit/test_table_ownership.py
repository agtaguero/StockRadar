"""从源码字面量核对 SQLite 表的日常写入归属，不导入应用或执行 SQL。"""

import ast
import re
import unittest
from collections import defaultdict
from pathlib import Path

RADAR = Path(__file__).resolve().parents[2] / "radar"

# 只豁免下面指定的表。旧版升级、教学内存库和安装包自检都不能充当日常写入者。
EXCEPTIONS = {
    "bars": {"market/migrations.py", "market/volume_units.py", "strategy/sentiment_cycle.py"},
    "quotes": {"market/volume_units.py"},
    "rules": {"market/migrations.py"},
    "minute25": {"strategy/sentiment_cycle.py"},
    "fills37": {"app/package_checks.py"},
}

# 语句起点也包含触发器 BEGIN 和 WITH 子句结尾。排除 ON CONFLICT ... DO UPDATE SET。
STATEMENT = re.compile(
    r"(?:^|;|\bBEGIN\b|\))\s*(?:(?:--[^\n]*\n|/\*.*?\*/)\s*)*"
    r"(?:(CREATE\s+(?:TEMP(?:ORARY)?\s+)?TABLE(?:\s+IF\s+NOT\s+EXISTS)?)"
    r"|(?:INSERT(?:\s+OR\s+\w+)?|REPLACE)\s+INTO|UPDATE(?:\s+OR\s+\w+)?|DELETE\s+FROM)\s+"
    r"""(?:["`\[]?(?:main|temp)["`\]]?\s*\.\s*)?["`\[]?([\w{}%?]*)""",
    re.I | re.S,
)


def statements(node, names):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
        return  # 模块、类和函数的说明文字
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        text = node.value
    elif isinstance(node, ast.JoinedStr):
        text = "".join(
            part.value if isinstance(part, ast.Constant) else "{" + getattr(part.value, "id", "?") + "}"
            for part in node.values
        )
    else:
        # 监测记录按固定表名元组循环清理。保留循环作用域，遇到未知动态表名要求复核。
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name):
            if isinstance(node.iter, (ast.Tuple, ast.List)) and all(
                isinstance(item, ast.Constant) and isinstance(item.value, str) for item in node.iter.elts
            ):
                names = {**names, "{" + node.target.id + "}": ast.literal_eval(node.iter)}
        for child in ast.iter_child_nodes(node):
            yield from statements(child, names)
        return
    for create, name in STATEMENT.findall(text):
        targets = [name] if name.isidentifier() else names.get(name)
        if not targets:
            raise AssertionError(f"第 {node.lineno} 行的动态表名需复核，{text[:80]!r}")
        for table in targets:
            yield bool(create), table.lower()


class TableOwnership(unittest.TestCase):
    def test_dynamic_table_names_and_upsert(self):
        tree = ast.parse("""for table in ("a", "b"):
    db.execute(f"DELETE FROM {table} WHERE day<?")
db.execute("INSERT INTO main.[a] VALUES(?) ON CONFLICT(x) DO UPDATE SET x=1")
""")
        self.assertEqual(list(statements(tree, {})), [(False, "a"), (False, "b"), (False, "a")])
        with self.assertRaisesRegex(AssertionError, "动态表名"):
            list(statements(ast.parse('db.execute(f"DELETE FROM {unknown}")'), {}))

    def test_single_writer_per_table(self):
        self.assertTrue(RADAR.is_dir())
        created, writers = set(), defaultdict(set)
        for path in sorted(RADAR.rglob("*.py")):
            module = path.relative_to(RADAR).as_posix()
            tree = ast.parse(path.read_bytes(), filename=module)
            with self.subTest(module=module):
                for create, table in statements(tree, {}):
                    if create:
                        created.add(table)
                    elif module not in EXCEPTIONS.get(table, ()):
                        writers[table].add(module)
        required = {"alerts", "positions", "watch", "quotes", "bars", "fills37", "rules", "minute25"}
        self.assertFalse(required - (created & writers.keys()), "关键表未识别")
        for table in sorted(created | writers.keys()):
            with self.subTest(table=table):
                self.assertIn(table, created)
                self.assertEqual(len(writers[table]), 1, sorted(writers[table]))
