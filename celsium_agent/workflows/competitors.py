"""Competitor monitoring from public websites and official APIs. Produces snapshots and change events."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urljoin

from sqlalchemy import select
from sqlalchemy.orm import Session

from celsium_agent import settings as cfg
from celsium_agent.db.models import CompetitorEvent, CompetitorSnapshot
from celsium_agent.integrations.base import IntegrationError

log = logging.getLogger(__name__)


def _last(session: Session, competitor: str, source: str, url: str) -> CompetitorSnapshot | None:
    return session.scalar(select(CompetitorSnapshot).where(
        CompetitorSnapshot.competitor == competitor, CompetitorSnapshot.source == source, CompetitorSnapshot.url == url)
        .order_by(CompetitorSnapshot.captured_at.desc()))


def _hash(data: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def diff_website(prev: dict[str, Any], cur: dict[str, Any]) -> list[str]:
    changes = []
    new_heads = [h for h in cur.get("headings", []) if h not in prev.get("headings", [])]
    if new_heads:
        changes.append("New headings: " + "; ".join(new_heads[:8]))
    prev_links = {link["href"] for link in prev.get("notable_links", [])}
    new_links = [link for link in cur.get("notable_links", []) if link["href"] not in prev_links]
    if new_links:
        changes.append("New links: " + "; ".join(f"{link['text']} ({link['href']})" for link in new_links[:8]))
    if prev.get("title") != cur.get("title"):
        changes.append(f"Title changed: '{prev.get('title')}' -> '{cur.get('title')}'")
    if prev.get("meta_description") != cur.get("meta_description"):
        changes.append("Meta description changed")
    return changes


def monitor(session: Session, integrations: dict[str, Any]) -> dict[str, Any]:
    web = integrations["public_web"]
    meta = integrations.get("meta")
    youtube = integrations.get("youtube")
    summary: dict[str, Any] = {"snapshots": 0, "events": 0, "errors": [], "skipped": []}
    for comp in cfg.competitors().get("competitors", []):
        name = comp["name"]
        if comp.get("website"):
            for page in comp.get("pages", ["/"]):
                url = urljoin(comp["website"].rstrip("/") + "/", page.lstrip("/"))
                try:
                    snap = web.snapshot(url).as_dict()
                except (IntegrationError, Exception) as exc:  # network errors must not stop the run
                    summary["errors"].append(f"{name} {url}: {exc}")
                    continue
                _record(session, summary, name, "website", url, snap, diff_website)
        else:
            summary["skipped"].append(f"{name}: website not verified in config/competitors.yaml")
        if comp.get("instagram") and meta is not None and meta.configured:
            try:
                bd = meta.business_discovery(comp["instagram"])
                _record(session, summary, name, "ig_business_discovery", f"https://www.instagram.com/{comp['instagram']}/",
                        bd, _diff_instagram)
            except IntegrationError as exc:
                summary["errors"].append(f"{name} instagram: {exc}")
        if comp.get("youtube_channel_id") and youtube is not None and youtube._value("youtube_api_key"):
            try:
                ch = youtube.public_channel_stats(comp["youtube_channel_id"])
                _record(session, summary, name, "youtube_public", f"https://www.youtube.com/channel/{comp['youtube_channel_id']}",
                        ch.get("statistics", {}), _diff_counts)
            except IntegrationError as exc:
                summary["errors"].append(f"{name} youtube: {exc}")
    session.flush()
    return summary


def _record(session: Session, summary: dict[str, Any], name: str, source: str, url: str, data: dict[str, Any], differ) -> None:
    h = data.get("text_hash") or _hash(data)
    prev = _last(session, name, source, url)
    session.add(CompetitorSnapshot(competitor=name, source=source, url=url, content_hash=h, data=data))
    summary["snapshots"] += 1
    if prev is not None and prev.content_hash != h:
        changes = differ(prev.data, data)
        if changes:
            session.add(CompetitorEvent(competitor=name, kind=f"{source}_change", summary=" | ".join(changes), url=url,
                                        data={"changes": changes}))
            summary["events"] += 1


def _diff_instagram(prev: dict[str, Any], cur: dict[str, Any]) -> list[str]:
    changes = _diff_counts({k: prev.get(k) for k in ("followers_count", "media_count")},
                           {k: cur.get(k) for k in ("followers_count", "media_count")})
    prev_ids = {m.get("permalink") for m in prev.get("media", {}).get("data", [])}
    for m in cur.get("media", {}).get("data", []):
        if m.get("permalink") not in prev_ids:
            changes.append(f"New post ({m.get('media_type')}): {(m.get('caption') or '')[:140]} {m.get('permalink')} "
                           f"[likes {m.get('like_count')}, comments {m.get('comments_count')}]")
    return changes


def _diff_counts(prev: dict[str, Any], cur: dict[str, Any]) -> list[str]:
    out = []
    for k, v in cur.items():
        try:
            if prev.get(k) is not None and v is not None and int(v) != int(prev[k]):
                out.append(f"{k}: {prev[k]} -> {v}")
        except (TypeError, ValueError):
            continue
    return out


def recent_material(session: Session, days: int = 7) -> dict[str, Any]:
    """Events and latest snapshots for the Competitor Intelligence Agent, plus the URLs it may cite."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    events = list(session.scalars(select(CompetitorEvent).where(CompetitorEvent.detected_at >= since)
                                  .order_by(CompetitorEvent.detected_at.desc()).limit(60)))
    latest: dict[tuple[str, str], CompetitorSnapshot] = {}
    for snap in session.scalars(select(CompetitorSnapshot).where(CompetitorSnapshot.captured_at >= since)
                                .order_by(CompetitorSnapshot.captured_at)):
        latest[(snap.competitor, snap.url)] = snap
    snapshots = [{"competitor": sn.competitor, "source": sn.source, "url": sn.url,
                  "title": sn.data.get("title"), "headings": sn.data.get("headings", [])[:15],
                  "notable_links": sn.data.get("notable_links", [])[:15],
                  "followers_count": sn.data.get("followers_count")} for sn in latest.values()]
    urls = {e.url for e in events} | {sn["url"] for sn in snapshots}
    for sn in snapshots:
        urls |= {link["href"] for link in sn["notable_links"]}
    return {"events": [{"competitor": e.competitor, "kind": e.kind, "summary": e.summary, "url": e.url,
                        "detected_at": e.detected_at.isoformat()} for e in events],
            "snapshots": snapshots, "allowed_urls": sorted(u for u in urls if u)}
