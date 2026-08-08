"""Map canonical signals to IBM products using ibm_semantic_products.yaml."""

from __future__ import annotations

import functools
from pathlib import Path

import yaml

from config.settings import TAXONOMY_DIR
from taxonomy.loader import load_technology_contexts

_MAP_PATH = TAXONOMY_DIR / "ibm_semantic_products.yaml"


@functools.lru_cache(maxsize=1)
def load_semantic_product_map() -> dict | None:
    if not _MAP_PATH.exists():
        return None
    with open(_MAP_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def ibm_products_for_signal(canonical_signal: str, technology_context: str) -> list[str]:
    """
    Return IBM product names relevant to a canonical signal.
    Uses technology_context → semantics in generated map.
    """
    data = load_semantic_product_map()
    if not data:
        return []

    tech = technology_context.replace("*", "").strip() or ""
    products: list[str] = []
    seen: set[str] = set()

    for entry in data.get("semantics", []):
        if entry.get("technology_context") != tech and tech not in ("none", ""):
            # also match if signal name contains semantic keyword
            sem = entry.get("semantic", "").lower()
            if sem and sem not in canonical_signal.lower().replace("_", " "):
                continue
        for p in entry.get("ibm_products", []):
            if p not in seen:
                seen.add(p)
                products.append(p)

    return products[:8]


def aggregate_ibm_product_scores(
    signal_breakdown: dict[str, float],
    signal_tech_map: dict[str, str],
) -> dict[str, float]:
    """signal_id → tech_context; output product → max score."""
    out: dict[str, float] = {}
    for signal_id, score in signal_breakdown.items():
        tech = signal_tech_map.get(signal_id, "")
        for product in ibm_products_for_signal(signal_id, tech):
            out[product] = max(out.get(product, 0), score)
    return {k: round(v, 3) for k, v in sorted(out.items(), key=lambda x: -x[1])[:15]}
