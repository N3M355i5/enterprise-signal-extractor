"""
Refresh ibm-intelligent-sales-funnel datasets/crunchbase-dataset.csv from PostgreSQL companies.

Tier 1 sync: no funnel code changes — only updates the CSV file the funnel already reads.

Usage:
  python scripts/sync_crunchbase_csv.py
  python scripts/sync_crunchbase_csv.py --dry-run
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FUNNEL_ROOT = ROOT.parent / "ibm-intelligent-sales-funnel"
CRUNCHBASE_CSV = FUNNEL_ROOT / "datasets" / "crunchbase-dataset.csv"

sys.path.insert(0, str(ROOT))

from database.postgres import PostgresDB

# Column order must match existing crunchbase-dataset.csv (funnel crunchbase.ts).
CSV_COLUMNS = [
    "company_id",
    "company_name",
    "website",
    "industry",
    "country",
    "employee_count",
    "revenue_band",
    "company_description",
    "created_at",
    "updated_at",
    "city",
    "region",
    "founded_date",
    "funding_stage",
    "funding_total_usd",
    "last_funding_date",
    "categories",
    "industry_group",
]


def _load_csv_names(path: Path) -> set[str]:
    if not path.exists():
        return set()
    with path.open(encoding="utf-8", newline="") as f:
        return {
            (row.get("company_name") or "").strip().lower()
            for row in csv.DictReader(f)
            if (row.get("company_name") or "").strip()
        }


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S.%f")
    return str(value)


def fetch_companies(db: PostgresDB) -> list[dict[str, str]]:
    db.cur.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'companies'
        """
    )
    db_cols = {row[0] for row in db.cur.fetchall()}
    missing = [c for c in CSV_COLUMNS if c not in db_cols]
    if missing:
        raise RuntimeError(
            f"companies table missing columns required for CSV export: {missing}. "
            f"Available: {sorted(db_cols)}"
        )

    cols_sql = ", ".join(CSV_COLUMNS)
    db.cur.execute(
        f"""
        SELECT {cols_sql}
        FROM companies
        WHERE company_name IS NOT NULL AND TRIM(company_name) <> ''
        ORDER BY company_name
        """
    )
    rows = []
    for record in db.cur.fetchall():
        row = {col: _cell(val) for col, val in zip(CSV_COLUMNS, record, strict=True)}
        rows.append(row)
    return rows


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync crunchbase-dataset.csv from PostgreSQL")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and report counts only; do not write CSV",
    )
    parser.add_argument(
        "--output",
        default=str(CRUNCHBASE_CSV),
        help=f"Output CSV path (default: {CRUNCHBASE_CSV})",
    )
    args = parser.parse_args()
    out_path = Path(args.output)

    if not out_path.parent.exists() and not args.dry_run:
        print(f"ERROR: output directory missing: {out_path.parent}")
        return 1

    db = PostgresDB()
    try:
        rows = fetch_companies(db)
    finally:
        db.close()

    old_names = _load_csv_names(out_path)
    new_names = {(r["company_name"] or "").strip().lower() for r in rows if r.get("company_name")}
    added = sorted(new_names - old_names)
    removed = sorted(old_names - new_names)

    print("=" * 60)
    print("CRUNCHBASE CSV SYNC (Tier 1)")
    print("=" * 60)
    print(f"  Source:     PostgreSQL companies")
    print(f"  Target:     {out_path}")
    print(f"  Old rows:   {len(old_names)}")
    print(f"  New rows:   {len(rows)}")
    print(f"  Added:      {len(added)}")
    print(f"  Removed:    {len(removed)}")
    if added[:5]:
        print(f"  Sample added:   {', '.join(added[:5])}")
    if removed[:5]:
        print(f"  Sample removed: {', '.join(removed[:5])}")

    if args.dry_run:
        print("\nDry run — no file written.")
        return 0

    if out_path.exists():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = out_path.with_name(f"{out_path.stem}.backup_{stamp}{out_path.suffix}")
        shutil.copy2(out_path, backup)
        print(f"\n  Backup:     {backup}")

    write_csv(out_path, rows)
    print(f"\nWrote {len(rows)} rows to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
