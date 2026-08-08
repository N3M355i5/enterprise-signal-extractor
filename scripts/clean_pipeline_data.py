"""
Remove duplicate / stale pipeline data — keep one clean latest version.

Usage:
  python scripts/clean_pipeline_data.py --dry-run
  python scripts/clean_pipeline_data.py --keep-version 4 --reaggregate
  python scripts/clean_pipeline_data.py --auto-version --reaggregate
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


def _version_counts(db: PostgresDB, table: str, col: str = "pipeline_version") -> list[tuple[str, int]]:
    db.cur.execute(
        f"SELECT {col}, COUNT(*)::bigint FROM {table} GROUP BY {col} ORDER BY {col}"
    )
    return [(str(r[0]), int(r[1])) for r in db.cur.fetchall()]


def _pick_auto_version(db: PostgresDB) -> str:
    """Version with the most extracted_signals rows; tie-break numerically higher."""
    counts = _version_counts(db, "extracted_signals")
    if not counts:
        return PIPELINE_VERSION
    best = max(counts, key=lambda x: (x[1], int(x[0]) if x[0].isdigit() else 0))
    return best[0]


def _report(db: PostgresDB, title: str):
    print(f"\n{title}")
    print("-" * 50)
    for label, table in [
        ("extracted_signals", "extracted_signals"),
        ("article_signal_scores", "article_signal_scores"),
        ("signals (companies)", "signals"),
        ("article_relevance", "article_relevance"),
    ]:
        db.cur.execute(f"SELECT COUNT(*) FROM {table}")
        total = db.cur.fetchone()[0]
        print(f"  {label}: {total:,} rows")

    es = _version_counts(db, "extracted_signals")
    if es:
        print("  extracted_signals by version:")
        for v, n in es:
            print(f"    v{v}: {n:,}")

    ass = _version_counts(db, "article_signal_scores")
    if ass:
        print("  article_signal_scores by version:")
        for v, n in ass:
            print(f"    v{v}: {n:,}")

    db.cur.execute(
        """
        SELECT COUNT(*) FROM (
          SELECT sentence_id, canonical_signal, pipeline_version
          FROM extracted_signals
          GROUP BY 1, 2, 3
          HAVING COUNT(*) > 1
        ) d
        """
    )
    dup = db.cur.fetchone()[0]
    print(f"  duplicate (sentence_id, canonical_signal, version) groups: {dup:,}")


def clean(db: PostgresDB, keep_version: str, *, reaggregate: bool, dry_run: bool) -> int:
    _report(db, "BEFORE")

    db.cur.execute(
        "SELECT COUNT(*) FROM extracted_signals WHERE pipeline_version = %s", (keep_version,)
    )
    keep_es = db.cur.fetchone()[0]
    if keep_es == 0:
        print(f"\nERROR: No extracted_signals for pipeline version {keep_version!r}.")
        print("Run extract_signals.py first or pick another --keep-version / --auto-version.")
        return 1

    db.cur.execute(
        "SELECT COUNT(*) FROM extracted_signals WHERE pipeline_version IS DISTINCT FROM %s",
        (keep_version,),
    )
    drop_es_old = db.cur.fetchone()[0]

    db.cur.execute(
        """
        SELECT COUNT(*) FROM (
          SELECT sentence_id, canonical_signal
          FROM extracted_signals
          WHERE pipeline_version = %s
          GROUP BY 1, 2
          HAVING COUNT(*) > 1
        ) d
        """,
        (keep_version,),
    )
    dup_es = db.cur.fetchone()[0]

    db.cur.execute(
        "SELECT COUNT(*) FROM article_signal_scores WHERE pipeline_version IS DISTINCT FROM %s",
        (keep_version,),
    )
    drop_ass_old = db.cur.fetchone()[0]

    db.cur.execute(
        """
        SELECT COUNT(*) FROM extracted_signals es
        WHERE es.pipeline_version = %s
          AND NOT EXISTS (
            SELECT 1 FROM article_signal_scores ass
            WHERE ass.article_id = es.article_id AND ass.pipeline_version = %s
          )
        """,
        (keep_version, keep_version),
    )
    orphan_es = db.cur.fetchone()[0]

    db.cur.execute("SELECT COUNT(*) FROM signals")
    signals_before = db.cur.fetchone()[0]

    print(f"\nPLAN (keep pipeline v{keep_version})")
    print(f"  Delete {drop_es_old:,} extracted_signals (other versions)")
    print(f"  Dedupe {dup_es:,} duplicate groups within v{keep_version}")
    print(f"  Delete {orphan_es:,} orphan extracted_signals (no article score)")
    print(f"  Delete {drop_ass_old:,} article_signal_scores (other versions)")
    print(f"  Rebuild signals table ({signals_before:,} company rows → re-aggregate)")

    if dry_run:
        print("\nDry run — no changes made.")
        return 0

    # 1. Remove old pipeline versions
    db.cur.execute(
        "DELETE FROM extracted_signals WHERE pipeline_version IS DISTINCT FROM %s",
        (keep_version,),
    )
    deleted_old_es = db.cur.rowcount

    db.cur.execute(
        "DELETE FROM article_signal_scores WHERE pipeline_version IS DISTINCT FROM %s",
        (keep_version,),
    )
    deleted_old_ass = db.cur.rowcount

    # 2. Dedupe within kept version (keep highest confidence, then latest row id)
    db.cur.execute(
        """
        DELETE FROM extracted_signals es
        WHERE es.pipeline_version = %s
          AND es.signal_row_id NOT IN (
            SELECT DISTINCT ON (sentence_id, canonical_signal) signal_row_id
            FROM extracted_signals
            WHERE pipeline_version = %s
            ORDER BY sentence_id, canonical_signal, confidence DESC, signal_row_id DESC
          )
        """,
        (keep_version, keep_version),
    )
    deduped = db.cur.rowcount

    # 3. Orphan sentence signals without article-level score
    db.cur.execute(
        """
        DELETE FROM extracted_signals es
        WHERE es.pipeline_version = %s
          AND NOT EXISTS (
            SELECT 1 FROM article_signal_scores ass
            WHERE ass.article_id = es.article_id AND ass.pipeline_version = %s
          )
        """,
        (keep_version, keep_version),
    )
    deleted_orphans = db.cur.rowcount

    db.conn.commit()
    print(f"\nDeleted {deleted_old_es:,} old-version extracted_signals")
    print(f"Deleted {deleted_old_ass:,} old-version article_signal_scores")
    print(f"Deduped {deduped:,} duplicate extracted_signals")
    print(f"Deleted {deleted_orphans:,} orphan extracted_signals")

    if reaggregate:
        db.cur.execute(
            """
            SELECT DISTINCT company_id FROM article_signal_scores
            WHERE pipeline_version = %s
            """,
            (keep_version,),
        )
        company_ids = {row[0] for row in db.cur.fetchall()}

        # Remove company rows with no v{keep} article scores
        db.cur.execute(
            """
            DELETE FROM signals
            WHERE company_id NOT IN (
              SELECT DISTINCT company_id FROM article_signal_scores
              WHERE pipeline_version = %s
            )
            """,
            (keep_version,),
        )
        removed_companies = db.cur.rowcount
        db.conn.commit()
        print(f"Removed {removed_companies:,} stale company rows from signals")

        print(f"Re-aggregating {len(company_ids):,} companies...")
        aggregate_companies(db, company_ids)
        db.conn.commit()

    _report(db, "AFTER")
    print(f"\nDone. Single clean dataset at pipeline v{keep_version}.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean duplicate pipeline data; keep one version.")
    parser.add_argument(
        "--keep-version",
        default=None,
        help=f"Pipeline version to keep (default: {PIPELINE_VERSION} or --auto-version)",
    )
    parser.add_argument(
        "--auto-version",
        action="store_true",
        help="Keep the version with the most extracted_signals rows",
    )
    parser.add_argument(
        "--reaggregate",
        action="store_true",
        help="Rebuild signals table from cleaned article_signal_scores",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    db = PostgresDB()
    try:
        if args.auto_version:
            keep = _pick_auto_version(db)
            print(f"Auto-selected pipeline version: {keep}")
        else:
            keep = args.keep_version or PIPELINE_VERSION

        return clean(db, keep, reaggregate=args.reaggregate, dry_run=args.dry_run)
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
