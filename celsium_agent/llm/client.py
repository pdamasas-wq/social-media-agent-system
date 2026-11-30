"""Thin wrapper around the Anthropic SDK used by every agent.

- Structured outputs (`output_config.format`) validated again with Pydantic.
- Server-side refusal fallback opted in (`fallbacks="default"`).
- Stable system prompt is cached (`cache_control`) — agents share the brand core across a run.
- Every call is costed and recorded; a monthly budget cap stops runaway spend.
- LLM_MODE=stub returns the agent's own clearly labelled stub (tests/demo only);
  LLM_MODE=disabled (or a missing key) raises LLMUnavailable so callers report it honestly.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from celsium_agent.db.models import LLMUsage
from celsium_agent.settings import Settings, secret

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

FALLBACK_BETA = "server-side-fallback-2026-07-01"

# USD per million tokens (input, output). Source: Anthropic pricing, cached 2026-11.
PRICING = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.00, 40.00),
}

_UNSUPPORTED_SCHEMA_KEYS = {
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength",
    "pattern", "format", "minItems", "maxItems", "uniqueItems", "default", "examples",
}


class LLMUnavailable(RuntimeError):
    """No usable LLM (missing key, disabled, or budget exhausted)."""


class LLMRefused(RuntimeError):
    pass


class LLMOutputError(RuntimeError):
    pass


@dataclass
class LLMResult:
    output: Any
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    stub: bool = False
    raw_text: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Pydantic JSON schema adapted for structured outputs: closed objects, no unsupported keywords."""
    schema = model.model_json_schema()

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            # Keys inside "properties"/"$defs" are field/definition NAMES (e.g. a field called "format"),
            # not schema keywords — never filter them.
            node = {k: ({name: walk(sub) for name, sub in v.items()} if k in ("properties", "$defs") else walk(v))
                    for k, v in node.items() if k not in _UNSUPPORTED_SCHEMA_KEYS}
            if node.get("type") == "object" or "properties" in node:
                node["additionalProperties"] = False
                node.setdefault("required", list(node.get("properties", {}).keys()))
            return node
        if isinstance(node, list):
            return [walk(n) for n in node]
        return node

    return walk(schema)


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = PRICING.get(model, PRICING["claude-opus-5-5"])
    return round(input_tokens / 1e6 * price_in + output_tokens / 1e6 * price_out, 6)


