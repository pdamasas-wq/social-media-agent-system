"""FastAPI app: orchestrates the agents and (in production) serves the built frontend."""
import asyncio
import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from agents import AnalyticsAgent, ChiefEditorAgent, InstagramAgent, LinkedInAgent, TwitterAgent
from agents.base import LLMError
from campaign.agents import (
    CampaignStrategistAgent, CommunityManagerAgent, CompetitorAnalystAgent, GrowthMonitorAgent, PlatformCampaignAgent,
)
from campaign.metrics import compute_kpis, kpi_table
from campaign.platforms import PLATFORMS as CAMPAIGN_PLATFORMS
from campaign.utm import slugify, utm_links
from utils import config
from utils.scraper import ScrapeError, scrape_blog_content

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("strategist")

app = FastAPI(title="Multi-Agent Social Media Content Strategist")
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


class StrategyRequest(BaseModel):
    url: str | None = Field(None, description="Blog post URL to scrape")
    content: str | None = Field(None, description="Raw text to use instead of scraping a URL")
    brand_voice: str = Field(..., min_length=1)
    target_audience: str = Field(..., min_length=1)
    key_message: str = ""

    @model_validator(mode="after")
    def need_source(self):
        if not (self.url or (self.content and self.content.strip())):
            raise ValueError("Provide either a url or content.")
        return self


PLATFORMS = {
    "linkedin": ("LinkedIn", LinkedInAgent),
    "twitter": ("Twitter/X", TwitterAgent),
    "instagram": ("Instagram", InstagramAgent),
}


@app.get("/health")
def health():
    return {"status": "ok", "model": config.HF_MODEL, "mock": config.MOCK_LLM}


@app.post("/generate-strategy")
async def generate_strategy(req: StrategyRequest):
    # 1. Get the source text
    if req.content and req.content.strip():
        content = req.content.strip()[: config.MAX_CONTENT_CHARS]
    else:
        try:
            content = await asyncio.to_thread(scrape_blog_content, req.url)
        except ScrapeError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    try:
        # 2. Chief editor writes the brief everyone else follows
        analysis = await asyncio.to_thread(
            ChiefEditorAgent().analyze_content,
            content, req.brand_voice, req.target_audience, req.key_message,
        )

        # 3. Platform agents work in parallel
        posts = await asyncio.gather(*[
            asyncio.to_thread(agent_cls().generate_content, content, req.brand_voice, req.key_message, analysis)
            for _, agent_cls in PLATFORMS.values()
        ])
        content_out = dict(zip(PLATFORMS, posts))

        # 4. Analytics agent reviews each post in parallel
        analyst = AnalyticsAgent()
        reviews = await asyncio.gather(*[
            asyncio.to_thread(analyst.analyze_content, content_out[key], label, req.brand_voice)
            for key, (label, _) in PLATFORMS.items()
        ])
    except LLMError as exc:
        log.exception("LLM failure")
        raise HTTPException(status_code=502, detail=f"Model request failed: {exc}")

    return {
        "analysis": analysis,
        "content": content_out,
        "analytics": dict(zip(PLATFORMS, reviews)),
        "meta": {"model": config.HF_MODEL, "mock": config.MOCK_LLM, "source_chars": len(content)},
    }


# ---------------------------------------------------------------- organic growth campaigns

class CampaignRequest(BaseModel):
    business: str = Field(..., min_length=1, description="Brand or company name and what it is")
    offer: str = Field(..., min_length=1, description="Product/service to grow traffic for")
    target_audience: str = Field(..., min_length=1)
    brand_voice: str = Field(..., min_length=1)
    goal: str = Field("Grow organic reach and website traffic")
    website: str = ""
    platforms: list[str] = Field(default_factory=lambda: list(CAMPAIGN_PLATFORMS))
    weeks: int = Field(4, ge=1, le=12)
    posts_per_week: int = Field(3, ge=1, le=14)
    language: str = "English"
    competitor_insights: str = Field("", max_length=8000, description="Output of /competitors to adapt")

    @model_validator(mode="after")
    def known_platforms(self):
        unknown = [p for p in self.platforms if p not in CAMPAIGN_PLATFORMS]
        if unknown:
            raise ValueError(f"Unknown platforms: {', '.join(unknown)}. Choose from: {', '.join(CAMPAIGN_PLATFORMS)}")
        if not self.platforms:
            raise ValueError("Pick at least one platform.")
        self.platforms = list(dict.fromkeys(self.platforms))
        return self


class Competitor(BaseModel):
    name: str = Field(..., min_length=1)
    website: str = ""
    handles: str = Field("", description="Their profiles, e.g. @brand on Instagram, TikTok")
    notes: str = Field("", max_length=4000, description="What we see them do; paste their best posts")


