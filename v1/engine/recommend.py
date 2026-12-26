"""Recommendation bridge for v1 (gate + ranking + reasons).

Public API:

* ``rank_candidates(viewer_id, *, profiles, gate, stated_similarity, today,
  opened_candidates=(), limit=None) -> {"ranked": [...], "excluded": [...]}``
* ``recommend_detail(viewer_id, candidate_id, *, profiles, gate,
  stated_similarity, today) -> dict | None``

The candidate pool is the set of user ids in ``profiles`` (excluding the
viewer). The backend should only pass users who completed onboarding / have a
profile. No score, confidence, order_key, a7/l7 or dimension keys are returned
to the API layer. Reasons use the public classification labels
「可能的共同点」/「可能的互补点」and keep dimension names only inside ``text``.
"""
from __future__ import annotations

import math
from datetime import date
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from ._bootstrap import ALGO_REF, REPO_ROOT  # noqa: F401  (sys.path bootstrap)
from ._time import coerce_date
from .profiles import deserialize_profile, profile_public_summary

from pi_love_algo.explanations import public_reasons
from pi_love_algo.profile import ProfileState
from pi_love_algo.ranking import build_recommendation_plan
from pi_love_algo.scoring import GateContext, check_gate

# gate reason prefixes that are safe to expose to the backend as coarse codes
# (dimension suffixes such as ``value_redline:values.family`` are stripped).
_COARSE_REASONS = {
    "blocked",
    "reported",
    "safety_restricted",
    "severe_conflict",
    "expectation_conflict",
    "boundary_conflict",
    "value_redline",
    "friend_exit_pool",
    "existing_chat",
    "hidden_or_ended",
    "exposure_cooldown",
}


def _pairs(raw: Any) -> List[Tuple[str, str]]:
    """Normalize pair lists robustly; malformed entries are ignored."""
    out: List[Tuple[str, str]] = []
    if not raw or isinstance(raw, (str, bytes)):
        return out
    try:
        iterator = list(raw)
    except TypeError:
        return out
    for item in iterator:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            a, b = str(item[0] or ""), str(item[1] or "")
            if a and b:
                out.append((a, b))
    return out


def _gate_context(gate: Any) -> GateContext:
    g: Mapping[str, Any] = gate if isinstance(gate, Mapping) else {}
    raw_expectations = g.get("expectations")
    expectations: Dict[str, str] = {}
    if isinstance(raw_expectations, Mapping):
        for uid, mode in raw_expectations.items():
            if isinstance(uid, str) and isinstance(mode, str):
                expectations[uid] = mode
    return GateContext(
        blocks=_pairs(g.get("blocks")),
        reports=_pairs(g.get("reports")),
        friends=_pairs(g.get("friends")),
        existing_chats=_pairs(g.get("existing_chats")),
        hidden=_pairs(g.get("hidden")),
        expectations=expectations,
        severe_conflict=_pairs(g.get("severe_conflict")),
        boundary_conflicts=_pairs(g.get("boundary_conflicts")),
        safety_restricted=[str(x) for x in (g.get("safety_restricted") or []) if str(x)],
    )


def _coarse(reason: Any) -> str:
    text = str(reason)
    code = text.split(":", 1)[0]
    return code if code in _COARSE_REASONS else "excluded"


