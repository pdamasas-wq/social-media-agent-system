# Integrations: validation results and what is missing

Validated individually on **2026-11-30** with `celsium integrations` (results are also stored in the
`integration_status` table and shown on the dashboard). With credentials missing, each integration still
sends an unauthenticated probe so a network block can be told apart from missing credentials.

| Integration | Status | Validated | What is needed |
|---|---|---|---|
| Public web (celsiumwellness.com) | ✅ **ok** | Live fetch, robots.txt honoured | — |
| Competitor websites | ✅ **ok** | Live snapshots of KLAFS (2 pages), Saunum, Alpha Wellness Sensations, Iglucraft, Finnmark (2 pages) | Auroom's official domain is unverified. Add it to `config/competitors.yaml`. |
| Hugging Face embeddings (optional) | ✅ **ok** when the extra is installed | Real model loaded locally; German draft flagged as near-duplicate of an English post (0.86) | `pip install ".[embeddings]"` |
| Claude API | ⛔ missing credentials | `api.anthropic.com` reachable (401 unauthenticated) | `ANTHROPIC_API_KEY`. Without it, data collection, monitoring and reporting run, but no agent produces content. |
| Meta (Facebook Page + Instagram) | ⛔ missing credentials | Graph API reachable (400 unauthenticated) | `META_ACCESS_TOKEN` (long-lived Page token), `META_PAGE_ID`, `META_IG_USER_ID` |
| LinkedIn Page | ⛔ missing credentials | Reachable (401) | `LINKEDIN_ACCESS_TOKEN`, `LINKEDIN_ORGANIZATION_ID` |
| Pinterest | ⛔ missing credentials | Reachable (401) | `PINTEREST_ACCESS_TOKEN`, `PINTEREST_DEFAULT_BOARD_ID` (to publish) |
| TikTok | ⛔ missing credentials | Reachable (401) | `TIKTOK_ACCESS_TOKEN` |
| YouTube | ⛔ missing credentials | Reachable (403) | `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`; optional `YOUTUBE_API_KEY` for competitor channel stats |
| Google Analytics 4 | ⛔ missing credentials | Reachable (404 on placeholder property) | `GA4_PROPERTY_ID`, `GA4_CLIENT_ID`, `GA4_CLIENT_SECRET`, `GA4_REFRESH_TOKEN` |
| Slack | ⛔ missing credentials | Reachable | `SLACK_BOT_TOKEN` + `SLACK_CHANNEL_ID`, or `SLACK_WEBHOOK_URL` |

Every collector's parsing is tested against mocked responses in each platform's documented format
(`tests/test_integrations.py`). None has run against a real CELSIUM account yet. **Run
`celsium integrations` and `celsium collect` as soon as credentials are added**, because platform metric
names change between API versions. Any metric that fails is reported as a warning and left empty, never
filled in.

## Platform permissions to request

### Meta: Facebook Page + Instagram professional account
- A Meta app (Business type) owned by CELSIUM's Business Manager, connected to the Page *Celsiumwellness*
  and the Instagram account *@celsium.wellness* (it must be a professional account linked to the Page).
- Read: `pages_show_list`, `pages_read_engagement`, `read_insights`, `instagram_basic`, `instagram_manage_insights`, `business_management`.
- Publish (after approval workflow is trusted): `pages_manage_posts`, `instagram_content_publish`.
- Advanced Access requires Meta App Review and Business Verification.
- Competitor Instagram stats use **Business Discovery** with the same token. Add the competitors'
  verified handles to `config/competitors.yaml`.
- Media publishing needs publicly reachable image or video URLs (e.g. a CDN bucket) in `media_urls`.

### LinkedIn: Company Page *celsium-wellness*
- A LinkedIn developer app verified by the Page, with access to the **Community Management API**
  (an application is required, approval is not guaranteed).
- Scopes: `r_organization_social`, `rw_organization_admin`, `w_organization_social`.
  The token holder must be a Page Super Admin or Content Admin.
- Tokens last 60 days (refresh tokens 365 days). Plan a quarterly refresh.
- Automated publishing covers text and article-link posts. Image and document posts are prepared as a manual hand-off.

### Pinterest: *CelsiumWellness*
- Business account plus a Pinterest developer app with Standard access.
- Scopes: `user_accounts:read`, `pins:read`, `boards:read`, `pins:write` (to publish).

### TikTok: *@celsiumwellness*
- TikTok for Developers app with Login Kit and the **Display API**: `user.info.basic`, `user.info.stats`, `video.list`.
- Direct posting needs the **Content Posting API** with TikTok's app audit. Until then, TikTok posts are
  a manual hand-off (caption, hashtags, timing and visual brief are prepared).

### YouTube: *@CelsiumWellness*
- A Google Cloud project with **YouTube Data API v3** and **YouTube Analytics API** enabled. OAuth consent
  screen; a channel owner grants `youtube.readonly` and `yt-analytics.readonly` once (offline access).
- Uploads are a manual hand-off (they need the video file).

### Google Analytics 4: website traffic and leads
- The same or a separate Google Cloud project with the **Analytics Data API**. A property viewer grants
  `analytics.readonly`. Configure key events (e.g. consultation form, trade-access application) in GA4 so
  social conversions can be counted.
- **Network:** `analyticsdata.googleapis.com` is not on this cloud environment's allowlist yet. Add it when
  credentials arrive (it is reachable from ordinary deployments).
- Leads from the CRM can also be imported: `celsium leads import leads.csv` (columns: `received_at,
  platform, utm_campaign, segment, market, company, notes`). All links carry UTM tags, so leads can be attributed.

### Slack
- A Slack app with the bot scope `chat:write`, installed to the workspace and invited to the reporting
  channel. Alternatively, an incoming webhook. The messages are internal summaries only.

### Claude API
- An API key from the Anthropic Console for the CELSIUM organisation. `LLM_MONTHLY_BUDGET_USD` (default
  150) caps spend tracked by the app. At the default four ideas a day, a daily run makes roughly 8–10
  model calls.

## Connected services seen during setup (not used by the app)
- **HubSpot** (connected to this Claude workspace): the social tools returned "needs additional
  permissions". Grant the Social scope if HubSpot should become a lead source.
- **Supermetrics** (connected to this Claude workspace): every owned social source (Facebook Insights,
  Instagram Insights, LinkedIn Pages, TikTok Organic, YouTube, Pinterest Organic) was NOT_AUTHENTICATED.
  Supermetrics is an alternative read path for Claude Code sessions. The app itself uses the official APIs above.

## Cloud development environment
For development in Claude Code cloud sessions, the environment allowlist includes celsiumwellness.com,
the official API hosts, the verified competitor domains and the Hugging Face model CDN. Docker builds
there need the proxy CA (see `docs/DEPLOYMENT.md`, "Building inside a proxied sandbox").
