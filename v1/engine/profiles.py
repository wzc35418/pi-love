"""Profile bridge between the v1 backend and ``prototype/algo_ref``.

Serialized profile shape (JSON-serializable, opaque to the backend)::

    {
      "user_id": "lin",
      "entries": {
        "values.family": {
          "value": 1.0, "confidence": 0.6, "n_obs": 1,
          "days": ["2026-01-01"],
          "updated_day": "2026-01-01",
          "half_life_days": null
        }, ...
      },
      "settled_days": ["2026-01-10", ...]
    }

``entries`` keeps the full ``ProfileState`` information needed for a lossless
round-trip (including each entry's ``days`` set and ``updated_day``).
``settled_days`` is bridge metadata used by ``settlement.run_day`` to keep
same-day settlement replays from applying profile updates twice; the backend
only needs to persist the whole dict and pass it back unchanged.

Legacy input shaped like ``{"long_term": {...}, "short_term": {...}}`` (the
algo reference's ``ProfileState.to_storage()``) is also accepted by
``deserialize_profile`` for convenience.
"""
from __future__ import annotations

import json
from datetime import date
from typing import Any, Dict, Iterable, Mapping, Optional, Set

from ._bootstrap import ALGO_REF, REPO_ROOT  # noqa: F401  (sys.path bootstrap)
from ._time import coerce_date, coerce_optional_date, iso_date

from pi_love_algo.dto import public_profile_summary
from pi_love_algo.profile import ProfileEntry, ProfileState
from pi_love_algo.questions import QUESTIONNAIRE, build_initial_profile

_SETTLED_DAYS_ATTR = "_v1_settled_days"


# ---------------------------------------------------------------------------
# Public summary
# ---------------------------------------------------------------------------
def _empty_public_summary() -> Dict[str, Any]:
    return {"public_tags": [], "public_line": ""}


def profile_public_summary(profile_data: Any) -> Dict[str, Any]:
    """Return ``{'public_tags': [...], 'public_line': '...'}``.

    Only explainable public tags are exposed (currently interests + style
    polarities from ``dto.public_tags``); no numeric values, confidence or
    dimension keys leak. Empty/missing profiles (e.g. onboarding not completed)
    return ``{public_tags: [], public_line: ""}`` per CONTRACT §1.2.
    """
    if profile_data is None:
        return _empty_public_summary()
    if isinstance(profile_data, ProfileState):
        profile = profile_data
    elif isinstance(profile_data, str):
        try:
            profile_data = json.loads(profile_data)
        except Exception:
            return _empty_public_summary()
        return profile_public_summary(profile_data)
    elif isinstance(profile_data, Mapping):
        try:
            profile = deserialize_profile(str(profile_data.get("user_id", "")), dict(profile_data))
        except Exception:
            return _empty_public_summary()
    else:
        return _empty_public_summary()

    if not profile.entries:
        return _empty_public_summary()
    try:
        summary = public_profile_summary(profile)
    except Exception:
        return _empty_public_summary()
    tags = list(summary.get("public_tags") or [])
    line = str(summary.get("public_line") or "")
    return {"public_tags": tags, "public_line": line}


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------
def _entry_to_dict(entry: ProfileEntry) -> Dict[str, Any]:
    days = sorted(d for d in (entry.days or set()) if isinstance(d, date))
    return {
        "value": float(entry.value),
        "confidence": float(entry.confidence),
        "n_obs": int(entry.n_obs),
        "days": [d.isoformat() for d in days or sorted(entry.days or set())],
        "updated_day": iso_date(entry.updated_day),
        "half_life_days": entry.half_life_days,
    }


def _entry_from_dict(item: Mapping[str, Any]) -> ProfileEntry:
    if not isinstance(item, Mapping):
        raise ValueError("profile entry must be a mapping")
    value = float(item.get("value", 0.0))
    confidence = float(item.get("confidence", 0.0))
    n_obs = int(item.get("n_obs", 1) or 0)
    days: Set[date] = set()
    raw_days = item.get("days")
    if isinstance(raw_days, (list, tuple, set)):
        for raw_day in raw_days:
            try:
                days.add(coerce_date(raw_day))
            except Exception:
                continue
    updated_raw = item.get("updated_day", item.get("updated_at"))
    updated_day = None
    try:
        updated_day = coerce_optional_date(updated_raw)
    except Exception:
        updated_day = None
    half_life = item.get("half_life_days")
    try:
        half_life = float(half_life) if half_life is not None else None
    except (TypeError, ValueError):
        half_life = None
    if updated_day is not None and not days:
        days.add(updated_day)
    return ProfileEntry(
        value=value,
        confidence=confidence,
        n_obs=n_obs,
        days=days,
        updated_day=updated_day,
        half_life_days=half_life,
    )


def serialize_profile(profile: ProfileState) -> Dict[str, Any]:
    """JSON-serializable ProfileState structure for persistence."""
    entries: Dict[str, Any] = {}
    for key in sorted(profile.entries):
        entries[key] = _entry_to_dict(profile.entries[key])
    data: Dict[str, Any] = {
        "user_id": profile.user_id,
        "entries": entries,
        "settled_days": [d.isoformat() for d in sorted(settled_days_of(profile))],
    }
    return data


def _legacy_entries(data: Mapping[str, Any]) -> Dict[str, ProfileEntry]:
    entries: Dict[str, ProfileEntry] = {}
    for group in ("long_term", "short_term"):
        raw_group = data.get(group)
        if not isinstance(raw_group, Mapping):
            continue
        for key, item in raw_group.items():
            if key in entries or not isinstance(key, str):
                continue
            try:
                entry = _entry_from_dict(item)
            except Exception:
                continue
            if entry.half_life_days is None and group == "short_term":
                try:
                    from pi_love_algo.dimensions import REGISTRY as _REG

                    dim = _REG.get(key)
                    if dim is not None and dim.half_life_days is not None:
                        entry.half_life_days = float(dim.half_life_days)
                except Exception:
                    pass
            entries[key] = entry
    return entries


def deserialize_profile(user_id: str, data: Any) -> ProfileState:
    """Rebuild a ``ProfileState`` from the serialized structure.

    Accepts the bridge's own shape as well as the algo reference's
    ``long_term/short_term`` storage shape. Raises ValueError on malformed data.
    """
    if data is None:
        data = {}
    if isinstance(data, ProfileState):
        profile = data.copy()
        profile._v1_settled_days = set(settled_days_of(data))  # type: ignore[attr-defined]
        return profile
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception as exc:
            raise ValueError("invalid profile JSON: %s" % exc) from exc
    if not isinstance(data, Mapping):
        raise ValueError("profile data must be a mapping")

    uid = str(user_id or data.get("user_id") or "")
    if not uid:
        uid = str(data.get("user_id") or "")
    entries: Dict[str, ProfileEntry] = {}
    if "entries" in data:
        raw_entries = data.get("entries") or {}
        if not isinstance(raw_entries, Mapping):
            raise ValueError("profile entries must be a mapping")
        for key, item in raw_entries.items():
            if not isinstance(key, str):
                continue
            entries[key] = _entry_from_dict(item)
    else:
        entries = _legacy_entries(data)

    profile = ProfileState(user_id=uid, entries=entries)
    applied: Set[date] = set()
    raw_settled = data.get("settled_days")
    if isinstance(raw_settled, (list, tuple, set)):
        for day in raw_settled:
            try:
                applied.add(coerce_date(day))
            except Exception:
                continue
    profile._v1_settled_days = applied  # type: ignore[attr-defined]
    return profile


# ---------------------------------------------------------------------------
# Bridge metadata helpers (used by settlement.run_day)
# ---------------------------------------------------------------------------
def settled_days_of(profile: ProfileState) -> Set[date]:
    raw = getattr(profile, _SETTLED_DAYS_ATTR, None)
    out: Set[date] = set()
    if isinstance(raw, (set, list, tuple)):
        for item in raw:
            if isinstance(item, date):
                out.add(item.date() if hasattr(item, "date") and not isinstance(item, date) else item)
            else:
                try:
                    out.add(coerce_date(item))
                except Exception:
                    continue
    return out


def mark_settled_day(profile: ProfileState, day: date) -> None:
    applied = settled_days_of(profile)
    applied.add(coerce_date(day))
    setattr(profile, _SETTLED_DAYS_ATTR, applied)


def copy_profile_with_meta(profile: ProfileState) -> ProfileState:
    """Deep-enough copy preserving bridge metadata (used for replay protection)."""
    clone = profile.copy()
    setattr(clone, _SETTLED_DAYS_ATTR, set(settled_days_of(profile)))
    return clone


# ---------------------------------------------------------------------------
# Initial profile
# ---------------------------------------------------------------------------
def build_and_serialize_profile(user_id: str, answers: dict, *, day: date) -> Dict[str, Any]:
    """Build the initial long-term profile from answers and serialize it.

    Invalid answers (unknown question id, wrong type/range/option) raise
    ``ValueError`` so the API layer can return 422 atomically; the API layer
    is expected to validate before calling, but this keeps bad data out of the
    profile store. Unanswered questions stay unknown; Q11 is unscored.
    """
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("user_id is required")
    if answers is None:
        answers = {}
    if not isinstance(answers, Mapping):
        raise TypeError("answers must be a mapping")
    known_ids = {q.id for q in QUESTIONNAIRE}
    unknown = [str(k) for k in answers.keys() if k not in known_ids]
    if unknown:
        raise ValueError("unknown question ids: %s" % ", ".join(sorted(unknown)))
    day_value = coerce_date(day)
    profile, report = build_initial_profile(str(user_id), dict(answers), day=day_value)
    if report.errors:
        details = "; ".join("%s: %s" % (qid, msg) for qid, msg in report.errors)
        raise ValueError("invalid answers: %s" % details)
    return serialize_profile(profile)


__all__ = [
    "build_and_serialize_profile",
    "copy_profile_with_meta",
    "deserialize_profile",
    "mark_settled_day",
    "profile_public_summary",
    "serialize_profile",
    "settled_days_of",
]
