"""What tokens cost, in one place. Check against Anthropic's pricing page when it changes.

Prices are US dollars per million tokens (checked 2026-12-30; cache writes are the 5-minute
kind).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from agent.models.base import Observation, Usage

PIXELS_PER_IMAGE_TOKEN = 750
BYTES_PER_TOKEN = 2  # deliberately low, so estimates err on the expensive side


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_write: float
    cache_read: float

    def usage(
        self, *, fresh: int = 0, output: int = 0, cache_write: int = 0, cache_read: int = 0
    ) -> Usage:
        cost = (
            fresh * self.input
            + output * self.output
            + cache_write * self.cache_write
            + cache_read * self.cache_read
        ) / 1_000_000
        return Usage(fresh, output, cache_write, cache_read, cost)

    def worst_case(self, *, prompt: int, output: int) -> float:
        """Nothing read from the cache and the longest possible answer."""
        dearest_input = max(self.input, self.cache_write)
        return (prompt * dearest_input + output * self.output) / 1_000_000


CLAUDE_SONNET_5_5 = Price(input=2.0, output=10.0, cache_write=2.5, cache_read=0.10)


def text_tokens(text: str) -> int:
    return math.ceil(len(text.encode("utf-8", "replace")) / BYTES_PER_TOKEN)


def observation_tokens(observation: Observation) -> int:
    width, height = observation.image_size
    image = math.ceil(width * height / PIXELS_PER_IMAGE_TOKEN)
    texts = observation.screen_text + (observation.answer or "")
    return image + text_tokens(texts) + 200  # 200: block structure and the result line
