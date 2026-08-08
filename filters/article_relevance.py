"""
Article–company relevance filter (extractor-side, no re-scrape).

Modes:
  lenient  — default; trust scraper query (company + semantic). Only drop obvious noise.
  balanced — require company name OR strong semantic anchor; soft scoring.
  strict   — original tight rules (high precision, many skips).

The scraper already searched: "{company_name}" "{semantic}"
So if semantic appears in article text, the hit is often valid even when the
company name was stripped from the extracted body text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

RelevanceMode = Literal["lenient", "balanced", "strict"]

AMBIGUOUS_SINGLE_NAMES = frozenset(
    {
        "apple", "oracle", "sage", "square", "delta", "target", "gap",
        "bridge", "box", "wave", "bolt", "shell", "best", "enterprise",
        "national", "general", "standard", "frontier", "discover",
    }
)

METAPHOR_PATTERNS = [
    re.compile(r"\ba robin hood\b", re.I),
    re.compile(r"\brobin hood for\b", re.I),
    re.compile(r"\blike a robin hood\b", re.I),
    re.compile(r"\bmodern robin hood\b", re.I),
    re.compile(r"\bbecome a robin hood\b", re.I),
    re.compile(r"\brobin hood of\b", re.I),
]

THRESHOLDS = {"lenient": 0.25, "balanced": 0.40, "strict": 0.55}


@dataclass
class RelevanceResult:
    is_relevant: bool
    score: float
    mention_count: int
    title_match: bool
    lead_match: bool
    semantic_anchor: bool = False
    reasons: list[str] = field(default_factory=list)
    reject_reason: str | None = None


def _word_pattern(term: str) -> re.Pattern:
    return re.compile(r"\b" + re.escape(term.strip()) + r"\b", re.IGNORECASE)


def count_phrase_mentions(text: str, phrase: str) -> int:
    if not text or not phrase:
        return 0
    phrase = phrase.strip()
    if not phrase:
        return 0
    return len(_word_pattern(phrase).findall(text))


def company_in_text(text: str, company_name: str) -> bool:
    return count_phrase_mentions(text, company_name) > 0


def _is_ambiguous_name(company_name: str) -> bool:
    parts = company_name.strip().lower().split()
    if not parts:
        return False
    return parts[0] in AMBIGUOUS_SINGLE_NAMES


def _has_metaphor_use(text: str) -> bool:
    return any(p.search(text) for p in METAPHOR_PATTERNS)


def _corporate_context(text: str) -> bool:
    return bool(
        re.search(
            r"\b(announced|said|reported|according to|ceo|cfo|cto|inc\.?|corp\.?|"
            r"ltd|gmbh|ag|earnings|revenue|funding|raised|partnership|customers|"
            r"platform|headquarter|based in|fintech|banking|investors|quarter)\b",
            text,
            re.I,
        )
    )


def _semantic_anchor(text: str, semantic: str | None, product: str | None) -> bool:
    if semantic and len(semantic.strip()) > 2:
        # Multi-word semantic: substring match is fine ("Predictive Maintenance")
        if semantic.lower() in text.lower():
            return True
        # Also try significant words from semantic
        for word in semantic.split():
            if len(word) > 4 and word.lower() in text.lower():
                return True
    if product and len(product.strip()) > 3 and product.lower() in text.lower():
        return True
    return False


def _score_article(
    *,
    mention_full: int,
    title_match: bool,
    lead_match: bool,
    semantic_hit: bool,
) -> float:
    score = 0.0
    if title_match:
        score += 0.35
    if lead_match:
        score += 0.25
    if mention_full >= 2:
        score += 0.20
    elif mention_full == 1:
        score += 0.12
    if semantic_hit:
        score += 0.25
    return min(1.0, score)


def assess_article_relevance(
    *,
    company_name: str,
    title: str,
    article_text: str,
    lead_sentences: list[str] | None = None,
    semantic: str | None = None,
    product_name: str | None = None,
    mode: RelevanceMode = "lenient",
) -> RelevanceResult:
    name = (company_name or "").strip()
    if not name:
        return RelevanceResult(
            is_relevant=False, score=0.0, mention_count=0,
            title_match=False, lead_match=False,
            reject_reason="missing_company_name",
            reasons=["No company name"],
        )

    full_text = "\n".join(filter(None, [title, article_text or ""]))
    title = title or ""
    lead = " ".join(lead_sentences or []) if lead_sentences else (article_text or "")[:2000]

    mention_full = count_phrase_mentions(full_text, name)
    title_match = company_in_text(title, name)
    lead_match = company_in_text(lead, name)
    semantic_hit = _semantic_anchor(full_text, semantic, product_name)
    reasons: list[str] = []

    # --- always reject: Robin Hood metaphor case only ---
    if (
        "robin hood" in name.lower()
        and mention_full > 0
        and _has_metaphor_use(full_text)
        and not _corporate_context(full_text)
    ):
        return RelevanceResult(
            is_relevant=False, score=0.0, mention_count=mention_full,
            title_match=title_match, lead_match=lead_match, semantic_anchor=semantic_hit,
            reject_reason="metaphor_use",
            reasons=["Metaphorical Robin Hood phrasing without corporate context"],
        )

    threshold = THRESHOLDS[mode]

    # --- LENIENT (default): trust scraper; only drop if no company AND no semantic ---
    if mode == "lenient":
        if mention_full >= 1:
            reasons.append(f"Company mentioned ({mention_full}x)")
            if title_match:
                reasons.append("Company in title")
            score = _score_article(
                mention_full=mention_full, title_match=title_match,
                lead_match=lead_match, semantic_hit=semantic_hit,
            )
            return RelevanceResult(
                is_relevant=True, score=round(max(score, 0.5), 3),
                mention_count=mention_full, title_match=title_match,
                lead_match=lead_match, semantic_anchor=semantic_hit, reasons=reasons,
            )
        if semantic_hit:
            reasons.append("Scraper semantic/product term found (no company name in body)")
            return RelevanceResult(
                is_relevant=True, score=0.45,
                mention_count=0, title_match=False, lead_match=False,
                semantic_anchor=True, reasons=reasons,
            )
        return RelevanceResult(
            is_relevant=False, score=0.0, mention_count=0,
            title_match=False, lead_match=False, semantic_anchor=False,
            reject_reason="no_company_or_semantic",
            reasons=["Neither company name nor scraper semantic found in text"],
        )

    # --- BALANCED / STRICT ---
    if mention_full == 0 and not semantic_hit:
        return RelevanceResult(
            is_relevant=False, score=0.0, mention_count=0,
            title_match=False, lead_match=False,
            reject_reason="no_company_mention",
            reasons=["No company name and no semantic anchor"],
        )

    if mode == "strict":
        if _is_ambiguous_name(name) and mention_full < 2 and not title_match and not lead_match:
            return RelevanceResult(
                is_relevant=False, score=0.2, mention_count=mention_full,
                title_match=title_match, lead_match=lead_match, semantic_anchor=semantic_hit,
                reject_reason="ambiguous_name_weak_match",
                reasons=["Ambiguous name, weak evidence"],
            )
        if mention_full == 1 and not title_match and not lead_match and not semantic_hit:
            return RelevanceResult(
                is_relevant=False, score=0.25, mention_count=1,
                title_match=False, lead_match=False,
                reject_reason="single_peripheral_mention",
                reasons=["Single peripheral mention only"],
            )

    score = _score_article(
        mention_full=mention_full, title_match=title_match,
        lead_match=lead_match, semantic_hit=semantic_hit,
    )
    if mention_full >= 1:
        reasons.append(f"Company mentioned ({mention_full}x)")
    if semantic_hit:
        reasons.append("Semantic anchor present")

    is_relevant = score >= threshold or (mode == "balanced" and semantic_hit and mention_full >= 1)

    return RelevanceResult(
        is_relevant=is_relevant, score=round(score, 3),
        mention_count=mention_full, title_match=title_match,
        lead_match=lead_match, semantic_anchor=semantic_hit,
        reject_reason=None if is_relevant else "below_threshold",
        reasons=reasons,
    )


def sentence_subject_score(sentence: str, company_name: str | None) -> float:
    if not company_name:
        return 0.5
    name = company_name.strip()
    if company_in_text(sentence, name):
        return 1.0
    # First-person / corporate voice in company-tagged articles (common in press copy)
    if re.search(
        r"\b(our|we\s+(are|have|plan|will|announced)|the company|its goal|its ongoing)\b",
        sentence,
        re.I,
    ):
        return 0.55
    return 0.25
