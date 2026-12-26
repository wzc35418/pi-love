"""Thin adapter to ``v1.engine`` (docs/v1/CONTRACT.md §9).

The backend never re-implements ranking / settlement / extraction logic.  Every
algorithm call goes through the bridge functions below, which delegate to
``v1.engine`` (implemented by algo-designer on top of
``prototype/algo_ref``).

TODO(engine): if ``v1.engine`` is not yet on disk, each call raises
``EngineUnavailable`` with a clear message instead of silently duplicating the
algorithm.  Once ``v1/engine`` lands (CONTRACT §9 + Lead update: it re-exports
everything from ``v1.engine``), no backend change is needed.
"""
from __future__ import annotations

import copy
import threading
from datetime import date, datetime
from typing import Any, Mapping, Optional, Sequence

CONTRACT_FUNCTIONS = (
    "build_and_serialize_profile",
    "serialize_profile",
    "deserialize_profile",
    "profile_public_summary",
    "rank_candidates",
    "recommend_detail",
    "run_day",
    "card_dynamics",
    "suggest_topics",
    "extract_for_day",
    "question_seed",
)

# Lab-only debug helpers (docs/v1/LAB.md §5).  Admin-only; never used by the
# public recommendation / settlement paths.
LAB_FUNCTIONS = (
    "lab_meta",
    "profile_debug",
    "debug_recommendations",
    "extract_preview",
)

# Fallback module per function if ``v1.engine`` has not re-exported it yet.
# (algo-designer's CONTRACT §9 layout: profiles / recommend / settlement /
# extraction / topics / questions; LAB.md §5 adds debug; the package __init__
# re-exports the same.)
_FN_MODULES = {
    "build_and_serialize_profile": "profiles",
    "serialize_profile": "profiles",
    "deserialize_profile": "profiles",
    "profile_public_summary": "profiles",
    "rank_candidates": "recommend",
    "recommend_detail": "recommend",
    "run_day": "settlement",
    "card_dynamics": "settlement",
    "suggest_topics": "topics",
    "extract_for_day": "extraction",
    "question_seed": "questions",
    "lab_meta": "debug",
    "profile_debug": "debug",
    "debug_recommendations": "debug",
    "extract_preview": "debug",
}


class EngineUnavailable(RuntimeError):
    """``v1.engine`` (CONTRACT §9) is missing or incomplete."""


_LOCK = threading.RLock()  # re-entrant: question_seed() holds it and calls _fn -> _engine()
_ENGINE: Any = None
_SEED_CACHE: Optional[list] = None


def _engine() -> Any:
    global _ENGINE
    if _ENGINE is None:
        with _LOCK:
            if _ENGINE is None:
                try:
                    import v1.engine as eng  # type: ignore
                except Exception as exc:  # noqa: BLE001
                    raise EngineUnavailable(
                        "v1.engine 尚未就绪（docs/v1/CONTRACT.md §9）：%r" % (exc,)
                    ) from exc
                _ENGINE = eng
    return _ENGINE


def _fn(name: str) -> Any:
    eng = _engine()
    fn = getattr(eng, name, None)
    if fn is not None:
        return fn
    sub = _FN_MODULES.get(name)
    if sub:
        try:
            import importlib

            mod = importlib.import_module(f"v1.engine.{sub}")
            fn = getattr(mod, name, None)
            if fn is not None:
                return fn
        except Exception:  # noqa: BLE001
            pass
    raise EngineUnavailable(
        "v1.engine 缺少 CONTRACT §9 函数 %r（请 algo-designer 落盘）" % (name,)
    )


def engine_ready() -> bool:
    try:
        _engine()
    except EngineUnavailable:
        return False
    for name in CONTRACT_FUNCTIONS:
        try:
            _fn(name)
        except EngineUnavailable:
            return False
    return True


# ---------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------

def question_seed() -> list[dict]:
    """Normalized public question seed Q01–Q11 (from v1.engine.question_seed())."""
    global _SEED_CACHE
    if _SEED_CACHE is None:
        fn = _fn("question_seed")  # resolve before taking the lock (kept re-entrant anyway)
        with _LOCK:
            if _SEED_CACHE is None:
                raw = fn()
                if not isinstance(raw, (list, tuple)) or not raw:
                    raise EngineUnavailable("v1.engine.question_seed() 返回为空")
                _SEED_CACHE = copy.deepcopy(list(raw))
    return copy.deepcopy(_SEED_CACHE)


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------

def build_and_serialize_profile(user_id: str, answers: Mapping[str, Any], *, day: date) -> dict:
    return _fn("build_and_serialize_profile")(user_id, dict(answers), day=day)


