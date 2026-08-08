"""
Build IBM product / semantic reference from semantic_index - Big.json.

Usage:
  python scripts/build_ibm_product_map.py
  python scripts/build_ibm_product_map.py --input "../semantic-news-scraper/data/semantic_index - Big.json"
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.settings import IBM_SEMANTIC_INDEX_BIG

# Map scraper semantics → extractor technology_context (best effort)
SEMANTIC_TO_TECH = {
    "generative ai": "Generative_AI",
    "artificial intelligence": "Artificial_Intelligence",
    "enterprise ai": "Artificial_Intelligence",
    "financial ai": "Artificial_Intelligence",
    "banking ai": "Artificial_Intelligence",
    "healthcare ai": "Healthcare_IT",
    "clinical ai": "Healthcare_IT",
    "medical ai": "Healthcare_IT",
    "manufacturing ai": "Manufacturing_IT",
    "industrial ai": "Manufacturing_IT",
    "predictive maintenance": "Predictive_Maintenance",
    "predictive ai": "Predictive_Maintenance",
    "supply chain ai": "Supply_Chain",
    "supply chain": "Supply_Chain",
    "logistics ai": "Supply_Chain",
    "fraud detection": "Cybersecurity",
    "payment security": "Cybersecurity",
    "aml": "Cybersecurity",
    "governance": "Cybersecurity",
    "grc": "Cybersecurity",
    "regulatory compliance": "Cybersecurity",
    "core banking": "ERP",
    "bank modernization": "ERP",
    "digital banking": "Analytics",
    "asset management": "Asset_Management",
    "cloud": "Cloud",
    "automation": "Automation",
    "iot": "IoT",
    "digital twin": "Digital_Twin",
    "sustainability": "Sustainability",
    "erp": "ERP",
}


def infer_tech_context(semantic: str) -> str:
    s = semantic.lower().strip()
    if s in SEMANTIC_TO_TECH:
        return SEMANTIC_TO_TECH[s]
    for key, val in SEMANTIC_TO_TECH.items():
        if key in s or s in key:
            return val
    if "ai" in s:
        return "Artificial_Intelligence"
    if "cloud" in s:
        return "Cloud"
    if "supply" in s or "logistic" in s:
        return "Supply_Chain"
    return "Artificial_Intelligence"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(IBM_SEMANTIC_INDEX_BIG))
    parser.add_argument("--output", default=str(ROOT / "taxonomy" / "ibm_semantic_products.yaml"))
    args = parser.parse_args()

    in_path = Path(args.input)
    if not in_path.exists():
        print(f"Not found: {in_path}")
        return 1

    data = json.loads(in_path.read_text(encoding="utf-8"))
    entries = []
    products_set: set[str] = set()

    for industry, semantics in data.items():
        for semantic, products in semantics.items():
            tech = infer_tech_context(semantic)
            for product in products:
                products_set.add(product)
            entries.append(
                {
                    "industry": industry,
                    "semantic": semantic,
                    "technology_context": tech,
                    "ibm_products": products,
                }
            )

    out = {
        "version": 1,
        "source": str(in_path.name),
        "entry_count": len(entries),
        "product_count": len(products_set),
        "semantics": entries,
    }

    out_path = Path(args.output)
    out_path.write_text(yaml.dump(out, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"Wrote {len(entries)} semantics, {len(products_set)} products -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
