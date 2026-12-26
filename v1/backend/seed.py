"""Seed / reset demo data for pi-love v1 (docs/v1/CONTRACT.md §7.1).

10 demo accounts (all admin, password ``pilove-demo-2026``), all with completed
questionnaire profiles built through ``v1.engine``; four seeded conversations
around ``lin``; one initial settlement is run for the logical date.
"""
from __future__ import annotations

import logging
import sqlite3
from datetime import date
from typing import Any, Optional

from . import db
from . import engine_bridge as engine
from . import services
from .security import hash_password

logger = logging.getLogger("pi_love.v1.backend")

SEED_PASSWORD = "pilove-demo-2026"
SEED_SALT = "70696c6f76652d64656d6f"  # fixed salt for local demo accounts

# (user_id, display_name, tagline, avatar_color)
SEED_USERS: list[tuple[str, str, str, str]] = [
    ("lin", "林夏", "喜欢音乐和旅行，也愿意认真倾听。", "#7c9cc4"),
    ("zhou", "周屿", "把厨房和电影当作放松方式的人。", "#84b49a"),
    ("su", "苏小满", "慢热但真诚，喜欢在书里待一会儿。", "#b58ac2"),
    ("lu", "陆澈", "在补老电影，也喜欢到处走走。", "#d49a7c"),
    ("xu", "许青禾", "看展、听歌、周末散步。", "#73aab0"),
    ("gu", "顾青柠", "阅读和音乐是日常的小确幸。", "#c2a76f"),
    ("bai", "白露", "写点东西，也喜欢安静地看一部电影。", "#c4879a"),
    ("wen", "温以宁", "旅行与音乐，喜欢把日子过成小冒险。", "#8f9fd0"),
    ("jiang", "江晚", "户外和电影，热爱热闹也享受独处。", "#a4b47c"),
    ("chen", "陈予安", "写代码也读小说，偶尔打打游戏。", "#c18f8f"),
]
SEED_USER_IDS = [u[0] for u in SEED_USERS]

# Questionnaire answers (Q01–Q11).  Q11 (open text) is stored in the answer
# table but never passed to the algorithm layer.
SEED_ANSWERS: dict[str, dict[str, Any]] = {
    "lin": {
        "Q01": 7, "Q02": 6, "Q03": 0.8, "Q04": 0.7, "Q05": 0.6,
        "Q06": ["interests.outdoors", "interests.reading", "interests.music", "interests.travel"],
        "Q07": ["interests.reading", "interests.travel"],
        "Q08": 6, "Q09": 0.7, "Q10": 0.4,
    },
    "zhou": {
        "Q01": 5, "Q02": 5, "Q03": 0.65, "Q04": 0.4, "Q05": 0.4,
        "Q06": ["interests.cooking", "interests.film", "interests.music", "interests.pets"],
        "Q07": ["interests.cooking", "interests.music"],
        "Q08": 2, "Q09": 0.3, "Q10": 0.8,
    },
    "su": {
        "Q01": 6, "Q02": 5, "Q03": 0.7, "Q04": 0.6, "Q05": 0.5,
        "Q06": ["interests.reading", "interests.music", "interests.cooking", "interests.pets"],
        "Q07": ["interests.reading", "interests.cooking"],
        "Q08": 5, "Q09": 0.5, "Q10": 0.4,
    },
    "lu": {
        "Q01": 5, "Q02": 6, "Q03": 0.55, "Q04": 0.5, "Q05": 0.6,
        "Q06": ["interests.travel", "interests.film", "interests.music", "interests.learning"],
        "Q07": ["interests.travel", "interests.learning"],
        "Q08": 5, "Q09": 0.65, "Q10": 0.5,
        "Q11": "最近在补一部老电影，也在计划下一次短途旅行。",
    },
    "xu": {
        "Q01": 6, "Q02": 5, "Q03": 0.65, "Q04": 0.55, "Q05": 0.5,
        "Q06": ["interests.reading", "interests.music", "interests.outdoors", "interests.art"],
        "Q07": ["interests.reading", "interests.music"],
        "Q08": 5, "Q09": 0.6, "Q10": 0.45,
    },
    "gu": {
        "Q01": 6, "Q02": 6, "Q03": 0.7, "Q04": 0.5, "Q05": 0.5,
        "Q06": ["interests.music", "interests.reading", "interests.art", "interests.film"],
        "Q07": ["interests.music", "interests.reading"],
        "Q08": 5, "Q09": 0.5, "Q10": 0.5,
        "Q11": "最近在循环一张老爵士唱片。",
    },
    "bai": {
        "Q01": 6, "Q02": 7, "Q03": 0.75, "Q04": 0.6, "Q05": 0.7,
        "Q06": ["interests.reading", "interests.writing", "interests.film", "interests.pets"],
        "Q07": ["interests.reading", "interests.film"],
        "Q08": 4, "Q09": 0.6, "Q10": 0.35,
    },
    "wen": {
        "Q01": 7, "Q02": 5, "Q03": 0.85, "Q04": 0.75, "Q05": 0.55,
        "Q06": ["interests.music", "interests.travel", "interests.cooking", "interests.learning"],
        "Q07": ["interests.travel", "interests.music"],
        "Q08": 5, "Q09": 0.8, "Q10": 0.5,
    },
    "jiang": {
        "Q01": 5, "Q02": 6, "Q03": 0.6, "Q04": 0.4, "Q05": 0.65,
        "Q06": ["interests.outdoors", "interests.film", "interests.music", "interests.pets"],
        "Q07": ["interests.film", "interests.music"],
        "Q08": 7, "Q09": 0.3, "Q10": 0.3,
    },
    "chen": {
        "Q01": 6, "Q02": 6, "Q03": 0.45, "Q04": 0.6, "Q05": 0.75,
        "Q06": ["interests.reading", "interests.coding", "interests.gaming", "interests.music"],
        "Q07": ["interests.reading", "interests.coding"],
        "Q08": 3, "Q09": 0.55, "Q10": 0.7,
        "Q11": "最近在写一个小工具，也读一点科幻。",
    },
}


