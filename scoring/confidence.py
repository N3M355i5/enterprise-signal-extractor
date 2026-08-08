"""
Minimal confidence scoring for extracted enterprise signals.

Formula (see compute_confidence docstring):
  confidence = clip( base_score * commitment_multiplier * source_weight )

Where base_score is a weighted sum of detector sub-scores.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Literal

CommitmentLevel = Literal["deployed", "announced", "planning", "partnership_only", "unknown"]

# Default weights — tune on the 100-sentence eval set
DEFAULT_WEIGHTS = {
    "event": 0.35,
    "tech": 0.30,
    "subject": 0.20,
    "sentence_quality": 0.15,
}

# Source tiers (extend with your scraper's source list)
SOURCE_WEIGHTS = {
    "tier1": 1.0,   # Reuters, Bloomberg, company press release
    "tier2": 0.85,  # Trade press, regional business news
    "tier3": 0.70,  # Aggregators, blogs, unknown
    "default": 0.80,
}

COMMITMENT_MULTIPLIERS = {
    "deployed": 1.0,
    "announced": 0.85,
    "planning": 0.55,
    "partnership_only": 0.70,
    "unknown": 0.75,
}


@dataclass
class ConfidenceInputs:
    event_score: float       # 0–1 from business event detector
    tech_score: float        # 0–1 from technology context detector
    subject_score: float     # 0–1 company-as-agent/subject
    sentence_quality: float  # 0–1 length, clarity, not boilerplate
    commitment: CommitmentLevel = "unknown"
    source_tier: str = "default"


def clip01(value: float) -> float:
    return max(0.0, min(1.0, value))


def compute_base_score(inputs: ConfidenceInputs, weights: dict[str, float] | None = None) -> float:
    w = weights or DEFAULT_WEIGHTS
    total_w = sum(w.values())
    score = (
        w["event"] * clip01(inputs.event_score)
        + w["tech"] * clip01(inputs.tech_score)
        + w["subject"] * clip01(inputs.subject_score)
        + w["sentence_quality"] * clip01(inputs.sentence_quality)
    ) / total_w
    return clip01(score)


def compute_confidence(
    inputs: ConfidenceInputs,
    weights: dict[str, float] | None = None,
) -> float:
    """
    Final signal confidence in [0, 1].

    confidence = base_score × commitment_multiplier × source_weight

    Sub-scores (each in [0, 1]):
      - event_score: strong keyword=1.0, moderate=0.6, pattern only=0.4
      - tech_score: strong keyword=1.0, moderate=0.6, parent context=0.5
      - subject_score: company name as grammatical subject ≈ 1.0, mentioned=0.5, absent=0.2
      - sentence_quality: penalize very long (>280 chars) or generic PR phrases

    Thresholds for keeping a candidate signal (recommended):
      - confidence >= 0.45  → store signal
      - confidence >= 0.65  → eligible for LLM verification (Phase 3)
      - confidence >= 0.80  → high-confidence evidence for explainability UI
    """
    base = compute_base_score(inputs, weights)
    commitment_mult = COMMITMENT_MULTIPLIERS.get(inputs.commitment, 0.75)
    source_mult = SOURCE_WEIGHTS.get(inputs.source_tier, SOURCE_WEIGHTS["default"])
    return round(clip01(base * commitment_mult * source_mult), 3)


def detect_commitment(sentence: str, commitment_patterns: dict) -> CommitmentLevel:
    """Match sentence against commitment_modifiers from business_events.yaml."""
    text = sentence.lower()
    order = ["deployed", "announced", "planning", "partnership_only"]
    for level in order:
        block = commitment_patterns.get(level, {})
        for pattern in block.get("patterns", []):
            if re.search(pattern, text, re.IGNORECASE):
                return level  # type: ignore[return-value]
    return "unknown"


def sentence_quality_score(sentence: str) -> float:
    """Heuristic sentence quality in [0, 1]."""
    n = len(sentence)
    if n < 25:
        return 0.3
    if n > 350:
        return 0.65

    generic = [
        "leading provider",
        "world-class",
        "cutting-edge",
        "innovation leader",
        "committed to excellence",
    ]
    hits = sum(1 for g in generic if g in sentence.lower())
    penalty = min(0.35, hits * 0.12)
    base = 0.85 if 40 <= n <= 220 else 0.75
    return clip01(base - penalty)


def keyword_match_score(sentence: str, strong: list[str], moderate: list[str]) -> float:
    text = sentence.lower()
    if any(k in text for k in strong):
        return 1.0
    if any(k in text for k in moderate):
        return 0.6
    return 0.0


def infer_source_tier(source: str) -> str:
    s = (source or "").lower()
    tier1 = ("reuters", "bloomberg", "press release", "business wire", "globenewswire")
    tier2 = ("techcrunch", "handelsblatt", "faz", "wiwo", "venturebeat", "zdnet")
    if any(t in s for t in tier1):
        return "tier1"
    if any(t in s for t in tier2):
        return "tier2"
    if not s.strip():
        return "tier3"
    return "default"
