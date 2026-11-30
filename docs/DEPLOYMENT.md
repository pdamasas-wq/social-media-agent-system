# Deployment and operations

## Requirements
Docker + Docker Compose, or Python 3.11+ with PostgreSQL 14+. 1 vCPU / 1 GB RAM is enough
(2 GB with the `embeddings` extra).

## Docker Compose (recommended)
```bash
cp .env.example .env      # set DASHBOARD_PASSWORD, POSTGRES_PASSWORD and the credentials you have
docker compose up -d --build
docker compose logs -f scheduler
```
Services: `db` (Postgres 16, volume `pgdata`), `migrate` (one-shot: `alembic upgrade head` and instruction
seed), `dashboard` (port 8000, bound to 127.0.0.1), `scheduler` (APScheduler jobs).
Optional duplicate detection: `docker compose build --build-arg EXTRAS=embeddings`.

**Expose the dashboard only behind HTTPS** (reverse proxy such as Caddy, nginx or Cloudflare Tunnel)
with a strong `DASHBOARD_PASSWORD`. It uses HTTP Basic auth and CSRF tokens; the authenticated user name
is recorded on every approval. For several reviewers, put SSO in front (e.g. oauth2-proxy) and keep Basic auth as a second factor.

One-off commands:
```bash
docker compose run --rm dashboard celsium integrations
docker compose run --rm dashboard celsium daily --no-slack
docker compose run --rm dashboard celsium approvals list
docker compose run --rm dashboard celsium governance baseline --by "Name Surname"   # once, after reviewing config/
```

## Configuration
- **Secrets:** environment only (`.env`, or your platform's secret manager). Never commit `.env`.
- **Behaviour:** `config/*.yaml`, version-controlled. `brand.yaml` and `permissions.yaml` are protected.
  Change them through a reviewed git commit, then re-run `celsium governance baseline --by NAME`.
- **Strategy:** `config/strategy.yaml` (pillars, cadence, audiences). Changing it is a strategy change and
  should go through the same review.
- **Schedule:** `celsium_agent/scheduler.py` (timezone `TIMEZONE`, default Europe/Vilnius).
- **Cost control:** `LLM_MONTHLY_BUDGET_USD`, `CLAUDE_EFFORT`, `ideas_per_day` in `strategy.yaml`.

## First-week checklist
1. Fill in `.env` with the Claude key and Slack; run `celsium integrations`.
2. Review `config/brand.yaml` (from the website audit, see `docs/BRAND_AUDIT.md`). Record the baseline.
3. Verify Auroom's domain and the competitors' Instagram handles and YouTube channel IDs in `config/competitors.yaml`.
4. Connect Meta and LinkedIn first (largest B2C and B2B reach), then Pinterest, YouTube, TikTok and GA4.
   Run `celsium collect --days 90` once to backfill history.
5. Review daily drafts in the dashboard. Use reason codes when rejecting or editing, because that is what the system learns from.
6. After about 4 weeks of data, approve the first A/B tests proposed by the Growth Optimizer.

## Operations
- **Health:** `GET /healthz`; container HEALTHCHECK; `workflow_runs` rows (status `partial` or `failed`,
  with per-step errors) are visible on the dashboard overview.
- **Logs:** stdout. Set `LOG_JSON=1` for log shipping. Tokens are redacted.
- **Backups:** `docker compose exec db pg_dump -U celsium celsium | gzip > backup-$(date +%F).sql.gz`,
  daily, kept off-host. The database is the system's memory (history, feedback, instruction versions).
- **Migrations:** after model changes, `alembic revision --autogenerate -m "…"`, review the file, commit.
  The `migrate` service applies it on deploy.
- **Rollback of agent behaviour:** dashboard → Agent instructions → "Roll back to vN", or
  `celsium instructions rollback <agent> --version N --by NAME --reason "…"`.
- **Token rotation:** Meta long-lived tokens (~60 days unless system-user tokens), LinkedIn (60 days).
  An expired token shows `auth_failed` in the daily integration check.

## Building inside a proxied sandbox (Claude Code cloud sessions only)
The cloud sandbox intercepts TLS with its own CA, which containers don't trust. Build with host
networking and inject the CA through a separate build context, leaving the production Dockerfile unchanged:
```bash
mkdir -p /tmp/ccr && cp /root/.ccr/ca-bundle.crt /tmp/ccr/ca.crt
sed '/^FROM/a COPY --from=ccr ca.crt /etc/ssl/ccr-ca.crt\nENV PIP_CERT=/etc/ssl/ccr-ca.crt SSL_CERT_FILE=/etc/ssl/ccr-ca.crt' Dockerfile > /tmp/Dockerfile.ccr
docker build --network host --build-context ccr=/tmp/ccr -f /tmp/Dockerfile.ccr --build-arg HTTPS_PROXY=$HTTPS_PROXY -t celsium-agent:dev .
```
