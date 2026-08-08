"""Map canonical signals into the five columns on the signals table."""

from __future__ import annotations

# Bucket keys match signals table columns (without _signal suffix in mapping)
BUCKET_SIGNAL_COLUMNS = {
    "ai": "ai_signal",
    "cloud": "cloud_signal",
    "growth": "growth_signal",
    "innovation": "innovation_signal",
    "hiring": "hiring_signal",
}

# Canonical signal id → bucket
CANONICAL_TO_BUCKET: dict[str, str] = {
    "Enterprise_AI_Investment": "ai",
    "Enterprise_AI_Adoption": "ai",
    "Generative_AI_Investment": "ai",
    "Generative_AI_Adoption": "ai",
    "AI_Innovation_Program": "innovation",
    "AI_Partnership": "ai",
    "Cloud_Modernization": "cloud",
    "Cloud_Investment": "cloud",
    "Cloud_Adoption": "cloud",
    "Cloud_Partnership": "cloud",
    "Hybrid_Cloud_Strategy": "cloud",
    "Data_Platform_Investment": "cloud",
    "Analytics_Platform_Investment": "cloud",
    "Predictive_Maintenance_Adoption": "growth",
    "Asset_Management_Modernization": "growth",
    "Digital_Twin_Deployment": "innovation",
    "Supply_Chain_Digitalization": "growth",
    "Supply_Chain_Investment": "growth",
    "Cybersecurity_Investment": "growth",
    "Cybersecurity_Modernization": "growth",
    "Automation_Expansion": "growth",
    "IoT_Platform_Adoption": "innovation",
    "ERP_Modernization": "growth",
    "Sustainability_Tech_Investment": "growth",
    "Healthcare_IT_Modernization": "growth",
    "Smart_Manufacturing_Investment": "growth",
    "Technology_Talent_Expansion": "hiring",
    "Technology_Acquisition": "growth",
    "Strategic_Tech_Partnership": "innovation",
    "Operational_Tech_Need": "growth",
    "Compliance_Driven_Tech": "growth",
    "Digital_Transformation_Initiative": "cloud",
    "Innovation_Lab_Launch": "innovation",
    "Tech_Expansion": "growth",
    "Unclassified_Tech_Signal": "growth",
}


def bucket_scores(signal_breakdown: dict[str, float]) -> dict[str, float]:
    """
    Collapse canonical signal scores into five bucket scores (0–100 scale).
    Uses max score per bucket × 100.
    """
    buckets = {k: 0.0 for k in BUCKET_SIGNAL_COLUMNS}
    for canonical, score in signal_breakdown.items():
        bucket = CANONICAL_TO_BUCKET.get(canonical, "growth")
        buckets[bucket] = max(buckets[bucket], float(score))
    return {k: round(v * 100, 2) for k, v in buckets.items()}