class LLMClient:
    def __init__(self, settings: Settings, session: Session | None = None, client: Any | None = None):
        self.settings = settings
        self.session = session
        self.mode = settings.llm_mode
        self._client = client
        if self._client is None and self.mode == "live":
            key = secret(settings.anthropic_api_key)
            if key:
                self._client = anthropic.Anthropic(
                    api_key=key, base_url=settings.celsium_anthropic_base_url, max_retries=3, timeout=300.0
                )

    @property
    def available(self) -> bool:
        return self.mode == "stub" or (self.mode == "live" and self._client is not None)

    def unavailable_reason(self) -> str:
        if self.mode == "disabled":
            return "LLM_MODE=disabled"
        if self._client is None:
            return "ANTHROPIC_API_KEY is not set"
        return ""

    # ----------------------------------------------------------------- budget
    def month_spend(self) -> float:
        if self.session is None:
            return 0.0
        start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        total = self.session.scalar(select(func.coalesce(func.sum(LLMUsage.cost_usd), 0.0)).where(LLMUsage.created_at >= start))
        return float(total or 0.0)

    def _check_budget(self) -> None:
        cap = self.settings.llm_monthly_budget_usd
        if cap and self.month_spend() >= cap:
            raise LLMUnavailable(f"Monthly LLM budget of ${cap:.2f} reached")

    def _record(self, agent: str, model: str, usage: Any) -> tuple[int, int, float]:
        in_tok = int(getattr(usage, "input_tokens", 0) or 0) + int(getattr(usage, "cache_read_input_tokens", 0) or 0) \
            + int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
        out_tok = int(getattr(usage, "output_tokens", 0) or 0)
        cost = estimate_cost(model, in_tok, out_tok)
        if self.session is not None:
            self.session.add(LLMUsage(agent=agent, model=model, input_tokens=in_tok, output_tokens=out_tok, cost_usd=cost))
            self.session.flush()
        return in_tok, out_tok, cost

    # ----------------------------------------------------------------- calls
    def _create(self, agent: str, **kwargs: Any) -> Any:
        if not self.available or self.mode != "live":
            raise LLMUnavailable(self.unavailable_reason())
        self._check_budget()
        t0 = time.monotonic()
        try:
            response = self._client.beta.messages.create(
                model=self.settings.claude_model,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                **kwargs,
            )
        except anthropic.AuthenticationError as exc:
            raise LLMUnavailable(f"Anthropic authentication failed: {exc.message}") from exc
        except anthropic.RateLimitError as exc:
            raise LLMUnavailable(f"Anthropic rate limit: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise LLMOutputError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMUnavailable(f"Cannot reach Anthropic API: {exc}") from exc
        log.info("llm call agent=%s model=%s stop=%s %.1fs", agent, getattr(response, "model", "?"),
                 response.stop_reason, time.monotonic() - t0)
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            raise LLMRefused(f"{agent}: request declined ({getattr(details, 'category', None)})")
        if response.stop_reason == "max_tokens":
            raise LLMOutputError(f"{agent}: output truncated at max_tokens")
        return response

    @staticmethod
    def _text(response: Any) -> str:
        return "".join(b.text for b in response.content if getattr(b, "type", "") == "text")

    def _system(self, system: str) -> list[dict[str, Any]]:
        return [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]

    def structured(
        self,
        agent: str,
        system: str,
        user: str,
        schema: type[T],
        stub: Callable[[], T] | None = None,
        max_tokens: int = 16000,
        effort: str | None = None,
    ) -> LLMResult:
        if self.mode == "stub":
            if stub is None:
                raise LLMUnavailable(f"{agent} has no stub output")
            return LLMResult(output=stub(), model="stub", stub=True)
        response = self._create(
            agent,
            max_tokens=max_tokens,
            system=self._system(system),
            messages=[{"role": "user", "content": user}],
            output_config={
                "effort": effort or self.settings.claude_effort,
                "format": {"type": "json_schema", "schema": strict_json_schema(schema)},
            },
        )
        text = self._text(response)
        try:
            parsed = schema.model_validate(json.loads(text))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise LLMOutputError(f"{agent}: invalid structured output: {exc}") from exc
        model = getattr(response, "model", self.settings.claude_model)
        in_tok, out_tok, cost = self._record(agent, model, response.usage)
        return LLMResult(output=parsed, model=model, input_tokens=in_tok, output_tokens=out_tok, cost_usd=cost, raw_text=text)

    def web_research(self, agent: str, system: str, user: str, max_searches: int = 5,
                     stub: Callable[[], tuple[str, list[dict[str, str]]]] | None = None) -> LLMResult:
        """Free-text research with the server-side web search tool.

        Returns output=(text, sources) where sources are the URLs/titles the search tool actually
        returned. Callers must only keep claims whose URL is in `sources`.
        """
        if self.mode == "stub":
            if stub is None:
                raise LLMUnavailable(f"{agent} has no stub output")
            return LLMResult(output=stub(), model="stub", stub=True)
        response = self._create(
            agent,
            max_tokens=16000,
            system=self._system(system),
            messages=[{"role": "user", "content": user}],
            tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": max_searches}],
            output_config={"effort": self.settings.claude_effort},
        )
        sources: list[dict[str, str]] = []
        for block in response.content:
            if getattr(block, "type", "") == "web_search_tool_result" and isinstance(block.content, list):
                for item in block.content:
                    url = getattr(item, "url", None)
                    if url:
                        sources.append({"url": url, "title": getattr(item, "title", "") or ""})
        text = self._text(response)
        model = getattr(response, "model", self.settings.claude_model)
        in_tok, out_tok, cost = self._record(agent, model, response.usage)
        return LLMResult(output=(text, sources), model=model, input_tokens=in_tok, output_tokens=out_tok, cost_usd=cost,
                         raw_text=text)
