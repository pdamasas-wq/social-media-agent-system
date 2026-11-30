"""Recurring-mistake detection from human feedback and brand-check results."""
from __future__ import annotations

import difflib
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from celsium_agent.db.models import ContentItem, Feedback

WORD_RE = re.compile(r"[\w'’-]+", re.U)


def recurring(session: Session, days: int = 30, threshold: int = 3) -> list[dict[str, Any]]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    counter: Counter[tuple[str, str]] = Counter()
    for fb in session.scalars(select(Feedback).where(Feedback.created_at >= since, Feedback.kind.in_(["rejected", "edited"]))):
        for code in fb.reason_codes or []:
            counter[("human_feedback", code)] += 1
    for item in session.scalars(select(ContentItem).where(ContentItem.created_at >= since)):
        for issue in item.brand_issues or []:
            counter[("brand_check", issue.get("code", "unknown"))] += 1
    return [{"source": src, "code": code, "count": n, "window_days": days}
            for (src, code), n in counter.most_common() if n >= threshold]


def edit_patterns(session: Session, days: int = 60, top: int = 15) -> dict[str, list[tuple[str, int]]]:
    """Words reviewers consistently remove from or add to drafts — candidates for instruction updates."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    removed: Counter[str] = Counter()
    added: Counter[str] = Counter()
    for fb in session.scalars(select(Feedback).where(Feedback.created_at >= since, Feedback.kind == "edited")):
        a = WORD_RE.findall(fb.original_text.lower())
        b = WORD_RE.findall(fb.edited_text.lower())
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
            if op in ("delete", "replace"):
                removed.update(a[i1:i2])
            if op in ("insert", "replace"):
                added.update(b[j1:j2])
    stop = {"the", "a", "an", "and", "of", "to", "in", "for", "with", "on", "is", "your", "our"}
    return {"removed": [(w, n) for w, n in removed.most_common(top * 2) if w not in stop][:top],
            "added": [(w, n) for w, n in added.most_common(top * 2) if w not in stop][:top]}


def approval_stats(session: Session, days: int = 30) -> dict[str, Any]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    kinds = Counter(fb.kind for fb in session.scalars(select(Feedback).where(Feedback.created_at >= since)))
    total = sum(kinds.values())
    return {"total_reviewed": total, **kinds,
            "first_pass_approval_rate": round(kinds.get("approved", 0) / total, 3) if total else None}
