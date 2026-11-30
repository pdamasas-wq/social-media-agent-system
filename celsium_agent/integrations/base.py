"""Shared integration plumbing.

Each integration exposes:
- `required`: settings fields it needs; `missing()` lists the absent ones.
- `check()`: validates the integration individually and returns a CheckResult. With missing credentials
  it still probes the endpoint without auth so we can tell "blocked network" from "needs credentials".
- collectors return plain records; `celsium_agent.ingest` writes them to the DB with their source.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import httpx

from celsium_agent.settings import Settings

log = logging.getLogger(__name__)


@dataclass
class CheckResult:
    integration: str
    status: str  # ok | missing_credentials | auth_failed | permission_missing | unreachable | error | not_configured
    detail: str = ""
    missing: list[str] = field(default_factory=list)


@dataclass
class AccountDay:
    platform: str
    day: date
    followers: int | None = None
    impressions: int | None = None
    reach: int | None = None
    profile_views: int | None = None
    website_clicks: int | None = None


@dataclass
class PostRecord:
    platform: str
    external_id: str
    published_at: datetime
    format: str = "unknown"
    caption: str = ""
    permalink: str = ""
    impressions: int | None = None
    reach: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    saves: int | None = None
    video_views: int | None = None
    clicks: int | None = None


@dataclass
class CollectResult:
    accounts: list[AccountDay] = field(default_factory=list)
    posts: list[PostRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class IntegrationError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None, body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class NotSupported(IntegrationError):
    pass


class Integration:
    name = "base"
    required: tuple[str, ...] = ()
    probe_url: str | None = None  # unauthenticated URL used to test reachability

    def __init__(self, settings: Settings, http: httpx.Client | None = None):
        self.settings = settings
        self.http = http or httpx.Client(timeout=settings.http_timeout_s,
                                         headers={"User-Agent": settings.user_agent}, follow_redirects=True)

    # ---------------------------------------------------------- credentials
    def _value(self, attr: str) -> str | None:
        v = getattr(self.settings, attr, None)
        if v is None:
            return None
        if hasattr(v, "get_secret_value"):
            v = v.get_secret_value()
        v = str(v).strip()
        return v or None

    def missing(self) -> list[str]:
        return [attr.upper() for attr in self.required if not self._value(attr)]

    @property
    def configured(self) -> bool:
        return not self.missing()

    # ---------------------------------------------------------- checks
    def check(self) -> CheckResult:
        missing = self.missing()
        if missing:
            return CheckResult(self.name, "missing_credentials", self._probe(), missing)
        try:
            return self._check_authenticated()
        except IntegrationError as exc:
            status = {401: "auth_failed", 403: "permission_missing"}.get(exc.status_code or 0, "error")
            return CheckResult(self.name, status, _short(str(exc)))
        except httpx.HTTPError as exc:
            return CheckResult(self.name, "unreachable", _short(f"{type(exc).__name__}: {exc}"))
        except Exception as exc:  # third-party clients (e.g. huggingface_hub) raise their own errors
            text = f"{type(exc).__name__}: {exc}"
            status = "billing_required" if "402" in text else "auth_failed" if "401" in text else "error"
            return CheckResult(self.name, status, _short(text))

    def _probe(self) -> str:
        if not self.probe_url:
            return "credentials missing"
        try:
            r = self.http.get(self.probe_url)
            if r.status_code == 403 and "proxy" in r.text.lower()[:300]:
                return "credentials missing; endpoint blocked by network policy"
            return f"credentials missing; endpoint reachable (unauthenticated probe HTTP {r.status_code})"
        except httpx.HTTPError as exc:
            return f"credentials missing; endpoint NOT reachable ({type(exc).__name__})"

    def _check_authenticated(self) -> CheckResult:
        raise NotImplementedError

    # ---------------------------------------------------------- http
    def request(self, method: str, url: str, retries: int = 3, **kwargs: Any) -> Any:
        for attempt in range(retries + 1):
            r = self.http.request(method, url, **kwargs)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                wait = float(r.headers.get("retry-after", 2 ** attempt))
                log.warning("%s %s -> %s, retrying in %.0fs", self.name, method, r.status_code, wait)
                time.sleep(min(wait, 30))
                continue
            if r.status_code >= 400:
                raise IntegrationError(f"{self.name} {method} {_redact(url)} -> HTTP {r.status_code}: {_short(r.text)}",
                                       r.status_code, _safe_json(r))
            return _safe_json(r) if r.content else {}
        raise IntegrationError(f"{self.name}: retries exhausted")

    def collect(self, days: int = 7) -> CollectResult:
        raise NotSupported(f"{self.name} has no collector")


def _safe_json(r: httpx.Response) -> Any:
    try:
        return r.json()
    except ValueError:
        return {"text": r.text[:500]}


def _short(text: str, n: int = 300) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n] + "…"


def _redact(url: str) -> str:
    import re
    return re.sub(r"(access_token|key)=[^&]+", r"\1=***", url)


def to_int(v: Any) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None
