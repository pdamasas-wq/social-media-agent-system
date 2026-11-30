"""Detect unapproved edits to protected configuration (brand rules, permissions).

A baseline hash is recorded by a human with `celsium governance baseline --by NAME`, stored as an
approved `brand_rule_change` approval. Reports warn whenever the live file differs from the baseline.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from celsium_agent.db.models import Approval
from celsium_agent.settings import config_hash

PROTECTED = ("brand", "permissions")


def record_baseline(session: Session, approved_by: str) -> dict[str, str]:
    hashes = {name: config_hash(name) for name in PROTECTED}
    now = datetime.now(timezone.utc)
    session.add(Approval(
        kind="brand_rule_change", subject_type="protected_config", subject_id=None,
        title="Baseline of protected configuration", payload=hashes, payload_hash=hashes["brand"],
        status="approved", requested_by=approved_by, decided_by=approved_by, decided_at=now,
        decision_note="baseline recorded via CLI",
    ))
    session.flush()
    return hashes


def check(session: Session) -> list[str]:
    latest = session.scalar(
        select(Approval).where(Approval.subject_type == "protected_config", Approval.status == "approved")
        .order_by(Approval.decided_at.desc())
    )
    if latest is None:
        return ["No approved baseline for protected config — run `celsium governance baseline --by <name>`."]
    warnings = []
    for name in PROTECTED:
        if latest.payload.get(name) != config_hash(name):
            warnings.append(f"config/{name}.yaml changed since the approved baseline (#{latest.id}). Review and re-baseline.")
    return warnings
