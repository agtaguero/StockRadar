"""Local, anonymous feed quality snapshots and explicit two-provider checks."""

import threading

from radar.market import crosscheck as _pairs
from radar.market import feed_policy as sources17
from radar.market import quotes as feeds

_lock = threading.Lock()
_cross = {}
_FIELDS = ("checked", "total", "matched", "conflicts", "missing", "delayed", "preopen")


def crosscheck(codes: list[str]) -> dict:
    """Return original quotes and reasons to the caller, retaining only anonymous totals."""
    result = _pairs.check(codes)
    with _lock:
        _cross.update({key: result[key] for key in _FIELDS})
    return result


def snapshot() -> dict:
    """No network or local database access. Each call returns an independent JSON-safe value."""
    with _lock:
        cross = dict(_cross)
    order = [sources17.NAMES[i] for i in feeds.providers("报价")]
    return dict(rows=sources17.status(), order=order, cross=cross)


def _value(number, unit=""):
    return "—" if number is None else f"{number:g}{unit}"


def report() -> str:
    """Human-readable summary. Do not include request URLs, symbols, account data or raw errors."""
    state = snapshot()
    order = " → ".join(state["order"]) or "服务商暂停请求，请稍后再试"
    lines = ["本次运行的免费行情源", f"自动报价顺序　{order}"]
    for r in state["rows"]:
        label = r["state"] if r["enabled"] else f"自动备用已关闭 · {r['state']}"
        lines.extend(
            [
                "",
                f"{r['source']}　{label}　综合 {_value(r['score'])} / 100",
                f"累计成功 {r['successes']} 次，失败 {r['failures']} 次，重试 {r['retries']} 次，"
                f"成功率 {_value(r['success_rate'], '%')}",
                f"最近 {r['samples']} 次　成功率 {_value(r['recent_rate'], '%')}　"
                f"成功平均 {_value(r['avg_ms'], ' ms')}　速度 {_value(r['speed'])}　稳定性 {_value(r['stability'])}",
            ]
        )
        if r["checked"]:
            lines.append(f"上次{r['kind']}　{r['checked']}　{_value(r['latency_ms'], ' ms')}")
        if r["error"]:
            lines.append(f"最近异常　{r['error']}")
    lines.append("")
    check = state["cross"]
    if check:
        lines.extend(
            [
                f"最近一次腾讯与新浪核价　{check['checked']}",
                f"共 {check['total']} 个，一致 {check['matched']}，冲突 {check['conflicts']}，"
                f"缺失 {check['missing']}，时间差或过期 {check['delayed']}，盘前参考 {check['preopen']}。",
            ]
        )
    else:
        lines.append("本次运行尚未进行双源核价。")
    lines.extend(
        [
            "",
            "综合评分取最近 24 次请求，结合成功率、响应速度和连续稳定性。短横线表示样本不足。",
            "自动报价仅按最近 90 秒的自动报价样本择源，仍逐只校验时效。手动核价不改变顺序。",
            "仅在内存统计，退出后清零。行情可能延迟，重要价格请向券商或交易所核实。",
        ]
    )
    return "\n".join(lines)
