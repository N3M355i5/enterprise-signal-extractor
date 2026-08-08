"""Smoke test: read integration JSON for top-scored company (Test 1)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from database.postgres import PostgresDB


def main() -> int:
    db = PostgresDB()
    try:
        db.cur.execute(
            """
            SELECT s.company_id, c.company_name
            FROM signals s
            JOIN companies c ON c.company_id = s.company_id
            ORDER BY (s.signal_metadata->>'company_score')::float DESC NULLS LAST
            LIMIT 1
            """
        )
        row = db.cur.fetchone()
        if not row:
            print("FAIL: no rows in signals table")
            return 1

        cid, name = str(row[0]), row[1]
        payload = db.get_company_signal_output(cid) or {}
        payload["company_name"] = name

        required = [
            "company_score",
            "news_signal_score",
            "top_evidence",
            "signal_scores",
            "article_count",
        ]
        missing = [k for k in required if k not in payload or payload[k] in (None, "", [])]
        if missing and missing != ["top_evidence"]:  # top_evidence can be [] for edge cases
            print("WARN: missing or empty fields:", missing)

        print("=== INTEGRATION JSON (Test 1) ===")
        print(json.dumps(payload, indent=2, default=str))

        ok = payload.get("company_score") is not None and payload.get("news_signal_score") is not None
        print("\nRESULT:", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
