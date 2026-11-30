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


# Serve the exported Next.js site if it exists (used in the Docker / HF Spaces build).
STATIC_DIR = Path(os.getenv("STATIC_DIR", Path(__file__).resolve().parent.parent / "frontend" / "out"))
if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="frontend")
