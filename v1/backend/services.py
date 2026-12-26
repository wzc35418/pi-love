"""Domain services for the pi-love v1 backend.

All algorithm work (profiles, ranking, explanations, settlement, extraction,
topics, card dynamics) is delegated to ``v1.engine`` via ``engine_bridge``.
This module owns SQLite persistence, consent / friendship / visibility rules,
recommendation gate construction and admin views.
"""
from __future__ import annotations

import logging
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Optional

from . import ai, db
from . import engine_bridge as engine
from .security import avatar_url

logger = logging.getLogger("pi_love.v1.backend")

OUTCOMES = ("processed", "skipped_no_messages", "skipped_not_effective", "frozen", "failed")
REASON_LABELS = {"common": "可能的共同点", "complement": "可能的互补点"}
EXPECTATION_MODES = ("open", "friend_only", "romance_only")

# Internal -> canonical mapping (defensive; engine already returns canonical).
_INTERNAL_OUTCOME_MAP = {
    "skipped_no_consent": "skipped_not_effective",
    "skipped_revoked": "frozen",
    "settled": "processed",
}


def _iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None).isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


# ---------------------------------------------------------------------------
# Users / onboarding / profile
# ---------------------------------------------------------------------------

def get_user(conn: sqlite3.Connection, user_id: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def matching_enabled(conn: sqlite3.Connection, user_id: str) -> bool:
    """Account-level matching switch (default ON, user can turn it off)."""
    row = conn.execute("SELECT match_enabled FROM users WHERE id = ?", (user_id,)).fetchone()
    return bool(row["match_enabled"]) if row is not None else False


def set_matching_enabled(conn: sqlite3.Connection, user_id: str, enabled: bool) -> bool:
    conn.execute(
        "UPDATE users SET match_enabled = ? WHERE id = ?",
        (1 if enabled else 0, user_id),
    )
    return bool(enabled)


def user_public(user: sqlite3.Row) -> dict:
    return {
        "id": user["id"],
        "display_name": user["display_name"],
        "avatar_url": avatar_url(user["id"]),
        "is_admin": bool(user["is_admin"]),
    }


def user_profile_data(conn: sqlite3.Connection, user_id: str) -> Optional[dict]:
    row = conn.execute("SELECT data_json FROM user_profiles WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        return None
    data = db.json_load(row["data_json"])
    return data if isinstance(data, dict) else None


def profiles_map(conn: sqlite3.Connection) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in conn.execute("SELECT user_id, data_json FROM user_profiles"):
        data = db.json_load(row["data_json"])
        if isinstance(data, dict):
            out[row["user_id"]] = data
    return out


def onboarding_info(conn: sqlite3.Connection, user_id: str) -> dict:
    completed = conn.execute("SELECT 1 FROM user_profiles WHERE user_id = ?", (user_id,)).fetchone() is not None
    answered = conn.execute(
        "SELECT COUNT(*) AS n FROM question_answers WHERE user_id = ? AND is_skipped = 0", (user_id,)
    ).fetchone()["n"]
    try:
        total = len(engine.question_seed())
    except Exception:  # pragma: no cover - engine missing
        total = 11
    return {"completed": bool(completed), "answered_count": int(answered), "total": int(total)}


def public_profile_summary(conn: sqlite3.Connection, user_id: str) -> dict:
    data = user_profile_data(conn, user_id)
    if data is None:
        return {"public_tags": [], "public_line": ""}
    return engine.profile_public_summary(data)


def get_expectation(conn: sqlite3.Connection, user_id: str) -> str:
    row = conn.execute("SELECT mode FROM user_expectations WHERE user_id = ?", (user_id,)).fetchone()
    return row["mode"] if row is not None else "open"


def get_matching_preference(conn: sqlite3.Connection, user_id: str) -> dict:
    row = conn.execute(
        "SELECT stated_similarity, updated_at FROM user_matching_preferences WHERE user_id = ?", (user_id,)
    ).fetchone()
    if row is None:
        return {"stated_similarity": 0.5, "updated_at": None}
    return {"stated_similarity": float(row["stated_similarity"]), "updated_at": row["updated_at"]}


# ---------------------------------------------------------------------------
# Conversations / consent / friendship
# ---------------------------------------------------------------------------

def get_conversation(conn: sqlite3.Connection, conversation_id: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()


def conversation_users(conv: sqlite3.Row) -> list[str]:
    return [conv["user_low_id"], conv["user_high_id"]]


def is_participant(conn: sqlite3.Connection, conversation_id: str, user_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM conversation_participants WHERE conversation_id = ? AND user_id = ?",
        (conversation_id, user_id),
    ).fetchone()
    return row is not None


def participant_state(conn: sqlite3.Connection, conversation_id: str, user_id: str) -> Optional[str]:
    row = participant_row(conn, conversation_id, user_id)
    return row["state"] if row is not None else None


def participant_row(conn: sqlite3.Connection, conversation_id: str, user_id: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM conversation_participants WHERE conversation_id = ? AND user_id = ?",
        (conversation_id, user_id),
    ).fetchone()


def peer_of(conv: sqlite3.Row, viewer_id: str) -> str:
    users = conversation_users(conv)
    return users[1] if users[0] == viewer_id else users[0]


def find_conversation_between(conn: sqlite3.Connection, user_a: str, user_b: str) -> Optional[sqlite3.Row]:
    low, high = sorted([user_a, user_b])
    return conn.execute(
        "SELECT * FROM conversations WHERE user_low_id = ? AND user_high_id = ?", (low, high)
    ).fetchone()


def consent_status(conn: sqlite3.Connection, conversation_id: str, users: list[str]) -> dict:
    """Matching status derived from each participant's global switch.

    Matching is opt-out per account: by default every user is enabled. A
    conversation participates for whichever participant has the switch ON
    (``effective`` = at least one enabled); conversation dynamics are only
    updated when both participants are enabled.
    """
    conv = get_conversation(conn, conversation_id)
    created_at = conv["created_at"] if conv is not None else None
    enabled = {uid: matching_enabled(conn, uid) for uid in users}
    statuses: dict[str, str] = {}
    details: dict[str, dict] = {}
    for uid in users:
        on = bool(enabled[uid])
        statuses[uid] = "granted" if on else "revoked"
        details[uid] = {
            "status": statuses[uid],
            "granted_at": created_at if on else None,
            "revoked_at": None,
        }
    any_enabled = any(enabled.values())
    both_enabled = len(users) == 2 and all(enabled.values())
    return {
        "statuses": statuses,
        "details": details,
        "effective": bool(any_enabled),
        "both_enabled": bool(both_enabled),
        "effective_since": created_at if any_enabled else None,
    }


def friend_link_row(conn: sqlite3.Connection, conversation_id: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM friend_links WHERE conversation_id = ?", (conversation_id,)
    ).fetchone()


def friend_state_for(conn: sqlite3.Connection, conversation_id: str, viewer_id: str) -> tuple[str, Optional[str]]:
    link = friend_link_row(conn, conversation_id)
    if link is None or link["status"] == "declined":
        return "none", None
    if link["status"] == "accepted":
        return "friends", None
    # pending
    if link["requester_id"] == viewer_id:
        return "pending_out", link["id"]
    return "pending_in", link["id"]


def dynamics_row(conn: sqlite3.Connection, conversation_id: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM conversation_dynamics WHERE conversation_id = ?", (conversation_id,)
    ).fetchone()


def latest_message(conn: sqlite3.Connection, conversation_id: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT id, seq, body, created_at, sender_id FROM messages WHERE conversation_id = ? "
        "ORDER BY seq DESC LIMIT 1",
        (conversation_id,),
    ).fetchone()


def card_dynamics_dto(conn: sqlite3.Connection, conv: sqlite3.Row, is_friend: bool) -> dict:
    cid = conv["id"]
    row = dynamics_row(conn, cid)
    data = db.json_load(row["data_json"]) if row is not None else None
    today = db.logical_date(conn)
    latest = latest_message(conn, cid)
    latest_at = latest["created_at"] if latest is not None else None
    dto = engine.card_dynamics(data, is_friend=is_friend, today=today, latest_message_at=latest_at)
    if not isinstance(dto, dict):
        dto = {}
    state = dto.get("state", "default")
    if state not in ("default", "active", "frozen", "friend"):
        state = "active" if data is not None else "default"
    return {
        "presence": float(dto.get("presence", 0.5)),
        "opacity": float(dto.get("opacity", 1.0)),
        "state": state,
        "computed_for_date": _iso(dto.get("computed_for_date")),
    }


def build_card(conn: sqlite3.Connection, conv: sqlite3.Row, viewer_id: str) -> dict:
    cid = conv["id"]
    users = conversation_users(conv)
    peer_id = peer_of(conv, viewer_id)
    peer_user = get_user(conn, peer_id)
    me_row = participant_row(conn, cid, viewer_id)
    peer_row = participant_row(conn, cid, peer_id)
    state = (me_row["state"] if me_row is not None else None) or "active"
    peer_state = (peer_row["state"] if peer_row is not None else None) or "active"
    my_end_mode = me_row["end_mode"] if (me_row is not None and state == "ended") else None
    peer_end_mode = peer_row["end_mode"] if (peer_row is not None and peer_state == "ended") else None
    can_send = state != "ended" and not (
        peer_state == "ended" and peer_end_mode == "closed"
    )
    unread = 0
    if state == "ended" and my_end_mode == "notify" and me_row is not None:
        last_read = int(me_row["last_read_seq"] or 0)
        unread = int(
            conn.execute(
                "SELECT COUNT(*) AS n FROM messages WHERE conversation_id = ? AND seq > ? AND sender_id != ?",
                (cid, last_read, viewer_id),
            ).fetchone()["n"]
        )
    fstate, frid = friend_state_for(conn, cid, viewer_id)
    is_friend = fstate == "friends"
    cs = consent_status(conn, cid, users)
    dyn_row = dynamics_row(conn, cid)
    frozen = bool(dyn_row["is_frozen"]) if dyn_row is not None else False
    consent = {
        "conversation_id": cid,
        "my_status": cs["statuses"].get(viewer_id, "none"),
        "peer_status": cs["statuses"].get(peer_id, "none"),
        "effective": cs["effective"],
        "effective_since": cs["effective_since"],
        "frozen": frozen,
    }
    dynamics = card_dynamics_dto(conn, conv, is_friend)
    lm = latest_message(conn, cid)
    last_message = (
        {
            "id": lm["id"],
            "seq": lm["seq"],
            "body": lm["body"],
            "created_at": lm["created_at"],
            "sender_id": lm["sender_id"],
        }
        if lm is not None
        else None
    )
    return {
        "conversation_id": cid,
        "peer": {
            "id": peer_id,
            "display_name": peer_user["display_name"] if peer_user is not None else peer_id,
            "avatar_url": avatar_url(peer_id),
        },
        "state": state,
        "end_mode": my_end_mode,
        "peer_end_mode": peer_end_mode,
        "can_send": bool(can_send),
        "unread": unread,
        "pinned": bool(is_friend),
        "is_friend": bool(is_friend),
        "friend_state": fstate,
        "friend_request_id": frid,
        "consent": consent,
        "dynamics": dynamics,
        "last_message": last_message,
    }


def unread_total(conn: sqlite3.Connection, user_id: str) -> int:
    """Total unread messages across the user's ended conversations in notify mode."""
    rows = conn.execute(
        "SELECT conversation_id, last_read_seq FROM conversation_participants "
        "WHERE user_id = ? AND state = 'ended' AND end_mode = 'notify'",
        (user_id,),
    ).fetchall()
    total = 0
    for row in rows:
        last_read = int(row["last_read_seq"] or 0)
        total += int(
            conn.execute(
                "SELECT COUNT(*) AS n FROM messages WHERE conversation_id = ? AND seq > ? AND sender_id != ?",
                (row["conversation_id"], last_read, user_id),
            ).fetchone()["n"]
        )
    return total


def _message_ts(card: dict) -> float:
    lm = card.get("last_message")
    if not lm:
        return float("-inf")
    try:
        return datetime.fromisoformat(lm["created_at"]).timestamp()
    except (ValueError, TypeError):
        return float("-inf")


def list_cards(conn: sqlite3.Connection, viewer_id: str, scope: str = "active") -> list[dict]:
    if scope == "active":
        states = ("active",)
    elif scope == "history":
        states = ("hidden", "ended")
    else:
        states = ("active", "hidden", "ended")
    placeholders = ",".join("?" for _ in states)
    rows = conn.execute(
        "SELECT c.* FROM conversations c JOIN conversation_participants p "
        "ON p.conversation_id = c.id AND p.user_id = ? "
        f"WHERE p.state IN ({placeholders})",
        (viewer_id, *states),
    ).fetchall()
    cards = [build_card(conn, conv, viewer_id) for conv in rows]
    if scope == "history":
        cards.sort(key=lambda c: (-_message_ts(c), c["conversation_id"]))
    else:
        cards.sort(
            key=lambda c: (
                0 if c["pinned"] else 1,
                -float(c["dynamics"]["presence"]),
                -_message_ts(c),
                c["conversation_id"],
            )
        )
    return cards


# ---------------------------------------------------------------------------
# Recommendation gate / recommendations
# ---------------------------------------------------------------------------

def build_gate(conn: sqlite3.Connection, viewer_id: str) -> dict:
    friends: list[list[str]] = []
    existing: list[list[str]] = []
    hidden: list[list[str]] = []
    convs = conn.execute("SELECT * FROM conversations").fetchall()
    for conv in convs:
        users = conversation_users(conv)
        if viewer_id not in users:
            continue
        other = users[1] if users[0] == viewer_id else users[0]
        existing.append([viewer_id, other])
        link = friend_link_row(conn, conv["id"])
        if link is not None and link["status"] == "accepted":
            friends.append([viewer_id, other])
        state = participant_state(conn, conv["id"], viewer_id)
        if state in ("hidden", "ended"):
            hidden.append([viewer_id, other])

    blocks: list[list[str]] = []
    for row in conn.execute(
        "SELECT actor_user_id, target_user_id FROM safety_events WHERE event_type = 'block'"
    ).fetchall():
        actor, target = row["actor_user_id"], row["target_user_id"]
        if not target:
            continue
        if actor == viewer_id:
            blocks.append([viewer_id, target])
        elif target == viewer_id:
            blocks.append([viewer_id, actor])

    # Only the viewer's own reports exclude candidates for the viewer (CONTRACT §3).
    reports: list[list[str]] = []
    for row in conn.execute(
        "SELECT target_user_id FROM safety_events WHERE event_type = 'report' AND actor_user_id = ?",
        (viewer_id,),
    ).fetchall():
        if row["target_user_id"] and row["target_user_id"] != viewer_id:
            reports.append([viewer_id, row["target_user_id"]])

    expectations: dict[str, str] = {}
    for row in conn.execute(
        "SELECT u.id AS id, COALESCE(e.mode, 'open') AS mode FROM users u "
        "LEFT JOIN user_expectations e ON e.user_id = u.id"
    ).fetchall():
        expectations[row["id"]] = row["mode"]

    return {
        "friends": friends,
        "blocks": blocks,
        "reports": reports,
        "existing_chats": existing,
        "hidden": hidden,
        "expectations": expectations,
    }


def _normalize_reasons(raw: Any) -> list[dict]:
    out: list[dict] = []
    if not isinstance(raw, (list, tuple)):
        return out
    for r in raw:
        if not isinstance(r, dict):
            continue
        rtype = r.get("type")
        text = r.get("text")
        if rtype not in REASON_LABELS or not isinstance(text, str) or not text.strip():
            continue
        out.append({"type": rtype, "label": REASON_LABELS[rtype], "text": text.strip()})
    return out


def list_recommendations(conn: sqlite3.Connection, viewer_id: str) -> dict:
    profiles = profiles_map(conn)
    gate = build_gate(conn, viewer_id)
    pref = get_matching_preference(conn, viewer_id)["stated_similarity"]
    today = db.logical_date(conn)
    result = engine.rank_candidates(
        viewer_id,
        profiles=profiles,
        gate=gate,
        stated_similarity=pref,
        today=today,
        opened_candidates=(),
        limit=None,
    )
    ranked = result.get("ranked") if isinstance(result, dict) else None
    items: list[dict] = []
    for entry in ranked or []:
        if not isinstance(entry, dict):
            continue
        cid = entry.get("candidate_id")
        if not isinstance(cid, str) or cid == viewer_id or cid not in profiles:
            continue
        user = get_user(conn, cid)
        if user is None:
            continue
        items.append(
            {
                "candidate_id": cid,
                "display_name": user["display_name"],
                "avatar_url": avatar_url(cid),
                "profile_summary": public_profile_summary(conn, cid),
            }
        )
    if ai.is_ai_enabled(conn, viewer_id):
        ai.ensure_whale(conn)
        items.insert(
            0,
            {
                "candidate_id": ai.WHALE_USER_ID,
                "display_name": ai.WHALE_DISPLAY_NAME,
                "avatar_url": avatar_url(ai.WHALE_USER_ID),
                "profile_summary": {
                    "public_tags": list(ai.WHALE_SUMMARY["public_tags"]),
                    "public_line": ai.WHALE_SUMMARY["public_line"],
                },
            },
        )
    return {"date": today.isoformat(), "items": items}


def recommendation_detail(conn: sqlite3.Connection, viewer_id: str, candidate_id: str) -> Optional[dict]:
    if candidate_id == ai.WHALE_USER_ID:
        if not ai.is_ai_enabled(conn, viewer_id):
            return None
        ai.ensure_whale(conn)
        return {
            "candidate_id": ai.WHALE_USER_ID,
            "display_name": ai.WHALE_DISPLAY_NAME,
            "avatar_url": avatar_url(ai.WHALE_USER_ID),
            "profile_summary": {
                "public_tags": list(ai.WHALE_SUMMARY["public_tags"]),
                "public_line": ai.WHALE_SUMMARY["public_line"],
            },
            "reasons": [dict(r) for r in ai.WHALE_REASONS],
        }
    profiles = profiles_map(conn)
    if candidate_id == viewer_id or candidate_id not in profiles:
        return None
    user = get_user(conn, candidate_id)
    if user is None:
        return None
    gate = build_gate(conn, viewer_id)
    pref = get_matching_preference(conn, viewer_id)["stated_similarity"]
    today = db.logical_date(conn)
    detail = engine.recommend_detail(
        viewer_id,
        candidate_id,
        profiles=profiles,
        gate=gate,
        stated_similarity=pref,
        today=today,
    )
    if not isinstance(detail, dict):
        return None
    return {
        "candidate_id": candidate_id,
        "display_name": user["display_name"],
        "avatar_url": avatar_url(candidate_id),
        "profile_summary": public_profile_summary(conn, candidate_id),
        "reasons": _normalize_reasons(detail.get("reasons")),
    }


# ---------------------------------------------------------------------------
# Topics
# ---------------------------------------------------------------------------

_FALLBACK_TOPICS = [
    "最近有什么让你放松的小事？",
    "你们平时喜欢怎么度过周末？",
    "最近有没有想尝试的新东西？",
]


def topics_for(conn: sqlite3.Connection, conv: sqlite3.Row) -> list[str]:
    users = conversation_users(conv)
    profiles = profiles_map(conn)
    recent_rows = conn.execute(
        "SELECT body FROM messages WHERE conversation_id = ? ORDER BY seq DESC LIMIT 8", (conv["id"],)
    ).fetchall()
    recent = [r["body"] for r in reversed(recent_rows)]
    try:
        topics = engine.suggest_topics(
            profiles.get(users[0], {}), profiles.get(users[1], {}), recent
        )
    except Exception:  # noqa: BLE001 - topics must never break the chat page
        logger.exception("suggest_topics failed for %s", conv["id"])
        topics = []
    cleaned: list[str] = []
    for t in topics or []:
        t = str(t).strip()
        if t and t not in cleaned:
            cleaned.append(t)
    for t in _FALLBACK_TOPICS:
        if len(cleaned) >= 2:
            break
        if t not in cleaned:
            cleaned.append(t)
    return cleaned[:3]


# ---------------------------------------------------------------------------
# Settlement
# ---------------------------------------------------------------------------

def _window_days(day: date) -> list[date]:
    return [day - timedelta(days=offset) for offset in range(7, 0, -1)]


def _conv_messages_for_engine(conn: sqlite3.Connection, conversation_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT id, sender_id, created_at, body FROM messages WHERE conversation_id = ? ORDER BY seq ASC",
        (conversation_id,),
    ).fetchall()
    return [
        {"id": r["id"], "sender_id": r["sender_id"], "created_at": r["created_at"], "body": r["body"]}
        for r in rows
    ]


def _normalize_outcome(settlement: dict) -> dict:
    outcome = settlement.get("outcome")
    if outcome not in OUTCOMES:
        mapped = _INTERNAL_OUTCOME_MAP.get(str(outcome))
        if mapped == "frozen" and not settlement.get("dynamics_frozen"):
            mapped = "skipped_not_effective"
        outcome = mapped or "failed"
    return {
        "conversation_id": settlement.get("conversation_id"),
        "consent_effective": bool(settlement.get("consent_effective")),
        "outcome": outcome,
        "message_count": int(settlement.get("message_count") or 0),
        "observations_written": int(settlement.get("observations_written") or 0),
        "dynamics_updated": bool(settlement.get("dynamics_updated")),
        "dynamics_frozen": bool(settlement.get("dynamics_frozen")),
        "note": str(settlement.get("note") or ""),
    }


def _upsert_feature(conn: sqlite3.Connection, feature: dict) -> None:
    cid = feature.get("conversation_id")
    fdate = _iso(feature.get("feature_date"))
    if not cid or not fdate:
        return
    status = feature.get("status")
    extraction_ok = feature.get("extraction_ok")
    if extraction_ok is None:
        extraction_ok = status == "extracted"
    conn.execute(
        "INSERT INTO conversation_daily_features"
        " (conversation_id, feature_date, data_json, status, extraction_ok, message_count) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(conversation_id, feature_date) DO UPDATE SET "
        " data_json = excluded.data_json, status = excluded.status, "
        " extraction_ok = excluded.extraction_ok, message_count = excluded.message_count",
        (
            cid,
            fdate,
            db.json_dump(feature),
            status,
            1 if extraction_ok else 0,
            int(feature.get("message_count") or 0),
        ),
    )


def _upsert_dynamics(conn: sqlite3.Connection, dyn: dict, updated_at: str) -> None:
    cid = dyn.get("conversation_id")
    if not cid:
        return
    conn.execute(
        "INSERT INTO conversation_dynamics"
        " (conversation_id, data_json, presence, opacity, order_key, is_frozen, frozen_at, computed_for_date, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(conversation_id) DO UPDATE SET "
        " data_json = excluded.data_json, presence = excluded.presence, opacity = excluded.opacity, "
        " order_key = excluded.order_key, is_frozen = excluded.is_frozen, frozen_at = excluded.frozen_at, "
        " computed_for_date = excluded.computed_for_date, updated_at = excluded.updated_at",
        (
            cid,
            db.json_dump(dyn),
            float(dyn.get("presence", 0.0) or 0.0),
            float(dyn.get("opacity", 1.0) or 0.0),
            float(dyn.get("order_key", dyn.get("presence", 0.0)) or 0.0),
            1 if dyn.get("is_frozen") else 0,
            _iso(dyn.get("frozen_at")),
            _iso(dyn.get("computed_for_date")),
            updated_at,
        ),
    )


INTERNAL_STATUS_KEYS = ("settled", "skipped_no_consent", "skipped_revoked", "skipped_friend")


def _build_counts(outcomes: list[dict], engine_counts: Optional[dict] = None) -> dict:
    """Canonical top-level counts for jobs + optional non-status diagnostics.

    CONTRACT §5 / QA: job.counts exposes the five canonical outcome counts at
    the TOP level (processed / skipped_no_messages / skipped_not_effective /
    frozen / failed) so the admin page chips work; internal engine status
    names (settled/skipped_no_consent/skipped_revoked) are never persisted in
    job payloads — only non-status engine diagnostics are kept.
    """
    totals = {k: 0 for k in OUTCOMES}
    for item in outcomes:
        if not isinstance(item, dict):
            continue
        oc = item.get("outcome")
        if oc in totals:
            totals[oc] += 1
    counts: dict[str, Any] = {
        "conversations_total": len(outcomes),
        **totals,
        "outcome_totals": dict(totals),
    }
    diag: dict[str, Any] = {}
    for source in (
        engine_counts if isinstance(engine_counts, dict) else {},
        (engine_counts or {}).get("diagnostics", {}) if isinstance(engine_counts, dict) else {},
    ):
        if not isinstance(source, dict):
            continue
        for key, value in source.items():
            if key in OUTCOMES or key in ("conversations_total", "outcome_totals", "diagnostics"):
                continue
            if key in INTERNAL_STATUS_KEYS:
                continue
            diag[key] = value
    if diag:
        counts["diagnostics"] = diag
    return counts


def job_to_dto(row: sqlite3.Row) -> dict:
    stats = db.json_load(row["stats_json"], {}) or {}
    outcomes = stats.get("outcomes", []) or []
    return {
        "id": row["id"],
        "job_type": row["job_type"],
        "day": row["day"],
        "status": row["status"],
        "outcomes": outcomes,
        "counts": _build_counts(outcomes, stats.get("counts")),
        "trigger_source": row["trigger_source"],
        "created_at": row["created_at"],
        "finished_at": row["finished_at"],
    }


def get_jobs(conn: sqlite3.Connection, limit: int = 50) -> list[dict]:
    rows = conn.execute("SELECT * FROM jobs ORDER BY rowid DESC LIMIT ?", (int(limit),)).fetchall()
    return [job_to_dto(r) for r in rows]


def run_settlement(conn: sqlite3.Connection, day: date, trigger_source: str = "admin") -> dict:
    """Run one settlement day through ``v1.engine.run_day`` and persist results."""
    now_iso = db.logical_now(conn)
    now_dt = datetime.fromisoformat(now_iso)
    profiles = profiles_map(conn)

    feature_rows = conn.execute("SELECT data_json FROM conversation_daily_features").fetchall()
    features_existing: list[dict] = []
    for row in feature_rows:
        data = db.json_load(row["data_json"])
        if isinstance(data, dict):
            features_existing.append(data)
    feature_index = {
        (str(f.get("conversation_id")), _iso(f.get("feature_date"))): f for f in features_existing
    }

    dynamics_existing: list[dict] = []
    for row in conn.execute("SELECT data_json FROM conversation_dynamics").fetchall():
        data = db.json_load(row["data_json"])
        if isinstance(data, dict):
            dynamics_existing.append(data)

    conv_rows = conn.execute("SELECT * FROM conversations ORDER BY id").fetchall()
    conv_inputs: list[dict] = []
    both_enabled_by_conv: dict[str, bool] = {}
    for conv in conv_rows:
        cid = conv["id"]
        users = conversation_users(conv)
        enabled_users = [u for u in users if matching_enabled(conn, u)]
        any_enabled = bool(enabled_users)
        both_enabled_by_conv[cid] = len(enabled_users) == 2
        link = friend_link_row(conn, cid)
        is_friend = bool(link is not None and link["status"] == "accepted")
        msgs = _conv_messages_for_engine(conn, cid)
        conv_input = {
            "id": cid,
            "user_ids": users,
            "created_at": conv["created_at"],
            "is_friend": is_friend,
            "consents": {
                uid: {
                    # Any enabled participant makes the conversation eligible;
                    # disabled participants' profile updates are discarded below.
                    "status": "granted" if any_enabled else "none",
                    "granted_at": conv["created_at"] if any_enabled else None,
                    "revoked_at": None,
                }
                for uid in users
            },
            "messages": msgs,
            "extractions": {},
        }
        conv_inputs.append(conv_input)

        if not any_enabled:
            continue
        # Re-enabling matching backfills the whole settlement window, so the
        # message cutoff is the conversation creation time (no toggle cutoff).
        since = conv["created_at"]
        for d in _window_days(day):
            dstr = d.isoformat()
            eligible = [
                m for m in msgs if m["created_at"] >= since and str(m["created_at"])[:10] == dstr
            ]
            if not eligible:
                continue
            existing = feature_index.get((cid, dstr))
            if existing is not None:
                status = existing.get("status")
                ok = existing.get("extraction_ok")
                if ok is None:
                    ok = status == "extracted"
                if ok or status == "skipped":
                    continue
                epoch = existing.get("consent_epoch_started_at")
                if epoch and str(epoch) != str(since):
                    # M2-a: rows from an older consent epoch are never rewritten/retried.
                    continue
            try:
                raw = engine.extract_for_day(cid, d, eligible, users)
                conv_input["extractions"][dstr] = raw
            except Exception:  # noqa: BLE001
                logger.exception("extract_for_day failed for %s %s", cid, dstr)
                # For new dates run_day can still auto-extract locally; for
                # partial/failed retries we simply leave the old row intact.

    result = engine.run_day(
        day,
        profiles=profiles,
        conversations=conv_inputs,
        features=features_existing,
        dynamics=dynamics_existing,
        now=now_dt,
    )
    if not isinstance(result, dict):
        raise RuntimeError("v1.engine.run_day returned a non-dict result")

    raw_outcomes = result.get("settlements") or []
    outcomes = [_normalize_outcome(s) for s in raw_outcomes if isinstance(s, dict)]
    for item in outcomes:
        # Dynamics are only updated when both participants have matching on.
        if not both_enabled_by_conv.get(str(item.get("conversation_id"))):
            item["dynamics_updated"] = False
    counts = _build_counts(outcomes, result.get("counts") or {})

    with conn:
        for uid, pdata in (result.get("profiles") or {}).items():
            if (
                uid in profiles
                and isinstance(pdata, dict)
                and matching_enabled(conn, uid)
            ):
                conn.execute(
                    "UPDATE user_profiles SET data_json = ?, updated_at = ? WHERE user_id = ?",
                    (db.json_dump(pdata), now_iso, uid),
                )
        for feature in result.get("features") or []:
            if isinstance(feature, dict):
                _upsert_feature(conn, feature)
        for dyn in result.get("dynamics") or []:
            if (
                isinstance(dyn, dict)
                and both_enabled_by_conv.get(str(dyn.get("conversation_id")))
            ):
                _upsert_dynamics(conn, dyn, now_iso)
        job_id = db.new_id("job")
        stats = {"outcomes": outcomes, "counts": counts}
        conn.execute(
            "INSERT INTO jobs (id, job_type, day, status, stats_json, trigger_source, created_at, finished_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (job_id, "daily_settlement", day.isoformat(), "succeeded", db.json_dump(stats),
             trigger_source, now_iso, now_iso),
        )

    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return {"job": job_to_dto(row), "engine_counts": result.get("counts") or {}}


# ---------------------------------------------------------------------------
# Admin state / export
# ---------------------------------------------------------------------------

def admin_state(conn: sqlite3.Connection) -> dict:
    users = []
    for row in conn.execute("SELECT * FROM users ORDER BY rowid ASC").fetchall():
        users.append(
            {
                "id": row["id"],
                "display_name": row["display_name"],
                "email": row["email"],
                "is_admin": bool(row["is_admin"]),
                "is_seed": bool(row["is_seed"]),
                "matching_enabled": bool(row["match_enabled"]),
                "avatar_url": avatar_url(row["id"]),
            }
        )
    conversations = []
    for conv in conn.execute("SELECT * FROM conversations ORDER BY id ASC").fetchall():
        cid = conv["id"]
        users_ids = conversation_users(conv)
        cs = consent_status(conn, cid, users_ids)
        link = friend_link_row(conn, cid)
        if link is not None and link["status"] == "accepted":
            fstate_admin = "friends"
        elif link is not None and link["status"] == "pending":
            fstate_admin = "pending"
        else:
            fstate_admin = "none"
        is_friend = bool(link is not None and link["status"] == "accepted")
        dyn_row = dynamics_row(conn, cid)
        frozen = bool(dyn_row["is_frozen"]) if dyn_row is not None else False
        states: dict[str, str] = {}
        for u in users_ids:
            prow = conn.execute(
                "SELECT state FROM conversation_participants WHERE conversation_id = ? AND user_id = ?",
                (cid, u),
            ).fetchone()
            states[u] = prow["state"] if prow is not None else "active"
        conversations.append(
            {
                "id": cid,
                "users": users_ids,
                "states": states,
                "consent": {
                    "conversation_id": cid,
                    "effective": cs["effective"],
                    "effective_since": cs["effective_since"],
                    "frozen": frozen,
                    "statuses": cs["details"],
                },
                "dynamics": card_dynamics_dto(conn, conv, is_friend),
                "friend_state": fstate_admin,
            }
        )
    return {
        "logical_date": db.logical_date_str(conn),
        "seeded_at": db.get_setting(conn, "seeded_at"),
        "ai_harem_mode": ai.harem_mode_enabled(conn),
        "users": users,
        "conversations": conversations,
        "jobs": get_jobs(conn, 50),
    }


def admin_export(conn: sqlite3.Connection) -> dict:
    def rows(sql: str, params: tuple = ()) -> list[dict]:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def parsed_rows(sql: str, json_col: str) -> list[dict]:
        out = []
        for row in conn.execute(sql).fetchall():
            item = dict(row)
            item[json_col] = db.json_load(item.get(json_col))
            out.append(item)
        return out

    return {
        "exported_at": db.logical_now(conn),
        "logical_date": db.logical_date_str(conn),
        "seeded_at": db.get_setting(conn, "seeded_at"),
        "users": rows(
            "SELECT id, display_name, email, is_admin, is_seed, match_enabled, avatar_color, tagline, created_at FROM users ORDER BY rowid ASC"
        ),
        "user_profiles": parsed_rows("SELECT user_id, data_json, updated_at FROM user_profiles ORDER BY rowid ASC", "data_json"),
        "user_expectations": rows("SELECT * FROM user_expectations"),
        "user_matching_preferences": rows("SELECT * FROM user_matching_preferences"),
        "question_answers": rows("SELECT user_id, question_id, raw_json, is_skipped, created_at FROM question_answers ORDER BY user_id, question_id"),
        "conversations": rows("SELECT * FROM conversations ORDER BY id ASC"),
        "conversation_participants": rows("SELECT * FROM conversation_participants ORDER BY conversation_id, user_id"),
        "match_consents": rows("SELECT * FROM match_consents ORDER BY conversation_id, user_id"),
        "messages": rows("SELECT * FROM messages ORDER BY conversation_id, seq"),
        "friend_links": rows("SELECT * FROM friend_links ORDER BY conversation_id"),
        "conversation_daily_features": parsed_rows(
            "SELECT conversation_id, feature_date, data_json, status, extraction_ok, message_count "
            "FROM conversation_daily_features ORDER BY conversation_id, feature_date",
            "data_json",
        ),
        "conversation_dynamics": parsed_rows(
            "SELECT conversation_id, data_json, presence, opacity, order_key, is_frozen, frozen_at, "
            "computed_for_date, updated_at FROM conversation_dynamics ORDER BY conversation_id",
            "data_json",
        ),
        "jobs": get_jobs(conn, 500),
        "safety_events": rows("SELECT * FROM safety_events ORDER BY rowid ASC"),
    }
