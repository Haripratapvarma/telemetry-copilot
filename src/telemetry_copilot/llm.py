"""LLM client wrapper and pricing.

The agent talks to any object with a `create(...)` method shaped like the Anthropic
Messages API. In production that is `AnthropicLLM`; in tests it is a scripted fake, so the
agent loop is tested without network calls or an API key.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Protocol

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"
DEFAULT_MODEL = os.environ.get("COPILOT_MODEL", HAIKU)


class LLM(Protocol):
    def create(self, *, model: str, system: str, messages: list[dict[str, Any]],
               tools: list[dict[str, Any]], max_tokens: int,
               tool_choice: dict[str, Any] | None = None) -> Any: ...


class AnthropicLLM:
    """Thin wrapper over the official SDK. Reads ANTHROPIC_API_KEY from the environment."""

    def __init__(self, api_key: str | None = None, timeout: float = 120.0) -> None:
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError('the agent needs: pip install -e ".[agent]"') from exc
        from .config import get_settings
        get_settings()  # loads .env into the environment
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set (add it to your .env file)")
        self._client = anthropic.Anthropic(api_key=key, timeout=timeout, max_retries=3)

    def create(self, *, model, system, messages, tools, max_tokens, tool_choice=None):
        kwargs: dict[str, Any] = dict(model=model, system=system, messages=messages,
                                      tools=tools, max_tokens=max_tokens)
        if tool_choice is not None:
            kwargs["tool_choice"] = tool_choice
        return self._client.messages.create(**kwargs)


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens."""

    input: float
    output: float
    long_input: float | None = None     # rate when one request's prompt exceeds the threshold
    long_output: float | None = None
    long_threshold: int = 100_000


# Published prices, checked December 2026 (platform.claude.com/docs/en/about-claude/pricing).
PRICES: dict[str, Price] = {
    HAIKU: Price(0.10, 0.50, long_input=0.50, long_output=2.50),
    SONNET: Price(2.00, 10.00),
}


def request_cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """Cost of one API request, or None for a model without a known price."""
    p = PRICES.get(model)
    if p is None:
        return None
    long = p.long_input is not None and input_tokens > p.long_threshold
    rate_in = p.long_input if long else p.input
    rate_out = p.long_output if long and p.long_output is not None else p.output
    return (input_tokens * rate_in + output_tokens * rate_out) / 1_000_000
