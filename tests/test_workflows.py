"""End-to-end workflow tests (LLM in stub mode, all HTTP mocked)."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from celsium_agent.agents import publishing_manager as pm
from celsium_agent.db.models import (
    AgentRun,
    Approval,
    CompetitorEvent,
    ContentItem,
    Publication,
    WorkflowRun,
)
from celsium_agent.governance import approvals as appr
from celsium_agent.integrations.base import NotSupported
from celsium_agent.llm import LLMClient
from celsium_agent.workflows import competitors
from celsium_agent.workflows.common import build_integrations, slack_markdown
from celsium_agent.workflows.daily import run_daily
from celsium_agent.workflows.weekly import run_weekly
from tests.conftest import SITE_HTML, add_post, mock_http, offline_handler


@pytest.fixture()
def integ(settings):
    return build_integrations(settings, mock_http(offline_handler))


def test_daily_without_llm_reports_honestly(session, settings, integ):
    s = settings.model_copy(update={"llm_mode": "live", "anthropic_api_key": None})
    report = run_daily(session, s, LLMClient(s, session), integ, send_slack=False)
    assert "Agents not run" in report.content_md and "ANTHROPIC_API_KEY" in report.content_md
    assert "Not configured" in report.content_md  # missing platform credentials listed
    assert session.scalar(select(ContentItem)) is None
    run = session.get(WorkflowRun, report.workflow_run_id)
    assert run.status == "partial"
    assert {s["name"] for s in run.steps} >= {"1_collect_metrics", "4_competitor_monitoring", "9_executive_summary"}


def test_daily_stub_creates_drafts_awaiting_approval_and_never_publishes(session, settings, integ):
    report = run_daily(session, settings, LLMClient(settings, session), integ, send_slack=False)
    items = list(session.scalars(select(ContentItem)))
    assert len(items) == 4
    assert {i.status for i in items} == {"in_review"}
    assert all(i.link_url and "utm_source=" in i.link_url for i in items)
    assert all(i.recommended_time and "baseline default" in i.timing_basis for i in items)
    assert all(i.predicted_engagement_rate is None and "insufficient" in i.prediction_basis for i in items)
    pending = list(session.scalars(select(Approval).where(Approval.kind == "publish_post")))
    assert len(pending) == 4 and {a.status for a in pending} == {"pending"}
    assert session.scalar(select(Publication)) is None
    assert session.scalars(select(AgentRun)).first() is not None
    assert "5–7. Content recommendations" in report.content_md


def test_competitor_change_detection(session, settings):
    pages = {"title": "KLAFS home", "h1": "Saunas"}

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="")
        return httpx.Response(200, text=SITE_HTML.format(**pages))
    integ = build_integrations(settings, mock_http(handler))
    first = competitors.monitor(session, integ)
    assert first["snapshots"] >= 5 and first["events"] == 0
    assert any("Auroom" in s for s in first["skipped"])
    pages["h1"] = "New S11 sauna launch"
    second = competitors.monitor(session, integ)
    assert second["events"] >= 1
    ev = session.scalars(select(CompetitorEvent)).first()
    assert "New S11 sauna launch" in ev.summary
    material = competitors.recent_material(session)
    assert ev.url in material["allowed_urls"]


def test_weekly_report_with_fixture_data(session, settings, integ):
    for i in range(6):
        add_post(session, "instagram", i + 2, 1000, 20 + 10 * i)
    session.commit()
    report = run_weekly(session, settings, LLMClient(settings, session), integ, send_slack=False)
    md = report.content_md
    for heading in ("Followers, reach and impressions", "Engagement rate", "Website traffic and leads",
                    "Best-performing publications", "Worst-performing publications", "Competitor developments",
                    "Experiments", "Next week's content plan", "Recommended strategy improvements"):
        assert heading in md
    assert "no account data collected" in md and "instagram" in md
    assert report.kind == "weekly"


def _approved_item(session, platform="instagram", media=("https://cdn.test/a.jpg",)):
    item = ContentItem(platform=platform, format="single_image", pillar="client_projects", topic="t",
                       caption="A Jonas Mini in Styria.", hashtags=["celsiumwellness"], media_urls=list(media))
    session.add(item)
    session.flush()
    a = appr.request_approval(session, "publish_post", "content_item", item.id, "t", appr.content_payload(item), "pm")
    appr.decide(session, a.id, True, "reviewer")
    return item


def test_publish_flow(session, settings):
    calls = []

    def handler(req):
        calls.append(req.url.path)
        if req.url.path.endswith("/IG/media"):
            return httpx.Response(200, json={"id": "CONTAINER"})
        if req.url.path.endswith("/IG/media_publish"):
            return httpx.Response(200, json={"id": "MEDIA123"})
        return httpx.Response(404)
    s = settings.model_copy(update={"meta_access_token": "tok", "meta_page_id": "PAGE", "meta_ig_user_id": "IG"})
    integ = build_integrations(s, mock_http(handler))
    unapproved = ContentItem(platform="instagram", format="single_image", pillar="p", topic="t", caption="x")
    session.add(unapproved)
    session.flush()
    with pytest.raises(PermissionError):
        pm.publish(session, unapproved, integ)
    item = _approved_item(session)
    pub = pm.publish(session, item, integ)
    assert pub.external_id == "MEDIA123" and item.status == "published" and pub.pillar == "client_projects"
    assert calls[-2:] == ["/v23.0/IG/media", "/v23.0/IG/media_publish"]


def test_manual_handoff_for_video_platforms(session, settings, integ):
    item = _approved_item(session, platform="tiktok")
    result = pm.publish(session, item, integ)
    assert result["status"] == "manual_handoff" and item.status == "approved"


def test_pinterest_requires_image(session, settings, integ):
    item = _approved_item(session, platform="pinterest", media=())
    with pytest.raises(NotSupported):
        pm.publish(session, item, integ)
    assert item.status == "failed"


def test_utm_and_timing(session):
    url = pm.add_utm("https://celsiumwellness.com/contact-us/?a=1", "linkedin", "trade_professionals",
                     datetime(2026, 12, 1).date())
    assert "a=1" in url and "utm_source=linkedin" in url and "utm_campaign=celsium_trade_professionals_20261201" in url
    when, basis = pm.recommend_time(session, "linkedin", "UK", after=datetime(2026, 11, 30, 12, tzinfo=timezone.utc))
    assert when > datetime(2026, 11, 30, 14, tzinfo=timezone.utc) and "baseline default" in basis
    assert when - datetime(2026, 11, 30, 12, tzinfo=timezone.utc) < timedelta(days=7)


def test_slack_markdown_conversion():
    out = slack_markdown("# Title\n## Section\n- **bold** [link](https://x.test)")
    assert out == "*Title*\n*Section*\n- *bold* <https://x.test|link>"
