"""Integration parsing tests against mocked API responses shaped like each platform's documented format."""
import json

import httpx

from celsium_agent.ingest import store_collect
from celsium_agent.integrations import build, check_all
from celsium_agent.integrations.base import IntegrationError
from celsium_agent.integrations.web import PublicWeb, parse_page
from tests.conftest import mock_http, offline_handler


def creds(settings, **kw):
    return settings.model_copy(update=kw)


def test_missing_credentials_are_reported_individually(settings):
    results = {r.integration: r for r in check_all(settings, mock_http(offline_handler))}
    assert results["meta"].status == "missing_credentials"
    assert results["meta"].missing == ["META_ACCESS_TOKEN", "META_PAGE_ID", "META_IG_USER_ID"]
    assert "reachable" in results["linkedin"].detail
    assert results["public_web"].status == "ok"


def test_auth_failure_maps_to_status(settings):
    s = creds(settings, pinterest_access_token="bad")
    r = build("pinterest", s, mock_http(lambda req: httpx.Response(401, json={"message": "bad token"}))).check()
    assert r.status == "auth_failed"
    r = build("pinterest", s, mock_http(lambda req: httpx.Response(403, json={"message": "scope"}))).check()
    assert r.status == "permission_missing"


def meta_handler(request: httpx.Request) -> httpx.Response:
    p = request.url.path
    q = dict(request.url.params)
    assert q.get("access_token") == "tok"
    if p.endswith("/PAGE") and "followers_count" in q.get("fields", ""):
        return httpx.Response(200, json={"followers_count": 5100})
    if p.endswith("/PAGE/posts"):
        return httpx.Response(200, json={"data": [{"id": "PAGE_1", "message": "Jonas Classic in Marbella", "created_time": "2026-11-25T10:00:00+0000",
                                                   "permalink_url": "https://fb/1", "status_type": "added_photos",
                                                   "reactions": {"summary": {"total_count": 40}}, "comments": {"summary": {"total_count": 3}}}]})
    if p.endswith("/PAGE_1/insights"):
        metric = q["metric"]
        return httpx.Response(200, json={"data": [{"values": [{"value": 900 if metric == "post_impressions_unique" else 12}]}]})
    if p.endswith("/IG") and "followers_count" in q.get("fields", ""):
        return httpx.Response(200, json={"followers_count": 12000, "media_count": 300})
    if p.endswith("/IG/insights"):
        if q["metric"] == "website_clicks":
            return httpx.Response(400, json={"error": {"message": "metric deprecated"}})
        return httpx.Response(200, json={"data": [{"total_value": {"value": 4000}}]})
    if p.endswith("/IG/media"):
        return httpx.Response(200, json={"data": [{"id": "M1", "caption": "Yakisugi", "media_type": "CAROUSEL_ALBUM",
                                                   "timestamp": "2026-11-26T18:00:00+0000", "permalink": "https://ig/M1",
                                                   "like_count": 120, "comments_count": 8}]})
    if p.endswith("/M1/insights"):
        return httpx.Response(200, json={"data": [{"values": [{"value": {"reach": 3000, "saved": 45, "shares": 10, "views": 5000}[q["metric"]]}]}]})
    return httpx.Response(404, json={})


def test_meta_collect_and_store(session, settings):
    s = creds(settings, meta_access_token="tok", meta_page_id="PAGE", meta_ig_user_id="IG")
    out = build("meta", s, mock_http(meta_handler)).collect(days=7)
    fb = next(p for p in out.posts if p.platform == "facebook")
    ig = next(p for p in out.posts if p.platform == "instagram")
    assert (fb.likes, fb.comments, fb.reach, fb.clicks, fb.format) == (40, 3, 900, 12, "single_image")
    assert (ig.reach, ig.saves, ig.shares, ig.video_views, ig.format) == (3000, 45, 10, 5000, "carousel")
    ig_acct = next(a for a in out.accounts if a.platform == "instagram")
    assert ig_acct.followers == 12000 and ig_acct.reach == 4000 and ig_acct.website_clicks is None
    assert any("website_clicks" in w for w in out.warnings)  # failure reported, value left empty
    stats = store_collect(session, out, "meta_api")
    assert stats == {"account_rows": 2, "new_publications": 2, "snapshots": 2}
    stats = store_collect(session, out, "meta_api")  # second run: new snapshots, no duplicate publications
    assert stats["new_publications"] == 0 and stats["snapshots"] == 2


