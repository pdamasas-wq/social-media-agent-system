"""Optional open-source model from Hugging Face: multilingual near-duplicate detection of drafts.

Adopted because it showed a measurable benefit (docs/HF_EVALUATION.md): on hand-labelled pairs,
sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 reached AUC 1.00 vs 0.92 for lexical
Jaccard, and scored cross-language duplicates (EN/DE/NL/FR/ES) 0.875 vs 0.175.

Runs locally through ONNX (`fastembed`), so it needs no paid inference credits. Install with
`pip install ".[embeddings]"`. When not installed the check is skipped and reported, never faked.
"""
from __future__ import annotations

import math
from functools import lru_cache

from celsium_agent.integrations.base import CheckResult, Integration

DUPLICATE_THRESHOLD = 0.66  # midpoint of the separating gap observed in the evaluation (0.649 .. 0.674)


@lru_cache(maxsize=2)
def _model(name: str):
    from fastembed import TextEmbedding  # optional dependency
    return TextEmbedding(name)


def available() -> bool:
    try:
        import fastembed  # noqa: F401
        return True
    except ImportError:
        return False


class HuggingFace(Integration):
    name = "huggingface"
    required = ()

    def check(self) -> CheckResult:
        if not available():
            return CheckResult(self.name, "not_installed",
                               'optional: pip install ".[embeddings]" to enable multilingual duplicate detection')
        try:
            vec = self.embed(["Outdoor sauna in black Yakisugi."])[0]
            return CheckResult(self.name, "ok", f"{self.settings.hf_embedding_model} loaded locally ({len(vec)} dims)")
        except Exception as exc:  # model download blocked, disk full, ...
            return CheckResult(self.name, "error", f"{type(exc).__name__}: {exc}"[:300])

    def embed(self, texts: list[str]) -> list[list[float]]:
        model = _model(self.settings.hf_embedding_model)
        return [[float(x) for x in v] for v in model.embed([t[:2000] for t in texts])]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def near_duplicates(embed, drafts: list[str], history: list[tuple[str, str]],
                    threshold: float = DUPLICATE_THRESHOLD) -> list[tuple[float, str] | None]:
    """For each draft, the most similar historical text (score, label) if above threshold, else None.

    `embed` is a callable(list[str]) -> list[vector]; `history` is [(text, label)].
    """
    if not drafts or not history:
        return [None] * len(drafts)
    vecs = embed(drafts + [h[0] for h in history])
    dv, hv = vecs[: len(drafts)], vecs[len(drafts):]
    out: list[tuple[float, str] | None] = []
    for d in dv:
        best = max(((cosine(d, h), history[i][1]) for i, h in enumerate(hv)), key=lambda x: x[0])
        out.append(best if best[0] >= threshold else None)
    return out
