"""Password hashing, session tokens and SVG avatars (stdlib only)."""
from __future__ import annotations

import hashlib
import hmac
import html
import secrets

PBKDF2_ITERATIONS = 60_000
COOKIE_NAME = "pilove_session"
COOKIE_MAX_AGE = 60 * 60 * 24 * 30  # 30 days (local demo)


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt_bytes = bytes.fromhex(salt) if salt else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, PBKDF2_ITERATIONS)
    return dk.hex(), salt_bytes.hex()


def verify_password(password: str, password_hash: str, salt: str) -> bool:
    try:
        expected = bytes.fromhex(password_hash)
        salt_bytes = bytes.fromhex(salt)
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, PBKDF2_ITERATIONS)
    return hmac.compare_digest(dk, expected)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def avatar_url(user_id: str) -> str:
    return f"/api/avatars/{user_id}"


def avatar_color_for(seed: str) -> str:
    palette = [
        "#7c9cc4", "#b58ac2", "#84b49a", "#d49a7c", "#c2a76f",
        "#73aab0", "#c4879a", "#8f9fd0", "#a4b47c", "#c18f8f",
    ]
    idx = int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16) % len(palette)
    return palette[idx]


def avatar_svg(display_name: str, color: str) -> str:
    name = (display_name or "").strip()
    initial = name[0] if name else "?"
    initial = html.escape(initial, quote=True)
    safe_color = color if (isinstance(color, str) and color.startswith("#") and len(color) in (4, 7)) else "#7c9cc4"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 96 96" role="img" '
        f'aria-label="{initial}">'
        f'<circle cx="48" cy="48" r="48" fill="{safe_color}"/>'
        f'<text x="48" y="62" font-size="40" text-anchor="middle" fill="#ffffff" '
        'font-family="PingFang SC, Microsoft YaHei, Noto Sans CJK SC, sans-serif">'
        f"{initial}</text>"
        "</svg>"
    )
