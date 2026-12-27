"""自定义交易回测。候选策略只接触训练段及其之前的历史。"""

from collections import defaultdict
from contextlib import closing
from copy import deepcopy
from datetime import date
from itertools import product
from pathlib import Path
from statistics import fmean

from radar.backtest import daily_portfolio as portfolio16
from radar.base import database as sqlite3
from radar.base import sessions as trading
from radar.strategy import formulas as formula26
from radar.strategy import signals as signals16


def _targets(strategy):
    """用已校验的条件树生成可调字段白名单。路径中的数字表示子条件下标。"""
    fields = {key: (strategy, key) for key in ("takeProfit", "stopLoss")}

    def visit(group, prefix):
        for i, child in enumerate(group["conditions"]):
            path = f"{prefix}.{i}"
            if "conditions" in child:
                visit(child, path)
            else:
                for key in ("value", "streak", "days"):
                    if key != "days" or child.get("days"):
                        fields[f"{path}.{key}"] = (child, key)

    for side in ("buy", "sell"):
        if strategy.get(side):
            visit(strategy[side], side)
    return fields


def variant(strategy, grid, values):
    copy = deepcopy(strategy)
    fields = _targets(copy)
    for axis, value in zip(grid, values, strict=True):
        node, key = fields[axis["key"]]
        node[key] = value
    return formula26.normalize(copy)


def validate_grid(strategy, grid):
    if not isinstance(grid, list) or len(grid) > 3:
        raise ValueError("最多同时优化三个参数")
    fields = _targets(strategy)
    seen = set()
    count = 1
    for axis in grid:
        if not isinstance(axis, dict) or set(axis) != {"key", "values"}:
            raise ValueError("请指定要优化的参数及候选值")
        key, values = axis["key"], axis["values"]
        if not isinstance(key, str) or key not in fields or key in seen:
            raise ValueError("优化参数无效或重复")
        seen.add(key)
        if (
            not isinstance(values, list)
            or not 2 <= len(values) <= 10
            or any(type(v) not in (int, float) or not -1e12 <= v <= 1e12 for v in values)
            or len(set(values)) != len(values)
        ):
            raise ValueError("每个参数请提供 2 至 10 个不同的有效数字")
        count *= len(values)
        if count > 64:
            raise ValueError("参数组合不能超过 64 组，请减少候选值")
        for value in values:
            variant(strategy, [axis], [value])
    return count


def _snapshot(path, p, days, info, check, progress):
    # 用库中全部可用前史预热递推指标，沿用 signals16 的 40 万条读取上限。
    first = date.fromisoformat(p["first"])
    day = date.fromisoformat(days[0])
    before = []
    while not before or day > first:
        day = trading.previous_session(day)
        before.append(day.isoformat())
    if not all(trading.verified(date.fromisoformat(d)) for d in days + before):
        info["warnings"].append("部分日期超出已核对的交易所日历，按工作日推算。")
    url = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(url, uri=True, timeout=8)) as db:
        db.execute("BEGIN")
        names, _ = signals16._labels(db, {"quotes"}, p["codes"], info)
        bars = signals16._load(db, p["codes"], {}, before[::-1], days, info, check, progress)
    if info["missingBars"] == len(days) * len(p["codes"]):
        raise ValueError("所选股票在区间内没有有效收盘数据，请调整股票池或日期")
    return dict(names=names, bars=bars)


class _Segment:
    """一段行情对应一个独立账户。只复用指标缓存，不继承此前持仓或委托。"""

    def __init__(self, snapshot, days, p, check, cancel):
        self.p, self.check, self.cancel = p, check, cancel
        self.days = days
        self.data = dict(snapshot, days=days)
        self.series = {}
        for code in p["codes"]:
            check()
            self.series[code] = formula26.prepare_series(list(snapshot["bars"][code].values()))

    def simulate(self, strategy):
        buys, sells = defaultdict(list), defaultdict(list)
        missing = 0
        for code, series in self.series.items():
            self.check()
            signals = series.signals(strategy, self.days[0], self.days[-1])
            for day in self.days:
                buy, sell = signals.get(day, (None, None))
                missing += buy is None
                if buy:
                    buys[day].append(dict(date=day, code=code, strategy=strategy["name"], score=0))
                if sell:
                    sells[day].append(code)
        # 关闭旧版固定持有期退出，完全由卖出条件及止盈止损决定。
        params = dict(
            self.p,
            holdingDays=len(self.days) + 1,
            takeProfit=strategy["takeProfit"],
            stopLoss=strategy["stopLoss"],
        )
        result = portfolio16.run(self.data, buys, params, cancel=self.cancel, sell_signals=sells)
        if missing:
            result["warnings"].append(f"{missing} 个股票交易日缺少买入指标所需数据，未据此入场。")
        result.update(start=self.days[0], end=self.days[-1], signals=sum(map(len, buys.values())))
        return result


