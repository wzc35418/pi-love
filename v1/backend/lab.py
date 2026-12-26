"""Admin-only algorithm debugging views (docs/v1/LAB.md).

Every function here is **read-only** and is only reachable through
``/api/admin/lab/*`` (admin-only routes in ``app.py``).  The internal values
returned here (raw answers, dimension values/confidence, scores, gate reasons)
must never be referenced by public DTO builders.
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any, Optional

from . import db, services
from . import engine_bridge as engine


class LabError(Exception):
    """Domain error for lab endpoints; app.py converts it to the JSON envelope."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _window(conn: sqlite3.Connection) -> tuple[date, date, date]:
    """Return (logical_date, window_start=T-7, window_end=T-1)."""
    today = db.logical_date(conn)
    return today, today - timedelta(days=7), today - timedelta(days=1)


def _display_name(conn: sqlite3.Connection, user_id: str) -> str:
    user = services.get_user(conn, user_id)
    return user["display_name"] if user is not None else user_id


def _user_brief(conn: sqlite3.Connection, user_id: str) -> dict:
    return {"id": user_id, "display_name": _display_name(conn, user_id)}


def _admin_friend_state(conn: sqlite3.Connection, conversation_id: str) -> tuple[str, bool]:
    """Viewer-neutral friend_state for admin/lab views: none|pending|friends."""
    link = services.friend_link_row(conn, conversation_id)
    if link is None:
        return "none", False
    if link["status"] == "accepted":
        return "friends", True
    if link["status"] == "pending":
        return "pending", False
    return "none", False


def _states(conn: sqlite3.Connection, conversation_id: str, user_ids: list[str]) -> dict:
    out: dict[str, str] = {}
    for uid in user_ids:
        row = conn.execute(
            "SELECT state FROM conversation_participants WHERE conversation_id = ? AND user_id = ?",
            (conversation_id, uid),
        ).fetchone()
        out[uid] = row["state"] if row is not None else "active"
    return out


def _empty_profile_debug() -> dict:
    return {"entries": [], "coverage": 0, "mean_confidence": 0, "profile_confidence": 0}


def _normalize_profile_debug(raw: Any) -> dict:
    data = dict(raw) if isinstance(raw, dict) else {}
    entries = data.get("entries")
    if not isinstance(entries, list):
        entries = []
    out = {
        "entries": entries,
        "coverage": data.get("coverage", 0),
        "mean_confidence": data.get("mean_confidence", 0),
        "profile_confidence": data.get("profile_confidence", 0),
    }
    return out


# ---------------------------------------------------------------------------
# §1 Metadata / users / profile
# ---------------------------------------------------------------------------

def lab_meta(conn: sqlite3.Connection) -> dict:
    raw = engine.lab_meta()
    meta = dict(raw) if isinstance(raw, dict) else {}
    # Backend is authoritative for logical_date; fill required keys defensively.
    meta["logical_date"] = db.logical_date_str(conn)
    meta.setdefault("engine", "algo-ref.v1")
    if "question_count" not in meta:
        meta["question_count"] = len(engine.question_seed())
    meta.setdefault("outcome_values", list(services.OUTCOMES))
    meta.setdefault("config", {})
    meta.setdefault("dimensions", [])
    meta.setdefault("gate_reason_labels", {})
    return meta


def lab_users(conn: sqlite3.Connection) -> dict:
    profiles = services.profiles_map(conn)
    items: list[dict] = []
    for row in conn.execute("SELECT * FROM users ORDER BY rowid ASC").fetchall():
        uid = row["id"]
        onboarding = services.onboarding_info(conn, uid)
        pdata = profiles.get(uid)
        if pdata is None:
            entries_n, coverage, pconf = 0, 0, 0
        else:
            dbg = _normalize_profile_debug(engine.profile_debug(pdata))
            entries_n = len(dbg["entries"])
            coverage = dbg["coverage"]
            pconf = dbg["profile_confidence"]
        items.append(
            {
                "id": uid,
                "display_name": row["display_name"],
                "email": row["email"],
                "is_admin": bool(row["is_admin"]),
                "is_seed": bool(row["is_seed"]),
                "onboarding_completed": bool(onboarding["completed"]),
                "answered_count": int(onboarding["answered_count"]),
                "total": int(onboarding["total"]),
                "profile_entries": entries_n,
                "profile_coverage": coverage,
                "profile_confidence": pconf,
                "relationship_expectation": services.get_expectation(conn, uid),
                "matching_preference": services.get_matching_preference(conn, uid),
                "matching_enabled": services.matching_enabled(conn, uid),
            }
        )
    return {"users": items}


