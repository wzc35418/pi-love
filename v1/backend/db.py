"""SQLite storage helpers for the pi-love v1 backend.

Constraints (docs/v1/CONTRACT.md):
- stdlib ``sqlite3`` only; no SQLAlchemy / Postgres / Docker.
- datetimes are stored as naive local ISO strings ``YYYY-MM-DDTHH:MM:SS`` and
  compared lexicographically.  "Now" = logical_date + current local clock.
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = REPO_ROOT / "v1" / "data" / "v1.sqlite3"

# Children before parents (used by reset).
ORDERED_TABLES = [
    "ai_role_cards",
    "ai_settings",
    "sessions",
    "safety_events",
    "jobs",
    "conversation_dynamics",
    "conversation_daily_features",
    "friend_links",
    "messages",
    "match_consents",
    "conversation_participants",
    "conversations",
    "user_matching_preferences",
    "user_expectations",
    "user_profiles",
    "question_answers",
    "users",
    "settings",
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    display_name  TEXT NOT NULL,
    email         TEXT UNIQUE,
    password_hash TEXT NOT NULL,
    salt          TEXT NOT NULL,
    is_admin      INTEGER NOT NULL DEFAULT 0,
    is_seed       INTEGER NOT NULL DEFAULT 0,
    avatar_color  TEXT NOT NULL DEFAULT '#7c9cc4',
    tagline       TEXT NOT NULL DEFAULT '',
    match_enabled INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_settings (
    user_id    TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    api_key    TEXT NOT NULL,
    enabled    INTEGER NOT NULL DEFAULT 0,
    status     TEXT NOT NULL DEFAULT 'connected',
    role_card_id TEXT,
    relation_mode TEXT NOT NULL DEFAULT 'default',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_role_cards (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    personality TEXT NOT NULL DEFAULT '',
    scenario    TEXT NOT NULL DEFAULT '',
    first_mes   TEXT NOT NULL DEFAULT '',
    mes_example TEXT NOT NULL DEFAULT '',
    system_prompt TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS question_answers (
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    question_id TEXT NOT NULL,
    raw_json    TEXT NOT NULL,
    is_skipped  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    PRIMARY KEY (user_id, question_id)
);

CREATE TABLE IF NOT EXISTS user_profiles (
    user_id    TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    data_json  TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_expectations (
    user_id    TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    mode       TEXT NOT NULL DEFAULT 'open' CHECK (mode IN ('open', 'friend_only', 'romance_only')),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_matching_preferences (
    user_id           TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    stated_similarity REAL NOT NULL DEFAULT 0.5 CHECK (stated_similarity >= 0 AND stated_similarity <= 1),
    updated_at        TEXT
);

CREATE TABLE IF NOT EXISTS conversations (
    id               TEXT PRIMARY KEY,
    user_low_id      TEXT NOT NULL REFERENCES users(id),
    user_high_id     TEXT NOT NULL REFERENCES users(id),
    created_at       TEXT NOT NULL,
    next_message_seq INTEGER NOT NULL DEFAULT 0,
    UNIQUE (user_low_id, user_high_id)
);

CREATE TABLE IF NOT EXISTS conversation_participants (
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    user_id         TEXT NOT NULL REFERENCES users(id),
    state           TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'hidden', 'ended')),
    end_mode        TEXT CHECK (end_mode IN ('closed', 'notify')),
    ended_at        TEXT,
    last_read_seq   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (conversation_id, user_id)
);

CREATE TABLE IF NOT EXISTS match_consents (
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    user_id         TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('granted', 'revoked')),
    granted_at      TEXT,
    revoked_at      TEXT,
    PRIMARY KEY (conversation_id, user_id)
);

CREATE TABLE IF NOT EXISTS messages (
    id                TEXT PRIMARY KEY,
    conversation_id   TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    sender_id         TEXT NOT NULL,
    seq               INTEGER NOT NULL,
    body              TEXT NOT NULL,
    client_message_id TEXT,
    created_at        TEXT NOT NULL,
    UNIQUE (conversation_id, seq),
    UNIQUE (conversation_id, sender_id, client_message_id)
);

CREATE TABLE IF NOT EXISTS friend_links (
    id             TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL UNIQUE REFERENCES conversations(id) ON DELETE CASCADE,
    requester_id   TEXT NOT NULL,
    addressee_id   TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('pending', 'accepted', 'declined')),
    created_at     TEXT NOT NULL,
    accepted_at    TEXT,
    declined_at    TEXT
);

CREATE TABLE IF NOT EXISTS conversation_daily_features (
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    feature_date    TEXT NOT NULL,
    data_json       TEXT NOT NULL,
    status          TEXT,
    extraction_ok   INTEGER NOT NULL DEFAULT 0,
    message_count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (conversation_id, feature_date)
);

CREATE TABLE IF NOT EXISTS conversation_dynamics (
    conversation_id  TEXT PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
    data_json        TEXT NOT NULL,
    presence         REAL,
    opacity          REAL,
    order_key        REAL,
    is_frozen        INTEGER NOT NULL DEFAULT 0,
    frozen_at        TEXT,
    computed_for_date TEXT,
    updated_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id             TEXT PRIMARY KEY,
    job_type       TEXT NOT NULL DEFAULT 'daily_settlement',
    day            TEXT NOT NULL,
    status         TEXT NOT NULL,
    stats_json     TEXT NOT NULL,
    trigger_source TEXT NOT NULL DEFAULT 'admin',
    created_at     TEXT NOT NULL,
    finished_at    TEXT
);

CREATE TABLE IF NOT EXISTS safety_events (
    id            TEXT PRIMARY KEY,
    actor_user_id TEXT NOT NULL,
    target_user_id TEXT,
    event_type    TEXT NOT NULL CHECK (event_type IN ('block', 'report', 'hide', 'end', 'restore')),
    conversation_id TEXT,
    reason_code   TEXT,
    reason_text   TEXT,
    created_at    TEXT NOT NULL
);
"""


