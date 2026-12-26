"""Self-tests for the admin-only algorithm Lab endpoints (docs/v1/LAB.md).

Run from the repository root:

    python -m unittest discover -s v1/backend/tests -t .

Uses a private SQLite file under ``.tmp/`` and resets the demo state before
each test.  All internal fields (answers / dimension values / confidence /
scores / gate reasons) are allowed here because every endpoint under test is
``/api/admin/lab/*`` (admin-only); public endpoints are checked separately to
confirm they stay clean.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ALGO_REF = ROOT / "prototype" / "algo_ref"
for _p in (str(ROOT), str(ALGO_REF)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

TMP_DIR = ROOT / ".tmp"
TMP_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = TMP_DIR / f"backend_lab_{os.getpid()}.sqlite3"
for _suffix in ("", "-wal", "-shm"):
    try:
        Path(str(DB_PATH) + _suffix).unlink()
    except FileNotFoundError:
        pass

os.environ["PI_LOVE_DB_PATH"] = str(DB_PATH)
os.environ["PI_LOVE_SEED_ON_START"] = "1"
os.environ["PI_LOVE_ENABLE_DEMO_LOGIN"] = "1"

from starlette.testclient import TestClient  # noqa: E402

from v1.backend import db, services  # noqa: E402
from v1.backend.app import create_app  # noqa: E402
from v1.backend import engine_bridge as engine  # noqa: E402

OUTCOMES = ["processed", "skipped_no_messages", "skipped_not_effective", "frozen", "failed"]
REQUIRED_CONFIG_KEYS = [
    "min_conf_short", "min_conf_long", "min_long_days", "alpha_long", "alpha_mid",
    "half_life_short", "lambda_c", "lambda_v", "tau_compat", "lambda_k", "pi_min",
    "pi_max", "floor_presence", "opacity_floor", "w_a7", "w_l7", "w_recency",
    "w_mutual", "w_silent", "grace_days", "grace_presence", "recency_tau_days",
    "unconsented_presence", "default_opacity",
]
DIM_KEYS = {"key", "label", "family", "layer", "explainable", "complement"}
PROFILE_ENTRY_KEYS = {
    "key", "label", "family", "layer", "explainable", "complement",
    "value", "confidence", "n_obs", "updated_day", "days",
}
CARD_KEYS = {"presence", "opacity", "state", "computed_for_date"}
PLAN_ITEM_KEYS = {"candidate_id", "mode", "score", "c", "k", "pi", "gate_reasons"}
SCORE_KEYS = {
    "c", "k", "s", "pi", "c_raw", "c_values", "c_traits", "k_raw",
    "complement_terms", "gate_reasons",
}
CANDIDATE_KEYS = {
    "candidate_id", "display_name", "has_profile", "gate", "score", "in_plan",
    "mode", "reasons", "excluded_reason",
}
LAB_ENDPOINTS = [
    ("get", "/api/admin/lab/meta", None),
    ("get", "/api/admin/lab/users", None),
    ("get", "/api/admin/lab/profile/lin", None),
    ("get", "/api/admin/lab/recommendations?viewer=lin", None),
    ("get", "/api/admin/lab/conversations", None),
    ("get", "/api/admin/lab/conversation/c_lin_zhou", None),
    ("post", "/api/admin/lab/extract", {"conversation_id": "c_lin_zhou"}),
]
PUBLIC_FORBIDDEN_TOKENS = (
    '"score"', '"confidence"', "order_key", '"a7"', '"l7"', '"c_raw"', '"c_values"',
    '"k_raw"', '"complement_terms"', '"gate_reasons"', '"likert_value"', '"dimension_key"',
)


class LabSelfTest(unittest.TestCase):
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
        self.client.cookies.clear()
        self.login("lin")

    def tearDown(self) -> None:
        self.client.cookies.clear()

    # -- helpers -----------------------------------------------------------
    def login(self, user_id: str):
        r = self.client.post("/api/auth/demo", json={"user_id": user_id})
        self.assertEqual(r.status_code, 200, r.text)
        return r

    def logout(self) -> None:
        r = self.client.post("/api/auth/logout")
        self.assertEqual(r.status_code, 200, r.text)
        self.client.cookies.clear()

    def register_non_admin(self, email: str = "labuser@example.com") -> str:
        self.logout()
        r = self.client.post(
            "/api/auth/register",
            json={"display_name": "调试普通用户", "email": email, "password": "secret12"},
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["user"]["id"]

    def logical_date(self) -> str:
        r = self.client.get("/api/me")
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["logical_date"]

    def export_snapshot(self) -> str:
        r = self.client.get("/api/admin/export")
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        data.pop("exported_at", None)
        return json.dumps(data, sort_keys=True, ensure_ascii=False)

    def lab(self, method: str, path: str, **kwargs):
        fn = getattr(self.client, method)
        return fn(path, **kwargs)

    # -- 1. auth -----------------------------------------------------------
    def test_lab_requires_admin(self) -> None:
        # unauthenticated -> 401 unauthenticated
        self.logout()
        for method, url, body in LAB_ENDPOINTS:
            fn = getattr(self.client, method)
            r = fn(url, json=body) if body is not None else fn(url)
            self.assertEqual(r.status_code, 401, f"{method} {url}: {r.status_code} {r.text}")
            self.assertEqual(r.json()["error"]["code"], "unauthenticated", f"{method} {url}")
            self.assertTrue(r.headers.get("content-type", "").startswith("application/json"))
        # non-admin registered user -> 403 admin_required
        self.register_non_admin()
        for method, url, body in LAB_ENDPOINTS:
            fn = getattr(self.client, method)
            r = fn(url, json=body) if body is not None else fn(url)
            self.assertEqual(r.status_code, 403, f"{method} {url}: {r.status_code} {r.text}")
            self.assertEqual(r.json()["error"]["code"], "admin_required", f"{method} {url}")
            self.assertEqual(set(r.json()["error"].keys()) >= {"code", "message"}, True)
        # public endpoints stay public / unchanged for the non-admin
        r = self.client.get("/api/recommendations")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "onboarding_required")
        r = self.client.get("/api/conversations/c_lin_zhou")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "conversation_not_found")
        self.login("lin")
        self.assertEqual(self.client.get("/api/admin/lab/meta").status_code, 200)

    # -- 2. meta -----------------------------------------------------------
    def test_lab_meta_config_dimensions_and_labels(self) -> None:
        before = self.export_snapshot()
        r = self.client.get("/api/admin/lab/meta")
        self.assertEqual(r.status_code, 200, r.text)
        meta = r.json()
        self.assertIn("logical_date", meta)
        self.assertEqual(meta["logical_date"], self.logical_date())
        self.assertEqual(meta["engine"], "algo-ref.v1")
        self.assertEqual(meta["question_count"], 11)
        self.assertEqual(meta["outcome_values"], OUTCOMES)
        config = meta["config"]
        self.assertIsInstance(config, dict)
        for key in REQUIRED_CONFIG_KEYS:
            self.assertIn(key, config, f"meta.config missing {key}")
        self.assertEqual(config["default_opacity"], 1.0)
        self.assertEqual(config["grace_presence"], 0.6)
        self.assertEqual(config["unconsented_presence"], 0.5)
        self.assertAlmostEqual(config["tau_compat"], 0.55)
        dims = meta["dimensions"]
        self.assertEqual(len(dims), 41)
        self.assertEqual(len({d["key"] for d in dims}), 41)
        for d in dims:
            self.assertEqual(set(d.keys()), DIM_KEYS, f"dimension keys: {d}")
            self.assertIsInstance(d["key"], str)
            self.assertIsInstance(d["label"], str)
            self.assertTrue(d["label"])
            self.assertIn(d["layer"], ("short", "long"))
            self.assertIsInstance(d["explainable"], bool)
            self.assertIsInstance(d["complement"], bool)
        self.assertIn("values.family", {d["key"] for d in dims})
        labels = meta["gate_reason_labels"]
        self.assertIsInstance(labels, dict)
        for code in (
            "blocked", "reported", "value_redline", "expectation_conflict", "friend",
            "existing_chat", "hidden", "cooldown", "safety_restricted",
            "severe_conflict", "boundary_conflict",
        ):
            self.assertIn(code, labels, f"missing gate label {code}")
            self.assertTrue(labels[code])
        # legacy aliases are also mapped
        for alias in ("friend_exit_pool", "hidden_or_ended", "exposure_cooldown"):
            self.assertIn(alias, labels)
        # pure read: no DB writes
        self.assertEqual(before, self.export_snapshot())

    # -- 3. users ----------------------------------------------------------
    def test_lab_users_profile_stats_and_no_secret(self) -> None:
        r = self.client.get("/api/admin/lab/users")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(set(body.keys()), {"users"})
        users = body["users"]
        self.assertEqual(len(users), 10)
        self.assertEqual([u["id"] for u in users], ["lin", "zhou", "su", "lu", "xu", "gu", "bai", "wen", "jiang", "chen"])
        lin = users[0]
        self.assertEqual(
            set(lin.keys()),
            {
                "id", "display_name", "email", "is_admin", "is_seed",
                "onboarding_completed", "answered_count", "total", "profile_entries",
                "profile_coverage", "profile_confidence", "relationship_expectation",
                "matching_preference", "matching_enabled",
            },
        )
        self.assertEqual(lin["email"], "lin@demo.pilove.local")
        self.assertTrue(lin["is_admin"])
        self.assertTrue(lin["is_seed"])
        self.assertTrue(lin["onboarding_completed"])
        self.assertEqual(lin["answered_count"], 10)
        self.assertEqual(lin["total"], 11)
        self.assertGreater(lin["profile_entries"], 0)
        self.assertGreaterEqual(lin["profile_coverage"], 0.0)
        self.assertLessEqual(lin["profile_coverage"], 1.0)
        self.assertGreaterEqual(lin["profile_confidence"], 0.0)
        self.assertLessEqual(lin["profile_confidence"], 1.0)
        self.assertEqual(lin["relationship_expectation"], "open")
        self.assertEqual(lin["matching_preference"], {"stated_similarity": 0.5, "updated_at": None})
        # stats agree with the profile endpoint
        prof = self.client.get("/api/admin/lab/profile/lin").json()
        self.assertEqual(lin["profile_entries"], len(prof["profile"]["entries"]))
        self.assertEqual(lin["profile_coverage"], prof["profile"]["coverage"])
        self.assertEqual(lin["profile_confidence"], prof["profile"]["profile_confidence"])
        # never leaks secrets
        raw = r.text
        for secret in ("password_hash", "salt", "token_hash", "pilove_session"):
            self.assertNotIn(secret, raw)

        # a registered user with no questionnaire has zero/null profile stats
        new_id = self.register_non_admin()
        self.login("lin")
        users2 = self.client.get("/api/admin/lab/users").json()["users"]
        new = next(u for u in users2 if u["id"] == new_id)
        self.assertFalse(new["is_admin"])
        self.assertFalse(new["is_seed"])
        self.assertFalse(new["onboarding_completed"])
        self.assertEqual(new["answered_count"], 0)
        self.assertEqual(new["total"], 11)
        self.assertEqual(new["profile_entries"], 0)
        self.assertEqual(new["profile_coverage"], 0)
        self.assertEqual(new["profile_confidence"], 0)
        self.assertEqual(new["relationship_expectation"], "open")
        self.assertEqual(new["email"], "labuser@example.com")
        # public endpoints do not expose email / answers
        self.logout()
        self.client.post("/api/auth/demo", json={"user_id": "lin"})
        pub_users = self.client.get("/api/demo/users").json()
        for u in pub_users:
            self.assertEqual(set(u.keys()), {"id", "display_name", "avatar_url", "tagline"})
            self.assertNotIn("email", u)
        # public /api/recommendations remains leak-free even after lab access
        self.assert_public_clean()

    def assert_public_clean(self) -> None:
        r = self.client.get("/api/recommendations")
        self.assertEqual(r.status_code, 200, r.text)
        raw = r.text
        for token in PUBLIC_FORBIDDEN_TOKENS:
            self.assertNotIn(token, raw, f"public recommendations leaked {token}")
        self.assertNotIn("gate", raw)
        r = self.client.get("/api/conversations")
        self.assertEqual(r.status_code, 200)
        for token in ('"score"', '"confidence"', "order_key", '"a7"', '"l7"', '"c_raw"'):
            self.assertNotIn(token, r.text, f"public conversations leaked {token}")
        r = self.client.get("/api/conversations/c_lin_zhou/topics")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("score", r.text)

    # -- 4. profile --------------------------------------------------------
    def test_lab_profile_answers_entries_and_empty_profile(self) -> None:
        before = self.export_snapshot()
        r = self.client.get("/api/admin/lab/profile/lin")
        self.assertEqual(r.status_code, 200, r.text)
        p = r.json()
        self.assertEqual(
            set(p.keys()),
            {
                "user", "onboarding", "answers", "profile", "public_summary",
                "relationship_expectation", "matching_preference", "settled_days",
            },
        )
        self.assertEqual(set(p["user"].keys()), {"id", "display_name", "email", "is_admin", "is_seed", "matching_enabled"})
        self.assertEqual(p["user"]["id"], "lin")
        self.assertEqual(p["user"]["email"], "lin@demo.pilove.local")
        self.assertTrue(p["user"]["is_admin"])
        self.assertTrue(p["user"]["is_seed"])
        self.assertEqual(p["onboarding"], {"completed": True, "answered_count": 10, "total": 11})
        answers = p["answers"]
        self.assertEqual(len(answers), 10)
        self.assertEqual([a["question_id"] for a in answers], [f"Q{i:02d}" for i in range(1, 11)])
        for a in answers:
            self.assertEqual(set(a.keys()), {"question_id", "answer", "created_at"})
            self.assertTrue(a["created_at"])
        by_q = {a["question_id"]: a["answer"] for a in answers}
        self.assertEqual(by_q["Q01"], 7)
        self.assertEqual(by_q["Q02"], 6)
        self.assertEqual(by_q["Q06"], ["interests.outdoors", "interests.reading", "interests.music", "interests.travel"])
        self.assertEqual(by_q["Q07"], ["interests.reading", "interests.travel"])
        self.assertIsInstance(by_q["Q08"], int)
        self.assertNotIn("Q11", by_q)  # Q11 was skipped by lin
        prof = p["profile"]
        self.assertEqual(set(prof.keys()), {"entries", "coverage", "mean_confidence", "profile_confidence"})
        self.assertIsInstance(prof["entries"], list)
        self.assertGreater(len(prof["entries"]), 0)
        keys = [e["key"] for e in prof["entries"]]
        self.assertEqual(keys, sorted(keys), "entries should be sorted by key")
        self.assertEqual(len(set(keys)), len(keys))
        for e in prof["entries"]:
            self.assertEqual(set(e.keys()), PROFILE_ENTRY_KEYS, f"entry keys: {e}")
            self.assertTrue(e["key"])
            self.assertTrue(e["label"])
            self.assertIsInstance(e["explainable"], bool)
            self.assertIsInstance(e["complement"], bool)
            self.assertIsInstance(e["value"], (int, float))
            self.assertGreaterEqual(e["confidence"], 0.0)
            self.assertLessEqual(e["confidence"], 1.0)
            self.assertIsInstance(e["n_obs"], int)
            self.assertIsInstance(e["days"], list)
        music = next((e for e in prof["entries"] if e["key"] == "interests.music"), None)
        self.assertIsNotNone(music, "interests.music should be present")
        for k in ("value", "confidence", "n_obs", "updated_day", "days", "label", "family", "layer"):
            self.assertIn(k, music)
        self.assertGreaterEqual(prof["coverage"], 0.0)
        self.assertLessEqual(prof["coverage"], 1.0)
        self.assertGreaterEqual(prof["mean_confidence"], 0.0)
        self.assertLessEqual(prof["mean_confidence"], 1.0)
        self.assertGreater(prof["profile_confidence"], 0.0)
        self.assertEqual(set(p["public_summary"].keys()), {"public_tags", "public_line"})
        self.assertEqual(p["relationship_expectation"], "open")
        self.assertEqual(p["matching_preference"], {"stated_similarity": 0.5, "updated_at": None})
        self.assertIsInstance(p["settled_days"], list)
        self.assertIn(self.logical_date(), p["settled_days"])
        self.assertEqual(before, self.export_snapshot())

        # unknown user -> 404 user_not_found
        r = self.client.get("/api/admin/lab/profile/nobody")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "user_not_found")
        # registered user with no profile -> empty structures
        new_id = self.register_non_admin("emptyprofile@example.com")
        self.login("lin")
        r = self.client.get(f"/api/admin/lab/profile/{new_id}")
        self.assertEqual(r.status_code, 200, r.text)
        empty = r.json()
        self.assertEqual(empty["answers"], [])
        self.assertEqual(empty["profile"], {"entries": [], "coverage": 0, "mean_confidence": 0, "profile_confidence": 0})
        self.assertEqual(empty["public_summary"], {"public_tags": [], "public_line": ""})
        self.assertEqual(empty["settled_days"], [])
        self.assertFalse(empty["onboarding"]["completed"])
        self.assertEqual(empty["onboarding"]["answered_count"], 0)
        self.assertEqual(empty["user"]["email"], "emptyprofile@example.com")

    # -- 5. recommendations -------------------------------------------------
    def test_lab_recommendations_plan_gate_and_no_side_effects(self) -> None:
        # validation
        r = self.client.get("/api/admin/lab/recommendations")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"]["code"], "validation_error")
        r = self.client.get("/api/admin/lab/recommendations?viewer=nobody")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "user_not_found")
        new_id = self.register_non_admin("noprofile@example.com")
        self.login("lin")
        r = self.client.get(f"/api/admin/lab/recommendations?viewer={new_id}")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "profile_required")

        # public recommendations baseline (and DB snapshot)
        pub_before = self.client.get("/api/recommendations")
        self.assertEqual(pub_before.status_code, 200)
        public_ids = [it["candidate_id"] for it in pub_before.json()["items"]]
        self.assertEqual(public_ids, ["bai", "chen", "jiang", "wen", "gu"])
        export_before = self.export_snapshot()

        r = self.client.get("/api/admin/lab/recommendations?viewer=lin")
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(set(data.keys()), {"viewer", "date", "stated_similarity", "stated_preference", "plan", "candidates"})
        self.assertEqual(data["viewer"], {"id": "lin", "display_name": "林夏"})
        self.assertEqual(data["date"], self.logical_date())
        self.assertEqual(data["stated_similarity"], 0.5)
        self.assertAlmostEqual(data["stated_preference"], 0.0)
        plan = data["plan"]
        self.assertEqual(
            set(plan.keys()),
            {"requested_n", "user_confidence", "explore_ratio", "exploit_slots", "explore_slots", "items"},
        )
        self.assertIsInstance(plan["items"], list)
        plan_ids = [it["candidate_id"] for it in plan["items"]]
        self.assertEqual(plan_ids, public_ids, "lab plan.items order must equal public /api/recommendations order")
        for it in plan["items"]:
            self.assertEqual(set(it.keys()), PLAN_ITEM_KEYS, f"plan item keys: {it}")
            self.assertIn(it["mode"], ("exploit", "explore"))
            self.assertIsInstance(it["score"], (int, float))
            self.assertIsInstance(it["c"], (int, float))
            self.assertIsInstance(it["k"], (int, float))
            self.assertIsInstance(it["pi"], (int, float))
            self.assertIsInstance(it["gate_reasons"], list)

        # plan must match engine.rank_candidates directly (same gate/profiles/sim/today)
        conn = db.connect(DB_PATH)
        try:
            profiles = services.profiles_map(conn)
            gate = services.build_gate(conn, "lin")
            pref = services.get_matching_preference(conn, "lin")
            today = db.logical_date(conn)
            direct = engine.rank_candidates(
                "lin",
                profiles=profiles,
                gate=gate,
                stated_similarity=pref["stated_similarity"],
                today=today,
                limit=None,
            )
        finally:
            conn.close()
        self.assertEqual([x["candidate_id"] for x in direct["ranked"]], plan_ids)
        self.assertEqual(
            [x["candidate_id"] for x in direct["excluded"]],
            sorted(set(profiles) - {"lin"} - set(plan_ids)),
        )
        self.assertEqual(
            [x["candidate_id"] for x in direct["excluded"]],
            ["lu", "su", "xu", "zhou"],
        )
        # every profile user except viewer is represented in candidates
        expected_candidates = sorted(set(profiles) - {"lin"})
        cands = data["candidates"]
        cand_ids = [c["candidate_id"] for c in cands]
        self.assertEqual(cand_ids, expected_candidates)
        self.assertEqual(len(cands), 9)
        by_id = {c["candidate_id"]: c for c in cands}
        for cid, c in by_id.items():
            self.assertEqual(set(c.keys()), CANDIDATE_KEYS, f"candidate keys for {cid}: {c}")
            self.assertTrue(c["has_profile"], cid)
            self.assertTrue(c["display_name"], cid)
            self.assertEqual(set(c["gate"].keys()), {"passed", "reasons"})
            for rsn in c["gate"]["reasons"]:
                self.assertEqual(set(rsn.keys()), {"code", "label"})
                self.assertTrue(rsn["code"])
                self.assertTrue(rsn["label"])
        # gate failures: existing chats / friend
        for cid in ("zhou", "su", "lu"):
            self.assertFalse(by_id[cid]["gate"]["passed"], cid)
            self.assertEqual([r["code"] for r in by_id[cid]["gate"]["reasons"]], ["existing_chat"], cid)
            self.assertIsNone(by_id[cid]["score"], cid)
            self.assertFalse(by_id[cid]["in_plan"], cid)
            self.assertIsNone(by_id[cid]["mode"], cid)
            self.assertEqual(by_id[cid]["reasons"], [], cid)
            self.assertEqual(by_id[cid]["excluded_reason"], "existing_chat", cid)
        xu = by_id["xu"]
        self.assertFalse(xu["gate"]["passed"])
        xu_codes = [r["code"] for r in xu["gate"]["reasons"]]
        self.assertIn("friend", xu_codes)
        self.assertIn("existing_chat", xu_codes)
        self.assertEqual(xu["excluded_reason"], xu_codes[0])
        self.assertIsNone(xu["score"])
        self.assertFalse(xu["in_plan"])
        # in-plan candidates carry full score + public reasons
        for cid in plan_ids:
            c = by_id[cid]
            self.assertTrue(c["in_plan"], cid)
            self.assertTrue(c["gate"]["passed"], cid)
            self.assertEqual(c["gate"]["reasons"], [], cid)
            self.assertIsNone(c["excluded_reason"], cid)
            self.assertIn(c["mode"], ("exploit", "explore"), cid)
            self.assertEqual(set(c["score"].keys()), SCORE_KEYS, f"score keys {cid}: {c['score']}")
            score = c["score"]
            for k in ("c", "k", "s", "pi", "c_raw", "c_values", "c_traits", "k_raw"):
                self.assertIsInstance(score[k], (int, float), f"{cid}.{k}")
            self.assertIsInstance(score["complement_terms"], list)
            self.assertTrue(score["complement_terms"], cid)
            self.assertIsInstance(score["gate_reasons"], list)
            self.assertEqual(score["gate_reasons"], [], cid)
            self.assertTrue(c["reasons"], cid)
            for rsn in c["reasons"]:
                self.assertEqual(set(rsn.keys()), {"type", "label", "text"})
                self.assertIn(rsn["type"], ("common", "complement"))
                self.assertEqual(
                    rsn["label"], "可能的共同点" if rsn["type"] == "common" else "可能的互补点"
                )
                self.assertTrue(rsn["text"])
        gu = by_id["gu"]
        self.assertTrue(gu["in_plan"])
        self.assertEqual(gu["mode"], "exploit")
        self.assertGreater(gu["score"]["s"], 0.0)

        # internal fields live only in lab: public response unchanged & still clean
        pub_after = self.client.get("/api/recommendations")
        self.assertEqual(pub_after.json(), pub_before.json(), "lab must not affect public recommendations")
        for token in PUBLIC_FORBIDDEN_TOKENS:
            self.assertNotIn(token, pub_after.text)
        self.assertEqual(export_before, self.export_snapshot(), "lab recommendations must be read-only")

        # stated_similarity is reflected from the viewer's matching preference
        self.assertEqual(self.client.put("/api/me/matching-preference", json={"stated_similarity": 0.2}).status_code, 200)
        r = self.client.get("/api/admin/lab/recommendations?viewer=lin")
        self.assertEqual(r.json()["stated_similarity"], 0.2)
        self.assertAlmostEqual(r.json()["stated_preference"], 0.6)

    # -- 6. conversations ---------------------------------------------------
    def test_lab_conversations_list_and_detail(self) -> None:
        today = date.fromisoformat(self.logical_date())
        today_iso = today.isoformat()
        start_iso = (today - timedelta(days=7)).isoformat()
        end_iso = (today - timedelta(days=1)).isoformat()
        export_before = self.export_snapshot()

        # list
        r = self.client.get("/api/admin/lab/conversations")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(set(body.keys()), {"conversations"})
        convs = body["conversations"]
        self.assertEqual(len(convs), 4)
        self.assertEqual([c["id"] for c in convs], ["c_lin_zhou", "c_lin_su", "c_lin_lu", "c_lin_xu"])
        for c in convs:
            self.assertEqual(
                set(c.keys()),
                {
                    "id", "users", "is_friend", "friend_state", "consent_effective", "states",
                    "has_dynamics", "presence", "opacity", "dynamics_state", "computed_for_date",
                },
            )
            self.assertEqual(len(c["users"]), 2)
            for u in c["users"]:
                self.assertEqual(set(u.keys()), {"id", "display_name"})
                self.assertTrue(u["display_name"])
        by_id = {c["id"]: c for c in convs}
        zhou = by_id["c_lin_zhou"]
        self.assertEqual([u["id"] for u in zhou["users"]], ["lin", "zhou"])
        self.assertEqual([u["display_name"] for u in zhou["users"]], ["林夏", "周屿"])
        self.assertFalse(zhou["is_friend"])
        self.assertEqual(zhou["friend_state"], "none")
        self.assertTrue(zhou["consent_effective"])
        self.assertEqual(zhou["states"], {"lin": "active", "zhou": "active"})
        self.assertTrue(zhou["has_dynamics"])
        self.assertAlmostEqual(zhou["presence"], 0.954120983622811, places=9)
        self.assertAlmostEqual(zhou["opacity"], 0.9632967868982487, places=9)
        self.assertEqual(zhou["dynamics_state"], "active")
        self.assertEqual(zhou["computed_for_date"], today_iso)
        lu = by_id["c_lin_lu"]
        self.assertTrue(lu["consent_effective"])
        self.assertTrue(lu["has_dynamics"])
        self.assertEqual(lu["dynamics_state"], "active")
        self.assertGreater(lu["presence"], 0.5)
        self.assertEqual(lu["computed_for_date"], today_iso)
        xu = by_id["c_lin_xu"]
        self.assertTrue(xu["is_friend"])
        self.assertEqual(xu["friend_state"], "friends")
        self.assertTrue(xu["consent_effective"])
        self.assertTrue(xu["has_dynamics"])
        self.assertEqual(xu["dynamics_state"], "friend")
        self.assertEqual(xu["presence"], 1.0)
        self.assertEqual(xu["opacity"], 1.0)
        self.assertEqual(xu["computed_for_date"], today_iso)

        # detail: c_lin_zhou
        r = self.client.get("/api/admin/lab/conversation/c_lin_zhou")
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(
            set(d.keys()),
            {"conversation", "consent", "dynamics", "window", "features", "messages", "messages_truncated", "message_total"},
        )
        conv = d["conversation"]
        self.assertEqual(
            set(conv.keys()),
            {"id", "users", "created_at", "created_day", "is_friend", "friend_state", "states"},
        )
        self.assertEqual(conv["id"], "c_lin_zhou")
        self.assertEqual([u["display_name"] for u in conv["users"]], ["林夏", "周屿"])
        self.assertFalse(conv["is_friend"])
        self.assertEqual(conv["friend_state"], "none")
        self.assertEqual(conv["states"], {"lin": "active", "zhou": "active"})
        self.assertEqual(conv["created_day"], conv["created_at"][:10])
        consent = d["consent"]
        self.assertEqual(set(consent.keys()), {"effective", "effective_since", "frozen", "statuses"})
        self.assertTrue(consent["effective"])
        self.assertIsNotNone(consent["effective_since"])
        self.assertFalse(consent["frozen"])
        self.assertEqual(set(consent["statuses"].keys()), {"lin", "zhou"})
        for uid in ("lin", "zhou"):
            self.assertEqual(set(consent["statuses"][uid].keys()), {"status", "granted_at", "revoked_at"})
            self.assertEqual(consent["statuses"][uid]["status"], "granted")
            self.assertIsNone(consent["statuses"][uid]["revoked_at"])
            self.assertTrue(consent["statuses"][uid]["granted_at"])
        dyn = d["dynamics"]
        self.assertEqual(set(dyn.keys()), {"stored", "card"})
        self.assertIsInstance(dyn["stored"], dict)
        for k in ("presence", "opacity", "a7", "l7", "order_key", "is_frozen", "computed_for_date"):
            self.assertIn(k, dyn["stored"], f"stored dynamics missing {k}")
        self.assertAlmostEqual(dyn["stored"]["presence"], 0.954120983622811, places=9)
        self.assertEqual(set(dyn["card"].keys()), CARD_KEYS)
        self.assertEqual(dyn["card"]["state"], "active")
        self.assertAlmostEqual(dyn["card"]["presence"], 0.954120983622811, places=9)
        self.assertEqual(dyn["card"]["computed_for_date"], today_iso)
        self.assertEqual(d["window"], {"day": today_iso, "start": start_iso, "end": end_iso})
        features = d["features"]
        self.assertEqual(len(features), 6)
        dates = [f["feature_date"] for f in features]
        self.assertEqual(dates, sorted(dates), "features must be ascending by feature_date")
        self.assertEqual(dates[0], (today - timedelta(days=6)).isoformat())
        self.assertEqual(dates[-1], end_iso)
        for f in features:
            self.assertIn("status", f)
            self.assertIn("message_count", f)
            self.assertGreater(f["message_count"], 0)
            self.assertIn("observations", f)
            self.assertIsInstance(f["observations"], list)
            self.assertTrue(f["observations"])
            self.assertTrue(f["extraction_ok"])
            for k in ("behavior_score", "quality_score", "behavior", "conversation_state", "topics", "consent_epoch_started_at"):
                self.assertIn(k, f)
        msgs = d["messages"]
        self.assertEqual(len(msgs), 21)
        self.assertEqual(d["message_total"], 21)
        self.assertFalse(d["messages_truncated"])
        self.assertEqual([m["seq"] for m in msgs], list(range(1, 22)))
        for m in msgs:
            self.assertEqual(
                set(m.keys()),
                {"id", "seq", "sender_id", "sender_name", "created_at", "day", "eligible", "body"},
            )
            self.assertEqual(m["day"], m["created_at"][:10])
            self.assertIn(m["sender_name"], ("林夏", "周屿"))
            self.assertTrue(m["body"])
            self.assertTrue(m["eligible"], f"zhou messages in window/after effective_since should be eligible: {m}")
        self.assertEqual(sum(1 for m in msgs if m["eligible"]), 21)

        # detail: lu (account-level matching defaults ON; stored dynamics exist)
        r = self.client.get("/api/admin/lab/conversation/c_lin_lu")
        self.assertEqual(r.status_code, 200)
        dl = r.json()
        self.assertIsNotNone(dl["dynamics"]["stored"])
        self.assertEqual(dl["dynamics"]["card"]["state"], "active")
        self.assertTrue(dl["consent"]["effective"])
        self.assertIsNotNone(dl["consent"]["effective_since"])
        self.assertFalse(dl["consent"]["frozen"])
        self.assertEqual(set(dl["consent"]["statuses"].keys()), {"lin", "lu"})
        self.assertEqual(dl["consent"]["statuses"]["lin"]["status"], "granted")
        self.assertEqual(dl["consent"]["statuses"]["lu"]["status"], "granted")
        self.assertIsNotNone(dl["consent"]["statuses"]["lu"]["granted_at"])
        self.assertTrue(dl["features"])
        self.assertEqual(len(dl["messages"]), 2)
        self.assertEqual(dl["message_total"], 2)
        self.assertFalse(dl["messages_truncated"])
        self.assertEqual(sum(1 for m in dl["messages"] if m["eligible"]), 2)
        # detail: xu (friend + effective; stored row exists; card shows friend override)
        r = self.client.get("/api/admin/lab/conversation/c_lin_xu")
        self.assertEqual(r.status_code, 200)
        dx = r.json()
        self.assertTrue(dx["conversation"]["is_friend"])
        self.assertEqual(dx["conversation"]["friend_state"], "friends")
        self.assertIsNotNone(dx["dynamics"]["stored"])
        self.assertEqual(dx["dynamics"]["card"]["state"], "friend")
        self.assertEqual(dx["dynamics"]["card"]["presence"], 1.0)
        self.assertEqual(dx["dynamics"]["card"]["opacity"], 1.0)
        self.assertEqual(dx["dynamics"]["card"]["computed_for_date"], today_iso)
        self.assertEqual(len(dx["features"]), 3)
        self.assertEqual(len(dx["messages"]), 6)
        self.assertEqual(sum(1 for m in dx["messages"] if m["eligible"]), 6)
        self.assertEqual(dx["consent"]["statuses"]["lin"]["status"], "granted")
        self.assertEqual(dx["consent"]["statuses"]["xu"]["status"], "granted")

        # unknown conversation -> 404 conversation_not_found
        r = self.client.get("/api/admin/lab/conversation/nope")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "conversation_not_found")
        # pure read
        self.assertEqual(export_before, self.export_snapshot())

    # -- 7. extract preview --------------------------------------------------
    def test_lab_extract_eligibility_and_readonly(self) -> None:
        today = date.fromisoformat(self.logical_date())
        yesterday = (today - timedelta(days=1)).isoformat()
        day7 = (today - timedelta(days=7)).isoformat()
        day3 = (today - timedelta(days=3)).isoformat()
        export_before = self.export_snapshot()

        # validation
        for body in (
            {},
            {"conversation_id": ""},
            {"conversation_id": 123},
            {"conversation_id": "c_lin_zhou", "day": "not-a-date"},
            {"conversation_id": "c_lin_zhou", "day": "20261225"},
            {"conversation_id": "c_lin_zhou", "day": "2026-02-30"},
            {"conversation_id": "c_lin_zhou", "day": ""},
            {"conversation_id": "c_lin_zhou", "day": 20261226},
        ):
            r = self.client.post("/api/admin/lab/extract", json=body)
            self.assertEqual(r.status_code, 422, f"body={body!r}: {r.status_code} {r.text}")
            self.assertEqual(r.json()["error"]["code"], "validation_error")
        # invalid JSON body
        r = self.client.post("/api/admin/lab/extract", content="{bad", headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "invalid_json")
        # unknown conversation -> 404
        r = self.client.post("/api/admin/lab/extract", json={"conversation_id": "nope", "day": yesterday})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "conversation_not_found")

        def assert_ineligible(resp, reason: str) -> None:
            self.assertEqual(resp.status_code, 200, resp.text)
            j = resp.json()
            self.assertEqual(
                set(j.keys()),
                {"conversation_id", "day", "eligible", "reason", "provider", "message_count",
                 "message_ids", "raw", "validation", "persisted", "note"},
            )
            self.assertIs(j["eligible"], False)
            self.assertEqual(j["reason"], reason)
            self.assertIsNone(j["provider"])
            self.assertEqual(j["message_count"], 0)
            self.assertEqual(j["message_ids"], [])
            self.assertIsNone(j["raw"])
            self.assertIsNone(j["validation"])
            self.assertIs(j["persisted"], False)
            self.assertTrue(j["note"])

        # day omitted -> defaults to logical_date, which is outside the T-7..T-1 window
        r = self.client.post("/api/admin/lab/extract", json={"conversation_id": "c_lin_zhou"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["day"], today.isoformat())
        assert_ineligible(r, "day_outside_window")
        # explicit today / future / window start-1 -> day_outside_window
        for day in (today.isoformat(), (today + timedelta(days=1)).isoformat(), (today - timedelta(days=8)).isoformat()):
            r = self.client.post("/api/admin/lab/extract", json={"conversation_id": "c_lin_zhou", "day": day})
            assert_ineligible(r, "day_outside_window")
            self.assertEqual(r.json()["day"], day)
        # account-level matching defaults ON: lin<->lu now participates and has eligible messages
        r = self.client.post("/api/admin/lab/extract", json={"conversation_id": "c_lin_lu", "day": day3})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIs(r.json()["eligible"], True)
        self.assertGreaterEqual(r.json()["message_count"], 1)
        # effective conversation, day inside window but no messages on T-7 -> no_eligible_messages
        r = self.client.post("/api/admin/lab/extract", json={"conversation_id": "c_lin_zhou", "day": day7})
        assert_ineligible(r, "no_eligible_messages")
        r = self.client.post("/api/admin/lab/extract", json={"conversation_id": "c_lin_su", "day": yesterday})
        assert_ineligible(r, "no_eligible_messages")

        # eligible: c_lin_zhou yesterday has 4 messages (seq 18..21)
        r = self.client.post("/api/admin/lab/extract", json={"conversation_id": "c_lin_zhou", "day": yesterday})
        self.assertEqual(r.status_code, 200, r.text)
        j = r.json()
        self.assertIs(j["eligible"], True)
        self.assertIsNone(j["reason"])
        self.assertEqual(j["conversation_id"], "c_lin_zhou")
        self.assertEqual(j["day"], yesterday)
        self.assertEqual(j["provider"], "local")
        self.assertEqual(j["message_count"], 4)
        self.assertEqual(
            j["message_ids"], ["m_c_lin_zhou_18", "m_c_lin_zhou_19", "m_c_lin_zhou_20", "m_c_lin_zhou_21"]
        )
        raw = j["raw"]
        self.assertIsInstance(raw, dict)
        self.assertNotIn("input_message_ids", raw, "raw top-level must not include input_message_ids")
        self.assertIn("observations", raw)
        self.assertIn("conversation_state", raw)
        self.assertIn("topics", raw)
        self.assertIsInstance(raw["observations"], list)
        self.assertTrue(raw["observations"])
        self.assertIsInstance(raw["conversation_state"], dict)
        val = j["validation"]
        self.assertEqual(set(val.keys()), {"ok", "errors"})
        self.assertIs(val["ok"], True)
        self.assertEqual(val["errors"], [])
        self.assertIs(j["persisted"], False)
        self.assertTrue(j["note"])
        # message ids match the day's participant messages from the lab conversation view
        detail = self.client.get("/api/admin/lab/conversation/c_lin_zhou").json()
        expected_ids = [m["id"] for m in detail["messages"] if m["day"] == yesterday and m["eligible"]]
        self.assertEqual(j["message_ids"], expected_ids)
        # eligible preview for the friend conversation too (friend still processes)
        xu_day = (today - timedelta(days=1)).isoformat()
        r = self.client.post("/api/admin/lab/extract", json={"conversation_id": "c_lin_xu", "day": xu_day})
        self.assertEqual(r.status_code, 200)
        self.assertIs(r.json()["eligible"], True)
        self.assertGreaterEqual(r.json()["message_count"], 1)
        # both participants off -> conversation_not_effective (restore afterwards)
        self.client.put("/api/me/matching-enabled", json={"enabled": False})
        self.login("lu")
        self.client.put("/api/me/matching-enabled", json={"enabled": False})
        r = self.client.post("/api/admin/lab/extract", json={"conversation_id": "c_lin_lu", "day": day3})
        assert_ineligible(r, "conversation_not_effective")
        self.client.put("/api/me/matching-enabled", json={"enabled": True})
        self.login("lin")
        self.client.put("/api/me/matching-enabled", json={"enabled": True})

        # extract preview NEVER writes to the DB (no new job/features/messages/observations)
        self.assertEqual(export_before, self.export_snapshot(), "lab extract must not persist anything")
        jobs = self.client.get("/api/admin/jobs").json()
        self.assertEqual(len(jobs), 1)
        features = self.client.get("/api/admin/lab/conversation/c_lin_zhou").json()["features"]
        self.assertEqual(len(features), 6)

    # -- 8. static lab page + public cleanliness -----------------------------
    def test_lab_static_page_and_public_clean(self) -> None:
        self.client.cookies.clear()
        r = self.client.get("/lab.html")
        self.assertEqual(r.status_code, 200, r.text[:200])
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("<html", r.text.lower())
        r = self.client.get("/css/lab.css")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/css", r.headers.get("content-type", ""))
        r = self.client.get("/js/lab.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("javascript", r.headers.get("content-type", "").lower())
        # lab.html is publicly fetchable as a shell, but its data calls stay admin-only
        r = self.client.get("/api/admin/lab/meta")
        self.assertEqual(r.status_code, 401)
        # static fallback behaviour unchanged
        r = self.client.get("/some/spa/route")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers.get("content-type", ""))
        self.assertIn("pi-love", r.text.lower())
        r = self.client.get("/api/definitely-not-real")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "not_found")
        # public page still doesn't expose lab link content or internal fields to anonymous users
        self.login("lin")
        self.assert_public_clean()


if __name__ == "__main__":
    unittest.main(verbosity=2)
