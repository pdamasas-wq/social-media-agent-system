---
title: Social Media Strategist
emoji: 📣
colorFrom: blue
colorTo: pink
sdk: docker
app_port: 7860
---

# Multi-Agent Social Media Content Strategist

Turn one blog post into LinkedIn, Twitter/X and Instagram content. Five agents work in a pipeline:

1. **Chief Editor** reads the article and writes a strategic brief.
2. **LinkedIn, Twitter/X and Instagram agents** each write a post from that brief (in parallel).
3. **Analytics agent** scores each post and suggests improvements (in parallel).

Backend: Python + FastAPI, calling Hugging Face Inference Providers through `huggingface_hub`.
Frontend: Next.js (Pages Router), exported as a static site that FastAPI serves in production.

## Project layout

```
backend/
  agents/        base.py (shared LLM + retry logic), chief_editor, platform_agent,
                 linkedin/twitter/instagram agents, analytics_agent
  utils/         config.py (env settings), scraper.py (URL -> article text)
  tests/         pytest suite (runs in mock mode, no token needed)
  main.py        FastAPI app: POST /generate-strategy, GET /health
frontend/
  components/    InputForm, ResultsDisplay, LoadingSpinner
  lib/api.js     calls the backend
  pages/         index.js, _app.js
Dockerfile       single-container build for Hugging Face Spaces
```

## Run locally

Prerequisites: Python 3.10+, Node.js 18+.

```bash
cp .env.example .env          # then put your token in HUGGINGFACE_API_TOKEN
```

Get a token at https://huggingface.co/settings/tokens. A fine-grained token needs the
**"Make calls to Inference Providers"** permission. Without a token the app runs in **mock mode**
and returns placeholder text, which is handy for working on the UI.

**Backend** (terminal 1):
```bash
cd backend
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn main:app --reload --port 8000
```

**Frontend** (terminal 2):
```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. Check the backend at http://localhost:8000/health and the
interactive API docs at http://localhost:8000/docs.

**Tests:** `cd backend && pytest -q`

## Choosing a model

Set `HF_MODEL` in `.env`. The default is `openai/gpt-oss-120b`: it is not gated and several
inference providers serve it. (Mistral-7B-Instruct is no longer served by Hugging Face Inference
Providers.) To check a model, open its page on huggingface.co and look for the "Inference
Providers" panel. Free accounts get a small monthly inference credit; each strategy uses 7 model calls.

Your token needs the **"Make calls to Inference Providers"** permission.

## API

`POST /generate-strategy`
```json
{
  "url": "https://example.com/blog/post",
  "content": null,
  "brand_voice": "Friendly expert",
  "target_audience": "Startup founders",
  "key_message": "Ship small, ship often"
}
```
Send either `url` or `content` (raw article text, for sites that block scraping).
Returns `analysis`, `content.{linkedin,twitter,instagram}`, `analytics.{...}` and `meta`.

## Deploy to Hugging Face Spaces

### Free: Static Space (no backend)
Docker Spaces need a paid PRO plan, so the free option is a **static** Space. In this mode the
agents run in the visitor's browser with the visitor's own key, entered in the page and stored
only in their browser. Two providers are offered:
- **Google Gemini** (default): free key from https://aistudio.google.com/apikey.
- **Hugging Face**: needs paid inference credits (free monthly credits are no longer offered). URL scraping isn't available, so users paste
the article text.

```bash
cd frontend
NEXT_PUBLIC_MODE=browser NEXT_PUBLIC_API_URL="" npm run build
```
Then upload the contents of `frontend/out/` to a Space created with the **Static** SDK, plus a
`README.md` whose front matter says `sdk: static`.

### PRO: Docker Space (full app)
1. Create a Space with the **Docker** SDK.
2. In **Settings → Variables and secrets**, add the secret `HUGGINGFACE_API_TOKEN`.
3. Push this repository to the Space (`git push` to `https://huggingface.co/spaces/<user>/<space>`).

The YAML block at the top of this README tells Spaces to build the `Dockerfile` and route to
port 7860. To test the image locally:
`docker build -t strategist . && docker run -p 7860:7860 --env-file .env strategist`

## Troubleshooting

- **422 "Could not fetch ..."**: the site blocked the scraper or the URL is wrong. Use "Paste text".
- **502 "Model request failed"**: bad token, out of credits, or the model isn't available from
  any provider. Check `HF_MODEL` and your token permissions.
- **Frontend can't reach backend in dev**: the backend must run on port 8000, and `CORS_ORIGINS`
  must include `http://localhost:3000`.

## Ideas for next steps

Caching results per URL, user accounts, a content calendar, and posting through each platform's API.
