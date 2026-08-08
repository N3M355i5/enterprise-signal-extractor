"""
Split articles into sentences and persist to PostgreSQL.

Usage:
  python pipeline/split_articles.py --limit 100
  python pipeline/split_articles.py              # all unprocessed articles
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from database.postgres import PostgresDB
from models.sentence import ArticleSentence
from preprocessing.sentence_splitter import SentenceSplitter


def split_and_store(db: PostgresDB, articles, splitter: SentenceSplitter) -> tuple[int, int, list[str]]:
    total_sentences = 0
    failed: list[str] = []

    for article in articles:
        try:
            raw = splitter.split(article)
            rows = [
                ArticleSentence(
                    article_id=article.article_id,
                    company_id=article.company_id,
                    sentence_index=i,
                    sentence_text=text,
                    char_count=len(text),
                )
                for i, text in enumerate(raw)
            ]
            db.save_sentences(rows)
            total_sentences += len(rows)
            print(f"  article {article.article_id}: {len(rows)} sentences ({len(article.text or '')} chars)")
        except Exception as exc:
            failed.append(article.article_id)
            print(f"  article {article.article_id}: FAILED ({exc})")

    return total_sentences, len(failed), failed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--company-id", default=None)
    parser.add_argument("--reprocess", action="store_true", help="Re-split even if sentences exist")
    args = parser.parse_args()

    db = PostgresDB()
    splitter = SentenceSplitter()

    try:
        run_id = db.start_extraction_run()
        articles = db.get_articles(
            limit=args.limit,
            company_id=args.company_id,
            skip_processed=not args.reprocess,
        )

        print(f"Processing {len(articles)} articles (run_id={run_id})")
        count, fail_count, failed_ids = split_and_store(db, articles, splitter)

        status = "ok" if fail_count == 0 else "partial"
        db.finish_extraction_run(
            run_id=run_id,
            status=status,
            articles_processed=len(articles),
            sentences_written=count,
            signals_written=0,
            error_message=f"{fail_count} failed" if fail_count else None,
        )
        print(f"Done. {count} sentences written to article_sentences.")
        if failed_ids:
            print(f"Warning: {fail_count} article(s) failed: {', '.join(failed_ids[:5])}")
        return 0 if fail_count == 0 else 1
    except Exception as exc:
        print(f"Error: {exc}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
