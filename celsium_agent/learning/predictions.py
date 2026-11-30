"""Performance predictions and predicted-vs-actual tracking.

The prediction is a transparent statistical baseline (median engagement rate of comparable CELSIUM
posts), not an LLM guess. When history is too thin, the prediction is None and the basis says so.
"""
from __future__ import annotations

import statistics
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from celsium_agent.db.models import ContentItem, Publication
from celsium_agent.learning.performance import load_posts

MIN_HISTORY = 5
LOOKBACK_DAYS = 180


def predict(session: Session, platform: str, fmt: str, pillar: str = "") -> tuple[float | None, str]:
    since = datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)
    posts = [p for p in load_posts(session, since=since, platform=platform) if p.engagement_rate is not None]
    tiers = [
        ([p for p in posts if p.publication.format == fmt and p.publication.pillar == pillar and pillar],
         f"median of {platform}/{fmt}/{pillar} posts"),
        ([p for p in posts if p.publication.format == fmt], f"median of {platform}/{fmt} posts"),
        (posts, f"median of all {platform} posts"),
    ]
    for sample, label in tiers:
        if len(sample) >= MIN_HISTORY:
            return statistics.median(p.engagement_rate for p in sample), f"{label} (n={len(sample)}, {LOOKBACK_DAYS}d)"
    return None, f"insufficient history (<{MIN_HISTORY} {platform} posts with metrics)"


def predicted_vs_actual(session: Session, min_age_hours: int = 72) -> dict[str, Any]:
    """Compare predictions with actual results for published items old enough to have settled."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=min_age_hours)
    rows = session.execute(
        select(ContentItem, Publication)
        .join(Publication, Publication.content_item_id == ContentItem.id)
        .where(ContentItem.predicted_engagement_rate.is_not(None), Publication.published_at <= cutoff)
    ).all()
    pairs = []
    for item, pub in rows:
        if not pub.snapshots or pub.snapshots[-1].engagement_rate is None:
            continue
        actual = pub.snapshots[-1].engagement_rate
        pairs.append({"content_item_id": item.id, "platform": item.platform, "format": item.format,
                      "predicted": round(item.predicted_engagement_rate, 5), "actual": round(actual, 5),
                      "error": round(actual - item.predicted_engagement_rate, 5)})
    if not pairs:
        return {"n": 0, "pairs": [], "mae": None, "bias": None,
                "note": "No published items with predictions and settled metrics yet."}
    errors = [p["error"] for p in pairs]
    return {"n": len(pairs), "pairs": pairs, "mae": round(statistics.fmean(abs(e) for e in errors), 5),
            "bias": round(statistics.fmean(errors), 5),
            "beat_prediction_share": round(sum(1 for e in errors if e > 0) / len(errors), 3)}
