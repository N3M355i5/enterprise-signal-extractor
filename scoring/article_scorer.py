"""Aggregate signal confidences into a single article score."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ExtractedSignal:
    signal_id: str
    confidence: float


def article_score(signals: list[ExtractedSignal], method: str = "weighted_top3") -> float:
    """
    Combine per-signal confidences into one article score.

    Methods:
      - max: strongest signal only (optimistic)
      - mean: average of all signals (dilutes noise)
      - weighted_top3: 0.5*top1 + 0.3*top2 + 0.2*top3 (recommended default)
    """
    if not signals:
        return 0.0

    confidences = sorted((s.confidence for s in signals), reverse=True)

    if method == "max":
        return round(confidences[0], 3)

    if method == "mean":
        return round(sum(confidences) / len(confidences), 3)

    # weighted_top3
    weights = [0.5, 0.3, 0.2]
    total = 0.0
    weight_sum = 0.0
    for i, w in enumerate(weights):
        if i < len(confidences):
            total += w * confidences[i]
            weight_sum += w
    return round(total / weight_sum if weight_sum else 0.0, 3)
