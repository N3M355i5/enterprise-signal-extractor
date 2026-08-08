"""
Signal distribution report — rule-based extractor performance.

Usage:
  python scripts/signal_distribution_report.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from database.postgres import PostgresDB


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--pipeline-version",
        default=None,
        help="Filter extracted_signals stats to this pipeline version only",
    )
    args = parser.parse_args()
    ver_filter = args.pipeline_version
    ver_sql = " AND pipeline_version = %s" if ver_filter else ""
    ver_params = (ver_filter,) if ver_filter else ()

    db = PostgresDB()
    cur = db.cur

    def section(title: str):
        print()
        print("=" * 60)
        print(title + (f" (pipeline v{ver_filter})" if ver_filter else ""))
        print("=" * 60)

    section("OVERVIEW")
    queries = [
        ("Relevant articles", "SELECT COUNT(*) FROM article_relevance WHERE is_relevant = TRUE", ()),
        ("Skipped articles", "SELECT COUNT(*) FROM article_relevance WHERE is_relevant = FALSE", ()),
        (
            "Articles with ≥1 signal",
            f"SELECT COUNT(DISTINCT article_id) FROM extracted_signals WHERE 1=1{ver_sql}",
            ver_params,
        ),
        (
            "Total extracted signals",
            f"SELECT COUNT(*) FROM extracted_signals WHERE 1=1{ver_sql}",
            ver_params,
        ),
        ("Companies scored", "SELECT COUNT(*) FROM signals", ()),
        (
            "Avg signals / article (with signals)",
            f"""SELECT ROUND(AVG(cnt)::numeric, 2) FROM (
              SELECT COUNT(*) cnt FROM extracted_signals WHERE 1=1{ver_sql} GROUP BY article_id
            ) t""",
            ver_params,
        ),
    ]
    for label, sql, params in queries:
        cur.execute(sql, params)
        print(f"  {label}: {cur.fetchone()[0]}")

    section("CONFIDENCE DISTRIBUTION")
    cur.execute(
        f"""
        SELECT bucket, COUNT(*) FROM (
          SELECT CASE
            WHEN confidence < 0.50 THEN '0.45-0.50 (low)'
            WHEN confidence < 0.60 THEN '0.50-0.60'
            WHEN confidence < 0.70 THEN '0.60-0.70'
            WHEN confidence < 0.80 THEN '0.70-0.80'
            ELSE '0.80+ (high)'
          END AS bucket, confidence FROM extracted_signals WHERE 1=1{ver_sql}
        ) x GROUP BY bucket ORDER BY MIN(confidence)
        """,
        ver_params,
    )
    for bucket, n in cur.fetchall():
        print(f"  {bucket}: {n:,}")

    section("TOP CANONICAL SIGNALS")
    cur.execute(
        f"""
        SELECT canonical_signal, COUNT(*),
               ROUND(AVG(confidence)::numeric, 3),
               ROUND(MAX(confidence)::numeric, 3)
        FROM extracted_signals WHERE 1=1{ver_sql}
        GROUP BY canonical_signal ORDER BY COUNT(*) DESC LIMIT 20
        """,
        ver_params,
    )
    for sig, n, avg_c, max_c in cur.fetchall():
        print(f"  {sig:<42} n={n:>5}  avg={avg_c}  max={max_c}")

    section("BUSINESS EVENTS")
    cur.execute(
        f"""
        SELECT business_event, COUNT(*), ROUND(AVG(confidence)::numeric, 3)
        FROM extracted_signals WHERE 1=1{ver_sql}
        GROUP BY business_event ORDER BY COUNT(*) DESC
        """,
        ver_params,
    )
    for ev, n, avg_c in cur.fetchall():
        print(f"  {ev:<25} {n:>6}  avg_conf={avg_c}")

    section("TECHNOLOGY CONTEXTS")
    cur.execute(
        f"""
        SELECT technology_context, COUNT(*), ROUND(AVG(confidence)::numeric, 3)
        FROM extracted_signals WHERE 1=1{ver_sql}
        GROUP BY technology_context ORDER BY COUNT(*) DESC LIMIT 15
        """,
        ver_params,
    )
    for ctx, n, avg_c in cur.fetchall():
        print(f"  {ctx:<25} {n:>6}  avg_conf={avg_c}")

    section("COMPANY SCORE DISTRIBUTION")
    cur.execute(
        """
        SELECT bucket, COUNT(*) FROM (
          SELECT CASE
            WHEN (signal_metadata->>'company_score')::float < 0.2 THEN '0.00-0.20'
            WHEN (signal_metadata->>'company_score')::float < 0.4 THEN '0.20-0.40'
            WHEN (signal_metadata->>'company_score')::float < 0.6 THEN '0.40-0.60'
            WHEN (signal_metadata->>'company_score')::float < 0.8 THEN '0.60-0.80'
            ELSE '0.80+'
          END AS bucket,
          (signal_metadata->>'company_score')::float AS sc
          FROM signals WHERE signal_metadata IS NOT NULL
        ) x GROUP BY bucket ORDER BY MIN(sc)
        """
    )
    for bucket, n in cur.fetchall():
        print(f"  {bucket}: {n:,} companies")

    section("RELEVANT ARTICLES WITH ZERO SIGNALS")
    zero_sql = f"""
        SELECT COUNT(*) FROM article_relevance ar
        WHERE ar.is_relevant = TRUE
          AND NOT EXISTS (
            SELECT 1 FROM extracted_signals es
            WHERE es.article_id = ar.article_id{' AND es.pipeline_version = %s' if ver_filter else ''}
          )
    """
    cur.execute(zero_sql, ver_params if ver_filter else ())
    print(f"  {cur.fetchone()[0]:,}")

    db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
