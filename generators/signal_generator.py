from __future__ import annotations

from dataclasses import dataclass

from taxonomy.loader import load_signal_map


@dataclass
class GeneratedSignal:
    canonical_signal: str
    business_event: str
    technology_context: str


def generate_signal(
    business_event: str,
    technology_context: str | None,
    sentence: str,
    tech_score: float = 0.0,
) -> GeneratedSignal:
    data = load_signal_map()
    sentence_lower = sentence.lower()

    # Specific mappings first
    for row in data.get("mappings", []):
        if row["business_event"] != business_event:
            continue
        if row["technology_context"] != technology_context:
            continue
        required = row.get("required_keywords") or []
        if required and not any(k.lower() in sentence_lower for k in required):
            continue
        return GeneratedSignal(
            canonical_signal=row["canonical_signal"],
            business_event=business_event,
            technology_context=technology_context or "*",
        )

    # Fallbacks (technology_context may be "*" )
    for row in data.get("fallbacks", []):
        if row["business_event"] != business_event:
            continue
        ctx = row["technology_context"]
        min_tech = float(row.get("min_tech_score", 0.0))
        if ctx != "*" and ctx != technology_context:
            continue
        if ctx == "*" and technology_context and tech_score < min_tech and min_tech > 0:
            continue
        return GeneratedSignal(
            canonical_signal=row["canonical_signal"],
            business_event=business_event,
            technology_context=technology_context or ctx,
        )

    return GeneratedSignal(
        canonical_signal="Unclassified_Tech_Signal",
        business_event=business_event,
        technology_context=technology_context or "none",
    )
