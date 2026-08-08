"""
Evaluate labeled CSV against predictions. Requires label_valid_signal filled.

Usage:
  python scripts/evaluate_labels.py datasets/evaluation/labeling_sheet.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config.settings import MIN_SIGNAL_CONFIDENCE


def _norm(s: str) -> str:
    return (s or "").strip().lower()


def _gold_positive(label_valid: str) -> bool:
    v = _norm(label_valid)
    return v in ("yes", "partial", "y", "1", "true")


def _pred_positive(confidence: str, threshold: float = 0.45) -> bool:
    try:
        return float(confidence or 0) >= threshold
    except ValueError:
        return False


def _prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def _accuracy(correct: int, total: int) -> float:
    return round(correct / total, 3) if total else 0.0


def evaluate_rows(rows: list[dict], confidence_threshold: float = 0.45) -> dict:
    labeled = [r for r in rows if _norm(r.get("label_valid_signal", ""))]
    if not labeled:
        raise ValueError("No labeled rows — fill label_valid_signal column first")

    # --- binary signal detection ---
    tp = fp = fn = tn = 0
    for r in labeled:
        gold = _gold_positive(r.get("label_valid_signal", ""))
        pred = _pred_positive(r.get("predicted_confidence", ""), confidence_threshold)
        if gold and pred:
            tp += 1
        elif not gold and pred:
            fp += 1
        elif gold and not pred:
            fn += 1
        else:
            tn += 1

    detection = _prf(tp, fp, fn)
    detection["accuracy"] = _accuracy(tp + tn, len(labeled))
    detection["support"] = len(labeled)

    # --- calibration buckets ---
    buckets: dict[str, dict[str, int]] = defaultdict(lambda: {"gold_yes": 0, "total": 0})
    for r in labeled:
        try:
            c = float(r.get("predicted_confidence") or 0)
        except ValueError:
            c = 0.0
        if c < 0.5:
            b = "0.45-0.50"
        elif c < 0.6:
            b = "0.50-0.60"
        elif c < 0.7:
            b = "0.60-0.70"
        elif c < 0.8:
            b = "0.70-0.80"
        else:
            b = "0.80+"
        buckets[b]["total"] += 1
        if _gold_positive(r.get("label_valid_signal", "")):
            buckets[b]["gold_yes"] += 1

    calibration = {
        k: {
            "total": v["total"],
            "gold_positive_rate": round(v["gold_yes"] / v["total"], 3) if v["total"] else 0,
        }
        for k, v in sorted(buckets.items())
    }

    # --- multi-class on gold yes/partial only ---
    gold_signal_rows = [
        r for r in labeled if _gold_positive(r.get("label_valid_signal", ""))
    ]

    event_correct = 0
    tech_correct = 0
    canonical_correct = 0
    for r in gold_signal_rows:
        if _norm(r.get("label_business_event")) == _norm(r.get("predicted_business_event")):
            event_correct += 1
        if _norm(r.get("label_technology_context")) == _norm(r.get("predicted_technology_context")):
            tech_correct += 1
        if _norm(r.get("label_canonical_signal")) == _norm(r.get("predicted_canonical_signal")):
            canonical_correct += 1

    n = len(gold_signal_rows) or 1
    classification = {
        "business_event_accuracy": _accuracy(event_correct, len(gold_signal_rows)),
        "technology_context_accuracy": _accuracy(tech_correct, len(gold_signal_rows)),
        "canonical_signal_accuracy": _accuracy(canonical_correct, len(gold_signal_rows)),
        "gold_signal_rows": len(gold_signal_rows),
    }

    return {
        "confidence_threshold": confidence_threshold,
        "detection": detection,
        "classification": classification,
        "calibration": calibration,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("csv_path", nargs="?", default="datasets/evaluation/labeling_sheet.csv")
    parser.add_argument("--threshold", type=float, default=MIN_SIGNAL_CONFIDENCE)
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    path = ROOT / args.csv_path
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    try:
        report = evaluate_rows(rows, args.threshold)
    except ValueError as e:
        print(e)
        print("\nWorkflow:")
        print("  1. python scripts/sample_labeling_sentences.py")
        print("  2. Fill label_* columns manually")
        print("  3. python scripts/fill_predictions.py")
        print("  4. python scripts/evaluate_labels.py")
        return 1

    print("=" * 60)
    print("EVALUATION REPORT")
    print("=" * 60)
    d = report["detection"]
    print(f"\nSignal detection (threshold={args.threshold})")
    print(f"  Precision: {d['precision']}  Recall: {d['recall']}  F1: {d['f1']}")
    print(f"  Accuracy:  {d['accuracy']}  (TP={d['tp']} FP={d['fp']} FN={d['fn']})")
    print(f"  Labeled:   {d['support']} sentences")

    c = report["classification"]
    print(f"\nClassification (on gold yes/partial rows, n={c['gold_signal_rows']})")
    print(f"  Business event:      {c['business_event_accuracy']}")
    print(f"  Technology context:  {c['technology_context_accuracy']}")
    print(f"  Canonical signal:    {c['canonical_signal_accuracy']}")

    print("\nCalibration (gold positive rate per confidence bucket)")
    for bucket, stats in report["calibration"].items():
        print(f"  {bucket}: {stats['gold_positive_rate']:.1%} ({stats['total']} rows)")

    if args.json_out:
        out = ROOT / args.json_out
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nSaved JSON to {out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
