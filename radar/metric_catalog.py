"""Names and units shared by condition parsing, coverage and historical simulation."""

FUNDS = {
    "main": ("主力净流入", "元"),
    "big": ("大单净流入", "元"),
    "super": ("超大单净流入", "元"),
    "streak": ("主力连续净流入", "日"),
}
EXTRA = {
    **FUNDS,
    "industry": ("行业", ""),
    "pe": ("市盈率 PE", "倍"),
    "pb": ("市净率 PB", "倍"),
    "roe": ("净资产收益率 ROE", "%"),
    "profitGrowth": ("净利润同比", "%"),
    "revenueGrowth": ("营收同比", "%"),
    "debt": ("资产负债率", "%"),
    "cashflow": ("经营现金流", "元"),
    "margin": ("毛利率", "%"),
    "holders": ("股东户数", "户"),
    "holderChange": ("股东户数变化率", "%"),
    "institution": ("机构持股占流通股", "%"),
}
_FIELDS = {
    "stock": ("main", "big", "super", "net5", "streak"),
    "report": ("roe", "revenueGrowth", "profitGrowth", "debt", "cashflow", "margin"),
    "value": ("pe", "pb", "industry"),
}
_LABELS = dict(EXTRA, net5=("近 5 日主力净流入", "元"))
BACKTEST_METRICS = {
    key: dict(key=key, label=_LABELS[key][0], unit=_LABELS[key][1], kind=kind)
    for kind, keys in _FIELDS.items()
    for key in keys
}