def _email(uid: str) -> str:
    return f"{uid}@demo.pilove.local"


# Messages: (day_offset, "HH:MM:SS", sender_id, body)
def _zhou_messages() -> list[tuple[int, str, str, str]]:
    return [
        (-6, "10:05:00", "lin", "早呀，昨天听到一首很喜欢的歌，突然想到你之前推荐的电影。"),
        (-6, "10:22:00", "zhou", "哈哈那部电影的原声也很好听，我晚上发你歌单。"),
        (-6, "19:40:00", "zhou", "歌单发你啦，第三首很适合通勤的时候听。"),
        (-6, "20:05:00", "lin", "谢谢！刚听了一首，旋律好温柔。"),
        (-5, "09:30:00", "lin", "周末你会想去看展还是找家店慢慢吃饭？"),
        (-5, "12:15:00", "zhou", "都可以呀，不过我最近对做饭特别感兴趣，想试着做顿饭。"),
        (-5, "21:10:00", "lin", "那太好了，我可以负责洗碗和认真夸奖。"),
        (-4, "08:50:00", "zhou", "我早上把旅行清单更新了一下，发现我们都喜欢慢一点的行程。"),
        (-4, "13:05:00", "lin", "对，不用赶景点，找个地方坐一下午就很舒服。"),
        (-4, "22:15:00", "zhou", "那下次可以一起找个安静的小城待两天。"),
        (-3, "10:00:00", "lin", "刚整理完这周的照片，发现随手拍的街角最好看。"),
        (-3, "10:40:00", "zhou", "我也有这种感觉，太用力的安排反而记不住。"),
        (-3, "19:20:00", "lin", "你最近看的电影里，有哪部想推荐给我吗？"),
        (-3, "20:10:00", "zhou", "有一部关于夏日小镇的，节奏很慢，结尾很温暖，回头一起看？"),
        (-2, "09:10:00", "zhou", "昨天试了一道新菜，味道居然还不错。"),
        (-2, "12:30:00", "lin", "好厉害，什么时候可以远程验收一下。"),
        (-2, "18:45:00", "zhou", "下次拍照片给你看，虽然卖相一般。"),
        (-1, "08:40:00", "lin", "今天天气很好，早上出去走了一圈，想到很多小事。"),
        (-1, "09:15:00", "zhou", "这种天气最适合散步了，晚上有空再聊。"),
        (-1, "20:30:00", "lin", "好呀，今晚想听你说说那部夏日小镇的结尾。"),
        (-1, "21:05:00", "zhou", "结尾留白挺多的，不过看完心里很安静。"),
    ]