def test_linkedin_collect(settings):
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers["LinkedIn-Version"] and req.headers["X-Restli-Protocol-Version"] == "2.0.0"
        path, query = req.url.path, str(req.url.query)
        if path.startswith("/rest/networkSizes"):
            return httpx.Response(200, json={"firstDegreeSize": 2300})
        if path == "/rest/organizationalEntityShareStatistics" and "shares=" not in query:
            return httpx.Response(200, json={"elements": [{"totalShareStatistics": {"impressionCount": 9000, "uniqueImpressionsCount": 6000}}]})
        if path == "/rest/organizationalEntityShareStatistics":
            return httpx.Response(200, json={"elements": [{"totalShareStatistics": {"impressionCount": 1500, "uniqueImpressionsCount": 1100,
                                                                                   "likeCount": 30, "commentCount": 4, "shareCount": 2, "clickCount": 25}}]})
        if path == "/rest/posts":
            return httpx.Response(200, json={"elements": [{"id": "urn:li:share:1", "commentary": "Thermal saunas for architects",
                                                           "publishedAt": 1764000000000, "content": {"article": {"source": "https://x"}}}]})
        return httpx.Response(404)
    out = build("linkedin", creds(settings, linkedin_access_token="t", linkedin_organization_id="42"), mock_http(handler)).collect()
    assert out.accounts[0].followers == 2300 and out.accounts[0].impressions == 9000
    post = out.posts[0]
    assert (post.reach, post.likes, post.clicks, post.format) == (1100, 30, 25, "article_link")


def test_pinterest_and_tiktok_collect(settings):
    def pin(req):
        p = req.url.path
        if p == "/v5/user_account":
            return httpx.Response(200, json={"follower_count": 800})
        if p == "/v5/user_account/analytics":
            return httpx.Response(200, json={"all": {"daily_metrics": [
                {"date": "2026-11-28", "data_status": "READY", "metrics": {"IMPRESSION": 3000, "OUTBOUND_CLICK": 40}},
                {"date": "2026-11-29", "data_status": "PROCESSING", "metrics": {}}]}})
        if p == "/v5/pins":
            return httpx.Response(200, json={"items": [{"id": "P1", "created_at": "2026-11-20T10:00:00", "title": "Yakisugi sauna", "description": "d"}]})
        if p == "/v5/pins/P1/analytics":
            return httpx.Response(200, json={"all": {"summary_metrics": {"IMPRESSION": 700, "SAVE": 30, "PIN_CLICK": 10, "OUTBOUND_CLICK": 5}}})
        return httpx.Response(404)
    out = build("pinterest", creds(settings, pinterest_access_token="t"), mock_http(pin)).collect()
    assert [a.impressions for a in out.accounts if a.impressions] == [3000]  # PROCESSING day skipped
    assert out.posts[0].clicks == 15 and out.posts[0].saves == 30

    def tt(req):
        if req.url.path == "/v2/user/info/":
            return httpx.Response(200, json={"data": {"user": {"follower_count": 950}}, "error": {"code": "ok"}})
        return httpx.Response(200, json={"data": {"videos": [{"id": "V1", "create_time": 1764000000, "view_count": 4000,
                                                              "like_count": 200, "comment_count": 9, "share_count": 12}]}})
    out = build("tiktok", creds(settings, tiktok_access_token="t"), mock_http(tt)).collect()
    assert out.accounts[0].followers == 950 and out.posts[0].impressions == 4000


def test_slack_post(settings):
    sent = []

    def handler(req):
        sent.append(json.loads(req.content))
        return httpx.Response(200, json={"ok": True})
    slack = build("slack", creds(settings, slack_bot_token="xoxb-test", slack_channel_id="C1"), mock_http(handler))
    assert slack.post("hello")
    assert sent[0]["channel"] == "C1" and sent[0]["text"] == "hello"
    assert not build("slack", settings, mock_http(handler)).post("x")  # not configured -> no send


def test_public_web_respects_robots(settings):
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private")
        return httpx.Response(200, text="<html><title>T</title><h1>Hello</h1></html>")
    web = PublicWeb(settings, mock_http(handler))
    assert web.snapshot("https://competitor.test/").title == "T"
    try:
        web.snapshot("https://competitor.test/private/page")
        raise AssertionError("robots.txt should block")
    except IntegrationError as exc:
        assert "robots.txt" in str(exc)


def test_parse_page_extracts_structure():
    html = """<html><head><title>KLAFS</title><meta name="description" content="Sauna maker"></head><body>
    <nav><a href="/x">Nav</a></nav><h1>New S1 sauna</h1><h2>Award 2026</h2>
    <a href="/products/s1">Discover the new S1</a><a href="https://other.test/news">External news</a></body></html>"""
    snap = parse_page("https://klafs.test/", 200, html)
    assert snap.headings == ["New S1 sauna", "Award 2026"]
    assert snap.notable_links == [{"text": "Discover the new S1", "href": "https://klafs.test/products/s1"}]
    assert snap.meta_description == "Sauna maker" and len(snap.text_hash) == 64


def test_near_duplicates_threshold():
    from celsium_agent.integrations.huggingface import near_duplicates
    vectors = {"draft same": [1.0, 0.0], "draft new": [0.0, 1.0], "old post": [0.95, 0.05]}
    found = near_duplicates(lambda texts: [vectors[t] for t in texts], ["draft same", "draft new"], [("old post", "ig 2026-11-01")])
    assert found[0][1] == "ig 2026-11-01" and found[0][0] > 0.99
    assert found[1] is None
    assert near_duplicates(lambda t: [], ["x"], []) == [None]


def test_embeddings_integration_reports_not_installed(settings, monkeypatch):
    from celsium_agent.integrations import huggingface as hf
    monkeypatch.setattr(hf, "available", lambda: False)
    assert hf.HuggingFace(settings).check().status == "not_installed"
