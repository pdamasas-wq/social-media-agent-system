"""MCP server exposing the agent's data and safe actions to Claude Code / Claude Desktop.

Read tools are unrestricted; the only write actions are drafting-side (record feedback, propose an
experiment). Approving, publishing and rollback are deliberately NOT exposed — those stay with humans
in the dashboard/CLI.

Run: `celsium mcp` (stdio). Registered for Claude Code in .mcp.json.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from mcp.server.fastmcp import FastMCP
from sqlalchemy import select

from celsium_agent.db.models import Approval, CompetitorEvent, ContentItem, Feedback, Report
from celsium_agent.db.session import session_scope
from celsium_agent.governance.brand_rules import check_copy
from celsium_agent.learning import experiments, performance
from celsium_agent.workflows.common import latest_status

mcp = FastMCP("celsium-growth-agent")


def _j(data: Any) -> str:
    return json.dumps(data, indent=1, default=str, ensure_ascii=False)


@mcp.tool()
def integration_status() -> str:
    """Latest validation result for every integration (status, missing credentials)."""
    with session_scope() as s:
        return _j({k: {"status": v.status, "detail": v.detail, "missing": v.missing, "checked_at": v.checked_at}
                   for k, v in latest_status(s).items()})


@mcp.tool()
def performance_summary(days: int = 30) -> str:
    """Engagement summary, best/worst posts and dimension analysis from stored real metrics."""
    with session_scope() as s:
        posts = performance.load_posts(s, since=datetime.now(timezone.utc) - timedelta(days=days))
        return _j({"engagement": performance.engagement_summary(posts), "best_and_worst": performance.best_and_worst(posts),
                   "dimensions": performance.dimension_analysis(posts), "n_posts": len(posts)})


@mcp.tool()
def drafts(status: str = "in_review", limit: int = 20) -> str:
    """Content drafts by status (draft, in_review, approved, rejected, published, failed)."""
    with session_scope() as s:
        rows = s.scalars(select(ContentItem).where(ContentItem.status == status).order_by(ContentItem.created_at.desc()).limit(limit))
        return _j([{"id": r.id, "platform": r.platform, "topic": r.topic, "caption": r.caption, "hashtags": r.hashtags,
                    "brand_score": r.brand_score, "recommended_time": r.recommended_time} for r in rows])


@mcp.tool()
def pending_approvals() -> str:
    """Items waiting for a human decision. (Deciding is only possible in the dashboard or CLI.)"""
    with session_scope() as s:
        rows = s.scalars(select(Approval).where(Approval.status == "pending").order_by(Approval.requested_at))
        return _j([{"id": a.id, "kind": a.kind, "title": a.title, "requested_by": a.requested_by} for a in rows])


@mcp.tool()
def competitor_events(days: int = 14) -> str:
    """Detected competitor changes from public websites and official APIs."""
    with session_scope() as s:
        rows = s.scalars(select(CompetitorEvent).where(CompetitorEvent.detected_at >= datetime.now(timezone.utc) - timedelta(days=days)))
        return _j([{"competitor": e.competitor, "summary": e.summary, "url": e.url, "detected_at": e.detected_at} for e in rows])


@mcp.tool()
def latest_report(kind: str = "daily") -> str:
    """Latest daily or weekly report (markdown)."""
    with session_scope() as s:
        r = s.scalar(select(Report).where(Report.kind == kind).order_by(Report.created_at.desc()))
        return r.content_md if r else f"No {kind} report yet."


@mcp.tool()
def brand_check(caption: str, platform: str, title: str = "") -> str:
    """Run CELSIUM's deterministic brand rules on a piece of copy."""
    chk = check_copy(caption, platform, title=title)
    return _j({"passed": chk.passed, "score": chk.score, "issues": chk.as_dicts()})


@mcp.tool()
def record_feedback(content_item_id: int, note: str, reason_codes: list[str], reviewer: str) -> str:
    """Record reviewer feedback on a draft without deciding its approval (feeds the learning loop)."""
    with session_scope() as s:
        if s.get(ContentItem, content_item_id) is None:
            return "No such content item"
        s.add(Feedback(content_item_id=content_item_id, kind="rejected" if reason_codes else "approved",
                       reason_codes=reason_codes, note=note, created_by=reviewer))
        return "recorded"


@mcp.tool()
def propose_experiment(name: str, hypothesis: str, platform: str, variable: str, variant_a: str, variant_b: str) -> str:
    """Propose an A/B test. It is created as 'proposed' and needs human approval before it runs."""
    with session_scope() as s:
        exp = experiments.propose(s, name, hypothesis, platform, variable, {"A": variant_a, "B": variant_b},
                                  proposed_by="mcp_user")
        return f"Experiment #{exp.id} proposed; approval requested."


if __name__ == "__main__":
    mcp.run()
