"""Database schema (PostgreSQL in production; SQLite works for quick local tests).

Design notes
- Every metric row records its `source` (API name) and `collected_at`. Nothing is ever inserted
  without a real source; manual imports are tagged source="manual_import:<file>".
- Publication metrics are stored as time-series snapshots so growth after publishing can be analysed.
- Agent instructions are versioned rows; exactly one `active` version per agent at any time.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSONType, list[Any]: JSONType}


TS = DateTime(timezone=True)


class IntegrationStatus(Base):
    __tablename__ = "integration_status"
    id: Mapped[int] = mapped_column(primary_key=True)
    integration: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(30))  # ok | missing_credentials | auth_failed | unreachable | error | permission_missing
    detail: Mapped[str] = mapped_column(Text, default="")
    missing: Mapped[list[Any]] = mapped_column(default=list)
    checked_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)


class AccountMetric(Base):
    """Daily account-level metrics per platform."""

    __tablename__ = "account_metrics"
    __table_args__ = (UniqueConstraint("platform", "day", "source"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(20), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    followers: Mapped[int | None] = mapped_column(Integer)
    impressions: Mapped[int | None] = mapped_column(Integer)
    reach: Mapped[int | None] = mapped_column(Integer)
    profile_views: Mapped[int | None] = mapped_column(Integer)
    website_clicks: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(80))
    collected_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class ContentItem(Base):
    """A draft produced by the agents. Becomes a Publication once published."""

    __tablename__ = "content_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    workflow_run_id: Mapped[int | None] = mapped_column(ForeignKey("workflow_runs.id"))
    platform: Mapped[str] = mapped_column(String(20), index=True)
    format: Mapped[str] = mapped_column(String(30))
    pillar: Mapped[str] = mapped_column(String(60))
    topic: Mapped[str] = mapped_column(String(200))
    audience: Mapped[str] = mapped_column(String(60), default="")
    market: Mapped[str] = mapped_column(String(20), default="INTL")
    language: Mapped[str] = mapped_column(String(8), default="en")
    hook: Mapped[str] = mapped_column(Text, default="")
    hook_type: Mapped[str] = mapped_column(String(40), default="")
    cta: Mapped[str] = mapped_column(Text, default="")
    cta_type: Mapped[str] = mapped_column(String(40), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    caption: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[list[Any]] = mapped_column(default=list)
    link_url: Mapped[str] = mapped_column(Text, default="")
    visual_brief: Mapped[dict[str, Any]] = mapped_column(default=dict)
    media_urls: Mapped[list[Any]] = mapped_column(default=list)
    alt_text: Mapped[str] = mapped_column(Text, default="")
    recommended_time: Mapped[datetime | None] = mapped_column(TS)
    timing_basis: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    # draft | in_review | approved | rejected | published | failed
    brand_score: Mapped[float | None] = mapped_column(Float)
    brand_issues: Mapped[list[Any]] = mapped_column(default=list)
    predicted_engagement_rate: Mapped[float | None] = mapped_column(Float)
    prediction_basis: Mapped[str] = mapped_column(String(200), default="")
    experiment_id: Mapped[int | None] = mapped_column(ForeignKey("experiments.id"))
    variant: Mapped[str | None] = mapped_column(String(10))
    agent_versions: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow)

    publication: Mapped[Publication | None] = relationship(back_populates="content_item", uselist=False)


class Publication(Base):
    """A post that exists on a platform (published by us, or imported from the platform API)."""

    __tablename__ = "publications"
    __table_args__ = (UniqueConstraint("platform", "external_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(20), index=True)
    external_id: Mapped[str] = mapped_column(String(120))
    content_item_id: Mapped[int | None] = mapped_column(ForeignKey("content_items.id"))
    published_at: Mapped[datetime] = mapped_column(TS, index=True)
    format: Mapped[str] = mapped_column(String(30), default="unknown")
    caption: Mapped[str] = mapped_column(Text, default="")
    permalink: Mapped[str] = mapped_column(Text, default="")
    # Classification used by the learning loop (filled from the content item, or by the analyst).
    pillar: Mapped[str] = mapped_column(String(60), default="")
    topic: Mapped[str] = mapped_column(String(200), default="")
    hook_type: Mapped[str] = mapped_column(String(40), default="")
    cta_type: Mapped[str] = mapped_column(String(40), default="")
    hashtags: Mapped[list[Any]] = mapped_column(default=list)
    market: Mapped[str] = mapped_column(String(20), default="")
    source: Mapped[str] = mapped_column(String(80))
    imported_at: Mapped[datetime] = mapped_column(TS, default=utcnow)

    content_item: Mapped[ContentItem | None] = relationship(back_populates="publication")
    snapshots: Mapped[list[PublicationMetric]] = relationship(
        back_populates="publication", cascade="all, delete-orphan", order_by="PublicationMetric.collected_at"
    )


class PublicationMetric(Base):
    __tablename__ = "publication_metrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    publication_id: Mapped[int] = mapped_column(ForeignKey("publications.id", ondelete="CASCADE"), index=True)
    collected_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)
    impressions: Mapped[int | None] = mapped_column(Integer)
    reach: Mapped[int | None] = mapped_column(Integer)
    likes: Mapped[int | None] = mapped_column(Integer)
    comments: Mapped[int | None] = mapped_column(Integer)
    shares: Mapped[int | None] = mapped_column(Integer)
    saves: Mapped[int | None] = mapped_column(Integer)
    video_views: Mapped[int | None] = mapped_column(Integer)
    clicks: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(80))

    publication: Mapped[Publication] = relationship(back_populates="snapshots")

    @property
    def engagements(self) -> int:
        return sum(v or 0 for v in (self.likes, self.comments, self.shares, self.saves, self.clicks))

    @property
    def engagement_rate(self) -> float | None:
        """Engagements / reach (falls back to impressions). None when no denominator exists."""
        denom = self.reach or self.impressions
        if not denom:
            return None
        return self.engagements / denom


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    subject_type: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    payload_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending|approved|rejected|expired
    requested_by: Mapped[str] = mapped_column(String(60))
    requested_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(TS)
    decided_by: Mapped[str | None] = mapped_column(String(80))
    decided_at: Mapped[datetime | None] = mapped_column(TS)
    decision_note: Mapped[str] = mapped_column(Text, default="")
    reason_codes: Mapped[list[Any]] = mapped_column(default=list)


class Feedback(Base):
    """Human corrections: the raw material for learning from approvals and edits."""

    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(primary_key=True)
    content_item_id: Mapped[int | None] = mapped_column(ForeignKey("content_items.id"))
    agent: Mapped[str] = mapped_column(String(40), default="copywriter")
    kind: Mapped[str] = mapped_column(String(20))  # approved | rejected | edited
    reason_codes: Mapped[list[Any]] = mapped_column(default=list)
    note: Mapped[str] = mapped_column(Text, default="")
    original_text: Mapped[str] = mapped_column(Text, default="")
    edited_text: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)


class CompetitorSnapshot(Base):
    __tablename__ = "competitor_snapshots"
    __table_args__ = (Index("ix_comp_snap_lookup", "competitor", "source", "url", "captured_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    competitor: Mapped[str] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(40))  # website | ig_business_discovery | youtube_public
    url: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    captured_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class CompetitorEvent(Base):
    __tablename__ = "competitor_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    competitor: Mapped[str] = mapped_column(String(80), index=True)
    kind: Mapped[str] = mapped_column(String(40))  # website_change | new_post | follower_change | new_video
    summary: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    detected_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)


class Trend(Base):
    """Industry trend items. A trend without a source URL is never stored."""

    __tablename__ = "trends"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    relevance: Mapped[str] = mapped_column(Text, default="")
    markets: Mapped[list[Any]] = mapped_column(default=list)
    collected_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    hypothesis: Mapped[str] = mapped_column(Text)
    platform: Mapped[str] = mapped_column(String(20))
    variable: Mapped[str] = mapped_column(String(40))  # hook_type | cta_type | format | posting_time | caption_length ...
    variants: Mapped[dict[str, Any]] = mapped_column(default=dict)  # {"A": "...", "B": "..."}
    metric: Mapped[str] = mapped_column(String(40), default="engagement_rate")
    min_posts_per_variant: Mapped[int] = mapped_column(Integer, default=4)
    status: Mapped[str] = mapped_column(String(20), default="proposed", index=True)
    # proposed | approved | running | completed | cancelled
    result: Mapped[dict[str, Any]] = mapped_column(default=dict)
    proposed_by: Mapped[str] = mapped_column(String(40), default="growth_optimizer")
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    concluded_at: Mapped[datetime | None] = mapped_column(TS)


class AgentInstruction(Base):
    __tablename__ = "agent_instructions"
    __table_args__ = (UniqueConstraint("agent", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    agent: Mapped[str] = mapped_column(String(40), index=True)
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), index=True)
    # active | candidate | validated | rejected | retired
    parent_version: Mapped[int | None] = mapped_column(Integer)
    rationale: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(60), default="seed")
    validation: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    activated_at: Mapped[datetime | None] = mapped_column(TS)


class WorkflowRun(Base):
    __tablename__ = "workflow_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)  # daily | weekly | collect | competitors | integrations
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | succeeded | partial | failed
    started_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(TS)
    steps: Mapped[list[Any]] = mapped_column(default=list)
    error: Mapped[str] = mapped_column(Text, default="")


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    workflow_run_id: Mapped[int | None] = mapped_column(ForeignKey("workflow_runs.id"))
    agent: Mapped[str] = mapped_column(String(40), index=True)
    instruction_version: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str] = mapped_column(String(60), default="")
    status: Mapped[str] = mapped_column(String(20))  # ok | error | refused | skipped
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    output: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)  # daily | weekly
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    workflow_run_id: Mapped[int | None] = mapped_column(ForeignKey("workflow_runs.id"))
    content_md: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)


class WebsiteTraffic(Base):
    __tablename__ = "website_traffic"
    __table_args__ = (UniqueConstraint("day", "channel", "source"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    channel: Mapped[str] = mapped_column(String(120))  # e.g. "instagram / social"
    sessions: Mapped[int] = mapped_column(Integer, default=0)
    users: Mapped[int] = mapped_column(Integer, default=0)
    conversions: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(80))


class Lead(Base):
    """Lead attribution only — no personal data beyond company name is stored here."""

    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(primary_key=True)
    received_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)
    platform: Mapped[str] = mapped_column(String(20), default="")
    utm_campaign: Mapped[str] = mapped_column(String(120), default="")
    segment: Mapped[str] = mapped_column(String(40), default="")
    market: Mapped[str] = mapped_column(String(20), default="")
    company: Mapped[str] = mapped_column(String(200), default="")
    qualified: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(80))
    notes: Mapped[str] = mapped_column(Text, default="")


class LLMUsage(Base):
    __tablename__ = "llm_usage"
    id: Mapped[int] = mapped_column(primary_key=True)
    agent: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(60))
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)
