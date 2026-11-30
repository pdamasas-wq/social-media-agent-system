"""Meta Graph API: Facebook Page + Instagram professional account.

Required permissions (Meta app review): pages_show_list, pages_read_engagement, read_insights,
instagram_basic, instagram_manage_insights; for publishing also pages_manage_posts and
instagram_content_publish. Business Discovery (competitor public stats) uses the same IG token.

Metric names change between Graph API versions (e.g. IG `impressions` -> `views` in 2025). Every
insight metric is requested individually and failures are returned as warnings, never filled in.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from celsium_agent.integrations.base import (
    AccountDay,
    CheckResult,
    CollectResult,
    Integration,
    IntegrationError,
    PostRecord,
    to_int,
)

IG_ACCOUNT_METRICS = ["reach", "profile_views", "website_clicks"]
IG_MEDIA_METRICS = ["reach", "saved", "shares", "views"]
FB_FORMAT = {"added_photos": "single_image", "added_video": "video", "shared_story": "link", "mobile_status_update": "text"}
IG_FORMAT = {"IMAGE": "single_image", "CAROUSEL_ALBUM": "carousel", "VIDEO": "reel", "REELS": "reel"}


def _parse_ts(value: str) -> datetime:
    return datetime.strptime(value.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S%z")


class MetaGraph(Integration):
    name = "meta"
    required = ("meta_access_token", "meta_page_id", "meta_ig_user_id")

    @property
    def base(self) -> str:
        return f"https://graph.facebook.com/{self.settings.meta_graph_version}"

    @property
    def probe_url(self) -> str:  # type: ignore[override]
        return f"{self.base}/me"

    def _get(self, path: str, **params: Any) -> Any:
        params["access_token"] = self._value("meta_access_token")
        return self.request("GET", f"{self.base}/{path}", params=params)

    def _post(self, path: str, **data: Any) -> Any:
        data["access_token"] = self._value("meta_access_token")
        return self.request("POST", f"{self.base}/{path}", data=data)

    def _check_authenticated(self) -> CheckResult:
        page = self._get(self.settings.meta_page_id, fields="name,followers_count")
        ig = self._get(self.settings.meta_ig_user_id, fields="username,followers_count")
        return CheckResult(self.name, "ok", f"Page '{page.get('name')}' and IG @{ig.get('username')} readable")

    # ------------------------------------------------------------------ collect
    def collect(self, days: int = 7) -> CollectResult:
        out = CollectResult()
        today = date.today()
        since = datetime.now(timezone.utc) - timedelta(days=days)
        self._collect_facebook(out, today, since)
        self._collect_instagram(out, today, since)
        return out

    def _collect_facebook(self, out: CollectResult, today: date, since: datetime) -> None:
        page_id = self.settings.meta_page_id
        try:
            page = self._get(page_id, fields="followers_count,fan_count")
            out.accounts.append(AccountDay("facebook", today, followers=to_int(page.get("followers_count") or page.get("fan_count"))))
        except IntegrationError as exc:
            out.warnings.append(f"facebook page fields: {exc}")
        try:
            data = self._get(f"{page_id}/posts", since=int(since.timestamp()), limit=50,
                             fields="id,message,created_time,permalink_url,status_type,shares,"
                                    "reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)")
        except IntegrationError as exc:
            out.warnings.append(f"facebook posts: {exc}")
            return
        for p in data.get("data", []):
            rec = PostRecord("facebook", p["id"], _parse_ts(p["created_time"]), FB_FORMAT.get(p.get("status_type", ""), "unknown"),
                             p.get("message", ""), p.get("permalink_url", ""),
                             likes=to_int(p.get("reactions", {}).get("summary", {}).get("total_count")),
                             comments=to_int(p.get("comments", {}).get("summary", {}).get("total_count")),
                             shares=to_int(p.get("shares", {}).get("count")) or 0)
            for metric, attr in (("post_impressions_unique", "reach"), ("post_clicks", "clicks")):
                try:
                    ins = self._get(f"{p['id']}/insights", metric=metric)
                    values = ins.get("data", [{}])[0].get("values", [{}])
                    setattr(rec, attr, to_int(values[-1].get("value")) if values else None)
                except (IntegrationError, IndexError) as exc:
                    out.warnings.append(f"facebook post {p['id']} {metric}: {exc}")
            out.posts.append(rec)

    def _collect_instagram(self, out: CollectResult, today: date, since: datetime) -> None:
        ig = self.settings.meta_ig_user_id
        acct = AccountDay("instagram", today)
        try:
            info = self._get(ig, fields="followers_count,media_count")
            acct.followers = to_int(info.get("followers_count"))
        except IntegrationError as exc:
            out.warnings.append(f"instagram account: {exc}")
        for metric in IG_ACCOUNT_METRICS:
            try:
                ins = self._get(f"{ig}/insights", metric=metric, period="day", metric_type="total_value",
                                since=int((datetime.now(timezone.utc) - timedelta(days=1)).timestamp()))
                value = ins.get("data", [{}])[0].get("total_value", {}).get("value")
                setattr(acct, metric, to_int(value))
            except (IntegrationError, IndexError) as exc:
                out.warnings.append(f"instagram insight {metric}: {exc}")
        out.accounts.append(acct)
        try:
            media = self._get(f"{ig}/media", limit=50,
                              fields="id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count")
        except IntegrationError as exc:
            out.warnings.append(f"instagram media: {exc}")
            return
        for m in media.get("data", []):
            ts = _parse_ts(m["timestamp"])
            if ts < since - timedelta(days=60):  # keep refreshing recent posts' metrics for 60 extra days
                continue
            fmt = "reel" if m.get("media_product_type") == "REELS" else IG_FORMAT.get(m.get("media_type", ""), "unknown")
            rec = PostRecord("instagram", m["id"], ts, fmt, m.get("caption", ""), m.get("permalink", ""),
                             likes=to_int(m.get("like_count")), comments=to_int(m.get("comments_count")))
            for metric in IG_MEDIA_METRICS:
                try:
                    ins = self._get(f"{m['id']}/insights", metric=metric)
                    value = ins.get("data", [{}])[0].get("values", [{}])[0].get("value")
                    attr = {"saved": "saves", "views": "video_views"}.get(metric, metric)
                    setattr(rec, attr, to_int(value))
                except (IntegrationError, IndexError) as exc:
                    out.warnings.append(f"instagram media {m['id']} {metric}: {exc}")
            out.posts.append(rec)

    # ------------------------------------------------------------------ competitors (official API)
    def business_discovery(self, username: str) -> dict[str, Any]:
        fields = (f"business_discovery.username({username})"
                  "{username,name,followers_count,media_count,"
                  "media.limit(12){caption,like_count,comments_count,timestamp,media_type,permalink}}")
        return self._get(self.settings.meta_ig_user_id, fields=fields).get("business_discovery", {})

    # ------------------------------------------------------------------ publishing (approval enforced by caller)
    def publish_instagram(self, caption: str, media_urls: list[str], fmt: str) -> str:
        ig = self.settings.meta_ig_user_id
        if not media_urls:
            raise IntegrationError("Instagram requires at least one public media URL")
        if fmt == "carousel" and len(media_urls) > 1:
            children = [self._post(f"{ig}/media", image_url=u, is_carousel_item="true")["id"] for u in media_urls[:10]]
            container = self._post(f"{ig}/media", media_type="CAROUSEL", children=",".join(children), caption=caption)
        elif fmt == "reel":
            container = self._post(f"{ig}/media", media_type="REELS", video_url=media_urls[0], caption=caption)
        else:
            container = self._post(f"{ig}/media", image_url=media_urls[0], caption=caption)
        return self._post(f"{ig}/media_publish", creation_id=container["id"])["id"]

    def publish_facebook(self, caption: str, media_urls: list[str], link: str = "") -> str:
        page = self.settings.meta_page_id
        if media_urls:
            return self._post(f"{page}/photos", url=media_urls[0], caption=caption)["id"]
        data: dict[str, Any] = {"message": caption}
        if link:
            data["link"] = link
        return self._post(f"{page}/feed", **data)["id"]
