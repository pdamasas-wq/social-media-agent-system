"""TikTok Display API (read). Scopes: user.info.basic, user.info.stats, video.list.

Publishing through the Content Posting API requires TikTok's app audit; until then the Publishing
Manager prepares a manual hand-off (caption, hashtags, timing) instead of posting.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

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


class TikTok(Integration):
    name = "tiktok"
    required = ("tiktok_access_token",)
    probe_url = "https://open.tiktokapis.com/v2/user/info/"
    base = "https://open.tiktokapis.com/v2"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._value('tiktok_access_token')}"}

    def _check_authenticated(self) -> CheckResult:
        info = self.request("GET", f"{self.base}/user/info/", params={"fields": "open_id,display_name"}, headers=self._headers())
        err = info.get("error", {})
        if err.get("code") not in (None, "ok"):
            raise IntegrationError(f"tiktok: {err}", 401)
        return CheckResult(self.name, "ok", f"Account '{info.get('data', {}).get('user', {}).get('display_name')}' readable")

    def collect(self, days: int = 7) -> CollectResult:
        out = CollectResult()
        try:
            info = self.request("GET", f"{self.base}/user/info/",
                                params={"fields": "follower_count,likes_count,video_count"}, headers=self._headers())
            user = info.get("data", {}).get("user", {})
            out.accounts.append(AccountDay("tiktok", date.today(), followers=to_int(user.get("follower_count"))))
        except IntegrationError as exc:
            out.warnings.append(f"tiktok user info: {exc}")
        try:
            videos = self.request("POST", f"{self.base}/video/list/",
                                  params={"fields": "id,title,video_description,create_time,share_url,view_count,"
                                                    "like_count,comment_count,share_count"},
                                  json={"max_count": 20}, headers=self._headers())
        except IntegrationError as exc:
            out.warnings.append(f"tiktok video list: {exc}")
            return out
        for v in videos.get("data", {}).get("videos", []):
            out.posts.append(PostRecord(
                "tiktok", v["id"], datetime.fromtimestamp(v["create_time"], tz=timezone.utc), "short_video",
                v.get("video_description") or v.get("title") or "", v.get("share_url", ""),
                video_views=to_int(v.get("view_count")), likes=to_int(v.get("like_count")),
                comments=to_int(v.get("comment_count")), shares=to_int(v.get("share_count")),
                # TikTok Display API has no reach; views is the closest denominator.
                impressions=to_int(v.get("view_count")),
            ))
        return out

    def publish(self, *args, **kwargs) -> str:
        raise NotSupported("TikTok publishing requires an audited Content Posting API app; use manual hand-off.")
