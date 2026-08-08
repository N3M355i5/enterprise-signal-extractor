<div align="center">

# Enterprise Signal Extractor

**Turn company news articles into structured, evidence-backed enterprise signals for B2B lead intelligence.**

A Python pipeline that reads news from PostgreSQL, detects business events and technology context at the sentence level, maps them to a canonical signal taxonomy, scores confidence, and writes company-level outputs ready for downstream ranking systems (e.g. intelligent sales funnels).

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-lead__intelligence-4169E1?logo=postgresql&logoColor=white)
![spaCy](https://img.shields.io/badge/NLP-spaCy-09A3D5)
![License](https://img.shields.io/badge/License-Academic%20use-blue)

</div>

---

## Table of contents

1. [Problem & motivation](#problem--motivation)
2. [What this project does](#what-this-project-does)
3. [System context](#system-context)
4. [Architecture](#architecture)
5. [Per-sentence detection pipeline](#per-sentence-detection-pipeline)
6. [Scoring & aggregation](#scoring--aggregation)
7. [Database schema](#database-schema)
8. [Setup](#setup)
9. [Configuration](#configuration)
10. [Running the pipeline](#running-the-pipeline)
11. [Evaluation](#evaluation)
12. [Verification & maintenance](#verification--maintenance)
13. [Downstream integration](#downstream-integration)
14. [Project structure](#project-structure)
15. [Known limitations](#known-limitations)
16. [Research background & references](#research-background--references)
17. [Citation](#citation)

---

## Problem & motivation

B2B sales teams need to know **not only who a company is** (firmographics from Crunchbase, CRM, etc.) but **when they are acting** - funding rounds, AI adoption, cloud migration, partnerships, hiring surges. News articles contain this timing information, but it is:

- **Unstructured** - buried in long articles and press releases
- **Noisy** - industry trends, third-party mentions, and boilerplate look like signals
- **Hard to rank** - raw article counts are not comparable across companies

This extractor closes that gap by producing **traceable, sentence-level evidence** mapped to a **fixed enterprise signal taxonomy**, with a single **company score** suitable for ranking.

The design follows **human-centered AI (HCAI)** principles: rules and scores are transparent; evidence quotes are stored for human review; optional LLM verification improves precision without replacing auditable logic.

---

## What this project does

| Input                                                       | Output                                                              |
| ----------------------------------------------------------- | ------------------------------------------------------------------- |
| `companies`, `articles` in PostgreSQL (from a news scraper) | `article_sentences` - spaCy-split sentences                         |
| Taxonomy YAML files                                         | `article_relevance` - company–article filter                        |
| Optional Ollama / OpenRouter                                | `extracted_signals` - evidence rows with confidence                 |
|                                                             | `article_signal_scores` - per-article rollup                        |
|                                                             | `signals` - one row per company (buckets + `signal_metadata` JSONB) |

**Typical full-corpus results (pipeline v3, rules-only):**

- ~24k relevant articles → ~10k with ≥1 signal → ~21.7k sentence-level signals → ~2,016 companies scored
- Gold eval (100 sentences): **Precision 1.0**, **Recall 11.4%**, **F1 0.21** at threshold 0.45 (conservative baseline)

---

## System context

This repository is designed as a **standalone batch pipeline**. It does not scrape news itself; it consumes articles already stored by a companion scraper.

```mermaid
flowchart LR
    subgraph ingest ["Data ingestion (separate repo)"]
        SCR["Semantic News Scraper"]
        SCR --> PG[("PostgreSQL<br/>lead_intelligence")]
    end

    subgraph extract ["This repository"]
        PG --> SPLIT["split_articles.py"]
        SPLIT --> FILTER["filter_articles.py"]
        FILTER --> EXTRACT["extract_signals.py"]
        EXTRACT --> PG
    end

    subgraph consume ["Downstream (optional)"]
        PG --> FUNNEL["Intelligent Sales Funnel<br/>news bonus in ranking"]
    end
```

**Prerequisites from upstream:**

- PostgreSQL database `lead_intelligence`
- Tables `companies`, `articles` populated
- Schema extension applied: `database/schema_signals.sql`

---

## Architecture

### End-to-end pipeline

```mermaid
flowchart TD
    A[("articles + companies")] --> B["1. split_articles.py"]
    B --> C[("article_sentences")]
    C --> D["2. filter_articles.py"]
    D --> E[("article_relevance")]
    E --> F["3. extract_signals.py"]
    F --> G[("extracted_signals")]
    F --> H[("article_signal_scores")]
    F --> I["aggregate_companies()"]
    I --> J[("signals")]

    style A fill:#1e293b,color:#fff
    style J fill:#0f172a,color:#fff
```

### Per-sentence processing (inside `extract_signals.py`)

```mermaid
flowchart TD
    S["Sentence + company context"] --> BE["Business event detector<br/>keywords → taxonomy"]
    BE -->|no event| X["Skip"]
    BE --> TC["Technology context<br/>keywords + MiniLM similarity"]
    TC -->|no tech| X
    TC --> SUB["Subject check<br/>company name / corporate voice"]
    SUB -->|low subject| X
    SUB --> MAP["Signal generator<br/>event × tech → canonical_signal"]
    MAP --> CONF["Confidence scorer"]
    CONF -->|&lt; 0.45| X
    CONF --> LLM{"LLM verify?<br/>(optional)"}
    LLM -->|reject| X
    LLM -->|approve| STORE["Store extracted_signal"]
    STORE --> CAP["Max 15 signals / article"]

    style X fill:#7f1d1d,color:#fff
    style STORE fill:#14532d,color:#fff
```

### Data lineage (traceability)

Every company score can be traced to:

1. **Company row** in `signals.signal_metadata`
2. **Top evidence** quotes (sentence text + article_id)
3. **Per-sentence rows** in `extracted_signals`
4. **Source article** in `articles`

This supports thesis documentation and marketer audit (“why is this company ranked higher?”).

---

## Per-sentence detection pipeline

### 1. Business event detection

- **File:** `detectors/business_event.py`
- **Config:** `taxonomy/business_events.yaml`
- **Method:** Keyword and pattern matching (e.g. Partnership, Acquisition, Technology_Adoption, Hiring, Compliance, Investment)
- **Output:** Event type + event_score ∈ [0, 1]

### 2. Technology context detection

- **File:** `detectors/technology_context.py`
- **Config:** `taxonomy/technology_contexts.yaml`
- **Method:** Keyword match **or** semantic similarity via `sentence-transformers/all-MiniLM-L6-v2` (cosine ≥ 0.42 by default)
- **Output:** Context label (e.g. Artificial_Intelligence, Cloud, ERP) + tech_score

### 3. Subject check

- **File:** `filters/article_relevance.py` (`sentence_subject_score`)
- **Purpose:** Reduce false positives where the company is mentioned but not the actor (industry trends, listicles, disclaimers)
- **Output:** subject_score ∈ [0, 1]

### 4. Canonical signal mapping

- **File:** `generators/signal_generator.py`
- **Config:** `taxonomy/signal_map.yaml`, `taxonomy/canonical_signals.yaml`
- **Logic:** `(business_event, technology_context)` → one of ~35 canonical signals (e.g. `Enterprise_AI_Adoption`, `Cloud_Partnership`)
- **Fallback:** `Unclassified_Tech_Signal` when no mapping matches (internal label; downstream UIs may hide it)

### 5. Confidence scoring

- **File:** `scoring/confidence.py`

```
base_score = weighted_mean(event, tech, subject, sentence_quality)
confidence = base_score × commitment_multiplier × source_tier_weight
```

Default weights: event 35%, tech 30%, subject 20%, sentence quality 15%.  
Signals below **0.45** are discarded (configurable via `MIN_SIGNAL_CONFIDENCE`).

### 6. Optional LLM verification

- **File:** `llm/verify_signal.py`
- **Default:** **Off** (rules-only extraction)
- **When enabled:** Each candidate signal is approved/rejected by a local Ollama model or OpenRouter API
- **Prompt focus:** “Is **this company** taking a concrete technology action in this sentence?”
- Rejected signals are **not stored**

### 7. Per-article cap

Maximum **15 signals per article** (highest confidence kept).

---

## Scoring & aggregation

### Article score

- **File:** `scoring/article_scorer.py`
- Weighted combination of top signal confidences within the article

### Company score

- **File:** `scoring/company_aggregator.py`

```
company_score = 0.6 × recency_weighted_max(article_scores)
              + 0.4 × mean(top_5_canonical_signal_scores)
```

- **Recency:** exponential decay, half-life **180 days**
- **Per-signal company scores:** recency-weighted max confidence per canonical signal
- **IBM product fit:** `scoring/ibm_products.py` + `taxonomy/ibm_semantic_products.yaml`

### Company output (`signals` table)

| Column                         | Description                                                                                                  |
| ------------------------------ | ------------------------------------------------------------------------------------------------------------ |
| `ai_signal`, `cloud_signal`, … | Bucket summaries 0–100 for UI                                                                                |
| `signal_metadata` (JSONB)      | `company_score`, `news_signal_score`, `article_count`, `signal_scores`, `ibm_product_scores`, `top_evidence` |

**Integration read API (Python):**

```python
from database.postgres import PostgresDB
db = PostgresDB()
payload = db.get_company_signal_output(company_id)
```

---

## Database schema

Apply once (extends existing `lead_intelligence` DB):

```bash
psql -U postgres -d lead_intelligence -f database/schema_signals.sql
```

```mermaid
erDiagram
    companies ||--o{ articles : has
    articles ||--o{ article_sentences : split_into
    article_sentences ||--o{ extracted_signals : yields
    articles ||--o{ article_signal_scores : scored_as
    companies ||--o| signals : aggregated_to
    articles ||--o| article_relevance : filtered_by

    companies {
        uuid company_id PK
        text company_name
    }
    articles {
        uuid article_id PK
        uuid company_id FK
        text title
        text body
        date publication_date
    }
    article_sentences {
        int sentence_id PK
        uuid article_id FK
        text sentence_text
    }
    extracted_signals {
        int signal_row_id PK
        text canonical_signal
        numeric confidence
        text evidence
        text pipeline_version
    }
    signals {
        uuid company_id PK
        numeric ai_signal
        jsonb signal_metadata
    }
```

**Pipeline versioning:** Each extraction run tags rows with `pipeline_version` (see `PIPELINE_VERSION` in settings). Re-running an article **overwrites** rows for that version; older versions remain until cleaned with `scripts/clean_pipeline_data.py`.

---

## Setup

### 1. Clone & environment

```bash
git clone <your-repo-url>
cd enterprise-signal-extractor

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
python -m spacy download en_core_web_sm
```

### 2. PostgreSQL

- Create database `lead_intelligence` (or use existing from news scraper)
- Ensure `companies` and `articles` are populated
- Apply schema: `database/schema_signals.sql`

### 3. Configure database

Edit `config/settings.py` or use environment variables:

```python
DB_CONFIG = {
    "host": "localhost",
    "port": 5432,
    "database": "lead_intelligence",
    "user": "postgres",
    "password": "your_password",
}
```

### 4. Optional: LLM (Ollama)

```bash
ollama pull llama3.2
```

### 5. Optional: IBM product map

```bash
python scripts/build_ibm_product_map.py
```

Requires path to semantic index JSON (see `IBM_SEMANTIC_INDEX_BIG` in settings).

---

## Configuration

| Setting                   | Default            | Description                                  |
| ------------------------- | ------------------ | -------------------------------------------- |
| `PIPELINE_VERSION`        | `"4"`              | Stored on every row; bump when logic changes |
| `RELEVANCE_MODE`          | `lenient`          | Article filter: lenient / balanced / strict  |
| `MIN_SIGNAL_CONFIDENCE`   | `0.45`             | Minimum confidence to store a signal         |
| `MAX_SIGNALS_PER_ARTICLE` | `15`               | Cap per article                              |
| `SEMANTIC_TECH_ENABLED`   | `true`             | Use sentence-transformers for tech context   |
| `SEMANTIC_MODEL`          | `all-MiniLM-L6-v2` | Hugging Face model id                        |
| `SEMANTIC_MIN_SIMILARITY` | `0.42`             | Cosine threshold                             |
| `LLM_ENABLED`             | `false`            | Enable LLM verification                      |
| `LLM_PROVIDER`            | `ollama`           | `ollama` or `openrouter`                     |
| `LLM_MODEL`               | `llama3.2`         | Model name                                   |

Environment variables override several LLM and semantic settings - see `config/settings.py`.

---

## Running the pipeline

### Standard full run

```bash
# Step 1 - split article bodies into sentences (spaCy)
python pipeline/split_articles.py

# Step 2 - mark articles relevant / irrelevant per company
python pipeline/filter_articles.py --reassess --mode lenient

# Step 3 - extract signals and aggregate companies
python pipeline/extract_signals.py --workers 4 --quiet
```

### Useful flags (`extract_signals.py`)

| Flag                | Purpose                                |
| ------------------- | -------------------------------------- |
| `--limit N`         | Process first N articles only          |
| `--offset N`        | Skip first N articles (pagination)     |
| `--article-id UUID` | Re-process a single article            |
| `--workers 4`       | Parallel workers (use `1` with Ollama) |
| `--llm-verify`      | Enable LLM verification                |
| `--no-llm-verify`   | Force rules-only                       |
| `--no-aggregate`    | Skip company-level rollup              |

### LLM verification run (subset recommended first)

```bash
export LLM_ENABLED=true
export LLM_PROVIDER=ollama
python pipeline/extract_signals.py --llm-verify --workers 1 --limit 50
```

### Chunked processing (large corpora)

```bash
python pipeline/extract_signals.py --offset 0    --limit 5000 --workers 4
python pipeline/extract_signals.py --offset 5000 --limit 5000 --workers 4
# ... repeat until complete
```

---

## Evaluation

A **100-sentence gold set** supports reproducible metrics for thesis work.

```bash
# Sample sentences into labeling sheet (if needed)
python scripts/sample_labeling_sentences.py

# Manually fill label_* columns in:
# datasets/evaluation/labeling_sheet.csv

# Run rules-only predictions on labeled sentences
python scripts/fill_predictions.py datasets/evaluation/labeling_sheet.csv

# Compute precision / recall / F1
python scripts/evaluate_labels.py datasets/evaluation/labeling_sheet.csv \
  --json-out datasets/evaluation/report.json
```

**Latest rules-only baseline** (`datasets/evaluation/report.json`):

| Metric                                        | Value |
| --------------------------------------------- | ----- |
| Precision @ 0.45                              | 1.00  |
| Recall @ 0.45                                 | 0.114 |
| F1                                            | 0.205 |
| Accuracy                                      | 0.69  |
| Canonical signal accuracy (on gold positives) | 5.7%  |

Interpretation: the rules layer is **conservative** (high precision, low recall). LLM verification and taxonomy tuning are documented improvement paths.

---

## Verification & maintenance

```bash
# Read-path smoke test (integration JSON for top company)
python scripts/smoke_read_output.py

# Full verification: write path, spot checks, Crunchbase name match
python scripts/verification_checks.py
python scripts/verification_checks.py --skip-extract   # read-only

# Distribution report
python scripts/signal_distribution_report.py --pipeline-version 3

# Keep one clean pipeline version in DB
python scripts/clean_pipeline_data.py --dry-run
python scripts/clean_pipeline_data.py --keep-version 3 --reaggregate
```

See `docs/VERIFICATION.md` for the full sign-off checklist.

---

## Downstream integration

Company-level output is consumed by ranking systems via PostgreSQL `signals` + `signal_metadata`.

**Example integration (Intelligent Sales Funnel):**

- Batch load news by `company_name`
- Apply gated tier bonus to `priority_score` (evidence confidence ≥ 0.55, `news_signal_score` ≥ 30)
- Display `News: N articles` in lead signals

The extractor runs **offline**; downstream apps **read** the latest `signals` rows - no per-request extraction.

**Contract fields for integrators:**

```json
{
  "company_score": 0.745,
  "news_signal_score": 74,
  "article_count": 18,
  "signal_scores": { "Enterprise_AI_Adoption": 0.644 },
  "ibm_product_scores": { "watsonx": 0.65 },
  "top_evidence": [
    {
      "signal": "Operational_Tech_Need",
      "confidence": 0.947,
      "evidence": "...",
      "article_id": "uuid"
    }
  ]
}
```

---

## Project structure

```
enterprise-signal-extractor/
├── config/
│   └── settings.py              # DB, thresholds, LLM, pipeline version
├── pipeline/
│   ├── split_articles.py        # Step 1
│   ├── filter_articles.py       # Step 2
│   └── extract_signals.py       # Step 3
├── detectors/
│   ├── business_event.py
│   ├── technology_context.py    # keywords + sentence-transformers
│   └── keyword_detector.py
├── filters/
│   └── article_relevance.py     # company mention + subject scoring
├── generators/
│   └── signal_generator.py      # canonical signal mapping
├── scoring/
│   ├── confidence.py
│   ├── article_scorer.py
│   ├── company_aggregator.py
│   ├── signal_buckets.py
│   └── ibm_products.py
├── taxonomy/
│   ├── business_events.yaml
│   ├── technology_contexts.yaml
│   ├── signal_map.yaml
│   ├── canonical_signals.yaml
│   └── ibm_semantic_products.yaml
├── llm/
│   ├── verify_signal.py
│   └── config_check.py
├── database/
│   ├── postgres.py
│   └── schema_signals.sql
├── eval/
│   └── sentence_predictor.py
├── datasets/evaluation/         # gold labels + reports
├── scripts/                     # reports, cleanup, verification
└── docs/
    └── VERIFICATION.md
```

---

## Known limitations

- **Corpus skew:** upstream scraper uses a semantic taxonomy biased toward AI / enterprise tech topics
- **Low recall (rules-only):** ~11% of gold positive sentences detected at τ=0.45
- **Confidence clustering:** many signals sit in 0.45–0.50 band
- **Catch-all labels:** `Unclassified_Tech_Signal` when `signal_map.yaml` has no match
- **Actor errors:** subject check misses some wrong-company mentions (e.g. company name matches a product)
- **Pipeline versions:** multiple versions can coexist in DB until `clean_pipeline_data.py` is run
- **No real-time API:** batch-only; freshness depends on scraper + re-extraction schedule

---

## Research background & references

This project sits at the intersection of **information extraction**, **event detection**, **semantic search**, and **human-centered decision support** for sales intelligence.

### Design influences

| Area                                      | How it appears in this repo                                                        |
| ----------------------------------------- | ---------------------------------------------------------------------------------- |
| **Template-based / keyword IE**           | Business events and tech contexts from YAML taxonomies                             |
| **Dense retrieval / semantic similarity** | MiniLM embeddings for technology context                                           |
| **Open information extraction**           | Sentence-level propositions with textual evidence preserved                        |
| **Human-centered AI**                     | Transparent scores, stored evidence, optional LLM as verifier not black-box ranker |
| **Recency-weighted aggregation**          | News decay in `company_aggregator.py` (half-life 180d)                             |

### Key references

1. **Reimers, N., & Gurevych, I. (2019).** _Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks._ Proceedings of EMNLP-IJCNLP.
   - Foundation for `sentence-transformers/all-MiniLM-L6-v2` used in technology context detection.

2. **Honnibal, M., Montani, I., et al.** _spaCy: Industrial-strength Natural Language Processing in Python._
   - Sentence segmentation in `preprocessing/sentence_splitter.py`.  
     https://spacy.io

3. **Ahn, D. (2006).** _The stages of event extraction._ Proceedings of the Workshop on Annotating and Reasoning about Time and Events (ARTE).
   - Classical framing of event extraction stages (trigger → arguments → normalization).

4. **Grishman, R. (2019).** _Twenty-five years of information extraction._ Natural Language Engineering, 25(6), 677–692.
   - Survey of rule-based, statistical, and neural IE - motivates hybrid keyword + neural approach.

5. **Fader, A., Soderland, S., & Etzioni, O. (2011).** _Identifying relations for open information extraction._ EMNLP.
   - Open IE tradition of extracting (subject, predicate, object) propositions from text.

6. **Shneiderman, B. (2020).** _Human-Centered Artificial Intelligence._ ACM Transactions on Interactive Intelligent Systems.
   - Motivates auditable scoring + human review rather than fully automated lead approval.

7. **Jurafsky, J., & Martin, J. H. (2023).** _Speech and Language Processing_ (3rd ed. draft). Chapters on Information Extraction and Event Extraction.  
   https://web.stanford.edu/~jurafsky/slp3/

8. **Chowdhury, G. G. (2023).** _Natural Language Processing._ Routledge.
   - Text classification, NER, and pipeline design for applied NLP systems.

9. **Pascanu, D., Li, Y., & Hofmann, T. (2014).** _Assessing the quality of textual features for news clustering._ (and related work on news document quality).
   - Informs source-tier weighting and sentence quality heuristics.

10. **IBM Research - Enterprise AI & watsonx product literature** (for `ibm_semantic_products.yaml` mapping context).
    - Product–signal alignment for B2B fit scoring (application domain, not core IE method).

### Related systems (grey literature)

- **Semantic News Scraper** (companion project) - taxonomy-driven Google News ingestion into `lead_intelligence`
- **Intelligent Sales Funnel** - HCAI lead ranking with rules, segment fit, optional preference learning, and news signal bonus

---

## Citation

If you use this pipeline in academic work, please cite the repository and relevant methods above. Example:

```bibtex
@software{enterprise_signal_extractor,
  title   = {Enterprise Signal Extractor: News-to-Signals Pipeline for B2B Lead Intelligence},
  author  = {Your Name},
  year    = {2026},
  url     = {https://github.com/your-org/enterprise-signal-extractor},
  note    = {Masters thesis project, Human-Centered AI, Otto-von-Guericke University Magdeburg}
}
```

---

## License

Academic / research use. Adjust license file as required by your institution before public release.

---

<div align="center">

**Built for traceable, evidence-backed enterprise signals - not black-box lead scores.**

</div>
