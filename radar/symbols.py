"""Shared six-digit instrument syntax. Membership and tradability require separate evidence."""

import re

INDICES = ("sh000001", "sz399001", "sz399006", "sh000300")

# Default on-screen sample. A separate dated listing establishes market membership.
UNIVERSE = (
    "600519",
    "002463",
    "601899",
    "300750",
    "600036",
    "000001",
    "600276",
    "300308",
    "601318",
    "002594",
    "002475",
    "600900",
    "600580",
    "600030",
    "600547",
    "000858",
    "000063",
    "603259",
)

# Keep previously accepted 689 instruments readable in historical portfolios.
STOCK = re.compile(r"(?:00[0123]|30[012]|60[0135]|68[89])[0-9]{3}")


def mainland_share(code):
    """Restrict the new cross-exchange A-share universe to stocks (exclude STAR CDRs)."""
    return isinstance(code, str) and bool(STOCK.fullmatch(code)) and not code.startswith("689")
