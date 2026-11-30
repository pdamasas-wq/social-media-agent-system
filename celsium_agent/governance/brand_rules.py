"""Deterministic brand-rule checks. Runs before (and independently of) the LLM Brand Quality Controller,
so the core rules hold even if a model output or an instruction version drifts."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from celsium_agent import settings as cfg

EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF\U0001F900-\U0001F9FF⭐⬆↔-↪]"
)
NUMERIC_CLAIM_RE = re.compile(
    r"\b(\d{1,4}(?:[.,]\d+)?)\s?(%|percent|years?|yrs?|mm|cm|m\b|weeks?|days?|hours?|minutes?|mins?|people|persons"
    r"|°c|°f|degrees|kw|kg|litres?|liters?|times|x\b)", re.I
)


@dataclass
class Issue:
    code: str
    severity: str  # block | warn
    message: str
    excerpt: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "severity": self.severity, "message": self.message, "excerpt": self.excerpt}


@dataclass
class BrandCheck:
    issues: list[Issue] = field(default_factory=list)

    @property
    def blocking(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "block"]

    @property
    def passed(self) -> bool:
        return not self.blocking

    @property
    def score(self) -> float:
        warns = len(self.issues) - len(self.blocking)
        return float(max(0, 100 - 25 * len(self.blocking) - 7 * warns))

    def as_dicts(self) -> list[dict[str, str]]:
        return [i.as_dict() for i in self.issues]


def _excerpt(text: str, m: re.Match[str], pad: int = 30) -> str:
    return text[max(0, m.start() - pad): m.end() + pad].replace("\n", " ").strip()


def _verified_numbers(brand: dict[str, Any]) -> set[str]:
    corpus = " ".join(c["text"] for c in brand.get("verified_claims", []))
    corpus += " " + " ".join(f"{p['product']} {p['detail']}" for p in brand.get("client_projects", []))
    return {m.group(1).replace(",", ".") for m in NUMERIC_CLAIM_RE.finditer(corpus)}


def check_copy(
    caption: str,
    platform: str,
    hashtags: list[str] | None = None,
    title: str = "",
    brand: dict[str, Any] | None = None,
    platform_rules: dict[str, Any] | None = None,
) -> BrandCheck:
    brand = brand or cfg.brand()
    prules = (platform_rules or cfg.platforms())["platforms"].get(platform, {})
    rules = brand.get("rules", {})
    hashtags = hashtags or []
    text = f"{title}\n{caption}".strip()
    result = BrandCheck()

    for rule in rules.get("banned_patterns", []):
        for m in re.finditer(rule["pattern"], text, re.I):
            result.issues.append(Issue(rule["reason"], rule["severity"], f"Matched brand rule '{rule['reason']}'", _excerpt(text, m)))

    for cliche in rules.get("ai_cliches", []):
        m = re.search(rf"\b{cliche}", text, re.I)
        if m:
            result.issues.append(Issue("generic_ai_phrasing", "warn", f"Generic AI phrasing: '{m.group(0)}'", _excerpt(text, m)))

    for word in brand.get("voice", {}).get("observed_site_overuse", []):
        if re.search(rf"\b{re.escape(word)}", text, re.I):
            result.issues.append(Issue("overused_vocabulary", "warn", f"'{word}' is overused on the website; vary vocabulary"))

    for wrong in brand.get("brand", {}).get("misspellings", []):
        m = re.search(re.escape(wrong), text, re.I)
        if m:
            result.issues.append(Issue("brand_misspelling", "block", f"Brand name misspelled: '{m.group(0)}'", _excerpt(text, m)))

    excl = text.count("!")
    if excl > rules.get("max_exclamation_marks", 1):
        result.issues.append(Issue("exclamation_marks", "block", f"{excl} exclamation marks (max {rules.get('max_exclamation_marks', 1)})"))

    emojis = EMOJI_RE.findall(text)
    emoji_max = prules.get("brand_emoji_max", 1)
    if len(emojis) > emoji_max:
        result.issues.append(Issue("emoji_count", "block", f"{len(emojis)} emojis (brand max for {platform}: {emoji_max})"))

    if prules:
        if len(caption) > prules.get("caption_max_chars", 10**9):
            result.issues.append(Issue("platform_length", "block", f"Caption {len(caption)} chars exceeds {platform} limit {prules['caption_max_chars']}"))
        elif len(caption) > prules.get("brand_caption_max_chars", 10**9):
            result.issues.append(Issue("brand_length", "warn", f"Caption {len(caption)} chars exceeds brand guideline {prules['brand_caption_max_chars']}"))
        if title and len(title) > prules.get("title_max_chars", 10**9):
            result.issues.append(Issue("title_length", "block", f"Title exceeds {platform} limit {prules['title_max_chars']}"))
        tag_max = prules.get("brand_hashtags_max", 30)
        total_tags = len(hashtags) + len(re.findall(r"(?<!\w)#\w+", caption))
        if total_tags > tag_max:
            result.issues.append(Issue("hashtag_count", "warn" if total_tags <= prules.get("hashtags_max", 30) else "block",
                                       f"{total_tags} hashtags (brand max for {platform}: {tag_max})"))

    verified = _verified_numbers(brand)
    for m in NUMERIC_CLAIM_RE.finditer(text):
        if m.group(1).replace(",", ".") not in verified:
            result.issues.append(Issue("unverified_claim", "warn", "Numeric claim not in verified claims registry — verify before publishing", _excerpt(text, m)))

    return result
