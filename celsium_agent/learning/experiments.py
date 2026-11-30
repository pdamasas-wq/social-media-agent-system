"""A/B experiments: proposal, assignment and statistical evaluation (two-proportion z-test)."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from celsium_agent.db.models import ContentItem, Experiment, Publication
from celsium_agent.governance.approvals import request_approval

ALLOWED_VARIABLES = {"hook_type", "cta_type", "format", "posting_time", "caption_length", "visual_style", "hashtag_set", "language"}


def two_proportion_z(success_a: int, n_a: int, success_b: int, n_b: int) -> tuple[float, float]:
    """Return (z, two-sided p). Engagements are successes, reach is trials."""
    if min(n_a, n_b) == 0:
        return 0.0, 1.0
    p_a, p_b = success_a / n_a, success_b / n_b
    pooled = (success_a + success_b) / (n_a + n_b)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n_a + 1 / n_b))
    if se == 0:
        return 0.0, 1.0
    z = (p_b - p_a) / se
    return z, math.erfc(abs(z) / math.sqrt(2))


def propose(session: Session, name: str, hypothesis: str, platform: str, variable: str,
            variants: dict[str, str], proposed_by: str = "growth_optimizer", min_posts: int = 4) -> Experiment:
    if variable not in ALLOWED_VARIABLES:
        raise ValueError(f"Unsupported experiment variable '{variable}'")
    if set(variants) != {"A", "B"}:
        raise ValueError("Experiments need exactly variants A and B")
    exp = Experiment(name=name[:200], hypothesis=hypothesis, platform=platform, variable=variable,
                     variants=variants, min_posts_per_variant=min_posts, proposed_by=proposed_by)
    session.add(exp)
    session.flush()
    request_approval(session, "strategy_change", "experiment", exp.id, f"A/B test: {exp.name}",
                     {"experiment_id": exp.id, "variable": variable, "variants": variants, "platform": platform},
                     requested_by=proposed_by)
    return exp


def evaluate(session: Session, exp: Experiment, alpha: float = 0.05) -> dict[str, Any]:
    rows = session.execute(
        select(ContentItem.variant, Publication)
        .join(Publication, Publication.content_item_id == ContentItem.id)
        .where(ContentItem.experiment_id == exp.id)
    ).all()
    agg = {"A": {"posts": 0, "engagements": 0, "reach": 0}, "B": {"posts": 0, "engagements": 0, "reach": 0}}
    for variant, pub in rows:
        if variant not in agg or not pub.snapshots:
            continue
        snap = pub.snapshots[-1]
        denom = snap.reach or snap.impressions or 0
        if not denom:
            continue
        agg[variant]["posts"] += 1
        agg[variant]["engagements"] += snap.engagements
        agg[variant]["reach"] += denom
    ready = all(v["posts"] >= exp.min_posts_per_variant for v in agg.values())
    result: dict[str, Any] = {"variants": agg, "ready": ready, "evaluated_at": datetime.now(timezone.utc).isoformat()}
    if ready:
        z, p = two_proportion_z(agg["A"]["engagements"], agg["A"]["reach"], agg["B"]["engagements"], agg["B"]["reach"])
        rate = {k: v["engagements"] / v["reach"] for k, v in agg.items()}
        result.update({"z": round(z, 3), "p_value": round(p, 4), "rates": {k: round(v, 5) for k, v in rate.items()},
                       "winner": (max(rate, key=rate.get) if p < alpha else None),
                       "conclusion": "significant" if p < alpha else "no significant difference"})
        exp.status = "completed"
        exp.concluded_at = datetime.now(timezone.utc)
    exp.result = result
    session.flush()
    return result


def next_variant(session: Session, exp: Experiment) -> str:
    """Alternate assignment so both arms fill evenly."""
    counts = {"A": 0, "B": 0}
    for (variant,) in session.execute(select(ContentItem.variant).where(ContentItem.experiment_id == exp.id)):
        if variant in counts:
            counts[variant] += 1
    return "A" if counts["A"] <= counts["B"] else "B"


def running(session: Session, platform: str | None = None) -> list[Experiment]:
    q = select(Experiment).where(Experiment.status.in_(["approved", "running"]))
    if platform:
        q = q.where(Experiment.platform == platform)
    return list(session.scalars(q))
