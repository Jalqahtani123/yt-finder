"""Text that goes into somebody's spreadsheet."""

from __future__ import annotations

from typing import Any


def safe_cell(value: Any) -> Any:
    """Stop a channel named "=IMPORTXML(...)" from becoming a live formula, also behind spaces. Numbers stay numbers."""
    if not isinstance(value, str) or not value:
        return value
    risky = value[0] in "=+-@\t\r" or value.lstrip()[:1] in ("=", "+", "-", "@")
    return f"'{value}" if risky else value
