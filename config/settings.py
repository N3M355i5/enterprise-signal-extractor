from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent
DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", "5432")),
    "database": os.getenv("DB_NAME", "lead_intelligence"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", "")
}
# Bump when detectors/scoring logic changes (stored on every row for reproducibility)
PIPELINE_VERSION = "4"

# Article relevance: lenient | balanced | strict
RELEVANCE_MODE = "lenient"

TAXONOMY_DIR = BASE_DIR / "taxonomy"

# Phase 2 — semantic technology context
SEMANTIC_TECH_ENABLED = os.environ.get("SEMANTIC_TECH_ENABLED", "true").lower() == "true"
SEMANTIC_MODEL = os.environ.get("SEMANTIC_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
SEMANTIC_MIN_SIMILARITY = float(os.environ.get("SEMANTIC_MIN_SIMILARITY", "0.42"))

# LLM verification — off by default; set LLM_ENABLED=true or pass --llm-verify
LLM_REQUIRED = os.environ.get("LLM_REQUIRED", "false").lower() == "true"
LLM_ENABLED = os.environ.get("LLM_ENABLED", "false").lower() == "true"
# Default: local Ollama (same as ibm-intelligent-sales-funnel). Set LLM_PROVIDER=openrouter for API.
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "ollama")  # ollama | openrouter
LLM_MODEL = os.environ.get(
    "LLM_MODEL",
    os.environ.get("OLLAMA_MODEL", os.environ.get("LLM_OLLAMA_MODEL", "llama3.2")),
)
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
# Extraction
MAX_SIGNALS_PER_ARTICLE = int(os.environ.get("MAX_SIGNALS_PER_ARTICLE", "15"))
MIN_SIGNAL_CONFIDENCE = float(os.environ.get("MIN_SIGNAL_CONFIDENCE", "0.40"))
SUBJECT_MIN_SCORE = float(os.environ.get("SUBJECT_MIN_SCORE", "0.45"))

# LLM verify threshold defaults to same as MIN_SIGNAL_CONFIDENCE when LLM_REQUIRED
if "LLM_VERIFY_MIN_CONFIDENCE" in os.environ:
    LLM_VERIFY_MIN_CONFIDENCE = float(os.environ["LLM_VERIFY_MIN_CONFIDENCE"])
else:
    LLM_VERIFY_MIN_CONFIDENCE = MIN_SIGNAL_CONFIDENCE

# Path to full IBM semantic index (for product mapping script)
IBM_SEMANTIC_INDEX_BIG = Path(
    os.environ.get(
        "IBM_SEMANTIC_INDEX_BIG",
        BASE_DIR.parent / "semantic-news-scraper" / "data" / "semantic_index - Big.json",
    )
)