def _su_messages() -> list[tuple[int, str, str, str]]:
    return [
        (-5, "10:00:00", "lin", "嗨，看到你也喜欢阅读，最近在读什么？"),
        (-5, "10:25:00", "su", "在重读一本旧书，挺适合慢慢看的。"),
    ]


def _lu_messages() -> list[tuple[int, str, str, str]]:
    return [
        (-3, "12:00:00", "lin", "你好呀，看到你也喜欢电影，最近在补什么？"),
        (-3, "12:20:00", "lu", "是呀，最近在补一部老电影，节奏很舒服。"),
    ]


def _xu_messages() -> list[tuple[int, str, str, str]]:
    return [
        (-3, "09:20:00", "lin", "周末要不要一起去看那个摄影展？"),
        (-3, "10:00:00", "xu", "好呀，我也想去看，听说布置得很安静。"),
        (-2, "11:00:00", "xu", "我查了下时间，周六下午人应该少一点。"),
        (-2, "11:30:00", "lin", "好，那就周六下午，我在门口等你。"),
        (-1, "19:00:00", "lin", "看完展可以顺便喝杯咖啡。"),
        (-1, "19:20:00", "xu", "好，我知道附近有一家很安静的店。"),
    ]


def _insert_conversation(
    conn: sqlite3.Connection,
    *,
    cid: str,
    user_a: str,
    user_b: str,
    created_at: str,
    messages: list[tuple[int, str, str, str]],
    today: date,
    consents: dict[str, Optional[tuple[int, str]]],
    friend: Optional[dict] = None,
) -> None:
    low, high = sorted([user_a, user_b])
    conn.execute(
        "INSERT INTO conversations (id, user_low_id, user_high_id, created_at, next_message_seq) "
        "VALUES (?, ?, ?, ?, ?)",
        (cid, low, high, created_at, len(messages)),
    )
    for uid in (low, high):
        conn.execute(
            "INSERT INTO conversation_participants (conversation_id, user_id, state) VALUES (?, ?, 'active')",
            (cid, uid),
        )
    for seq, (offset, hhmmss, sender, body) in enumerate(messages, start=1):
        created = db.day_offset(today, offset, hhmmss)
        conn.execute(
            "INSERT INTO messages (id, conversation_id, sender_id, seq, body, client_message_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, NULL, ?)",
            (f"m_{cid}_{seq:02d}", cid, sender, seq, body, created),
        )
    for uid, spec in consents.items():
        if spec is None:
            continue
        offset, hhmmss = spec
        conn.execute(
            "INSERT INTO match_consents (conversation_id, user_id, status, granted_at, revoked_at) "
            "VALUES (?, ?, 'granted', ?, NULL)",
            (cid, uid, db.day_offset(today, offset, hhmmss)),
        )
    if friend is not None:
        conn.execute(
            "INSERT INTO friend_links (id, conversation_id, requester_id, addressee_id, status, created_at, accepted_at, declined_at) "
            "VALUES (?, ?, ?, ?, 'accepted', ?, ?, NULL)",
            (
                friend["id"],
                cid,
                friend["requester_id"],
                friend["addressee_id"],
                friend["created_at"],
                friend["accepted_at"],
            ),
        )


