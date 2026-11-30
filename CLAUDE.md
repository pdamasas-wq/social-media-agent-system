# CLAUDE.md — CELSIUM Social Media Growth Agent

Guidance for Claude Code (and humans) working in this repository.

## What this is
A Python service that runs CELSIUM Wellness's organic social media growth loop: collect real metrics →
analyse → monitor competitors and trends → plan → draft → brand-check → **human approval** → publish →
learn. Ten specialised agents, PostgreSQL memory, a scheduler, a dashboard, Slack, and an MCP server.
`legacy/` holds an earlier, unrelated prototype; leave it alone.

## Non-negotiable rules (also enforced in code)
1. **Never fabricate analytics or competitor data.** Missing data is reported as missing. Every metric row
   stores its `source`. Competitor/trend items need a source URL that was actually collected
   (`CompetitorIntelligence.postprocess`, `research_trends`).
2. **Human approval** for public publishing, paid ads, customer replies, significant strategy changes,
   instruction changes, brand-rule changes, adding competitors — `config/permissions.yaml`, enforced by
   `governance/approvals.require_approval` (approval is bound to a SHA-256 of the exact payload).
   Paid ads, deleting posts and account settings are `never_automated`: there is no code path.
3. **Protected files**: `config/brand.yaml` and `config/permissions.yaml`. The learning loop cannot edit
   them; `governance/protected.py` warns in every report if they drift from the approved baseline.
4. The agent system prompt = immutable CORE (`agents/core.py`, built from protected config) + the agent's
   active, versioned instructions. Do not move brand rules into editable instructions.
5. Secrets only via environment variables (`.env`, git-ignored). Never log tokens (`logging_setup.RedactingFilter`).

## Layout
```
celsium_agent/
  settings.py          env settings + YAML config loaders (ROOT = CELSIUM_HOME | checkout | cwd)
  llm/client.py        Claude API wrapper: structured outputs, refusal fallback, caching, cost + budget cap, stub mode
  agents/              core.py (CORE prompt), base.py, schemas.py, roles.py (9 LLM agents),
                       publishing_manager.py (deterministic), evaluation.py (instruction validation)
  governance/          brand_rules.py (deterministic checks), approvals.py, protected.py
  learning/            performance.py, predictions.py, experiments.py, mistakes.py, instructions.py
  integrations/        meta, linkedin, pinterest, tiktok, google (YouTube + GA4), slack, web (public sites),
                       huggingface (optional local embeddings), anthropic_api (connectivity)
  workflows/           daily.py, weekly.py, competitors.py, common.py, runner.py (per-step savepoints)
  dashboard/           FastAPI app + Jinja templates (Basic auth + CSRF)
  ingest.py, scheduler.py, cli.py, mcp_server.py, subagents.py
config/                brand.yaml*, permissions.yaml*, platforms.yaml, markets.yaml, competitors.yaml, strategy.yaml (*protected)
prompts/agents/        v1 instructions per agent (seeded into DB; source of .claude/agents/*)
migrations/            Alembic
evals/                 golden cases for instruction validation; HF benchmark script
tests/                 pytest (PostgreSQL test DB; HTTP + Claude mocked)
```

## Commands
```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"     # add ,embeddings for duplicate detection
.venv/bin/celsium init-db                  # alembic upgrade head + seed instructions
.venv/bin/celsium integrations             # validate every integration individually
.venv/bin/celsium daily --no-slack         # run the daily workflow now
.venv/bin/celsium weekly --no-slack
.venv/bin/celsium approvals list | approve ID --by NAME | reject ID --by NAME --reason weak_hook
.venv/bin/celsium instructions history copywriter | rollback copywriter --version 1 --by NAME --reason "..."
.venv/bin/celsium dashboard                # http://localhost:8000
.venv/bin/python -m pytest                 # TEST_DATABASE_URL defaults to local celsium_test
.venv/bin/ruff check celsium_agent tests
.venv/bin/alembic revision --autogenerate -m "..."   # after changing db/models.py
.venv/bin/celsium export-subagents         # after editing prompts/agents/*.md
```

## Conventions
- Claude model: `claude-opus-5-5` (configurable via `CLAUDE_MODEL`), adaptive thinking (default), `effort`
  from `CLAUDE_EFFORT`. Use `LLMClient.structured()` with a Pydantic schema from `agents/schemas.py`;
  never parse free text. Keep schemas free of min/max/pattern constraints (enforce limits in `postprocess`).
- New agent: add schema → class in `roles.py` with `stub()` and `postprocess()` → `prompts/agents/<name>.md`
  → register in `agents/__init__.py` → `celsium export-subagents`.
- New integration: subclass `integrations.base.Integration`, set `required` and `probe_url`, implement
  `_check_authenticated()` and `collect()`, register in `integrations/__init__.py`, add a mocked test.
- Workflow steps run inside `WorkflowRecorder.step()` so one failing step never aborts a run.
- Tests must not hit real networks or the real Claude API; use `tests/conftest.py` helpers.
- `LLM_MODE=stub` output is labelled `[STUB]`; never run stub mode against the production database.