def lab_profile(conn: sqlite3.Connection, user_id: str) -> dict:
    user = services.get_user(conn, user_id)
    if user is None:
        raise LabError(404, "user_not_found", "用户不存在")
    onboarding = services.onboarding_info(conn, user_id)
    answers = [
        {
            "question_id": r["question_id"],
            "answer": db.json_load(r["raw_json"]),
            "created_at": r["created_at"],
        }
        for r in conn.execute(
            "SELECT question_id, raw_json, created_at FROM question_answers "
            "WHERE user_id = ? ORDER BY question_id ASC",
            (user_id,),
        ).fetchall()
    ]
    pdata = services.user_profile_data(conn, user_id)
    if pdata is None:
        profile = _empty_profile_debug()
        public_summary = {"public_tags": [], "public_line": ""}
        settled_days: list = []
    else:
        profile = _normalize_profile_debug(engine.profile_debug(pdata))
        public_summary = engine.profile_public_summary(pdata)
        settled = pdata.get("settled_days")
        settled_days = list(settled) if isinstance(settled, (list, tuple)) else []
    return {
        "user": {
            "id": user["id"],
            "display_name": user["display_name"],
            "email": user["email"],
            "is_admin": bool(user["is_admin"]),
            "is_seed": bool(user["is_seed"]),
            "matching_enabled": services.matching_enabled(conn, user_id),
        },
        "onboarding": onboarding,
        "answers": answers,
        "profile": profile,
        "public_summary": public_summary,
        "relationship_expectation": services.get_expectation(conn, user_id),
        "matching_preference": services.get_matching_preference(conn, user_id),
        "settled_days": settled_days,
    }


# ---------------------------------------------------------------------------
# §2 Matching debug
# ---------------------------------------------------------------------------

def _normalize_reason_list(raw: Any) -> list[dict]:
    """Keep only the public reason shape {type,label,text}; no internal fields."""
    out: list[dict] = []
    if not isinstance(raw, (list, tuple)):
        return out
    for r in raw:
        if not isinstance(r, dict):
            continue
        rtype = r.get("type")
        text = r.get("text")
        if rtype in ("common", "complement") and isinstance(text, str):
            out.append(
                {
                    "type": rtype,
                    "label": "可能的共同点" if rtype == "common" else "可能的互补点",
                    "text": text,
                }
            )
    return out


def lab_recommendations(conn: sqlite3.Connection, viewer_id: str) -> dict:
    viewer = services.get_user(conn, viewer_id)
    if viewer is None:
        raise LabError(404, "user_not_found", "用户不存在")
    profiles = services.profiles_map(conn)
    if viewer_id not in profiles:
        raise LabError(409, "profile_required", "该用户尚未完成问卷，无画像可调试")
    gate = services.build_gate(conn, viewer_id)
    pref = services.get_matching_preference(conn, viewer_id)
    stated_similarity = float(pref["stated_similarity"])
    stated_preference = round(1.0 - 2.0 * stated_similarity, 6)
    today = db.logical_date(conn)
    raw = engine.debug_recommendations(
        viewer_id,
        profiles=profiles,
        gate=gate,
        stated_similarity=stated_similarity,
        today=today,
        limit=None,
    )
    plan_raw = raw.get("plan") if isinstance(raw.get("plan"), dict) else {}
    plan = dict(plan_raw)
    plan.setdefault("requested_n", None)
    plan.setdefault("user_confidence", None)
    plan.setdefault("explore_ratio", None)
    plan.setdefault("exploit_slots", None)
    plan.setdefault("explore_slots", None)
    plan_items = plan.get("items") if isinstance(plan.get("items"), list) else []
    plan["items"] = [dict(i) if isinstance(i, dict) else i for i in plan_items]

    candidates_out: list[dict] = []
    for item in raw.get("candidates") or []:
        if not isinstance(item, dict):
            continue
        cid = item.get("candidate_id")
        if not isinstance(cid, str):
            continue
        cand = dict(item)
        cand["display_name"] = _display_name(conn, cid)
        cand["has_profile"] = cid in profiles
        gate_obj = cand.get("gate")
        if not isinstance(gate_obj, dict):
            gate_obj = {"passed": False, "reasons": []}
        gate_obj = {
            "passed": bool(gate_obj.get("passed")),
            "reasons": list(gate_obj.get("reasons") or []),
        }
        cand["gate"] = gate_obj
        cand.setdefault("score", None)
        cand.setdefault("in_plan", False)
        cand.setdefault("mode", None)
        cand["reasons"] = _normalize_reason_list(cand.get("reasons"))
        cand.setdefault("excluded_reason", None)
        candidates_out.append(cand)

    return {
        "viewer": {"id": viewer["id"], "display_name": viewer["display_name"]},
        "date": today.isoformat(),
        "stated_similarity": stated_similarity,
        "stated_preference": stated_preference,
        "plan": plan,
        "candidates": candidates_out,
    }


