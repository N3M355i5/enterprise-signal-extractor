from dataclasses import dataclass


@dataclass
class ExtractedSignalRow:
    sentence_id: int
    article_id: str
    company_id: str
    business_event: str
    technology_context: str
    canonical_signal: str
    commitment: str | None
    confidence: float
    evidence: str
    event_score: float | None = None
    tech_score: float | None = None
    subject_score: float | None = None
    pipeline_version: str = "1"
