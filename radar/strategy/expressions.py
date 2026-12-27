"""A small numeric language parsed with Python syntax, never executed as Python.

Compilation produces a bounded tree of allow-listed operations over the current
sample. Missing inputs and invalid arithmetic propagate. There are no imports,
objects, loops, recursion, I/O, mutable state or general function calls.
"""

import ast
import operator

from radar.strategy import factors as factors53

_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Lt: operator.lt,
    ast.Gt: operator.gt,
    ast.LtE: operator.le,
    ast.GtE: operator.ge,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_CALLS = {"abs": (abs, 1), "max": (max, 2), "min": (min, 2)}
LIMIT = 5


def _parse(text):
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text) > 240
        or not text.isascii()
        or any(c in text for c in "#\r\n\\;")
    ):
        raise ValueError("公式用一行 1 至 240 个半角字符，使用指标代号")
    try:
        node = ast.parse(text.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ValueError("公式语法错误，请检查括号、指标代号和运算符") from exc
    if sum(1 for _ in ast.walk(node)) > 72:
        raise ValueError("公式过长，请拆分或精简运算")
    return node.body


def _compile(node, inputs, depth=0):
    if depth > 10:
        raise ValueError("公式嵌套超过 10 层")

    def child(n):
        return _compile(n, inputs, depth + 1)

    if isinstance(node, ast.Constant) and factors53.valid_number(node.value) and abs(node.value) <= 1e12:
        return ("number", float(node.value))
    if isinstance(node, ast.Name):
        if node.id not in factors53.FIELDS:
            raise ValueError("不可用或未知的基础因子 · " + node.id[:32])
        inputs.add(node.id)
        return ("read", node.id)
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        return (_BINARY[type(node.op)], child(node.left), child(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return (_UNARY[type(node.op)], child(node.operand))
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _BINARY:
        return (_BINARY[type(node.ops[0])], child(node.left), child(node.comparators[0]))
    if isinstance(node, ast.IfExp):
        return ("choose", child(node.test), child(node.body), child(node.orelse))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and not node.keywords
        and node.func.id in _CALLS
    ):
        func, count = _CALLS[node.func.id]
        if len(node.args) == count:
            return (func, *(child(n) for n in node.args))
    raise ValueError("公式只允许基础因子、数值、四则运算、比较、条件表达式及 abs、min、max")


def _value(tree, features):
    op = tree[0]
    if op == "number":
        return tree[1]
    if op == "read":
        val = features.get(tree[1])
        if not factors53.valid_number(val):
            raise ArithmeticError
        return float(val)
    if op == "choose":
        return _value(tree[2] if _value(tree[1], features) else tree[3], features)
    result = float(op(*(_value(node, features) for node in tree[1:])))
    if not factors53.valid_number(result):
        raise ArithmeticError
    return result


class Program:
    def __init__(self, definitions):
        if not isinstance(definitions, list) or len(definitions) > LIMIT:
            raise ValueError("最多使用 5 个本地定制因子")
        self.fields = dict(factors53.FIELDS)
        self.trees = {}
        self.inputs = set()
        normalized = set()
        titles = {v[0] for v in self.fields.values()}
        for item in definitions:
            if not isinstance(item, dict) or set(item) != {"key", "title", "expr"}:
                raise ValueError("请核对定制因子的字段")
            k, label, expr = item["key"], item["title"], item["expr"]
            if k not in [f"user{i}" for i in range(1, LIMIT + 1)] or k in self.trees:
                raise ValueError("定制因子代号不可重复")
            if (
                not isinstance(label, str)
                or not label.strip()
                or not label.isprintable()
                or len(label) > 24
                or label in titles
            ):
                raise ValueError("定制名称需唯一且在 24 字以内")
            titles.add(label)
            tree = _parse(expr)
            sig = ast.dump(tree)
            if sig in normalized or isinstance(tree, ast.Name):
                raise ValueError("请勿重复定义同一个因子")
            normalized.add(sig)
            deps = set()
            self.trees[k] = _compile(tree, deps)
            if not deps:
                raise ValueError("公式至少引用一项基础因子")
            self.inputs.update(deps)
            self.fields[k] = (label, "", "本机公式", max(self.fields[f][3] for f in deps), expr)

    def apply(self, features):
        for k, tree in self.trees.items():
            features.pop(k, None)
            try:
                features[k] = _value(tree, features)
            except ArithmeticError:
                continue
