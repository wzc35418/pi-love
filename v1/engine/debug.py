"""Admin-only algorithm lab bridge (``docs/v1/LAB.md`` §5).

These helpers are intentionally **not** used by public recommendation /
profile / settlement endpoints. They expose internal algorithm diagnostics
(scores, confidence, raw dimensions) for the admin-only Lab console, while
remaining pure/read-only: no database, no files, no network (except that
``extract_preview`` reuses the optional LLM path of ``extract_for_day`` when the
caller already verified eligibility; the deterministic local path never
touches the network).

Callers must enforce admin-only authorization and (for ``extract_preview``)
only pass messages from an effective-consent conversation that fall on the
chosen day and `>= effective_since`.  Nothing here is exported through public
DTOs.
"""
from __future__ import annotations

from dataclasses import fields as dataclass_fields
from datetime import date
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from ._bootstrap import ALGO_REF, REPO_ROOT  # noqa: F401  (sys.path bootstrap)
from ._time import coerce_date, iso_date
from .extraction import extract_for_day_with_provider
from .profiles import deserialize_profile
from .recommend import (
    _coerce_similarity,
    _gate_context,
    _load_profiles,
    _reason_list,
)

from pi_love_algo.config import DEFAULT_CONFIG, REFERENCE_VERSION
from pi_love_algo.dimensions import REGISTRY
from pi_love_algo.extraction import validate_extraction
from pi_love_algo.preferences import compute_pi_u_from_similarity
from pi_love_algo.profile import ProfileState, profile_summary
from pi_love_algo.questions import QUESTIONNAIRE, onboarding_dimension_keys
from pi_love_algo.ranking import build_recommendation_plan
from pi_love_algo.scoring import score_pair
from pi_love_algo.settlement import API_OUTCOMES

# ---------------------------------------------------------------------------
# Labels / normalization
# ---------------------------------------------------------------------------
# The algo reference emits these raw gate reason codes/prefixes:
#   blocked, reported, safety_restricted, severe_conflict, expectation_conflict,
#   boundary_conflict, value_redline:<dim>, friend_exit_pool, existing_chat,
#   hidden_or_ended, exposure_cooldown
# For the Lab UI we normalize them to stable short codes (matching LAB.md's
# example names) and expose labels for both the short codes and raw aliases so
# either can be looked up.
_GATE_SHORT_CODES = {
    "friend_exit_pool": "friend",
    "hidden_or_ended": "hidden",
    "exposure_cooldown": "cooldown",
}

GATE_REASON_LABELS: Dict[str, str] = {
    # normalized short codes (used by debug outputs)
    "blocked": "已屏蔽",
    "reported": "已举报",
    "safety_restricted": "安全保护限制",
    "severe_conflict": "严重冲突",
    "boundary_conflict": "底线不接受项冲突",
    "value_redline": "价值观红线",
    "expectation_conflict": "关系预期冲突",
    "friend": "已是好友",
    "existing_chat": "已有会话",
    "hidden": "已隐藏/结束",
    "cooldown": "曝光冷却",
    # raw algo_ref aliases (kept so passthrough code can still resolve labels)
    "friend_exit_pool": "已是好友",
    "hidden_or_ended": "已隐藏/结束",
    "exposure_cooldown": "曝光冷却",
}

# All LAB §1.1 keys must be present (plus any additional AlgoConfig values).
_REQUIRED_CONFIG_KEYS: tuple = (
    "min_conf_short",
    "min_conf_long",
    "min_long_days",
    "alpha_long",
    "alpha_mid",
    "half_life_short",
    "lambda_c",
    "lambda_v",
    "tau_compat",
    "lambda_k",
    "pi_min",
    "pi_max",
    "floor_presence",
    "opacity_floor",
    "w_a7",
    "w_l7",
    "w_recency",
    "w_mutual",
    "w_silent",
    "grace_days",
    "grace_presence",
    "recency_tau_days",
    "unconsented_presence",
)

_DEFAULT_OPACITY = 1.0


def _gate_code(raw: Any) -> str:
    """Normalize one raw gate reason (prefix or prefix:detail) to a short code."""
    text = str(raw)
    base = text.split(":", 1)[0]
    return _GATE_SHORT_CODES.get(base, base)


