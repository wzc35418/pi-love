"""v1 algorithm bridge (``v1/engine``).

Public functions are re-exported here for the backend::

    from v1.engine import (
        build_and_serialize_profile, serialize_profile, deserialize_profile,
        profile_public_summary, question_seed, rank_candidates,
        recommend_detail, run_day, card_dynamics, suggest_topics,
        extract_for_day,
    )

All engine I/O is JSON-serializable. Public return values never contain
matching scores, confidence values, order_key/a7/l7 or questionnaire answers.
The module bootstraps ``prototype/algo_ref`` onto ``sys.path`` so it works
from the repository root without PYTHONPATH.
"""
from __future__ import annotations

from ._bootstrap import ALGO_REF, ENGINE_DIR, REPO_ROOT, V1_DIR  # noqa: F401

from .profiles import (
    build_and_serialize_profile,
    deserialize_profile,
    profile_public_summary,
    serialize_profile,
)
from .recommend import rank_candidates, recommend_detail
from .settlement import card_dynamics, run_day
from .extraction import extract_for_day
from .topics import suggest_topics
from .questions import QUESTION_SEED, question_seed

__all__ = [
    "QUESTION_SEED",
    "build_and_serialize_profile",
    "card_dynamics",
    "deserialize_profile",
    "extract_for_day",
    "profile_public_summary",
    "question_seed",
    "rank_candidates",
    "recommend_detail",
    "run_day",
    "serialize_profile",
    "suggest_topics",
]
