"""Shared workflow helpers: integration wiring, metric collection, notifications."""
from __future__ import annotations

import logging
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from celsium_agent import integrations as reg
from celsium_agent.db.models import IntegrationStatus
from celsium_agent.ingest import store_collect, store_traffic
from celsium_agent.integrations.base import IntegrationError, NotSupported
from celsium_agent.settings import Settings

log = logging.getLogger(__name__)


def build_integrations(settings: Settings, http: httpx.Client | None = None) -> dict[str, Any]:
    return {name: reg.build(name, settings, http) for name in reg.ALL}


def check_and_store(session: Session, integrations: dict[str, Any]) -> list[IntegrationStatus]:
    rows = []
    for integ in integrations.values():
        r = integ.check()
        row = IntegrationStatus(integration=r.integration, status=r.status, detail=r.detail, missing=r.missing)
        session.add(row)
        rows.append(row)
    session.flush()
    return rows


def latest_status(session: Session) -> dict[str, IntegrationStatus]:
    out: dict[str, IntegrationStatus] = {}
    for row in session.scalars(select(IntegrationStatus).order_by(IntegrationStatus.checked_at)):
        out[row.integration] = row
    return out


def collect_all(session: Session, integrations: dict[str, Any], days: int = 7) -> dict[str, Any]:
    summary: dict[str, Any] = {"collected": {}, "not_configured": [], "warnings": [], "errors": []}
    for name, platforms in reg.COLLECTORS.items():
        integ = integrations[name]
        if not integ.configured:
            summary["not_configured"].append(f"{'/'.join(platforms)} (missing {', '.join(integ.missing())})")
            continue
        try:
            result = integ.collect(days=days)
            summary["collected"][name] = store_collect(session, result, source=f"{name}_api")
            summary["warnings"] += [f"{name}: {w}" for w in result.warnings[:20]]
        except (IntegrationError, NotSupported, httpx.HTTPError) as exc:
            summary["errors"].append(f"{name}: {exc}")
    ga4 = integrations["ga4"]
    if ga4.configured:
        try:
            summary["collected"]["ga4"] = {"traffic_rows": store_traffic(session, ga4.traffic(days), source="ga4_api")}
        except (IntegrationError, httpx.HTTPError) as exc:
            summary["errors"].append(f"ga4: {exc}")
    else:
        summary["not_configured"].append(f"website traffic/GA4 (missing {', '.join(ga4.missing())})")
    return summary


def notify(integrations: dict[str, Any], text: str) -> str:
    slack = integrations["slack"]
    if not slack.configured:
        return "slack not configured — summary stored in dashboard only"
    try:
        slack.post(text)
        return "posted to Slack"
    except (IntegrationError, httpx.HTTPError) as exc:
        log.error("Slack post failed: %s", exc)
        return f"Slack post failed: {exc}"


def jsonable(data: Any) -> Any:
    """Round-trip through JSON so datetimes/Decimals are stored as strings in JSON columns."""
    import json
    return json.loads(json.dumps(data, default=str))


def slack_markdown(md: str) -> str:
    """Convert our report markdown to Slack mrkdwn (headings -> bold, **x** -> *x*, links -> <url|text>)."""
    import re
    out = []
    for line in md.splitlines():
        m = re.match(r"^#{1,3}\s+(.*)", line)
        line = f"*{m.group(1)}*" if m else line
        line = re.sub(r"\*\*(.+?)\*\*", r"*\1*", line)
        line = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"<\2|\1>", line)
        out.append(line)
    return "\n".join(out)
