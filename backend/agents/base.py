"""Shared LLM plumbing for every agent."""
import logging
import time

from huggingface_hub import InferenceClient

from utils import config

log = logging.getLogger(__name__)


class LLMError(Exception):
    """Raised when the model call fails after retries."""


class BaseAgent:
    name = "agent"
    system_prompt = "You are a helpful assistant."
    temperature = 0.7
    max_tokens = 512

    def __init__(self, client: InferenceClient | None = None):
        self.mock = config.MOCK_LLM
        self.client = client or (None if self.mock else InferenceClient(api_key=config.HF_TOKEN))

    def run(self, user_prompt: str, retries: int = 2) -> str:
        if self.mock:
            return self.mock_response(user_prompt)

        messages = [
            # "Reasoning: low" keeps reasoning models (like gpt-oss) fast; other models ignore it.
            {"role": "system", "content": f"{self.system_prompt}\nReasoning: low"},
            {"role": "user", "content": user_prompt},
        ]
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            try:
                out = self.client.chat_completion(
                    messages=messages,
                    model=config.HF_MODEL,
                    temperature=self.temperature,
                    max_tokens=self.max_tokens,
                )
                return (out.choices[0].message.content or "").strip()
            except Exception as exc:  # network errors, rate limits, model loading
                last_exc = exc
                log.warning("%s attempt %d failed: %s", self.name, attempt + 1, exc)
                time.sleep(2 * (attempt + 1))
        raise LLMError(f"{self.name} failed: {last_exc}") from last_exc

    def mock_response(self, user_prompt: str) -> str:
        return f"[mock {self.name}] Set HUGGINGFACE_API_TOKEN to get real output."
