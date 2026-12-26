"""Starlette application for the pi-love v1 local acceptance build.

Entry point: ``create_app() -> Starlette`` (see ``v1/run.py`` and
``docs/v1/CONTRACT.md``).  Only stdlib sqlite3 + Starlette (uvicorn is used by
the launcher); no FastAPI/SQLAlchemy/Postgres/pip installs required.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import traceback
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator, Optional
from urllib.parse import unquote

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import ai, db, lab, seed, services
from . import engine_bridge as engine
from .engine_bridge import EngineUnavailable
from .lab import LabError
from .sanitize import scan_public
from .security import (
    COOKIE_MAX_AGE,
    COOKIE_NAME,
    avatar_color_for,
    avatar_svg,
    hash_password,
    hash_token,
    new_session_token,
    verify_password,
)

logger = logging.getLogger("pi_love.v1.backend")

WEB_DIR = Path(__file__).resolve().parents[1] / "web"

REASON_CODES = ("harassment", "spam", "fake", "safety", "other")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------------------
# Errors / responses
# ---------------------------------------------------------------------------

class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, errors: Optional[list] = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.errors = errors


async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    err: dict[str, Any] = {"code": exc.code, "message": exc.message}
    if exc.errors:
        err["errors"] = exc.errors
    return JSONResponse({"error": err}, status_code=exc.status)


async def lab_error_handler(request: Request, exc: LabError) -> JSONResponse:
    return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=exc.status)


async def engine_unavailable_handler(request: Request, exc: EngineUnavailable) -> JSONResponse:
    logger.error("engine unavailable on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        {"error": {"code": "engine_unavailable", "message": "算法引擎尚未就绪，请稍后重试（v1.engine）"}},
        status_code=500,
    )


async def generic_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, StarletteHTTPException):
        return JSONResponse(
            {"error": {"code": "not_found" if exc.status_code == 404 else "http_error",
                       "message": "接口不存在" if exc.status_code == 404 else "请求失败"}},
            status_code=exc.status_code,
        )
    if isinstance(exc, ApiError):
        return await api_error_handler(request, exc)
    logger.error("unhandled error on %s %s: %s", request.method, request.url.path, traceback.format_exc())
    return JSONResponse(
        {"error": {"code": "server_error", "message": "服务器内部错误"}},
        status_code=500,
    )


def public_json(data: Any, status: int = 200) -> JSONResponse:
    """JSON response for public endpoints; enforces the forbidden-key red line."""
    hits = scan_public(data)
    if hits:
        logger.error("PUBLIC DTO LEAK detected: %s", hits[:12])
        return JSONResponse(
            {"error": {"code": "server_error", "message": "服务器内部错误"}},
            status_code=500,
        )
    return JSONResponse(data, status_code=status)


def admin_json(data: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status)


@contextmanager
def open_conn(request: Request) -> Iterator[sqlite3.Connection]:
    conn = db.connect(request.app.state.db_path)
    try:
        yield conn
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Request parsing / validation helpers
# ---------------------------------------------------------------------------

async def read_json(request: Request, *, required: bool = True) -> dict:
    raw = await request.body()
    if not raw or not raw.strip():
        if required:
            raise ApiError(400, "invalid_json", "请求体必须是 JSON 对象")
        return {}
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        raise ApiError(400, "invalid_json", "请求体不是合法 JSON")
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_json", "请求体必须是 JSON 对象")
    return data


def parse_date_str(value: Any, field: str = "date") -> date:
    if not isinstance(value, str) or not DATE_RE.match(value):
        raise ApiError(422, "validation_error", f"{field} 需为 YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ApiError(422, "validation_error", f"{field} 需为合法日期")


def query_int(request: Request, name: str, default: int, *, minimum: int, maximum: int) -> int:
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ApiError(422, "validation_error", f"{name} 必须为整数")
    if value < minimum or value > maximum:
        raise ApiError(422, "validation_error", f"{name} 超出范围（{minimum}–{maximum}）")
    return value


def clean_text(value: Any, field: str, *, min_len: int = 1, max_len: int = 2000) -> str:
    if not isinstance(value, str):
        raise ApiError(422, "validation_error", f"{field} 格式不正确")
    text = value.strip()
    if len(text) < min_len or len(text) > max_len:
        raise ApiError(422, "validation_error", f"{field} 长度需在 {min_len}–{max_len} 字之间")
    return text


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------

def current_user(request: Request, conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    row = conn.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
        (hash_token(token),),
    ).fetchone()
    return row


def require_user(request: Request, conn: sqlite3.Connection) -> sqlite3.Row:
    user = current_user(request, conn)
    if user is None:
        raise ApiError(401, "unauthenticated", "请先登录")
    return user


def require_admin(request: Request, conn: sqlite3.Connection) -> sqlite3.Row:
    user = require_user(request, conn)
    if not user["is_admin"]:
        raise ApiError(403, "admin_required", "需要管理员权限")
    return user


def create_session(conn: sqlite3.Connection, user_id: str) -> str:
    token = new_session_token()
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at) VALUES (?, ?, ?)",
        (hash_token(token), user_id, db.logical_now(conn)),
    )
    return token


def session_response(payload: dict, token: str, status: int = 200) -> JSONResponse:
    response = public_json(payload, status=status)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return response


def require_participant(conn: sqlite3.Connection, request: Request, user: sqlite3.Row) -> sqlite3.Row:
    cid = request.path_params.get("conversation_id", "")
    conv = services.get_conversation(conn, cid)
    if conv is None or not services.is_participant(conn, cid, user["id"]):
        raise ApiError(404, "conversation_not_found", "会话不存在")
    return conv


def consent_view(conn: sqlite3.Connection, conv: sqlite3.Row, viewer_id: str) -> dict:
    users = services.conversation_users(conv)
    peer = services.peer_of(conv, viewer_id)
    cs = services.consent_status(conn, conv["id"], users)
    dyn_row = services.dynamics_row(conn, conv["id"])
    return {
        "conversation_id": conv["id"],
        "my_status": cs["statuses"].get(viewer_id, "none"),
        "peer_status": cs["statuses"].get(peer, "none"),
        "effective": cs["effective"],
        "effective_since": cs["effective_since"],
        "frozen": bool(dyn_row["is_frozen"]) if dyn_row is not None else False,
    }


# ---------------------------------------------------------------------------
# Auth endpoints
# ---------------------------------------------------------------------------

async def register(request: Request) -> JSONResponse:
    data = await read_json(request)
    display_name = clean_text(data.get("display_name"), "display_name", min_len=1, max_len=60)
    email_raw = data.get("email")
    if not isinstance(email_raw, str):
        raise ApiError(422, "validation_error", "email 格式不正确")
    email = email_raw.strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise ApiError(422, "validation_error", "email 格式不正确")
    password = data.get("password")
    if not isinstance(password, str) or len(password) < 6 or len(password) > 128:
        raise ApiError(422, "validation_error", "密码长度需为 6–128 个字符")

    with open_conn(request) as conn:
        existing = conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone()
        if existing is not None:
            raise ApiError(409, "email_already_registered", "该邮箱已注册")
        uid = db.new_id("u")
        while services.get_user(conn, uid) is not None:
            uid = db.new_id("u")
        pw_hash, salt = hash_password(password)
        now = db.logical_now(conn)
        color = avatar_color_for(email or uid)
        with conn:
            conn.execute(
                "INSERT INTO users (id, display_name, email, password_hash, salt, is_admin, is_seed, "
                "avatar_color, tagline, created_at) VALUES (?, ?, ?, ?, ?, 0, 0, ?, ?, ?)",
                (uid, display_name, email, pw_hash, salt, color, "刚来到 pi-love 的新朋友", now),
            )
            token = create_session(conn, uid)
        user = services.get_user(conn, uid)
        return session_response({"user": services.user_public(user)}, token, status=201)


async def login(request: Request) -> JSONResponse:
    data = await read_json(request)
    email_raw = data.get("email")
    password = data.get("password")
    if not isinstance(email_raw, str) or not isinstance(password, str):
        raise ApiError(422, "validation_error", "请填写邮箱和密码")
    email = email_raw.strip().lower()
    with open_conn(request) as conn:
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user is None or not verify_password(password, user["password_hash"], user["salt"]):
            raise ApiError(401, "invalid_credentials", "邮箱或密码不正确")
        with conn:
            token = create_session(conn, user["id"])
        return session_response({"user": services.user_public(user)}, token, status=200)


async def demo_login(request: Request) -> JSONResponse:
    if os.environ.get("PI_LOVE_ENABLE_DEMO_LOGIN", "1").strip() == "0":
        raise ApiError(403, "demo_login_not_allowed", "演示登录已关闭")
    data = await read_json(request)
    uid = data.get("user_id")
    if not isinstance(uid, str) or not uid.strip():
        raise ApiError(422, "validation_error", "user_id 格式不正确")
    with open_conn(request) as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ? AND is_seed = 1", (uid.strip(),)).fetchone()
        if user is None:
            raise ApiError(403, "demo_login_not_allowed", "该账号不是演示账号，无法一键登录")
        with conn:
            token = create_session(conn, user["id"])
        return session_response({"user": services.user_public(user)}, token, status=200)


async def logout(request: Request) -> JSONResponse:
    token = request.cookies.get(COOKIE_NAME)
    with open_conn(request) as conn:
        if token:
            with conn:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))
    response = public_json({"ok": True}, status=200)
    response.delete_cookie(COOKIE_NAME, path="/")
    return response


async def demo_users(request: Request) -> JSONResponse:
    order = seed.SEED_USER_IDS
    with open_conn(request) as conn:
        rows = conn.execute("SELECT * FROM users WHERE is_seed = 1").fetchall()
    by_id = {r["id"]: r for r in rows}
    items = []
    for uid in order:
        row = by_id.get(uid)
        if row is None:
            continue
        items.append(
            {
                "id": row["id"],
                "display_name": row["display_name"],
                "avatar_url": services.avatar_url(row["id"]),
                "tagline": row["tagline"],
            }
        )
    return public_json(items)


async def avatar(request: Request) -> Response:
    uid = request.path_params.get("user_id", "")
    with open_conn(request) as conn:
        user = services.get_user(conn, uid)
    if user is None:
        raise ApiError(404, "not_found", "用户不存在")
    svg = avatar_svg(user["display_name"], user["avatar_color"])
    return Response(
        svg,
        media_type="image/svg+xml; charset=utf-8",
        headers={"Cache-Control": "public, max-age=3600"},
    )


# ---------------------------------------------------------------------------
# Me / expectations / matching preference
# ---------------------------------------------------------------------------

async def get_me(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        uid = user["id"]
        onboarding = services.onboarding_info(conn, uid)
        summary = services.public_profile_summary(conn, uid) if onboarding["completed"] else {
            "public_tags": [],
            "public_line": "",
        }
        payload = {
            "user": services.user_public(user),
            "onboarding": onboarding,
            "profile_summary": summary,
            "relationship_expectation": services.get_expectation(conn, uid),
            "matching_preference": services.get_matching_preference(conn, uid),
            "matching_enabled": services.matching_enabled(conn, uid),
            "unread_total": services.unread_total(conn, uid),
            "ai_simulation": ai.ai_summary(conn, uid),
            "logical_date": db.logical_date_str(conn),
        }
        return public_json(payload)


async def put_matching_enabled(request: Request) -> JSONResponse:
    data = await read_json(request)
    enabled = data.get("enabled")
    if not isinstance(enabled, bool):
        raise ApiError(422, "validation_error", "enabled 必须是 true 或 false")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        with conn:
            services.set_matching_enabled(conn, user["id"], enabled)
        return public_json({"matching_enabled": services.matching_enabled(conn, user["id"])})


async def enable_ai_simulation(request: Request) -> JSONResponse:
    data = await read_json(request)
    api_key = data.get("api_key")
    if not isinstance(api_key, str) or not api_key.strip():
        raise ApiError(422, "invalid_api_key", "请输入正确api")
    api_key = api_key.strip()
    ok = await run_in_threadpool(ai.validate_api_key, api_key)
    if not ok:
        raise ApiError(422, "invalid_api_key", "请输入正确api")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        ai.enable_after_validation(conn, user["id"], api_key)
        summary = ai.ai_summary(conn, user["id"])
    return public_json({"enabled": True, "message": "接入成功", "ai_simulation": summary})


async def disable_ai_simulation(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        ai.disable_ai(conn, user["id"])
        summary = ai.ai_summary(conn, user["id"])
    return public_json({"enabled": False, "ai_simulation": summary})


async def select_ai_role_card(request: Request) -> JSONResponse:
    data = await read_json(request)
    card_id = data.get("card_id")
    if not isinstance(card_id, str) or not card_id.strip():
        raise ApiError(422, "validation_error", "card_id 不能为空")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        try:
            ai.select_role_card(conn, user["id"], card_id.strip())
        except ai.AiError as exc:
            raise ApiError(404, "role_card_not_found", str(exc))
        return public_json(ai.ai_summary(conn, user["id"]))


async def add_ai_role_card(request: Request) -> JSONResponse:
    data = await read_json(request)
    with open_conn(request) as conn:
        user = require_user(request, conn)
        try:
            card = ai.add_custom_role_card(conn, user["id"], data)
        except ai.AiError as exc:
            raise ApiError(422, "invalid_role_card", str(exc))
        summary = ai.ai_summary(conn, user["id"])
    return public_json({"role_card": card, "ai_simulation": summary})


async def delete_ai_role_card(request: Request) -> JSONResponse:
    card_id = request.path_params.get("card_id", "")
    if card_id in ai.BUILTIN_ROLE_CARD_IDS:
        raise ApiError(403, "builtin_role_card", "内置角色卡不能删除")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        try:
            selected = ai.delete_custom_role_card(conn, user["id"], card_id)
        except ai.AiError:
            raise ApiError(404, "role_card_not_found", "角色卡不存在")
        summary = ai.ai_summary(conn, user["id"])
    return public_json({"selected_role_card_id": selected, "ai_simulation": summary})


async def export_ai_memory(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        content = ai.export_memory(user["id"])
        filename = f"memory-{user['id']}.md"
    return public_json({"filename": filename, "content": content})


async def import_ai_memory(request: Request) -> JSONResponse:
    data = await read_json(request)
    content = data.get("content")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        try:
            chars = ai.import_memory(user["id"], content)
        except ai.AiError as exc:
            raise ApiError(422, "invalid_memory", str(exc))
    return public_json({"ok": True, "chars": chars, "message": "memory 已导入"})


async def clear_ai_memory(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        uid = user["id"]
        conversation_cleared = False
        conv = services.find_conversation_between(conn, uid, ai.WHALE_USER_ID)
        if conv is not None:
            with conn:
                conn.execute("DELETE FROM conversations WHERE id = ?", (conv["id"],))
            conversation_cleared = True
        cleared = ai.clear_memory(uid)
    return public_json(
        {
            "ok": True,
            "cleared": bool(cleared),
            "conversation_cleared": conversation_cleared,
            "message": "memory 和与鲸鱼的本地聊天记录已清除",
        }
    )


async def get_relationship_expectation(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        mode = services.get_expectation(conn, user["id"])
    return public_json({"mode": mode})


async def put_relationship_expectation(request: Request) -> JSONResponse:
    data = await read_json(request)
    mode = data.get("mode")
    if mode not in services.EXPECTATION_MODES:
        raise ApiError(422, "validation_error", "mode 只能是 open、friend_only 或 romance_only")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        now = db.logical_now(conn)
        with conn:
            conn.execute(
                "INSERT INTO user_expectations (user_id, mode, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET mode = excluded.mode, updated_at = excluded.updated_at",
                (user["id"], mode, now),
            )
        try:
            ai.write_aiconfig(conn)
        except Exception:  # noqa: BLE001 - AI config must never block preferences
            logger.exception("refresh aiconfig after expectation update failed")
    return public_json({"mode": mode})


async def get_matching_preference(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        return public_json(services.get_matching_preference(conn, user["id"]))


async def put_matching_preference(request: Request) -> JSONResponse:
    data = await read_json(request)
    value = data.get("stated_similarity")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ApiError(422, "validation_error", "stated_similarity 需为 0–1 之间的数字")
    value = float(value)
    if not (0.0 <= value <= 1.0):
        raise ApiError(422, "validation_error", "stated_similarity 需为 0–1 之间的数字")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        now = db.logical_now(conn)
        with conn:
            conn.execute(
                "INSERT INTO user_matching_preferences (user_id, stated_similarity, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET stated_similarity = excluded.stated_similarity, "
                " updated_at = excluded.updated_at",
                (user["id"], value, now),
            )
        try:
            ai.write_aiconfig(conn)
        except Exception:  # noqa: BLE001
            logger.exception("refresh aiconfig after preference update failed")
    return public_json({"stated_similarity": value, "updated_at": now})


async def my_blocks(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        rows = conn.execute(
            "SELECT e.target_user_id AS target, e.created_at AS blocked_at, u.display_name AS display_name "
            "FROM safety_events e JOIN users u ON u.id = e.target_user_id "
            "WHERE e.actor_user_id = ? AND e.event_type = 'block' ORDER BY e.rowid DESC",
            (user["id"],),
        ).fetchall()
    return public_json(
        [
            {
                "user_id": r["target"],
                "display_name": r["display_name"],
                "avatar_url": services.avatar_url(r["target"]),
                "blocked_at": r["blocked_at"],
            }
            for r in rows
        ]
    )


# ---------------------------------------------------------------------------
# Questions / profile
# ---------------------------------------------------------------------------

def _normalize_question(q: dict) -> dict:
    options = []
    for opt in q.get("options") or []:
        if isinstance(opt, dict) and isinstance(opt.get("id"), str):
            options.append({"id": opt["id"], "label": str(opt.get("label") or opt["id"])})

    def _label(value: Any) -> Optional[str]:
        if isinstance(value, str) and value.strip():
            return value
        return None

    def _int_or_none(value: Any) -> Optional[int]:
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        return None

    return {
        "id": str(q.get("id", "")),
        "kind": str(q.get("kind", "")),
        "prompt": str(q.get("prompt", "")),
        "helper": str(q.get("helper") or ""),
        "low_label": _label(q.get("low_label")),
        "high_label": _label(q.get("high_label")),
        "options": options,
        "min_select": _int_or_none(q.get("min_select")),
        "max_select": _int_or_none(q.get("max_select")),
        "scorable": bool(q.get("scorable", True)),
    }


async def get_questions(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        raw_questions = engine.question_seed()
        questions = [_normalize_question(q) for q in raw_questions if isinstance(q, dict)]
        answered = {
            r["question_id"]
            for r in conn.execute(
                "SELECT question_id FROM question_answers WHERE user_id = ? AND is_skipped = 0",
                (user["id"],),
            ).fetchall()
        }
        answered_ids = [q["id"] for q in questions if q["id"] in answered]
        completed = conn.execute(
            "SELECT 1 FROM user_profiles WHERE user_id = ?", (user["id"],)
        ).fetchone() is not None
        payload = {
            "round": 1,
            "total": len(questions),
            "completed": bool(completed),
            "answered_ids": answered_ids,
            "questions": questions,
        }
        return public_json(payload)


def _validate_answer(q: dict, value: Any, field: str) -> tuple[bool, Any, Optional[dict]]:
    """Validate one answer; returns (ok, cleaned_value, error_dict)."""
    kind = q.get("kind")
    qid = q.get("id")
    if value is None:
        return True, None, None  # treated as skipped
    if kind == "likert":
        if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 7):
            return False, None, {"field": field, "message": f"{qid} 需为 1–7 的整数"}
        return True, value, None
    if kind == "slider":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False, None, {"field": field, "message": f"{qid} 需为 0–1 之间的数字"}
        val = float(value)
        if not (0.0 <= val <= 1.0):
            return False, None, {"field": field, "message": f"{qid} 需为 0–1 之间的数字"}
        return True, val, None
    if kind in ("multi_select", "multi_select_selected_only"):
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            return False, None, {"field": field, "message": f"{qid} 需为选项 id 的数组"}
        if len(set(value)) != len(value):
            return False, None, {"field": field, "message": f"{qid} 不能包含重复选项"}
        allowed = {o["id"] for o in q.get("options") or []}
        if any(v not in allowed for v in value):
            return False, None, {"field": field, "message": f"{qid} 包含未知选项"}
        min_sel = q.get("min_select")
        max_sel = q.get("max_select")
        if min_sel is None:
            min_sel = 1 if kind == "multi_select_selected_only" else 0
        if max_sel is None:
            max_sel = len(allowed)
        if not (min_sel <= len(value) <= max_sel):
            return False, None, {"field": field, "message": f"{qid} 需选择 {min_sel}–{max_sel} 项"}
        return True, value, None
    if kind == "open_text":
        if not isinstance(value, str):
            return False, None, {"field": field, "message": f"{qid} 需为文本"}
        if len(value) > 2000:
            return False, None, {"field": field, "message": f"{qid} 文本过长（最多 2000 字）"}
        return True, value, None
    return False, None, {"field": field, "message": f"{qid} 题型不受支持"}


async def submit_answers(request: Request) -> JSONResponse:
    data = await read_json(request)
    with open_conn(request) as conn:
        user = require_user(request, conn)
        uid = user["id"]
        locked = conn.execute("SELECT 1 FROM user_profiles WHERE user_id = ?", (uid,)).fetchone()
        if locked is not None:
            raise ApiError(409, "answers_locked", "问卷已提交并锁定，不可修改")
        raw_answers = data.get("answers")
        if not isinstance(raw_answers, dict):
            raise ApiError(422, "validation_error", "answers 需为对象（题号 → 答案）")
        raw_questions = engine.question_seed()
        qmap = {str(q.get("id")): _normalize_question(q) for q in raw_questions if isinstance(q, dict)}
        errors: list[dict] = []
        cleaned: dict[str, Any] = {}
        for qid, value in raw_answers.items():
            if not isinstance(qid, str) or qid not in qmap:
                errors.append({"field": f"answers.{qid}", "message": f"未知题号 {qid}"})
                continue
            ok, val, err = _validate_answer(qmap[qid], value, f"answers.{qid}")
            if not ok:
                errors.append(err)  # type: ignore[arg-type]
                continue
            if val is None:
                continue  # explicit null = skipped
            cleaned[qid] = val
        if errors:
            raise ApiError(422, "validation_error", "答案格式不正确", errors=errors)

        today = db.logical_date(conn)
        algo_answers = {
            qid: val for qid, val in cleaned.items() if qmap.get(qid, {}).get("kind") != "open_text"
        }
        try:
            profile_data = engine.build_and_serialize_profile(uid, algo_answers, day=today)
        except EngineUnavailable:
            raise
        except ValueError as exc:
            raise ApiError(422, "validation_error", f"答案校验失败：{exc}")
        now = db.logical_now(conn)
        with conn:
            for qid, val in cleaned.items():
                conn.execute(
                    "INSERT INTO question_answers (user_id, question_id, raw_json, is_skipped, created_at) "
                    "VALUES (?, ?, ?, 0, ?)",
                    (uid, qid, db.json_dump(val), now),
                )
            conn.execute(
                "INSERT INTO user_profiles (user_id, data_json, updated_at) VALUES (?, ?, ?)",
                (uid, db.json_dump(profile_data), now),
            )
        answered_count = len(cleaned)
        total = len(qmap)
        onboarding = {"completed": True, "answered_count": answered_count, "total": total}
        payload = {
            "completed": True,
            "answered_count": answered_count,
            "profile_summary": services.public_profile_summary(conn, uid),
            "onboarding": onboarding,
        }
        return public_json(payload)


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------

async def list_recommendations(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        uid = user["id"]
        if services.user_profile_data(conn, uid) is None:
            raise ApiError(409, "onboarding_required", "请先完成首轮问卷")
        return public_json(services.list_recommendations(conn, uid))


async def recommendation_detail(request: Request) -> JSONResponse:
    cid = request.path_params.get("candidate_id", "")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        detail = services.recommendation_detail(conn, user["id"], cid)
        if detail is None:
            raise ApiError(404, "recommendation_not_found", "推荐对象不存在或当前不可推荐")
        return public_json(detail)


# ---------------------------------------------------------------------------
# Conversations / messages / consent
# ---------------------------------------------------------------------------

async def create_conversation(request: Request) -> JSONResponse:
    data = await read_json(request)
    target = data.get("target_user_id")
    if not isinstance(target, str) or not target.strip():
        raise ApiError(422, "validation_error", "target_user_id 不能为空")
    target = target.strip()
    with open_conn(request) as conn:
        user = require_user(request, conn)
        uid = user["id"]
        if target == uid:
            raise ApiError(422, "validation_error", "不能和自己开启会话")
        target_user = services.get_user(conn, target)
        if target_user is None:
            raise ApiError(404, "user_not_found", "用户不存在")
        if target == ai.WHALE_USER_ID and not ai.is_ai_enabled(conn, uid):
            raise ApiError(403, "ai_not_enabled", "请先在「我的」中启用 AI 模拟并接入 DeepSeek API")
        blocked = conn.execute(
            "SELECT 1 FROM safety_events WHERE event_type = 'block' AND "
            "((actor_user_id = ? AND target_user_id = ?) OR (actor_user_id = ? AND target_user_id = ?)) LIMIT 1",
            (uid, target, target, uid),
        ).fetchone()
        if blocked is not None:
            raise ApiError(403, "blocked_relationship", "存在屏蔽关系，无法开启会话")
        existing = services.find_conversation_between(conn, uid, target)
        if existing is not None:
            return public_json({"conversation_id": existing["id"], "created": False})
        low, high = sorted([uid, target])
        cid = f"c_{low}_{high}"
        if len(cid) > 120 or services.get_conversation(conn, cid) is not None:
            cid = db.new_id("c")
        now = db.logical_now(conn)
        with conn:
            conn.execute(
                "INSERT INTO conversations (id, user_low_id, user_high_id, created_at, next_message_seq) "
                "VALUES (?, ?, ?, ?, 0)",
                (cid, low, high, now),
            )
            conn.execute(
                "INSERT INTO conversation_participants (conversation_id, user_id, state) VALUES (?, ?, 'active')",
                (cid, low),
            )
            conn.execute(
                "INSERT INTO conversation_participants (conversation_id, user_id, state) VALUES (?, ?, 'active')",
                (cid, high),
            )
        return public_json({"conversation_id": cid, "created": True})


async def list_conversations(request: Request) -> JSONResponse:
    scope = request.query_params.get("scope", "active") or "active"
    if scope not in ("active", "history", "all"):
        raise ApiError(422, "validation_error", "scope 只能是 active、history 或 all")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        items = services.list_cards(conn, user["id"], scope)
        return public_json({"items": items})


async def get_conversation(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        return public_json(services.build_card(conn, conv, user["id"]))


async def get_messages(request: Request) -> JSONResponse:
    after_seq = query_int(request, "after_seq", 0, minimum=0, maximum=10 ** 9)
    limit = query_int(request, "limit", 200, minimum=1, maximum=500)
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        cid = conv["id"]
        rows = conn.execute(
            "SELECT id, seq, sender_id, body, created_at FROM messages "
            "WHERE conversation_id = ? AND seq > ? ORDER BY seq ASC LIMIT ?",
            (cid, after_seq, limit),
        ).fetchall()
        max_row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM messages WHERE conversation_id = ?", (cid,)).fetchone()
        payload = {
            "messages": [
                {"id": r["id"], "seq": r["seq"], "sender_id": r["sender_id"], "body": r["body"], "created_at": r["created_at"]}
                for r in rows
            ],
            "last_seq": int(max_row["m"] or 0),
        }
        return public_json(payload)


async def post_message(request: Request) -> JSONResponse:
    data = await read_json(request)
    body = clean_text(data.get("body"), "body", min_len=1, max_len=2000)
    client_message_id = data.get("client_message_id")
    if client_message_id is not None:
        if not isinstance(client_message_id, str) or not (1 <= len(client_message_id.strip()) <= 128):
            raise ApiError(422, "validation_error", "client_message_id 格式不正确")
        client_message_id = client_message_id.strip()
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        cid = conv["id"]
        uid = user["id"]
        state = services.participant_state(conn, cid, uid)
        if state == "ended":
            raise ApiError(409, "invalid_state_transition", "会话已结束，请先恢复后再发送")
        peer_id = services.peer_of(conv, uid)
        peer_row = services.participant_row(conn, cid, peer_id)
        if (
            peer_row is not None
            and peer_row["state"] == "ended"
            and peer_row["end_mode"] == "closed"
        ):
            raise ApiError(409, "conversation_closed", "对方已结束对话并设置为不接收消息")
        if peer_id == ai.WHALE_USER_ID and not ai.is_ai_enabled(conn, uid):
            raise ApiError(409, "ai_disabled", "AI 模拟未启用，请先在「我的」中接入 DeepSeek API")
        if client_message_id is not None:
            existing = conn.execute(
                "SELECT id, seq, sender_id, body, created_at FROM messages "
                "WHERE conversation_id = ? AND sender_id = ? AND client_message_id = ?",
                (cid, uid, client_message_id),
            ).fetchone()
            if existing is not None:
                if existing["body"] == body:
                    return public_json(
                        {"message": {k: existing[k] for k in ("id", "seq", "sender_id", "body", "created_at")}},
                        status=200,
                    )
                raise ApiError(409, "message_id_reused", "client_message_id 已被用于其他消息")
        now = db.logical_now(conn)
        with conn:
            row = conn.execute("SELECT next_message_seq FROM conversations WHERE id = ?", (cid,)).fetchone()
            seq = int(row["next_message_seq"]) + 1
            conn.execute("UPDATE conversations SET next_message_seq = ? WHERE id = ?", (seq, cid))
            mid = f"m_{cid}_{seq:03d}"
            conn.execute(
                "INSERT INTO messages (id, conversation_id, sender_id, seq, body, client_message_id, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (mid, cid, uid, seq, body, client_message_id, now),
            )
        msg = {"id": mid, "seq": seq, "sender_id": uid, "body": body, "created_at": now}
        payload = {"message": msg}
        if peer_id == ai.WHALE_USER_ID:
            settings = conn.execute(
                "SELECT api_key FROM ai_settings WHERE user_id = ?", (uid,)
            ).fetchone()
            if settings is None:
                payload["ai_error"] = "AI 模拟未启用，请先在「我的」中接入 DeepSeek API"
            else:
                try:
                    ai.maybe_accept_relation(conn, uid, body)
                except Exception:  # noqa: BLE001 - debug relationship rule must not block chat
                    logger.exception("AI relationship auto-accept failed")
                try:
                    ai.write_aiconfig(conn)
                except Exception:  # noqa: BLE001 - keep chat usable even if config file fails
                    logger.exception("refresh aiconfig before AI reply failed")
                try:
                    reply_text, ai_error = await run_in_threadpool(
                        ai.generate_reply_for_user, uid, body, settings["api_key"]
                    )
                except Exception:  # noqa: BLE001
                    logger.exception("AI reply generation failed")
                    reply_text, ai_error = None, "鲸鱼暂时没有回复，请稍后再试。"
                reply_text = (reply_text or "").strip()[:2000] or None
                reply_parts = ai.split_ai_reply(reply_text) if reply_text else []
                if reply_parts:
                    now2 = db.logical_now(conn)
                    replies = []
                    with conn:
                        row2 = conn.execute(
                            "SELECT next_message_seq FROM conversations WHERE id = ?", (cid,)
                        ).fetchone()
                        seq2 = int(row2["next_message_seq"])
                        for part in reply_parts:
                            seq2 += 1
                            mid2 = f"m_{cid}_{seq2:03d}"
                            conn.execute(
                                "INSERT INTO messages (id, conversation_id, sender_id, seq, body, client_message_id, created_at) "
                                "VALUES (?, ?, ?, ?, ?, NULL, ?)",
                                (mid2, cid, ai.WHALE_USER_ID, seq2, part, now2),
                            )
                            replies.append({
                                "id": mid2,
                                "seq": seq2,
                                "sender_id": ai.WHALE_USER_ID,
                                "body": part,
                                "created_at": now2,
                            })
                        conn.execute("UPDATE conversations SET next_message_seq = ? WHERE id = ?", (seq2, cid))
                    payload["replies"] = replies
                    payload["reply"] = replies[0]
                    try:
                        ai.append_memory(uid, body, "\n".join(reply_parts), now2)
                    except Exception:  # noqa: BLE001
                        logger.exception("append AI memory failed")
                elif ai_error:
                    payload["ai_error"] = ai_error
        return public_json(payload, status=200)


async def put_consent(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        uid = user["id"]
        with conn:
            # Legacy per-conversation alias: matching is now an account-level
            # switch, so this turns it on for the current account.
            services.set_matching_enabled(conn, uid, True)
        return public_json(consent_view(conn, conv, uid))


async def delete_consent(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        uid = user["id"]
        with conn:
            # Legacy per-conversation alias: turn the account-level switch off.
            services.set_matching_enabled(conn, uid, False)
        return public_json(consent_view(conn, conv, uid))


async def get_topics(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        topics = services.topics_for(conn, conv)
        return public_json({"topics": [{"text": t} for t in topics]})


# ---------------------------------------------------------------------------
# Friendship
# ---------------------------------------------------------------------------

def _friend_payload(conn: sqlite3.Connection, conversation_id: str, viewer_id: str) -> dict:
    fstate, frid = services.friend_state_for(conn, conversation_id, viewer_id)
    return {"friend_state": fstate, "friend_request_id": frid, "is_friend": fstate == "friends"}


async def request_friend(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        cid = conv["id"]
        uid = user["id"]
        peer = services.peer_of(conv, uid)
        now = db.logical_now(conn)
        with conn:
            link = services.friend_link_row(conn, cid)
            if link is None:
                conn.execute(
                    "INSERT INTO friend_links (id, conversation_id, requester_id, addressee_id, status, created_at, accepted_at, declined_at) "
                    "VALUES (?, ?, ?, ?, 'pending', ?, NULL, NULL)",
                    (db.new_id("fr"), cid, uid, peer, now),
                )
            elif link["status"] == "pending":
                if link["requester_id"] == uid:
                    pass  # idempotent: same pending request
                else:
                    # Peer already requested -> this request accepts it.
                    conn.execute(
                        "UPDATE friend_links SET status = 'accepted', accepted_at = ?, declined_at = NULL WHERE id = ?",
                        (now, link["id"]),
                    )
            elif link["status"] == "declined":
                conn.execute(
                    "UPDATE friend_links SET requester_id = ?, addressee_id = ?, status = 'pending', "
                    "created_at = ?, accepted_at = NULL, declined_at = NULL WHERE id = ?",
                    (uid, peer, now, link["id"]),
                )
        return public_json(_friend_payload(conn, cid, uid))


async def cancel_friend_request(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        cid = conv["id"]
        uid = user["id"]
        with conn:
            link = services.friend_link_row(conn, cid)
            if link is not None and link["status"] == "pending" and link["requester_id"] == uid:
                conn.execute("DELETE FROM friend_links WHERE id = ?", (link["id"],))
        return public_json(_friend_payload(conn, cid, uid))


async def unfriend(request: Request) -> JSONResponse:
    """Remove an accepted friendship (mutual, idempotent); chat/consent stay intact."""
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        cid = conv["id"]
        uid = user["id"]
        with conn:
            link = services.friend_link_row(conn, cid)
            if link is not None and link["status"] == "accepted":
                conn.execute("DELETE FROM friend_links WHERE id = ?", (link["id"],))
        return public_json(_friend_payload(conn, cid, uid))


async def accept_friend_request(request: Request) -> JSONResponse:
    rid = request.path_params.get("friend_request_id", "")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        uid = user["id"]
        link = conn.execute("SELECT * FROM friend_links WHERE id = ?", (rid,)).fetchone()
        if link is None:
            raise ApiError(404, "friend_request_not_found", "好友请求不存在")
        if link["addressee_id"] != uid:
            raise ApiError(403, "forbidden", "只有被请求方可以接受好友申请")
        now = db.logical_now(conn)
        if link["status"] == "pending":
            with conn:
                conn.execute(
                    "UPDATE friend_links SET status = 'accepted', accepted_at = ?, declined_at = NULL WHERE id = ?",
                    (now, rid),
                )
        elif link["status"] == "declined":
            # CONTRACT §4.1: accept succeeds only for a pending request; otherwise 403/404.
            raise ApiError(404, "friend_request_not_found", "好友申请已失效或不存在")
        # accepted -> idempotent
        payload = _friend_payload(conn, link["conversation_id"], uid)
        payload["conversation_id"] = link["conversation_id"]
        return public_json(payload)


async def decline_friend_request(request: Request) -> JSONResponse:
    rid = request.path_params.get("friend_request_id", "")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        uid = user["id"]
        link = conn.execute("SELECT * FROM friend_links WHERE id = ?", (rid,)).fetchone()
        if link is None:
            raise ApiError(404, "friend_request_not_found", "好友请求不存在")
        if link["addressee_id"] != uid:
            raise ApiError(403, "forbidden", "只有被请求方可以处理好友申请")
        now = db.logical_now(conn)
        if link["status"] == "accepted":
            raise ApiError(409, "invalid_state_transition", "已经是好友，无法拒绝")
        if link["status"] == "pending":
            with conn:
                conn.execute(
                    "UPDATE friend_links SET status = 'declined', declined_at = ? WHERE id = ?",
                    (now, rid),
                )
        payload = _friend_payload(conn, link["conversation_id"], uid)
        payload["conversation_id"] = link["conversation_id"]
        return public_json(payload)


async def list_contacts(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        uid = user["id"]
        rows = conn.execute(
            "SELECT * FROM friend_links WHERE status = 'accepted' AND (requester_id = ? OR addressee_id = ?)",
            (uid, uid),
        ).fetchall()
        items = []
        for link in rows:
            cid = link["conversation_id"]
            other = link["addressee_id"] if link["requester_id"] == uid else link["requester_id"]
            other_user = services.get_user(conn, other)
            if other_user is None:
                continue
            items.append(
                {
                    "user_id": other,
                    "display_name": other_user["display_name"],
                    "avatar_url": services.avatar_url(other),
                    "profile_summary": services.public_profile_summary(conn, other),
                    "conversation_id": cid,
                }
            )
        items.sort(key=lambda x: (x["display_name"], x["user_id"]))
        return public_json(items)


# ---------------------------------------------------------------------------
# Visibility / safety
# ---------------------------------------------------------------------------

async def _visibility_action(request: Request, action: str, end_mode: Optional[str] = None) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        cid = conv["id"]
        uid = user["id"]
        link = services.friend_link_row(conn, cid)
        is_friend = link is not None and link["status"] == "accepted"
        row = services.participant_row(conn, cid, uid)
        state = (row["state"] if row is not None else None) or "active"
        current_end_mode = row["end_mode"] if row is not None else None
        now = db.logical_now(conn)
        if action in ("hide", "end") and is_friend:
            raise ApiError(409, "invalid_state_transition", "好友会话不可隐藏或结束")
        if action == "hide" and state == "ended":
            raise ApiError(409, "invalid_state_transition", "已结束的会话请先恢复")
        last_seq = int(
            conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS m FROM messages WHERE conversation_id = ?", (cid,)
            ).fetchone()["m"]
            or 0
        )
        if action == "hide":
            target = "hidden"
        elif action == "end":
            target = "ended"
        else:
            target = "active"
        target_mode = (end_mode or "notify") if action == "end" else current_end_mode
        if action == "end":
            changed = state != "ended" or current_end_mode != target_mode
        else:
            changed = state != target
        if changed:
            with conn:
                if action == "end":
                    if state != "ended":
                        conn.execute(
                            "UPDATE conversation_participants SET state = 'ended', end_mode = ?, ended_at = ?, "
                            "last_read_seq = ? WHERE conversation_id = ? AND user_id = ?",
                            (target_mode, now, last_seq, cid, uid),
                        )
                    else:
                        conn.execute(
                            "UPDATE conversation_participants SET end_mode = ?, last_read_seq = ? "
                            "WHERE conversation_id = ? AND user_id = ?",
                            (target_mode, last_seq, cid, uid),
                        )
                else:
                    conn.execute(
                        "UPDATE conversation_participants SET state = ? WHERE conversation_id = ? AND user_id = ?",
                        (target, cid, uid),
                    )
                conn.execute(
                    "INSERT INTO safety_events (id, actor_user_id, target_user_id, event_type, conversation_id, "
                    "reason_code, reason_text, created_at) VALUES (?, ?, NULL, ?, ?, NULL, NULL, ?)",
                    (db.new_id("ev"), uid, action, cid, now),
                )
        return public_json({"conversation_id": cid, "state": target, "changed": bool(changed)})


async def hide_conversation(request: Request) -> JSONResponse:
    return await _visibility_action(request, "hide")


async def restore_conversation(request: Request) -> JSONResponse:
    return await _visibility_action(request, "restore")


async def end_conversation(request: Request) -> JSONResponse:
    data = await read_json(request, required=False)
    mode = data.get("mode")
    if mode is not None and mode not in ("closed", "notify"):
        raise ApiError(422, "validation_error", "mode 只能是 closed（彻底不接收）或 notify（未读提醒）")
    return await _visibility_action(request, "end", end_mode=mode)


async def set_end_mode(request: Request) -> JSONResponse:
    data = await read_json(request)
    mode = data.get("mode")
    if mode not in ("closed", "notify"):
        raise ApiError(422, "validation_error", "mode 只能是 closed（彻底不接收）或 notify（未读提醒）")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        cid = conv["id"]
        uid = user["id"]
        row = services.participant_row(conn, cid, uid)
        if row is None or row["state"] != "ended":
            raise ApiError(409, "invalid_state_transition", "只有已结束的会话可以修改结束后的消息设置")
        last_seq = int(
            conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS m FROM messages WHERE conversation_id = ?", (cid,)
            ).fetchone()["m"]
            or 0
        )
        with conn:
            conn.execute(
                "UPDATE conversation_participants SET end_mode = ?, last_read_seq = ? "
                "WHERE conversation_id = ? AND user_id = ?",
                (mode, last_seq, cid, uid),
            )
        return public_json({"conversation_id": cid, "end_mode": mode})


async def mark_conversation_read(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        user = require_user(request, conn)
        conv = require_participant(conn, request, user)
        cid = conv["id"]
        uid = user["id"]
        last_seq = int(
            conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS m FROM messages WHERE conversation_id = ?", (cid,)
            ).fetchone()["m"]
            or 0
        )
        with conn:
            conn.execute(
                "UPDATE conversation_participants SET last_read_seq = ? WHERE conversation_id = ? AND user_id = ?",
                (last_seq, cid, uid),
            )
        return public_json({"conversation_id": cid, "unread": 0})


async def block_user(request: Request) -> JSONResponse:
    data = await read_json(request)
    target = data.get("target_user_id")
    if not isinstance(target, str) or not target.strip():
        raise ApiError(422, "validation_error", "target_user_id 不能为空")
    target = target.strip()
    with open_conn(request) as conn:
        user = require_user(request, conn)
        uid = user["id"]
        if target == uid:
            raise ApiError(422, "validation_error", "不能屏蔽自己")
        if services.get_user(conn, target) is None:
            raise ApiError(404, "user_not_found", "用户不存在")
        existing = conn.execute(
            "SELECT 1 FROM safety_events WHERE event_type = 'block' AND actor_user_id = ? AND target_user_id = ?",
            (uid, target),
        ).fetchone()
        if existing is None:
            now = db.logical_now(conn)
            with conn:
                conn.execute(
                    "INSERT INTO safety_events (id, actor_user_id, target_user_id, event_type, conversation_id, "
                    "reason_code, reason_text, created_at) VALUES (?, ?, ?, 'block', NULL, 'block', NULL, ?)",
                    (db.new_id("ev"), uid, target, now),
                )
    return public_json({"blocked": True})


async def report_user(request: Request) -> JSONResponse:
    data = await read_json(request)
    target = data.get("target_user_id")
    if not isinstance(target, str) or not target.strip():
        raise ApiError(422, "validation_error", "target_user_id 不能为空")
    target = target.strip()
    reason_code = data.get("reason_code")
    if reason_code not in REASON_CODES:
        raise ApiError(422, "validation_error", "reason_code 不合法")
    reason_text = data.get("reason_text")
    if reason_text is not None:
        if not isinstance(reason_text, str) or len(reason_text) > 2000:
            raise ApiError(422, "validation_error", "reason_text 格式不正确（最多 2000 字）")
    conversation_id = data.get("conversation_id")
    if conversation_id is not None and not isinstance(conversation_id, str):
        raise ApiError(422, "validation_error", "conversation_id 格式不正确")
    with open_conn(request) as conn:
        user = require_user(request, conn)
        uid = user["id"]
        if target == uid:
            raise ApiError(422, "validation_error", "不能举报自己")
        if services.get_user(conn, target) is None:
            raise ApiError(404, "user_not_found", "用户不存在")
        now = db.logical_now(conn)
        with conn:
            conn.execute(
                "INSERT INTO safety_events (id, actor_user_id, target_user_id, event_type, conversation_id, "
                "reason_code, reason_text, created_at) VALUES (?, ?, ?, 'report', ?, ?, ?, ?)",
                (db.new_id("ev"), uid, target, conversation_id or None, reason_code, reason_text, now),
            )
    return public_json({"reported": True})


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

async def admin_state(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        require_admin(request, conn)
        return admin_json(services.admin_state(conn))


async def admin_time_travel(request: Request) -> JSONResponse:
    data = await read_json(request)
    target = parse_date_str(data.get("date"), "date")
    with open_conn(request) as conn:
        require_admin(request, conn)
        with conn:
            db.set_setting(conn, "logical_date", target.isoformat())
    return admin_json({"logical_date": target.isoformat()})


async def admin_set_ai_harem_mode(request: Request) -> JSONResponse:
    data = await read_json(request)
    enabled = data.get("enabled")
    if not isinstance(enabled, bool):
        raise ApiError(422, "validation_error", "enabled 必须是布尔值")
    with open_conn(request) as conn:
        require_admin(request, conn)
        ai.set_harem_mode(conn, enabled)
    return admin_json({"ai_harem_mode": enabled})


async def admin_settlement(request: Request) -> JSONResponse:
    data = await read_json(request, required=False)
    with open_conn(request) as conn:
        require_admin(request, conn)
        raw_day = data.get("day")
        day = parse_date_str(raw_day, "day") if raw_day not in (None, "") else db.logical_date(conn)
        result = services.run_settlement(conn, day, trigger_source="admin")
        return admin_json({"job": result["job"]})


async def admin_jobs(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        require_admin(request, conn)
        return admin_json(services.get_jobs(conn, 50))


async def admin_reset(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        require_admin(request, conn)
        seed.reset_database(conn)
    try:
        ai.reset_files()
    except Exception:  # noqa: BLE001 - reset must still succeed
        logger.exception("reset AI runtime files failed")
    response = admin_json({"ok": True})
    response.delete_cookie(COOKIE_NAME, path="/")
    return response


async def admin_export(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        require_admin(request, conn)
        return admin_json(services.admin_export(conn))


# ---------------------------------------------------------------------------
# Admin lab (docs/v1/LAB.md) — admin-only debug views; internal values allowed
# ---------------------------------------------------------------------------

async def admin_lab_meta(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        require_admin(request, conn)
        return admin_json(lab.lab_meta(conn))


async def admin_lab_users(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        require_admin(request, conn)
        return admin_json(lab.lab_users(conn))


async def admin_lab_profile(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        require_admin(request, conn)
        return admin_json(lab.lab_profile(conn, request.path_params.get("user_id", "")))


async def admin_lab_recommendations(request: Request) -> JSONResponse:
    viewer = request.query_params.get("viewer")
    with open_conn(request) as conn:
        require_admin(request, conn)
        if not isinstance(viewer, str) or not viewer.strip():
            raise ApiError(422, "validation_error", "viewer 不能为空")
        return admin_json(lab.lab_recommendations(conn, viewer.strip()))


async def admin_lab_conversations(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        require_admin(request, conn)
        return admin_json(lab.lab_conversations(conn))


async def admin_lab_conversation(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        require_admin(request, conn)
        return admin_json(
            lab.lab_conversation(conn, request.path_params.get("conversation_id", ""))
        )


async def admin_lab_extract(request: Request) -> JSONResponse:
    with open_conn(request) as conn:
        require_admin(request, conn)
        data = await read_json(request)
        cid = data.get("conversation_id")
        if not isinstance(cid, str) or not cid.strip():
            raise ApiError(422, "validation_error", "conversation_id 不能为空")
        # day is optional (None/omitted -> logical_date); an explicit empty or
        # malformed value is a validation error (422), not a silent default.
        raw_day = data.get("day")
        day = parse_date_str(raw_day, "day") if raw_day is not None else db.logical_date(conn)
        return admin_json(lab.lab_extract(conn, cid.strip(), day))


# ---------------------------------------------------------------------------
# Static hosting / catch-all
# ---------------------------------------------------------------------------

async def api_not_found(request: Request) -> JSONResponse:
    raise ApiError(404, "not_found", "接口不存在")


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


# Explicit media types for static assets. Do not rely solely on
# mimetypes.guess_type(): on some Windows hosts the registry maps ``.js`` to
# ``text/plain``, which makes browsers/tests reject the asset MIME.
STATIC_MEDIA_TYPES = {
    ".js": "application/javascript",
    ".mjs": "application/javascript",
    ".css": "text/css",
    ".html": "text/html",
    ".htm": "text/html",
    ".json": "application/json",
    ".map": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".txt": "text/plain",
}


async def static_files(request: Request) -> Response:
    web_root = Path(request.app.state.web_dir)
    raw_path = request.path_params.get("path", "") or ""
    rel = unquote(raw_path).lstrip("/")
    no_cache = {"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"}
    if rel:
        candidate = (web_root / rel).resolve()
        if _is_within(candidate, web_root) and candidate.is_file():
            return FileResponse(
                candidate,
                media_type=STATIC_MEDIA_TYPES.get(candidate.suffix.lower()),
                headers=no_cache,
            )
    index = web_root / "index.html"
    if index.is_file():
        return FileResponse(index, media_type="text/html; charset=utf-8", headers=no_cache)
    raise ApiError(404, "web_not_found", "前端尚未就绪（缺少 v1/web/index.html）")


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

ALL_METHODS = ["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"]

ROUTES = [
    # auth / demo
    Route("/api/auth/register", register, methods=["POST"]),
    Route("/api/auth/login", login, methods=["POST"]),
    Route("/api/auth/demo", demo_login, methods=["POST"]),
    Route("/api/auth/logout", logout, methods=["POST"]),
    Route("/api/demo/users", demo_users, methods=["GET"]),
    Route("/api/avatars/{user_id}", avatar, methods=["GET"]),
    # me
    Route("/api/me", get_me, methods=["GET"]),
    Route("/api/me/relationship-expectation", get_relationship_expectation, methods=["GET"]),
    Route("/api/me/relationship-expectation", put_relationship_expectation, methods=["PUT"]),
    Route("/api/me/matching-preference", get_matching_preference, methods=["GET"]),
    Route("/api/me/matching-preference", put_matching_preference, methods=["PUT"]),
    Route("/api/me/matching-enabled", put_matching_enabled, methods=["PUT"]),
    Route("/api/me/ai/enable", enable_ai_simulation, methods=["POST"]),
    Route("/api/me/ai/disable", disable_ai_simulation, methods=["POST"]),
    Route("/api/me/ai/role-card", select_ai_role_card, methods=["PUT"]),
    Route("/api/me/ai/role-cards", add_ai_role_card, methods=["POST"]),
    Route("/api/me/ai/role-cards/{card_id}", delete_ai_role_card, methods=["DELETE"]),
    Route("/api/me/ai/memory", export_ai_memory, methods=["GET"]),
    Route("/api/me/ai/memory/import", import_ai_memory, methods=["POST"]),
    Route("/api/me/ai/memory/clear", clear_ai_memory, methods=["POST"]),
    Route("/api/me/blocks", my_blocks, methods=["GET"]),
    # questions
    Route("/api/questions", get_questions, methods=["GET"]),
    Route("/api/questions/answers", submit_answers, methods=["POST"]),
    # recommendations
    Route("/api/recommendations", list_recommendations, methods=["GET"]),
    Route("/api/recommendations/{candidate_id}", recommendation_detail, methods=["GET"]),
    # conversations
    Route("/api/conversations", create_conversation, methods=["POST"]),
    Route("/api/conversations", list_conversations, methods=["GET"]),
    Route("/api/conversations/{conversation_id}", get_conversation, methods=["GET"]),
    Route("/api/conversations/{conversation_id}/messages", get_messages, methods=["GET"]),
    Route("/api/conversations/{conversation_id}/messages", post_message, methods=["POST"]),
    Route("/api/conversations/{conversation_id}/match-consent", put_consent, methods=["PUT"]),
    Route("/api/conversations/{conversation_id}/match-consent", delete_consent, methods=["DELETE"]),
    Route("/api/conversations/{conversation_id}/topics", get_topics, methods=["GET"]),
    Route("/api/conversations/{conversation_id}/friend-request", request_friend, methods=["POST"]),
    Route("/api/conversations/{conversation_id}/friend-request/cancel", cancel_friend_request, methods=["POST"]),
    Route("/api/conversations/{conversation_id}/friend", unfriend, methods=["DELETE"]),
    Route("/api/conversations/{conversation_id}/hide", hide_conversation, methods=["POST"]),
    Route("/api/conversations/{conversation_id}/restore", restore_conversation, methods=["POST"]),
    Route("/api/conversations/{conversation_id}/end", end_conversation, methods=["POST"]),
    Route("/api/conversations/{conversation_id}/end-mode", set_end_mode, methods=["PUT"]),
    Route("/api/conversations/{conversation_id}/read", mark_conversation_read, methods=["POST"]),
    Route("/api/contacts", list_contacts, methods=["GET"]),
    # friend requests
    Route("/api/friend-requests/{friend_request_id}/accept", accept_friend_request, methods=["POST"]),
    Route("/api/friend-requests/{friend_request_id}/decline", decline_friend_request, methods=["POST"]),
    # safety
    Route("/api/blocks", block_user, methods=["POST"]),
    Route("/api/reports", report_user, methods=["POST"]),
    # admin
    Route("/api/admin/state", admin_state, methods=["GET"]),
    Route("/api/admin/time-travel", admin_time_travel, methods=["POST"]),
    Route("/api/admin/ai-harem-mode", admin_set_ai_harem_mode, methods=["POST"]),
    Route("/api/admin/settlement", admin_settlement, methods=["POST"]),
    Route("/api/admin/jobs", admin_jobs, methods=["GET"]),
    Route("/api/admin/reset", admin_reset, methods=["POST"]),
    Route("/api/admin/export", admin_export, methods=["GET"]),
    # admin lab (docs/v1/LAB.md) — admin-only, internal debug values allowed
    Route("/api/admin/lab/meta", admin_lab_meta, methods=["GET"]),
    Route("/api/admin/lab/users", admin_lab_users, methods=["GET"]),
    Route("/api/admin/lab/profile/{user_id}", admin_lab_profile, methods=["GET"]),
    Route("/api/admin/lab/recommendations", admin_lab_recommendations, methods=["GET"]),
    Route("/api/admin/lab/conversations", admin_lab_conversations, methods=["GET"]),
    Route("/api/admin/lab/conversation/{conversation_id}", admin_lab_conversation, methods=["GET"]),
    Route("/api/admin/lab/extract", admin_lab_extract, methods=["POST"]),
    # /api/* must never fall back to the SPA
    Route("/api/{rest:path}", api_not_found, methods=ALL_METHODS),
    # static SPA (v1/web at site root)
    Route("/{path:path}", static_files, methods=["GET", "HEAD"]),
]


def create_app(*, db_path: Optional[str | Path] = None, seed_on_start: Optional[bool] = None) -> Starlette:
    """Build the Starlette app; initialise schema + seed idempotently on each call."""
    resolved_db = Path(db_path) if db_path is not None else db.resolve_db_path()
    if seed_on_start is None:
        seed_on_start = os.environ.get("PI_LOVE_SEED_ON_START", "1").strip() != "0"

    db.ensure_schema(resolved_db)
    conn = db.connect(resolved_db)
    try:
        db.ensure_initial_settings(conn)
        seed.ensure_seeded(conn, seed_on_start=bool(seed_on_start))
        ai.cleanup_parenthetical_messages(conn)
    finally:
        conn.close()

    app = Starlette(debug=False, routes=ROUTES)
    app.state.db_path = resolved_db
    app.state.web_dir = WEB_DIR
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(LabError, lab_error_handler)
    app.add_exception_handler(EngineUnavailable, engine_unavailable_handler)
    app.add_exception_handler(StarletteHTTPException, generic_error_handler)
    app.add_exception_handler(Exception, generic_error_handler)
    return app
