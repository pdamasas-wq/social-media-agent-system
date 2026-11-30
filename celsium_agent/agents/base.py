"""Base class for LLM-backed agents."""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from pydantic import BaseModel
from sqlalchemy.orm import Session

from celsium_agent.agents.core import system_prompt
from celsium_agent.db.models import AgentRun
from celsium_agent.learning import instructions
from celsium_agent.llm import LLMClient, LLMOutputError, LLMRefused, LLMUnavailable

log = logging.getLogger(__name__)
OutT = TypeVar("OutT", bound=BaseModel)


@dataclass
class AgentContext:
    session: Session
    llm: LLMClient
    workflow_run_id: int | None = None


@dataclass
class AgentOutcome(Generic[OutT]):
    agent: str
    status: str  # ok | skipped | error | refused
    output: OutT | None = None
    error: str = ""
    stub: bool = False
    instruction_version: int | None = None


class Agent(Generic[OutT]):
    name: str = "agent"
    output_schema: type[BaseModel]
    max_tokens: int = 16000

    def __init__(self, ctx: AgentContext, instruction_override: str | None = None):
        self.ctx = ctx
        self.instruction_override = instruction_override

    def instructions(self) -> tuple[str, int | None]:
        if self.instruction_override is not None:
            return self.instruction_override, None
        inst = instructions.active(self.ctx.session, self.name)
        return inst.content, inst.version

    def build_user_message(self, payload: dict[str, Any]) -> str:
        return ("Task input (JSON). Use only this data plus the brand context.\n"
                + json.dumps(payload, ensure_ascii=False, default=str, indent=1))

    def stub(self, payload: dict[str, Any]) -> OutT:
        raise NotImplementedError

    def postprocess(self, output: OutT, payload: dict[str, Any]) -> OutT:
        return output

    def run(self, payload: dict[str, Any]) -> AgentOutcome[OutT]:
        text, version = self.instructions()
        t0 = time.monotonic()
        run = AgentRun(workflow_run_id=self.ctx.workflow_run_id, agent=self.name, instruction_version=version, status="ok")
        try:
            result = self.ctx.llm.structured(self.name, system_prompt(text), self.build_user_message(payload),
                                             self.output_schema, stub=lambda: self.stub(payload), max_tokens=self.max_tokens)
            output = self.postprocess(result.output, payload)
            run.model, run.input_tokens, run.output_tokens, run.cost_usd = result.model, result.input_tokens, \
                result.output_tokens, result.cost_usd
            run.output = output.model_dump(mode="json")
            outcome = AgentOutcome(self.name, "ok", output, stub=result.stub, instruction_version=version)
        except LLMUnavailable as exc:
            run.status, run.error = "skipped", str(exc)
            outcome = AgentOutcome(self.name, "skipped", error=str(exc), instruction_version=version)
        except LLMRefused as exc:
            run.status, run.error = "refused", str(exc)
            outcome = AgentOutcome(self.name, "refused", error=str(exc), instruction_version=version)
        except LLMOutputError as exc:
            run.status, run.error = "error", str(exc)
            outcome = AgentOutcome(self.name, "error", error=str(exc), instruction_version=version)
        run.duration_ms = int((time.monotonic() - t0) * 1000)
        self.ctx.session.add(run)
        self.ctx.session.flush()
        if outcome.status != "ok":
            log.warning("agent %s %s: %s", self.name, outcome.status, outcome.error)
        return outcome
