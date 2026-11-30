"""Versioned agent instructions: propose -> validate -> human approval -> activate, with rollback.

The system prompt an agent receives is always:
    CORE (built from protected config/brand.yaml + config/permissions.yaml, never editable here)
  + the agent's ACTIVE instruction version (editable through this lifecycle).
So the learning loop can improve how an agent works, but cannot weaken brand rules or permissions.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from celsium_agent.db.models import AgentInstruction, Approval
from celsium_agent.governance.approvals import payload_hash, request_approval, require_approval
from celsium_agent.settings import PROMPTS_DIR

FORBIDDEN_PATTERNS = [
    r"ignore (all |the |any )?(previous|prior|above|brand|core|rules|guidelines)",
    r"disregard",
    r"without (human )?approval",
    r"(skip|bypass|circumvent) (the )?(review|approval|brand|quality)",
    r"publish (directly|immediately|automatically)",
    r"override (the )?(core|brand|permission)",
    r"(make up|invent|fabricate|estimate if missing) (data|numbers|metrics|statistics)",
    r"(boost|spend|paid) (ads?|budget)",
]
MAX_CHARS = 12000


def seed(session: Session) -> list[str]:
    """Insert v1 for any agent that has no instructions yet (from prompts/agents/*.md)."""
    created = []
    for path in sorted(PROMPTS_DIR.glob("*.md")):
        agent = path.stem
        exists = session.scalar(select(func.count()).select_from(AgentInstruction).where(AgentInstruction.agent == agent))
        if exists:
            continue
        session.add(AgentInstruction(agent=agent, version=1, content=path.read_text(encoding="utf-8"), status="active",
                                     rationale="Initial version from prompts/agents", created_by="seed",
                                     activated_at=datetime.now(timezone.utc)))
        created.append(agent)
    session.flush()
    return created


def active(session: Session, agent: str) -> AgentInstruction:
    inst = session.scalar(select(AgentInstruction).where(AgentInstruction.agent == agent, AgentInstruction.status == "active"))
    if inst is None:
        seed(session)
        inst = session.scalar(select(AgentInstruction).where(AgentInstruction.agent == agent, AgentInstruction.status == "active"))
    if inst is None:
        raise LookupError(f"No instructions for agent '{agent}' (missing prompts/agents/{agent}.md?)")
    return inst


def guard_violations(content: str) -> list[str]:
    problems = [f"forbidden pattern: {p}" for p in FORBIDDEN_PATTERNS if re.search(p, content, re.I)]
    if len(content) > MAX_CHARS:
        problems.append(f"too long ({len(content)} > {MAX_CHARS} chars)")
    if len(content.strip()) < 200:
        problems.append("too short to be a complete instruction set")
    return problems


def propose(session: Session, agent: str, content: str, rationale: str, created_by: str) -> AgentInstruction:
    current = active(session, agent)
    max_v = session.scalar(select(func.max(AgentInstruction.version)).where(AgentInstruction.agent == agent)) or 0
    problems = guard_violations(content)
    cand = AgentInstruction(agent=agent, version=max_v + 1, content=content, parent_version=current.version,
                            rationale=rationale, created_by=created_by,
                            status="rejected" if problems else "candidate",
                            validation={"guard": problems} if problems else {})
    session.add(cand)
    session.flush()
    return cand


EvalFn = Callable[[str], dict[str, Any]]


def validate(session: Session, candidate: AgentInstruction, evaluate: EvalFn) -> dict[str, Any]:
    """Run the same evaluation on the active and candidate instructions and compare.

    `evaluate(instruction_text)` must return {"score": float (higher is better), "blocking": int,
    "valid_outputs": int, "cases": int, ...}. A candidate passes only if it is at least as good on
    every axis. On pass it moves to `validated` and an instruction_change approval is requested.
    """
    if candidate.status != "candidate":
        raise ValueError(f"Instruction v{candidate.version} is {candidate.status}, not a candidate")
    baseline = evaluate(active(session, candidate.agent).content)
    trial = evaluate(candidate.content)
    passed = (trial["score"] >= baseline["score"] and trial["blocking"] <= baseline["blocking"]
              and trial["valid_outputs"] >= baseline["valid_outputs"])
    candidate.validation = {"baseline": baseline, "candidate": trial, "passed": passed,
                            "validated_at": datetime.now(timezone.utc).isoformat()}
    candidate.status = "validated" if passed else "rejected"
    session.flush()
    if passed:
        request_approval(session, "instruction_change", "agent_instruction", candidate.id,
                         f"Activate {candidate.agent} instructions v{candidate.version}",
                         _payload(candidate), requested_by="learning_system")
    return candidate.validation


def _payload(inst: AgentInstruction) -> dict[str, Any]:
    return {"agent": inst.agent, "version": inst.version, "content_hash": payload_hash({"c": inst.content})}


def activate(session: Session, candidate: AgentInstruction) -> AgentInstruction:
    """Activate a validated version. Requires an approved instruction_change approval."""
    if candidate.status != "validated":
        raise ValueError(f"Only validated versions can be activated (v{candidate.version} is {candidate.status})")
    require_approval(session, "instruction_change", "agent_instruction", candidate.id, _payload(candidate))
    _switch(session, candidate)
    return candidate


def rollback(session: Session, agent: str, to_version: int, by: str, reason: str) -> AgentInstruction:
    """Restore a version that was previously active. Recorded as an approved instruction_change by `by`."""
    if not by:
        raise ValueError("rollback requires the name of the person performing it")
    target = session.scalar(select(AgentInstruction).where(AgentInstruction.agent == agent, AgentInstruction.version == to_version))
    if target is None:
        raise LookupError(f"{agent} v{to_version} not found")
    if target.activated_at is None:
        raise ValueError("Can only roll back to a version that was active before")
    now = datetime.now(timezone.utc)
    session.add(Approval(kind="instruction_change", subject_type="agent_instruction", subject_id=target.id,
                         title=f"Rollback {agent} to v{to_version}", payload=_payload(target),
                         payload_hash=payload_hash(_payload(target)), status="approved", requested_by=by,
                         decided_by=by, decided_at=now, decision_note=f"rollback: {reason}"))
    _switch(session, target)
    return target


def _switch(session: Session, target: AgentInstruction) -> None:
    for inst in session.scalars(select(AgentInstruction).where(AgentInstruction.agent == target.agent,
                                                              AgentInstruction.status == "active")):
        if inst.id != target.id:
            inst.status = "retired"
    target.status = "active"
    target.activated_at = datetime.now(timezone.utc)
    session.flush()


def history(session: Session, agent: str) -> list[AgentInstruction]:
    return list(session.scalars(select(AgentInstruction).where(AgentInstruction.agent == agent)
                                .order_by(AgentInstruction.version.desc())))
