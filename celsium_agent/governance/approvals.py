"""Human approval gates.

Rules (from config/permissions.yaml):
- Actions in `requires_human_approval` need an approved Approval whose payload hash matches the exact
  payload being executed. Any edit after approval changes the hash and invalidates the approval.
- Actions in `never_automated` are refused by code regardless of approvals.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from celsium_agent import settings as cfg
from celsium_agent.db.models import Approval, ContentItem, Feedback


class ApprovalRequired(PermissionError):
    pass


class ForbiddenAction(PermissionError):
    pass


def payload_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def content_payload(item: ContentItem) -> dict[str, Any]:
    """The exact fields that will be published. Approval binds to these."""
    return {
        "platform": item.platform,
        "format": item.format,
        "title": item.title,
        "caption": item.caption,
        "hashtags": list(item.hashtags or []),
        "link_url": item.link_url,
        "media_urls": list(item.media_urls or []),
        "alt_text": item.alt_text,
    }


def _known_kind(kind: str) -> None:
    perms = cfg.permissions()
    if kind not in perms.get("requires_human_approval", []):
        raise ValueError(f"Unknown approval kind '{kind}'")


def request_approval(
    session: Session,
    kind: str,
    subject_type: str,
    subject_id: int | None,
    title: str,
    payload: dict[str, Any],
    requested_by: str,
) -> Approval:
    _known_kind(kind)
    h = payload_hash(payload)
    existing = session.scalar(
        select(Approval).where(Approval.kind == kind, Approval.subject_type == subject_type,
                               Approval.subject_id == subject_id, Approval.payload_hash == h,
                               Approval.status == "pending")
    )
    if existing:
        return existing
    hours = cfg.permissions().get("approval_expiry_hours", 168)
    approval = Approval(
        kind=kind, subject_type=subject_type, subject_id=subject_id, title=title[:300], payload=payload,
        payload_hash=h, requested_by=requested_by, expires_at=datetime.now(timezone.utc) + timedelta(hours=hours),
    )
    session.add(approval)
    session.flush()
    return approval


def decide(
    session: Session,
    approval_id: int,
    approve: bool,
    decided_by: str,
    note: str = "",
    reason_codes: list[str] | None = None,
    edited_caption: str | None = None,
) -> Approval:
    """Record a human decision. For content, also records Feedback for the learning loop.

    If the reviewer edits the caption while approving, the edit is saved, a fresh approval is
    created for the edited payload and marked approved by the same reviewer (the human made the edit).
    """
    if not decided_by:
        raise ValueError("decided_by is required")
    approval = session.get(Approval, approval_id)
    if approval is None:
        raise LookupError(f"Approval {approval_id} not found")
    if approval.status != "pending":
        raise ValueError(f"Approval {approval_id} is already {approval.status}")
    now = datetime.now(timezone.utc)
    if approval.expires_at and _aware(approval.expires_at) < now:
        approval.status = "expired"
        session.flush()
        raise ValueError(f"Approval {approval_id} expired")

    approval.status = "approved" if approve else "rejected"
    approval.decided_by = decided_by
    approval.decided_at = now
    approval.decision_note = note
    approval.reason_codes = reason_codes or []

    if approval.subject_type == "content_item" and approval.subject_id:
        item = session.get(ContentItem, approval.subject_id)
        if item is not None:
            original = item.caption
            kind = "approved" if approve else "rejected"
            if approve and edited_caption is not None and edited_caption.strip() != original.strip():
                item.caption = edited_caption.strip()
                kind = "edited"
                approval.payload = content_payload(item)
                approval.payload_hash = payload_hash(approval.payload)
            item.status = "approved" if approve else "rejected"
            session.add(Feedback(
                content_item_id=item.id, agent="copywriter", kind=kind, reason_codes=reason_codes or [],
                note=note, original_text=original, edited_text=item.caption if kind == "edited" else "",
                created_by=decided_by,
            ))
    elif approval.subject_type == "experiment" and approval.subject_id:
        from celsium_agent.db.models import Experiment
        exp = session.get(Experiment, approval.subject_id)
        if exp is not None and exp.status == "proposed":
            exp.status = "approved" if approve else "cancelled"
    elif approval.subject_type == "agent_instruction" and approval.subject_id:
        from celsium_agent.db.models import AgentInstruction
        from celsium_agent.learning import instructions
        inst = session.get(AgentInstruction, approval.subject_id)
        session.flush()
        if inst is not None and inst.status == "validated":
            if approve:
                instructions.activate(session, inst)
            else:
                inst.status = "rejected"
    session.flush()
    return approval


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def require_approval(session: Session, kind: str, subject_type: str, subject_id: int | None,
                     payload: dict[str, Any]) -> Approval:
    """Raise unless an approved, unexpired approval exists for exactly this payload."""
    if kind in cfg.permissions().get("never_automated", []):
        raise ForbiddenAction(f"'{kind}' is never automated by this system")
    _known_kind(kind)
    h = payload_hash(payload)
    approval = session.scalar(
        select(Approval).where(Approval.kind == kind, Approval.subject_type == subject_type,
                               Approval.subject_id == subject_id, Approval.status == "approved",
                               Approval.payload_hash == h).order_by(Approval.decided_at.desc())
    )
    if approval is None:
        raise ApprovalRequired(f"No approved '{kind}' approval for {subject_type}#{subject_id} with this exact content")
    if approval.expires_at and _aware(approval.expires_at) < datetime.now(timezone.utc):
        raise ApprovalRequired(f"Approval #{approval.id} expired")
    return approval


def pending(session: Session, kind: str | None = None) -> list[Approval]:
    q = select(Approval).where(Approval.status == "pending").order_by(Approval.requested_at)
    if kind:
        q = q.where(Approval.kind == kind)
    return list(session.scalars(q))
