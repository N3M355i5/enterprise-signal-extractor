# Extractor verification checklist

Use this before integrating with the sales funnel ranker.

## 1. Environment

- [ ] PostgreSQL `lead_intelligence` running
- [ ] `companies` + `articles` populated (scraper)
- [ ] Schema applied: `database/schema_signals.sql`
- [ ] `pip install -r requirements.txt` + spaCy model

## 2. Pipeline run (fresh v3+)

```powershell
python pipeline/split_articles.py
python pipeline/filter_articles.py --reassess --mode lenient
python scripts/reset_pipeline_data.py --pipeline-version 3 --reaggregate   # optional clean
python pipeline/extract_signals.py --workers 4
# Optional LLM pass on a subset:
# $env:LLM_ENABLED="true"
# python pipeline/extract_signals.py --llm-verify --workers 1 --limit 50
```

## 3. Distribution sanity

```powershell
python scripts/signal_distribution_report.py --pipeline-version 3
```

Check:

- [ ] Relevant ~23k, skipped ~1.2k
- [ ] Top canonical signals plausible (not dominated by one noisy class)
- [ ] Company scores spread across 0.2–0.6 band
- [ ] `top_evidence` quotes read like real company actions (manual SQL spot-check)

## 4. Gold evaluation

```powershell
python scripts/fill_predictions.py datasets/evaluation/labeling_sheet.csv
python scripts/evaluate_labels.py datasets/evaluation/labeling_sheet.csv --json-out datasets/evaluation/report.json
```

Document in thesis:

- [ ] Precision, recall, F1 at threshold 0.45
- [ ] Classification accuracy on gold yes/partial rows
- [ ] Limitations (low recall without LLM, AI-skewed corpus)

## 5. LLM verification sample

Before full corpus with LLM:

```powershell
python pipeline/extract_signals.py --limit 50
```

- [ ] Pipeline refuses to start if `LLM_REQUIRED=true` and no API key
- [ ] Rejected signals visible in lower `signals_written` vs rules-only
- [ ] Spot-read 10 `top_evidence` rows — fewer false positives than rules-only

## 6. Sign-off criteria

- [ ] Full corpus extracted at current `PIPELINE_VERSION`
- [ ] Eval report saved to `datasets/evaluation/report.json`
- [ ] Distribution report reviewed
- [ ] 5–10 manual company spot-checks logged
- [ ] README limitations section accurate

**Only then:** integrate `signals` table with `ibm-intelligent-sales-funnel`.

## Manual spot-check SQL

```sql
SELECT c.company_name,
       s.ai_signal,
       s.signal_metadata->>'news_signal_score' AS news_score,
       s.signal_metadata->'top_evidence'->0->>'evidence' AS sample_evidence
FROM signals s
JOIN companies c ON c.company_id = s.company_id
ORDER BY (s.signal_metadata->>'company_score')::float DESC
LIMIT 10;
```
