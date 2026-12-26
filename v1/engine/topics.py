"""Opening-topic bridge for v1.

``suggest_topics(profile_a_data, profile_b_data, recent_messages)`` returns
2–3 safe template topics. It reuses the algo reference templates (shared
interests → complement interest → a sanitized recent topic → generic
fallbacks) and never exposes numeric values, dimension keys or sensitive
content. Recent messages are treated as untrusted text and filtered by
``text_safety`` before any use.
"""
from __future__ import annotations

from typing import Any, List, Mapping, Optional, Sequence

from ._bootstrap import ALGO_REF, REPO_ROOT  # noqa: F401  (sys.path bootstrap)
from .profiles import deserialize_profile

from pi_love_algo.profile import ProfileState
from pi_love_algo.text_safety import ensure_safe_public_text, is_safe_topic_candidate
from pi_love_algo.topics import FALLBACK_TOPICS, suggest_topics as _algo_suggest_topics


def _profile_or_empty(uid: str, data: Any) -> ProfileState:
    if isinstance(data, ProfileState):
        return data
    if data is None or data == {}:
        return ProfileState(uid)
    try:
        return deserialize_profile(uid, data)
    except Exception:
        return ProfileState(uid)


def _recent_texts(recent_messages: Sequence[Any]) -> List[str]:
    texts: List[str] = []
    for item in recent_messages or []:
        if isinstance(item, str):
            text = item.strip()
        elif isinstance(item, Mapping):
            raw = item.get("body", item.get("text", item.get("content", "")))
            text = raw.strip() if isinstance(raw, str) else ""
        else:
            text = ""
        if text:
            texts.append(text)
    # Only the latest few are relevant; text_safety filters unsafe/too long.
    return texts[-5:]


def suggest_topics(
    profile_a_data: dict,
    profile_b_data: dict,
    recent_messages: Sequence[str],
) -> List[str]:
    """Return 2–3 safe opening topics for the two users."""
    profile_a = _profile_or_empty("a", profile_a_data)
    profile_b = _profile_or_empty("b", profile_b_data)
    recent = _recent_texts(recent_messages)

    topics: List[str] = []
    try:
        topics = list(
            _algo_suggest_topics(profile_a, profile_b, recent_topics=recent)
        )
    except Exception:
        topics = []

    # Safety net: algo templates already pass text_safety; still validate and
    # top up with generic fallbacks so the API always returns 2–3 safe topics.
    safe: List[str] = []
    for text in topics:
        if not isinstance(text, str) or text in safe:
            continue
        if not is_safe_topic_candidate(text, max_len=60):
            continue
        safe.append(text)
    for fallback in FALLBACK_TOPICS:
        if len(safe) >= 3:
            break
        if fallback not in safe:
            safe.append(fallback)
    # Last check with ensure_safe_public_text (raises only on programming error;
    # fallbacks are known-safe). Keep at most 3 topics.
    result = [ensure_safe_public_text(text) for text in safe[:3]]
    return result if len(result) >= 2 else list(FALLBACK_TOPICS[:3])


__all__ = ["suggest_topics"]
