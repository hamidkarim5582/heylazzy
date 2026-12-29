"""Offline token estimate for text sent to the model (no API calls).

Roughly 4 characters per token for English-like text, plus a 10% safety margin. Exact
counts come from real API responses from M4 on.
"""

from __future__ import annotations

CHARS_PER_TOKEN = 4
SAFETY_MARGIN_PERCENT = 110


def estimate_tokens(text: str) -> int:
    """ceil(chars / 4 * 1.10), in integer maths so there is no float rounding error."""
    numerator = len(text) * SAFETY_MARGIN_PERCENT
    denominator = CHARS_PER_TOKEN * 100
    return -(-numerator // denominator)
