"""Independent QA — v1.1 Lab (algorithm debug console) end-to-end acceptance.

Covers docs/v1/LAB.md:
  * `/api/admin/lab/*` admin-only (401 unauth / 403 non-admin, no data leak)
  * meta (config/dimensions 41/gate labels), users (lab-only email), profile
    (raw answers/entries/confidence/public_summary, no-profile user, 404)
  * recommendations?viewer=lin (candidates all profile users, gate reasons,
    plan/in_plan consistency, order matches public /api/recommendations,
    score fields only in lab, viewer errors)
  * conversations + conversation detail (consent/stored vs card/features/
    messages eligible computed from effective_since + window T-7..T-1)
  * extract preview (eligible / conversation_not_effective / day_outside_window
    / no_eligible_messages; raw+validation; NOT persisted — export signature
    unchanged; invalid day 422; unknown conv 404)
  * public DTO redline regression before/after lab calls + lab reads have no
    side effects on /api/admin/export or public responses

Run (repo root):
    python -m unittest v1.tests.test_lab_e2e -v
"""
from __future__ import annotations

import re
import time
import unittest
import uuid

from v1.tests.qa_support import (
    DEMO_IDS,
    FORBIDDEN_KEYS,
    V1Case,
    day_add,
    forbidden_key_hits,
    raw_token_hits,
    walk_keys,
)

SLEEP = 1.05  # seconds: timestamps are second-precision; separate events that must compare

C_ZHOU = "c_lin_zhou"
C_LU = "c_lin_lu"
QIDS = [f"Q{i:02d}" for i in range(1, 12)]

LAB_REQUIRED_CONFIG = (
    "min_conf_short", "min_conf_long", "min_long_days", "alpha_long", "alpha_mid",
    "half_life_short", "lambda_c", "lambda_v", "tau_compat", "lambda_k",
    "pi_min", "pi_max", "floor_presence", "opacity_floor",
    "w_a7", "w_l7", "w_recency", "w_mutual", "w_silent",
    "grace_days", "grace_presence", "recency_tau_days",
    "unconsented_presence", "default_opacity",
)
GATE_LABEL_KEYS = ("blocked", "reported", "value_redline", "expectation_conflict",
                   "friend", "existing_chat", "hidden", "cooldown")
CANONICAL_OUTCOMES = ["processed", "skipped_no_messages", "skipped_not_effective", "frozen", "failed"]
DIM_FAMILIES = {"values", "traits", "interests", "style", "state"}
DIM_LAYERS = {"long", "short", "mid"}

# Field names that only exist in admin-only lab responses / internal debug and must never appear
# in any public API response. (Base FORBIDDEN_KEYS from qa_support is also scanned.)
LAB_INTERNAL_KEYS = {
    "score", "c", "k", "s", "pi", "c_raw", "c_values", "c_traits", "k_raw",
    "complement_terms", "a7", "l7", "order_key", "confidence", "mutual_score",
    "recency_score", "silent_days", "grace_active", "is_frozen", "frozen_at",
    "last_message_day", "feature_date", "extraction_ok", "extraction_present",
    "extraction_errors", "observations", "behavior", "conversation_state",
    "consent_epoch_started_at", "stored", "card", "features", "candidates",
    "in_plan", "gate_reasons", "excluded_reason", "has_profile",
    "profile_confidence", "mean_confidence", "entries", "settled_days",
    "answers", "answer", "question_id", "eligible", "persisted", "message_ids",
    "validation", "provider", "raw", "window", "consent_effective",
    "has_dynamics", "dynamics_state", "profile_entries", "profile_coverage",
    "message_count", "behavior_score", "quality_score", "extraction_errors",
    "messages_truncated", "message_ids", "a7", "l7",
}


def _lab_key_hits(payload) -> list[str]:
    hits = []
    for path, key in walk_keys(payload):
        if str(key) in LAB_INTERNAL_KEYS:
            hits.append(f"{path}")
    return hits