# ---------------------------------------------------------------------------
# §3 Conversation / dynamics debugging
# ---------------------------------------------------------------------------

def lab_conversations(conn: sqlite3.Connection) -> dict:
    items: list[dict] = []
    for conv in conn.execute("SELECT * FROM conversations ORDER BY rowid ASC").fetchall():
        cid = conv["id"]
        user_ids = services.conversation_users(conv)
        fstate, is_friend = _admin_friend_state(conn, cid)
        cs = services.consent_status(conn, cid, user_ids)
        dyn_row = services.dynamics_row(conn, cid)
        card = services.card_dynamics_dto(conn, conv, is_friend)
        items.append(
            {
                "id": cid,
                "users": [_user_brief(conn, u) for u in user_ids],
                "is_friend": bool(is_friend),
                "friend_state": fstate,
                "consent_effective": bool(cs["effective"]),
                "states": _states(conn, cid, user_ids),
                "has_dynamics": dyn_row is not None,
                "presence": card["presence"],
                "opacity": card["opacity"],
                "dynamics_state": card["state"],
                "computed_for_date": card["computed_for_date"],
            }
        )
    return {"conversations": items}


def lab_conversation(conn: sqlite3.Connection, conversation_id: str) -> dict:
    conv = services.get_conversation(conn, conversation_id)
    if conv is None:
        raise LabError(404, "conversation_not_found", "会话不存在")
    cid = conv["id"]
    user_ids = services.conversation_users(conv)
    name_by_id = {u: _display_name(conn, u) for u in user_ids}
    fstate, is_friend = _admin_friend_state(conn, cid)
    cs = services.consent_status(conn, cid, user_ids)
    dyn_row = services.dynamics_row(conn, cid)
    stored = None
    if dyn_row is not None:
        parsed = db.json_load(dyn_row["data_json"])
        stored = parsed if isinstance(parsed, dict) else None
    card = services.card_dynamics_dto(conn, conv, is_friend)
    frozen = bool(dyn_row["is_frozen"]) if dyn_row is not None else False
    today, win_start, win_end = _window(conn)
    start_iso, end_iso = win_start.isoformat(), win_end.isoformat()
    effective = bool(cs["effective"])
    effective_since = cs["effective_since"] if effective else None

    features: list[dict] = []
    for row in conn.execute(
        "SELECT feature_date, data_json FROM conversation_daily_features "
        "WHERE conversation_id = ? ORDER BY feature_date ASC",
        (cid,),
    ).fetchall():
        parsed = db.json_load(row["data_json"])
        if isinstance(parsed, dict):
            parsed.setdefault("feature_date", row["feature_date"])
            features.append(parsed)
        elif parsed is not None:
            features.append({"feature_date": row["feature_date"], "data": parsed})

    total_messages = conn.execute(
        "SELECT COUNT(*) AS n FROM messages WHERE conversation_id = ?", (cid,)
    ).fetchone()["n"]
    msg_rows = conn.execute(
        "SELECT id, seq, sender_id, body, created_at FROM messages "
        "WHERE conversation_id = ? ORDER BY seq ASC LIMIT 500",
        (cid,),
    ).fetchall()
    messages: list[dict] = []
    for m in msg_rows:
        created_at = m["created_at"]
        mday = str(created_at)[:10]
        eligible = bool(
            effective
            and effective_since is not None
            and created_at >= effective_since
            and start_iso <= mday <= end_iso
            and m["sender_id"] in name_by_id
        )
        messages.append(
            {
                "id": m["id"],
                "seq": m["seq"],
                "sender_id": m["sender_id"],
                "sender_name": name_by_id.get(m["sender_id"], m["sender_id"]),
                "created_at": created_at,
                "day": mday,
                "eligible": eligible,
                "body": m["body"],
            }
        )

    return {
        "conversation": {
            "id": cid,
            "users": [_user_brief(conn, u) for u in user_ids],
            "created_at": conv["created_at"],
            "created_day": str(conv["created_at"])[:10],
            "is_friend": bool(is_friend),
            "friend_state": fstate,
            "states": _states(conn, cid, user_ids),
        },
        "consent": {
            "effective": effective,
            "effective_since": effective_since,
            "frozen": frozen,
            "statuses": cs["details"],
        },
        "dynamics": {"stored": stored, "card": card},
        "window": {"day": today.isoformat(), "start": start_iso, "end": end_iso},
        "features": features,
        "messages": messages,
        "messages_truncated": bool(int(total_messages) > 500),
        "message_total": int(total_messages),
    }


