"""Claude API connectivity check (the agents themselves use celsium_agent.llm)."""
from __future__ import annotations

from celsium_agent.integrations.base import CheckResult, Integration


class AnthropicAPI(Integration):
    name = "anthropic"
    required = ("anthropic_api_key",)

    @property
    def probe_url(self) -> str:  # type: ignore[override]
        return f"{self.settings.celsium_anthropic_base_url.rstrip('/')}/v1/models"

    def _check_authenticated(self) -> CheckResult:
        r = self.request("GET", f"{self.settings.celsium_anthropic_base_url.rstrip('/')}/v1/models/{self.settings.claude_model}",
                         headers={"x-api-key": self._value("anthropic_api_key"), "anthropic-version": "2023-06-01"})
        return CheckResult(self.name, "ok", f"Model {r.get('id', self.settings.claude_model)} available")
