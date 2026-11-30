"""Central configuration, loaded from environment variables / .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the project root (one level above backend/), then backend/.env if present.
_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_ROOT / ".env")
load_dotenv(_ROOT / "backend" / ".env")

HF_TOKEN = os.getenv("HUGGINGFACE_API_TOKEN") or os.getenv("HF_TOKEN") or ""

# Any chat model served by Hugging Face Inference Providers works here.
HF_MODEL = os.getenv("HF_MODEL", "mistralai/Mistral-7B-Instruct-v0.3")

# Mock mode returns canned text so the app runs without a token (useful for UI work and tests).
MOCK_LLM = os.getenv("MOCK_LLM", "").lower() in {"1", "true", "yes"} or not HF_TOKEN

# Max characters of scraped article text sent to the model (keeps prompts within context limits).
MAX_CONTENT_CHARS = int(os.getenv("MAX_CONTENT_CHARS", "6000"))

# Comma-separated list of origins allowed to call the API from a browser.
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
