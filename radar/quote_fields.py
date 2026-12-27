"""Quote fields shared by importers, workers and the interactive quote cache."""

# A small, local classification for the startup universe. No price data here.
SECTORS = {
    code: sector
    for sector, items in {
        "食品饮料": "600519 000858",
        "银行": "600036 000001",
        "医药生物": "600276 603259",
        "非银金融": "601318 600030",
        "通信设备": "300308 000063",
        "电子元件": "002463 002475",
        "汽车整车": "002594",
        "有色金属": "601899 600547",
        "电力设备": "300750 600580",
        "公用事业": "600900",
    }.items()
    for code in items.split()
}


def tick_bar(q):
    return dict(
        date=q["time"][:10],
        close=q["price"],
        **{k: q.get(k, 0) for k in ("open", "high", "low", "volume", "amount")},
    )
