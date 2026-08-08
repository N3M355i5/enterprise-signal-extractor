import re

from detectors.keyword_detector import DetectionResult, best_match
from taxonomy.loader import load_business_events
from scoring.confidence import detect_commitment

# Reject generic market-size / industry prose mistaken as investment
_INVESTMENT_REJECT = re.compile(
    r"\b(market (is|was|will be|expected|valued|size|worth|reach)|"
    r"industry (is|was|expected|forecast)|"
    r"compound annual growth|cagr|"
    r"according to (a |the )?report|research (firm|report)|"
    r"analysts (expect|forecast|project))\b",
    re.I,
)

# Hiring: generic "talent" / HR without hire verb
_HIRING_REJECT = re.compile(
    r"\b(talent (management|pool|market|development|acquisition)|human resources department|"
    r"employees worldwide|total employees|professional services army|"
    r"leadership roles across|serving in a range of)\b",
    re.I,
)

_HIRING_REQUIRE = re.compile(
    r"\b(hir(ed|ing)|appoint(ed|s|ment)|recruit(s|ed|ing|ment)|named as (cto|cio)|"
    r"chief (data|ai|technology|information|digital) officer|\bcto\b|\bcio\b)\b",
    re.I,
)


def _validate_event(label: str, sentence: str) -> bool:
    if label == "Investment" and _INVESTMENT_REJECT.search(sentence):
        return False
    if label == "Hiring":
        if _HIRING_REJECT.search(sentence) and not _HIRING_REQUIRE.search(sentence):
            return False
        if not _HIRING_REQUIRE.search(sentence):
            return False
    return True


def detect_business_event(sentence: str) -> DetectionResult | None:
    data = load_business_events()
    events = data["events"]

    # Collect all matches above threshold, return first valid after validation
    scored: list[DetectionResult] = []
    for label, entry in events.items():
        from detectors.keyword_detector import score_text

        s = score_text(sentence, entry)
        if s >= 0.4:
            scored.append(DetectionResult(label=label, score=s))

    scored.sort(key=lambda x: x.score, reverse=True)
    for candidate in scored:
        if _validate_event(candidate.label, sentence):
            return candidate
    return None


def detect_commitment_level(sentence: str) -> str:
    data = load_business_events()
    return detect_commitment(sentence, data.get("commitment_modifiers", {}))