def _coerce_similarity(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.5
    if math.isnan(number) or math.isinf(number):
        return 0.5
    return max(0.0, min(1.0, number))


def _load_profiles(
    raw_profiles: Any, *, viewer_id: str
) -> Tuple[Dict[str, ProfileState], Dict[str, str]]:
    """Deserialize profiles; returns (valid_profiles, invalid_reasons)."""
    valid: Dict[str, ProfileState] = {}
    invalid: Dict[str, str] = {}
    if not isinstance(raw_profiles, Mapping):
        return valid, {viewer_id: "invalid_profiles"}
    for raw_uid, data in raw_profiles.items():
        uid = str(raw_uid)
        try:
            if isinstance(data, ProfileState):
                profile = data.copy()
            else:
                if data is None or (isinstance(data, Mapping) and not data):
                    invalid[uid] = "no_profile"
                    continue
                profile = deserialize_profile(uid, data)
        except Exception:
            invalid[uid] = "invalid_profile"
            continue
        if not profile.entries:
            invalid[uid] = "no_profile"
            continue
        valid[uid] = profile
    return valid, invalid


def _reason_list(
    viewer_id: str,
    candidate_id: str,
    profiles: Mapping[str, ProfileState],
    ctx: GateContext,
) -> List[Dict[str, str]]:
    try:
        return public_reasons(
            viewer_id, candidate_id, profiles, ctx, include_visibility=True
        )
    except Exception:
        return []


def rank_candidates(
    viewer_id: str,
    *,
    profiles: Mapping[str, dict],
    gate: dict,
    stated_similarity: float,
    today: date,
    opened_candidates: Sequence[str] = (),
    limit: Optional[int] = None,
) -> dict:
    """Rank eligible candidates for ``viewer_id``.

    Returns ``{"ranked": [{"candidate_id", "reasons"}], "excluded":
    [{"candidate_id", "reasons"}]}``. ``excluded`` is a complete partition of
    the other profile ids (gate/cooldown failures, invalid/no profile, budget
    or ``limit`` cut); reasons there are coarse codes with no dimension keys.
    No scores / confidence / order keys are returned.
    """
    viewer = str(viewer_id)
    valid, invalid = _load_profiles(profiles, viewer_id=viewer)
    viewer_profile = valid.get(viewer)
    if viewer_profile is None:
        # Backend normally checks onboarding_required before calling; view
        # without a usable viewer profile -> empty ranked, no exception.
        excluded = [
            {"candidate_id": cid, "reasons": [invalid.get(cid, "viewer_no_profile")]}
            for cid in sorted(uid for uid in invalid if uid != viewer)
        ]
        return {"ranked": [], "excluded": excluded}

    candidate_ids = sorted(uid for uid in valid if uid != viewer)
    ctx = _gate_context(gate)
    today_date = coerce_date(today)
    sim = _coerce_similarity(stated_similarity)
    opened: List[str] = [str(x) for x in (opened_candidates or [])]

    plan = build_recommendation_plan(
        viewer,
        candidate_ids,
        valid,
        ctx,
        stated_similarity=sim,
        today=today_date,
        opened_candidates=opened,
    )

    try:
        max_limit = int(limit) if limit is not None else None
    except (TypeError, ValueError):
        max_limit = None
    if max_limit is not None and max_limit < 0:
        max_limit = 0

    ranked: List[Dict[str, Any]] = []
    ranked_ids = set()
    items = list(plan.items)
    if max_limit is not None:
        items = items[:max_limit]
    for item in items:
        cid = item.candidate_id
        ranked_ids.add(cid)
        ranked.append(
            {
                "candidate_id": cid,
                "reasons": _reason_list(viewer, cid, valid, ctx),
            }
        )

    excluded: List[Dict[str, Any]] = []
    plan_excluded = getattr(plan, "excluded", {}) or {}
    for cid in sorted(set(valid) | set(invalid)):
        if cid == viewer or cid in ranked_ids:
            continue
        if cid in invalid:
            reasons = [invalid[cid]]
        elif cid in plan_excluded:
            reasons = sorted({_coarse(r) for r in (plan_excluded[cid] or ("excluded",))})
        elif cid in valid:
            # Eligible but cut by the user's budget / explicit limit.
            reasons = ["limit"]
        else:
            reasons = ["excluded"]
        excluded.append({"candidate_id": cid, "reasons": reasons})
    return {"ranked": ranked, "excluded": excluded}


def recommend_detail(
    viewer_id: str,
    candidate_id: str,
    *,
    profiles: Mapping[str, dict],
    gate: dict,
    stated_similarity: float,
    today: date,
) -> Optional[dict]:
    """Build the engine portion of a recommendation detail, or None.

    Returns ``{"candidate_id", "profile_summary", "reasons"}`` — the backend
    adds display_name / avatar_url from its DB. Gate/visibility is evaluated
    with ``include_visibility=True``; blocked, hidden, existing-chat, friend,
    expectation-conflict, value-redline etc. candidates return None. No scores
    or confidence values are returned.
    """
    viewer = str(viewer_id)
    candidate = str(candidate_id)
    if candidate == viewer:
        return None
    try:
        valid, _invalid = _load_profiles(profiles, viewer_id=viewer)
        if viewer not in valid or candidate not in valid:
            return None
        ctx = _gate_context(gate)
        state = check_gate(
            viewer,
            candidate,
            valid,
            ctx,
            include_visibility=True,
        )
        if not state.passed:
            return None
        reasons = public_reasons(
            viewer, candidate, valid, ctx, include_visibility=True
        )
        summary = profile_public_summary(profiles.get(candidate))
        return {
            "candidate_id": candidate,
            "profile_summary": summary,
            "reasons": reasons,
        }
    except Exception:
        return None


__all__ = ["rank_candidates", "recommend_detail"]
