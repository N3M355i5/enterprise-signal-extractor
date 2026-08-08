"""
LLM verification for extracted signals.

When LLM_ENABLED=true (or --llm-verify), candidate signals at or above
LLM_VERIFY_MIN_CONFIDENCE must be approved by the LLM or they are discarded.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass

from config.settings import (
    LLM_ENABLED,
    LLM_MODEL,
    LLM_PROVIDER,
    LLM_REQUIRED,
    LLM_VERIFY_MIN_CONFIDENCE,
    OLLAMA_BASE_URL,
)


@dataclass
class VerificationResult:
    approved: bool
    reason: str
    adjusted_confidence: float | None = None


def _call_openrouter(prompt: str) -> str:
    api_key = os.environ.get("OPENROUTER_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY not set")

    body = json.dumps(
        {
            "model": LLM_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": 120,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def _call_ollama(prompt: str) -> str:
    body = json.dumps(
        {
            "model": LLM_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"num_predict": 120, "temperature": 0},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{OLLAMA_BASE_URL}/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return (data.get("message") or {}).get("content", "") or data.get("response", "")


def _parse_yes_no(text: str) -> tuple[bool, str]:
    t = text.strip().lower()
    first_line = t.split("\n", 1)[0]
    if re.search(r"\bno\b", first_line) and not re.search(r"\byes\b", first_line):
        return False, text.strip()[:200]
    if re.search(r"\b(yes|valid|true|approve)\b", first_line):
        return True, text.strip()[:200]
    if re.search(r"\b(no|invalid|false|reject)\b", t):
        return False, text.strip()[:200]
    return False, text.strip()[:200]


def verify_signal(
    *,
    company_name: str,
    sentence: str,
    business_event: str,
    technology_context: str,
    canonical_signal: str,
    confidence: float,
    enabled: bool | None = None,
) -> VerificationResult:
    use_llm = LLM_ENABLED if enabled is None else enabled
    must_verify = use_llm and confidence >= LLM_VERIFY_MIN_CONFIDENCE

    if not must_verify:
        if LLM_REQUIRED and use_llm and confidence >= LLM_VERIFY_MIN_CONFIDENCE:
            pass  # fall through — should not happen if thresholds aligned
        elif LLM_REQUIRED and use_llm:
            return VerificationResult(approved=True, reason="below_llm_threshold")
        return VerificationResult(approved=True, reason="llm_skipped")

    prompt = f"""You verify enterprise technology buying signals for B2B sales.

Company: {company_name}
Sentence: "{sentence}"
Detected event: {business_event}
Technology: {technology_context}
Signal: {canonical_signal}

Question: Does this sentence describe THIS company taking a concrete technology-related business action (not generic industry news, not metaphor)?

Reply with exactly one word on the first line: YES or NO
Then one short reason sentence."""

    try:
        raw = _call_ollama(prompt) if LLM_PROVIDER == "ollama" else _call_openrouter(prompt)
        approved, reason = _parse_yes_no(raw)
        adj = round(confidence * (1.05 if approved else 0.5), 3)
        return VerificationResult(approved=approved, reason=reason, adjusted_confidence=adj)
    except Exception as e:
        if LLM_REQUIRED:
            return VerificationResult(approved=False, reason=f"llm_error: {e}")
        return VerificationResult(approved=True, reason=f"llm_error: {e}")
