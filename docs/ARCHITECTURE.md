# Architecture

## Overview
```
                  ┌──────────── scheduler (APScheduler) ────────────┐
                  │ collect /6h · daily 06:40 · weekly Mon 07:20     │
                  └───────────────┬─────────────────────────────────┘
                                  ▼
 Official APIs ──► integrations ─► ingest ─► PostgreSQL ◄── learning (performance, predictions,
 (Meta, LinkedIn,                    (source on every row)        experiments, mistakes, instructions)
  Pinterest, TikTok,                         ▲    │
  YouTube, GA4)                              │    ▼
 Public web ──► competitor monitor ──────────┘  workflows/daily|weekly ──► agents (Claude, structured)
                                                     │                        ▲ CORE (protected) +
                                                     ▼                        │ versioned instructions
                                     governance: brand rules → approvals ◄────┘
                                                     │
                     dashboard (FastAPI) · CLI · Slack · MCP server ◄── humans decide; publishing_manager executes
```

## Why a code-orchestrated workflow (not a free-roaming agent)
The daily and weekly processes are fixed, auditable sequences with hard gates (brand rules, approvals,
provenance checks). Python orchestrates. Claude is called for judgement tasks only (analysis,
strategy, creative, copy, QC, interpretation), always with a strict JSON schema (`output_config.format`).
The result is predictable cost and testable behaviour, and the model never controls a side effect. The
Publishing Manager is deliberately deterministic.

Claude call defaults (`llm/client.py`): model `claude-opus-5-5`, adaptive thinking, `effort` from
`CLAUDE_EFFORT` (default `medium`), server-side refusal fallback (`fallbacks: "default"`), the
system prompt cached with `cache_control`, monthly budget cap, every call costed into `llm_usage` and `agent_runs`.

## Agents
| Agent | Input | Output | Guard in code |
|---|---|---|---|
| Social Media Analyst | posts + labels, segment analysis | findings with evidence | runs only when data exists |
| Competitor Intelligence | snapshots, change events, web search | developments, trends | drops items whose URL wasn't collected or returned by search |
| Content Strategist | analysis, trends, competitors, weights, experiments | ideas | unknown pillars dropped; invalid experiment ids cleared |
| Creative Director | ideas | visual briefs | no AI renders presented as real (prompt + QC) |
| Copywriter | ideas, briefs, feedback, mistakes | drafts | hook and CTA types validated |
| SEO & Hashtag Specialist | ideas, captions | hashtags, keywords | normalised, deduped, capped per platform |
| Brand Quality Controller | drafts + deterministic issues | pass / revise / reject | a revision is applied only if it passes the deterministic rules |
| Performance Analyst | computed KPIs | narrative | no numbers outside the input |
| Growth Optimizer | segments, predictions, experiments, mistakes, edits | opportunities, A/B tests, instruction proposals, strategy changes | everything goes through approvals and the instruction guard |
| Publishing Manager (deterministic) | approved items | timing, UTM, approval requests, publish or hand-off | `require_approval` on the exact payload hash |

## Data model (PostgreSQL, Alembic migrations)
`publications` + `publication_metrics` (time series) · `account_metrics` (daily, per source) ·
`content_items` (drafts with labels, brand issues, prediction, timing, instruction versions) ·
`approvals` · `feedback` · `experiments` · `agent_instructions` (versions) · `agent_runs` · `llm_usage` ·
`workflow_runs` (steps) · `reports` · `competitor_snapshots` / `competitor_events` · `trends` ·
`website_traffic` · `leads` · `integration_status`.

## Learning loop
1. **Store:** each collection adds a metric snapshot. Approved drafts are linked to platform posts (exact
   caption match) and inherit their labels: pillar, hook type, CTA type, market.
2. **Classify:** quartiles within each platform (needs at least 4 posts; otherwise `insufficient_data`).
3. **Explain:** mean engagement rate and lift per format, pillar, hook type and CTA type (segments need n ≥ 3).
4. **Predict:** median of comparable posts (platform/format/pillar → platform/format → platform, n ≥ 5).
   Predicted vs actual is tracked (MAE, bias).
5. **Experiment:** one-variable A/B tests. Approval needed. Alternate assignment; two-proportion z-test,
   α = 0.05; minimum posts per arm.
6. **Learn from humans:** approvals, rejections with reason codes, and edits (word-level diff) become
   `feedback`. Recurring codes (≥ 3 in 30 days) and edit patterns feed the Copywriter and Growth Optimizer.
7. **Improve instructions:** the Growth Optimizer proposes text to add. The guard rejects anything touching
   approvals, publishing, brand rules or data fabrication. The weekly job validates up to 2 candidates
   against `evals/golden_ideas.yaml` (candidate must match or beat the active version on brand score,
   blocking issues and valid outputs). A passing candidate goes to an `instruction_change` approval.
   Approving it activates the version. Rollback restores any previously active version and is recorded.
8. **Protect:** brand rules and permissions are outside the loop (`agents/core.py`, `governance/protected.py`).

## Failure handling
- Each workflow step runs in a DB savepoint (`WorkflowRecorder`). Failures are recorded with the error and
  the run is marked `partial`.
- HTTP retries with backoff on 429/5xx. Per-metric failures become warnings, never guessed values.
- A missing Claude key, the budget cap or a refusal mark the agent run `skipped` or `refused`. The report
  says so and data collection continues.
- Logs are human-readable or JSON (`LOG_JSON=1`), with token redaction.

## Interfaces
- **Dashboard** (`celsium dashboard`): overview and KPIs, approvals (with inline caption editing and reason
  codes), content, performance, competitors, experiments, agent instructions (history, validation,
  rollback), reports, and manual run triggers.
- **CLI** (`celsium …`): every operation, including approvals and rollback.
- **Slack:** daily and weekly summaries with a dashboard link (internal only).
- **MCP server** (`celsium mcp`, registered in `.mcp.json`): read tools plus brand check, feedback and
  experiment proposals for Claude Code and Claude Desktop. Approving, publishing and rollback are
  deliberately not exposed.
- **Claude Code subagents** (`.claude/agents/*.md`): generated from `prompts/agents/`.
