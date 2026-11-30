from celsium_agent.agents.base import Agent, AgentContext, AgentOutcome
from celsium_agent.agents.roles import (
    BrandQualityController,
    CompetitorIntelligence,
    ContentStrategist,
    Copywriter,
    CreativeDirector,
    GrowthOptimizer,
    PerformanceAnalyst,
    SeoHashtagSpecialist,
    SocialMediaAnalyst,
)

LLM_AGENTS = {
    cls.name: cls for cls in (SocialMediaAnalyst, CompetitorIntelligence, ContentStrategist, CreativeDirector, Copywriter,
                              SeoHashtagSpecialist, BrandQualityController, PerformanceAnalyst, GrowthOptimizer)
}

__all__ = ["Agent", "AgentContext", "AgentOutcome", "LLM_AGENTS", *[c.__name__ for c in LLM_AGENTS.values()]]
