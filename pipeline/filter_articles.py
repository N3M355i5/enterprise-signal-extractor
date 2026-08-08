"""
Assess article–company relevance and persist to article_relevance.

Run before extract_signals (or let extract_signals call this automatically).

Usage:
  python pipeline/filter_articles.py --limit 100
  python pipeline/filter_articles.py              # all articles with sentences
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.settings import PIPELINE_VERSION, RELEVANCE_MODE
from database.postgres import PostgresDB
from filters.article_relevance import RelevanceMode, assess_article_relevance


def assess_one(db: PostgresDB, article_id: str, mode: RelevanceMode | None = None) -> tuple[bool, str]:
    ctx = db.get_article_extraction_context(article_id)
    if not ctx:
        return False, "missing_article"

    sentences = db.get_sentences_for_article(article_id)
    lead = [s.sentence_text for s in sentences[:5]]

    result = assess_article_relevance(
        company_name=ctx["company_name"],
        title=ctx["title"],
        article_text=ctx["article_text"],
        lead_sentences=lead,
        semantic=ctx["semantic"],
        product_name=ctx["product_name"],
        mode=mode or RELEVANCE_MODE,
    )

    db.save_article_relevance(
        article_id=article_id,
        company_id=ctx["company_id"],
        is_relevant=result.is_relevant,
        relevance_score=result.score,
        mention_count=result.mention_count,
        title_match=result.title_match,
        lead_match=result.lead_match,
        reject_reason=result.reject_reason,
        reasons=result.reasons,
    )

    if not result.is_relevant:
        db.clear_extraction_for_article(article_id)

    status = "relevant" if result.is_relevant else f"SKIP ({result.reject_reason})"
    return result.is_relevant, status


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--reassess", action="store_true", help="Re-run even if already assessed")
    parser.add_argument(
        "--mode",
        choices=["lenient", "balanced", "strict"],
        default=None,
        help="lenient (default): keep scraper hits. strict: high precision.",
    )
    args = parser.parse_args()
    mode = args.mode or RELEVANCE_MODE

    db = PostgresDB()
    try:
        article_ids = db.get_articles_with_sentences(limit=args.limit)
        if not article_ids:
            print("No articles with sentences. Run split_articles.py first.")
            return 1

        relevant = 0
        skipped = 0

        print(f"Assessing relevance for {len(article_ids)} articles (mode={mode})...")
        for aid in article_ids:
            if not args.reassess:
                existing = db.get_article_relevance(aid)
                if existing:
                    if existing["is_relevant"]:
                        relevant += 1
                    else:
                        skipped += 1
                    continue

            ok, status = assess_one(db, aid, mode=mode)
            if ok:
                relevant += 1
            else:
                skipped += 1
            print(f"  {aid}: {status}")

        print(f"\nDone. relevant={relevant}, skipped={skipped}")
        print("Run: python pipeline/extract_signals.py")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
