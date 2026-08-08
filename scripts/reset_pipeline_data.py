"""
Reset extracted signal rows to a single pipeline version and optionally re-aggregate companies.

Usage:
  python scripts/reset_pipeline_data.py --pipeline-version 3 --reaggregate
  python scripts/reset_pipeline_data.py --pipeline-version 3 --dry-run
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.settings import PIPELINE_VERSION
from database.postgres import PostgresDB
from pipeline.extract_signals import aggregate_companies


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--pipeline-version",
        default=PIPELINE_VERSION,
        help="Keep only this pipeline_version in extracted_signals / article_signal_scores",
    )
    parser.add_argument(
        "--reaggregate",
        action="store_true",
        help="Re-build signals table from remaining article_signal_scores",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    ver = args.pipeline_version

    db = PostgresDB()
    try:
        db.cur.execute("SELECT COUNT(*) FROM extracted_signals")
        before_es = db.cur.fetchone()[0]
        db.cur.execute("SELECT COUNT(*) FROM extracted_signals WHERE pipeline_version = %s", (ver,))
        keep_es = db.cur.fetchone()[0]

        db.cur.execute("SELECT COUNT(*) FROM article_signal_scores")
        before_as = db.cur.fetchone()[0]
        db.cur.execute(
            "SELECT COUNT(*) FROM article_signal_scores WHERE pipeline_version = %s", (ver,)
        )
        keep_as = db.cur.fetchone()[0]

        print(f"extracted_signals: {before_es} total → keep {keep_es} (v{ver})")
        print(f"article_signal_scores: {before_as} total → keep {keep_as} (v{ver})")

        if args.dry_run:
            print("Dry run — no changes made.")
            return 0

        db.cur.execute(
            "DELETE FROM extracted_signals WHERE pipeline_version IS DISTINCT FROM %s", (ver,)
        )
        deleted_es = db.cur.rowcount
        db.cur.execute(
            "DELETE FROM article_signal_scores WHERE pipeline_version IS DISTINCT FROM %s", (ver,)
        )
        deleted_as = db.cur.rowcount
        db.conn.commit()
        print(f"Deleted {deleted_es} extracted_signals, {deleted_as} article_signal_scores rows.")

        if args.reaggregate:
            db.cur.execute(
                """
                SELECT DISTINCT company_id
                FROM article_signal_scores
                WHERE pipeline_version = %s
                """,
                (ver,),
            )
            company_ids = {row[0] for row in db.cur.fetchall()}
            print(f"Re-aggregating {len(company_ids)} companies...")
            aggregate_companies(db, company_ids)
            db.conn.commit()
            print("Done.")

        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
