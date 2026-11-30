import json

import pytest
from pydantic import BaseModel

from celsium_agent.agents.schemas import ContentPlan, GrowthPlan
from celsium_agent.db.models import LLMUsage
from celsium_agent.llm import LLMClient, LLMOutputError, LLMRefused, LLMUnavailable, strict_json_schema
from tests.conftest import FakeAnthropic


class Out(BaseModel):
    answer: str
    n: int


def live(settings, **kw):
    return settings.model_copy(update={"llm_mode": "live", **kw})


def test_strict_schema_closes_every_object():
    for model in (ContentPlan, GrowthPlan):
        schema = strict_json_schema(model)

        def walk(node):
            if isinstance(node, dict):
                if node.get("type") == "object":
                    assert node["additionalProperties"] is False
                    assert set(node["required"]) == set(node["properties"])
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)
        walk(schema)


def test_structured_call_shape_and_cost_recording(session, settings):
    fake = FakeAnthropic(json.dumps({"answer": "ok", "n": 3}))
    client = LLMClient(live(settings), session, client=fake)
    res = client.structured("copywriter", "SYSTEM", "USER", Out)
    assert res.output == Out(answer="ok", n=3)
    call = fake.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in call["betas"]
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "thinking" not in call and "temperature" not in call
    usage = session.query(LLMUsage).one()
    assert usage.cost_usd == pytest.approx(1000 / 1e6 * 4 + 500 / 1e6 * 20)


def test_refusal_and_truncation_raise(session, settings):
    with pytest.raises(LLMRefused):
        LLMClient(live(settings), session, client=FakeAnthropic(stop_reason="refusal")).structured("a", "s", "u", Out)
    with pytest.raises(LLMOutputError):
        LLMClient(live(settings), session, client=FakeAnthropic(stop_reason="max_tokens")).structured("a", "s", "u", Out)
    with pytest.raises(LLMOutputError):
        LLMClient(live(settings), session, client=FakeAnthropic("not json")).structured("a", "s", "u", Out)


def test_missing_key_and_disabled_mode_are_unavailable(session, settings):
    c = LLMClient(live(settings, anthropic_api_key=None), session)
    assert not c.available and "ANTHROPIC_API_KEY" in c.unavailable_reason()
    with pytest.raises(LLMUnavailable):
        c.structured("a", "s", "u", Out)
    d = LLMClient(settings.model_copy(update={"llm_mode": "disabled"}), session)
    assert not d.available


def test_monthly_budget_cap(session, settings):
    session.add(LLMUsage(agent="x", model="claude-opus-5-5", input_tokens=1, output_tokens=1, cost_usd=200.0))
    session.flush()
    client = LLMClient(live(settings, llm_monthly_budget_usd=150), session, client=FakeAnthropic('{"answer":"a","n":1}'))
    with pytest.raises(LLMUnavailable, match="budget"):
        client.structured("a", "s", "u", Out)


def test_web_research_returns_only_search_urls(session, settings):
    from types import SimpleNamespace as NS
    blocks = [NS(type="web_search_tool_result", content=[NS(url="https://press.example/a", title="A")]),
              NS(type="text", text="Research text")]
    res = LLMClient(live(settings), session, client=FakeAnthropic(content=blocks)).web_research("ci", "s", "u")
    text, sources = res.output
    assert text == "Research text" and sources == [{"url": "https://press.example/a", "title": "A"}]
