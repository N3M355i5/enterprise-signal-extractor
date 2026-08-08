"""
Semantic technology context detection (Phase 2).

Falls back to keyword detector when sentence-transformers is unavailable.
"""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING

from config.settings import SEMANTIC_MIN_SIMILARITY, SEMANTIC_TECH_ENABLED, SEMANTIC_MODEL
from detectors.keyword_detector import DetectionResult, best_match
from taxonomy.loader import load_technology_contexts

if TYPE_CHECKING:
    pass

_keyword_detect = lambda s: best_match(s, load_technology_contexts()["contexts"], min_score=0.4)


def _context_description(name: str, entry: dict) -> str:
    kw = entry.get("keywords", {})
    terms = kw.get("strong", [])[:6] + kw.get("moderate", [])[:4]
    desc = entry.get("description", "")
    return f"{name.replace('_', ' ')}. {desc}. " + ", ".join(terms)


@functools.lru_cache(maxsize=1)
def _semantic_index():
    try:
        from sentence_transformers import SentenceTransformer
        import numpy as np
    except (ImportError, AttributeError, OSError):
        return None

    try:
        contexts = load_technology_contexts()["contexts"]
        labels = list(contexts.keys())
        texts = [_context_description(l, contexts[l]) for l in labels]
        model = SentenceTransformer(SEMANTIC_MODEL)
        embeddings = model.encode(texts, normalize_embeddings=True)
        return {"model": model, "labels": labels, "embeddings": embeddings, "np": np}
    except (ImportError, AttributeError, OSError):
        return None


def detect_technology_semantic(sentence: str, min_sim: float | None = None) -> DetectionResult | None:
    idx = _semantic_index()
    if idx is None:
        return None

    threshold = min_sim if min_sim is not None else SEMANTIC_MIN_SIMILARITY
    emb = idx["model"].encode([sentence], normalize_embeddings=True)
    sims = (emb @ idx["embeddings"].T)[0]
    best_i = int(sims.argmax())
    best_score = float(sims[best_i])

    if best_score < threshold:
        return None
    return DetectionResult(label=idx["labels"][best_i], score=round(best_score, 3))


def detect_technology_context(sentence: str) -> DetectionResult | None:
    """Hybrid: keyword match preferred; semantic boosts or fills gaps."""
    kw = _keyword_detect(sentence)

    if not SEMANTIC_TECH_ENABLED:
        return kw

    sem = detect_technology_semantic(sentence)

    if kw and sem:
        if kw.label == sem.label:
            return DetectionResult(kw.label, max(kw.score, sem.score))
        # Prefer keyword if strong; else semantic if clearly better
        if kw.score >= 0.8:
            return kw
        if sem.score >= kw.score + 0.08:
            return sem
        return kw

    return kw or sem
