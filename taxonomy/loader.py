"""Load taxonomy YAML files from the taxonomy/ directory."""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

import yaml

TAXONOMY_DIR = Path(__file__).resolve().parent


@functools.lru_cache(maxsize=1)
def load_business_events() -> dict[str, Any]:
    with open(TAXONOMY_DIR / "business_events.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


@functools.lru_cache(maxsize=1)
def load_technology_contexts() -> dict[str, Any]:
    with open(TAXONOMY_DIR / "technology_contexts.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


@functools.lru_cache(maxsize=1)
def load_canonical_signals() -> dict[str, Any]:
    with open(TAXONOMY_DIR / "canonical_signals.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


@functools.lru_cache(maxsize=1)
def load_signal_map() -> dict[str, Any]:
    with open(TAXONOMY_DIR / "signal_map.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def canonical_label(signal_id: str) -> str:
    signals = load_canonical_signals()["signals"]
    if signal_id not in signals:
        return signal_id.replace("_", " ")
    return signals[signal_id]["label"]
