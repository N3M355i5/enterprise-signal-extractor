"""Shared keyword / pattern scoring from taxonomy YAML entries."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class DetectionResult:
    label: str
    score: float


def score_text(text: str, entry: dict) -> float:
    lower = text.lower()
    keywords = entry.get("keywords", {})
    strong = keywords.get("strong", [])
    moderate = keywords.get("moderate", [])

    if any(k in lower for k in strong):
        base = 1.0
    elif any(k in lower for k in moderate):
        base = 0.6
    else:
        base = 0.0

    for pattern in entry.get("patterns", []):
        if re.search(pattern, text, re.IGNORECASE):
            base = max(base, 0.4 if base == 0 else base)
            break

    for syn in entry.get("synonyms", []):
        if syn.lower() in lower:
            base = max(base, 0.5)

    return base


def best_match(text: str, catalog: dict[str, dict], min_score: float = 0.4) -> DetectionResult | None:
    best_label = None
    best_score = 0.0

    for label, entry in catalog.items():
        s = score_text(text, entry)
        if s > best_score:
            best_score = s
            best_label = label

    if best_label and best_score >= min_score:
        return DetectionResult(label=best_label, score=best_score)
    return None
