"""Performance analytics on stored, real metrics. Pure functions over DB rows — no LLM involved.

All outputs carry sample sizes; anything below the minimum sample is reported as insufficient data
rather than as a finding.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from celsium_agent.db.models import AccountMetric, Lead, Publication, PublicationMetric, WebsiteTraffic

MIN_POSTS_PER_PLATFORM = 4
MIN_SAMPLES_PER_SEGMENT = 3
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@dataclass
class PostPerf:
    publication: Publication
    latest: PublicationMetric
    engagement_rate: float | None
    engagements: int
    reach: int | None
    label: str = "unclassified"  # success | average | underperformer | insufficient_data | no_denominator

    def as_dict(self) -> dict[str, Any]:
        p = self.publication
        return {
            "publication_id": p.id, "platform": p.platform, "published_at": p.published_at.isoformat(),
            "format": p.format, "pillar": p.pillar, "topic": p.topic, "hook_type": p.hook_type, "cta_type": p.cta_type,
            "permalink": p.permalink, "caption_excerpt": (p.caption or "")[:160],
            "engagement_rate": None if self.engagement_rate is None else round(self.engagement_rate, 5),
            "engagements": self.engagements, "reach": self.reach, "label": self.label,
        }


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def load_posts(session: Session, since: datetime | None = None, until: datetime | None = None,
               platform: str | None = None) -> list[PostPerf]:
    q = select(Publication).options(selectinload(Publication.snapshots))
    if since:
        q = q.where(Publication.published_at >= since)
    if until:
        q = q.where(Publication.published_at < until)
    if platform:
        q = q.where(Publication.platform == platform)
    posts = []
    for pub in session.scalars(q):
        if not pub.snapshots:
            continue
        latest = pub.snapshots[-1]
        posts.append(PostPerf(pub, latest, latest.engagement_rate, latest.engagements, latest.reach or latest.impressions))
    return posts


def classify(posts: list[PostPerf]) -> list[PostPerf]:
    """Label posts relative to their own platform's distribution (quartiles)."""
    by_platform: dict[str, list[PostPerf]] = defaultdict(list)
    for p in posts:
        if p.engagement_rate is None:
            p.label = "no_denominator"
        else:
            by_platform[p.publication.platform].append(p)
    for plist in by_platform.values():
        if len(plist) < MIN_POSTS_PER_PLATFORM:
            for p in plist:
                p.label = "insufficient_data"
            continue
        rates = sorted(p.engagement_rate for p in plist)
        q1, _, q3 = statistics.quantiles(rates, n=4, method="inclusive")
        for p in plist:
            p.label = "success" if p.engagement_rate >= q3 else "underperformer" if p.engagement_rate <= q1 else "average"
    return posts


def best_and_worst(posts: list[PostPerf], n: int = 5) -> dict[str, list[dict[str, Any]]]:
    rated = [p for p in classify(posts) if p.label in {"success", "average", "underperformer"}]
    rated.sort(key=lambda p: p.engagement_rate, reverse=True)
    return {"best": [p.as_dict() for p in rated[:n]], "worst": [p.as_dict() for p in rated[-n:][::-1]] if len(rated) > n else []}


def dimension_analysis(posts: list[PostPerf], dims: tuple[str, ...] = ("format", "pillar", "hook_type", "cta_type"),
                       min_n: int = MIN_SAMPLES_PER_SEGMENT) -> list[dict[str, Any]]:
    """Mean engagement rate per (platform, dimension, value) with lift vs the platform mean."""
    out: list[dict[str, Any]] = []
    by_platform: dict[str, list[PostPerf]] = defaultdict(list)
    for p in posts:
        if p.engagement_rate is not None:
            by_platform[p.publication.platform].append(p)
    for platform, plist in by_platform.items():
        base = statistics.fmean(p.engagement_rate for p in plist)
        for dim in dims:
            groups: dict[str, list[float]] = defaultdict(list)
            for p in plist:
                value = getattr(p.publication, dim, "") or "unlabelled"
                groups[value].append(p.engagement_rate)
            for value, rates in groups.items():
                if len(rates) < min_n:
                    continue
                mean = statistics.fmean(rates)
                out.append({"platform": platform, "dimension": dim, "value": value, "n": len(rates),
                            "mean_engagement_rate": round(mean, 5),
                            "lift_vs_platform": round(mean / base - 1, 3) if base else None})
    out.sort(key=lambda r: (r["platform"], r["dimension"], -(r["lift_vs_platform"] or 0)))
    return out


