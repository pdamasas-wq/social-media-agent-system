"""Slack notifications (internal only — never customer-facing). Bot token + channel, or an incoming webhook."""
from __future__ import annotations

import logging
from typing import Any

from celsium_agent.integrations.base import CheckResult, Integration, IntegrationError

log = logging.getLogger(__name__)
MAX_TEXT = 39000


class Slack(Integration):
    name = "slack"
    probe_url = "https://slack.com/api/api.test"

    def missing(self) -> list[str]:
        if self._value("slack_webhook_url"):
            return []
        return [a.upper() for a in ("slack_bot_token", "slack_channel_id") if not self._value(a)]

    def _check_authenticated(self) -> CheckResult:
        if self._value("slack_bot_token"):
            r = self.request("POST", "https://slack.com/api/auth.test",
                             headers={"Authorization": f"Bearer {self._value('slack_bot_token')}"})
            if not r.get("ok"):
                raise IntegrationError(f"slack auth.test: {r.get('error')}", 401)
            return CheckResult(self.name, "ok", f"Bot authenticated in workspace '{r.get('team')}'")
        return CheckResult(self.name, "ok", "Webhook URL configured (not test-posted to avoid channel noise)")

    def post(self, text: str, blocks: list[dict[str, Any]] | None = None) -> bool:
        if not self.configured:
            log.info("Slack not configured; message not sent")
            return False
        text = text[:MAX_TEXT]
        if self._value("slack_bot_token") and self.settings.slack_channel_id:
            payload: dict[str, Any] = {"channel": self.settings.slack_channel_id, "text": text, "unfurl_links": False}
            if blocks:
                payload["blocks"] = blocks
            r = self.request("POST", "https://slack.com/api/chat.postMessage", json=payload,
                             headers={"Authorization": f"Bearer {self._value('slack_bot_token')}"})
            if not r.get("ok"):
                raise IntegrationError(f"slack chat.postMessage: {r.get('error')}")
            return True
        self.request("POST", self._value("slack_webhook_url"), json={"text": text, **({"blocks": blocks} if blocks else {})})
        return True
