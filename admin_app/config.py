"""Model and timeout settings, overridable from the environment (.env)."""

import os


DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_FALLBACK_MODEL = "gemini-flash-lite-latest"
DEFAULT_TIMEOUT_SECONDS = 10.0


def primary_model() -> str:
    return os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL


def fallback_model() -> str:
    return os.environ.get("GEMINI_FALLBACK_MODEL", "").strip() or DEFAULT_FALLBACK_MODEL


def llm_timeout_seconds() -> float:
    try:
        return float(os.environ.get("GEMINI_TIMEOUT_SECONDS", "") or DEFAULT_TIMEOUT_SECONDS)
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS
