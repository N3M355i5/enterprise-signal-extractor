"""
Step 2: detect signals from stored sentences and write to extracted_signals + signals.

Usage:
  python pipeline/extract_signals.py --limit 100
  python pipeline/extract_signals.py --offset 1000 --limit 500 --quiet
  python pipeline/extract_signals.py --workers 4
  python pipeline/extract_signals.py --llm-verify --limit 50
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.settings import (
    LLM_ENABLED,
    LLM_REQUIRED,
    LLM_VERIFY_MIN_CONFIDENCE,
    MAX_SIGNALS_PER_ARTICLE,
    MIN_SIGNAL_CONFIDENCE,
    PIPELINE_VERSION,
    SUBJECT_MIN_SCORE,
)
from database.postgres import PostgresDB
from detectors.business_event import detect_business_event, detect_commitment_level
from detectors.technology_context import detect_technology_context
from filters.article_relevance import sentence_subject_score
from generators.signal_generator import generate_signal
from llm.config_check import ensure_llm_ready
from llm.verify_signal import verify_signal
from models.extracted_signal import ExtractedSignalRow
from pipeline.filter_articles import assess_one
from scoring.article_scorer import ExtractedSignal, article_score
from scoring.company_aggregator import company_score, company_signal_scores
from scoring.confidence import ConfidenceInputs, compute_confidence, infer_source_tier, sentence_quality_score
from scoring.ibm_products import aggregate_ibm_product_scores


def ensure_relevant(db: PostgresDB, article_id: str) -> bool:
    existing = db.get_article_relevance(article_id)
    if existing is not None:
        return existing["is_relevant"]
    ok, _ = assess_one(db, article_id)
    return ok


def process_article(
    db: PostgresDB,
    article_id: str,
    *,
    llm_verify: bool = False,
) -> tuple[list[ExtractedSignalRow], float, dict[str, float], dict[str, str], str]:
    if not ensure_relevant(db, article_id):
        rel = db.get_article_relevance(article_id)
        reason = rel.get("reject_reason") if rel else "irrelevant"
        return [], 0.0, {}, {}, f"skipped ({reason})"

    ctx = db.get_article_extraction_context(article_id)
    if not ctx:
        return [], 0.0, {}, {}, "missing context"

    sentences = db.get_sentences_for_article(article_id)
    candidates: list[tuple[ExtractedSignalRow, float]] = []
    tech_by_signal: dict[str, str] = {}

    for sent in sentences:
        event = detect_business_event(sent.sentence_text)
        if not event:
            continue

        tech = detect_technology_context(sent.sentence_text)
        tech_label = tech.label if tech else None
        tech_sc = tech.score if tech else 0.0

        generated = generate_signal(event.label, tech_label, sent.sentence_text, tech_sc)
        commitment = detect_commitment_level(sent.sentence_text)

        subj = sentence_subject_score(sent.sentence_text, ctx["company_name"])
        if subj < SUBJECT_MIN_SCORE:
            continue

        confidence = compute_confidence(
            ConfidenceInputs(
                event_score=event.score,
                tech_score=tech_sc if tech else 0.25,
                subject_score=subj,
                sentence_quality=sentence_quality_score(sent.sentence_text),
                commitment=commitment,  # type: ignore[arg-type]
                source_tier=infer_source_tier(ctx["source"]),
            )
        )
        if confidence < MIN_SIGNAL_CONFIDENCE:
            continue

        if llm_verify and confidence >= LLM_VERIFY_MIN_CONFIDENCE:
            v = verify_signal(
                company_name=ctx["company_name"],
                sentence=sent.sentence_text,
                business_event=generated.business_event,
                technology_context=generated.technology_context,
                canonical_signal=generated.canonical_signal,
                confidence=confidence,
                enabled=True,
            )
            if not v.approved:
                continue
            if v.adjusted_confidence is not None:
                confidence = v.adjusted_confidence

        row = ExtractedSignalRow(
            sentence_id=sent.sentence_id,
            article_id=article_id,
            company_id=ctx["company_id"],
            business_event=generated.business_event,
            technology_context=generated.technology_context,
            canonical_signal=generated.canonical_signal,
            commitment=commitment,
            confidence=confidence,
            evidence=sent.sentence_text,
            event_score=event.score,
            tech_score=tech_sc if tech else None,
            subject_score=subj,
            pipeline_version=PIPELINE_VERSION,
        )
        candidates.append((row, confidence))
        tech_by_signal[generated.canonical_signal] = generated.technology_context

    candidates.sort(key=lambda x: x[1], reverse=True)
    kept = candidates[:MAX_SIGNALS_PER_ARTICLE]
    rows = [r for r, _ in kept]
    scored = [ExtractedSignal(signal_id=r.canonical_signal, confidence=c) for r, c in kept]

    art_score = article_score(scored)
    breakdown: dict[str, float] = {}
    for s in scored:
        breakdown[s.signal_id] = max(breakdown.get(s.signal_id, 0), s.confidence)

    if rows:
        db.save_extracted_signals(rows)
        db.save_article_score(
            article_id=article_id,
            company_id=ctx["company_id"],
            article_score=art_score,
            signal_count=len(rows),
        )

    note = f"{len(rows)} signals, score={art_score:.3f}"
    if len(candidates) > MAX_SIGNALS_PER_ARTICLE:
        note += f" (capped from {len(candidates)})"
    return rows, art_score, breakdown, tech_by_signal, note


def _worker(article_id: str, llm_verify: bool) -> tuple[str, int, str | None, str]:
    db = PostgresDB()
    try:
        rows, _, _, _, note = process_article(db, article_id, llm_verify=llm_verify)
        company_id = rows[0].company_id if rows else None
        return article_id, len(rows), company_id, note
    finally:
        db.close()


def aggregate_companies(db: PostgresDB, company_ids: set[str]):
    for company_id in company_ids:
        articles = db.get_company_article_results(company_id)
        if not articles:
            continue

        breakdown = company_signal_scores(articles)
        score = company_score(articles, breakdown)
        evidence = db.get_top_evidence_for_company(company_id, limit=10)

        db.cur.execute(
            """
            SELECT canonical_signal, technology_context
            FROM extracted_signals
            WHERE company_id = %s
            GROUP BY canonical_signal, technology_context
            """,
            (company_id,),
        )
        tech_map = {row[0]: row[1] for row in db.cur.fetchall()}
        ibm_scores = aggregate_ibm_product_scores(breakdown, tech_map)

        db.save_company_signals(
            company_id=company_id,
            company_score=score,
            signal_breakdown=breakdown,
            article_count=len(articles),
            top_evidence=evidence,
            ibm_product_scores=ibm_scores,
        )
        print(f"  company {company_id}: score={score:.3f}, signals={len(breakdown)}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--offset", type=int, default=0, help="Skip first N articles")
    parser.add_argument("--article-id", default=None)
    parser.add_argument("--workers", type=int, default=1, help="Parallel article workers")
    parser.add_argument(
        "--llm-verify",
        action="store_true",
        help="Enable LLM verification (or set LLM_ENABLED=true)",
    )
    parser.add_argument(
        "--no-llm-verify",
        action="store_true",
        help="Force rules-only even if LLM_ENABLED=true",
    )
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--no-aggregate", action="store_true", help="Skip company aggregation")
    args = parser.parse_args()

    if args.llm_verify and args.no_llm_verify:
        print("ERROR: Cannot use both --llm-verify and --no-llm-verify.", file=sys.stderr)
        return 1

    llm_verify = (LLM_ENABLED or args.llm_verify) and not args.no_llm_verify

    if LLM_REQUIRED and not llm_verify:
        print(
            "ERROR: LLM_REQUIRED=true but LLM is disabled. Set LLM_ENABLED=true or use --llm-verify.",
            file=sys.stderr,
        )
        return 1

    if llm_verify:
        ensure_llm_ready()

    db = PostgresDB()
    try:
        if args.article_id:
            article_ids = [args.article_id]
        else:
            all_ids = db.get_articles_with_sentences(limit=None)
            article_ids = all_ids[args.offset :]
            if args.limit:
                article_ids = article_ids[: args.limit]

        if not article_ids:
            print("No articles with sentences found. Run split_articles.py first.")
            return 1

        print(
            f"Extracting signals from {len(article_ids)} articles "
            f"(pipeline v{PIPELINE_VERSION}, workers={args.workers}, llm={'on' if llm_verify else 'off'})..."
        )
        company_ids: set[str] = set()
        total_signals = 0
        skipped = 0

        if args.workers > 1:
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                futures = {
                    pool.submit(_worker, aid, llm_verify): aid for aid in article_ids
                }
                for fut in as_completed(futures):
                    aid, n_sig, cid, note = fut.result()
                    total_signals += n_sig
                    if cid:
                        company_ids.add(cid)
                    elif note.startswith("skipped"):
                        skipped += 1
                    if not args.quiet:
                        print(f"  article {aid}: {note}")
        else:
            for aid in article_ids:
                rows, _, _, _, note = process_article(db, aid, llm_verify=llm_verify)
                total_signals += len(rows)
                if rows:
                    company_ids.add(rows[0].company_id)
                elif note.startswith("skipped"):
                    skipped += 1
                if not args.quiet:
                    print(f"  article {aid}: {note}")

        if not args.no_aggregate:
            print(f"\nAggregating {len(company_ids)} companies ({skipped} articles skipped)...")
            aggregate_companies(db, company_ids)

        print(f"\nDone. {total_signals} signals written.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
