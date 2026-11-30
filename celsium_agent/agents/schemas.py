"""Structured output schemas for every agent (kept free of constraints unsupported by structured outputs;
limits are enforced in code after parsing)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

Platform = Literal["instagram", "facebook", "linkedin", "pinterest", "tiktok", "youtube"]
Confidence = Literal["low", "medium", "high"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Social Media Analyst -------------------------------------------------------------------------
class Finding(_M):
    statement: str
    evidence: str
    platform: str
    confidence: Confidence


class SocialAnalysis(_M):
    findings: list[Finding]
    what_worked: list[str]
    what_did_not: list[str]
    data_gaps: list[str]


# --- Competitor Intelligence ----------------------------------------------------------------------
class Development(_M):
    competitor: str
    development: str
    source_url: str
    implication_for_celsium: str


class TrendItem(_M):
    title: str
    summary: str
    source_url: str
    relevance_for_celsium: str
    markets: list[str]


class EmergingBrand(_M):
    name: str
    why_relevant: str
    source_url: str


class CompetitorBrief(_M):
    developments: list[Development]
    positioning_notes: list[str]
    differentiation_opportunities: list[str]
    emerging_brand_candidates: list[EmergingBrand]
    data_gaps: list[str]


class TrendBrief(_M):
    trends: list[TrendItem]


# --- Content Strategist ---------------------------------------------------------------------------
class Idea(_M):
    platform: Platform
    format: str
    pillar: str
    topic: str
    audience: str
    market: str
    language: str
    angle: str
    reference: str  # product or client project from the brand context
    rationale: str
    experiment_id: int | None
    variant: Literal["A", "B"] | None


class ContentPlan(_M):
    ideas: list[Idea]
    notes: str


# --- Creative Director ----------------------------------------------------------------------------
class VisualBrief(_M):
    idea_index: int
    concept: str
    shot_list: list[str]
    composition: str
    light_and_palette: str
    asset_source: Literal["existing_project_photography", "existing_video", "new_shoot", "workshop_footage"]
    reference_project: str
    alt_text: str
    avoid: list[str]


class CreativeDirection(_M):
    briefs: list[VisualBrief]


# --- Copywriter -----------------------------------------------------------------------------------
class Draft(_M):
    idea_index: int
    title: str
    hook: str
    hook_type: str
    caption: str
    cta: str
    cta_type: str
    link_key: Literal["consultation", "products", "projects", "bespoke", "trade", "design_build", "blog", "none"]


class CopyBatch(_M):
    drafts: list[Draft]


# --- SEO & Hashtags -------------------------------------------------------------------------------
class TagSet(_M):
    idea_index: int
    hashtags: list[str]
    keywords: list[str]
    notes: str


class SeoBatch(_M):
    items: list[TagSet]


# --- Brand Quality Controller ---------------------------------------------------------------------
class Review(_M):
    idea_index: int
    score: int
    verdict: Literal["pass", "revise", "reject"]
    issues: list[str]
    suggested_caption: str | None


class QualityBatch(_M):
    reviews: list[Review]


# --- Performance Analyst --------------------------------------------------------------------------
class PerformanceNarrative(_M):
    headline: str
    kpi_commentary: list[str]
    anomalies: list[str]
    data_gaps: list[str]


# --- Growth Optimizer -----------------------------------------------------------------------------
class Opportunity(_M):
    title: str
    evidence: str
    expected_effect: str
    effort: Literal["low", "medium", "high"]


class ExperimentProposal(_M):
    name: str
    hypothesis: str
    platform: Platform
    variable: Literal["hook_type", "cta_type", "format", "posting_time", "caption_length", "visual_style", "hashtag_set", "language"]
    variant_a: str
    variant_b: str


class InstructionProposal(_M):
    agent: Literal["social_media_analyst", "competitor_intelligence", "content_strategist", "creative_director",
                   "copywriter", "seo_hashtag_specialist", "performance_analyst", "growth_optimizer",
                   "brand_quality_controller"]
    problem: str
    text_to_add: str


class StrategyChange(_M):
    change: str
    evidence: str


class GrowthPlan(_M):
    opportunities: list[Opportunity]
    experiments: list[ExperimentProposal]
    instruction_proposals: list[InstructionProposal]
    strategy_changes: list[StrategyChange]