def seed_database(conn: sqlite3.Connection, *, trigger_source: str = "seed") -> dict:
    """Populate an empty database with the CONTRACT §7.1 seed and run one settlement.

    The caller must have cleared the tables (or be on a fresh DB).
    """
    today = db.real_today()
    db.set_setting(conn, "logical_date", today.isoformat())
    conn.commit()

    now_iso = db.logical_now(conn)
    seed_created = db.day_offset(today, -10, "09:00:00")
    pw_hash, pw_salt = hash_password(SEED_PASSWORD, SEED_SALT)

    # --- users, answers, profiles ------------------------------------------
    for uid, display_name, tagline, color in SEED_USERS:
        conn.execute(
            "INSERT INTO users (id, display_name, email, password_hash, salt, is_admin, is_seed, "
            "avatar_color, tagline, created_at) VALUES (?, ?, ?, ?, ?, 1, 1, ?, ?, ?)",
            (uid, display_name, _email(uid), pw_hash, pw_salt, color, tagline, seed_created),
        )
        answers = SEED_ANSWERS[uid]
        for qid, value in answers.items():
            conn.execute(
                "INSERT INTO question_answers (user_id, question_id, raw_json, is_skipped, created_at) "
                "VALUES (?, ?, ?, 0, ?)",
                (uid, qid, db.json_dump(value), now_iso),
            )
        try:
            seed_public = engine.question_seed()
        except Exception:  # pragma: no cover - engine missing
            seed_public = []
        open_ids = {q["id"] for q in seed_public if q.get("kind") == "open_text"}
        algo_answers = {k: v for k, v in answers.items() if k not in open_ids and v is not None}
        try:
            profile_data = engine.build_and_serialize_profile(uid, algo_answers, day=today)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"seed: build_and_serialize_profile failed for {uid!r} (v1.engine 未就绪?): {exc!r}"
            ) from exc
        conn.execute(
            "INSERT INTO user_profiles (user_id, data_json, updated_at) VALUES (?, ?, ?)",
            (uid, db.json_dump(profile_data), now_iso),
        )

    # --- conversations / messages / consent / friendship -------------------
    _insert_conversation(
        conn,
        cid="c_lin_zhou",
        user_a="lin",
        user_b="zhou",
        created_at=db.day_offset(today, -8, "09:30:00"),
        messages=_zhou_messages(),
        today=today,
        consents={"lin": (-8, "10:00:00"), "zhou": (-8, "10:00:00")},
    )
    _insert_conversation(
        conn,
        cid="c_lin_su",
        user_a="lin",
        user_b="su",
        created_at=db.day_offset(today, -8, "09:30:00"),
        messages=_su_messages(),
        today=today,
        consents={"lin": (-8, "10:00:00"), "su": (-8, "10:00:00")},
    )
    _insert_conversation(
        conn,
        cid="c_lin_lu",
        user_a="lin",
        user_b="lu",
        created_at=db.day_offset(today, -4, "08:30:00"),
        messages=_lu_messages(),
        today=today,
        consents={"lin": (-4, "09:00:00"), "lu": None},
    )
    _insert_conversation(
        conn,
        cid="c_lin_xu",
        user_a="lin",
        user_b="xu",
        created_at=db.day_offset(today, -8, "09:30:00"),
        messages=_xu_messages(),
        today=today,
        consents={"lin": (-8, "10:00:00"), "xu": (-8, "10:00:00")},
        friend={
            "id": "fr_lin_xu",
            "requester_id": "lin",
            "addressee_id": "xu",
            "created_at": db.day_offset(today, -8, "09:35:00"),
            "accepted_at": db.day_offset(today, -7, "09:00:00"),
        },
    )
    conn.commit()

    # --- initial settlement for the logical date ---------------------------
    settlement = services.run_settlement(conn, today, trigger_source=trigger_source)

    seeded_at = db.logical_now(conn)
    db.set_setting(conn, "seeded_at", seeded_at)
    conn.commit()
    return {
        "seed_users": len(SEED_USERS),
        "seeded_at": seeded_at,
        "initial_job": settlement["job"],
    }


def reset_database(conn: sqlite3.Connection) -> dict:
    """Clear every table and re-seed from scratch (POST /api/admin/reset)."""
    db.clear_all(conn)
    db.set_setting(conn, "logical_date", db.real_today().isoformat())
    conn.commit()
    return seed_database(conn, trigger_source="reset")


def ensure_seeded(conn: sqlite3.Connection, *, seed_on_start: bool = True) -> bool:
    """If the DB has no users and seed_on_start is on, seed it.  Idempotent."""
    db.ensure_initial_settings(conn)
    user_count = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
    if user_count > 0:
        if db.get_setting(conn, "seeded_at") is None:
            db.set_setting(conn, "seeded_at", db.logical_now(conn))
            conn.commit()
        return False
    if not seed_on_start:
        return False
    seed_database(conn, trigger_source="seed")
    return True