def resolve_db_path() -> Path:
    raw = os.environ.get("PI_LOVE_DB_PATH", "").strip()
    if raw:
        return Path(raw)
    return DEFAULT_DB_PATH


def connect(db_path: Optional[Path | str] = None) -> sqlite3.Connection:
    """Open a new SQLite connection (per-request; cheap for local v1)."""
    path = Path(db_path) if db_path else resolve_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def ensure_schema(db_path: Optional[Path | str] = None) -> Path:
    path = Path(db_path) if db_path else resolve_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA_SQL)
        # Lightweight migration for existing v1 databases: account-level
        # matching switch defaults to ON (can be turned off by the user).
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "match_enabled" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN match_enabled INTEGER NOT NULL DEFAULT 1")
        participant_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(conversation_participants)").fetchall()
        }
        if "end_mode" not in participant_columns:
            conn.execute("ALTER TABLE conversation_participants ADD COLUMN end_mode TEXT")
        if "ended_at" not in participant_columns:
            conn.execute("ALTER TABLE conversation_participants ADD COLUMN ended_at TEXT")
        if "last_read_seq" not in participant_columns:
            conn.execute(
                "ALTER TABLE conversation_participants ADD COLUMN last_read_seq INTEGER NOT NULL DEFAULT 0"
            )
        ai_columns = {row["name"] for row in conn.execute("PRAGMA table_info(ai_settings)").fetchall()}
        if "role_card_id" not in ai_columns:
            conn.execute("ALTER TABLE ai_settings ADD COLUMN role_card_id TEXT")
        if "relation_mode" not in ai_columns:
            conn.execute("ALTER TABLE ai_settings ADD COLUMN relation_mode TEXT NOT NULL DEFAULT 'default'")
        conn.commit()
    finally:
        conn.close()
    return path


# ---------------------------------------------------------------------------
# Settings / logical time
# ---------------------------------------------------------------------------

def get_setting(conn: sqlite3.Connection, key: str, default: Optional[str] = None) -> Optional[str]:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return default
    return row["value"]


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def real_today() -> date:
    return date.today()


def ensure_initial_settings(conn: sqlite3.Connection, *, reset_logical_date: bool = False) -> None:
    """Make sure logical_date exists (default = actual today)."""
    existing = get_setting(conn, "logical_date")
    if existing is None or reset_logical_date:
        set_setting(conn, "logical_date", real_today().isoformat())
        conn.commit()


def logical_date(conn: sqlite3.Connection) -> date:
    raw = get_setting(conn, "logical_date")
    if not raw:
        d = real_today()
        set_setting(conn, "logical_date", d.isoformat())
        conn.commit()
        return d
    try:
        return date.fromisoformat(raw)
    except ValueError:
        d = real_today()
        set_setting(conn, "logical_date", d.isoformat())
        conn.commit()
        return d


def logical_date_str(conn: sqlite3.Connection) -> str:
    return logical_date(conn).isoformat()


def logical_now(conn: sqlite3.Connection) -> str:
    """Naive local timestamp: logical_date + current local clock."""
    return f"{logical_date_str(conn)}T{datetime.now().strftime('%H:%M:%S')}"


def logical_now_dt(conn: sqlite3.Connection) -> datetime:
    return datetime.fromisoformat(logical_now(conn))


def at(day: date, hhmmss: str) -> str:
    return f"{day.isoformat()}T{hhmmss}"


def day_offset(base: date, offset: int, hhmmss: str = "00:00:00") -> str:
    return f"{(base + timedelta(days=offset)).isoformat()}T{hhmmss}"


# ---------------------------------------------------------------------------
# Misc helpers
# ---------------------------------------------------------------------------

def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def json_dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def json_load(raw: Optional[str], default: Any = None) -> Any:
    if raw is None or raw == "":
        return default
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return default


def clear_all(conn: sqlite3.Connection) -> None:
    """Delete every row (used by POST /api/admin/reset)."""
    for table in ORDERED_TABLES:
        conn.execute(f"DELETE FROM {table}")
    conn.commit()