def _sensitivity(rows, grid):
    # 完整笛卡尔积，每个值都与另外几维的相同候选集交叉，均值可直接对照。
    output = []
    for index, axis in enumerate(grid):
        series = []
        for value in axis["values"]:
            matches = [r for r in rows if r["values"][index] == value]
            series.append(
                dict(
                    value=value,
                    count=len(matches),
                    active=sum(r["filled"] > 0 for r in matches),
                    meanReturn=round(fmean(r["totalReturn"] for r in matches), 6),
                    meanDrawdown=round(fmean(r["maxDrawdown"] for r in matches), 6),
                    meanScore=round(fmean(r["score"] for r in matches), 6),
                )
            )
        means = [r["meanReturn"] for r in series]
        output.append(dict(key=axis["key"], spread=round(max(means) - min(means), 6), series=series))
    return output


def _train(snapshot, days, p, check, cancel, progress):
    # 物理截断，包括个股与基准。直到完成排名，指标和撮合模块都无法看到验证段。
    history = {
        code: {d: bar for d, bar in bars.items() if d <= days[-1]}
        for code, bars in snapshot["bars"].items()
    }
    segment = _Segment(dict(snapshot, bars=history), days, p, check, cancel)
    grid = p["grid"]
    rows, best, best_run = [], None, None
    for i, values in enumerate(product(*(axis["values"] for axis in grid)), 1):
        progress(f"训练段选参 · {i} / {p['count']} 组")
        check()
        strategy = variant(p["strategy"], grid, values)
        run = segment.simulate(strategy)
        m = run["metrics"]
        score = m["totalReturn"] - (m["maxDrawdown"] if p["objective"] == "risk" else 0)
        row = dict(
            values=list(values),
            score=round(score, 6),
            **{k: m[k] for k in ("totalReturn", "maxDrawdown", "trades", "filled", "winRate")},
        )
        rows.append(row)
        if m["filled"] and (best is None or row["score"] > best["score"]):
            best, best_run = row, run
    if best is None:
        raise ValueError("所有训练组合均未成交，无法选参。请检查区间、股票池、资金与条件。")
    rows.sort(key=lambda r: (not r["filled"], -r["score"]))
    strategy = variant(p["strategy"], grid, best["values"])
    return dict(training=best_run, rows=rows, selected=strategy, sensitivity=_sensitivity(rows, grid))


def compute(path, params, cancel, progress):
    def check():
        if cancel is not None and cancel.is_set():
            raise InterruptedError("回测已取消")

    check()
    p = params
    _, days = signals16._calendar(p["start"], p["end"])
    warnings = ["使用当前股票池及简称，存在幸存者偏差。未复权行情可能受除权影响。"]
    info = dict(missingBars=0, warnings=warnings)
    snapshot = _snapshot(path, p, days, info, check, progress)
    result = dict(params=p, info=info, selected=p["strategy"], metrics=formula26.METRICS)
    if p["grid"]:
        split = p["trainDays"]
        progress("准备训练区间指标")
        check()
        result.update(_train(snapshot, days[:split], p, check, cancel, progress))
        days = days[split:]
        warnings.append("尝试的组合越多，越可能过拟合。反复查看验证段并调参会使它失去样本外意义。")
        if result["training"]["metrics"]["trades"] < 20:
            warnings.append("训练段入选组合平仓少于 20 笔，排名可能受偶然交易影响。")
        progress("已锁定参数 · 独立验证后段行情")
    else:
        progress("逐日计算信号与组合成交")
    check()
    run = _Segment(snapshot, days, p, check, cancel).simulate(result["selected"])
    m = run["metrics"]
    if not m["filled"]:
        warnings.append("本段没有成交，请核对信号数量、拒单原因、日线覆盖及每笔可用资金。")
    elif m["trades"] < 20:
        warnings.append("平仓少于 20 笔，样本较少，胜率不稳定。")
    if p["grid"] and result["training"]["metrics"]["totalReturn"] > 0 >= m["totalReturn"]:
        warnings.append("训练收益为正，样本外未能保持盈利。请检查参数稳定性和市场环境变化。")
    check()
    return dict(result, run=run)