def _gate_reason_objects(raw_reasons: Iterable[Any]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen = set()
    for raw in raw_reasons or ():
        code = _gate_code(raw)
        if not code or code in seen:
            continue
        seen.add(code)
        out.append({"code": code, "label": GATE_REASON_LABELS.get(code, code)})
    return out


def _gate_codes(raw_reasons: Iterable[Any]) -> List[str]:
    return [item["code"] for item in _gate_reason_objects(raw_reasons)]


# ---------------------------------------------------------------------------
# lab_meta
# ---------------------------------------------------------------------------
def _config_payload() -> Dict[str, Any]:
    cfg = DEFAULT_CONFIG
    out: Dict[str, Any] = {}
    for key in _REQUIRED_CONFIG_KEYS:
        if hasattr(cfg, key):
            out[key] = getattr(cfg, key)
    # expose the rest of the reference config for the Lab parameter panel
    for field in dataclass_fields(cfg.__class__):
        if field.name not in out:
            out[field.name] = getattr(cfg, field.name)
    out["default_opacity"] = _DEFAULT_OPACITY
    return out


def _dimension_rows() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for dim in REGISTRY.values():
        rows.append(
            {
                "key": dim.key,
                "label": dim.label,
                "family": dim.family,
                "layer": dim.layer,
                "explainable": bool(dim.explainable),
                "complement": bool(dim.allows_complement),
            }
        )
    return rows


def lab_meta() -> Dict[str, Any]:
    """Return Lab metadata: engine id, config, dimension registry, labels.

    ``logical_date`` is intentionally omitted (it is backend/DB state and is
    added by the Lab endpoint); this function is pure and offline.
    """
    return {
        "engine": REFERENCE_VERSION,
        "question_count": len(QUESTIONNAIRE),
        "outcome_values": list(API_OUTCOMES),
        "config": _config_payload(),
        "dimensions": _dimension_rows(),
        "gate_reason_labels": dict(GATE_REASON_LABELS),
    }


# ---------------------------------------------------------------------------
# profile_debug
# ---------------------------------------------------------------------------
def _empty_profile_debug() -> Dict[str, Any]:
    return {
        "entries": [],
        "coverage": 0.0,
        "mean_confidence": 0.0,
        "profile_confidence": 0.0,
    }


def profile_debug(profile_data: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """Return all internal profile entries + coverage/confidence diagnostics.

    ``None`` / empty / unreadable profile → ``entries=[]`` and zero summaries.
    Reads the serialized profile without mutating it (deserialize creates a
    fresh ProfileState). ``coverage`` uses the same onboarding dimension keys
    as the recommendation ranker's ``profile_summary`` so the numbers are
    consistent with plan.user_confidence.
    """
    if profile_data is None:
        return _empty_profile_debug()
    if isinstance(profile_data, ProfileState):
        profile = profile_data
    elif isinstance(profile_data, Mapping):
        if not profile_data:
            return _empty_profile_debug()
        try:
            uid = str(profile_data.get("user_id", ""))
            profile = deserialize_profile(uid, dict(profile_data))
        except Exception:
            return _empty_profile_debug()
    else:
        return _empty_profile_debug()
    if not profile.entries:
        return _empty_profile_debug()

    rows: List[Dict[str, Any]] = []
    for key in sorted(profile.entries):
        entry = profile.entries[key]
        dim = REGISTRY.get(key)
        days: List[str] = []
        try:
            days = sorted(
                d.isoformat() for d in (entry.days or set()) if hasattr(d, "isoformat")
            )
        except Exception:
            days = []
        updated = entry.updated_day.isoformat() if entry.updated_day is not None else None
        rows.append(
            {
                "key": key,
                "label": dim.label if dim is not None else key,
                "family": dim.family if dim is not None else "",
                "layer": dim.layer if dim is not None else "",
                "explainable": bool(dim.explainable) if dim is not None else False,
                "complement": bool(dim.allows_complement) if dim is not None else False,
                "value": float(entry.value),
                "confidence": float(entry.confidence),
                "n_obs": int(entry.n_obs),
                "updated_day": updated,
                "days": days,
            }
        )

    try:
        summary = profile_summary(
            profile,
            registry=REGISTRY,
            onboarding_keys=onboarding_dimension_keys(REGISTRY),
            cfg=DEFAULT_CONFIG,
        )
        coverage = float(summary.get("coverage", 0.0))
        mean_conf = float(summary.get("mean_confidence", 0.0))
        profile_conf = float(summary.get("profile_confidence", 0.0))
    except Exception:
        coverage = mean_conf = profile_conf = 0.0

    return {
        "entries": rows,
        "coverage": coverage,
        "mean_confidence": mean_conf,
        "profile_confidence": profile_conf,
    }


# ---------------------------------------------------------------------------
# debug_recommendations
# ---------------------------------------------------------------------------
def _empty_plan_payload() -> Dict[str, Any]:
    return {
        "requested_n": 0,
        "user_confidence": 0.0,
        "explore_ratio": 0.0,
        "exploit_slots": 0,
        "explore_slots": 0,
        "items": [],
    }


def _plan_item_payload(item: Any) -> Dict[str, Any]:
    return {
        "candidate_id": str(item.candidate_id),
        "mode": str(item.mode),
        "score": float(item.score),
        "c": float(item.c),
        "k": float(item.k),
        "pi": float(item.pi),
        "gate_reasons": _gate_codes(getattr(item, "gate_reasons", ()) or ()),
    }


def _score_payload(score: Any) -> Dict[str, Any]:
    return {
        "c": float(score.c),
        "k": float(score.k),
        "s": float(score.s),
        "pi": float(score.pi),
        "c_raw": float(score.c_raw),
        "c_values": float(score.c_values),
        "c_traits": float(score.c_traits),
        "k_raw": float(score.k_raw),
        "complement_terms": [str(term.dimension_key) for term in score.complement_terms],
        "gate_reasons": _gate_codes(score.gate.reasons),
    }


def _coerce_limit(limit: Any) -> Optional[int]:
    if limit is None:
        return None
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return None
    return max(0, value)


def debug_recommendations(
    viewer_id: str,
    *,
    profiles: Mapping[str, dict],
    gate: dict,
    stated_similarity: float,
    today: date,
    limit: Optional[int] = None,
) -> Dict[str, Any]:
    """Return the full internal recommendation plan + per-candidate diagnostics.

    Uses the exact same profile parsing, GateContext, stated-similarity
    coercion, date handling and ``build_recommendation_plan`` call as the
    public ``rank_candidates`` (opened_candidates empty, no exposure history),
    so with the same inputs and ``limit=None`` the order of ``plan.items`` is
    identical to the public ranked list.  Pure: inputs are not mutated and no
    state/exposure is recorded.

    Candidate order is sorted by candidate_id. See LAB.md §2.1/§5 for fields.
    """
    viewer = str(viewer_id)
    valid, invalid = _load_profiles(profiles, viewer_id=viewer)
    viewer_profile = valid.get(viewer)
    if viewer_profile is None:
        # Backend performs 404/409 checks before calling; stay safe if not.
        return {"plan": _empty_plan_payload(), "candidates": []}

    ctx = _gate_context(gate)
    today_date = coerce_date(today)
    sim = _coerce_similarity(stated_similarity)
    candidate_ids = sorted(uid for uid in valid if uid != viewer)

    plan = build_recommendation_plan(
        viewer,
        candidate_ids,
        valid,
        ctx,
        stated_similarity=sim,
        today=today_date,
        opened_candidates=[],
    )
    pi_u = compute_pi_u_from_similarity(sim, None, DEFAULT_CONFIG)

    max_limit = _coerce_limit(limit)
    full_items = list(plan.items)
    exposed_items = full_items[:max_limit] if max_limit is not None else full_items
    exposed_index = {item.candidate_id: item for item in exposed_items}

    plan_payload: Dict[str, Any] = {
        "requested_n": int(plan.requested_n),
        "user_confidence": float(plan.user_confidence),
        "explore_ratio": float(plan.explore_ratio),
        "exploit_slots": int(plan.exploit_slots),
        "explore_slots": int(plan.explore_slots),
        "items": [_plan_item_payload(item) for item in exposed_items],
    }

    candidates: List[Dict[str, Any]] = []
    all_ids = sorted((set(valid) | set(invalid)) - {viewer})
    for cid in all_ids:
        if cid not in valid:
            candidates.append(
                {
                    "candidate_id": cid,
                    "has_profile": False,
                    "gate": {"passed": False, "reasons": []},
                    "score": None,
                    "in_plan": False,
                    "mode": None,
                    "reasons": [],
                    "excluded_reason": "no_profile",
                }
            )
            continue

        score = score_pair(
            viewer,
            cid,
            valid,
            ctx,
            pi_u=pi_u,
            include_visibility=True,
        )
        gate_objects = _gate_reason_objects(score.gate.reasons)
        gate_codes = [item["code"] for item in gate_objects]
        gate_payload = {"passed": bool(score.gate.passed), "reasons": gate_objects}

        if not score.gate.passed:
            candidates.append(
                {
                    "candidate_id": cid,
                    "has_profile": True,
                    "gate": gate_payload,
                    "score": None,
                    "in_plan": False,
                    "mode": None,
                    "reasons": [],
                    "excluded_reason": gate_codes[0] if gate_codes else "gate_failed",
                }
            )
            continue

        item = exposed_index.get(cid)
        in_plan = item is not None
        candidate = {
            "candidate_id": cid,
            "has_profile": True,
            "gate": gate_payload,
            "score": _score_payload(score),
            "in_plan": in_plan,
            "mode": str(item.mode) if item is not None else None,
            "reasons": _reason_list(viewer, cid, valid, ctx),
            "excluded_reason": None if in_plan else "not_in_plan",
        }
        candidates.append(candidate)

    return {"plan": plan_payload, "candidates": candidates}


# ---------------------------------------------------------------------------
# extract_preview
# ---------------------------------------------------------------------------
def extract_preview(
    conversation_id: str,
    day: date,
    messages: Sequence[dict],
    user_ids: Sequence[str],
) -> Dict[str, Any]:
    """Run the extraction provider on already-eligible messages without persisting.

    Returns ``{'provider': 'local'|'llm', 'raw': dict|None,
    'validation': {'ok': bool, 'errors': [str]}}``. ``provider`` reflects what
    was actually used: ``"llm"`` only when the optional LLM call succeeded and
    its filtered output was adopted; any failure/fallback yields ``"local"``.

    Empty ``messages`` never calls an LLM and returns a clear validation error
    (``raw=None, validation.ok=False, errors=["no_messages"]``). The caller is
    responsible for enforcing effective consent and day/effective_since
    eligibility before calling; this function has no consent inputs and never
    reads the database.
    """
    day_value = coerce_date(day)
    raw_messages = [m for m in (messages or []) if isinstance(m, Mapping)]
    if not raw_messages:
        return {
            "provider": "local",
            "raw": None,
            "validation": {"ok": False, "errors": ["no_messages"]},
        }

    raw, provider = extract_for_day_with_provider(
        str(conversation_id), day_value, raw_messages, user_ids
    )
    participants: List[str] = []
    for uid in user_ids or []:
        text = str(uid)
        if text and text not in participants:
            participants.append(text)
    input_ids: List[str] = []
    for message in raw_messages:
        raw_id = message.get("id")
        if raw_id is None:
            continue
        message_id = str(raw_id)
        if message_id and message_id not in input_ids:
            input_ids.append(message_id)

    try:
        outcome = validate_extraction(
            raw,
            participants=participants,
            input_message_ids=input_ids,
        )
        validation = {"ok": bool(outcome.ok), "errors": [str(e) for e in outcome.errors]}
    except Exception as exc:  # defensive: never leak an unstructured crash
        validation = {"ok": False, "errors": [str(exc)]}
    return {"provider": provider, "raw": raw, "validation": validation}


__all__ = [
    "GATE_REASON_LABELS",
    "debug_recommendations",
    "extract_preview",
    "lab_meta",
    "profile_debug",
]
