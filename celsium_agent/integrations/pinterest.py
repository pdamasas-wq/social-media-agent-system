"""Pinterest API v5 (business account). Scopes: user_accounts:read, pins:read, boards:read; pins:write to publish."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from celsium_agent.integrations.base import (
    AccountDay,
    CheckResult,
    CollectResult,
    Integration,
    IntegrationError,
    PostRecord,
    to_int,
)

METRICS = "IMPRESSION,SAVE,PIN_CLICK,OUTBOUND_CLICK"


class Pinterest(Integration):
    name = "pinterest"
    required = ("pinterest_access_token",)
    probe_url = "https://api.pinterest.com/v5/user_account"
    base = "https://api.pinterest.com/v5"

    def _get(self, path: str, **params: Any) -> Any:
        return self.request("GET", f"{self.base}/{path}", params=params,
                            headers={"Authorization": f"Bearer {self._value('pinterest_access_token')}"})

    def _check_authenticated(self) -> CheckResult:
        acct = self._get("user_account")
        return CheckResult(self.name, "ok", f"Account '{acct.get('username')}' ({acct.get('account_type')}) readable")

    def collect(self, days: int = 7) -> CollectResult:
        out = CollectResult()
        end = date.today()
        start = end - timedelta(days=days)
        try:
            acct = self._get("user_account")
            followers = to_int(acct.get("follower_count"))
        except IntegrationError as exc:
            out.warnings.append(f"pinterest account: {exc}")
            followers = None
        try:
            analytics = self._get("user_account/analytics", start_date=start.isoformat(), end_date=end.isoformat(),
                                  metric_types=METRICS)
            for d in analytics.get("all", {}).get("daily_metrics", []):
                if d.get("data_status") != "READY":
                    continue
                m = d.get("metrics", {})
                out.accounts.append(AccountDay("pinterest", date.fromisoformat(d["date"]),
                                               impressions=to_int(m.get("IMPRESSION")),
                                               website_clicks=to_int(m.get("OUTBOUND_CLICK"))))
        except IntegrationError as exc:
            out.warnings.append(f"pinterest analytics: {exc}")
        if followers is not None:
            out.accounts.append(AccountDay("pinterest", end, followers=followers))
        try:
            pins = self._get("pins", page_size=50)
        except IntegrationError as exc:
            out.warnings.append(f"pinterest pins: {exc}")
            return out
        for pin in pins.get("items", []):
            created = datetime.fromisoformat(pin["created_at"].replace("Z", "+00:00"))
            rec = PostRecord("pinterest", pin["id"], created, "standard_pin",
                             f"{pin.get('title') or ''}\n{pin.get('description') or ''}".strip(),
                             f"https://www.pinterest.com/pin/{pin['id']}/")
            try:
                a = self._get(f"pins/{pin['id']}/analytics", start_date=max(start, created.date()).isoformat(),
                              end_date=end.isoformat(), metric_types=METRICS)
                s = a.get("all", {}).get("summary_metrics", {})
                rec.impressions = to_int(s.get("IMPRESSION"))
                rec.saves = to_int(s.get("SAVE"))
                rec.clicks = (to_int(s.get("PIN_CLICK")) or 0) + (to_int(s.get("OUTBOUND_CLICK")) or 0)
            except IntegrationError as exc:
                out.warnings.append(f"pinterest pin {pin['id']} analytics: {exc}")
            out.posts.append(rec)
        return out

    def publish(self, title: str, description: str, link: str, image_url: str, alt_text: str = "",
                board_id: str | None = None) -> str:
        board = board_id or self.settings.pinterest_default_board_id
        if not board:
            raise IntegrationError("PINTEREST_DEFAULT_BOARD_ID is not set")
        body = {"board_id": board, "title": title[:100], "description": description[:500], "link": link,
                "alt_text": alt_text[:500], "media_source": {"source_type": "image_url", "url": image_url}}
        return self.request("POST", f"{self.base}/pins", json=body,
                            headers={"Authorization": f"Bearer {self._value('pinterest_access_token')}"})["id"]
