# CELSIUM Social Media Growth Agent

An autonomous, continuously improving social media growth system for
[CELSIUM Wellness](https://celsiumwellness.com): premium Scandinavian saunas and bespoke wellness
architecture. It plans, drafts and analyses content for Instagram, Facebook, LinkedIn, Pinterest, TikTok
and YouTube. It monitors KLAFS, Saunum, Alpha Wellness Sensations, Auroom, Iglucraft, Finnmark Sauna and
emerging brands, and learns from real performance data. Every public action waits for a human.

**Status (2026-11-30):** working MVP. All code paths are tested (69 tests, PostgreSQL). Public-web and
competitor monitoring run live. Every platform integration is implemented and probed, but **none are
connected yet** because no credentials have been provided. See [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

## What it does

| Every day (06:40, Europe/Vilnius) | Every Monday (07:20) |
|---|---|
| 1. Collect metrics from connected platform APIs (+ every 6 h) | Follower growth, reach, impressions per platform (vs previous week) |
| 2. Review previous publications (success / underperformer, by format, pillar, hook, CTA) | Engagement rate, website traffic from social (GA4), qualified leads |
| 3. Identify industry trends (web search, source URLs required) | Best and worst publications |
| 4. Monitor competitors (public sites + official APIs, change detection) | Competitor developments and trends |
| 5. Content recommendations (Content Strategist) | Predicted vs actual performance |
| 6. Platform-specific drafts (Creative Director → Copywriter → SEO/Hashtags → Brand QC) | Experiment results; recommended experiments |
| 7. Recommended publishing times (own history, else labelled baseline) | Next week's content plan |
| 8. Improvement opportunities, A/B tests, instruction improvements | Strategy improvements; validation of instruction candidates |
| 9. Executive summary → dashboard + Slack | Pending approvals |

## The ten agents
Social Media Analyst · Competitor Intelligence · Content Strategist · Creative Director · Copywriter ·
SEO & Hashtag Specialist · Performance Analyst · Growth Optimizer · Brand Quality Controller ·
Publishing Manager. Nine use Claude (`claude-opus-5-5`, structured outputs). The Publishing Manager is
deterministic on purpose. Each role's instructions live in `prompts/agents/` and are versioned in the
database. They are also exported as Claude Code subagents in `.claude/agents/`.

## Safety model
- **Human approval** (dashboard or CLI) for publishing, paid ads, customer replies, strategy changes,
  instruction changes, brand-rule changes, new competitors. Each approval is bound to a hash of the exact
  content, so any edit after approval invalidates it. Paid ads have no code path at all.
- **Never fabricated:** every metric stores its source. Missing integrations show as "no data". Competitor
  and trend claims must cite a URL that was actually collected, otherwise they are dropped in code.
- **Brand protection:** deterministic rules (claims registry, banned promotional, health and
  certification language, emoji, hashtag and length limits) run before the LLM Brand Quality Controller.
  Brand rules sit in a protected CORE prompt that the learning loop cannot edit.

## Continuous improvement
Stores every post and metric snapshot → labels successes and failures → finds which formats, pillars,
hooks and CTAs lift engagement → compares predictions (transparent statistical baseline) with actuals →
proposes A/B tests (two-proportion z-test) → learns from approvals, rejections and reviewer edits →
detects recurring mistakes → proposes instruction changes → **validates candidates against golden cases**
→ human approval → activation, with full version history and one-click rollback.

## Quick start (local)
```bash
cp .env.example .env                      # fill in what you have; everything is optional
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/celsium init-db                 # needs PostgreSQL at DATABASE_URL
.venv/bin/celsium integrations            # shows exactly what is connected / missing
.venv/bin/celsium daily --no-slack
.venv/bin/celsium dashboard               # http://localhost:8000  (DASHBOARD_USER / DASHBOARD_PASSWORD)
```
Docker: `docker compose up -d --build` (db, migrate, dashboard, scheduler). See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Documentation
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): components, data model, learning loop, design decisions
- [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md): validation results, missing credentials, required platform permissions
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): Docker, configuration, operations, backups
- [docs/BRAND_AUDIT.md](docs/BRAND_AUDIT.md): website audit behind `config/brand.yaml`
- [docs/HF_EVALUATION.md](docs/HF_EVALUATION.md): Hugging Face models evaluated and what was adopted
- [CLAUDE.md](CLAUDE.md): rules and conventions for working on the codebase
