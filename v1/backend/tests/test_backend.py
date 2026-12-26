"""Self-tests for the pi-love v1 backend (Starlette TestClient + unittest).

Run from the repository root:

    python -m unittest discover -s v1/backend/tests -t . -v

Uses a private SQLite file under ``.tmp/`` (workspace) and resets the seed
before each test (reset also re-runs the initial settlement, ~0.1s).
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
ALGO_REF = ROOT / "prototype" / "algo_ref"
for _p in (str(ROOT), str(ALGO_REF)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

TMP_DIR = ROOT / ".tmp"
TMP_DIR.mkdir(parents=True, exist_ok=True)
# Unique per process so parallel runs (e.g. QA + self-test) never touch the same SQLite file.
DB_PATH = TMP_DIR / f"backend_selftest_{os.getpid()}.sqlite3"
for _suffix in ("", "-wal", "-shm"):
    try:
        Path(str(DB_PATH) + _suffix).unlink()
    except FileNotFoundError:
        pass

os.environ["PI_LOVE_DB_PATH"] = str(DB_PATH)
os.environ["PI_LOVE_SEED_ON_START"] = "1"
os.environ["PI_LOVE_ENABLE_DEMO_LOGIN"] = "1"

from starlette.testclient import TestClient  # noqa: E402

from v1.backend.app import create_app  # noqa: E402
from v1.backend.security import COOKIE_NAME  # noqa: E402

DEMO_IDS = ("lin", "zhou", "su", "lu", "xu", "gu", "bai", "wen", "jiang", "chen")
DEMO_PASSWORD = "pilove-demo-2026"
CARD_KEYS = {
    "conversation_id", "peer", "state", "end_mode", "peer_end_mode", "can_send", "unread",
    "pinned", "is_friend", "friend_state",
    "friend_request_id", "consent", "dynamics", "last_message",
}
CONSENT_KEYS = {"conversation_id", "my_status", "peer_status", "effective", "effective_since", "frozen"}
DYNAMICS_KEYS = {"presence", "opacity", "state", "computed_for_date"}
LAST_MESSAGE_KEYS = {"id", "seq", "body", "created_at", "sender_id"}
MESSAGE_KEYS = {"id", "seq", "sender_id", "body", "created_at"}
FORBIDDEN_KEYS = {
    "score", "match_score", "total_score", "confidence", "order_key", "rank_key",
    "a7", "l7", "answer", "answers", "likelihood", "likert_value", "dimension_key",
}
OUTCOMES = ("processed", "skipped_no_messages", "skipped_not_effective", "frozen", "failed")


def walk_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from walk_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_keys(v)


def leak_hits(payload) -> set[str]:
    return {k for k in walk_keys(payload) if k.lower() in FORBIDDEN_KEYS}


class BackendSelfTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app(db_path=DB_PATH, seed_on_start=True)
        cls.client = TestClient(cls.app)

    def setUp(self) -> None:
        self.client.cookies.clear()
        r = self.client.post("/api/auth/demo", json={"user_id": "lin"})
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.post("/api/admin/reset")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"ok": True})
        self.client.cookies.clear()
        self.login("lin")

    def tearDown(self) -> None:
        self.client.cookies.clear()

    # -- helpers -----------------------------------------------------------
    def login(self, user_id: str):
        r = self.client.post("/api/auth/demo", json={"user_id": user_id})
        self.assertEqual(r.status_code, 200, r.text)
        return r

    def logout(self):
        r = self.client.post("/api/auth/logout")
        self.assertEqual(r.status_code, 200, r.text)
        self.client.cookies.clear()

    def bear(self) -> dict:
        """Bearer-less smoke: current seeded password login body for lin."""
        return {"email": "lin@demo.pilove.local", "password": DEMO_PASSWORD}

    def assert_clean(self, payload) -> None:
        hits = leak_hits(payload)
        self.assertEqual(hits, set(), f"forbidden public keys leaked: {hits}")

    def admin_state(self) -> dict:
        r = self.client.get("/api/admin/state")
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def card(self, cid: str) -> dict:
        r = self.client.get(f"/api/conversations/{cid}")
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    # -- 1. auth / demo -----------------------------------------------------
    def test_demo_users_public_and_avatars(self) -> None:
        self.client.cookies.clear()
        r = self.client.get("/api/demo/users")
        self.assertEqual(r.status_code, 200)
        users = r.json()
        self.assertEqual([u["id"] for u in users], list(DEMO_IDS))
        for u in users:
            self.assertEqual(set(u.keys()), {"id", "display_name", "avatar_url", "tagline"})
            self.assertNotIn("email", u)
            self.assertEqual(u["avatar_url"], f"/api/avatars/{u['id']}")
            self.assertTrue(u["tagline"])
        r = self.client.get("/api/avatars/lin")
        self.assertEqual(r.status_code, 200)
        self.assertIn("image/svg+xml", r.headers.get("content-type", ""))
        self.assertIn("<svg", r.text)
        self.assertIn("林", r.text)
        r = self.client.get("/api/avatars/nobody")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "not_found")

    def test_register_login_logout_and_new_user_defaults(self) -> None:
        self.logout()
        r = self.client.post(
            "/api/auth/register",
            json={"display_name": "新朋友", "email": "New@Example.com", "password": "secret12"},
        )
        self.assertEqual(r.status_code, 201, r.text)
        body = r.json()
        self.assertEqual(set(body["user"].keys()), {"id", "display_name", "avatar_url", "is_admin"})
        self.assertFalse(body["user"]["is_admin"])
        new_id = body["user"]["id"]
        self.assertTrue(new_id)
        r = self.client.get("/api/me")
        self.assertEqual(r.status_code, 200)
        me = r.json()
        self.assertFalse(me["onboarding"]["completed"])
        self.assertEqual(me["onboarding"]["answered_count"], 0)
        self.assertEqual(me["onboarding"]["total"], 11)
        self.assertEqual(me["profile_summary"], {"public_tags": [], "public_line": ""})
        self.assertEqual(me["relationship_expectation"], "open")
        self.assertEqual(me["matching_preference"], {"stated_similarity": 0.5, "updated_at": None})
        self.assertIn("logical_date", me)

        # demo login is only for seed accounts
        r = self.client.post("/api/auth/demo", json={"user_id": new_id})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"]["code"], "demo_login_not_allowed")

        # duplicate email (case-insensitive)
        r = self.client.post(
            "/api/auth/register",
            json={"display_name": "重复", "email": "new@example.com", "password": "secret12"},
        )
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "email_already_registered")
        # validation
        r = self.client.post(
            "/api/auth/register",
            json={"display_name": "短密码", "email": "s@example.com", "password": "123"},
        )
        self.assertEqual(r.status_code, 422)
        # logout / wrong password / login
        self.logout()
        r = self.client.get("/api/me")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["error"]["code"], "unauthenticated")
        r = self.client.post("/api/auth/login", json={"email": "new@example.com", "password": "wrong!"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["error"]["code"], "invalid_credentials")
        r = self.client.post("/api/auth/login", json={"email": "new@example.com", "password": "secret12"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["user"]["id"], new_id)
        r = self.client.post("/api/auth/logout")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"ok": True})

    def test_demo_login_can_be_disabled_and_password_login_works(self) -> None:
        self.logout()
        os.environ["PI_LOVE_ENABLE_DEMO_LOGIN"] = "0"
        try:
            r = self.client.post("/api/auth/demo", json={"user_id": "lin"})
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.json()["error"]["code"], "demo_login_not_allowed")
            r = self.client.post("/api/auth/login", json=self.bear())
            self.assertEqual(r.status_code, 200, r.text)
            self.assertTrue(r.json()["user"]["is_admin"])
        finally:
            os.environ["PI_LOVE_ENABLE_DEMO_LOGIN"] = "1"

    def test_all_seed_accounts_are_admin_and_onboarded(self) -> None:
        for uid in DEMO_IDS:
            self.login(uid)
            r = self.client.get("/api/me")
            self.assertEqual(r.status_code, 200, r.text)
            me = r.json()
            self.assertEqual(me["user"]["id"], uid)
            self.assertTrue(me["user"]["is_admin"])
            self.assertTrue(me["onboarding"]["completed"])
            self.assertGreaterEqual(me["onboarding"]["answered_count"], 10)
            self.assertEqual(me["onboarding"]["total"], 11)
            self.assertTrue(me["profile_summary"]["public_tags"])
            self.assert_clean(me)
            self.logout()

    # -- 2. questions / profile --------------------------------------------
    def test_questions_shape_and_answers_lock(self) -> None:
        r = self.client.get("/api/questions")
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["round"], 1)
        self.assertEqual(data["total"], 11)
        self.assertTrue(data["completed"])
        self.assertEqual(len(data["questions"]), 11)
        qs = {q["id"]: q for q in data["questions"]}
        self.assertEqual(qs["Q01"]["kind"], "likert")
        self.assertIsNone(qs["Q01"]["min_select"])
        self.assertEqual(qs["Q01"]["options"], [])
        self.assertEqual(qs["Q03"]["kind"], "slider")
        self.assertEqual(qs["Q06"]["kind"], "multi_select")
        self.assertGreaterEqual(len(qs["Q06"]["options"]), 8)
        self.assertEqual(qs["Q06"]["min_select"], 1)
        self.assertEqual(qs["Q06"]["max_select"], 6)
        self.assertEqual(qs["Q07"]["kind"], "multi_select_selected_only")
        self.assertTrue(qs["Q07"]["options"], "Q07 must expose real options")
        self.assertEqual(qs["Q07"]["max_select"], 3)
        self.assertEqual(qs["Q11"]["kind"], "open_text")
        self.assertFalse(qs["Q11"]["scorable"])
        for q in data["questions"]:
            self.assertEqual(
                set(q.keys()),
                {"id", "kind", "prompt", "helper", "low_label", "high_label", "options",
                 "min_select", "max_select", "scorable"},
            )
        self.assertNotIn("Q11", data["answered_ids"])
        self.assertEqual(len(data["answered_ids"]), 10)
        self.assert_clean(data)

        # a fresh user can submit once
        self.logout()
        r = self.client.post(
            "/api/auth/register",
            json={"display_name": "答题者", "email": "quiz@example.com", "password": "secret12"},
        )
        self.assertEqual(r.status_code, 201)
        r = self.client.get("/api/questions")
        self.assertFalse(r.json()["completed"])
        self.assertEqual(r.json()["answered_ids"], [])
        payload = {
            "answers": {
                "Q01": 5, "Q03": 0.4, "Q06": ["interests.music", "interests.reading"],
                "Q07": ["interests.music"], "Q11": "最近在听现场。",
            }
        }
        r = self.client.post("/api/questions/answers", json=payload)
        self.assertEqual(r.status_code, 200, r.text)
        res = r.json()
        self.assertTrue(res["completed"])
        self.assertEqual(res["answered_count"], 5)
        self.assertEqual(res["onboarding"], {"completed": True, "answered_count": 5, "total": 11})
        self.assertIn("public_tags", res["profile_summary"])
        self.assertIn("public_line", res["profile_summary"])
        self.assert_clean(res)
        r = self.client.get("/api/questions")
        self.assertTrue(r.json()["completed"])
        self.assertEqual(set(r.json()["answered_ids"]), {"Q01", "Q03", "Q06", "Q07", "Q11"})
        r = self.client.post("/api/questions/answers", json=payload)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "answers_locked")
        r = self.client.get("/api/me")
        self.assertTrue(r.json()["onboarding"]["completed"])
        self.assertEqual(r.json()["onboarding"]["answered_count"], 5)

    def test_answer_validation_is_atomic(self) -> None:
        self.logout()
        r = self.client.post(
            "/api/auth/register",
            json={"display_name": "校验者", "email": "bad@example.com", "password": "secret12"},
        )
        self.assertEqual(r.status_code, 201)
        bad_cases = [
            {"Q01": 0},
            {"Q01": 8},
            {"Q01": True},
            {"Q01": "7"},
            {"Q03": 1.5},
            {"Q03": "0.5"},
            {"Q06": ["interests.music", "interests.music"]},
            {"Q06": ["interests.not_real"]},
            {"Q06": "interests.music"},
            {"Q07": ["interests.reading", "interests.coding", "interests.music", "interests.travel"]},
            {"Q11": 123},
            {"Q99": 1},
        ]
        for bad in bad_cases:
            r = self.client.post("/api/questions/answers", json={"answers": bad})
            self.assertEqual(r.status_code, 422, f"expected 422 for {bad}: {r.text}")
            self.assertEqual(r.json()["error"]["code"], "validation_error")
        r = self.client.get("/api/questions")
        self.assertFalse(r.json()["completed"])
        self.assertEqual(r.json()["answered_ids"], [])
        r = self.client.post("/api/questions/answers", json={"answers": {"Q01": 7}})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["answered_count"], 1)

    # -- 3. recommendations -------------------------------------------------
    def test_recommendations_seed_candidates_and_forbidden_fields(self) -> None:
        r = self.client.get("/api/recommendations")
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(set(data.keys()), {"date", "items"})
        self.assertEqual(data["date"], self.client.get("/api/me").json()["logical_date"])
        ids = [it["candidate_id"] for it in data["items"]]
        self.assertEqual(set(ids), {"gu", "bai", "wen", "jiang", "chen"})
        self.assertEqual(len(ids), 5)
        for it in data["items"]:
            self.assertEqual(set(it.keys()), {"candidate_id", "display_name", "avatar_url", "profile_summary"})
            self.assertEqual(set(it["profile_summary"].keys()), {"public_tags", "public_line"})
        self.assert_clean(data)
        raw = r.text
        self.assertNotIn("score", raw)
        self.assertNotIn("confidence", raw)
        self.assertNotIn("order_key", raw)
        self.assertNotIn("answer", raw)

        r = self.client.get("/api/recommendations/gu")
        self.assertEqual(r.status_code, 200, r.text)
        detail = r.json()
        self.assertEqual(set(detail.keys()), {"candidate_id", "display_name", "avatar_url", "profile_summary", "reasons"})
        self.assertTrue(detail["reasons"], "gu should have at least one reason")
        for reason in detail["reasons"]:
            self.assertEqual(set(reason.keys()), {"type", "label", "text"})
            self.assertIn(reason["type"], ("common", "complement"))
            self.assertEqual(reason["label"], "可能的共同点" if reason["type"] == "common" else "可能的互补点")
            self.assertTrue(reason["text"])
        self.assert_clean(detail)
        self.assertNotIn("score", r.text)
        # existing chat / unknown candidate -> 404
        for cid in ("zhou", "lin", "nobody"):
            r = self.client.get(f"/api/recommendations/{cid}")
            self.assertEqual(r.status_code, 404, cid)
            self.assertEqual(r.json()["error"]["code"], "recommendation_not_found")

    def test_recommendations_require_onboarding(self) -> None:
        self.logout()
        r = self.client.post(
            "/api/auth/register",
            json={"display_name": "未答题", "email": "noquiz@example.com", "password": "secret12"},
        )
        self.assertEqual(r.status_code, 201)
        r = self.client.get("/api/recommendations")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "onboarding_required")
        r = self.client.get("/api/recommendations/gu")
        self.assertEqual(r.status_code, 404)

    # -- 4. conversations / messages ---------------------------------------
    def test_seed_conversation_cards_and_sorting(self) -> None:
        r = self.client.get("/api/conversations")
        self.assertEqual(r.status_code, 200, r.text)
        items = r.json()["items"]
        self.assertEqual(len(items), 4)
        self.assertEqual([c["conversation_id"] for c in items], ["c_lin_xu", "c_lin_zhou", "c_lin_lu", "c_lin_su"])
        by_id = {c["conversation_id"]: c for c in items}
        for c in items:
            self.assertEqual(set(c.keys()), CARD_KEYS)
            self.assertEqual(set(c["consent"].keys()), CONSENT_KEYS)
            self.assertEqual(set(c["dynamics"].keys()), DYNAMICS_KEYS)
            self.assertEqual(c["state"], "active")
            if c["last_message"] is not None:
                self.assertEqual(set(c["last_message"].keys()), LAST_MESSAGE_KEYS)
        xu = by_id["c_lin_xu"]
        self.assertTrue(xu["is_friend"])
        self.assertEqual(xu["friend_state"], "friends")
        self.assertTrue(xu["pinned"])
        self.assertEqual(xu["dynamics"]["state"], "friend")
        self.assertEqual(xu["dynamics"]["presence"], 1.0)
        self.assertEqual(xu["dynamics"]["opacity"], 1.0)
        self.assertIsNone(xu["friend_request_id"])
        self.assertTrue(xu["consent"]["effective"])
        zhou = by_id["c_lin_zhou"]
        self.assertEqual(zhou["dynamics"]["state"], "active")
        self.assertGreater(zhou["dynamics"]["presence"], 0.8)
        self.assertEqual(zhou["dynamics"]["computed_for_date"], self.client.get("/api/me").json()["logical_date"])
        su = by_id["c_lin_su"]
        self.assertEqual(su["dynamics"]["state"], "active")
        self.assertLess(su["dynamics"]["presence"], 0.5)
        self.assertLess(su["dynamics"]["opacity"], 0.7)
        self.assertGreater(su["dynamics"]["presence"], 0.0)
        self.assertGreater(su["dynamics"]["opacity"], 0.0)
        lu = by_id["c_lin_lu"]
        self.assertEqual(lu["dynamics"]["state"], "active")
        self.assertIsNotNone(lu["dynamics"]["computed_for_date"])
        self.assertGreater(lu["dynamics"]["presence"], 0.5)
        self.assertTrue(lu["consent"]["effective"])
        self.assertEqual(lu["consent"]["my_status"], "granted")
        self.assertEqual(lu["consent"]["peer_status"], "granted")
        self.assertIsNotNone(lu["consent"]["effective_since"])
        self.assertFalse(lu["consent"]["frozen"])
        self.assertFalse(lu["pinned"])
        self.assert_clean(r.json())
        raw = r.text
        for token in ("score", "confidence", "order_key", "rank_key", '"a7"', '"l7"', '"answer"'):
            self.assertNotIn(token, raw)
        r = self.client.get("/api/conversations/c_lin_zhou")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.json().keys()), CARD_KEYS)
        r = self.client.get("/api/conversations?scope=history")
        self.assertEqual(r.json()["items"], [])
        r = self.client.get("/api/conversations?scope=bogus")
        self.assertEqual(r.status_code, 422)

    def test_create_conversation_messages_polling_and_idempotency(self) -> None:
        r = self.client.post("/api/conversations", json={"target_user_id": "gu"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(set(r.json().keys()), {"conversation_id", "created"})
        self.assertTrue(r.json()["created"])
        cid = r.json()["conversation_id"]
        r = self.client.post("/api/conversations", json={"target_user_id": "gu"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["created"])
        self.assertEqual(r.json()["conversation_id"], cid)
        card = self.card(cid)
        self.assertEqual(card["dynamics"], {"presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": None})
        self.assertEqual(card["friend_state"], "none")
        self.assertTrue(card["consent"]["effective"])
        self.assertEqual(card["consent"]["my_status"], "granted")
        self.assertEqual(card["consent"]["peer_status"], "granted")
        self.assertIsNone(card["last_message"])

        # validation
        self.assertEqual(self.client.post("/api/conversations", json={"target_user_id": "lin"}).status_code, 422)
        self.assertEqual(self.client.post("/api/conversations", json={"target_user_id": "nobody"}).status_code, 404)
        self.assertEqual(self.client.post("/api/conversations", json={}).status_code, 422)

        # send message (trim + seq)
        r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "  你好呀，很高兴认识你  ", "client_message_id": "c1"})
        self.assertEqual(r.status_code, 200, r.text)
        msg = r.json()["message"]
        self.assertEqual(set(msg.keys()), MESSAGE_KEYS)
        self.assertEqual(msg["body"], "你好呀，很高兴认识你")
        self.assertEqual(msg["seq"], 1)
        self.assertEqual(msg["sender_id"], "lin")
        # same client_message_id + same body -> idempotent, same message
        r2 = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "你好呀，很高兴认识你", "client_message_id": "c1"})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["message"]["id"], msg["id"])
        # same client_message_id + different body -> conflict
        r3 = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "换一句", "client_message_id": "c1"})
        self.assertEqual(r3.status_code, 409)
        self.assertEqual(r3.json()["error"]["code"], "message_id_reused")
        # invalid bodies
        for bad in ("", "   ", "x" * 2001, 123):
            rb = self.client.post(f"/api/conversations/{cid}/messages", json={"body": bad})
            self.assertEqual(rb.status_code, 422, f"body={bad!r}")
            self.assertEqual(rb.json()["error"]["code"], "validation_error")

        # other side polls and replies
        self.login("gu")
        r = self.client.get(f"/api/conversations/{cid}/messages?after_seq=0")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([m["seq"] for m in r.json()["messages"]], [1])
        self.assertEqual(r.json()["messages"][0]["body"], "你好呀，很高兴认识你")
        self.assertEqual(r.json()["last_seq"], 1)
        r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "你好，我也很高兴认识你。"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["message"]["seq"], 2)
        r = self.client.get(f"/api/conversations/{cid}/messages?after_seq=1&limit=200")
        self.assertEqual([m["seq"] for m in r.json()["messages"]], [2])
        self.assertEqual(r.json()["last_seq"], 2)
        self.assertEqual(self.client.get(f"/api/conversations/{cid}/messages?limit=0").status_code, 422)
        self.assertEqual(self.client.get(f"/api/conversations/{cid}/messages?after_seq=x").status_code, 422)

        # opening a chat removes the candidate from recommendations
        self.login("lin")
        r = self.client.get("/api/recommendations")
        self.assertNotIn("gu", [it["candidate_id"] for it in r.json()["items"]])
        self.assertEqual(len(r.json()["items"]), 4)

    # -- 5. matching account switch / opt-out / backfill --------------------
    def test_matching_default_on_opt_out_and_backfill(self) -> None:
        r = self.client.post("/api/conversations", json={"target_user_id": "gu"})
        cid = r.json()["conversation_id"]
        card = self.card(cid)
        self.assertTrue(card["consent"]["effective"])
        self.assertEqual(card["consent"]["my_status"], "granted")
        self.assertEqual(card["consent"]["peer_status"], "granted")
        self.assertIsNotNone(card["consent"]["effective_since"])
        # account-level switch reflected on every conversation and /api/me
        self.assertIs(self.client.get("/api/me").json()["matching_enabled"], True)
        r = self.client.put("/api/me/matching-enabled", json={"enabled": False})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"matching_enabled": False})
        self.assertIs(self.client.get("/api/me").json()["matching_enabled"], False)
        card = self.card(cid)
        self.assertEqual(card["consent"]["my_status"], "revoked")
        self.assertEqual(card["consent"]["peer_status"], "granted")
        self.assertTrue(card["consent"]["effective"])  # peer still enabled
        # peer view
        self.login("gu")
        card_gu = self.card(cid)
        self.assertEqual(card_gu["consent"]["my_status"], "granted")
        self.assertEqual(card_gu["consent"]["peer_status"], "revoked")
        # both off -> no one enabled, conversation skipped
        self.assertEqual(self.client.put("/api/me/matching-enabled", json={"enabled": False}).status_code, 200)
        self.login("lin")
        card = self.card(cid)
        self.assertFalse(card["consent"]["effective"])
        self.assertIsNone(card["consent"]["effective_since"])
        r = self.client.post("/api/admin/settlement", json={})
        outcomes = {o["conversation_id"]: o for o in r.json()["job"]["outcomes"]}
        self.assertEqual(outcomes[cid]["outcome"], "skipped_not_effective")
        # default on for newly registered users
        self.logout()
        r = self.client.post("/api/auth/register", json={"display_name": "新用户", "email": "m-on@example.com", "password": "secret12"})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertIs(self.client.get("/api/me").json()["matching_enabled"], True)

    def test_one_enabled_updates_own_profile_only_and_both_enabled_dynamics(self) -> None:
        self.login("lin")
        r = self.client.post("/api/conversations", json={"target_user_id": "gu"})
        cid = r.json()["conversation_id"]
        # gu turns matching off; lin keeps default on
        self.login("gu")
        self.assertEqual(self.client.put("/api/me/matching-enabled", json={"enabled": False}).status_code, 200)
        self.login("lin")
        self.client.post(f"/api/conversations/{cid}/messages", json={"body": "我喜欢周末去爬山和看展"})
        self.login("gu")
        self.client.post(f"/api/conversations/{cid}/messages", json={"body": "我最近在学摄影"})
        self.login("lin")
        exp0 = self.client.get("/api/admin/export").json()
        profiles0 = {p["user_id"]: p["data_json"] for p in exp0["user_profiles"]}
        dyn0_ids = {d["conversation_id"] for d in exp0["conversation_dynamics"]}
        today = date.fromisoformat(self.client.get("/api/me").json()["logical_date"])
        r = self.client.post("/api/admin/time-travel", json={"date": (today + timedelta(days=1)).isoformat()})
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.post("/api/admin/settlement", json={})
        self.assertEqual(r.status_code, 200, r.text)
        o = {x["conversation_id"]: x for x in r.json()["job"]["outcomes"]}[cid]
        self.assertEqual(o["outcome"], "processed")
        self.assertTrue(o["consent_effective"])
        self.assertFalse(o["dynamics_updated"])
        exp1 = self.client.get("/api/admin/export").json()
        profiles1 = {p["user_id"]: p["data_json"] for p in exp1["user_profiles"]}
        dyn1_ids = {d["conversation_id"] for d in exp1["conversation_dynamics"]}
        self.assertNotEqual(profiles0["lin"], profiles1["lin"])
        self.assertEqual(profiles0["gu"], profiles1["gu"])
        self.assertEqual(dyn0_ids, dyn1_ids)
        self.assertNotIn(cid, dyn1_ids)
        # gu re-enables: off-period messages are backfilled and dynamics are computed
        self.login("gu")
        self.assertEqual(self.client.put("/api/me/matching-enabled", json={"enabled": True}).status_code, 200)
        self.login("lin")
        r = self.client.post("/api/admin/settlement", json={})
        o = {x["conversation_id"]: x for x in r.json()["job"]["outcomes"]}[cid]
        self.assertEqual(o["outcome"], "processed")
        self.assertTrue(o["dynamics_updated"])
        exp2 = self.client.get("/api/admin/export").json()
        profiles2 = {p["user_id"]: p["data_json"] for p in exp2["user_profiles"]}
        dyn2_ids = {d["conversation_id"] for d in exp2["conversation_dynamics"]}
        self.assertNotEqual(profiles1["gu"], profiles2["gu"])
        self.assertIn(cid, dyn2_ids)

    def test_legacy_per_conversation_consent_alias_controls_account_switch(self) -> None:
        r = self.client.post("/api/conversations", json={"target_user_id": "gu"})
        cid = r.json()["conversation_id"]
        r = self.client.delete(f"/api/conversations/{cid}/match-consent")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["my_status"], "revoked")
        self.assertEqual(r.json()["peer_status"], "granted")
        self.assertIs(self.client.get("/api/me").json()["matching_enabled"], False)
        r = self.client.put(f"/api/conversations/{cid}/match-consent")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["my_status"], "granted")
        self.assertIs(self.client.get("/api/me").json()["matching_enabled"], True)

    # -- 6. friends ---------------------------------------------------------
    def test_friend_request_accept_cancel_decline_auto_accept_and_hide_end_409(self) -> None:
        # A) lin -> bai: request, accept, contacts, card override, hide/end 409, restore idempotent
        r = self.client.post("/api/conversations", json={"target_user_id": "bai"})
        cid = r.json()["conversation_id"]
        r = self.client.post(f"/api/conversations/{cid}/friend-request")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(set(body.keys()), {"friend_state", "friend_request_id", "is_friend"})
        self.assertEqual(body["friend_state"], "pending_out")
        self.assertTrue(body["friend_request_id"])
        self.assertFalse(body["is_friend"])
        rid = body["friend_request_id"]
        # repeat request is idempotent
        r = self.client.post(f"/api/conversations/{cid}/friend-request")
        self.assertEqual(r.json()["friend_request_id"], rid)
        card = self.card(cid)
        self.assertEqual(card["friend_state"], "pending_out")
        self.assertEqual(card["friend_request_id"], rid)
        self.assertFalse(card["pinned"])

        # bai sees pending_in and accepts
        self.login("bai")
        card = self.card(cid)
        self.assertEqual(card["friend_state"], "pending_in")
        self.assertEqual(card["friend_request_id"], rid)
        r = self.client.post(f"/api/friend-requests/{rid}/accept")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["is_friend"])
        self.assertEqual(r.json()["friend_state"], "friends")
        self.assertEqual(r.json()["conversation_id"], cid)
        # re-accept is idempotent
        self.assertEqual(self.client.post(f"/api/friend-requests/{rid}/accept").status_code, 200)

        # lin: contacts + card friend override + hide/end 409
        self.login("lin")
        r = self.client.get("/api/contacts")
        self.assertEqual(r.status_code, 200)
        contacts = {c["user_id"]: c for c in r.json()}
        self.assertIn("bai", contacts)
        self.assertEqual(contacts["bai"]["conversation_id"], cid)
        self.assertEqual(set(contacts["bai"].keys()), {"user_id", "display_name", "avatar_url", "profile_summary", "conversation_id"})
        self.assert_clean(r.json())
        card = self.card(cid)
        self.assertTrue(card["is_friend"])
        self.assertTrue(card["pinned"])
        self.assertEqual(card["friend_state"], "friends")
        self.assertIsNone(card["friend_request_id"])
        self.assertEqual(card["dynamics"]["state"], "friend")
        self.assertEqual(card["dynamics"]["presence"], 1.0)
        self.assertEqual(card["dynamics"]["opacity"], 1.0)
        r = self.client.post(f"/api/conversations/{cid}/hide")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "invalid_state_transition")
        r = self.client.post(f"/api/conversations/{cid}/end")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "invalid_state_transition")
        r = self.client.post(f"/api/conversations/{cid}/restore")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"conversation_id": cid, "state": "active", "changed": False})
        # still active in list, still pinned (top block: accepted friends; tie-broken by latest message time)
        active = self.client.get("/api/conversations").json()["items"]
        top_two = {c["conversation_id"] for c in active[:2]}
        self.assertEqual(top_two, {"c_lin_xu", cid})
        self.assertTrue(all(c["pinned"] for c in active[:2]))

        # B) cancel + decline + auto-accept with wen / chen
        r = self.client.post("/api/conversations", json={"target_user_id": "wen"})
        cid_w = r.json()["conversation_id"]
        r = self.client.post(f"/api/conversations/{cid_w}/friend-request")
        rid_w = r.json()["friend_request_id"]
        r = self.client.post(f"/api/conversations/{cid_w}/friend-request/cancel")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"friend_state": "none", "friend_request_id": None, "is_friend": False})
        r = self.client.post(f"/api/conversations/{cid_w}/friend-request")
        rid_w2 = r.json()["friend_request_id"]
        self.login("wen")
        r = self.client.post(f"/api/friend-requests/{rid_w2}/decline")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["friend_state"], "none")
        self.assertFalse(r.json()["is_friend"])
        # accepting an already-declined request -> 404 (CONTRACT: only pending can be accepted)
        r = self.client.post(f"/api/friend-requests/{rid_w2}/accept")
        self.assertEqual(r.status_code, 404, r.text)
        self.assertEqual(r.json()["error"]["code"], "friend_request_not_found")
        # requester cannot accept own request; unknown id -> 404
        self.login("lin")
        r = self.client.post(f"/api/conversations/{cid_w}/friend-request")
        rid_w3 = r.json()["friend_request_id"]
        self.assertEqual(self.client.post(f"/api/friend-requests/{rid_w3}/accept").status_code, 403)
        self.assertEqual(self.client.post("/api/friend-requests/fr_nope/accept").status_code, 404)
        self.login("wen")
        self.assertEqual(self.client.post(f"/api/friend-requests/{rid_w3}/accept").status_code, 200)

        # C) auto-accept: chen requests, lin's request accepts automatically
        self.login("lin")
        r = self.client.post("/api/conversations", json={"target_user_id": "chen"})
        cid_c = r.json()["conversation_id"]
        self.login("chen")
        r = self.client.post(f"/api/conversations/{cid_c}/friend-request")
        self.assertEqual(r.json()["friend_state"], "pending_out")
        self.login("lin")
        card = self.card(cid_c)
        self.assertEqual(card["friend_state"], "pending_in")
        r = self.client.post(f"/api/conversations/{cid_c}/friend-request")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["friend_state"], "friends")
        self.assertTrue(r.json()["is_friend"])

    # -- 7. visibility ------------------------------------------------------
    def test_visibility_hide_restore_end_non_friend(self) -> None:
        r = self.client.post("/api/conversations", json={"target_user_id": "wen"})
        cid = r.json()["conversation_id"]
        # hide
        r = self.client.post(f"/api/conversations/{cid}/hide")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"conversation_id": cid, "state": "hidden", "changed": True})
        active_ids = [c["conversation_id"] for c in self.client.get("/api/conversations").json()["items"]]
        self.assertNotIn(cid, active_ids)
        hist_ids = [c["conversation_id"] for c in self.client.get("/api/conversations?scope=history").json()["items"]]
        self.assertIn(cid, hist_ids)
        all_ids = [c["conversation_id"] for c in self.client.get("/api/conversations?scope=all").json()["items"]]
        self.assertIn(cid, all_ids)
        card = self.card(cid)
        self.assertEqual(card["state"], "hidden")
        # hidden can still send
        r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "隐藏后仍可发送。"})
        self.assertEqual(r.status_code, 200)
        # idempotent hide
        r = self.client.post(f"/api/conversations/{cid}/hide")
        self.assertEqual(r.json(), {"conversation_id": cid, "state": "hidden", "changed": False})
        # end from hidden
        r = self.client.post(f"/api/conversations/{cid}/end")
        self.assertEqual(r.json(), {"conversation_id": cid, "state": "ended", "changed": True})
        # ended cannot send; hide from ended -> 409
        r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "不应成功"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "invalid_state_transition")
        r = self.client.post(f"/api/conversations/{cid}/hide")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "invalid_state_transition")
        # other participant unaffected, can still send
        self.login("wen")
        self.assertEqual(self.card(cid)["state"], "active")
        r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "对方仍然可以发送。"})
        self.assertEqual(r.status_code, 200)
        # restore by owner
        self.login("lin")
        r = self.client.post(f"/api/conversations/{cid}/restore")
        self.assertEqual(r.json(), {"conversation_id": cid, "state": "active", "changed": True})
        self.assertEqual(self.card(cid)["state"], "active")
        self.assertNotIn(cid, [c["conversation_id"] for c in self.client.get("/api/conversations?scope=history").json()["items"]])
        r = self.client.post(f"/api/conversations/{cid}/restore")
        self.assertEqual(r.json(), {"conversation_id": cid, "state": "active", "changed": False})

    def test_end_message_modes_unread_and_edit_while_ended(self) -> None:
        r = self.client.post("/api/conversations", json={"target_user_id": "gu"})
        cid = r.json()["conversation_id"]
        # lin ends with "彻底不接收消息"
        r = self.client.post(f"/api/conversations/{cid}/end", json={"mode": "closed"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"conversation_id": cid, "state": "ended", "changed": True})
        card = self.card(cid)
        self.assertEqual(card["state"], "ended")
        self.assertEqual(card["end_mode"], "closed")
        self.assertIsNone(card["peer_end_mode"])
        self.assertIs(card["can_send"], False)
        self.assertEqual(card["unread"], 0)
        # gu sees peer closed -> can_send false and POST is rejected
        self.login("gu")
        gcard = self.card(cid)
        self.assertEqual(gcard["state"], "active")
        self.assertEqual(gcard["peer_end_mode"], "closed")
        self.assertIs(gcard["can_send"], False)
        r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "closed 模式不应发出"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "conversation_closed")
        # lin cannot send while ended
        self.login("lin")
        r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "自己已结束"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "invalid_state_transition")
        # lin edits mode while ended -> notify
        r = self.client.put(f"/api/conversations/{cid}/end-mode", json={"mode": "notify"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"conversation_id": cid, "end_mode": "notify"})
        self.assertEqual(self.card(cid)["end_mode"], "notify")
        # gu can now send and it shows up as unread for lin
        self.login("gu")
        self.assertIs(self.card(cid)["can_send"], True)
        r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "notify 模式下的新消息"})
        self.assertEqual(r.status_code, 200, r.text)
        self.login("lin")
        self.assertEqual(self.card(cid)["unread"], 1)
        self.assertEqual(self.client.get("/api/me").json()["unread_total"], 1)
        hist = next(c for c in self.client.get("/api/conversations?scope=history").json()["items"] if c["conversation_id"] == cid)
        self.assertEqual(hist["unread"], 1)
        # reading clears unread
        r = self.client.post(f"/api/conversations/{cid}/read")
        self.assertEqual(r.json(), {"conversation_id": cid, "unread": 0})
        self.assertEqual(self.card(cid)["unread"], 0)
        self.assertEqual(self.client.get("/api/me").json()["unread_total"], 0)
        # switch back to closed while ended: no unread, peer blocked again
        self.assertEqual(
            self.client.put(f"/api/conversations/{cid}/end-mode", json={"mode": "closed"}).status_code,
            200,
        )
        self.assertEqual(self.card(cid)["unread"], 0)
        self.login("gu")
        self.assertEqual(
            self.client.post(f"/api/conversations/{cid}/messages", json={"body": "再次 closed"}).status_code,
            409,
        )
        # restore -> can send again; end-mode editing is only for ended conversations
        self.login("lin")
        self.assertEqual(self.client.post(f"/api/conversations/{cid}/restore").status_code, 200)
        self.assertIs(self.card(cid)["can_send"], True)
        invalid = self.client.put(f"/api/conversations/{cid}/end-mode", json={"mode": "notify"})
        self.assertEqual(invalid.status_code, 409)
        self.assertEqual(invalid.json()["error"]["code"], "invalid_state_transition")
        r = self.client.post(f"/api/conversations/{cid}/end", json={"mode": "bad"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"]["code"], "validation_error")
        # legacy no-body end defaults to notify
        r = self.client.post(f"/api/conversations/{cid}/end")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.card(cid)["end_mode"], "notify")

    # -- 8. blocks / reports ------------------------------------------------
    def test_blocks_and_reports_exclude_from_recommendations_without_breaking_chat(self) -> None:
        r = self.client.get("/api/me/blocks")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), [])
        # create chat with gu first, then block: chat must remain usable
        r = self.client.post("/api/conversations", json={"target_user_id": "gu"})
        cid = r.json()["conversation_id"]
        self.assertEqual(self.client.post(f"/api/conversations/{cid}/messages", json={"body": "屏蔽前的一条消息。"}).status_code, 200)
        card_before = self.card(cid)

        r = self.client.post("/api/blocks", json={"target_user_id": "gu"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"blocked": True})
        # idempotent
        self.assertEqual(self.client.post("/api/blocks", json={"target_user_id": "gu"}).status_code, 200)
        r = self.client.get("/api/me/blocks")
        blocks = r.json()
        self.assertEqual([b["user_id"] for b in blocks], ["gu"])
        self.assertEqual(set(blocks[0].keys()), {"user_id", "display_name", "avatar_url", "blocked_at"})
        card_after = self.card(cid)
        self.assertEqual(card_after["consent"], card_before["consent"])
        self.assertEqual(card_after["dynamics"], card_before["dynamics"])
        self.assertFalse(card_after["consent"]["frozen"])
        r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "屏蔽后仍可发送。"})
        self.assertEqual(r.status_code, 200, r.text)
        # blocked pairs cannot open new conversations / are excluded both ways
        self.login("gu")
        r = self.client.get("/api/recommendations")
        self.assertNotIn("lin", [it["candidate_id"] for it in r.json()["items"]])
        self.login("lin")
        r = self.client.get("/api/recommendations")
        self.assertNotIn("gu", [it["candidate_id"] for it in r.json()["items"]])
        # self / unknown validation
        self.assertEqual(self.client.post("/api/blocks", json={"target_user_id": "lin"}).status_code, 422)
        self.assertEqual(self.client.post("/api/blocks", json={"target_user_id": "nobody"}).status_code, 404)
        # report: exclude from my recommendations
        r = self.client.post("/api/reports", json={"target_user_id": "bai", "reason_code": "harassment", "reason_text": "测试举报"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"reported": True})
        self.assertEqual(self.client.get("/api/recommendations").json()["items"].__len__(), 3)
        self.assertNotIn("bai", [it["candidate_id"] for it in self.client.get("/api/recommendations").json()["items"]])
        r = self.client.post("/api/reports", json={"target_user_id": "wen", "reason_code": "invalid"})
        self.assertEqual(r.status_code, 422)
        # blocking a pair prevents creating a new conversation
        self.login("zhou")
        r = self.client.post("/api/blocks", json={"target_user_id": "su"})
        self.assertEqual(r.status_code, 200)
        r = self.client.post("/api/conversations", json={"target_user_id": "su"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"]["code"], "blocked_relationship")

    # -- 9. relationship expectation / matching preference ------------------
    def test_relationship_expectation_and_matching_preference(self) -> None:
        r = self.client.put("/api/me/relationship-expectation", json={"mode": "friend_only"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"mode": "friend_only"})
        self.assertEqual(self.client.get("/api/me").json()["relationship_expectation"], "friend_only")
        r = self.client.put("/api/me/relationship-expectation", json={"mode": "not_a_mode"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"]["code"], "validation_error")

        # matching preference defaults + update + validation
        r = self.client.get("/api/me/matching-preference")
        self.assertEqual(r.json(), {"stated_similarity": 0.5, "updated_at": None})
        r = self.client.put("/api/me/matching-preference", json={"stated_similarity": 0.8})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["stated_similarity"], 0.8)
        self.assertIsNotNone(r.json()["updated_at"])
        me = self.client.get("/api/me").json()
        self.assertEqual(me["matching_preference"]["stated_similarity"], 0.8)
        for bad in (1.5, -0.1, "0.5", True, None):
            rb = self.client.put("/api/me/matching-preference", json={"stated_similarity": bad})
            self.assertEqual(rb.status_code, 422, f"value={bad!r}")
        self.assertEqual(self.client.get("/api/me/matching-preference").json()["stated_similarity"], 0.8)

        # hard conflict: friend_only vs romance_only -> mutual exclusion from recommendations; chat still works
        self.login("gu")
        self.assertEqual(self.client.put("/api/me/relationship-expectation", json={"mode": "romance_only"}).status_code, 200)
        self.login("lin")
        ids = [it["candidate_id"] for it in self.client.get("/api/recommendations").json()["items"]]
        self.assertNotIn("gu", ids)
        # open never hard-conflicts
        self.assertEqual(self.client.put("/api/me/relationship-expectation", json={"mode": "open"}).status_code, 200)
        ids = [it["candidate_id"] for it in self.client.get("/api/recommendations").json()["items"]]
        self.assertIn("gu", ids)
        # chat still opens under hard conflict
        self.assertEqual(self.client.put("/api/me/relationship-expectation", json={"mode": "friend_only"}).status_code, 200)
        r = self.client.post("/api/conversations", json={"target_user_id": "gu"})
        self.assertEqual(r.status_code, 200, r.text)
        cid = r.json()["conversation_id"]
        r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "关系预期冲突也可以正常聊天。"})
        self.assertEqual(r.status_code, 200)

    def test_ai_simulation_enable_whale_files_reply_memory_and_disable(self) -> None:
        from v1.backend import ai

        # missing / invalid key -> exact user-facing hint
        r = self.client.post("/api/me/ai/enable", json={})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"]["message"], "请输入正确api")
        with mock.patch("v1.backend.ai.validate_api_key", return_value=False):
            r = self.client.post("/api/me/ai/enable", json={"api_key": "sk-invalid"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"]["message"], "请输入正确api")
        self.assertFalse(self.client.get("/api/me").json()["ai_simulation"]["enabled"])
        ai0 = self.client.get("/api/me").json()["ai_simulation"]
        self.assertEqual(ai0["selected_role_card_id"], "gentle_sister")
        self.assertEqual(
            [c["name"] for c in ai0["role_cards"][:3]],
            ["温柔大姐姐", "知心大哥哥", "可靠的前辈"],
        )
        for card in ai0["role_cards"]:
            self.assertNotIn("（", card["first_mes"])
            self.assertNotIn("(", card["first_mes"])
            if card["id"] != "reliable_senior":
                self.assertNotIn("（", card["mes_example"])
                self.assertNotIn("(", card["mes_example"])
        sister = next(c for c in ai0["role_cards"] if c["id"] == "gentle_sister")
        brother = next(c for c in ai0["role_cards"] if c["id"] == "understanding_brother")
        senior = next(c for c in ai0["role_cards"] if c["id"] == "reliable_senior")
        self.assertIn("项目上的事我不太懂", sister["mes_example"])
        self.assertIn("项目、职场、技术", sister["system_prompt"])
        self.assertIn("项目、职场或技术专家", sister["description"])
        self.assertNotIn("不想说也没关系", sister["first_mes"])
        self.assertIn("运动", brother["description"])
        self.assertIn("运动", brother["system_prompt"])
        self.assertIn("只有你负责项目", senior["system_prompt"])
        self.assertIn("会写代码", senior["description"])
        self.assertIn("Console.WriteLine(\"Hello World\")", senior["mes_example"])
        # whale is not in recommendations before enabling
        self.assertNotIn("whale", [x["candidate_id"] for x in self.client.get("/api/recommendations").json()["items"]])

        with mock.patch("v1.backend.ai.validate_api_key", return_value=True):
            r = self.client.post("/api/me/ai/enable", json={"api_key": "sk-test-secret"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["message"], "接入成功")
        me = self.client.get("/api/me").json()
        self.assertTrue(me["ai_simulation"]["enabled"])
        self.assertTrue(me["ai_simulation"]["has_api_key"])
        self.assertEqual(me["ai_simulation"]["selected_role_card_id"], "gentle_sister")
        self.assertNotIn("sk-test-secret", json.dumps(me))

        # whale appears at the top of recommendations and has a normal detail DTO
        recs = self.client.get("/api/recommendations").json()["items"]
        self.assertEqual(recs[0]["candidate_id"], "whale")
        self.assertEqual(recs[0]["display_name"], "鲸鱼")
        self.assert_clean(recs)
        detail = self.client.get("/api/recommendations/whale")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["candidate_id"], "whale")
        self.assertTrue(detail.json()["reasons"])
        self.assert_clean(detail.json())

        # other users neither see whale nor can open a chat with the whale
        self.login("gu")
        self.assertNotIn("whale", [x["candidate_id"] for x in self.client.get("/api/recommendations").json()["items"]])
        self.assertEqual(self.client.get("/api/recommendations/whale").status_code, 404)
        self.assertEqual(
            self.client.post("/api/conversations", json={"target_user_id": "whale"}).status_code,
            403,
        )
        self.login("lin")

        # aiconfig initialized from algorithm data and role instruction; no API key in file
        data_dir = Path(os.environ["PI_LOVE_DB_PATH"]).parent
        aic_path = data_dir / "aiconfig"
        mem_path = data_dir / "memory.md"
        self.assertTrue(aic_path.is_file())
        self.assertTrue(mem_path.is_file())
        aic = aic_path.read_text(encoding="utf-8")
        self.assertIn("## 用户：lin", aic)
        self.assertIn("关系预期：open", aic)
        self.assertIn("聊天偏好：", aic)
        self.assertIn("公开标签：", aic)
        self.assertIn("画像维度", aic)
        self.assertIn("理想中的聊天对象", aic)
        self.assertIn("当前使用角色卡：温柔大姐姐（gentle_sister）", aic)
        self.assertIn("温柔大姐姐", aic)
        self.assertIn("知心大哥哥", aic)
        self.assertIn("可靠的前辈", aic)
        self.assertIn("first_mes", aic)
        self.assertIn("aiconfig-version: 13", aic)
        self.assertIn("【硬性输出规则】", aic)
        self.assertIn("反鱼八股", aic)
        self.assertIn("让用户来提问", aic)
        self.assertIn("多倾听、少盘问", aic)
        self.assertIn("这句话稳", aic)
        self.assertIn("气泡拆分", aic)
        self.assertIn("角色边界（禁止OOC）", aic)
        self.assertIn("0.5–1 秒", aic)
        self.assertIn("21–50字 1–3 秒", aic)
        self.assertIn("超过50字 3–5 秒", aic)
        self.assertIn("不要预设用户拒绝", aic)
        self.assertIn("角色锁定：当前角色卡是「温柔大姐姐」", aic)
        self.assertNotIn("sk-test-secret", aic)
        # an old/stale aiconfig is upgraded automatically on /api/me
        aic_path.write_text("# old aiconfig without role cards\n", encoding="utf-8")
        self.client.get("/api/me")
        self.assertIn("当前使用角色卡", aic_path.read_text(encoding="utf-8"))

        # select a built-in card, add a custom card, then delete it (aiconfig follows)
        r = self.client.put("/api/me/ai/role-card", json={"card_id": "reliable_senior"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["selected_role_card_id"], "reliable_senior")
        self.assertIn("当前使用角色卡：可靠的前辈（reliable_senior）", aic_path.read_text(encoding="utf-8"))
        r = self.client.post(
            "/api/me/ai/role-cards",
            json={
                "name": "爱操心的邻居姐姐",
                "description": "住隔壁、会顺手给你带点吃的姐姐。",
                "personality": "嘴硬心软，爱操心但尊重边界。",
                "scenario": "下班回家在楼道里遇见。",
                "first_mes": "回来啦？今天怎么这么晚。",
                "mes_example": "<START>\n{{user}}：我没事。\n{{char}}：行，没事就先吃饭。",
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        custom = r.json()["role_card"]
        self.assertTrue(custom["is_custom"])
        custom_id = custom["id"]
        self.assertEqual(r.json()["ai_simulation"]["selected_role_card_id"], custom_id)
        aic = aic_path.read_text(encoding="utf-8")
        self.assertIn("爱操心的邻居姐姐", aic)
        self.assertIn("自定义", aic)
        # another user cannot delete my custom card
        self.login("gu")
        self.assertEqual(self.client.delete(f"/api/me/ai/role-cards/{custom_id}").status_code, 404)
        self.login("lin")
        # built-in cards cannot be deleted
        r = self.client.delete("/api/me/ai/role-cards/gentle_sister")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"]["code"], "builtin_role_card")
        # deleting the selected custom card falls back to the default and removes it from aiconfig
        r = self.client.delete(f"/api/me/ai/role-cards/{custom_id}")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["selected_role_card_id"], "gentle_sister")
        aic = aic_path.read_text(encoding="utf-8")
        self.assertNotIn("爱操心的邻居姐姐", aic)
        self.assertIn("当前使用角色卡：温柔大姐姐（gentle_sister）", aic)

        # chat with whale is proxied; reply is stored and round is appended to memory.md
        r = self.client.post("/api/conversations", json={"target_user_id": "whale"})
        self.assertEqual(r.status_code, 200, r.text)
        cid = r.json()["conversation_id"]
        with mock.patch(
            "v1.backend.ai.generate_reply_for_user",
            return_value=("你好呀，我是鲸鱼，很高兴认识你。", None),
        ):
            r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "你好，鲸鱼"})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["message"]["sender_id"], "lin")
        self.assertEqual(body["reply"]["sender_id"], "whale")
        self.assertEqual(body["reply"]["body"], "你好呀，我是鲸鱼，很高兴认识你。")
        msgs = self.client.get(f"/api/conversations/{cid}/messages").json()["messages"]
        self.assertEqual([m["sender_id"] for m in msgs], ["lin", "whale"])
        mem = mem_path.read_text(encoding="utf-8")
        self.assertIn("你好，鲸鱼", mem)
        self.assertIn("你好呀，我是鲸鱼", mem)
        self.assertGreaterEqual(mem.count("### "), 1)

        # "|" separators from the LLM become separate whale bubbles
        with mock.patch(
            "v1.backend.ai.generate_reply_for_user",
            return_value=("第一句。|第二句。|第三句。", None),
        ):
            r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "分几条说"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([x["body"] for x in r.json()["replies"]], ["第一句。", "第二句。", "第三句。"])
        self.assertEqual(r.json()["reply"]["body"], "第一句。")
        msgs = self.client.get(f"/api/conversations/{cid}/messages").json()["messages"]
        self.assertEqual(
            [m["sender_id"] for m in msgs],
            ["lin", "whale", "lin", "whale", "whale", "whale"],
        )

        # admin-only 爽文模式: max favorability and instant relationship acceptance
        r = self.client.post("/api/admin/ai-harem-mode", json={"enabled": True})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["ai_harem_mode"])
        self.assertTrue(self.admin_state()["ai_harem_mode"])
        self.assertNotIn("ai_harem_mode", json.dumps(self.client.get("/api/me").json()))
        aic = aic_path.read_text(encoding="utf-8")
        self.assertIn("爽文模式：已开启", aic)
        self.assertIn("好感度：100/100", aic)
        with mock.patch(
            "v1.backend.ai.generate_reply_for_user",
            return_value=("好啊，那我们就做朋友。", None),
        ):
            r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "我想和你交朋友"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("关系状态：朋友", aic_path.read_text(encoding="utf-8"))
        with mock.patch(
            "v1.backend.ai.generate_reply_for_user",
            return_value=("好啊，那我们现在就是对象了。", None),
        ):
            r = self.client.post(f"/api/conversations/{cid}/messages", json={"body": "我想和你处对象"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("关系状态：对象", aic_path.read_text(encoding="utf-8"))
        r = self.client.post("/api/admin/ai-harem-mode", json={"enabled": False})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["ai_harem_mode"])
        aic = aic_path.read_text(encoding="utf-8")
        self.assertIn("爽文模式：未开启", aic)
        self.assertIn("关系状态：默认", aic)
        self.assertIn("关系推进（正常模式）", aic)

        # provider call receives aiconfig + previous memory as system context
        captured = {}

        def fake_post(api_key, messages, **kwargs):
            captured["api_key"] = api_key
            captured["messages"] = list(messages)
            return "第二轮回复"

        with mock.patch("v1.backend.ai._post_chat", side_effect=fake_post):
            reply, err = ai.generate_reply_for_user("lin", "第二轮消息", "sk-test-secret")
        self.assertIsNone(err)
        self.assertEqual(reply, "第二轮回复")
        system_text = captured["messages"][0]["content"]
        self.assertIn("===== aiconfig =====", system_text)
        self.assertIn("===== memory.md", system_text)
        self.assertIn("你好呀，我是鲸鱼", system_text)
        self.assertIn("第一人称", system_text)
        self.assertIn("不要输出括号", system_text)
        self.assertIn("表达自己的观点", system_text)
        self.assertIn("不要追问同一个问题", system_text)
        self.assertIn("反鱼八股", system_text)
        self.assertIn("让用户来提问", system_text)
        self.assertIn("认同或不认同", system_text)
        self.assertIn("用 | 分隔", system_text)
        self.assertIn("角色边界", system_text)
        self.assertIn("0.5–1 秒", system_text)
        self.assertIn("21–50字 1–3 秒", system_text)
        self.assertIn("超过50字 3–5 秒", system_text)
        self.assertIn("不要预设用户拒绝", system_text)
        self.assertIn("当前角色锁定", system_text)
        self.assertIn("温柔大姐姐", system_text)
        self.assertEqual(captured["messages"][1]["content"], "第二轮消息")
        # stage directions are stripped even if the model ignores the prompt
        with mock.patch(
            "v1.backend.ai._post_chat",
            return_value="（轻轻歪了歪头）你好呀，今天怎么样？\n（笑）我挺想你的。",
        ):
            reply, err = ai.generate_reply_for_user("lin", "你好", "sk-test-secret")
        self.assertIsNone(err)
        self.assertEqual(reply, "你好呀，今天怎么样？\n我挺想你的。")
        self.assertEqual(ai.split_ai_reply("一|二｜三||"), ["一", "二", "三"])
        self.assertEqual(
            ai.split_ai_reply("你好呀，林夏。今天过得怎么样？不想说也没关系，我先陪你坐一会儿。"),
            ["你好呀，林夏。", "今天过得怎么样？", "不想说也没关系，我先陪你坐一会儿。"],
        )
        self.assertEqual(
            ai.split_ai_reply("第一段。\n\n第二段。"),
            ["第一段。", "第二段。"],
        )
        self.assertEqual(
            ai.strip_parenthetical_output('（笑）看这里：`Console.WriteLine("Hi")`，然后运行。'),
            '看这里：`Console.WriteLine("Hi")`，然后运行。',
        )
        self.assertIn('Console.WriteLine("Hi")', ai.strip_parenthetical_output('```csharp\nConsole.WriteLine("Hi");\n```'))
        self.assertEqual(
            ai.split_ai_reply('```csharp\nConsole.WriteLine("Hi");\n```'),
            ['```csharp\nConsole.WriteLine("Hi");\n```'],
        )
        self.assertIn(
            "不是可靠的前辈",
            ai._role_lock_guard("当前使用角色卡：温柔大姐姐（gentle_sister）"),
        )
        self.assertIn(
            "直接给出具体解法",
            ai._role_lock_guard("当前使用角色卡：可靠的前辈（reliable_senior）"),
        )
        self.assertEqual(ai.detect_relation_request("想和你交朋友"), "friend")
        self.assertEqual(ai.detect_relation_request("想和你处对象"), "partner")
        self.assertIsNone(ai.detect_relation_request("我不想和你处对象"))
        captured_normal = {}

        def fake_post_normal(api_key, messages, **kwargs):
            captured_normal["messages"] = list(messages)
            return "我觉得还需要再相处看看。"

        with mock.patch("v1.backend.ai._post_chat", side_effect=fake_post_normal):
            reply, err = ai.generate_reply_for_user("lin", "我想和你处对象", "sk-test-secret")
        self.assertIsNone(err)
        self.assertEqual(reply, "我觉得还需要再相处看看。")
        normal_text = captured_normal["messages"][0]["content"]
        self.assertIn("【正常模式关系规则】", normal_text)
        self.assertIn("不要立刻同意", normal_text)
        legacy = sqlite3.connect(":memory:")
        legacy.row_factory = sqlite3.Row
        legacy.execute("CREATE TABLE messages (id TEXT PRIMARY KEY, body TEXT, sender_id TEXT)")
        legacy.execute(
            "INSERT INTO messages (id, body, sender_id) VALUES (?, ?, ?)",
            ("m_old_ai", "（轻轻笑了）你好。", ai.WHALE_USER_ID),
        )
        legacy.execute(
            "INSERT INTO messages (id, body, sender_id) VALUES (?, ?, ?)",
            ("m_old_user", "（用户原话）你好。", "lin"),
        )
        self.assertEqual(ai.cleanup_parenthetical_messages(legacy), 1)
        self.assertEqual(
            legacy.execute("SELECT body FROM messages WHERE id = 'm_old_ai'").fetchone()["body"],
            "你好。",
        )
        self.assertEqual(
            legacy.execute("SELECT body FROM messages WHERE id = 'm_old_user'").fetchone()["body"],
            "（用户原话）你好。",
        )

        # export / clear (current user only) / import external memory
        r = self.client.get("/api/me/ai/memory")
        self.assertEqual(r.status_code, 200, r.text)
        exported = r.json()["content"]
        self.assertIn("你好，鲸鱼", exported)
        self.assertIn("你好呀，我是鲸鱼", exported)
        ai.append_memory("gu", "gu消息", "gu回复", "2026-12-26T12:00:00")
        r = self.client.post("/api/me/ai/memory/clear")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["cleared"])
        self.assertTrue(r.json()["conversation_cleared"])
        self.assertEqual(self.client.get(f"/api/conversations/{cid}").status_code, 404)
        mem_after_clear = mem_path.read_text(encoding="utf-8")
        self.assertNotIn("## 用户：lin", mem_after_clear)
        self.assertNotIn("你好，鲸鱼", mem_after_clear)
        self.assertIn("## 用户：gu", mem_after_clear)
        self.assertIn("gu消息", mem_after_clear)
        imported = (
            "# external memory\n\n## 用户：lin\n\n### 2026-12-26T13:00:00\n"
            "- 用户：外部导入\n- 鲸鱼：收到\n"
        )
        r = self.client.post("/api/me/ai/memory/import", json={"content": imported})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("外部导入", mem_path.read_text(encoding="utf-8"))
        self.assertIn("## 用户：gu", mem_path.read_text(encoding="utf-8"))
        self.assertIn("外部导入", self.client.get("/api/me/ai/memory").json()["content"])
        r = self.client.post("/api/me/ai/memory/import", json={"content": ""})
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/api/me/ai/memory/import", json={"content": "## 用户：gu\n\nhello"})
        self.assertEqual(r.status_code, 422)

        # clear-memory removed the old whale conversation; reopen a fresh one for the disable check
        r = self.client.post("/api/conversations", json={"target_user_id": "whale"})
        self.assertEqual(r.status_code, 200, r.text)
        cid2 = r.json()["conversation_id"]
        self.assertEqual(self.client.get(f"/api/conversations/{cid2}/messages").json()["messages"], [])

        # disabling hides whale again and stops proxied sends
        r = self.client.post("/api/me/ai/disable")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(self.client.get("/api/me").json()["ai_simulation"]["enabled"])
        self.assertNotIn("whale", [x["candidate_id"] for x in self.client.get("/api/recommendations").json()["items"]])
        r = self.client.post(f"/api/conversations/{cid2}/messages", json={"body": "关闭后不应发送"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "ai_disabled")
        self.assertEqual(len(self.client.get(f"/api/conversations/{cid2}/messages").json()["messages"]), 0)
        self.assertIn("## 用户：lin", aic_path.read_text(encoding="utf-8"))
        self.assertIn("AI 模拟状态：已关闭", aic_path.read_text(encoding="utf-8"))

    # -- 10. topics ---------------------------------------------------------
    def test_topics_for_participants_only(self) -> None:
        r = self.client.get("/api/conversations/c_lin_zhou/topics")
        self.assertEqual(r.status_code, 200, r.text)
        topics = r.json()["topics"]
        self.assertGreaterEqual(len(topics), 2)
        self.assertLessEqual(len(topics), 3)
        for t in topics:
            self.assertEqual(set(t.keys()), {"text"})
            self.assertTrue(t["text"].strip())
        self.assert_clean(r.json())
        raw = r.text
        for token in ("score", "confidence", "order_key", "a7", "l7"):
            self.assertNotIn(token, raw)
        # no consent required: lin<->lu is single-consent
        r = self.client.get("/api/conversations/c_lin_lu/topics")
        self.assertEqual(r.status_code, 200)
        self.assertGreaterEqual(len(r.json()["topics"]), 2)
        # non participant -> 404
        self.login("gu")
        self.assertEqual(self.client.get("/api/conversations/c_lin_zhou/topics").status_code, 404)

    # -- 11. admin / settlement / time travel / reset -----------------------
    def test_admin_settlement_idempotency_freeze_and_time_travel(self) -> None:
        state = self.admin_state()
        self.assertEqual(state["logical_date"], self.client.get("/api/me").json()["logical_date"])
        self.assertEqual(len(state["users"]), 10)
        self.assertEqual(len(state["conversations"]), 4)
        self.assertTrue(state["jobs"])
        self.assertEqual(len(state["jobs"]), 1)
        initial = state["jobs"][0]
        self.assertEqual(initial["status"], "succeeded")
        self.assertEqual(initial["day"], state["logical_date"])
        outcomes = {o["conversation_id"]: o for o in initial["outcomes"]}
        self.assertEqual(
            set(outcomes.keys()), {"c_lin_zhou", "c_lin_su", "c_lin_lu", "c_lin_xu"}
        )
        for o in outcomes.values():
            self.assertEqual(
                set(o.keys()),
                {"conversation_id", "consent_effective", "outcome", "message_count",
                 "observations_written", "dynamics_updated", "dynamics_frozen", "note"},
            )
            self.assertIn(o["outcome"], OUTCOMES)
        self.assertEqual(outcomes["c_lin_zhou"]["outcome"], "processed")
        self.assertEqual(outcomes["c_lin_su"]["outcome"], "processed")
        self.assertEqual(outcomes["c_lin_xu"]["outcome"], "processed")
        self.assertEqual(outcomes["c_lin_lu"]["outcome"], "processed")
        self.assertTrue(outcomes["c_lin_lu"]["consent_effective"])
        self.assertEqual(outcomes["c_lin_lu"]["message_count"], 2)
        counts = initial["counts"]
        self.assertEqual(counts["conversations_total"], 4)
        for key in OUTCOMES:
            self.assertIn(key, counts, f"job.counts top-level missing {key}")
        self.assertEqual(counts["processed"], 4)
        self.assertEqual(counts["skipped_not_effective"], 0)
        self.assertEqual(counts["skipped_no_messages"], 0)
        self.assertEqual(counts["frozen"], 0)
        self.assertEqual(counts["failed"], 0)
        self.assertEqual(counts["outcome_totals"]["processed"], 4)
        self.assertEqual(counts["outcome_totals"]["skipped_not_effective"], 0)
        self.assertIn("diagnostics", counts)
        job_text = json.dumps(initial, ensure_ascii=False)
        for internal in ("skipped_no_consent", "skipped_revoked", "skipped_friend", '"settled"'):
            self.assertNotIn(internal, job_text)

        # export contains no secrets
        exp = self.client.get("/api/admin/export")
        self.assertEqual(exp.status_code, 200)
        export = exp.json()
        for key in ("users", "conversations", "messages", "conversation_daily_features",
                    "conversation_dynamics", "jobs", "safety_events", "user_profiles"):
            self.assertIn(key, export)
        raw = exp.text
        for secret in ("password_hash", "salt", "token_hash", "pilove_session"):
            self.assertNotIn(secret, raw)
        dyn_before = {d["conversation_id"]: (d["presence"], d["opacity"]) for d in export["conversation_dynamics"]}
        feat_count_before = len(export["conversation_daily_features"])

        # repeat settlement same day: idempotent derivations, new job record
        r = self.client.post("/api/admin/settlement", json={})
        self.assertEqual(r.status_code, 200, r.text)
        job = r.json()["job"]
        self.assertEqual(job["day"], state["logical_date"])
        self.assertEqual(job["status"], "succeeded")
        self.assertEqual(len(r.json()["job"]["outcomes"]), 4)
        self.assertEqual(set(job.keys()) >= {"id", "day", "status", "outcomes", "counts"}, True)
        exp2 = self.client.get("/api/admin/export").json()
        dyn_after = {d["conversation_id"]: (d["presence"], d["opacity"]) for d in exp2["conversation_dynamics"]}
        self.assertEqual(dyn_before, dyn_after)
        self.assertEqual(feat_count_before, len(exp2["conversation_daily_features"]))
        jobs = self.client.get("/api/admin/jobs")
        self.assertEqual(jobs.status_code, 200)
        self.assertEqual(len(jobs.json()), 2)
        self.assertEqual(jobs.json()[0]["id"], job["id"])

        # skipped_no_messages: effective conversation with no messages/features in window
        r = self.client.post("/api/conversations", json={"target_user_id": "gu"})
        cid = r.json()["conversation_id"]
        self.assertEqual(self.client.put(f"/api/conversations/{cid}/match-consent").status_code, 200)
        self.login("gu")
        self.assertEqual(self.client.put(f"/api/conversations/{cid}/match-consent").status_code, 200)
        self.login("lin")
        r = self.client.post("/api/admin/settlement", json={})
        outcomes = {o["conversation_id"]: o for o in r.json()["job"]["outcomes"]}
        self.assertEqual(outcomes[cid]["outcome"], "skipped_no_messages")
        self.assertTrue(outcomes[cid]["consent_effective"])
        self.assertEqual(outcomes[cid]["message_count"], 0)
        self.assertFalse(outcomes[cid]["dynamics_frozen"])

        # time travel +1 day: logical date changes, /api/me reflects it; new settlement for tomorrow
        today = date.fromisoformat(state["logical_date"])
        tomorrow = (today + timedelta(days=1)).isoformat()
        r = self.client.post("/api/admin/time-travel", json={"date": "2026-13-40"})
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/api/admin/time-travel", json={"date": tomorrow})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"logical_date": tomorrow})
        self.assertEqual(self.client.get("/api/me").json()["logical_date"], tomorrow)
        su_before = {c["conversation_id"]: c["dynamics"] for c in self.client.get("/api/conversations").json()["items"]}["c_lin_su"]
        zhou_before = {c["conversation_id"]: c["dynamics"] for c in self.client.get("/api/conversations").json()["items"]}["c_lin_zhou"]
        r = self.client.post("/api/admin/settlement", json={})
        self.assertEqual(r.status_code, 200, r.text)
        job = r.json()["job"]
        self.assertEqual(job["day"], tomorrow)
        cards = {c["conversation_id"]: c["dynamics"] for c in self.client.get("/api/conversations").json()["items"]}
        self.assertEqual(cards["c_lin_su"]["computed_for_date"], tomorrow)
        self.assertLess(cards["c_lin_su"]["presence"], su_before["presence"])
        self.assertLess(cards["c_lin_su"]["opacity"], su_before["opacity"])
        # zhou (high-activity) stays clearly above su; presence can still decay slightly with recency
        self.assertGreater(cards["c_lin_zhou"]["presence"], 0.8)
        self.assertGreater(cards["c_lin_zhou"]["presence"], cards["c_lin_su"]["presence"])
        self.assertEqual(cards["c_lin_zhou"]["computed_for_date"], tomorrow)
        # explicit day argument works too
        r = self.client.post("/api/admin/settlement", json={"day": state["logical_date"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["job"]["day"], state["logical_date"])
        self.assertEqual(self.client.post("/api/admin/settlement", json={"day": "bad"}).status_code, 422)

        # reset: old cookie invalid, seed restored, logical date back to real today, single initial job
        old_cookie = self.client.cookies.get(COOKIE_NAME)
        self.assertTrue(old_cookie)
        r = self.client.post("/api/admin/reset")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"ok": True})
        stale = TestClient(self.app)
        r = stale.get("/api/me", headers={"Cookie": f"{COOKIE_NAME}={old_cookie}"})
        self.assertEqual(r.status_code, 401)
        self.login("lin")
        state2 = self.admin_state()
        self.assertEqual(len(state2["conversations"]), 4)
        self.assertEqual(len(state2["jobs"]), 1)
        self.assertEqual(state2["logical_date"], date.today().isoformat())
        self.assertEqual(
            {o["outcome"] for o in state2["jobs"][0]["outcomes"]},
            {"processed"},
        )

    def test_admin_permissions_and_api_errors_and_static_hosting(self) -> None:
        # unauthenticated admin -> 401
        self.logout()
        self.assertEqual(self.client.get("/api/admin/state").status_code, 401)
        self.assertEqual(self.client.post("/api/admin/settlement", json={}).status_code, 401)
        self.assertEqual(self.client.post("/api/admin/ai-harem-mode", json={"enabled": True}).status_code, 401)
        # non-admin -> 403
        r = self.client.post(
            "/api/auth/register",
            json={"display_name": "普通用户", "email": "plain@example.com", "password": "secret12"},
        )
        self.assertEqual(r.status_code, 201)
        r = self.client.get("/api/admin/state")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"]["code"], "admin_required")
        self.assertEqual(self.client.get("/api/admin/jobs").status_code, 403)
        self.assertEqual(self.client.post("/api/admin/reset").status_code, 403)
        self.assertEqual(self.client.post("/api/admin/ai-harem-mode", json={"enabled": True}).status_code, 403)
        # unknown /api/* -> JSON 404 (never SPA fallback)
        r = self.client.get("/api/definitely-not-real")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "not_found")
        self.assertTrue(r.headers.get("content-type", "").startswith("application/json"))
        # invalid JSON body -> 400
        r = self.client.post("/api/auth/login", content="{bad", headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "invalid_json")
        # static hosting (v1/web)
        self.client.cookies.clear()
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers.get("content-type", ""))
        r = self.client.get("/css/app.css")
        self.assertEqual(r.status_code, 200)
        r = self.client.get("/some/spa/route")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers.get("content-type", ""))
        r = self.client.get("/js/api.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("javascript", r.headers.get("content-type", "").lower())

    def test_non_participant_access_is_404(self) -> None:
        self.login("gu")
        for method, url, body in [
            ("get", "/api/conversations/c_lin_zhou", None),
            ("get", "/api/conversations/c_lin_zhou/messages", None),
            ("get", "/api/conversations/c_lin_zhou/topics", None),
            ("post", "/api/conversations/c_lin_zhou/messages", {"body": "偷看"}),
            ("put", "/api/conversations/c_lin_zhou/match-consent", {}),
            ("delete", "/api/conversations/c_lin_zhou/match-consent", None),
            ("post", "/api/conversations/c_lin_zhou/friend-request", {}),
            ("post", "/api/conversations/c_lin_zhou/hide", {}),
        ]:
            fn = getattr(self.client, method)
            r = fn(url, json=body) if body is not None and method in ("post", "put") else fn(url)
            self.assertEqual(r.status_code, 404, f"{method} {url}: {r.status_code} {r.text}")
            self.assertEqual(r.json()["error"]["code"], "conversation_not_found", f"{method} {url}")
        # unknown conversation path has no matching API route -> generic JSON 404
        r = self.client.post("/api/conversations/nope", json={})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "not_found")

    def test_seed_conversations_and_dynamics_values_for_lin(self) -> None:
        # recap of the seeded demo data narrative (CONTRACT §7.1)
        r = self.client.get("/api/conversations?scope=all")
        items = {c["conversation_id"]: c for c in r.json()["items"]}
        self.assertEqual(set(items.keys()), {"c_lin_zhou", "c_lin_su", "c_lin_lu", "c_lin_xu"})
        self.assertTrue(items["c_lin_zhou"]["consent"]["effective"])
        self.assertTrue(items["c_lin_su"]["consent"]["effective"])
        self.assertTrue(items["c_lin_xu"]["consent"]["effective"])
        self.assertTrue(items["c_lin_lu"]["consent"]["effective"])
        self.assertTrue(items["c_lin_zhou"]["consent"]["effective_since"].startswith(
            (date.today() - timedelta(days=8)).isoformat()
        ))
        # zhou has many messages, su has 2, lu has 2, xu has 6
        counts = {}
        for cid in items:
            msgs = self.client.get(f"/api/conversations/{cid}/messages?after_seq=0&limit=500").json()
            counts[cid] = len(msgs["messages"])
            self.assertEqual(msgs["last_seq"], counts[cid])
        self.assertEqual(counts, {"c_lin_zhou": 21, "c_lin_su": 2, "c_lin_lu": 2, "c_lin_xu": 6})
        # friend conversation still processed by settlement
        state = self.admin_state()
        outcomes = {o["conversation_id"]: o for o in state["jobs"][0]["outcomes"]}
        self.assertEqual(outcomes["c_lin_xu"]["outcome"], "processed")
        self.assertTrue(outcomes["c_lin_xu"]["consent_effective"])
        self.assertEqual(outcomes["c_lin_lu"]["outcome"], "processed")
        # admin state dynamics enum is canonical
        for conv in state["conversations"]:
            self.assertIn(conv["dynamics"]["state"], ("default", "active", "frozen", "friend"))
            self.assertIn(conv["friend_state"], ("none", "pending", "friends"))
            self.assertEqual(set(conv["dynamics"].keys()), DYNAMICS_KEYS)
        self.assertIn("friend", [c["dynamics"]["state"] for c in state["conversations"]])

    def test_profile_is_readonly_no_edit_endpoints(self) -> None:
        # No endpoint may edit the profile / answers / dimension values (red line).
        for method, url, payload in [
            ("put", "/api/profile/me", {}),
            ("post", "/api/profile/me", {}),
            ("put", "/api/me/profile", {}),
            ("put", "/api/me", {}),
            ("patch", "/api/me", {}),
            ("delete", "/api/questions/answers", None),
        ]:
            fn = getattr(self.client, method)
            r = fn(url, json=payload) if payload is not None else fn(url)
            self.assertEqual(r.status_code, 404, f"{method.upper()} {url} -> {r.status_code}")
            self.assertEqual(r.json()["error"]["code"], "not_found")
        # PUT /api/questions is also not an update endpoint
        r = self.client.put("/api/questions", json={"answers": {}})
        self.assertEqual(r.status_code, 404)

    def test_message_pagination_after_seq_edges(self) -> None:
        r = self.client.get("/api/conversations/c_lin_zhou/messages?after_seq=0&limit=5")
        self.assertEqual(r.status_code, 200)
        page = r.json()
        self.assertEqual([m["seq"] for m in page["messages"]], [1, 2, 3, 4, 5])
        self.assertEqual(page["last_seq"], 21)
        r = self.client.get("/api/conversations/c_lin_zhou/messages?after_seq=20")
        self.assertEqual([m["seq"] for m in r.json()["messages"]], [21])
        r = self.client.get("/api/conversations/c_lin_zhou/messages?after_seq=21")
        self.assertEqual(r.json(), {"messages": [], "last_seq": 21})
        r = self.client.get("/api/conversations/c_lin_zhou/messages?after_seq=999")
        self.assertEqual(r.json(), {"messages": [], "last_seq": 21})
        self.assertEqual(self.client.get("/api/conversations/c_lin_zhou/messages?after_seq=-1").status_code, 422)
        self.assertEqual(self.client.get("/api/conversations/c_lin_zhou/messages?limit=501").status_code, 422)
        for m in page["messages"]:
            self.assertEqual(set(m.keys()), MESSAGE_KEYS)

    def test_time_travel_back_and_validation(self) -> None:
        today = date.fromisoformat(self.client.get("/api/me").json()["logical_date"])
        plus2 = (today + timedelta(days=2)).isoformat()
        plus1 = (today + timedelta(days=1)).isoformat()
        self.assertEqual(self.client.post("/api/admin/time-travel", json={"date": plus2}).status_code, 200)
        self.assertEqual(self.client.get("/api/me").json()["logical_date"], plus2)
        self.assertEqual(self.client.post("/api/admin/time-travel", json={"date": plus1}).status_code, 200)
        self.assertEqual(self.client.get("/api/me").json()["logical_date"], plus1)
        self.assertEqual(self.admin_state()["logical_date"], plus1)
        for bad in ("2026-02-30", "20261226", "tomorrow", 20261226, None):
            r = self.client.post("/api/admin/time-travel", json={"date": bad})
            self.assertEqual(r.status_code, 422, f"date={bad!r}")
            self.assertEqual(r.json()["error"]["code"], "validation_error")
        self.assertEqual(self.client.post("/api/admin/time-travel", json={}).status_code, 422)
        # settlement without day defaults to the (travelled) logical date
        r = self.client.post("/api/admin/settlement", json={})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["job"]["day"], plus1)
        self.assertEqual(self.client.get("/api/me").json()["logical_date"], plus1)

    def test_logout_invalidates_session_cookie_and_bad_cookies_401(self) -> None:
        token = self.client.cookies.get(COOKIE_NAME)
        self.assertTrue(token)
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 200)
        self.client.cookies.clear()
        stale = TestClient(self.app)
        r = stale.get("/api/me", headers={"Cookie": f"{COOKIE_NAME}={token}"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["error"]["code"], "unauthenticated")
        r = stale.get("/api/me", headers={"Cookie": f"{COOKIE_NAME}=not-a-real-token"})
        self.assertEqual(r.status_code, 401)
        r = stale.get("/api/me")
        self.assertEqual(r.status_code, 401)
        r = stale.get("/api/conversations")
        self.assertEqual(r.status_code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
