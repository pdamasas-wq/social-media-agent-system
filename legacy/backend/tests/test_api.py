import os

os.environ["MOCK_LLM"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from utils.scraper import extract_text  # noqa: E402

client = TestClient(main.app)

BODY = {"brand_voice": "Friendly", "target_audience": "Founders", "key_message": "Ship faster"}


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_generate_from_content():
    r = client.post("/generate-strategy", json={**BODY, "content": "Some blog text " * 20})
    assert r.status_code == 200, r.text
    data = r.json()
    assert set(data["content"]) == {"linkedin", "twitter", "instagram"}
    assert set(data["analytics"]) == {"linkedin", "twitter", "instagram"}
    assert data["analysis"]


def test_requires_source():
    assert client.post("/generate-strategy", json=BODY).status_code == 422


def test_bad_url_returns_422():
    r = client.post("/generate-strategy", json={**BODY, "url": "http://127.0.0.1:9/nothing"})
    assert r.status_code == 422


def test_extract_text_prefers_article():
    html = "<html><head><title>T</title></head><body><nav>menu</nav><article><p>Hello world</p></article></body></html>"
    text = extract_text(html)
    assert "Hello world" in text and "menu" not in text
