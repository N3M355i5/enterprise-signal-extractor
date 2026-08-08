"""
Sample ~100 sentences from PostgreSQL for manual evaluation labeling.

Usage:
  python scripts/sample_labeling_sentences.py --output datasets/evaluation/labeling_sheet.csv --count 100

Stratifies by:
  - articles with keyword hits (likely positives)
  - random articles (likely negatives / hard cases)
"""

from __future__ import annotations

import argparse
import csv
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from database.postgres import PostgresDB
from preprocessing.sentence_splitter import SentenceSplitter
from taxonomy.loader import load_business_events, load_technology_contexts

POSITIVE_HINTS = re.compile(
    r"\b(invest|deploy|adopt|moderniz|partnership|acqui|hiring|cloud|"
    r"artificial intelligence|generative ai|predictive maintenance|digital twin|"
    r"supply chain|cybersecurity|automation|iot|erp|sustainability)\b",
    re.IGNORECASE,
)


def collect_keyword_pool(articles, splitter, max_candidates: int = 800):
    pool = []
    for article in articles:
        for sent in splitter.split(article):
            if POSITIVE_HINTS.search(sent):
                pool.append((article, sent, "keyword_hit"))
                if len(pool) >= max_candidates:
                    return pool
    return pool


def collect_random_pool(articles, splitter, max_candidates: int = 800):
    pool = []
    for article in articles:
        sents = splitter.split(article)
        if not sents:
            continue
        sent = random.choice(sents)
        pool.append((article, sent, "random"))
        if len(pool) >= max_candidates:
            return pool
    return pool


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="datasets/evaluation/labeling_sheet.csv")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--article-limit", type=int, default=2000)
    args = parser.parse_args()

    random.seed(args.seed)
    load_business_events()
    load_technology_contexts()

    db = PostgresDB()
    splitter = SentenceSplitter()

    try:
        articles = db.get_articles(limit=args.article_limit)
        if not articles:
            print("No articles returned from database.")
            return 1

        pos_target = int(args.count * 0.6)
        neg_target = args.count - pos_target

        pos_pool = collect_keyword_pool(articles, splitter)
        neg_pool = collect_random_pool(articles, splitter)

        random.shuffle(pos_pool)
        random.shuffle(neg_pool)

        selected = pos_pool[:pos_target] + neg_pool[:neg_target]
        random.shuffle(selected)
        selected = selected[: args.count]

        out_path = ROOT / args.output
        out_path.parent.mkdir(parents=True, exist_ok=True)

        fieldnames = [
            "sample_id",
            "article_id",
            "company_id",
            "publication_date",
            "source",
            "sample_strategy",
            "sentence",
            "label_valid_signal",
            "label_business_event",
            "label_technology_context",
            "label_commitment",
            "label_canonical_signal",
            "label_notes",
            "predicted_business_event",
            "predicted_technology_context",
            "predicted_canonical_signal",
            "predicted_confidence",
        ]

        with open(out_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for i, (article, sentence, strategy) in enumerate(selected, start=1):
                writer.writerow(
                    {
                        "sample_id": f"S{i:03d}",
                        "article_id": article.article_id,
                        "company_id": article.company_id,
                        "publication_date": article.publication_date,
                        "source": article.source,
                        "sample_strategy": strategy,
                        "sentence": sentence,
                        "label_valid_signal": "",
                        "label_business_event": "",
                        "label_technology_context": "",
                        "label_commitment": "",
                        "label_canonical_signal": "",
                        "label_notes": "",
                        "predicted_business_event": "",
                        "predicted_technology_context": "",
                        "predicted_canonical_signal": "",
                        "predicted_confidence": "",
                    }
                )

        print(f"Wrote {len(selected)} sentences to {out_path}")
        print(f"  keyword_hit target: {pos_target}, random target: {neg_target}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
