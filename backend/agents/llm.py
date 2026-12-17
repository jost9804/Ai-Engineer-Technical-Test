"""One place for the language model client: provider, timeouts, errors and cost.

Every call returns how many tokens it used and how long it took, so each agent step can
record its cost. Any failure becomes `LLMUnavailable` with a reason staff can read.
"""

import asyncio
import time
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from typing import Any

import anthropic
from anthropic.types import TextBlockParam
from pydantic import BaseModel, ValidationError

from agents.budget import BUDGET_REACHED, budget_reached
from core.config import get_settings


@dataclass(frozen=True)
class Price:
    """USD per million tokens."""

    input: Decimal
    output: Decimal
    cache_read: Decimal

    @property
    def cache_write(self) -> Decimal:
        # Writing a prompt to the 5-minute cache costs 1.25 times the input price.
        return self.input * Decimal("1.25")


PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(Decimal("0.10"), Decimal("0.50"), cache_read=Decimal("0.01")),
    "claude-sonnet-5-5": Price(Decimal("2.00"), Decimal("10.00"), cache_read=Decimal("0.10")),
    "claude-sonnet-5": Price(Decimal("2.00"), Decimal("10.00"), cache_read=Decimal("0.20")),
}
DEFAULT_PRICE = PRICES["claude-sonnet-5-5"]
REFUSAL_FALLBACK_BETA = "server-side-fallback-2026-07-01"

Client = anthropic.AsyncAnthropic | anthropic.AsyncAnthropicBedrockMantle


@dataclass
class Usage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @property
    def cost_usd(self) -> Decimal:
        price = PRICES.get(self.model.removeprefix("anthropic."), DEFAULT_PRICE)
        cost = (
            self.input_tokens * price.input
            + self.output_tokens * price.output
            + self.cache_read_tokens * price.cache_read
            + self.cache_write_tokens * price.cache_write
        ) / 1_000_000
        return cost.quantize(Decimal("0.000001"))


@dataclass
class LLMUnavailable(Exception):
    """The model could not give a usable answer. `reason` is safe to show to staff."""

    reason: str
    usage: Usage | None = field(default=None)

    def __str__(self) -> str:
        return self.reason


def llm_configured() -> bool:
    settings = get_settings()
    return settings.llm_provider == "bedrock" or bool(settings.anthropic_api_key)


def model_id(name: str) -> str:
    return f"anthropic.{name}" if get_settings().llm_provider == "bedrock" else name


@lru_cache
def get_client() -> Client:
    settings = get_settings()
    options: dict[str, Any] = {"timeout": settings.llm_timeout_seconds, "max_retries": 2}
    if settings.llm_provider == "bedrock":
        return anthropic.AsyncAnthropicBedrockMantle(aws_region=settings.aws_region, **options)
    return anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, **options)


def _friendly_error(exc: anthropic.APIError) -> str:
    if isinstance(exc, anthropic.APITimeoutError):
        return "The language model took too long to answer."
    if isinstance(exc, anthropic.APIConnectionError):
        return "Couldn't reach the language model service."
    if isinstance(exc, anthropic.RateLimitError):
        return "The language model service is busy right now."
    if isinstance(exc, anthropic.AuthenticationError):
        return "The language model service rejected our credentials."
    if isinstance(exc, anthropic.APIStatusError):
        return f"The language model service returned an error ({exc.status_code})."
    return "The language model service failed."


def _usage(model: str, response: Any, started: float) -> Usage:
    usage = response.usage
    return Usage(
        model=getattr(response, "model", None) or model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        latency_ms=round((time.perf_counter() - started) * 1000),
        cache_read_tokens=getattr(usage, "cache_read_input_tokens", None) or 0,
        cache_write_tokens=getattr(usage, "cache_creation_input_tokens", None) or 0,
    )


def _cached_system(text: str) -> list[TextBlockParam]:
    """The system prompt never changes between cases, so it is marked for prompt caching.

    The API only caches prompts of at least 512 tokens on these models; shorter ones are
    sent normally, at no extra cost.
    """
    return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]


def _not_configured() -> LLMUnavailable:
    return LLMUnavailable("No language model is configured (ANTHROPIC_API_KEY is empty).")


async def _check_available() -> None:
    if not llm_configured():
        raise _not_configured()
    if await asyncio.to_thread(budget_reached):
        raise LLMUnavailable(BUDGET_REACHED)


async def parse[T: BaseModel](
    *, model: str, system: str, user: str, output_type: type[T], max_tokens: int = 2000
) -> tuple[T, Usage]:
    """Ask for an answer that matches `output_type` exactly (structured output)."""
    await _check_available()
    started = time.perf_counter()
    try:
        response = await get_client().messages.parse(
            model=model_id(model),
            max_tokens=max_tokens,
            system=_cached_system(system),
            messages=[{"role": "user", "content": user}],
            output_format=output_type,
            output_config={"effort": "low"},
        )
    except anthropic.APIError as exc:
        raise LLMUnavailable(_friendly_error(exc)) from exc
    except ValidationError as exc:
        raise LLMUnavailable("The model's answer did not have the expected format.") from exc

    usage = _usage(model, response, started)
    if response.stop_reason == "refusal":
        raise LLMUnavailable("The model declined to answer this message.", usage)
    if response.parsed_output is None:
        raise LLMUnavailable("The model's answer could not be read.", usage)
    return response.parsed_output, usage


async def complete(
    *, model: str, system: str, user: str, max_tokens: int = 1500
) -> tuple[str, Usage]:
    """Free text answer. On the Claude API, a refused request is retried on a fallback model."""
    await _check_available()
    client = get_client()
    started = time.perf_counter()
    request: dict[str, Any] = {
        "model": model_id(model),
        "max_tokens": max_tokens,
        "system": _cached_system(system),
        "messages": [{"role": "user", "content": user}],
        "output_config": {"effort": "low"},
    }
    try:
        if isinstance(client, anthropic.AsyncAnthropic):
            response: Any = await client.beta.messages.create(
                **request, betas=[REFUSAL_FALLBACK_BETA], fallbacks="default"
            )
        else:
            response = await client.messages.create(**request)
    except anthropic.APIError as exc:
        raise LLMUnavailable(_friendly_error(exc)) from exc

    usage = _usage(model, response, started)
    if response.stop_reason == "refusal":
        raise LLMUnavailable("The model declined to write this reply.", usage)
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if not text:
        raise LLMUnavailable("The model returned an empty reply.", usage)
    return text, usage
