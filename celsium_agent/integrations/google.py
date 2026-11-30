"""Google APIs: YouTube Data/Analytics (channel) and GA4 Data API (website traffic & key events).

Both use an OAuth refresh token (offline access) created once by a channel/property owner.
Scopes: youtube.readonly, yt-analytics.readonly; analytics.readonly.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from celsium_agent.integrations.base import (
    AccountDay,
    CheckResult,
    CollectResult,
    Integration,
    IntegrationError,
    NotSupported,
    PostRecord,
    to_int,
)

TOKEN_URL = "https://oauth2.googleapis.com/token"


class _GoogleOAuth(Integration):
    _token: str | None = None
    client_id_attr = ""
    client_secret_attr = ""
    refresh_attr = ""

    def access_token(self) -> str:
        if self._token:
            return self._token
        r = self.http.post(TOKEN_URL, data={
            "client_id": self._value(self.client_id_attr), "client_secret": self._value(self.client_secret_attr),
            "refresh_token": self._value(self.refresh_attr), "grant_type": "refresh_token"})
        if r.status_code >= 400:
            raise IntegrationError(f"{self.name} token refresh -> HTTP {r.status_code}: {r.text[:200]}", 401)
        self._token = r.json()["access_token"]
        return self._token

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token()}"}


class YouTube(_GoogleOAuth):
    name = "youtube"
    required = ("youtube_client_id", "youtube_client_secret", "youtube_refresh_token")
    client_id_attr, client_secret_attr, refresh_attr = "youtube_client_id", "youtube_client_secret", "youtube_refresh_token"
    probe_url = "https://www.googleapis.com/youtube/v3/channels?part=id&mine=true"
    data_api = "https://www.googleapis.com/youtube/v3"
    analytics_api = "https://youtubeanalytics.googleapis.com/v2/reports"

    def _check_authenticated(self) -> CheckResult:
        ch = self.request("GET", f"{self.data_api}/channels", params={"part": "snippet", "mine": "true"}, headers=self._auth())
        items = ch.get("items", [])
        if not items:
            return CheckResult(self.name, "permission_missing", "Token valid but no channel found for this account")
        return CheckResult(self.name, "ok", f"Channel '{items[0]['snippet']['title']}' readable")

    def collect(self, days: int = 7) -> CollectResult:
        out = CollectResult()
        end = date.today()
        start = end - timedelta(days=days)
        ch = self.request("GET", f"{self.data_api}/channels", params={"part": "statistics,contentDetails", "mine": "true"},
                          headers=self._auth())
        items = ch.get("items", [])
        if not items:
            out.warnings.append("youtube: no channel for token")
            return out
        stats = items[0]["statistics"]
        try:
            rep = self.request("GET", self.analytics_api, headers=self._auth(), params={
                "ids": "channel==MINE", "startDate": start.isoformat(), "endDate": end.isoformat(),
                "metrics": "views,subscribersGained,subscribersLost", "dimensions": "day"})
            for row in rep.get("rows", []):
                out.accounts.append(AccountDay("youtube", date.fromisoformat(row[0]), impressions=to_int(row[1])))
        except IntegrationError as exc:
            out.warnings.append(f"youtube analytics: {exc}")
        out.accounts.append(AccountDay("youtube", end, followers=to_int(stats.get("subscriberCount"))))
        uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl = self.request("GET", f"{self.data_api}/playlistItems",
                          params={"part": "contentDetails", "playlistId": uploads, "maxResults": 25}, headers=self._auth())
        ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
        if ids:
            vids = self.request("GET", f"{self.data_api}/videos",
                                params={"part": "snippet,statistics,contentDetails", "id": ",".join(ids)}, headers=self._auth())
            for v in vids.get("items", []):
                s = v.get("statistics", {})
                duration = v.get("contentDetails", {}).get("duration", "")
                fmt = "short" if duration.startswith("PT") and "M" not in duration and "H" not in duration else "long_form"
                out.posts.append(PostRecord(
                    "youtube", v["id"], datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00")), fmt,
                    f"{v['snippet']['title']}\n{v['snippet'].get('description', '')}", f"https://www.youtube.com/watch?v={v['id']}",
                    video_views=to_int(s.get("viewCount")), impressions=to_int(s.get("viewCount")),
                    likes=to_int(s.get("likeCount")), comments=to_int(s.get("commentCount"))))
        return out

    def public_channel_stats(self, channel_id: str) -> dict[str, Any]:
        key = self._value("youtube_api_key")
        if not key:
            raise IntegrationError("YOUTUBE_API_KEY not set")
        r = self.request("GET", f"{self.data_api}/channels", params={"part": "snippet,statistics", "id": channel_id, "key": key})
        return (r.get("items") or [{}])[0]

    def publish(self, *args, **kwargs) -> str:
        raise NotSupported("YouTube upload requires the video file; the Publishing Manager prepares a manual hand-off.")


class GA4(_GoogleOAuth):
    name = "ga4"
    required = ("ga4_property_id", "ga4_client_id", "ga4_client_secret", "ga4_refresh_token")
    client_id_attr, client_secret_attr, refresh_attr = "ga4_client_id", "ga4_client_secret", "ga4_refresh_token"
    probe_url = "https://analyticsdata.googleapis.com/v1beta/properties/0:runReport"

    def _report(self, body: dict[str, Any]) -> Any:
        url = f"https://analyticsdata.googleapis.com/v1beta/properties/{self.settings.ga4_property_id}:runReport"
        return self.request("POST", url, json=body, headers=self._auth())

    def _check_authenticated(self) -> CheckResult:
        r = self._report({"dateRanges": [{"startDate": "yesterday", "endDate": "yesterday"}], "metrics": [{"name": "sessions"}]})
        return CheckResult(self.name, "ok", f"Property readable ({r.get('rowCount', 0)} rows yesterday)")

    def traffic(self, days: int = 7) -> list[dict[str, Any]]:
        r = self._report({
            "dateRanges": [{"startDate": f"{days}daysAgo", "endDate": "yesterday"}],
            "dimensions": [{"name": "date"}, {"name": "sessionSourceMedium"}],
            "metrics": [{"name": "sessions"}, {"name": "totalUsers"}, {"name": "keyEvents"}],
            "limit": 10000,
        })
        rows = []
        for row in r.get("rows", []):
            d, ch = (v["value"] for v in row["dimensionValues"])
            s, u, k = (v["value"] for v in row["metricValues"])
            rows.append({"day": datetime.strptime(d, "%Y%m%d").date(), "channel": ch, "sessions": int(s),
                         "users": int(u), "conversions": int(float(k))})
        return rows

    def collect(self, days: int = 7) -> CollectResult:
        raise NotSupported("Use GA4.traffic()")
