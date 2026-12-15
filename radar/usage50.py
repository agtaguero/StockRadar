"""Only provider-reported counts, never billing estimates or raw account metadata."""

KEYS = ("reports", "inputTokens", "outputTokens", "cachedTokens", "cacheReports")


def counts():
    return dict.fromkeys(KEYS, 0)


def measured(value):
    if not isinstance(value, dict):
        return {}
    prompt = value.get("prompt_tokens")
    completion = value.get("completion_tokens")
    if not (
        type(prompt) is int
        and 1 <= prompt <= 10**8
        and type(completion) is int
        and 0 <= completion <= 10**8
    ):
        return {}
    total = value.get("total_tokens", prompt + completion)
    if type(total) is not int or total != prompt + completion:
        return {}
    counts = dict(reports=1, inputTokens=prompt, outputTokens=completion)
    details = value.get("prompt_tokens_details")
    cached = details.get("cached_tokens") if isinstance(details, dict) else None
    if type(cached) is int and 0 <= cached <= prompt:
        counts.update(cachedTokens=cached, cacheReports=1)
    return counts


def record(day, usage):
    for key in KEYS:
        day[key] = day.get(key, 0) + usage.get(key, 0)


def stop(s):
    """Every reserved call counts, even after process loss or cancellation without a reply."""
    limit = s["config"].get("tokenLimit", 0)
    if not limit:
        return ""
    day = s["today"]
    if day.get("reports", 0) < day["calls"]:
        return "部分请求缺少用量回报，按设置停止今日新请求"
    if day["inputTokens"] + day["outputTokens"] >= limit:
        return "已达到每日 token 停止线，今日不再发起请求"
    return ""
