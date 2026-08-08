"""Run full rule-based pipeline on a single sentence (for evaluation)."""

from __future__ import annotations

from dataclasses import dataclass

from detectors.business_event import detect_business_event, detect_commitment_level
from detectors.technology_context import detect_technology_context
from filters.article_relevance import sentence_subject_score
from generators.signal_generator import generate_signal
from scoring.confidence import ConfidenceInputs, compute_confidence, infer_source_tier, sentence_quality_score

from config.settings import MIN_SIGNAL_CONFIDENCE, SUBJECT_MIN_SCORE

MIN_CONFIDENCE = MIN_SIGNAL_CONFIDENCE


@dataclass
class SentencePrediction:
    detected: bool
    business_event: str | None
    technology_context: str | None
    canonical_signal: str | None
    commitment: str | None
    confidence: float
    event_score: float = 0.0
    tech_score: float = 0.0


def predict_sentence(
    sentence: str,
    *,
    company_name: str | None = None,
    source: str = "",
    min_confidence: float = MIN_CONFIDENCE,
    require_subject: bool = True,
) -> SentencePrediction:
    empty = SentencePrediction(
        detected=False,
        business_event=None,
        technology_context=None,
        canonical_signal=None,
        commitment=None,
        confidence=0.0,
    )

    event = detect_business_event(sentence)
    if not event:
        return empty

    tech = detect_technology_context(sentence)
    tech_label = tech.label if tech else None
    tech_sc = tech.score if tech else 0.0

    if require_subject and company_name:
        subj = sentence_subject_score(sentence, company_name)
        if subj < SUBJECT_MIN_SCORE:
            return empty

    generated = generate_signal(event.label, tech_label, sentence, tech_sc)
    commitment = detect_commitment_level(sentence)

    conf = compute_confidence(
        ConfidenceInputs(
            event_score=event.score,
            tech_score=tech_sc if tech else 0.25,
            subject_score=sentence_subject_score(sentence, company_name) if company_name else 0.5,
            sentence_quality=sentence_quality_score(sentence),
            commitment=commitment,  # type: ignore[arg-type]
            source_tier=infer_source_tier(source),
        )
    )

    if conf < min_confidence:
        return SentencePrediction(
            detected=False,
            business_event=event.label,
            technology_context=tech_label,
            canonical_signal=generated.canonical_signal,
            commitment=commitment,
            confidence=conf,
            event_score=event.score,
            tech_score=tech_sc,
        )

    return SentencePrediction(
        detected=True,
        business_event=event.label,
        technology_context=tech_label or generated.technology_context,
        canonical_signal=generated.canonical_signal,
        commitment=commitment,
        confidence=conf,
        event_score=event.score,
        tech_score=tech_sc,
    )