class CompetitorRequest(BaseModel):
    business: str = Field(..., min_length=1)
    offer: str = Field(..., min_length=1)
    target_audience: str = Field(..., min_length=1)
    platforms: list[str] = Field(default_factory=lambda: list(CAMPAIGN_PLATFORMS))
    language: str = "English"
    competitors: list[Competitor] = Field(..., min_length=1, max_length=5)

    @model_validator(mode="after")
    def known_platforms(self):
        self.platforms = [p for p in dict.fromkeys(self.platforms) if p in CAMPAIGN_PLATFORMS] or list(CAMPAIGN_PLATFORMS)
        return self


class PlatformMetrics(BaseModel):
    platform: str
    followers: int = Field(0, ge=0)
    new_followers: int = Field(0, ge=0)
    posts: int = Field(0, ge=0)
    reach: int = Field(0, ge=0)
    engagements: int = Field(0, ge=0, description="Likes + comments + shares + saves")
    link_clicks: int = Field(0, ge=0)


class ReviewRequest(BaseModel):
    goal: str = "Grow organic reach and website traffic"
    language: str = "English"
    notes: str = ""
    metrics: list[PlatformMetrics] = Field(..., min_length=1)


@app.get("/platforms")
def platforms():
    return {k: {"name": v["name"], "formats": v["formats"]} for k, v in CAMPAIGN_PLATFORMS.items()}


@app.post("/campaign")
async def create_campaign(req: CampaignRequest):
    """Strategist -> one calendar agent per network + community manager (in parallel)."""
    try:
        strategy = await asyncio.to_thread(CampaignStrategistAgent().plan, req)
        campaign_name = req.business + " organic"
        links = utm_links(req.website, req.platforms, campaign_name)
        calendars, playbook = await asyncio.gather(
            asyncio.gather(*[
                asyncio.to_thread(PlatformCampaignAgent(p).calendar, req, strategy, links.get(p, ""))
                for p in req.platforms
            ]),
            asyncio.to_thread(CommunityManagerAgent().playbook, req, strategy),
        )
    except LLMError as exc:
        log.exception("LLM failure")
        raise HTTPException(status_code=502, detail=f"Model request failed: {exc}")

    return {
        "strategy": strategy,
        "calendars": dict(zip(req.platforms, calendars)),
        "community": playbook,
        "tracking_links": links,
        "meta": {
            "model": config.HF_MODEL, "mock": config.MOCK_LLM, "utm_campaign": slugify(campaign_name),
            "platforms": req.platforms, "weeks": req.weeks,
        },
    }


async def _competitor_site(url: str) -> str:
    """Best effort: a competitor's website text shows their positioning. Failures are just noted."""
    if not url:
        return ""
    try:
        text = await asyncio.to_thread(scrape_blog_content, url if "://" in url else f"https://{url}")
        return text[:1500]
    except ScrapeError as exc:
        return f"(could not read website: {exc})"


@app.post("/competitors")
async def analyze_competitors(req: CompetitorRequest):
    """Competitor Analyst: their best practices -> what we adapt. Feed `analysis` into /campaign."""
    sites = await asyncio.gather(*[_competitor_site(c.website) for c in req.competitors])
    blocks = []
    for c, site in zip(req.competitors, sites):
        block = f"### {c.name}\nWebsite: {c.website or 'n/a'}\nProfiles: {c.handles or 'n/a'}\n"
        block += f"Our observations / their best posts:\n{c.notes.strip() or 'none given'}"
        if site:
            block += f"\nWebsite text (excerpt):\n{site}"
        blocks.append(block)
    try:
        analysis = await asyncio.to_thread(CompetitorAnalystAgent().analyze, req, "\n\n".join(blocks))
    except LLMError as exc:
        log.exception("LLM failure")
        raise HTTPException(status_code=502, detail=f"Model request failed: {exc}")
    return {
        "analysis": analysis,
        "competitors": [c.name for c in req.competitors],
        "meta": {"model": config.HF_MODEL, "mock": config.MOCK_LLM, "websites_read": sum(bool(s) and not s.startswith("(could not") for s in sites)},
    }


@app.post("/campaign/review")
async def review_campaign(req: ReviewRequest):
    """Compute KPIs from the numbers, then the monitor agent explains them and plans next week."""
    rows = [m.model_dump() for m in req.metrics]
    kpis, totals = compute_kpis(rows)
    try:
        review = await asyncio.to_thread(GrowthMonitorAgent().review, req.goal, req.language, kpi_table(kpis), req.notes)
    except LLMError as exc:
        log.exception("LLM failure")
        raise HTTPException(status_code=502, detail=f"Model request failed: {exc}")
    return {"kpis": kpis, "totals": totals, "review": review, "meta": {"model": config.HF_MODEL, "mock": config.MOCK_LLM}}


# Serve the exported Next.js site if it exists (used in the Docker / HF Spaces build).
STATIC_DIR = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parent.parent / "frontend" / "out"))
if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="frontend")