def serialize_profile(profile: Any) -> dict:
    return _fn("serialize_profile")(profile)


def deserialize_profile(user_id: str, data: Mapping[str, Any]) -> Any:
    return _fn("deserialize_profile")(user_id, data)


def profile_public_summary(profile_data: Mapping[str, Any]) -> dict:
    raw = _fn("profile_public_summary")(dict(profile_data))
    if not isinstance(raw, Mapping):
        return {"public_tags": [], "public_line": ""}
    tags = raw.get("public_tags") or []
    if not isinstance(tags, (list, tuple)):
        tags = []
    return {
        "public_tags": [str(t) for t in tags][:5],
        "public_line": str(raw.get("public_line") or ""),
    }


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------

def rank_candidates(
    viewer_id: str,
    *,
    profiles: Mapping[str, dict],
    gate: Mapping[str, Any],
    stated_similarity: float,
    today: date,
    opened_candidates: Sequence[str] = (),
    limit: Optional[int] = None,
) -> dict:
    return _fn("rank_candidates")(
        viewer_id,
        profiles=profiles,
        gate=gate,
        stated_similarity=stated_similarity,
        today=today,
        opened_candidates=opened_candidates,
        limit=limit,
    )


def recommend_detail(
    viewer_id: str,
    candidate_id: str,
    *,
    profiles: Mapping[str, dict],
    gate: Mapping[str, Any],
    stated_similarity: float,
    today: date,
) -> Optional[dict]:
    return _fn("recommend_detail")(
        viewer_id,
        candidate_id,
        profiles=profiles,
        gate=gate,
        stated_similarity=stated_similarity,
        today=today,
    )


# ---------------------------------------------------------------------------
# Settlement / extraction
# ---------------------------------------------------------------------------

def extract_for_day(
    conversation_id: str,
    day: date,
    messages: Sequence[dict],
    user_ids: Sequence[str],
) -> dict:
    return _fn("extract_for_day")(conversation_id, day, messages, user_ids)


def run_day(
    day: date,
    *,
    profiles: Mapping[str, dict],
    conversations: Sequence[dict],
    features: Sequence[dict],
    dynamics: Sequence[dict],
    now: Optional[datetime] = None,
) -> dict:
    return _fn("run_day")(
        day,
        profiles=profiles,
        conversations=conversations,
        features=features,
        dynamics=dynamics,
        now=now,
    )


# ---------------------------------------------------------------------------
# Cards / topics
# ---------------------------------------------------------------------------

def card_dynamics(
    dynamics_row: Optional[dict],
    *,
    is_friend: bool,
    today: date,
    latest_message_at: Any = None,
) -> dict:
    return _fn("card_dynamics")(
        dynamics_row,
        is_friend=is_friend,
        today=today,
        latest_message_at=latest_message_at,
    )


def suggest_topics(
    profile_a_data: Mapping[str, Any],
    profile_b_data: Mapping[str, Any],
    recent_messages: Sequence[str],
) -> list[str]:
    raw = _fn("suggest_topics")(dict(profile_a_data), dict(profile_b_data), list(recent_messages))
    if not isinstance(raw, (list, tuple)):
        return []
    return [str(t) for t in raw if str(t).strip()]


# ---------------------------------------------------------------------------
# Lab-only debug helpers (docs/v1/LAB.md §5) — admin endpoints only
# ---------------------------------------------------------------------------

def lab_meta() -> dict:
    raw = _fn("lab_meta")()
    return dict(raw) if isinstance(raw, dict) else {}


def profile_debug(profile_data: Optional[Mapping[str, Any]]) -> dict:
    raw = _fn("profile_debug")(None if profile_data is None else dict(profile_data))
    return dict(raw) if isinstance(raw, dict) else {}


def debug_recommendations(
    viewer_id: str,
    *,
    profiles: Mapping[str, dict],
    gate: Mapping[str, Any],
    stated_similarity: float,
    today: date,
    limit: Optional[int] = None,
) -> dict:
    raw = _fn("debug_recommendations")(
        viewer_id,
        profiles=profiles,
        gate=gate,
        stated_similarity=stated_similarity,
        today=today,
        limit=limit,
    )
    return dict(raw) if isinstance(raw, dict) else {}


def extract_preview(
    conversation_id: str,
    day: date,
    messages: Sequence[dict],
    user_ids: Sequence[str],
) -> dict:
    raw = _fn("extract_preview")(conversation_id, day, list(messages), list(user_ids))
    return dict(raw) if isinstance(raw, dict) else {}
