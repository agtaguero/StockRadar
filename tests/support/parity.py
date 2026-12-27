"""合成数据和跨版本结果共用的逐字段核对。"""


def compare(expected, actual, path):
    """定位第一个差异。整数分、浮点数和布尔值即便数值相同也不能互换。"""
    if type(expected) is not type(actual):
        raise AssertionError(f"{path} 预期 {type(expected).__name__}，实际 {type(actual).__name__}")
    if isinstance(expected, dict):
        missing = expected.keys() - actual.keys()
        extra = actual.keys() - expected.keys()
        if missing or extra:
            raise AssertionError(f"{path} 缺少 {sorted(missing)}，多出 {sorted(extra)}")
        for key, value in expected.items():
            compare(value, actual[key], f"{path}.{key}")
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            raise AssertionError(f"{path} 预期 {len(expected)} 项，实际 {len(actual)} 项")
        for index, value in enumerate(expected):
            compare(value, actual[index], f"{path}[{index}]")
    elif expected != actual or (isinstance(expected, float) and expected.hex() != actual.hex()):
        raise AssertionError(f"{path} 预期 {expected!r}，实际 {actual!r}")
