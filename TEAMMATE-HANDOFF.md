# Teammate handoff — zip setup guide

Use this after receiving the zip with **both** project folders:

- `ibm-intelligent-sales-funnel` — lead ranking UI + pipeline
- `enterprise-signal-extractor` — news signal extraction (feeds the funnel via PostgreSQL)

Unzip so both folders sit **next to each other** in the same parent directory.

---

## 1. Prerequisites

You should already have most of this from your existing setup:

| Tool | Purpose |
|------|---------|
| **Node.js 18+** | Funnel (`npm`) |
| **Python 3.10+** | Signal extractor |
| **PostgreSQL** | Database `lead_intelligence` |
| **Ollama** (optional) | Local LLM for narratives |
| **OpenRouter key** (optional) | Cloud LLM fallback |

---

## 2. Unzip layout

```
your-folder/
├── ibm-intelligent-sales-funnel/
└── enterprise-signal-extractor/
```

Do **not** rely on `node_modules/` or `.next/` from the zip — reinstall locally (see below).

---

## 3. Database — pick one path

The zip contains **code and CSV**, not PostgreSQL data. News scoring in the funnel reads from your local `lead_intelligence` database.

### Path A — You already have a good `lead_intelligence` DB (fastest)

If your DB already has **pipeline v4** signals (`extracted_signals` with `pipeline_version = '4'`), skip to [section 4](#4-intelligent-sales-funnel).

Quick check (psql or pgAdmin):

```sql
SELECT pipeline_version, COUNT(*)
FROM extracted_signals
GROUP BY pipeline_version;
```

You want **v4** rows present (tens of thousands of signals).

### Path B — Sender included a `pg_dump` file (recommended if DB is stale)

Restore over your local database (adjust user/host as needed):

```powershell
# Create DB if missing
createdb -U postgres lead_intelligence

# Restore (example)
pg_restore -U postgres -d lead_intelligence --clean --if-exists path\to\lead_intelligence.dump
```

Then continue to [section 4](#4-intelligent-sales-funnel).

### Path C — Re-run extraction yourself (slow, ~hours)

Only if you have articles in DB but no v4 signals:

```powershell
cd enterprise-signal-extractor
pip install -r requirements.txt

python pipeline/extract_signals.py --workers 4
python scripts/clean_pipeline_data.py --keep-version 4 --reaggregate
python scripts/smoke_read_output.py
```

---

## 4. Intelligent sales funnel

```powershell
cd ibm-intelligent-sales-funnel

# Environment (never commit .env.local)
copy .env.example .env.local
```

Edit `.env.local`:

```env
NEWS_DB_HOST=localhost
NEWS_DB_PORT=5432
NEWS_DB_NAME=lead_intelligence
NEWS_DB_USER=postgres
NEWS_DB_PASSWORD=your-password

LLM_ENABLED=true
LLM_PROVIDER=auto
OPENROUTER_API_KEY=your-key-if-you-have-one
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=llama3.2
```

Install and run:

```powershell
npm install
npm run dev
```

Open **http://localhost:3000**, run a cluster (e.g. `all_germany`), and confirm the run manifest includes **`news`** in the score source (e.g. `rules+text_fit+news`).

### Smoke test — news DB connection

```powershell
npx tsx scripts/smoke-news-integration.ts
```

Expected: Commure record with score/articles, gate/bonus printed, no connection error.

---

## 5. Refresh company CSV from DB (optional)

The zip includes an updated `datasets/crunchbase-dataset.csv` (~2,620 companies). To sync again from **your** PostgreSQL `companies` table:

```powershell
cd enterprise-signal-extractor
python scripts/sync_crunchbase_csv.py --dry-run   # preview
python scripts/sync_crunchbase_csv.py             # write + backup old CSV
```

No funnel code changes — the app already reads that CSV file.

---

## 6. What changed in this handoff

| Area | Notes |
|------|--------|
| **News integration** | Funnel reads `signals` + `companies` from PostgreSQL; adds news bonus to `priority_score` |
| **Pipeline v4** | Extractor taxonomy tuned; confidence threshold 0.40; zero `Unclassified_Tech_Signal` |
| **Company pool** | `crunchbase-dataset.csv` synced from DB (more companies than before) |
| **Funnel UI** | News bar in score breakdown; tag shows `News: N articles` |

---

## 7. Verify end-to-end

1. **Extractor read path**
   ```powershell
   cd enterprise-signal-extractor
   python scripts/smoke_read_output.py
   ```
   → `RESULT: PASS`

2. **Funnel run**
   - Start dev server, POST `/api/run` or use UI
   - Open a lead with news (e.g. SAP, Commure if in cluster)
   - Check `news_signal_bonus` and score breakdown bar **News signals**

3. **Distribution report** (optional)
   ```powershell
   python scripts/signal_distribution_report.py
   ```

---

## 8. Do not commit / do not need from zip

| Item | Why |
|------|-----|
| `.env`, `.env.local` | Secrets — create locally |
| `node_modules/`, `.next/` | Reinstall with `npm install` |
| `storage/runs/*` | Your own run history |
| `trained-model/preference.json` | Retrain locally if needed (`npm run train-model`) |

---

## 9. Troubleshooting

| Problem | Fix |
|---------|-----|
| No news bonus on any lead | Check `.env.local` DB vars; run smoke test; confirm `signals` table has rows |
| DB connection refused | Start PostgreSQL; verify host/port/password |
| Company not matched to news | Name must match `companies.company_name` exactly (case-insensitive) |
| LLM narrative errors | Separate from news — check Ollama running or OpenRouter key |
| Stale company list | Run `sync_crunchbase_csv.py` |

---

## 10. Quick reference — useful commands

```powershell
# Funnel
cd ibm-intelligent-sales-funnel
npm run dev
npx tsx scripts/smoke-news-integration.ts

# Extractor
cd enterprise-signal-extractor
python scripts/sync_crunchbase_csv.py
python scripts/signal_distribution_report.py
python scripts/smoke_read_output.py
python scripts/clean_pipeline_data.py --keep-version 4 --reaggregate
```

---

## Questions?

If news works in smoke test but not in a run, the lead’s company name may not exist in `companies` / `signals`. Check with:

```sql
SELECT c.company_name, s.signal_metadata->>'news_signal_score'
FROM signals s
JOIN companies c ON c.company_id = s.company_id
WHERE LOWER(c.company_name) LIKE '%companyname%';
```
