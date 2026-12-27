"""Small fictional quotes with the wire shape observed before and after the opening."""

from datetime import datetime


def at(hm):
    return datetime.fromisoformat("2026-12-14 " + hm)


NAMES = {
    "sh000001": "上证指数",
    "sz399001": "深证成指",
    "sz399006": "创业板指",
    "sh000300": "沪深300",
    "sh600519": "云岭样本",
    "sz002463": "晨星样本",
}


def wire(
    symbol="sh600519",
    stamp="09:19:24",
    *,
    sina=False,
    matched=False,
    prev="10.20",
    price="10.30",
    bid="10.30",
    ask="10.30",
    volume=None,
):
    volume = ("2100" if matched else "0") if volume is None else volume
    op = price if matched else "0"
    amount = "21630" if matched else "0"
    name = NAMES.get(symbol, "测试证券")
    if sina:
        fields = [name, op, prev, price if matched else "0", op, op, bid, ask, volume, amount]
        fields.extend([""] * 20 + ["2026-12-14", stamp])
        return f'var hq_str_{symbol}="{",".join(fields)}";'
    fields = [""] * 38
    fields[1:7] = [name, symbol[2:], price, prev, op, volume]
    fields[9], fields[19] = bid, ask
    fields[30] = "20261214" + stamp.replace(":", "")
    fields[33:38] = [op, op, f"{price}/{volume}/{amount}", volume, "0"]
    return f'v_{symbol}="{"~".join(fields)}";'


def bar(day="2026-12-11", price=10.20):
    return dict(date=day, open=10, high=11, low=9, close=price, volume=2000, source="测试日线")
