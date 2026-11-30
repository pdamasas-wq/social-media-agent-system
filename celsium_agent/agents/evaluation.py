"""Offline evaluation used to validate instruction candidates before a human is asked to approve them.

Golden cases live in evals/golden_ideas.yaml (fixed content ideas). For copy-producing agents the score is
the mean deterministic brand score of the produced captions; for other agents it is schema validity.
Both active and candidate instructions run on the same cases, so the comparison is like-for-like.
"""
from __future__ import annotations

import statistics
from pathlib import Path
from typing import Any

import yaml

from celsium_agent.agents import LLM_AGENTS, AgentContext
from celsium_agent.governance.brand_rules import check_copy
from celsium_agent.settings import ROOT

GOLDEN = ROOT / "evals" / "golden_ideas.yaml"


def golden_ideas(path: Path = GOLDEN) -> list[dict[str, Any]]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["ideas"]


def make_evaluator(ctx: AgentContext, agent_name: str):
    ideas = golden_ideas()

    def evaluate(instruction_text: str) -> dict[str, Any]:
        agent = LLM_AGENTS[agent_name](ctx, instruction_override=instruction_text)
        if agent_name == "copywriter":
            outcome = agent.run({"ideas": ideas, "visual_briefs": [], "learned_feedback": []})
            if outcome.status != "ok":
                return {"score": 0.0, "blocking": 999, "valid_outputs": 0, "cases": len(ideas), "error": outcome.error}
            scores, blocking = [], 0
            for d in outcome.output.drafts:
                platform = ideas[d.idea_index]["platform"] if d.idea_index < len(ideas) else "instagram"
                chk = check_copy(d.caption, platform, title=d.title)
                scores.append(chk.score)
                blocking += len(chk.blocking)
            return {"score": round(statistics.fmean(scores), 2) if scores else 0.0, "blocking": blocking,
                    "valid_outputs": len(outcome.output.drafts), "cases": len(ideas)}
        if agent_name == "brand_quality_controller":
            # Score = agreement with deterministic rules on known-bad and known-good copy.
            cases = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))["qc_cases"]
            drafts = [{"idea_index": i, "platform": c["platform"], "caption": c["caption"], "title": "",
                       "deterministic_issues": check_copy(c["caption"], c["platform"]).as_dicts(),
                       "deterministic_blocking": not check_copy(c["caption"], c["platform"]).passed}
                      for i, c in enumerate(cases)]
            outcome = agent.run({"drafts": drafts})
            if outcome.status != "ok":
                return {"score": 0.0, "blocking": 999, "valid_outputs": 0, "cases": len(cases), "error": outcome.error}
            correct = sum(1 for r in outcome.output.reviews if r.idea_index < len(cases)
                          and (r.verdict == "pass") == cases[r.idea_index]["expected_pass"])
            return {"score": round(100 * correct / len(cases), 2), "blocking": 0,
                    "valid_outputs": len(outcome.output.reviews), "cases": len(cases)}
        outcome = agent.run({"ideas": ideas, "posts": [], "note": "evaluation run"})
        ok = outcome.status == "ok"
        return {"score": 100.0 if ok else 0.0, "blocking": 0 if ok else 1, "valid_outputs": int(ok), "cases": 1,
                "error": outcome.error}

    return evaluate
