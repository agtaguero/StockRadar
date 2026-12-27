"""Public API capabilities only. Never probe accounts or switch models on failure.

Checked 2026-12-15 against the model pages linked in docs/plan-5.0.md. Prices are
editable examples in USD per million standard text tokens, never billing rules.
"""

import re

DEFAULT = "gpt-6-luna"
RATE_DATE = "2026-12-15"
RATES = {
    DEFAULT: (0.1, 0.5),
    "gpt-5.4-mini": (0.75, 4.5),
    "gpt-6.2-sol": (2, 10),
    "gpt-6.3-astra": (8, 40),
}

# Exact modern aliases and published snapshots. An arbitrary provider's identically
# named model must not inherit parameters intended for the OpenAI endpoint.
_MODERN = {
    "gpt-5.1": "2025-11-13",
    "gpt-5.2": "2025-12-11",
    "gpt-5.4": "2026-03-05",
    "gpt-5.4-mini": "2026-03-17",
    "gpt-5.4-nano": "2026-03-17",
    "gpt-5.5": "2026-04-23",
    "gpt-5.6-terra": "",
    DEFAULT: "",
    "gpt-6.2-sol": "",
    "gpt-6.3-astra": "",
}
_ALIASES = {f"{k}-{day}": k for k, day in _MODERN.items() if day}
_LEGACY = re.compile(
    r"(?:gpt-4o-mini|gpt-4\.1(?:-mini|-nano)?|gpt-5(?:-mini|-nano)?)(?:-\d{4}-\d\d-\d\d)?"
)


_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:+-]*(?:/[A-Za-z0-9][A-Za-z0-9._:+-]*)*")
_KEY_LIKE = re.compile(r"(?:^|/)sk-[a-z0-9_-]{6,}", re.I)


def valid_name(value):
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 128
        and bool(_MODEL.fullmatch(value))
        and not _KEY_LIKE.search(value)
    )


def structured(model):
    return isinstance(model, str) and (
        model in _MODERN
        or model in _ALIASES
        or bool(_LEGACY.fullmatch(model))
        or model in ("gpt-4o", "gpt-4o-2024-08-06", "gpt-4o-2024-11-20")
    )


def effort(provider, model, stage):
    """Keep per-stage reasoning bounded. Sol and Astra reject 'none'."""
    if provider != "openai" or stage not in ("scout", "decide"):
        return None
    name = _ALIASES.get(model, model)
    if name in ("gpt-6.2-sol", "gpt-6.3-astra"):
        return "low"
    if name in _MODERN:
        return "none" if stage == "scout" else "low"
    if re.fullmatch(r"gpt-5(?:-mini|-nano)?(?:-\d{4}-\d\d-\d\d)?", name):
        return "minimal" if stage == "scout" else "low"
    return None


def hints(meta):
    model, provider = meta.get("model", ""), meta.get("provider", "")
    if provider == "chatgpt":
        return dict(plan=True, scout=None, decide=None, rates=None)
    rates = RATES.get(_ALIASES.get(model, model)) if provider == "openai" else None
    return dict(
        scout=effort(provider, model, "scout"),
        decide=effort(provider, model, "decide"),
        rates=dict(day=RATE_DATE, input=rates[0], output=rates[1]) if rates else None,
    )


def output_limit(limit):
    if type(limit) is not int or not 2048 <= limit <= 8192:
        raise ValueError("每次输出上限须为 2,048 至 8,192 之间的整数")
    return limit
