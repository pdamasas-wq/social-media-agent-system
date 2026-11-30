"""Persist collected platform data. Every row carries its source; nothing is synthesised."""
from __future__ import annotations

import csv
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from celsium_agent import settings as cfg
from celsium_agent.db.models import (
    AccountMetric,
    ContentItem,
    Lead,
    Publication,
    PublicationMetric,
    WebsiteTraffic,
)
from celsium_agent.integrations.base import CollectResult

log = logging.getLogger(__name__)


def store_collect(session: Session, result: CollectResult, source: str) -> dict[str, int]:
    stats = {"account_rows": 0, "new_publications": 0, "snapshots": 0}
    for a in result.accounts:
        row = session.scalar(select(AccountMetric).where(AccountMetric.platform == a.platform, AccountMetric.day == a.day,
                                                         AccountMetric.source == source))
        if row is None:
            row = AccountMetric(platform=a.platform, day=a.day, source=source)
            session.add(row)
        for f in ("followers", "impressions", "reach", "profile_views", "website_clicks"):
            v = getattr(a, f)
            if v is not None:  # never overwrite a real value with a missing one
                setattr(row, f, v)
        row.collected_at = datetime.now(timezone.utc)
        stats["account_rows"] += 1
    for p in result.posts:
        pub = session.scalar(select(Publication).where(Publication.platform == p.platform, Publication.external_id == p.external_id))
        if pub is None:
            pub = Publication(platform=p.platform, external_id=p.external_id, published_at=p.published_at, format=p.format,
                              caption=p.caption, permalink=p.permalink, source=source)
            _link_content_item(session, pub)
            session.add(pub)
            stats["new_publications"] += 1
        session.flush()
        session.add(PublicationMetric(publication_id=pub.id, impressions=p.impressions, reach=p.reach, likes=p.likes,
                                      comments=p.comments, shares=p.shares, saves=p.saves, video_views=p.video_views,
                                      clicks=p.clicks, source=source))
        stats["snapshots"] += 1
    session.flush()
    return stats


def _link_content_item(session: Session, pub: Publication) -> None:
    """Attach a platform post to the approved draft it came from (exact caption match), inheriting labels."""
    item = session.scalar(select(ContentItem).where(ContentItem.platform == pub.platform,
                                                    ContentItem.status.in_(["approved", "published"]),
                                                    ContentItem.caption == pub.caption))
    if item is not None and item.publication is None:
        pub.content_item_id = item.id
        copy_labels(item, pub)
        item.status = "published"


def copy_labels(item: ContentItem, pub: Publication) -> None:
    pub.pillar, pub.topic, pub.hook_type = item.pillar, item.topic, item.hook_type
    pub.cta_type, pub.hashtags, pub.market = item.cta_type, item.hashtags, item.market


def store_traffic(session: Session, rows: list[dict[str, Any]], source: str) -> int:
    for r in rows:
        row = session.scalar(select(WebsiteTraffic).where(WebsiteTraffic.day == r["day"], WebsiteTraffic.channel == r["channel"],
                                                          WebsiteTraffic.source == source))
        if row is None:
            row = WebsiteTraffic(day=r["day"], channel=r["channel"], source=source)
            session.add(row)
        row.sessions, row.users, row.conversions = r["sessions"], r["users"], r["conversions"]
    session.flush()
    return len(rows)


LEAD_COLUMNS = {"received_at", "platform", "utm_campaign", "segment", "market", "company", "notes"}


def import_leads_csv(session: Session, path: Path) -> int:
    """Import leads exported from the CRM/website forms. Columns: received_at (ISO), platform, utm_campaign,
    segment, market, company, notes. `qualified` is computed from config/markets.yaml segments."""
    qualified_segments = set(cfg.markets().get("qualified_lead_segments", []))
    n = 0
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        unknown = set(reader.fieldnames or []) - LEAD_COLUMNS
        if unknown:
            raise ValueError(f"Unknown lead columns: {sorted(unknown)} (allowed: {sorted(LEAD_COLUMNS)})")
        for row in reader:
            seg = (row.get("segment") or "").strip().lower()
            session.add(Lead(
                received_at=datetime.fromisoformat(row["received_at"]) if row.get("received_at") else datetime.now(timezone.utc),
                platform=(row.get("platform") or "").strip().lower(), utm_campaign=row.get("utm_campaign", ""),
                segment=seg, market=row.get("market", ""), company=row.get("company", ""),
                qualified=seg in qualified_segments, source=f"manual_import:{path.name}", notes=row.get("notes", "")))
            n += 1
    session.flush()
    return n
