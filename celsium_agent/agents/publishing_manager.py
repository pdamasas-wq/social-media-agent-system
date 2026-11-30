"""Publishing Manager — deterministic by design (no LLM): timing, UTM tagging, approval requests,
and approval-gated publishing."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from celsium_agent import settings as cfg
from celsium_agent.db.models import ContentItem, Publication
from celsium_agent.governance.approvals import content_payload, request_approval, require_approval
from celsium_agent.ingest import copy_labels
from celsium_agent.integrations.base import NotSupported
from celsium_agent.learning.performance import DAYS, best_times, load_posts

log = logging.getLogger(__name__)
MANUAL_HANDOFF = {"tiktok", "youtube"}


def add_utm(url: str, platform: str, pillar: str, day: date) -> str:
    if not url:
        return ""
    utm = cfg.platforms()["utm"]
    parts = urlparse(url)
    q = dict(parse_qsl(parts.query))
    q.update({"utm_source": platform, "utm_medium": utm["medium"],
              "utm_campaign": f"{utm['campaign_prefix']}_{pillar}_{day:%Y%m%d}"})
    return urlunparse(parts._replace(query=urlencode(q)))


def market_timezone(market: str) -> str:
    m = cfg.markets()
    return m["markets"].get(market, {}).get("timezone", m["primary_timezone"])


def recommend_time(session: Session, platform: str, market: str, after: datetime | None = None) -> tuple[datetime, str]:
    """Next posting slot. Uses CELSIUM history when enough samples exist, else configured baseline windows."""
    after = after or datetime.now(timezone.utc)
    tz = market_timezone(market)
    min_n = cfg.platforms().get("min_samples_for_timing", 8)
    since = after - timedelta(days=180)
    hist = best_times(load_posts(session, since=since, platform=platform), platform, tz, min_n)
    if hist["basis"] == "celsium_history" and hist["slots"]:
        candidates = []
        for slot in hist["slots"]:
            day_name, hours = slot["slot"].split(" ", 1)
            start_h = int(hours.split(":")[0]) + 1  # middle of the 3h bucket
            candidates.append((day_name, f"{start_h:02d}:00"))
        basis = f"CELSIUM history ({hist['n']} {platform} posts, {tz})"
    else:
        windows = cfg.platforms()["platforms"][platform]["default_windows_local"]
        candidates = [tuple(w.split(" ")) for w in windows]
        basis = f"baseline default, not CELSIUM data (only {hist['n']} {platform} posts with metrics; need {min_n}) — {tz}"
    zone = ZoneInfo(tz)
    local_now = after.astimezone(zone)
    best: datetime | None = None
    for day_name, hhmm in candidates:
        h, m = (int(x) for x in hhmm.split(":"))
        delta_days = (DAYS.index(day_name) - local_now.weekday()) % 7
        cand = (local_now + timedelta(days=delta_days)).replace(hour=h, minute=m, second=0, microsecond=0)
        if cand <= local_now + timedelta(hours=2):
            cand += timedelta(days=7)
        if best is None or cand < best:
            best = cand
    return best.astimezone(timezone.utc), basis


def submit_for_approval(session: Session, item: ContentItem) -> Any:
    item.status = "in_review"
    return request_approval(session, "publish_post", "content_item", item.id,
                            f"{item.platform}: {item.topic}", content_payload(item), requested_by="publishing_manager")


def manual_handoff(item: ContentItem) -> dict[str, Any]:
    return {"platform": item.platform, "title": item.title, "caption": item.caption,
            "hashtags": " ".join(f"#{h}" for h in item.hashtags), "link": item.link_url,
            "recommended_time_utc": item.recommended_time.isoformat() if item.recommended_time else None,
            "visual_brief": item.visual_brief}


def publish(session: Session, item: ContentItem, integrations: dict[str, Any]) -> Publication | dict[str, Any]:
    """Publish an approved item. Raises ApprovalRequired when no matching approval exists."""
    require_approval(session, "publish_post", "content_item", item.id, content_payload(item))
    if item.platform in MANUAL_HANDOFF:
        return {"status": "manual_handoff", **manual_handoff(item)}
    caption = item.caption + ("\n\n" + " ".join(f"#{h}" for h in item.hashtags) if item.hashtags else "")
    try:
        if item.platform == "instagram":
            ext = integrations["meta"].publish_instagram(caption, item.media_urls, item.format)
        elif item.platform == "facebook":
            ext = integrations["meta"].publish_facebook(caption, item.media_urls, item.link_url)
        elif item.platform == "linkedin":
            if item.media_urls:
                return {"status": "manual_handoff", "reason": "LinkedIn image/document upload not automated",
                        **manual_handoff(item)}
            ext = integrations["linkedin"].publish(caption, item.link_url, item.title)
        elif item.platform == "pinterest":
            if not item.media_urls:
                raise NotSupported("Pinterest needs an image URL")
            ext = integrations["pinterest"].publish(item.title, item.caption, item.link_url, item.media_urls[0], item.alt_text)
        else:
            raise NotSupported(f"Unknown platform {item.platform}")
    except Exception:
        item.status = "failed"
        session.flush()
        raise
    pub = Publication(platform=item.platform, external_id=str(ext), content_item_id=item.id,
                      published_at=datetime.now(timezone.utc), format=item.format, caption=caption,
                      source=f"{item.platform}_publish_api")
    copy_labels(item, pub)
    item.status = "published"
    session.add(pub)
    session.flush()
    return pub
