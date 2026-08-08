"""
Aggregate article-level scores into company-level signal scores.

Uses recency decay so recent news weighs more than old articles.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class ArticleResult:
    article_id: str
    article_score: float
    publication_date: str | None
    signal_scores: dict[str, float] = field(default_factory=dict)


def _parse_date(iso: str | None) -> datetime | None:
    if not iso:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(iso[:19], fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def recency_weight(publication_date: str | None, half_life_days: float = 180.0) -> float:
    """
    Exponential decay: weight = 0.5 ^ (age_days / half_life_days)
    At 180 days, weight = 0.5; at 360 days, weight = 0.25.
    """
    dt = _parse_date(publication_date)
    if dt is None:
        return 0.7  # unknown date — slight penalty, not zero

    age_days = max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400)
    return 0.5 ** (age_days / half_life_days)


def company_signal_scores(
    articles: list[ArticleResult],
    half_life_days: float = 180.0,
) -> dict[str, float]:
    """
    Per canonical signal: recency-weighted max confidence across articles.
    """
    accum: dict[str, list[tuple[float, float]]] = {}

    for article in articles:
        w = recency_weight(article.publication_date, half_life_days)
        for signal_id, conf in article.signal_scores.items():
            accum.setdefault(signal_id, []).append((conf * w, w))

    result: dict[str, float] = {}
    for signal_id, pairs in accum.items():
        # Weighted max: prefer strong recent evidence
        best = max(score for score, _ in pairs)
        result[signal_id] = round(best, 3)
    return result


def company_score(
    articles: list[ArticleResult],
    signal_scores: dict[str, float] | None = None,
    half_life_days: float = 180.0,
) -> float:
    """
    Single scalar for ranking integration.

    company_score = 0.6 * weighted_max(article_scores) + 0.4 * weighted_mean(top_signal_scores)

    Top signals = up to 5 highest canonical signal scores.
    """
    if not articles:
        return 0.0

    weighted_article = []
    for a in articles:
        w = recency_weight(a.publication_date, half_life_days)
        weighted_article.append((a.article_score * w, w))

    max_art = max(s for s, _ in weighted_article)

    sig = signal_scores or company_signal_scores(articles, half_life_days)
    if not sig:
        return round(max_art, 3)

    top = sorted(sig.values(), reverse=True)[:5]
    mean_top = sum(top) / len(top)

    return round(0.6 * max_art + 0.4 * mean_top, 3)
