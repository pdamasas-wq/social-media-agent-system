"""Workflow step recording with per-step savepoints so one failure never aborts the whole run."""
from __future__ import annotations

import logging
import time
import traceback
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from celsium_agent.db.models import WorkflowRun

log = logging.getLogger(__name__)


class WorkflowRecorder:
    def __init__(self, session: Session, kind: str):
        self.session = session
        self.run = WorkflowRun(kind=kind, status="running", steps=[])
        session.add(self.run)
        session.commit()
        self.failures = 0

    def step(self, name: str, fn: Callable[[], Any], detail: Callable[[Any], str] | None = None) -> Any:
        t0 = time.monotonic()
        nested = self.session.begin_nested()
        try:
            result = fn()
            nested.commit()
            status, text = "ok", (detail(result) if detail else "")
        except Exception as exc:  # recorded, never swallowed silently
            nested.rollback()
            self.failures += 1
            result, status, text = None, "failed", f"{type(exc).__name__}: {exc}"
            log.error("step %s failed: %s\n%s", name, exc, traceback.format_exc())
        entry = {"name": name, "status": status, "detail": text[:1000], "duration_ms": int((time.monotonic() - t0) * 1000)}
        self.run.steps = [*self.run.steps, entry]
        self.session.commit()
        log.info("step %-28s %s %s", name, status, text[:160])
        return result

    def note(self, name: str, status: str, detail: str) -> None:
        self.run.steps = [*self.run.steps, {"name": name, "status": status, "detail": detail[:1000], "duration_ms": 0}]
        self.session.commit()

    def finish(self) -> WorkflowRun:
        self.run.finished_at = datetime.now(timezone.utc)
        degraded = any(s["status"] in ("skipped", "degraded") for s in self.run.steps)
        self.run.status = "failed" if self.failures and self.failures == len(self.run.steps) else \
            "partial" if self.failures or degraded else "succeeded"
        self.session.commit()
        return self.run
