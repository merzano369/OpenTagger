"""Де програма тримає власні дані."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from opentagger import APP_NAME


def data_dir() -> Path:
    """Папка даних програми; змінна OPENTAGGER_HOME дозволяє вказати іншу."""
    if home := os.environ.get("OPENTAGGER_HOME"):
        return Path(home)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / APP_NAME
    base = os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")
    return Path(base) / APP_NAME.lower()
