"""Public-response forbidden-field scanner (red line guard).

The v1 public API must never expose match scores, confidence, internal
ordering keys or raw questionnaire answers.  ``scan_public`` walks a JSON-like
payload and returns offending key paths; the app uses it before emitting
public responses (admin endpoints are exempt and excluded by the caller).
"""
from __future__ import annotations

from typing import Any

# Keys that must never appear in any public response (compared case-insensitively).
FORBIDDEN_KEYS = {
    "score",
    "match_score",
    "total_score",
    "confidence",
    "profile_confidence",
    "order_key",
    "rank_key",
    "a7",
    "l7",
    "answer",
    "answers",
    "raw_answer",
    "raw_answers",
    "question_answers",
    "selected_option_keys",
    "feature_snapshot",
    "feature_vector",
    "score_breakdown",
    "compatibility",
    "fit_score",
    "complement_score",
    "weight",
    "weights",
    "percentage",
    "percent",
    "match_percent",
    "observations",
    "entries",
    "settled_days",
    "extraction",
    "profile_data",
    "data_json",
    "dimensions",
    "dimension_key",
    "dimension_keys",
    "raw_response",
    "is_frozen",
    "frozen_at",
    "a_d",
    "l_d",
    "mutual_score",
    "recency_score",
    "window_start",
    "window_end",
}


class PublicDtoLeak(RuntimeError):
    """A public payload contained a forbidden internal key."""


def _walk(obj: Any, path: str, found: list[str]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            child = f"{path}.{key}" if path else str(key)
            if str(key).lower() in FORBIDDEN_KEYS:
                found.append(child)
            _walk(value, child, found)
    elif isinstance(obj, (list, tuple)):
        for idx, value in enumerate(obj):
            _walk(value, f"{path}[{idx}]", found)


def scan_public(obj: Any) -> list[str]:
    found: list[str] = []
    _walk(obj, "", found)
    return found


def assert_public_clean(obj: Any) -> Any:
    hits = scan_public(obj)
    if hits:
        raise PublicDtoLeak("public response leaks forbidden fields: " + ", ".join(hits[:10]))
    return obj
