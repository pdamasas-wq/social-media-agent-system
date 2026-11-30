"""Integration registry."""
from __future__ import annotations

import httpx

from celsium_agent.integrations.anthropic_api import AnthropicAPI
from celsium_agent.integrations.base import CheckResult, Integration
from celsium_agent.integrations.google import GA4, YouTube
from celsium_agent.integrations.huggingface import HuggingFace
from celsium_agent.integrations.linkedin import LinkedIn
from celsium_agent.integrations.meta import MetaGraph
from celsium_agent.integrations.pinterest import Pinterest
from celsium_agent.integrations.slack import Slack
from celsium_agent.integrations.tiktok import TikTok
from celsium_agent.integrations.web import PublicWeb
from celsium_agent.settings import Settings

ALL = {
    "anthropic": AnthropicAPI,
    "meta": MetaGraph,
    "linkedin": LinkedIn,
    "pinterest": Pinterest,
    "tiktok": TikTok,
    "youtube": YouTube,
    "ga4": GA4,
    "slack": Slack,
    "huggingface": HuggingFace,
    "public_web": PublicWeb,
}

# Which integration collects which social platform
COLLECTORS = {"meta": ("facebook", "instagram"), "linkedin": ("linkedin",), "pinterest": ("pinterest",),
              "tiktok": ("tiktok",), "youtube": ("youtube",)}


def build(name: str, settings: Settings, http: httpx.Client | None = None) -> Integration:
    return ALL[name](settings, http)


def check_all(settings: Settings, http: httpx.Client | None = None) -> list[CheckResult]:
    return [build(name, settings, http).check() for name in ALL]


__all__ = ["ALL", "COLLECTORS", "build", "check_all", "CheckResult", "Integration"]
