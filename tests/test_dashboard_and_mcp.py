import json
import re

import pytest
from fastapi.testclient import TestClient

from celsium_agent.db.models import Approval, ContentItem
from celsium_agent.governance import approvals as appr
from celsium_agent.settings import get_settings

AUTH = ("tester", "test-pass")


@pytest.fixture()
def client(session):
    get_settings.cache_clear()
    from celsium_agent.dashboard.app import app
    return TestClient(app)


def test_requires_auth(client):
    assert client.get("/").status_code == 401
    assert client.get("/", auth=("tester", "wrong")).status_code == 401
    assert client.get("/healthz").json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/", "/approvals", "/content", "/performance", "/competitors", "/experiments",
                                  "/instructions", "/reports"])
def test_pages_render(client, path):
    r = client.get(path, auth=AUTH)
    assert r.status_code == 200 and "CELSIUM" in r.text


def test_approve_from_dashboard_with_csrf(client, session):
    item = ContentItem(platform="linkedin", format="single_image", pillar="p", topic="Trade access", caption="Original copy.")
    session.add(item)
    session.flush()
    a = appr.request_approval(session, "publish_post", "content_item", item.id, "t", appr.content_payload(item), "pm")
    session.commit()
    page = client.get("/approvals", auth=AUTH)
    token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    bad = client.post(f"/approvals/{a.id}", data={"action": "approve", "csrf": "forged"}, auth=AUTH)
    assert bad.status_code == 403
    ok = client.post(f"/approvals/{a.id}", auth=AUTH, follow_redirects=False,
                     data={"action": "approve", "csrf": token, "edited_caption": "Edited copy.", "reasons": ["language_quality"]})
    assert ok.status_code == 303
    session.expire_all()
    a = session.get(Approval, a.id)
    assert a.status == "approved" and a.decided_by == "tester"
    assert session.get(ContentItem, item.id).caption == "Edited copy."


def test_report_markdown_is_escaped():
    from celsium_agent.dashboard.app import md_to_html
    html = str(md_to_html("# T\n- <script>alert(1)</script> [ok](https://x.test)\n| a | b |\n|---|---|\n| 1 | 2 |"))
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert '<a href="https://x.test"' in html and "<td>1</td>" in html


def test_mcp_tools(session):
    from celsium_agent import mcp_server
    out = json.loads(mcp_server.brand_check("Huge sale, buy now!", "instagram"))
    assert out["passed"] is False
    assert "No daily report yet." == mcp_server.latest_report("daily")
    assert json.loads(mcp_server.pending_approvals()) == []


def test_subagent_export(tmp_path):
    from celsium_agent.subagents import export
    files = export(tmp_path)
    assert len(files) == 10
    text = (tmp_path / "copywriter.md").read_text()
    assert text.startswith("---\nname: copywriter\n") and "Never publish" in text