# ---------------------------------------------------------------------------
# §4 Extraction preview (never writes to the DB)
# ---------------------------------------------------------------------------

_EXTRACT_NOTE = "仅调试预览；不写库、不影响日特征/画像/动态。"


def lab_extract(conn: sqlite3.Connection, conversation_id: str, day: date) -> dict:
    """Preview extraction for one conversation/day.  Pure read; never writes."""
    conv = services.get_conversation(conn, conversation_id)
    if conv is None:
        raise LabError(404, "conversation_not_found", "会话不存在")
    cid = conv["id"]
    user_ids = services.conversation_users(conv)
    cs = services.consent_status(conn, cid, user_ids)
    today, win_start, win_end = _window(conn)
    day_iso = day.isoformat()

    def ineligible(reason: str) -> dict:
        return {
            "conversation_id": cid,
            "day": day_iso,
            "eligible": False,
            "reason": reason,
            "provider": None,
            "message_count": 0,
            "message_ids": [],
            "raw": None,
            "validation": None,
            "persisted": False,
            "note": _EXTRACT_NOTE,
        }

    effective_since = cs["effective_since"] if cs["effective"] else None
    if not (cs["effective"] and effective_since):
        return ineligible("conversation_not_effective")
    if not (win_start <= day <= win_end):
        return ineligible("day_outside_window")

    rows = conn.execute(
        "SELECT id, sender_id, created_at, body FROM messages "
        "WHERE conversation_id = ? ORDER BY seq ASC",
        (cid,),
    ).fetchall()
    eligible_msgs: list[dict] = []
    for m in rows:
        created_at = m["created_at"]
        if str(created_at)[:10] != day_iso:
            continue
        if created_at < effective_since:
            continue
        if m["sender_id"] not in user_ids:
            continue
        eligible_msgs.append(
            {"id": m["id"], "sender_id": m["sender_id"], "created_at": created_at, "body": m["body"]}
        )
    if not eligible_msgs:
        return ineligible("no_eligible_messages")

    preview = engine.extract_preview(cid, day, eligible_msgs, user_ids)
    provider = preview.get("provider")
    raw = preview.get("raw")
    validation_raw = preview.get("validation")
    if isinstance(validation_raw, dict):
        validation = {
            "ok": bool(validation_raw.get("ok")),
            "errors": list(validation_raw.get("errors") or []),
        }
    else:
        validation = {"ok": False, "errors": [str(validation_raw)] if validation_raw else []}
    message_ids = [m["id"] for m in eligible_msgs]
    return {
        "conversation_id": cid,
        "day": day_iso,
        "eligible": True,
        "reason": None,
        "provider": provider or "local",
        "message_count": len(message_ids),
        "message_ids": message_ids,
        "raw": raw,
        "validation": validation,
        "persisted": False,
        "note": _EXTRACT_NOTE,
    }
