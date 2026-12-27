"""Resolve the profile and executable used by workers and login entries."""

import os
import sys
from pathlib import Path

# Source trees and both desktop payloads keep the Python and UI trees together.
APP_ROOT = Path(__file__).resolve().parents[2]
PACKAGE = APP_ROOT / "radar"
LAYERS = ("base", "market", "strategy", "backtest", "portfolio", "research", "ai", "workers", "app")


def windows_default():
    return Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local") / "StockRadar"


def profile(*, windows):
    if override := os.getenv("STOCKRADAR_HOME"):
        return Path(override).absolute()
    if windows:
        return windows_default()
    return Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "stockradar"


def command(*, windows):
    if getattr(sys, "frozen", False) or (
        windows and Path(sys.executable).name.lower() == "stockradar.exe"
    ):
        return [sys.executable]
    return [sys.executable, "-B", str(APP_ROOT / "main.py")]
