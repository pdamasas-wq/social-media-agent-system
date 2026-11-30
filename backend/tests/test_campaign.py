import os

os.environ["MOCK_LLM"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from campaign.metrics import compute_kpis  # noqa: E402
from campaign.utm import utm_link  # noqa: E402

client = TestClient(main.app)

BRIEF = {
    "business": "Acme Bakery",
    "offer": "Sourdough delivery in Vilnius",
    "target_audience": "Young families",
    "brand_voice": "Warm, local",
    "website": "acme.lt/order?ref=x",
    "platforms": ["instagram", "tiktok", "facebook"],
    "weeks": 2,
}


def test_platforms_list():
    data = client.get("/platforms").json()
    assert {"linkedin", "tiktok", "pinterest", "youtube"} <= set(data)


def test_campaign_generates_calendar_per_platform():
    r = client.post("/campaign", json=BRIEF)
    assert r.status_code == 200, r.text
    data = r.json()
    assert set(data["calendars"]) == set(BRIEF["platforms"])
    assert data["strategy"] and data["community"]
    assert data["tracking_links"]["tiktok"].startswith("https://acme.lt/order?ref=x&utm_source=tiktok")


def test_campaign_rejects_unknown_platform():
    r = client.post("/campaign", json={**BRIEF, "platforms": ["myspace"]})
    assert r.status_code == 422


def test_utm_link():
    link = utm_link("https://shop.com", "linkedin", "Spring Sale!")
    assert link == "https://shop.com/?utm_source=linkedin&utm_medium=organic_social&utm_campaign=spring-sale"


def test_kpis():
    kpis, totals = compute_kpis([
        {"platform": "tiktok", "followers": 1100, "new_followers": 100, "posts": 5, "reach": 10000, "engagements": 800, "link_clicks": 50},
        {"platform": "linkedin", "followers": 0, "new_followers": 0, "posts": 0, "reach": 0, "engagements": 0, "link_clicks": 0},
    ])
    assert kpis[0]["engagement_rate"] == 8.0
    assert kpis[0]["click_through_rate"] == 0.5
    assert kpis[0]["follower_growth"] == 10.0
    assert kpis[0]["reach_per_post"] == 2000
    assert kpis[1]["engagement_rate"] is None
    assert totals["link_clicks"] == 50


def test_review_endpoint():
    r = client.post("/campaign/review", json={"metrics": [{"platform": "instagram", "reach": 500, "engagements": 40}]})
    assert r.status_code == 200, r.text
    assert r.json()["kpis"][0]["engagement_rate"] == 8.0
    assert r.json()["review"]


def test_competitor_analysis():
    r = client.post("/competitors", json={
        "business": "Acme Bakery", "offer": "Sourdough", "target_audience": "Families",
        "platforms": ["instagram", "tiktok"],
        "competitors": [{"name": "Rival", "handles": "@rival", "notes": "Daily baking Reels get 50k views"}],
    })
    assert r.status_code == 200, r.text
    assert r.json()["analysis"] and r.json()["competitors"] == ["Rival"]


def test_competitor_analysis_requires_competitor():
    body = {"business": "A", "offer": "B", "target_audience": "C", "competitors": []}
    assert client.post("/competitors", json=body).status_code == 422


def test_competitor_insights_reach_strategist():
    from campaign.agents import CampaignStrategistAgent
    agent = CampaignStrategistAgent()
    seen = {}
    agent.run = lambda prompt: seen.setdefault("p", prompt)
    req = main.CampaignRequest(**BRIEF, competitor_insights="Adapt: behind-the-scenes Reels")
    agent.plan(req)
    assert "behind-the-scenes Reels" in seen["p"] and "never copy" in seen["p"]
