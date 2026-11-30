# Hugging Face open-source models: evaluation (2026-11-30)

Principle: adopt a model only where it gives a measurable benefit, and avoid unnecessary dependencies.

## Candidates considered

| Use case | Candidate | Decision | Why |
|---|---|---|---|
| Near-duplicate detection of new drafts vs past posts, across EN/DE/NL/FR/ES | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | **Adopted (optional extra)** | Measured benefit below. Runs locally (ONNX), no API cost |
| Comment sentiment triage | `cardiffnlp/twitter-xlm-roberta-base-sentiment` | Not adopted | Hosted HF Inference returned **402 Payment Required** (no credits). Local use needs torch/transformers (~1 GB). Comments aren't collected yet and customer replies are human-only, so there is no current consumer |
| "AI-generated text" detectors | various | Not adopted | Unreliable on short, edited marketing copy. The brand rules catch generic AI phrasing deterministically |
| LLM-as-judge replacement for brand QC | small open LLMs | Not adopted | Claude already runs in the loop. Deterministic rules cover hard constraints |
| Evaluation tooling (`evaluate`, `lighteval`) | — | Not adopted | The validation needed (like-for-like brand score on golden cases, schema validity, QC agreement) is ~80 lines in `agents/evaluation.py` |

## Benchmark: duplicate detection
Script: `evals/hf_duplicate_eval.py`. 24 hand-written labelled pairs about CELSIUM topics: 12 duplicates
(6 reworded in the same language, 6 cross-language) and 12 hard negatives (different idea, same domain).

| Method | ROC AUC | Best-threshold accuracy | Mean score on cross-language duplicates |
|---|---|---|---|
| Lexical Jaccard (zero dependencies) | 0.92 | 0.917 | 0.175 |
| Multilingual MiniLM (ONNX via fastembed) | **1.00** | **1.00** | **0.875** |

- Separation: lowest duplicate 0.674, highest non-duplicate 0.649. The threshold is set to **0.66** and
  used as a **warning** for the reviewer, never a block, because the margin is narrow and the sample is small.
- Cost: about 250 MB on disk (model plus onnxruntime); 15 s cold load; 48 texts embedded in 0.28 s on CPU.
- End-to-end check with the real model inside the app: a German draft about the Munich Shou Sugi Ban
  sauna scored 0.86 against an English post on the same project (flagged); an unrelated trade-access draft was not flagged.

## How it is wired
`pip install ".[embeddings]"` (or `docker build --build-arg EXTRAS=embeddings`). The daily workflow then
compares each new draft with the last 180 days of publications and drafts, and adds a `near_duplicate`
warning naming the earlier post. Without the extra, the step is skipped and the integration check shows `not_installed`.

## Caveats
- 24 pairs is a small benchmark. Re-run it on real CELSIUM captions once a few hundred posts are stored,
  and re-tune the threshold.
- Model downloads in the Claude Code cloud sandbox need `us.aws.cdn.hf.co` allowed and `HF_HUB_DISABLE_XET=1`.
