"""
Fill predicted_* columns in a labeling CSV using the current rule pipeline.

Usage:
  python scripts/fill_predictions.py datasets/evaluation/labeling_sheet.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from database.postgres import PostgresDB
from eval.sentence_predictor import predict_sentence


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("csv_path", nargs="?", default="datasets/evaluation/labeling_sheet.csv")
    parser.add_argument("--output", default=None, help="Defaults to overwriting input")
    args = parser.parse_args()

    in_path = ROOT / args.csv_path
    out_path = ROOT / (args.output or args.csv_path)

    with open(in_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        print("Empty CSV")
        return 1

    db = PostgresDB()
    company_cache: dict[str, str] = {}

    try:
        for row in rows:
            cid = row.get("company_id", "")
            if cid and cid not in company_cache:
                ctx = db.get_article_extraction_context(row.get("article_id", ""))
                company_cache[cid] = ctx["company_name"] if ctx else ""

            company = company_cache.get(cid, "")
            pred = predict_sentence(
                row["sentence"],
                company_name=company or None,
                source=row.get("source", ""),
                require_subject=bool(company),
            )

            row["predicted_business_event"] = pred.business_event or ""
            row["predicted_technology_context"] = pred.technology_context or ""
            row["predicted_canonical_signal"] = pred.canonical_signal or ""
            row["predicted_confidence"] = str(pred.confidence) if pred.confidence else ""

        fieldnames = list(rows[0].keys())
        with open(out_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        print(f"Wrote predictions to {out_path}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
