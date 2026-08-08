"""Ensure LLM is configured when LLM_REQUIRED=true."""

from __future__ import annotations

import json
import os
import sys
import urllib.request

from config.settings import LLM_PROVIDER, LLM_REQUIRED, OLLAMA_BASE_URL


def ensure_llm_ready() -> None:
    if not LLM_REQUIRED:
        return

    if LLM_PROVIDER == "openrouter":
        if not os.environ.get("OPENROUTER_API_KEY", "").strip():
            print(
                "ERROR: LLM_REQUIRED=true but OPENROUTER_API_KEY is not set.\n"
                "Use local Ollama instead:\n"
                "  $env:LLM_PROVIDER='ollama'\n"
                "  ollama pull llama3.2\n"
                "Or disable LLM for rules-only eval:\n"
                "  $env:LLM_REQUIRED='false' python pipeline/extract_signals.py --no-llm-verify",
                file=sys.stderr,
            )
            raise SystemExit(1)
        return

    if LLM_PROVIDER == "ollama":
        try:
            with urllib.request.urlopen(f"{OLLAMA_BASE_URL}/api/tags", timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name", "") for m in data.get("models", [])]
            if not models:
                print(
                    f"WARNING: Ollama running at {OLLAMA_BASE_URL} but no models pulled.\n"
                    "Run: ollama pull llama3.2",
                    file=sys.stderr,
                )
        except Exception as e:
            print(
                f"ERROR: LLM_REQUIRED=true but Ollama not reachable at {OLLAMA_BASE_URL}: {e}\n"
                "Install from https://ollama.com and run:\n"
                "  ollama serve\n"
                "  ollama pull llama3.2",
                file=sys.stderr,
            )
            raise SystemExit(1)
        return

    print(f"ERROR: Unknown LLM_PROVIDER={LLM_PROVIDER!r}", file=sys.stderr)
    raise SystemExit(1)