class TestLabE2E(V1Case):
    # ------------------------------------------------------------------ helpers
    def lab_get(self, client, path: str, expect=200):
        r = client.get(path)
        self.assertStatus(r, expect, f"GET {path}")
        return r

    def lab_post(self, client, path: str, body: dict, expect=(200, 201)):
        r = client.post(path, json=body)
        self.assertStatus(r, expect, f"POST {path}")
        return r

    def reason_codes(self, reasons, ctx: str = "") -> list[str]:
        """gate.reasons is [{code,label}] per LAB (tolerant of legacy strings)."""
        codes: list[str] = []
        self.assertIsInstance(reasons, list, f"{ctx}: reasons must be a list")
        for r in reasons:
            if isinstance(r, dict):
                self.assertIn("code", r, f"{ctx}: gate reason object missing code: {r}")
                self.assertIn("label", r, f"{ctx}: gate reason object missing label: {r}")
                self.assertIsInstance(r["code"], str, ctx)
                self.assertTrue(r["code"], ctx)
                self.assertIsInstance(r["label"], str, ctx)
                self.assertTrue(r["label"], ctx)
                codes.append(r["code"])
            else:
                self.assertIsInstance(r, str, f"{ctx}: gate reason must be object or code string, got {r!r}")
                self.assertTrue(r, ctx)
                codes.append(r)
        return codes

    def export_body(self, admin) -> dict:
        data = self.export_data(admin)
        self.assertIsNotNone(data, "/api/admin/export must exist for lab no-persistence evidence")
        return {k: v for k, v in data.items() if k != "exported_at"}

    def public_paths(self, lin):
        return [
            "/api/me", "/api/questions", "/api/recommendations", "/api/recommendations/gu",
            "/api/conversations?scope=active", "/api/conversations?scope=history",
            "/api/conversations?scope=all",
            f"/api/conversations/{C_ZHOU}", f"/api/conversations/{C_ZHOU}/messages",
            f"/api/conversations/{C_ZHOU}/topics", "/api/contacts", "/api/me/blocks",
            "/api/me/matching-preference",
        ]

    def public_snapshot(self, lin) -> dict:
        snap = {}
        for p in self.public_paths(lin):
            rr = lin.get(p)
            self.assertStatus(rr, 200, f"GET {p}")
            snap[p] = rr.json()
        snap["/api/demo/users"] = self.h.base.get("/api/demo/users").json()
        return snap

    def assert_public_clean(self, snap: dict, responses: dict, ctx: str = ""):
        for path, payload in snap.items():
            fh = forbidden_key_hits(payload)
            lh = _lab_key_hits(payload)
            self.assertEqual(fh, [], f"{ctx} {path}: base forbidden keys leaked: {fh}")
            self.assertEqual(lh, [], f"{ctx} {path}: lab-internal keys leaked to public DTO: {lh}")
        for path, rr in responses.items():
            rt = raw_token_hits(rr.text)
            self.assertEqual(rt, [], f"{ctx} {path}: forbidden raw JSON keys leaked: {rt}")
            # raw answer / lab payload must not leak into public endpoints
            if path in ("/api/me", "/api/recommendations", "/api/recommendations/gu"):
                for qid in QIDS:
                    self.assertNotIn(f'"{qid}"', rr.text, f"{ctx} {path}: questionnaire id {qid} leaked")
            for marker in ('"entries"', '"observations"', '"a7"', '"l7"', '"mutual_score"', '"stored"'):
                self.assertNotIn(marker, rr.text, f"{ctx} {path}: lab-only marker {marker} leaked")

    # ================================================================ auth
    def test_lab_auth_401_403_and_no_data_leak(self):
        h = self.h
        lin = h.demo_client("lin")
        T = self.logical_date(lin)
        # non-admin user (registered, is_admin=0)
        nc = h.new_client()
        email = f"qa_lab_{uuid.uuid4().hex[:10]}@example.com"
        rr = nc.post("/api/auth/register", json={"display_name": "QA Lab 非管理员", "email": email, "password": "qa-secret-123"})
        self.assertStatus(rr, 201, "register non-admin user")

        gets = [
            "/api/admin/lab/meta",
            "/api/admin/lab/users",
            "/api/admin/lab/profile/lin",
            "/api/admin/lab/recommendations?viewer=lin",
            "/api/admin/lab/conversations",
            f"/api/admin/lab/conversation/{C_ZHOU}",
        ]
        posts = [("/api/admin/lab/extract", {"conversation_id": C_ZHOU, "day": T})]
        leak_markers = ("entries", "candidates", "stored", "observations", '"score"', "profile_confidence",
                        '"answers"', "lin@", "@demo", '"a7"', '"l7"')
        for who, client, status, code in (("unauthenticated", h.base, 401, "unauthenticated"),
                                          ("non-admin", nc, 403, "admin_required")):
            for path in gets:
                r = client.get(path)
                self.assertError(r, status, code, f"{who} GET {path}")
                body = r.json()
                self.assertEqual(set(body.keys()), {"error"}, f"{who} GET {path}: error envelope must contain only `error`")
                low = r.text
                for m in leak_markers:
                    self.assertNotIn(m, low, f"{who} GET {path}: lab data marker {m!r} leaked in error")
            for path, payload in posts:
                r = client.post(path, json=payload)
                self.assertError(r, status, code, f"{who} POST {path}")
                self.assertEqual(set(r.json().keys()), {"error"})
                for m in leak_markers:
                    self.assertNotIn(m, r.text, f"{who} POST {path}: lab data marker {m!r} leaked in error")

        # role check must run before body validation: invalid body still 401/403, not 422
        for who, client, status, code in (("unauthenticated", h.base, 401, "unauthenticated"),
                                          ("non-admin", nc, 403, "admin_required")):
            r = client.post("/api/admin/lab/extract", json={})
            self.assertError(r, status, code, f"{who} POST lab/extract with empty body (role check first)")
        # admin lin can access everything (sanity that the cookie/session itself is fine)
        self.assertStatus(lin.get("/api/admin/lab/meta"), 200, "admin GET lab/meta")
        # unknown lab route must not leak / must be 404 JSON
        r = lin.get("/api/admin/lab/does-not-exist")
        self.assertError(r, 404, None, "admin GET unknown lab route")

    # ================================================================ meta + users
    def test_lab_meta_and_users(self):
        h = self.h
        lin = h.demo_client("lin")
        me = lin.get("/api/me").json()
        T = me["logical_date"]

        meta_r = self.lab_get(lin, "/api/admin/lab/meta")
        meta = meta_r.json()
        for k in ("logical_date", "engine", "question_count", "outcome_values", "config", "dimensions", "gate_reason_labels"):
            self.assertIn(k, meta, f"meta missing {k}")
        self.assertEqual(meta["logical_date"], T)
        self.assertIsInstance(meta["engine"], str)
        self.assertTrue(meta["engine"])
        self.assertEqual(meta["question_count"], 11)
        self.assertEqual(meta["outcome_values"], CANONICAL_OUTCOMES)
        cfg = meta["config"]
        self.assertIsInstance(cfg, dict)
        missing = [k for k in LAB_REQUIRED_CONFIG if k not in cfg]
        self.assertEqual(missing, [], f"meta.config missing required keys: {missing}")
        for k in LAB_REQUIRED_CONFIG:
            v = cfg[k]
            self.assertIsInstance(v, (int, float), f"config.{k} should be numeric, got {v!r}")
            self.assertNotIsInstance(v, bool, f"config.{k} should be numeric (not bool)")
        # dimensions registry: 41 entries with stable shape
        dims = meta["dimensions"]
        self.assertIsInstance(dims, list)
        self.assertEqual(len(dims), 41, f"dimensions count: {len(dims)}")
        keys = [d.get("key") for d in dims]
        self.assertEqual(len(set(keys)), len(keys), "duplicate dimension keys")
        for d in dims:
            for k in ("key", "label", "family", "layer", "explainable", "complement"):
                self.assertIn(k, d, f"dimension missing {k}: {d!r}")
            self.assertIsInstance(d["key"], str)
            self.assertIsInstance(d["label"], str)
            self.assertTrue(d["label"])
            self.assertIn(d["family"], DIM_FAMILIES, f"unexpected family: {d}")
            self.assertIn(d["layer"], DIM_LAYERS, f"unexpected layer: {d}")
            self.assertTrue(d["key"].startswith(d["family"] + "."), f"dimension key/family mismatch: {d}")
            self.assertIsInstance(d["explainable"], bool)
            self.assertIsInstance(d["complement"], bool)
        self.assertTrue({"values.family", "values.growth", "interests.music", "style.communication"}.issubset(set(keys)))
        gate_labels = meta["gate_reason_labels"]
        self.assertIsInstance(gate_labels, dict)
        for k in GATE_LABEL_KEYS:
            self.assertIn(k, gate_labels, f"gate_reason_labels missing {k}")
            self.assertIsInstance(gate_labels[k], str)
            self.assertTrue(gate_labels[k])

        # users list
        ur = self.lab_get(lin, "/api/admin/lab/users")
        data = ur.json()
        self.assertIn("users", data)
        users = data["users"]
        self.assertIsInstance(users, list)
        self.assertEqual(len(users), 10, "after reset there should be exactly 10 seed users")
        self.assertEqual({u["id"] for u in users}, set(DEMO_IDS))
        for u in users:
            required = {"id", "display_name", "email", "is_admin", "is_seed", "onboarding_completed",
                        "answered_count", "total", "profile_entries", "profile_coverage", "profile_confidence",
                        "relationship_expectation", "matching_preference"}
            self.assertTrue(required.issubset(u.keys()), f"lab user missing keys: {sorted(required - set(u.keys()))}")
            self.assertIsInstance(u["email"], str)
            self.assertIn("@", u["email"])
            self.assertIsInstance(u["onboarding_completed"], bool)
            self.assertIsInstance(u["total"], int)
            self.assertEqual(u["total"], 11)
            self.assertIsInstance(u["answered_count"], int)
            self.assertIsInstance(u["matching_preference"], dict)
            self.assertTrue({"stated_similarity", "updated_at"}.issubset(u["matching_preference"].keys()))
        lin_u = next(u for u in users if u["id"] == "lin")
        self.assertIs(lin_u["is_admin"], True)
        self.assertIs(lin_u["is_seed"], True)
        self.assertIs(lin_u["onboarding_completed"], True)
        self.assertEqual(lin_u["answered_count"], 10)
        self.assertIsInstance(lin_u["profile_entries"], int)
        self.assertGreater(lin_u["profile_entries"], 0)
        self.assertIsInstance(lin_u["profile_coverage"], (int, float))
        self.assertIsInstance(lin_u["profile_confidence"], (int, float))
        self.assertTrue(0.0 <= lin_u["profile_coverage"] <= 1.0)
        self.assertTrue(0.0 <= lin_u["profile_confidence"] <= 1.0)
        self.assertEqual(lin_u["display_name"], "林夏")
        # emails are lab-only: public demo users / public me never expose them
        self.assertNotIn("email", me)
        self.assertNotIn("email", lin.get("/api/me").text.lower())
        self.assertNotIn("email", h.base.get("/api/demo/users").text.lower())
        self.assertNotIn("@", h.base.get("/api/demo/users").text)

        # a registered user without onboarding/profile appears in lab users with zeroed profile stats
        email2 = f"qa_lab_{uuid.uuid4().hex[:10]}@example.com"
        nc = h.new_client()
        rr = nc.post("/api/auth/register", json={"display_name": "QA 空画像", "email": email2, "password": "qa-secret-123"})
        self.assertStatus(rr, 201)
        nme = nc.get("/api/me").json()
        uid = nme["user"]["id"]
        self.assertNotIn("email", nme["user"])
        users2 = self.lab_get(lin, "/api/admin/lab/users").json()["users"]
        self.assertEqual(len(users2), 11)
        nu = next(u for u in users2 if u["id"] == uid)
        self.assertEqual(nu["email"], email2)
        self.assertIs(nu["is_admin"], False)
        self.assertIs(nu["is_seed"], False)
        self.assertIs(nu["onboarding_completed"], False)
        self.assertEqual(nu["answered_count"], 0)
        self.assertEqual(nu["total"], 11)
        self.assertIn(nu["profile_entries"], (0, None))
        self.assertIn(nu["profile_coverage"], (0, 0.0, None))
        self.assertIn(nu["profile_confidence"], (0, 0.0, None))

    # ================================================================ profile
    def test_lab_profile(self):
        h = self.h
        lin = h.demo_client("lin")
        me = lin.get("/api/me").json()
        T = me["logical_date"]
        qkinds = {q["id"]: q["kind"] for q in lin.get("/api/questions").json()["questions"]}

        pr = self.lab_get(lin, "/api/admin/lab/profile/lin")
        p = pr.json()
        for k in ("user", "onboarding", "answers", "profile", "public_summary",
                  "relationship_expectation", "matching_preference", "settled_days"):
            self.assertIn(k, p, f"lab profile missing {k}")
        self.assertEqual(p["user"]["id"], "lin")
        self.assertEqual(p["user"]["display_name"], "林夏")
        self.assertIn("@", p["user"]["email"])
        self.assertIs(p["user"]["is_admin"], True)
        self.assertIs(p["user"]["is_seed"], True)
        self.assertEqual(p["onboarding"], {"completed": True, "answered_count": 10, "total": 11})

        # raw answers: 10 entries, sorted by question_id, raw values typed per question kind
        answers = p["answers"]
        self.assertIsInstance(answers, list)
        self.assertEqual(len(answers), 10, f"lin raw answers count: {len(answers)}")
        qids = [a["question_id"] for a in answers]
        self.assertEqual(qids, sorted(qids), "answers must be sorted by question_id")
        self.assertEqual(len(set(qids)), len(qids))
        for a in answers:
            self.assertEqual(set(a.keys()) >= {"question_id", "answer", "created_at"}, True, f"answer keys: {a}")
            self.assertIn(a["question_id"], qkinds)
            kind = qkinds[a["question_id"]]
            val = a["answer"]
            if kind == "likert":
                self.assertIsInstance(val, (int, float))
                self.assertTrue(1 <= val <= 7, f"likert raw value out of range: {a}")
            elif kind == "slider":
                self.assertIsInstance(val, (int, float))
                self.assertTrue(0.0 <= val <= 1.0, f"slider raw value out of range: {a}")
            elif kind in ("multi_select", "multi_select_selected_only"):
                self.assertIsInstance(val, list, f"multi_select raw answer should be a list: {a}")
                self.assertTrue(all(isinstance(x, str) for x in val))
            elif kind == "open_text":
                self.assertIsInstance(val, str)
            self.assertIsInstance(a["created_at"], str)

        prof = p["profile"]
        for k in ("entries", "coverage", "mean_confidence", "profile_confidence"):
            self.assertIn(k, prof, f"profile missing {k}")
        entries = prof["entries"]
        self.assertIsInstance(entries, list)
        self.assertGreater(len(entries), 0, "lin profile entries must be non-empty")
        dim_keys = {d["key"] for d in self.lab_get(lin, "/api/admin/lab/meta").json()["dimensions"]}
        entry_keys = {"key", "label", "family", "layer", "explainable", "complement",
                      "value", "confidence", "n_obs", "updated_day", "days"}
        seen = set()
        for e in entries:
            self.assertTrue(entry_keys.issubset(e.keys()), f"entry missing keys: {sorted(entry_keys - set(e.keys()))}")
            self.assertIn(e["key"], dim_keys, f"entry key not in registry: {e['key']}")
            self.assertNotIn(e["key"], seen)
            seen.add(e["key"])
            self.assertIsInstance(e["label"], str)
            self.assertIsInstance(e["n_obs"], int)
            self.assertGreaterEqual(e["n_obs"], 0)
            self.assertIsInstance(e["days"], list)
            for d in e["days"]:
                self.assertRegex(d, r"^\d{4}-\d{2}-\d{2}$")
            if e["updated_day"] is not None:
                self.assertRegex(e["updated_day"], r"^\d{4}-\d{2}-\d{2}$")
            if e["n_obs"] > 0:
                self.assertIsInstance(e["value"], (int, float))
                self.assertIsInstance(e["confidence"], (int, float))
        for k in ("coverage", "mean_confidence", "profile_confidence"):
            self.assertIsInstance(prof[k], (int, float), f"profile.{k}")
            self.assertTrue(0.0 <= prof[k] <= 1.0, f"profile.{k} out of [0,1]: {prof[k]}")
        # lab profile mirrors public summary without exposing raw answers there
        self.assertEqual(p["public_summary"], me["profile_summary"])
        self.assertEqual(p["relationship_expectation"], me["relationship_expectation"])
        self.assertEqual(p["matching_preference"], me["matching_preference"])
        self.assertEqual(set(p["public_summary"].keys()), {"public_tags", "public_line"})
        self.assertIsInstance(p["settled_days"], list)
        self.assertTrue(all(isinstance(d, str) for d in p["settled_days"]))
        self.assertIn(T, p["settled_days"], f"seed settlement day should be in settled_days: {p['settled_days']}")
        # raw answers are lab-only
        self.assertIn('"answers"', pr.text)
        self.assertIn('"confidence"', pr.text)

        # registered user without profile: empty structure with zeros (LAB §1.3), not an error
        email = f"qa_lab_{uuid.uuid4().hex[:10]}@example.com"
        nc = h.new_client()
        rr = nc.post("/api/auth/register", json={"display_name": "QA 无画像", "email": email, "password": "qa-secret-123"})
        self.assertStatus(rr, 201)
        uid = nc.get("/api/me").json()["user"]["id"]
        er = self.lab_get(lin, f"/api/admin/lab/profile/{uid}")
        ep = er.json()
        self.assertEqual(ep["onboarding"], {"completed": False, "answered_count": 0, "total": 11})
        self.assertEqual(ep["answers"], [])
        self.assertEqual(set(ep["profile"].keys()), {"entries", "coverage", "mean_confidence", "profile_confidence"})
        self.assertEqual(ep["profile"]["entries"], [])
        self.assertEqual(ep["profile"]["coverage"], 0)
        self.assertEqual(ep["profile"]["mean_confidence"], 0)
        self.assertEqual(ep["profile"]["profile_confidence"], 0)
        self.assertEqual(ep["public_summary"], {"public_tags": [], "public_line": ""})
        self.assertEqual(ep["settled_days"], [])
        self.assertEqual(ep["relationship_expectation"], "open")
        self.assertEqual(ep["matching_preference"], {"stated_similarity": 0.5, "updated_at": None})

        # unknown user -> 404 user_not_found
        self.assertError(lin.get("/api/admin/lab/profile/no_such_user_xyz"), 404, "user_not_found",
                         "lab profile unknown user")

    # ================================================================ recommendations
    def test_lab_recommendations_plan_gates_and_public_order(self):
        h = self.h
        lin = h.demo_client("lin")
        T = self.logical_date(lin)
        meta = self.lab_get(lin, "/api/admin/lab/meta").json()
        dim_keys = {d["key"] for d in meta["dimensions"]}
        gate_labels = meta["gate_reason_labels"]

        r = self.lab_get(lin, "/api/admin/lab/recommendations?viewer=lin")
        data = r.json()
        for k in ("viewer", "date", "stated_similarity", "stated_preference", "plan", "candidates"):
            self.assertIn(k, data, f"lab recommendations missing {k}")
        self.assertEqual(data["viewer"]["id"], "lin")
        self.assertEqual(data["viewer"].get("display_name"), "林夏")
        self.assertEqual(data["date"], T)
        self.assertEqual(data["stated_similarity"], 0.5)
        self.assertAlmostEqual(data["stated_preference"], 0.0, places=9)
        # score fields are admin-only and MUST be present in lab (contrast with public)
        self.assertIn('"score"', r.text)
        self.assertIn('"gate"', r.text)

        cands = data["candidates"]
        self.assertIsInstance(cands, list)
        expected_ids = {"zhou", "su", "lu", "xu", "gu", "bai", "wen", "jiang", "chen"}
        self.assertEqual({c["candidate_id"] for c in cands}, expected_ids,
                         f"candidates must cover all profile users except viewer: {[c['candidate_id'] for c in cands]}")
        self.assertEqual(len(cands), len(expected_ids))
        cand_by_id = {}
        for c in cands:
            req = {"candidate_id", "display_name", "has_profile", "gate", "score", "in_plan", "mode", "reasons", "excluded_reason"}
            self.assertTrue(req.issubset(c.keys()), f"candidate missing keys: {sorted(req - set(c.keys()))}")
            self.assertIs(c["has_profile"], True, c["candidate_id"])
            self.assertIsInstance(c["gate"], dict)
            self.assertIn("passed", c["gate"])
            self.assertIn("reasons", c["gate"])
            self.assertIsInstance(c["gate"]["passed"], bool)
            self.assertIsInstance(c["gate"]["reasons"], list)
            cand_by_id[c["candidate_id"]] = c
        # gate failures with explicit reasons (LAB: gate.reasons = [{code,label}], excluded_reason = first code)
        for cid, expected_prefixes in (("xu", {"friend", "existing_chat"}), ("zhou", {"existing_chat"}),
                                       ("su", {"existing_chat"}), ("lu", {"existing_chat"})):
            c = cand_by_id[cid]
            self.assertIs(c["gate"]["passed"], False, f"{cid} should fail gate (friend/existing chat)")
            raw_reasons = c["gate"]["reasons"]
            codes = self.reason_codes(raw_reasons, cid)
            self.assertTrue(expected_prefixes.issubset(set(codes)),
                            f"{cid} gate reason codes: {codes} (expected {expected_prefixes})")
            for r in raw_reasons:
                if isinstance(r, dict) and r["code"] in gate_labels:
                    self.assertEqual(r["label"], gate_labels[r["code"]],
                                     f"{cid}: gate reason label for {r['code']} should match meta.gate_reason_labels")
            self.assertIsNone(c["score"], f"{cid}: gate-failed candidate must have score=null")
            self.assertIs(c["in_plan"], False, cid)
            self.assertIsNone(c["mode"], cid)
            self.assertEqual(c["reasons"], [], cid)
            self.assertEqual(c["excluded_reason"], codes[0], f"{cid}: excluded_reason = first gate reason code")
            self.assertIsInstance(c["excluded_reason"], str, cid)
            self.assertTrue(c["excluded_reason"], cid)
        passed_ids = ("gu", "bai", "wen", "jiang", "chen")
        score_keys = {"c", "k", "s", "pi", "c_raw", "c_values", "c_traits", "k_raw", "complement_terms", "gate_reasons"}
        for cid in passed_ids:
            c = cand_by_id[cid]
            self.assertIs(c["gate"]["passed"], True, f"{cid} should pass gate: {c['gate']}")
            self.assertEqual(self.reason_codes(c["gate"]["reasons"], cid), [], cid)
            self.assertIsInstance(c["score"], dict, cid)
            self.assertTrue(score_keys.issubset(c["score"].keys()),
                            f"{cid} score missing keys: {sorted(score_keys - set(c['score'].keys()))}")
            for k in ("c", "k", "s", "pi", "c_raw", "c_values", "c_traits", "k_raw"):
                self.assertIsInstance(c["score"][k], (int, float), f"{cid}.score.{k}")
                self.assertTrue(0.0 <= c["score"][k] <= 1.0, f"{cid}.score.{k} out of [0,1]: {c['score'][k]}")
            self.assertIsInstance(c["score"]["complement_terms"], list)
            self.assertTrue(all(isinstance(x, str) for x in c["score"]["complement_terms"]))
            self.assertEqual(c["score"]["gate_reasons"], [], cid)
            self.assertIs(c["in_plan"], True, f"{cid} passes gate and should be in plan")
            self.assertIn(c["mode"], ("exploit", "explore"), cid)
            self.assertIsNone(c["excluded_reason"], cid)
            self.assertIsInstance(c["reasons"], list)
            for rsn in c["reasons"]:
                self.assertEqual(set(rsn.keys()), {"type", "label", "text"}, f"{cid} reason keys: {rsn}")
                self.assertIn(rsn["type"], ("common", "complement"))
                self.assertEqual(rsn["label"], {"common": "可能的共同点", "complement": "可能的互补点"}[rsn["type"]])
                self.assertIsInstance(rsn["text"], str)
                self.assertTrue(rsn["text"])

        # plan shape
        plan = data["plan"]
        for k in ("requested_n", "user_confidence", "explore_ratio", "exploit_slots", "explore_slots", "items"):
            self.assertIn(k, plan, f"plan missing {k}")
        for k in ("requested_n", "exploit_slots", "explore_slots"):
            self.assertIsInstance(plan[k], int, f"plan.{k}")
        self.assertGreater(plan["requested_n"], 0)
        self.assertLessEqual(plan["exploit_slots"] + plan["explore_slots"], plan["requested_n"],
                             f"plan slots budget cannot exceed requested_n: {plan}")
        self.assertLessEqual(len(plan["items"]), plan["exploit_slots"] + plan["explore_slots"],
                             f"planned items cannot exceed exploit+explore slots: {plan}")
        self.assertIsInstance(plan["user_confidence"], (int, float))
        self.assertIsInstance(plan["explore_ratio"], (int, float))
        self.assertTrue(0.0 <= plan["explore_ratio"] <= 1.0)
        items = plan["items"]
        self.assertIsInstance(items, list)
        self.assertLessEqual(len(items), plan["requested_n"])
        plan_ids = []
        for it in items:
            req = {"candidate_id", "mode", "score", "c", "k", "pi", "gate_reasons"}
            self.assertTrue(req.issubset(it.keys()), f"plan item missing keys: {sorted(req - set(it.keys()))}")
            cid = it["candidate_id"]
            plan_ids.append(cid)
            self.assertIn(cid, cand_by_id, f"plan item {cid} not in candidates")
            cand = cand_by_id[cid]
            self.assertIs(cand["in_plan"], True, f"plan item {cid} must have candidate.in_plan=true")
            self.assertEqual(cand["mode"], it["mode"], f"{cid} mode mismatch between plan and candidate")
            self.assertIn(it["mode"], ("exploit", "explore"))
            self.assertIsInstance(it["score"], (int, float))
            self.assertEqual(it["score"], cand["score"]["s"], f"{cid}: plan.score must equal candidate.score.s")
            self.assertEqual(it["c"], cand["score"]["c"], cid)
            self.assertEqual(it["k"], cand["score"]["k"], cid)
            self.assertEqual(it["pi"], cand["score"]["pi"], cid)
            # LAB: plan.items[].gate_reasons and score.gate_reasons are code string arrays
            gate_codes = self.reason_codes(cand["gate"]["reasons"], cid)
            self.assertTrue(all(isinstance(x, str) for x in it["gate_reasons"]),
                            f"{cid}: plan gate_reasons must be code strings: {it['gate_reasons']!r}")
            self.assertEqual(it["gate_reasons"], gate_codes, cid)
            self.assertTrue(all(isinstance(x, str) for x in cand["score"]["gate_reasons"]),
                            f"{cid}: score.gate_reasons must be code strings")
            self.assertEqual(cand["score"]["gate_reasons"], gate_codes, cid)
        self.assertEqual(len(plan_ids), len(set(plan_ids)), "duplicate candidate in plan")
        self.assertEqual(set(plan_ids), {cid for cid, c in cand_by_id.items() if c["in_plan"]},
                         "in_plan flags and plan.items must agree")
        exploit_n = sum(1 for it in items if it["mode"] == "exploit")
        explore_n = sum(1 for it in items if it["mode"] == "explore")
        self.assertLessEqual(exploit_n, plan["exploit_slots"])
        self.assertLessEqual(explore_n, plan["explore_slots"])

        # plan order must match public /api/recommendations candidate order (prefix if public shorter)
        pub = lin.get("/api/recommendations")
        self.assertStatus(pub, 200, "GET /api/recommendations")
        public_ids = [x["candidate_id"] for x in pub.json()["items"]]
        self.assertTrue(set(public_ids).issubset(set(plan_ids)),
                        f"public candidates {public_ids} must be in plan {plan_ids}")
        self.assertEqual(plan_ids[:len(public_ids)], public_ids,
                         f"plan order {plan_ids} must match public order {public_ids} (prefix)")
        self.assertEqual(len(public_ids), 5, f"lin public candidates: {public_ids}")
        print(f"\n[OBS] lab plan ids={plan_ids} public ids={public_ids} requested_n={plan['requested_n']} "
              f"slots=exploit{plan['exploit_slots']}/explore{plan['explore_slots']}")

        # stated_similarity change reflected in stated_preference = 1 - 2*stated_similarity
        rr = lin.put("/api/me/matching-preference", json={"stated_similarity": 0.8})
        self.assertIn(rr.status_code, (200, 201), "PUT matching-preference 0.8")
        d2 = self.lab_get(lin, "/api/admin/lab/recommendations?viewer=lin").json()
        self.assertEqual(d2["stated_similarity"], 0.8)
        self.assertAlmostEqual(d2["stated_preference"], 1 - 2 * 0.8, places=9)
        rr = lin.put("/api/me/matching-preference", json={"stated_similarity": 0.5})
        self.assertIn(rr.status_code, (200, 201), "restore matching-preference 0.5")

        # viewer errors: unknown -> 404 user_not_found; no profile -> 409 profile_required
        self.assertError(lin.get("/api/admin/lab/recommendations?viewer=no_such_user_xyz"),
                         404, "user_not_found", "lab recommendations unknown viewer")
        email = f"qa_lab_{uuid.uuid4().hex[:10]}@example.com"
        nc = h.new_client()
        self.assertStatus(nc.post("/api/auth/register", json={"display_name": "QA 无画像 viewer", "email": email,
                                                              "password": "qa-secret-123"}), 201)
        uid = nc.get("/api/me").json()["user"]["id"]
        self.assertError(lin.get(f"/api/admin/lab/recommendations?viewer={uid}"),
                         409, "profile_required", "lab recommendations viewer without profile")

    # ================================================================ conversations
    def test_lab_conversations_overview_and_detail(self):
        h = self.h
        lin = h.demo_client("lin")
        T = self.logical_date(lin)
        win_start, win_end = day_add(T, -7), day_add(T, -1)

        lr = self.lab_get(lin, "/api/admin/lab/conversations")
        convs = lr.json().get("conversations")
        self.assertIsInstance(convs, list)
        overview = {c["id"]: c for c in convs}
        self.assertTrue({C_ZHOU, C_LU, "c_lin_su", "c_lin_xu"}.issubset(overview.keys()),
                        f"lab conversations list: {sorted(overview)}")
        for c in convs:
            req = {"id", "users", "is_friend", "friend_state", "consent_effective", "states",
                   "has_dynamics", "presence", "opacity", "dynamics_state", "computed_for_date"}
            self.assertTrue(req.issubset(c.keys()), f"lab conversation overview missing keys: {sorted(req - set(c.keys()))}")
            self.assertIsInstance(c["users"], list)
            for u in c["users"]:
                self.assertTrue({"id", "display_name"}.issubset(u.keys()))
            self.assertIsInstance(c["is_friend"], bool)
            self.assertIsInstance(c["consent_effective"], bool)
            self.assertIsInstance(c["has_dynamics"], bool)
        oz = overview[C_ZHOU]
        self.assertIs(oz["is_friend"], False)
        self.assertEqual(oz["friend_state"], "none")
        self.assertIs(oz["consent_effective"], True)
        self.assertEqual(set(oz["states"].values()), {"active"})
        self.assertIs(oz["has_dynamics"], True)
        self.assertEqual(oz["dynamics_state"], "active")
        self.assertIsInstance(oz["presence"], (int, float))
        self.assertIsInstance(oz["opacity"], (int, float))
        self.assertEqual(oz["computed_for_date"], T)
        ol = overview[C_LU]
        self.assertIs(ol["consent_effective"], True)
        self.assertIs(ol["has_dynamics"], True)
        ox = overview["c_lin_xu"]
        self.assertIs(ox["is_friend"], True)
        self.assertEqual(ox["friend_state"], "friends")
        self.assertIs(ox["consent_effective"], True)

        # detail: c_lin_zhou
        dr = self.lab_get(lin, f"/api/admin/lab/conversation/{C_ZHOU}")
        d = dr.json()
        for k in ("conversation", "consent", "dynamics", "window", "features", "messages"):
            self.assertIn(k, d, f"lab conversation detail missing {k}")
        cv = d["conversation"]
        for k in ("id", "users", "created_at", "created_day", "is_friend", "friend_state", "states"):
            self.assertIn(k, cv, f"detail.conversation missing {k}")
        self.assertEqual(cv["id"], C_ZHOU)
        self.assertEqual({u["id"] for u in cv["users"]}, {"lin", "zhou"})
        self.assertIs(cv["is_friend"], False)
        self.assertEqual(cv["friend_state"], "none")
        self.assertEqual(cv["states"], {"lin": "active", "zhou": "active"})
        self.assertRegex(cv["created_day"], r"^\d{4}-\d{2}-\d{2}$")
        consent = d["consent"]
        for k in ("effective", "effective_since", "frozen", "statuses"):
            self.assertIn(k, consent, f"detail.consent missing {k}")
        self.assertIs(consent["effective"], True)
        self.assertIsInstance(consent["effective_since"], str)
        self.assertIs(consent["frozen"], False)
        for uid in ("lin", "zhou"):
            st = consent["statuses"][uid]
            self.assertEqual(st["status"], "granted")
            self.assertIsInstance(st["granted_at"], str)
            self.assertIsNone(st["revoked_at"])
        # stored vs card
        dyn = d["dynamics"]
        self.assertEqual(set(dyn.keys()), {"stored", "card"})
        stored = dyn["stored"]
        self.assertIsInstance(stored, dict)
        sreq = {"presence", "opacity", "order_key", "computed_for_date", "is_frozen", "frozen_at",
                "a7", "l7", "mutual_score", "last_message_day", "silent_days", "recency_score",
                "grace_active", "created_day"}
        self.assertTrue(sreq.issubset(stored.keys()), f"stored dynamics missing keys: {sorted(sreq - set(stored.keys()))}")
        self.assertIsInstance(stored["presence"], (int, float))
        self.assertIsInstance(stored["opacity"], (int, float))
        self.assertIsInstance(stored["order_key"], (int, float))
        self.assertEqual(stored["computed_for_date"], T)
        self.assertIs(stored["is_frozen"], False)
        self.assertIsNone(stored["frozen_at"])
        self.assertIsInstance(stored["a7"], (int, float))
        self.assertIsInstance(stored["l7"], (int, float))
        self.assertIsInstance(stored["mutual_score"], (int, float))
        self.assertIsInstance(stored["silent_days"], int)
        self.assertIsInstance(stored["recency_score"], (int, float))
        self.assertIsInstance(stored["grace_active"], bool)
        self.assertRegex(stored["created_day"], r"^\d{4}-\d{2}-\d{2}$")
        if stored["last_message_day"] is not None:
            self.assertRegex(stored["last_message_day"], r"^\d{4}-\d{2}-\d{2}$")
        card = dyn["card"]
        self.assertEqual(set(card.keys()), {"presence", "opacity", "state", "computed_for_date"})
        self.assertEqual(card["state"], "active")
        self.assertEqual(card["computed_for_date"], T)
        # lab card == public card (same viewer)
        pub_card = self.card(lin, C_ZHOU)
        self.assertEqual(card, pub_card["dynamics"], "lab dynamics.card must equal the public card dynamics")
        self.assertEqual(consent["effective_since"], pub_card["consent"]["effective_since"])
        # no new messages -> no live recency boost; stored values should be the card values
        self.assertAlmostEqual(stored["presence"], card["presence"], places=9,
                               msg="with no messages after settlement, stored presence should equal card")
        self.assertAlmostEqual(stored["opacity"], card["opacity"], places=9)
        # window
        win = d["window"]
        self.assertEqual(win["day"], T)
        self.assertEqual(win["start"], win_start)
        self.assertEqual(win["end"], win_end)
        # features (all persisted daily features, ascending)
        feats = d["features"]
        self.assertIsInstance(feats, list)
        self.assertGreater(len(feats), 0, "seed c_lin_zhou should have persisted features")
        fdates = [f["feature_date"] for f in feats]
        self.assertEqual(fdates, sorted(fdates), "features must be ordered by feature_date asc")
        freq = {"feature_date", "status", "message_count", "behavior_score", "quality_score",
                "extraction_ok", "extraction_present", "extraction_errors",
                "consent_epoch_started_at", "observations", "behavior", "conversation_state", "topics"}
        for f in feats:
            self.assertTrue(freq.issubset(f.keys()), f"feature missing keys: {sorted(freq - set(f.keys()))}")
            self.assertRegex(f["feature_date"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertTrue(win_start <= f["feature_date"] <= win_end, f"feature date outside window: {f['feature_date']}")
            self.assertIsInstance(f["message_count"], int)
            self.assertIsInstance(f["extraction_ok"], bool)
            self.assertIsInstance(f["extraction_errors"], list)
            self.assertIsInstance(f["observations"], list)
            self.assertIsInstance(f["behavior"], dict)
            self.assertIsInstance(f["conversation_state"], dict)
            self.assertIsInstance(f["topics"], list)
            self.assertIsInstance(f["extraction_present"], bool)
            self.assertEqual(f["consent_epoch_started_at"], consent["effective_since"])
        # messages: all, seq asc, eligible = effective && day in window && created_at >= effective_since
        msgs = d["messages"]
        self.assertIsInstance(msgs, list)
        self.assertGreater(len(msgs), 0)
        seqs = [m["seq"] for m in msgs]
        self.assertEqual(seqs, sorted(seqs))
        mreq = {"id", "seq", "sender_id", "sender_name", "created_at", "day", "eligible", "body"}
        for m in msgs:
            self.assertTrue(mreq.issubset(m.keys()), f"lab message missing keys: {sorted(mreq - set(m.keys()))}")
            self.assertEqual(m["day"], m["created_at"][:10])
            self.assertRegex(m["day"], r"^\d{4}-\d{2}-\d{2}$")
            exp_eligible = bool(consent["effective"] and win_start <= m["day"] <= win_end
                                and m["created_at"] >= (consent["effective_since"] or ""))
            self.assertEqual(m["eligible"], exp_eligible, f"eligible mismatch for message {m['seq']}: {m}")
            self.assertIsInstance(m["body"], str)
        self.assertIn('"a7"', dr.text)
        self.assertIn('"stored"', dr.text)

        # detail: c_lin_lu (default-on matching): stored dynamics, in-window messages eligible
        dl = self.lab_get(lin, f"/api/admin/lab/conversation/{C_LU}").json()
        self.assertIs(dl["consent"]["effective"], True)
        self.assertIsInstance(dl["consent"]["effective_since"], str)
        self.assertEqual(dl["consent"]["statuses"]["lin"]["status"], "granted")
        self.assertEqual(dl["consent"]["statuses"]["lu"]["status"], "granted")
        self.assertIsNotNone(dl["dynamics"]["stored"], "default-on conversation must have stored dynamics")
        self.assertEqual(dl["dynamics"]["card"]["state"], "active")
        self.assertEqual(dl["dynamics"]["card"], self.card(lin, C_LU)["dynamics"])
        self.assertTrue(dl["features"], "default-on conversation should have persisted features")
        self.assertTrue(len(dl["messages"]) > 0, "seed c_lin_lu should keep its messages")
        self.assertTrue(all(m["eligible"] is True for m in dl["messages"]),
                        "in-window messages are eligible under default-on matching")
        self.assertEqual(dl["window"], {"day": T, "start": win_start, "end": win_end})

        # unknown / illegal conversation id -> 404 conversation_not_found
        for bad in ("c_does_not_exist", "nope"):
            self.assertError(lin.get(f"/api/admin/lab/conversation/{bad}"), 404, "conversation_not_found",
                             f"lab conversation unknown id {bad}")

    def test_lab_conversation_eligibility_matrix(self):
        """默认开启匹配：窗口内参与者消息 eligible；窗口外（当天）消息不 eligible。"""
        h = self.h
        lin = h.demo_client("lin")
        gu = h.demo_client("gu")
        T = self.logical_date(lin)
        cid, _ = self.create_conv(lin, "gu")
        pre = self.send(lin, cid, "同意前消息：eligible 应为 false")
        time.sleep(SLEEP)
        self.grant(lin, cid)
        gv = self.grant(gu, cid)
        eff = gv["effective_since"]
        self.assertTrue(eff)
        time.sleep(SLEEP)
        post = self.send(lin, cid, "同意后消息：窗口内且 >= effective_since，eligible 应为 true")
        T1 = day_add(T, 1)
        self.time_travel(lin, T1)
        today_msg = self.send(lin, cid, "窗口外（当天）消息：eligible 应为 false")

        d = self.lab_get(lin, f"/api/admin/lab/conversation/{cid}").json()
        self.assertEqual(d["window"], {"day": T1, "start": day_add(T1, -7), "end": day_add(T1, -1)})
        self.assertIs(d["consent"]["effective"], True)
        self.assertEqual(d["consent"]["effective_since"], eff)
        msgs = {m["id"]: m for m in d["messages"]}
        self.assertEqual(set(msgs.keys()), {pre["id"], post["id"], today_msg["id"]})
        self.assertIs(msgs[pre["id"]]["eligible"], True,
                      "default-on matching backfills the window (no consent cutoff)")
        self.assertIs(msgs[post["id"]]["eligible"], True, "in-window participant message must be eligible")
        self.assertIs(msgs[today_msg["id"]]["eligible"], False, "message on logical_date (outside T-7..T-1) must be ineligible")
        self.assertEqual(msgs[today_msg["id"]]["day"], T1)
        self.assertIsNone(d["dynamics"]["stored"])
        self.assertEqual(d["dynamics"]["card"], {"presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": None})

        # extract preview for day T (in window): both messages sent on T count (backfill semantics)
        xr = self.lab_post(lin, "/api/admin/lab/extract", {"conversation_id": cid, "day": T})
        x = xr.json()
        self.assertIs(x["eligible"], True, f"extract day T should be eligible: {x}")
        self.assertIsNone(x["reason"])
        self.assertEqual(x["message_count"], 2)
        self.assertEqual(x["message_ids"], [pre["id"], post["id"]])
        self.assertIs(x["persisted"], False)
        # today (T1) is outside the window T1-7..T1-1
        xr2 = self.lab_post(lin, "/api/admin/lab/extract", {"conversation_id": cid, "day": T1}).json()
        self.assertIs(xr2["eligible"], False)
        self.assertEqual(xr2["reason"], "day_outside_window")

    # ================================================================ extract preview
    def test_lab_extract_preview_gates_and_no_persist(self):
        h = self.h
        lin = h.demo_client("lin")
        bai = h.demo_client("bai")
        T = self.logical_date(lin)

        # effective conversation with no messages at all -> no_eligible_messages for an in-window day
        cid_n, _ = self.create_conv(lin, "bai")
        self.grant(lin, cid_n)
        self.grant(bai, cid_n)
        # pick an eligible day from c_lin_zhou messages
        detail0 = self.lab_get(lin, f"/api/admin/lab/conversation/{C_ZHOU}").json()
        elig_days = sorted({m["day"] for m in detail0["messages"] if m["eligible"]})
        self.assertTrue(elig_days, "seed c_lin_zhou should have eligible messages")
        target = elig_days[-1]
        expected_ids = [m["id"] for m in detail0["messages"] if m["day"] == target and m["eligible"]]
        self.assertTrue(expected_ids)

        exp_before = self.export_body(lin)
        feats_before = detail0["features"]

        # ---- eligible preview: effective + in-window day + messages on that day
        xr = self.lab_post(lin, "/api/admin/lab/extract", {"conversation_id": C_ZHOU, "day": target})
        x = xr.json()
        req = {"conversation_id", "day", "eligible", "reason", "provider", "message_count",
               "message_ids", "raw", "validation", "persisted", "note"}
        self.assertTrue(req.issubset(x.keys()), f"extract response missing keys: {sorted(req - set(x.keys()))}")
        self.assertEqual(x["conversation_id"], C_ZHOU)
        self.assertEqual(x["day"], target)
        self.assertIs(x["eligible"], True, f"extract for eligible day {target}: {x}")
        self.assertIsNone(x["reason"])
        self.assertEqual(x["provider"], "local", "no LLM env configured -> provider must be 'local'")
        self.assertEqual(x["message_count"], len(expected_ids))
        self.assertEqual(x["message_ids"], expected_ids, "message_ids must be the eligible messages on that day (seq order)")
        self.assertIs(x["persisted"], False)
        self.assertTrue(any(token in str(x.get("note", "")) for token in ("不落库", "不写库", "预览")),
                        f"extract note should state that nothing is persisted: {x.get('note')!r}")
        raw = x["raw"]
        self.assertIsInstance(raw, dict, "eligible preview must return raw extraction JSON")
        self.assertIn("observations", raw)
        self.assertIsInstance(raw["observations"], list)
        self.assertIn("conversation_state", raw)
        self.assertIsInstance(raw["conversation_state"], dict)
        self.assertIn("topics", raw)
        self.assertIsInstance(raw["topics"], list)
        val = x["validation"]
        self.assertIsInstance(val, dict)
        self.assertIn("ok", val)
        self.assertIn("errors", val)
        self.assertIsInstance(val["ok"], bool)
        self.assertIsInstance(val["errors"], list)
        self.assertIs(val["ok"], True, f"local preview extraction must pass validate_extraction: {val}")
        self.assertEqual(val["errors"], [])

        # retry is deterministic / idempotent (no side effects)
        xr_again = self.lab_post(lin, "/api/admin/lab/extract", {"conversation_id": C_ZHOU, "day": target}).json()
        self.assertEqual(xr_again, x, "repeated extract preview must be identical (idempotent, pure read)")

        # ---- both switches off -> conversation_not_effective, raw null, no extraction
        lin.put("/api/me/matching-enabled", json={"enabled": False})
        lu = h.demo_client("lu")
        lu.put("/api/me/matching-enabled", json={"enabled": False})
        xu = self.lab_post(lin, "/api/admin/lab/extract", {"conversation_id": C_LU, "day": day_add(T, -1)}).json()
        self.assertIs(xu["eligible"], False)
        self.assertEqual(xu["reason"], "conversation_not_effective")
        self.assertIsNone(xu["raw"])
        self.assertEqual(xu["message_count"], 0)
        self.assertIs(xu["persisted"], False)
        self.assertIn(xu.get("message_ids", []), ([], None))
        lu.put("/api/me/matching-enabled", json={"enabled": True})
        lin.put("/api/me/matching-enabled", json={"enabled": True})

        # ---- day outside window (today T and T-8)
        for bad_day, label in ((T, "today"), (day_add(T, -8), "before window")):
            xo = self.lab_post(lin, "/api/admin/lab/extract", {"conversation_id": C_ZHOU, "day": bad_day}).json()
            self.assertIs(xo["eligible"], False, label)
            self.assertEqual(xo["reason"], "day_outside_window", f"{label}: {xo}")
            self.assertIsNone(xo["raw"])
            self.assertEqual(xo["message_count"], 0)
            self.assertIs(xo["persisted"], False)

        # ---- effective but no messages on an in-window day -> no_eligible_messages
        xn = self.lab_post(lin, "/api/admin/lab/extract", {"conversation_id": cid_n, "day": day_add(T, -1)}).json()
        self.assertIs(xn["eligible"], False, f"{xn}")
        self.assertEqual(xn["reason"], "no_eligible_messages", f"{xn}")
        self.assertIsNone(xn["raw"])
        self.assertEqual(xn["message_count"], 0)
        self.assertIs(xn["persisted"], False)

        # ---- omitted / null day defaults to logical_date -> outside window
        for payload, label in (({"conversation_id": C_ZHOU}, "omitted day"),
                               ({"conversation_id": C_ZHOU, "day": None}, "null day")):
            xd = self.lab_post(lin, "/api/admin/lab/extract", payload, expect=(200,)).json()
            self.assertEqual(xd["day"], T, label)
            self.assertIs(xd["eligible"], False, label)
            self.assertEqual(xd["reason"], "day_outside_window", label)
            self.assertIs(xd["persisted"], False, label)

        # ---- invalid day / missing or invalid conversation_id / unknown conversation
        for payload, label in (
            ({"conversation_id": C_ZHOU, "day": "2026-13-40"}, "invalid date"),
            ({"conversation_id": C_ZHOU, "day": "not-a-date"}, "malformed date"),
            ({"conversation_id": C_ZHOU, "day": ""}, "empty date"),
            ({"conversation_id": C_ZHOU, "day": 20261226}, "non-string date"),
            ({"conversation_id": "", "day": target}, "empty conversation_id"),
            ({"conversation_id": 123, "day": target}, "non-string conversation_id"),
            ({"conversation_id": None, "day": target}, "null conversation_id"),
        ):
            rr = lin.post("/api/admin/lab/extract", json=payload)
            self.assertError(rr, 422, "validation_error", f"lab extract {label}")
        self.assertError(lin.post("/api/admin/lab/extract", json={"day": T}),
                         422, "validation_error", "lab extract missing conversation_id")
        self.assertError(lin.post("/api/admin/lab/extract", json={"conversation_id": "c_nope", "day": target}),
                         404, "conversation_not_found", "lab extract unknown conversation")

        # ---- NOT persisted: export tables unchanged, features unchanged, messages unchanged
        exp_after = self.export_body(lin)
        self.assertEqual(exp_after, exp_before,
                         "lab extract preview (and all failed previews) must NOT change any DB table")
        detail1 = self.lab_get(lin, f"/api/admin/lab/conversation/{C_ZHOU}").json()
        self.assertEqual(detail1["features"], feats_before, "extract preview must not add/change daily features")
        self.assertEqual(detail1["messages"], detail0["messages"], "extract preview must not change messages")
        self.assertEqual(self.card(lin, C_ZHOU)["dynamics"], detail0["dynamics"]["card"],
                         "extract preview must not change the card/dynamics")

    # ================================================================ public redline + no side effects
    def test_lab_public_redline_and_readonly_no_side_effects(self):
        h = self.h
        lin = h.demo_client("lin")
        T = self.logical_date(lin)
        # before snapshots
        paths = self.public_paths(lin)
        resp_before = {p: lin.get(p) for p in paths}
        for p, rr in resp_before.items():
            self.assertStatus(rr, 200, f"GET {p}")
        demo_before = h.base.get("/api/demo/users")
        snap_before = {p: rr.json() for p, rr in resp_before.items()}
        snap_before["/api/demo/users"] = demo_before.json()
        exp_before = self.export_body(lin)

        # lab reads (all GETs + one eligible extract preview + one blocked preview) — must be pure reads
        self.lab_get(lin, "/api/admin/lab/meta").json()
        self.lab_get(lin, "/api/admin/lab/users").json()
        self.lab_get(lin, "/api/admin/lab/profile/lin").json()
        rec_r = self.lab_get(lin, "/api/admin/lab/recommendations?viewer=lin")
        self.assertIn('"score"', rec_r.text, "lab recommendations should expose internal scores to admins")
        self.lab_get(lin, "/api/admin/lab/conversations").json()
        det = self.lab_get(lin, f"/api/admin/lab/conversation/{C_ZHOU}")
        self.assertIn('"a7"', det.text, "lab conversation detail should expose internal a7/l7 to admins")
        self.lab_get(lin, f"/api/admin/lab/conversation/{C_LU}").json()
        elig_day = sorted({m["day"] for m in det.json()["messages"] if m["eligible"]})[-1]
        self.lab_post(lin, "/api/admin/lab/extract", {"conversation_id": C_ZHOU, "day": elig_day})
        self.lab_post(lin, "/api/admin/lab/extract", {"conversation_id": C_LU, "day": day_add(T, -1)})

        # after snapshots
        resp_after = {p: lin.get(p) for p in paths}
        demo_after = h.base.get("/api/demo/users")
        snap_after = {p: rr.json() for p, rr in resp_after.items()}
        snap_after["/api/demo/users"] = demo_after.json()

        # 1) public DTOs (before AND after) carry no score/confidence/order_key/a7/l7/raw answers/lab fields
        self.assert_public_clean(snap_before, resp_before, "before-lab")
        self.assert_public_clean(snap_after, resp_after, "after-lab")
        # explicit spot checks (redline wording)
        me_after = lin.get("/api/me")
        rec_after = lin.get("/api/recommendations")
        conv_after = lin.get(f"/api/conversations/{C_ZHOU}")
        for name, rr in (("me", me_after), ("recommendations", rec_after), ("conversation", conv_after)):
            for tok in ("score", "confidence", "order_key", "rank_key", "a7", "l7", "likert_value", "answers"):
                self.assertNotIn(f'"{tok}"', rr.text, f"public {name} leaked {tok}")
        # 2) lab reads did not change public responses or any DB table
        self.assertEqual(snap_after, snap_before,
                         "lab read-only endpoints must not change public /api responses (incl. recommendations)")
        self.assertEqual(self.export_body(lin), exp_before,
                         "lab read-only endpoints must not change any DB table (/api/admin/export)")
        # 3) public recommendations unchanged & still clean after lab
        self.assertEqual(rec_after.json(), snap_before["/api/recommendations"])

    # ================================================================ lab html serving
    def test_lab_html_served_and_public_static(self):
        h = self.h
        r = h.base.get("/lab.html")  # static page is publicly fetchable; data APIs remain admin-only
        self.assertStatus(r, 200, "GET /lab.html (public static)")
        self.assertIn("text/html", r.headers.get("content-type", "").lower())
        html = r.text
        self.assertIn("<html", html.lower())
        self.assertIn("lab.css", html)
        self.assertIn("lab.js", html)
        idx = h.base.get("/")
        self.assertStatus(idx, 200, "GET /")
        self.assertNotEqual(html, idx.text, "/lab.html must be served as its own page, not SPA fallback")
        # local assets referenced by lab.html are served
        refs = [x for x in re.findall(r'(?:src|href)\s*=\s*["\']([^"\']+)["\']', html)
                if not x.startswith(("data:", "#", "mailto:", "javascript:", "/api/"))]
        self.assertTrue(any("lab.js" in x for x in refs), f"lab.html refs: {refs}")
        self.assertTrue(any("lab.css" in x for x in refs), f"lab.html refs: {refs}")
        for ref in refs:
            if ref.startswith(("http://", "https://", "//")):
                self.fail(f"external reference in lab.html: {ref}")
            url = ref if ref.startswith("/") else "/" + ref
            ar = h.base.get(url)
            self.assertStatus(ar, 200, f"GET {url} (asset referenced by lab.html)")
        # static page itself must not embed demo data
        self.assertNotIn("@demo", html)
        self.assertNotIn("profile_confidence", html)
        self.assertNotIn("Q01", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