def best_times(posts: list[PostPerf], platform: str, tz: str, min_total: int, top: int = 3) -> dict[str, Any]:
    """Best weekday/hour slots from CELSIUM's own posts. Returns basis='insufficient_data' below min_total."""
    plist = [p for p in posts if p.publication.platform == platform and p.engagement_rate is not None]
    if len(plist) < min_total:
        return {"basis": "insufficient_data", "n": len(plist), "slots": []}
    zone = ZoneInfo(tz)
    slots: dict[str, list[float]] = defaultdict(list)
    for p in plist:
        local = _aware(p.publication.published_at).astimezone(zone)
        # 3-hour buckets keep samples per slot meaningful
        bucket = (local.hour // 3) * 3
        slots[f"{DAYS[local.weekday()]} {bucket:02d}:00-{bucket + 3:02d}:00"].append(p.engagement_rate)
    ranked = sorted(((k, statistics.fmean(v), len(v)) for k, v in slots.items() if len(v) >= 2),
                    key=lambda x: x[1], reverse=True)
    return {"basis": "celsium_history", "n": len(plist), "timezone": tz,
            "slots": [{"slot": k, "mean_engagement_rate": round(m, 5), "n": n} for k, m, n in ranked[:top]]}


def account_summary(session: Session, start: date, end: date) -> dict[str, Any]:
    """Follower growth, reach and impressions per platform between two dates (inclusive)."""
    rows = list(session.scalars(select(AccountMetric).where(AccountMetric.day >= start, AccountMetric.day <= end)
                                .order_by(AccountMetric.day)))
    out: dict[str, Any] = {}
    by_platform: dict[str, list[AccountMetric]] = defaultdict(list)
    for r in rows:
        by_platform[r.platform].append(r)
    for platform, rs in by_platform.items():
        followers = [r.followers for r in rs if r.followers is not None]
        out[platform] = {
            "followers_start": followers[0] if followers else None,
            "followers_end": followers[-1] if followers else None,
            "follower_growth": (followers[-1] - followers[0]) if len(followers) >= 2 else None,
            "impressions": sum(r.impressions for r in rs if r.impressions is not None) if any(r.impressions is not None for r in rs) else None,
            "reach": sum(r.reach for r in rs if r.reach is not None) if any(r.reach is not None for r in rs) else None,
            "days_with_data": len(rs),
            "sources": sorted({r.source for r in rs}),
        }
    return out


def engagement_summary(posts: list[PostPerf]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    by_platform: dict[str, list[PostPerf]] = defaultdict(list)
    for p in posts:
        by_platform[p.publication.platform].append(p)
    for platform, plist in by_platform.items():
        reach = sum(p.reach or 0 for p in plist)
        eng = sum(p.engagements for p in plist)
        out[platform] = {"posts": len(plist), "engagements": eng, "reach_sum": reach,
                         "engagement_rate": round(eng / reach, 5) if reach else None}
    return out


def traffic_and_leads(session: Session, start: date, end: date) -> dict[str, Any]:
    traffic = list(session.scalars(select(WebsiteTraffic).where(WebsiteTraffic.day >= start, WebsiteTraffic.day <= end)))
    t_end = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    t_start = datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc)
    leads = list(session.scalars(select(Lead).where(Lead.received_at >= t_start, Lead.received_at < t_end)))
    social = [t for t in traffic if "social" in t.channel.lower()]
    return {
        "website_sessions_total": sum(t.sessions for t in traffic) if traffic else None,
        "website_sessions_social": sum(t.sessions for t in social) if traffic else None,
        "website_conversions_social": sum(t.conversions for t in social) if traffic else None,
        "traffic_sources": sorted({t.source for t in traffic}),
        "leads_total": len(leads),
        "leads_qualified": sum(1 for lead in leads if lead.qualified),
        "leads_by_platform": _count(lead.platform or "unknown" for lead in leads),
        "leads_by_segment": _count(lead.segment or "unknown" for lead in leads),
        "lead_sources": sorted({lead.source for lead in leads}),
    }


def _count(values: Any) -> dict[str, int]:
    out: dict[str, int] = defaultdict(int)
    for v in values:
        out[v] += 1
    return dict(out)
