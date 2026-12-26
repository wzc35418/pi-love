"""Settlement bridge for v1 — wraps ``prototype/algo_ref`` SettlementEngine.

Public API:

* ``run_day(day, *, profiles, conversations, features, dynamics, now=None)``
* ``card_dynamics(dynamics_row, *, is_friend, today, latest_message_at=None)``

``run_day`` restores serialized profiles / features / dynamics into a fresh
``SettlementEngine``, converts the conversation payloads, optionally fills
missing new-day extractions (local deterministic or configured LLM), runs one
settlement day, and returns JSON-serializable updated state:

    {"profiles": {...}, "features": [...], "dynamics": [...],
     "settlements": [api outcome dict...], "counts": {...}}

``settlements`` are already canonical API outcomes via ``to_api_result``
(``processed / skipped_no_messages / skipped_not_effective / frozen / failed``).
Internal statuses such as ``settled``/``skipped_revoked`` never leave this
module. Internally the bridge serialized feature/dynamics shapes are defined by
``_feature_to_dict`` / ``_dynamics_to_dict``; the backend persists them and
passes them back unchanged.

Idempotency notes
-----------------
* Existing successful daily features (``extraction_ok=True``) are never
  overwritten; the algo engine reuses them from the restored feature map.
* Serialized profiles carry ``settled_days`` bridge metadata. On a same-day
  replay, profiles that already have that day applied are snapshotted and
  restored after ``settle_day`` so window observations are not applied twice.
  The backend must persist the whole serialized profile dict, including
  ``settled_days``.
"""
from __future__ import annotations

import json
from datetime import date, datetime, time as dtime
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from ._bootstrap import ALGO_REF, REPO_ROOT  # noqa: F401  (sys.path bootstrap)
from .extraction import extract_for_day
from .profiles import (
    copy_profile_with_meta,
    deserialize_profile,
    mark_settled_day,
    serialize_profile,
    settled_days_of,
)
from ._time import (
    coerce_date,
    coerce_datetime,
    coerce_optional_date,
    coerce_optional_datetime,
    iso_date,
    iso_datetime,
)

from pi_love_algo.config import DYNAMICS_VERSION
from pi_love_algo.consent import ConsentRecord, effective_consent
from pi_love_algo.daily_signals import BehaviorDay, Message
from pi_love_algo.dynamics import Dynamics, presence_view
from pi_love_algo.extraction import ConversationState
from pi_love_algo.profile import DimensionObservation, ProfileState
from pi_love_algo.settlement import (
    ConversationSnapshot,
    DailyFeature,
    SettlementEngine,
    to_api_result,
    window_days,
)

_CONSENT_STATUSES = {"none", "granted", "revoked"}


# ---------------------------------------------------------------------------
# Serialization: profiles handled in profiles.py; features & dynamics here
# ---------------------------------------------------------------------------
def _feature_to_dict(feature: DailyFeature) -> Dict[str, Any]:
    behavior = feature.behavior
    behavior_dict = {
        "day": iso_date(behavior.day),
        "total": int(behavior.total),
        "per_user": {str(uid): int(count) for uid, count in sorted(behavior.per_user.items())},
        "balance": float(behavior.balance),
        "reply_rate": float(behavior.reply_rate),
        "question_component": float(behavior.question_component),
        "length_component": float(behavior.length_component),
        "active": bool(behavior.active),
        "mutual": bool(behavior.mutual),
        "score": float(behavior.score),
    }
    observations = [
        {
            "user_id": o.user_id,
            "dimension_key": o.dimension_key,
            "value": float(o.value),
            "confidence": float(o.confidence),
            "day": iso_date(o.day),
            "source": o.source,
            "conversation_id": o.conversation_id,
            "evidence_message_ids": list(o.evidence_message_ids),
            "kind": o.kind,
        }
        for o in feature.observations
    ]
    state = feature.conversation_state
    state_dict = (
        {
            "engagement": float(state.engagement),
            "emotional_tone": float(state.emotional_tone),
            "conflict_risk": float(state.conflict_risk),
            "evidence_message_ids": list(state.evidence_message_ids),
        }
        if state is not None
        else None
    )
    extraction = None
    if feature.extraction_ok and state is not None:
        extraction = {
            "observations": [
                {
                    "subject_user_id": o["user_id"],
                    "dimension_key": o["dimension_key"],
                    "value": o["value"],
                    "confidence": o["confidence"],
                    "evidence_message_ids": o["evidence_message_ids"],
                    "kind": o["kind"],
                }
                for o in observations
            ],
            "conversation_state": state_dict,
            "topics": list(feature.topics),
        }
    return {
        "conversation_id": feature.conversation_id,
        "feature_date": iso_date(feature.feature_date),
        "message_count": int(behavior.total),
        "behavior": behavior_dict,
        "behavior_score": float(feature.behavior_score),
        "quality_score": (
            float(feature.quality_score) if feature.quality_score is not None else None
        ),
        "extraction_ok": bool(feature.extraction_ok),
        "extraction_present": bool(feature.extraction_present),
        "extraction_errors": list(feature.extraction_errors),
        "status": str(feature.status),
        "observations": observations,
        "conversation_state": state_dict,
        "topics": list(feature.topics),
        "consent_epoch_started_at": iso_datetime(feature.consent_epoch_started_at),
        "extraction": extraction,
    }


def _feature_from_dict(data: Any) -> DailyFeature:
    if not isinstance(data, Mapping):
        raise ValueError("feature must be a mapping")
    conversation_id = str(data.get("conversation_id") or "")
    if not conversation_id:
        raise ValueError("feature.conversation_id required")
    raw_date = data.get("feature_date", data.get("date"))
    if raw_date is None:
        raise ValueError("feature.feature_date required")
    feature_date = coerce_date(raw_date)

    behavior_raw = data.get("behavior")
    behavior_score = float(data.get("behavior_score", 0.0) or 0.0)
    if isinstance(behavior_raw, Mapping):
        per_user_raw = behavior_raw.get("per_user") or {}
        per_user = {
            str(uid): int(count)
            for uid, count in (per_user_raw.items() if isinstance(per_user_raw, Mapping) else [])
        }
        behavior = BehaviorDay(
            day=coerce_date(behavior_raw.get("day", feature_date)),
            total=int(behavior_raw.get("total", data.get("message_count", 0)) or 0),
            per_user=per_user,
            balance=float(behavior_raw.get("balance", 0.0) or 0.0),
            reply_rate=float(behavior_raw.get("reply_rate", 0.0) or 0.0),
            question_component=float(behavior_raw.get("question_component", 0.0) or 0.0),
            length_component=float(behavior_raw.get("length_component", 0.0) or 0.0),
            active=bool(behavior_raw.get("active", False)),
            mutual=bool(behavior_raw.get("mutual", False)),
            score=float(behavior_raw.get("score", behavior_score) or 0.0),
        )
    else:
        total = int(data.get("message_count", 0) or 0)
        behavior = BehaviorDay(
            day=feature_date,
            total=total,
            per_user={},
            balance=0.0,
            reply_rate=0.0,
            question_component=0.0,
            length_component=0.0,
            active=total > 0,
            mutual=False,
            score=behavior_score,
        )

    observations: List[DimensionObservation] = []
    raw_observations = data.get("observations")
    if raw_observations is None and isinstance(data.get("extraction"), Mapping):
        raw_observations = data["extraction"].get("observations")
    if isinstance(raw_observations, (list, tuple)):
        for item in raw_observations:
            if not isinstance(item, Mapping):
                continue
            try:
                observations.append(
                    DimensionObservation(
                        user_id=str(item.get("subject_user_id", item.get("user_id", ""))),
                        dimension_key=str(item.get("dimension_key", "")),
                        value=float(item.get("value", 0.0)),
                        confidence=float(item.get("confidence", 0.0)),
                        day=coerce_optional_date(item.get("day")) or feature_date,
                        source=str(item.get("source") or "chat"),
                        conversation_id=item.get("conversation_id", conversation_id),
                        evidence_message_ids=tuple(
                            str(x) for x in (item.get("evidence_message_ids") or [])
                        ),
                        kind=str(item.get("kind") or ""),
                    )
                )
            except Exception:
                continue

    raw_state = data.get("conversation_state")
    if raw_state is None and isinstance(data.get("extraction"), Mapping):
        raw_state = data["extraction"].get("conversation_state")
    state: Optional[ConversationState] = None
    if isinstance(raw_state, Mapping):
        try:
            state = ConversationState(
                engagement=float(raw_state.get("engagement", 0.0)),
                emotional_tone=float(raw_state.get("emotional_tone", 0.0)),
                conflict_risk=float(raw_state.get("conflict_risk", 0.0)),
                evidence_message_ids=tuple(
                    str(x) for x in (raw_state.get("evidence_message_ids") or [])
                ),
            )
        except Exception:
            state = None

    status = str(data.get("status") or "")
    extraction_ok = data.get("extraction_ok")
    if extraction_ok is None:
        extraction_ok = status == "extracted"
    extraction_present = data.get("extraction_present")
    if extraction_present is None:
        extraction_present = status in ("extracted", "failed") or data.get("extraction") is not None
    if not status:
        status = "extracted" if extraction_ok else ("failed" if extraction_present else "partial")

    quality = data.get("quality_score")
    quality_score = float(quality) if quality is not None else None
    epoch_raw = data.get("consent_epoch_started_at")
    consent_epoch = (
        coerce_datetime(epoch_raw)
        if epoch_raw
        else datetime.combine(feature_date, dtime.min)
    )
    topics = tuple(str(t) for t in (data.get("topics") or []))
    errors = tuple(str(e) for e in (data.get("extraction_errors") or []))

    return DailyFeature(
        conversation_id=conversation_id,
        feature_date=feature_date,
        behavior=behavior,
        behavior_score=float(data.get("behavior_score", behavior.score) or 0.0),
        extraction_present=bool(extraction_present),
        extraction_ok=bool(extraction_ok),
        extraction_errors=errors,
        observations=tuple(observations),
        conversation_state=state,
        quality_score=quality_score,
        topics=topics,
        consent_epoch_started_at=consent_epoch,
        status=status,
    )


def _dynamics_to_dict(dyn: Dynamics) -> Dict[str, Any]:
    return {
        "conversation_id": dyn.conversation_id,
        "computed_for_date": iso_date(dyn.computed_for_date),
        "window_start": iso_date(dyn.window_start),
        "window_end": iso_date(dyn.window_end),
        "a7": float(dyn.a7),
        "l7": float(dyn.l7),
        "presence": float(dyn.presence),
        "opacity": float(dyn.opacity),
        "order_key": float(dyn.order_key),
        "mutual_score": float(dyn.mutual_score),
        "last_message_day": iso_date(dyn.last_message_day),
        "silent_days": int(dyn.silent_days),
        "recency_score": float(dyn.recency_score),
        "grace_active": bool(dyn.grace_active),
        "created_day": iso_date(dyn.created_day),
        "inputs": dict(dyn.inputs or {}),
        "is_frozen": bool(dyn.is_frozen),
        "frozen_at": iso_datetime(dyn.frozen_at),
        "dynamics_version": str(dyn.dynamics_version),
    }


def _dynamics_from_dict(data: Any) -> Dynamics:
    if isinstance(data, str):
        data = json.loads(data)
    if not isinstance(data, Mapping):
        raise ValueError("dynamics must be a mapping")
    conversation_id = str(data.get("conversation_id") or "")
    if not conversation_id:
        raise ValueError("dynamics.conversation_id required")
    computed_raw = data.get("computed_for_date", data.get("computed_at", data.get("window_end")))
    if computed_raw is None:
        raise ValueError("dynamics.computed_for_date required")
    computed_for_date = coerce_date(computed_raw)
    window_end = coerce_date(data.get("window_end", computed_for_date))
    window_start = coerce_date(data.get("window_start", window_end))
    created_raw = data.get("created_day", data.get("created_at", window_start))
    created_day = coerce_date(created_raw)
    return Dynamics(
        conversation_id=conversation_id,
        computed_for_date=computed_for_date,
        window_start=window_start,
        window_end=window_end,
        a7=float(data.get("a7", 0.0) or 0.0),
        l7=float(data.get("l7", 0.0) or 0.0),
        presence=float(data.get("presence", 0.0) or 0.0),
        opacity=float(data.get("opacity", 0.0) or 0.0),
        order_key=float(
            data.get("order_key", data.get("presence", 0.0)) or 0.0
        ),
        mutual_score=float(data.get("mutual_score", 0.0) or 0.0),
        last_message_day=coerce_optional_date(data.get("last_message_day")),
        silent_days=int(data.get("silent_days", 0) or 0),
        recency_score=float(data.get("recency_score", 0.0) or 0.0),
        grace_active=bool(data.get("grace_active", False)),
        created_day=created_day,
        inputs=dict(data.get("inputs") or {}) if isinstance(data.get("inputs"), Mapping) else {},
        is_frozen=bool(data.get("is_frozen", False)),
        frozen_at=coerce_optional_datetime(data.get("frozen_at")),
        dynamics_version=str(data.get("dynamics_version") or DYNAMICS_VERSION),
    )


# ---------------------------------------------------------------------------
# Conversation parsing / auto extraction
# ---------------------------------------------------------------------------
def _consent_records(raw_consents: Any, user_ids: Sequence[str]) -> Dict[str, ConsentRecord]:
    raw_map = raw_consents if isinstance(raw_consents, Mapping) else {}
    out: Dict[str, ConsentRecord] = {}
    for uid in user_ids:
        item = raw_map.get(uid)
        if not isinstance(item, Mapping):
            out[uid] = ConsentRecord(uid, "none")
            continue
        status = str(item.get("status") or "none")
        if status not in _CONSENT_STATUSES:
            status = "none"
        try:
            granted_at = coerce_optional_datetime(item.get("granted_at"))
            revoked_at = coerce_optional_datetime(item.get("revoked_at"))
        except Exception:
            granted_at = None
            revoked_at = None
        if status != "granted":
            # only granted records carry granted_at; revoked may keep it for audit
            pass
        out[uid] = ConsentRecord(
            user_id=uid,
            status=status,
            granted_at=granted_at,
            revoked_at=revoked_at,
        )
    return out


def _message_from_dict(conv_id: str, raw: Any) -> Optional[Message]:
    if not isinstance(raw, Mapping):
        return None
    message_id = str(raw.get("id") or "").strip()
    if not message_id:
        return None
    sender = str(raw.get("sender_id") or raw.get("sender") or "")
    if not sender:
        return None
    try:
        created_at = coerce_datetime(raw.get("created_at"))
    except Exception:
        return None
    body = raw.get("body", raw.get("text", ""))
    body_text = body if isinstance(body, str) else ""
    raw_q = raw.get("is_question")
    if isinstance(raw_q, bool):
        is_question = raw_q
    else:
        stripped = body_text.strip()
        is_question = bool(stripped) and stripped[-1] in ("?", "？")
    return Message(
        id=message_id,
        conversation_id=conv_id,
        sender_id=sender,
        created_at=created_at,
        char_len=len(body_text.strip()),
        is_question=is_question,
    )


def _parse_extractions(raw: Any) -> Dict[date, Any]:
    out: Dict[date, Any] = {}
    if not isinstance(raw, Mapping):
        return out
    for raw_day, value in raw.items():
        try:
            out[coerce_date(raw_day)] = value
        except Exception:
            continue
    return out


def _prepare_conversation(
    raw: Any, day: date
) -> Tuple[ConversationSnapshot, Dict[str, Mapping[str, Any]], Dict[date, Any]]:
    """Convert one conversation dict to a ConversationSnapshot.

    Returns ``(snapshot, raw_message_by_id, provided_extractions)``.
    Raises ValueError for malformed required fields.
    """
    if not isinstance(raw, Mapping):
        raise ValueError("conversation must be a mapping")
    conv_id = str(raw.get("id") or "").strip()
    if not conv_id:
        raise ValueError("conversation.id required")
    raw_users = raw.get("user_ids")
    if not isinstance(raw_users, (list, tuple)) or len(raw_users) != 2:
        raise ValueError("conversation.user_ids must have exactly two users")
    user_ids = (str(raw_users[0]), str(raw_users[1]))
    if not all(user_ids):
        raise ValueError("conversation.user_ids must be non-empty")
    created_raw = raw.get("created_at")
    if created_raw:
        created_at = coerce_datetime(created_raw)
    else:
        created_at = datetime.combine(day, dtime.min)
    consents = _consent_records(raw.get("consents"), user_ids)
    messages: List[Message] = []
    raw_by_id: Dict[str, Mapping[str, Any]] = {}
    raw_messages = raw.get("messages") or []
    if isinstance(raw_messages, (list, tuple)):
        for item in raw_messages:
            message = _message_from_dict(conv_id, item)
            if message is None:
                continue
            messages.append(message)
            raw_by_id[message.id] = item
    extractions = _parse_extractions(raw.get("extractions"))
    snapshot = ConversationSnapshot(
        id=conv_id,
        user_ids=user_ids,
        created_at=created_at,
        consents=consents,
        messages=tuple(messages),
        extractions=extractions,
        is_friend=bool(raw.get("is_friend", False)),
    )
    return snapshot, raw_by_id, extractions


def _auto_fill_extractions(
    snapshot: ConversationSnapshot,
    raw_by_id: Mapping[str, Mapping[str, Any]],
    existing_keys: Set[Tuple[str, date]],
    window: Sequence[date],
    now: datetime,
) -> None:
    """Fill missing extractions for *new* eligible days only (in place).

    * If the backend supplied an extraction for a date (including explicit
      ``None``), it is always respected.
    * Dates that already have a daily feature are never auto-extracted here;
      the backend can pre-extract partial/failed retries and pass them in.
    * No extraction is generated for conversations without effective consent.
    """
    participants = tuple(snapshot.user_ids)
    consent = effective_consent(participants, snapshot.consents, now)
    if not consent.effective or consent.since is None:
        return
    since = consent.since
    provided = snapshot.extractions
    for feature_date in window:
        if (snapshot.id, feature_date) in existing_keys:
            continue
        if feature_date in provided:
            continue
        day_messages = [
            m
            for m in snapshot.messages
            if since <= m.created_at
            and m.sender_id in participants
            and m.created_at.date() == feature_date
        ]
        if not day_messages:
            continue
        raw_messages = [
            raw_by_id[m.id] for m in day_messages if m.id in raw_by_id
        ]
        if not raw_messages:
            continue
        provided[feature_date] = extract_for_day(
            snapshot.id, feature_date, raw_messages, list(participants)
        )


# ---------------------------------------------------------------------------
# run_day
# ---------------------------------------------------------------------------
def run_day(
    day: date,
    *,
    profiles: Mapping[str, dict],
    conversations: Sequence[dict],
    features: Sequence[dict],
    dynamics: Sequence[dict],
    now: Optional[datetime] = None,
) -> dict:
    """Run one settlement day using the algo reference engine.

    See module docstring for the JSON shape. All inputs accept the serialized
    shapes returned by this engine (JSON round-tripped); all returned values are
    JSON-serializable and free of internal scores. ``now`` is a naive datetime;
    when omitted the algo engine uses ``day 04:00``.
    """
    day_value = coerce_date(day)
    now_dt = coerce_datetime(now) if now is not None else datetime.combine(day_value, dtime(4, 0))
    window = window_days(day_value)

    # ---- restore profiles ----
    profile_map: Dict[str, ProfileState] = {}
    raw_profiles = profiles if isinstance(profiles, Mapping) else {}
    for raw_uid, raw_profile in raw_profiles.items():
        uid = str(raw_uid)
        if not uid:
            continue
        try:
            profile_map[uid] = deserialize_profile(uid, raw_profile)
        except Exception:
            profile_map[uid] = ProfileState(uid)
    already_applied = {
        uid for uid, profile in profile_map.items() if day_value in settled_days_of(profile)
    }
    snapshots = {
        uid: copy_profile_with_meta(profile_map[uid]) for uid in already_applied
    }

    # ---- restore features ----
    features_map: Dict[Tuple[str, date], DailyFeature] = {}
    if isinstance(features, (list, tuple)):
        for raw_feature in features:
            try:
                feature = _feature_from_dict(raw_feature)
            except Exception:
                continue
            features_map[(feature.conversation_id, feature.feature_date)] = feature
    existing_keys = set(features_map)

    # ---- restore dynamics ----
    dynamics_map: Dict[str, Dynamics] = {}
    if isinstance(dynamics, (list, tuple)):
        for raw_dyn in dynamics:
            try:
                dyn = _dynamics_from_dict(raw_dyn)
            except Exception:
                continue
            dynamics_map[dyn.conversation_id] = dyn

    # ---- prepare conversations / fill new-day extractions ----
    prepared: List[ConversationSnapshot] = []
    failed_settlements: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    raw_conversations = list(conversations or [])
    conversation_ids_in_order: List[str] = []
    for raw_conv in raw_conversations:
        raw_id = ""
        try:
            if isinstance(raw_conv, Mapping):
                raw_id = str(raw_conv.get("id") or "")
            if not raw_id:
                raise ValueError("conversation.id required")
            if raw_id in seen_ids:
                raise ValueError("duplicate conversation id")
            snapshot, raw_by_id, _provided = _prepare_conversation(raw_conv, day_value)
            _auto_fill_extractions(
                snapshot, raw_by_id, existing_keys, window, now_dt
            )
            seen_ids.add(raw_id)
            prepared.append(snapshot)
            conversation_ids_in_order.append(raw_id)
        except Exception:
            conv_id = raw_id or "unknown"
            failed_settlements.append(
                {
                    "conversation_id": conv_id,
                    "consent_effective": False,
                    "outcome": "failed",
                    "message_count": 0,
                    "observations_written": 0,
                    "dynamics_updated": False,
                    "dynamics_frozen": False,
                    "note": "invalid conversation input",
                }
            )
            conversation_ids_in_order.append(conv_id)

    # ---- settle using algo reference ----
    engine = SettlementEngine(profiles=profile_map)
    engine.features = features_map
    engine.dynamics = dynamics_map
    result = engine.settle_day(day_value, prepared, now=now_dt)

    # ---- replay protection: profiles already applied for this day are restored ----
    for uid, snap in snapshots.items():
        if uid in engine.profiles:
            engine.profiles[uid] = snap

    # Mark the settlement day on profiles that were updated this run (so a
    # same-day replay will not apply the same window observations twice).
    updated_users: Set[str] = set()
    for settlement in result.conversations:
        for token in tuple(settlement.long_updated) + tuple(settlement.short_updated):
            uid = str(token).split(":", 1)[0]
            if uid:
                updated_users.add(uid)
    for uid in sorted(updated_users):
        profile = engine.profiles.get(uid)
        if profile is not None and uid not in snapshots:
            mark_settled_day(profile, day_value)

    # ---- canonical settlements (kept in the input conversation order) ----
    settlement_by_id = {s.conversation_id: s for s in result.conversations}
    failed_by_id = {s["conversation_id"]: s for s in failed_settlements}
    settlements_out: List[Dict[str, Any]] = []
    for conv_id in conversation_ids_in_order:
        if conv_id in settlement_by_id:
            settlements_out.append(to_api_result(settlement_by_id[conv_id]))
        elif conv_id in failed_by_id:
            settlements_out.append(failed_by_id[conv_id])
    # Defensive: include any settlement not seen in the order list (should not happen)
    seen_out = {item["conversation_id"] for item in settlements_out}
    for settlement in result.conversations:
        if settlement.conversation_id not in seen_out:
            settlements_out.append(to_api_result(settlement))

    # Public-safe counts only. The algo engine's internal status keys
    # (``settled`` / ``skipped_no_consent`` / ``skipped_revoked``) must never
    # reach API job stats: the backend publishes ``counts`` in the job DTO, and
    # QA forbids internal status names in public responses. Canonical outcome
    # counts are kept exactly consistent with ``settlements`` above, alongside
    # neutral diagnostic counters that contain no internal status names.
    outcome_values = [item.get("outcome") for item in settlements_out]
    counts: Dict[str, Any] = {
        "processed": outcome_values.count("processed"),
        "skipped": outcome_values.count("skipped_no_messages")
        + outcome_values.count("skipped_not_effective"),
        "frozen": outcome_values.count("frozen"),
        "failed": outcome_values.count("failed"),
        "conversations_total": len(settlements_out),
    }
    for key in (
        "features_created",
        "extraction_retried",
        "extraction_failed_days",
        "long_updates",
        "short_updates",
        "observations_in_window",
        "partial_features",
    ):
        if key in result.counts:
            counts[key] = result.counts[key]

    return {
        "profiles": {
            uid: serialize_profile(engine.profiles[uid])
            for uid in sorted(engine.profiles)
        },
        "features": [
            _feature_to_dict(engine.features[key]) for key in sorted(engine.features)
        ],
        "dynamics": [
            _dynamics_to_dict(engine.dynamics[cid]) for cid in sorted(engine.dynamics)
        ],
        "settlements": settlements_out,
        "counts": counts,
    }


# ---------------------------------------------------------------------------
# card_dynamics
# ---------------------------------------------------------------------------
def card_dynamics(
    dynamics_row: Optional[dict],
    *,
    is_friend: bool,
    today: date,
    latest_message_at: Optional[datetime] = None,
    active_consent: bool = True,
) -> dict:
    """Return the conversation-card dynamics DTO.

    State semantics (Lead latest / CONTRACT §4.2/§9):
      * no dynamics row → default: presence 0.50, opacity 1.0,
        state="default", computed_for_date=None;
      * row present, not frozen → active: stored presence/opacity (or live
        recency boost when ``latest_message_at`` is newer than the settled
        last-message day);
      * frozen (revoked) → frozen: stored values, state="frozen";
      * friend → friend: presence 1.0, opacity 1.0, state="friend" (pinned is
        the caller's responsibility); works even without a dynamics row.

    ``active_consent=False`` is an optional extra for callers that want the
    frozen view without relying on the row's ``is_frozen`` flag; the default
    matches the contract (the backend freezes the row on revoke).
    """
    dyn: Optional[Dynamics] = None
    if dynamics_row:
        try:
            dyn = _dynamics_from_dict(dynamics_row)
        except Exception:
            dyn = None
    today_date = coerce_date(today)
    latest_dt = coerce_optional_datetime(latest_message_at)
    view = presence_view(
        dyn,
        today=today_date,
        latest_message_at=latest_dt,
        friend=bool(is_friend),
        active_consent=bool(active_consent),
    )
    return {
        "presence": float(view.presence),
        "opacity": float(view.opacity),
        "state": view.state,
        "computed_for_date": iso_date(dyn.computed_for_date) if dyn is not None else None,
    }


__all__ = ["card_dynamics", "run_day"]
