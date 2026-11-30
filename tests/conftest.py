"""Test fixtures. Uses PostgreSQL (TEST_DATABASE_URL, default local celsium_test) — falls back to SQLite.

All metric values in tests are synthetic TEST FIXTURES used to exercise code paths; they are never
written to a production database.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://celsium:celsium@localhost:5432/celsium_test")
try:
    create_engine(TEST_DB).connect().close()
except Exception:  # pragma: no cover - CI without Postgres
    TEST_DB = "sqlite:///./var/test.sqlite3"
    os.makedirs("var", exist_ok=True)

os.environ["DATABASE_URL"] = TEST_DB
os.environ["DASHBOARD_PASSWORD"] = "test-pass"
os.environ["DASHBOARD_USER"] = "tester"
os.environ["LLM_MODE"] = "stub"
os.environ["ANTHROPIC_API_KEY"] = ""
for var in ("SLACK_BOT_TOKEN", "SLACK_WEBHOOK_URL", "META_ACCESS_TOKEN"):
    os.environ.pop(var, None)

from celsium_agent.db.models import Base, Publication, PublicationMetric  # noqa: E402
from celsium_agent.settings import Settings  # noqa: E402

engine = create_engine(TEST_DB)


@pytest.fixture(scope="session", autouse=True)
def schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture()
def session(schema):
    s = sessionmaker(bind=engine, expire_on_commit=False)()
    yield s
    s.rollback()
    s.close()
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            names = ", ".join(t.name for t in Base.metadata.sorted_tables)
            conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        else:
            for t in reversed(Base.metadata.sorted_tables):
                conn.execute(t.delete())


@pytest.fixture()
def settings() -> Settings:
    return Settings(_env_file=None, database_url=TEST_DB, llm_mode="stub", anthropic_api_key=None,
                    dashboard_password="test-pass", dashboard_user="tester")


def mock_http(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


SITE_HTML = """<html><head><title>{title}</title><meta name="description" content="desc"></head>
<body><h1>{h1}</h1><a href="/products/new-sauna">New sauna collection</a></body></html>"""


def offline_handler(request: httpx.Request) -> httpx.Response:
    """Default mock: robots allow all, any page returns simple HTML, every API 401s."""
    if request.url.path == "/robots.txt":
        return httpx.Response(200, text="User-agent: *\nAllow: /")
    host = request.url.host
    if any(k in host for k in ("graph.facebook", "linkedin", "pinterest", "tiktok", "googleapis", "slack", "anthropic")):
        return httpx.Response(401, json={"error": "unauthorized"})
    return httpx.Response(200, text=SITE_HTML.format(title=f"{host} home", h1="Saunas"))


def add_post(session, platform: str, days_ago: int, reach: int, engagements: int, fmt: str = "carousel",
             pillar: str = "client_projects", hook_type: str = "project_reveal", ext: str | None = None,
             hour: int = 18) -> Publication:
    """Insert a TEST FIXTURE publication with one metric snapshot."""
    ts = (datetime.now(timezone.utc) - timedelta(days=days_ago)).replace(hour=hour, minute=0, second=0, microsecond=0)
    pub = Publication(platform=platform, external_id=ext or f"{platform}-{days_ago}-{reach}-{engagements}-{fmt}",
                      published_at=ts, format=fmt, caption="test fixture", permalink=f"https://example.test/{days_ago}",
                      pillar=pillar, hook_type=hook_type, source="test_fixture")
    session.add(pub)
    session.flush()
    session.add(PublicationMetric(publication_id=pub.id, reach=reach, likes=engagements, comments=0, shares=0, saves=0,
                                  source="test_fixture"))
    session.flush()
    return pub


class FakeAnthropic:
    """Minimal stand-in for anthropic.Anthropic used to test the client wrapper."""

    def __init__(self, text: str = "{}", stop_reason: str = "end_turn", content=None):
        self.calls = []
        outer = self

        class _Messages:
            def create(self_inner, **kwargs):
                outer.calls.append(kwargs)
                blocks = content if content is not None else [SimpleNamespace(type="text", text=text)]
                return SimpleNamespace(content=blocks, stop_reason=stop_reason, model=kwargs["model"],
                                       usage=SimpleNamespace(input_tokens=1000, output_tokens=500,
                                                             cache_read_input_tokens=0, cache_creation_input_tokens=0),
                                       stop_details=SimpleNamespace(category="test"))

        self.beta = SimpleNamespace(messages=_Messages())
