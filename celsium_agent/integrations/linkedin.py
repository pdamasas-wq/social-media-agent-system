"""LinkedIn Community Management API (organization page).

Requires an app approved for the Community Management API with scopes r_organization_social,
rw_organization_admin, w_organization_social, and the token holder must be a Page admin.
Publishing here supports text and article-link posts; image/document posts need the Images/Documents
upload flow (not in the MVP — the Publishing Manager produces a manual hand-off for those).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import quote

from celsium_agent.integrations.base import (
    AccountDay,
    CheckResult,
    CollectResult,
    Integration,
    IntegrationError,
    PostRecord,
    to_int,
)


class LinkedIn(Integration):
    name = "linkedin"
    required = ("linkedin_access_token", "linkedin_organization_id")
    probe_url = "https://api.linkedin.com/rest/me"
    base = "https://api.linkedin.com/rest"

    @property
    def org_urn(self) -> str:
        return f"urn:li:organization:{self.settings.linkedin_organization_id}"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._value('linkedin_access_token')}",
                "LinkedIn-Version": self.settings.linkedin_api_version,
                "X-Restli-Protocol-Version": "2.0.0"}

    def _get(self, path: str, query: str = "") -> Any:
        url = f"{self.base}/{path}" + (f"?{query}" if query else "")
        return self.request("GET", url, headers=self._headers())

    def _check_authenticated(self) -> CheckResult:
        org = self._get(f"organizations/{self.settings.linkedin_organization_id}")
        name = org.get("localizedName", "?")
        return CheckResult(self.name, "ok", f"Organization '{name}' readable")

    def collect(self, days: int = 7) -> CollectResult:
        out = CollectResult()
        acct = AccountDay("linkedin", date.today())
        try:
            size = self._get(f"networkSizes/{quote(self.org_urn)}", "edgeType=COMPANY_FOLLOWED_BY_MEMBER")
            acct.followers = to_int(size.get("firstDegreeSize"))
        except IntegrationError as exc:
            out.warnings.append(f"linkedin followers: {exc}")
        try:
            stats = self._get("organizationalEntityShareStatistics",
                              f"q=organizationalEntity&organizationalEntity={quote(self.org_urn)}")
            total = (stats.get("elements") or [{}])[0].get("totalShareStatistics", {})
            acct.impressions = to_int(total.get("impressionCount"))
            acct.reach = to_int(total.get("uniqueImpressionsCount"))
        except IntegrationError as exc:
            out.warnings.append(f"linkedin share statistics: {exc}")
        out.accounts.append(acct)

        try:
            posts = self._get("posts", f"author={quote(self.org_urn)}&q=author&count=50&sortBy=LAST_MODIFIED")
        except IntegrationError as exc:
            out.warnings.append(f"linkedin posts: {exc}")
            return out
        for p in posts.get("elements", []):
            urn = p.get("id", "")
            published = p.get("publishedAt") or p.get("createdAt")
            if not urn or not published:
                continue
            rec = PostRecord("linkedin", urn, datetime.fromtimestamp(published / 1000, tz=timezone.utc),
                             _li_format(p), p.get("commentary", ""), f"https://www.linkedin.com/feed/update/{urn}/")
            key = "ugcPosts" if ":ugcPost:" in urn else "shares"
            try:
                s = self._get("organizationalEntityShareStatistics",
                              f"q=organizationalEntity&organizationalEntity={quote(self.org_urn)}&{key}=List({quote(urn)})")
                t = (s.get("elements") or [{}])[0].get("totalShareStatistics", {})
                rec.impressions = to_int(t.get("impressionCount"))
                rec.reach = to_int(t.get("uniqueImpressionsCount"))
                rec.likes = to_int(t.get("likeCount"))
                rec.comments = to_int(t.get("commentCount"))
                rec.shares = to_int(t.get("shareCount"))
                rec.clicks = to_int(t.get("clickCount"))
            except IntegrationError as exc:
                out.warnings.append(f"linkedin post {urn} statistics: {exc}")
            out.posts.append(rec)
        return out

    def publish(self, commentary: str, link: str = "", title: str = "") -> str:
        body: dict[str, Any] = {
            "author": self.org_urn, "commentary": commentary, "visibility": "PUBLIC",
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
            "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False,
        }
        if link:
            body["content"] = {"article": {"source": link, "title": title or link}}
        r = self.http.post(f"{self.base}/posts", json=body, headers=self._headers())
        if r.status_code >= 400:
            raise IntegrationError(f"linkedin publish -> HTTP {r.status_code}: {r.text[:300]}", r.status_code)
        return r.headers.get("x-restli-id", "")


def _li_format(p: dict[str, Any]) -> str:
    content = p.get("content") or {}
    if "media" in content:
        mid = content["media"].get("id", "")
        return "video" if "video" in mid else "document_carousel" if "document" in mid else "single_image"
    if "multiImage" in content:
        return "carousel"
    if "article" in content:
        return "article_link"
    return "text"
