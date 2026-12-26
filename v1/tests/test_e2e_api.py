"""Independent QA — v1 core acceptance (contract §7 A, B, G).

Run (repo root):
    python -m unittest v1.tests.test_e2e_api -v
"""
from __future__ import annotations

import datetime as dt
import re
import unittest
import uuid

from v1.tests.qa_support import (
    CARD_KEYS,
    DEMO_IDS,
    DEMO_PASSWORD,
    MESSAGE_KEYS,
    V1Case,
    day_add,
    has_digit,
)


class TestApiCore(V1Case):
    # ------------------------------------------------------------------ A
    def test_a_seed_demo_users_login_me_and_admin_state(self):
        h = self.h
        # --- unauthenticated /api/me must be 401 with envelope
        r = h.base.get("/api/me")
        self.assertError(r, 401, "unauthenticated", "GET /api/me (no cookie)")

        # --- public demo user list
        r = h.base.get("/api/demo/users")
        self.assertStatus(r, 200, "GET /api/demo/users")
        users = r.json()
        self.assertIsInstance(users, list)
        self.assertEqual(len(users), 10, f"demo users: {users!r}")
        self.assertEqual({u["id"] for u in users}, set(DEMO_IDS))
        for u in users:
            self.assertEqual(set(u.keys()), {"id", "display_name", "avatar_url", "tagline"}, f"demo user keys: {u!r}")
            self.assertIsInstance(u["display_name"], str)
            self.assertEqual(u["avatar_url"], f"/api/avatars/{u['id']}")
            self.assertIsInstance(u["tagline"], str)
        self.assertNotIn("email", r.text.lower())
        self.assertNotIn("@", r.text)

        # --- public SVG avatar
        r = h.base.get("/api/avatars/lin")
        self.assertStatus(r, 200, "GET /api/avatars/lin")
        self.assertIn("image/svg+xml", r.headers.get("content-type", ""))
        self.assertIn("<svg", r.text.lower())
        self.assertIn("林", r.text)
        self.assertEqual(h.base.get("/api/avatars/nope").status_code, 404)

        # --- demo login -> HttpOnly SameSite=Lax cookie
        c = h.new_client()
        r = c.post("/api/auth/demo", json={"user_id": "lin"})
        self.assertStatus(r, (200, 201), "POST /api/auth/demo lin")
        set_cookie = r.headers.get("set-cookie", "")
        low = set_cookie.lower().replace(" ", "")
        self.assertIn("pilove_session=", low, f"set-cookie: {set_cookie!r}")
        self.assertIn("httponly", low)
        self.assertIn("samesite=lax", low)
        self.assertTrue(c.cookies.get("pilove_session"), "session cookie missing from client jar")

        # --- /api/me shape
        me = c.get("/api/me")
        self.assertStatus(me, 200, "GET /api/me (lin)")
        data = me.json()
        self.assertTrue({"user", "onboarding", "profile_summary", "relationship_expectation",
                         "matching_preference", "logical_date"}.issubset(data.keys()))
        self.assertEqual(set(data["user"].keys()), {"id", "display_name", "avatar_url", "is_admin"})
        self.assertEqual(data["user"]["id"], "lin")
        self.assertEqual(data["user"]["display_name"], "林夏")
        self.assertEqual(data["user"]["avatar_url"], "/api/avatars/lin")
        self.assertIs(data["user"]["is_admin"], True)
        ob = data["onboarding"]
        self.assertIs(ob["completed"], True)
        self.assertEqual(ob["total"], 11)
        self.assertIsInstance(ob["answered_count"], int)
        self.assertTrue(1 <= ob["answered_count"] <= 11, f"onboarding.answered_count={ob['answered_count']}")
        ps = data["profile_summary"]
        self.assertEqual(set(ps.keys()), {"public_tags", "public_line"})
        self.assertIsInstance(ps["public_tags"], list)
        self.assertTrue(1 <= len(ps["public_tags"]) <= 5, f"public_tags: {ps['public_tags']}")
        self.assertTrue(all(isinstance(t, str) and t for t in ps["public_tags"]))
        self.assertTrue(isinstance(ps["public_line"], str) and ps["public_line"])
        self.assertIn(data["relationship_expectation"], ("open", "friend_only", "romance_only"))
        mp = data["matching_preference"]
        self.assertEqual(set(mp.keys()), {"stated_similarity", "updated_at"})
        self.assertEqual(mp["stated_similarity"], 0.5)
        self.assertIsNone(mp["updated_at"])
        logical = data["logical_date"]
        self.assertRegex(logical, r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(logical, dt.date.today().isoformat(), "seed logical_date should be today (real date)")
        self.assertNoForbidden(data, "GET /api/me")
        self.assertNoForbiddenRaw(me, "GET /api/me")

        # --- seed conversation cards (active list)
        r = c.get("/api/conversations?scope=active")
        self.assertStatus(r, 200, "GET /api/conversations?scope=active (lin)")
        items = r.json().get("items", [])
        by_peer = {it["peer"]["id"]: it for it in items}
        for pid in ("zhou", "su", "lu", "xu"):
            self.assertIn(pid, by_peer, f"seed conversation with {pid} missing from active list: {sorted(by_peer)}")
        self.assertEqual(by_peer["xu"]["state"], "active")
        for it in items:
            self.check_card_shape(it, f"seed card {it['peer']['id']}")
            self.assertNoForbidden(it, "seed card")
        # ordering: pinned first, others by presence desc
        self.assertTrue(items[0]["pinned"], "first card should be the pinned friend (xu)")
        self.assertEqual(items[0]["peer"]["id"], "xu")
        rest = [it for it in items if not it["pinned"]]
        pres = [it["dynamics"]["presence"] for it in rest]
        self.assertEqual(pres, sorted(pres, reverse=True), f"active list presence order: {pres}")
        # xu friend card
        xu = by_peer["xu"]
        self.assertTrue(xu["pinned"] and xu["is_friend"])
        self.assertEqual(xu["friend_state"], "friends")
        self.assertIsNone(xu["friend_request_id"])
        self.assertEqual(xu["dynamics"]["state"], "friend")
        self.assertEqual(xu["dynamics"]["presence"], 1.0)
        self.assertEqual(xu["dynamics"]["opacity"], 1.0)
        self.assertTrue(xu["consent"]["effective"], "xu should be effective (both consent as seed)")
        # zhou / su effective + active dynamics
        zhou, su, lu = by_peer["zhou"], by_peer["su"], by_peer["lu"]
        for name, card in (("zhou", zhou), ("su", su)):
            self.assertEqual(card["consent"]["my_status"], "granted", name)
            self.assertEqual(card["consent"]["peer_status"], "granted", name)
            self.assertIs(card["consent"]["effective"], True, name)
            self.assertIsInstance(card["consent"]["effective_since"], str, name)
            self.assertIs(card["consent"]["frozen"], False, name)
            self.assertEqual(card["dynamics"]["state"], "active", f"{name} settled non-frozen -> active")
            self.assertIsInstance(card["dynamics"]["computed_for_date"], str, name)
            self.assertGreater(card["dynamics"]["presence"], 0.0, name)
            self.assertLessEqual(card["dynamics"]["presence"], 1.0, name)
            self.assertGreater(card["dynamics"]["opacity"], 0.0, name)
            self.assertLessEqual(card["dynamics"]["opacity"], 1.0, name)
        self.assertGreater(zhou["dynamics"]["presence"], su["dynamics"]["presence"],
                           f"zhou ({zhou['dynamics']['presence']}) should outrank su ({su['dynamics']['presence']})")
        self.assertGreater(zhou["dynamics"]["presence"], 0.5)
        self.assertLess(su["dynamics"]["opacity"], 1.0, "low-activity su should be faded")
        self.assertGreaterEqual(su["dynamics"]["opacity"], 0.2, "fade floor must hold")
        # lu single-consent -> default 0.5/1.0/default, no dynamics row
        self.assertEqual(lu["consent"]["my_status"], "granted")
        self.assertEqual(lu["consent"]["peer_status"], "none")
        self.assertIs(lu["consent"]["effective"], False)
        self.assertIsNone(lu["consent"]["effective_since"])
        self.assertIs(lu["consent"]["frozen"], False)
        self.assertEqual(lu["dynamics"], {"presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": None},
                         "lu (never effective) must stay default 0.5/1.0/default")
        self.assertFalse(lu["pinned"])
        self.assertEqual(lu["friend_state"], "none")
        self.assertTrue(all(isinstance(it["last_message"], dict) for it in (xu, zhou, su)))
        for it in (xu, zhou, su, lu):
            if it["last_message"] is not None:
                self.assertEqual(set(it["last_message"].keys()), MESSAGE_KEYS, f"last_message keys: {it['last_message']}")

        # --- admin state (lin is seed admin)
        st = self.admin_state(c)
        self.assertEqual(st["logical_date"], logical)
        self.assertTrue(st.get("seeded_at"), "seeded_at missing/empty in admin state")
        self.assertEqual(len(st["users"]), 10)
        for u in st["users"]:
            self.assertTrue({"id", "display_name", "email", "is_admin", "is_seed", "avatar_url"}.issubset(u.keys()),
                            f"admin state user keys: {u!r}")
            self.assertIs(u["is_admin"], True)
            self.assertIs(u["is_seed"], True)
            self.assertIn("@", u["email"])
        convs = st["conversations"]
        self.assertIsInstance(convs, list)
        by_pair = {}
        for cv in convs:
            self.assertTrue({"id", "users", "states", "consent", "dynamics", "friend_state"}.issubset(cv.keys()),
                            f"admin state conversation keys: {cv.keys()}")
            by_pair[frozenset(cv["users"])] = cv
        c_zhou = by_pair[frozenset(("lin", "zhou"))]
        c_su = by_pair[frozenset(("lin", "su"))]
        c_lu = by_pair[frozenset(("lin", "lu"))]
        c_xu = by_pair[frozenset(("lin", "xu"))]
        self.assertEqual(c_xu["friend_state"], "friends")
        self.assertEqual(c_zhou["friend_state"], "none")
        self.assertEqual(set(c_zhou["consent"].keys()), {"conversation_id", "effective", "effective_since", "frozen", "statuses"},
                         "admin consent shape")
        self.assertTrue(c_zhou["consent"]["effective"])
        self.assertIs(c_zhou["consent"]["frozen"], False)
        self.assertEqual(c_zhou["consent"]["statuses"]["lin"]["status"], "granted")
        self.assertEqual(c_zhou["consent"]["statuses"]["zhou"]["status"], "granted")
        self.assertTrue(c_zhou["consent"]["statuses"]["lin"]["granted_at"])
        self.assertIsNone(c_zhou["consent"]["statuses"]["lin"]["revoked_at"])
        self.assertIs(c_lu["consent"]["effective"], False)
        self.assertEqual(c_lu["consent"]["statuses"]["lin"]["status"], "granted")
        self.assertEqual(c_lu["consent"]["statuses"]["lu"]["status"], "none")
        self.assertEqual(set(c_zhou["dynamics"].keys()) >= {"presence", "opacity", "state", "computed_for_date"}, True)
        self.assertEqual(c_zhou["dynamics"]["state"], "active")
        self.assertEqual(c_su["dynamics"]["state"], "active")
        self.assertLess(c_su["dynamics"]["presence"], c_zhou["dynamics"]["presence"])
        lu_dyn = c_lu.get("dynamics")
        self.assert_no_row_dynamics(lu_dyn, "admin state lin-lu (never effective)")
        # export (DB-level evidence): never-effective conversations have no dynamics / feature rows
        dyn_ids = self.dynamics_row_ids(c)
        if dyn_ids is not None:
            self.assertNotIn(c_lu["id"], dyn_ids, "never-effective lin-lu must not have a conversation_dynamics row")
            self.assertTrue({c_zhou["id"], c_su["id"], c_xu["id"]}.issubset(dyn_ids),
                            f"settled effective conversations should have dynamics rows: {sorted(dyn_ids)}")
            self.assertNotIn(c_lu["id"], self.feature_row_ids(c) or set(),
                             "never-effective lin-lu must not have daily feature rows")

        # --- initial seed settlement job
        jobs = self.admin_jobs(c)
        self.assertGreaterEqual(len(jobs), 1, "seed should have run an initial settlement job")
        seed_jobs = [j for j in jobs if j.get("day") == logical]
        self.assertGreaterEqual(len(seed_jobs), 1, f"no job for logical_date {logical}: {[j.get('day') for j in jobs]}")
        job = seed_jobs[0]
        self.assert_outcomes_canonical(job, "seed initial job")
        om = self.outcomes_map(job)
        for cid, peer in ((c_zhou["id"], "zhou"), (c_su["id"], "su"), (c_xu["id"], "xu")):
            self.assertIn(cid, om, f"initial job missing outcome for {peer}")
            self.assertEqual(om[cid]["outcome"], "processed",
                             f"seed {peer} should be processed: {om[cid]}")
            self.assertIs(om[cid]["consent_effective"], True)
            self.assertGreaterEqual(om[cid]["message_count"], 1)
            self.assertIs(om[cid]["dynamics_updated"], True)
        self.assertIn(c_lu["id"], om, "initial job missing outcome for lu (must show '未同意不抽取')")
        lu_o = om[c_lu["id"]]
        self.assertEqual(lu_o["outcome"], "skipped_not_effective", f"lu outcome: {lu_o}")
        self.assertIs(lu_o["consent_effective"], False)
        self.assertEqual(lu_o["message_count"], 0)
        self.assertEqual(lu_o["observations_written"], 0)
        self.assertIs(lu_o["dynamics_updated"], False)
        self.assertIs(lu_o["dynamics_frozen"], False)
        self.assertNotIn("skipped_friend", str(lu_o.get("note", "")))
        self.assertNoForbidden(st, "admin state")
        self.assertNoForbidden(job, "seed job")

    # ------------------------------------------------------------------ A (public surface)
    def test_a_public_endpoints_and_unauthenticated_401(self):
        h = self.h
        # public endpoints
        self.assertEqual(h.base.get("/api/demo/users").status_code, 200)
        self.assertEqual(h.base.get("/api/avatars/lin").status_code, 200)
        # everything else requires login -> 401 unauthenticated
        paths_get = [
            "/api/me", "/api/questions", "/api/recommendations", "/api/conversations",
            "/api/conversations?scope=all", "/api/contacts", "/api/me/blocks",
            "/api/me/matching-preference", "/api/admin/state", "/api/admin/jobs",
            "/api/recommendations/gu",
        ]
        for p in paths_get:
            r = h.base.get(p)
            self.assertError(r, 401, "unauthenticated", f"GET {p} (no cookie)")
        convs = h.base.post("/api/conversations", json={"target_user_id": "gu"})
        self.assertError(convs, 401, "unauthenticated", "POST /api/conversations (no cookie)")
        self.assertError(h.base.post("/api/conversations/x/messages", json={"body": "hi"}), 401, "unauthenticated",
                         "POST messages (no cookie)")
        self.assertError(h.base.put("/api/conversations/x/match-consent"), 401, "unauthenticated",
                         "PUT consent (no cookie)")
        self.assertError(h.base.post("/api/blocks", json={"target_user_id": "gu"}), 401, "unauthenticated",
                         "POST /api/blocks (no cookie)")
        self.assertError(h.base.post("/api/admin/settlement", json={}), 401, "unauthenticated",
                         "POST settlement (no cookie)")

    # ------------------------------------------------------------------ G
    def test_g_static_routes_spa_fallback_and_api_404(self):
        h = self.h
        r = h.base.get("/")
        self.assertStatus(r, 200, "GET /")
        self.assertIn("text/html", r.headers.get("content-type", "").lower())
        html = r.text
        self.assertIn("<html", html.lower())
        index_html = html
        # every local asset referenced by index.html is served
        refs = re.findall(r'(?:src|href)\s*=\s*["\']([^"\']+)["\']', html)
        locals_ = []
        for ref in refs:
            if ref.startswith(("http://", "https://", "//", "data:", "#", "mailto:", "javascript:")):
                self.assertFalse(ref.startswith(("http://", "https://", "//")), f"external asset in index.html: {ref}")
                continue
            if ref.startswith("/api/"):
                continue
            locals_.append(ref)
        self.assertTrue(locals_, "index.html should reference at least one local JS/CSS asset")
        self.assertTrue(any(x.endswith(".js") for x in locals_), f"no local JS asset referenced: {locals_}")
        for ref in sorted(set(locals_)):
            url = ref if ref.startswith("/") else "/" + ref
            ar = h.base.get(url)
            self.assertStatus(ar, 200, f"GET {url} (asset referenced by index.html)")

        # SPA fallback for unknown non-API routes
        for path in ("/chats", "/some/unknown/spa/path", "/recommendations"):
            fr = h.base.get(path)
            self.assertStatus(fr, 200, f"GET {path} (SPA fallback)")
            self.assertIn("text/html", fr.headers.get("content-type", "").lower(), f"GET {path} should return html")
            self.assertEqual(fr.text, index_html, f"GET {path} should fall back to index.html")

        # /api unknown must NOT fall back: JSON 404
        for method in ("get", "post"):
            r = getattr(h.base, method)("/api/nope", **({"json": {}} if method == "post" else {}))
            self.assertError(r, 404, None, f"{method.upper()} /api/nope")
            self.assertIn("application/json", r.headers.get("content-type", "").lower())
        self.assertEqual(h.base.get("/api/avatars/nope").status_code, 404)

    # ------------------------------------------------------------------ B (auth)
    def test_b_register_login_logout_and_errors(self):
        h = self.h
        email = f"qa_{uuid.uuid4().hex[:10]}@example.com"
        password = "qa-secret-123"
        display_name = "QA 测试用户"

        # invalid login -> 401 invalid_credentials
        c0 = h.new_client()
        self.assertError(c0.post("/api/auth/login", json={"email": email, "password": "wrong-pass"}),
                         401, "invalid_credentials", "login unknown email")
        # password too short -> 422
        c = h.new_client()
        r = c.post("/api/auth/register", json={"display_name": display_name, "email": email, "password": "123"})
        self.assertError(r, 422, None, "register short password")

        # valid register -> 201 + logged in
        r = c.post("/api/auth/register", json={"display_name": display_name, "email": email, "password": password})
        self.assertStatus(r, 201, "POST /api/auth/register valid")
        me = c.get("/api/me")
        self.assertStatus(me, 200, "GET /api/me after register")
        me1 = me.json()
        uid = me1["user"]["id"]
        self.assertNotIn(uid, DEMO_IDS)
        self.assertEqual(me1["user"]["display_name"], display_name)
        self.assertIs(me1["user"]["is_admin"], False)
        self.assertIs(me1["onboarding"]["completed"], False)
        self.assertEqual(me1["onboarding"]["total"], 11)
        self.assertEqual(me1["onboarding"]["answered_count"], 0)
        self.assertEqual(me1["profile_summary"], {"public_tags": [], "public_line": ""})
        self.assertEqual(me1["relationship_expectation"], "open")
        self.assertEqual(me1["matching_preference"], {"stated_similarity": 0.5, "updated_at": None})
        self.assertNoForbidden(me1, "/api/me for new user")

        # duplicate email (case-insensitive) -> 409
        cdup = h.new_client()
        r = cdup.post("/api/auth/register",
                      json={"display_name": "重复", "email": email.upper(), "password": password})
        self.assertError(r, 409, None, "register duplicate email (case-insensitive)")

        # demo login for a non-seed user -> 403 demo_login_not_allowed
        cd = h.new_client()
        self.assertError(cd.post("/api/auth/demo", json={"user_id": uid}), 403, "demo_login_not_allowed",
                         "demo login with registered (non-seed) user")

        # normal login with correct credentials -> 200
        cl = h.new_client()
        r = cl.post("/api/auth/login", json={"email": email, "password": password})
        self.assertStatus(r, 200, "POST /api/auth/login valid")
        self.assertEqual(cl.get("/api/me").json()["user"]["id"], uid)
        # wrong password -> 401 invalid_credentials
        self.assertError(cl.post("/api/auth/login", json={"email": email, "password": "wrong-pass"}),
                         401, "invalid_credentials", "login wrong password")

        # seed password login works with the documented password
        adm = h.demo_client("lin")
        st = self.admin_state(adm)
        lin_email = next(u["email"] for u in st["users"] if u["id"] == "lin")
        cseed = h.new_client()
        r = cseed.post("/api/auth/login", json={"email": lin_email, "password": DEMO_PASSWORD})
        self.assertStatus(r, 200, "seed user password login")
        self.assertEqual(cseed.get("/api/me").json()["user"]["id"], "lin")

        # logout clears session -> /api/me 401
        r = cl.post("/api/auth/logout")
        self.assertStatus(r, 200, "POST /api/auth/logout")
        self.assertError(cl.get("/api/me"), 401, "unauthenticated", "GET /api/me after logout")

    # ------------------------------------------------------------------ B (onboarding)
    def _build_answers(self, questions, skip_ids=()):
        answers = {}
        fallback_interests = [
            "interests.reading", "interests.coding", "interests.sports", "interests.music",
            "interests.film", "interests.learning", "interests.travel", "interests.cooking",
        ]
        for q in questions:
            qid, kind = q["id"], q["kind"]
            if qid in skip_ids:
                continue
            if kind == "likert":
                answers[qid] = 5
            elif kind == "slider":
                answers[qid] = 0.6
            elif kind in ("multi_select", "multi_select_selected_only"):
                opts = [o["id"] for o in q.get("options", [])]
                if not opts and kind == "multi_select_selected_only":
                    opts = fallback_interests
                self.assertTrue(opts, f"{qid} has no options, cannot answer")
                want = max(1, int(q.get("min_select") or 1))
                want = min(want, int(q.get("max_select") or len(opts)), len(opts), 3)
                answers[qid] = opts[:want]
            elif kind == "open_text":
                answers[qid] = "最近在学做面，也会读一点诗。"
            else:
                self.fail(f"unknown question kind {kind!r} for {qid}")
        return answers

    def test_b_onboarding_new_user_and_profile_lock(self):
        h = self.h
        email = f"qa_{uuid.uuid4().hex[:10]}@example.com"
        password = "qa-secret-123"
        c = h.new_client()
        r = c.post("/api/auth/register", json={"display_name": "QA 新用户", "email": email, "password": password})
        self.assertStatus(r, 201, "register new user for onboarding")
        me0 = c.get("/api/me").json()
        self.assertIs(me0["onboarding"]["completed"], False)

        # recommendations blocked until onboarding completes
        self.assertError(c.get("/api/recommendations"), 409, "onboarding_required",
                         "GET /api/recommendations before onboarding")

        # GET /api/questions
        r = c.get("/api/questions")
        self.assertStatus(r, 200, "GET /api/questions")
        qdata = r.json()
        self.assertEqual(qdata.get("round"), 1)
        self.assertEqual(qdata.get("total"), 11)
        self.assertIs(qdata.get("completed"), False)
        self.assertEqual(qdata.get("answered_ids"), [])
        qs = qdata.get("questions", [])
        self.assertEqual(len(qs), 11)
        self.assertEqual([q["id"] for q in qs], [f"Q{i:02d}" for i in range(1, 12)])
        kinds = {q["id"]: q["kind"] for q in qs}
        self.assertEqual(kinds, {
            "Q01": "likert", "Q02": "likert", "Q03": "slider", "Q04": "slider", "Q05": "slider",
            "Q06": "multi_select", "Q07": "multi_select_selected_only", "Q08": "likert",
            "Q09": "slider", "Q10": "slider", "Q11": "open_text",
        })
        for q in qs:
            self.assertTrue({"id", "kind", "prompt", "options", "min_select", "max_select", "scorable"}.issubset(q.keys()),
                            f"question keys missing: {q}")
            self.assertIsInstance(q["prompt"], str)
        self.assertNoForbidden(qdata, "GET /api/questions")
        self.assertNoForbiddenRaw(r, "GET /api/questions")
        # Q06 / Q07 must carry selectable options for the UI (algorithm seed has them)
        q06 = next(q for q in qs if q["id"] == "Q06")
        q07 = next(q for q in qs if q["id"] == "Q07")
        self.assertGreaterEqual(len(q06.get("options", [])), 6, "Q06 needs selectable options")
        self.assertGreaterEqual(len(q07.get("options", [])), 3, "Q07 needs selectable options")

        # ---- invalid submissions must be 422 validation_error and atomic
        bad_payloads = [
            ({"Q01": 9}, "likert out of range"),
            ({"Q08": 0}, "likert below range"),
            ({"Q03": "not-a-number"}, "slider wrong type"),
            ({"Q03": 1.5}, "slider out of range"),
            ({"Q06": ["interests.does_not_exist"]}, "unknown option"),
            ({"Q99": 3}, "unknown question id"),
            ({"Q06": [o["id"] for o in q06["options"][:7]]}, "too many options (> max_select)"),
        ]
        for answers, label in bad_payloads:
            rr = c.post("/api/questions/answers", json={"answers": answers})
            self.assertError(rr, 422, "validation_error", f"POST answers invalid: {label}")
            qq = c.get("/api/questions").json()
            self.assertIs(qq["completed"], False, f"after rejected ({label}) onboarding must stay incomplete")
            self.assertEqual(qq["answered_ids"], [], f"after rejected ({label}) no partial answers may be stored")
            self.assertIs(c.get("/api/me").json()["onboarding"]["completed"], False)

        # ---- valid submission: skip Q02, include open-text Q11
        answers = self._build_answers(qs, skip_ids=("Q02",))
        self.assertNotIn("Q02", answers)
        self.assertIn("Q11", answers)
        self.assertEqual(len(answers), 10)
        r = c.post("/api/questions/answers", json={"answers": answers})
        self.assertStatus(r, (200, 201), "POST /api/questions/answers valid")
        res = r.json()
        self.assertTrue({"completed", "answered_count", "profile_summary", "onboarding"}.issubset(res.keys()),
                        f"submit response keys: {res.keys()}")
        self.assertIs(res["completed"], True)
        self.assertEqual(res["answered_count"], 10)
        self.assertTrue((res.get("onboarding") or {}).get("completed"))
        self.assertEqual(set(res["profile_summary"].keys()), {"public_tags", "public_line"})
        self.assertTrue(res["profile_summary"]["public_line"])
        self.assertNoForbidden(res, "POST answers response")

        # questions locked: completed true, answered_ids reflect submissions
        q2 = c.get("/api/questions").json()
        self.assertIs(q2["completed"], True)
        self.assertEqual(q2["total"], 11)
        self.assertEqual(set(q2["answered_ids"]), set(answers.keys()),
                         f"answered_ids={q2['answered_ids']} vs submitted={sorted(answers)}")
        me = c.get("/api/me").json()
        self.assertIs(me["onboarding"]["completed"], True)
        self.assertEqual(me["onboarding"]["answered_count"], 10)
        self.assertEqual(me["onboarding"]["total"], 11)
        self.assertEqual(set(me["profile_summary"].keys()), {"public_tags", "public_line"})
        self.assertTrue(me["profile_summary"]["public_line"])
        self.assertNoForbidden(me, "/api/me after onboarding")
        self.assertNoForbiddenRaw(c.get("/api/me"), "/api/me after onboarding")

        # repeat submission -> 409 answers_locked; state unchanged
        r2 = c.post("/api/questions/answers", json={"answers": answers})
        self.assertError(r2, 409, "answers_locked", "resubmit answers")
        self.assertEqual(c.get("/api/questions").json()["answered_ids"], q2["answered_ids"])

        # profile is read-only: no profile update endpoint
        for method, path in (("put", "/api/profile"), ("post", "/api/profile"), ("patch", "/api/me"),
                             ("put", "/api/profile/me")):
            rr = getattr(c, method)(path, json={"public_line": "hack"})
            self.assertIn(rr.status_code, (404, 405),
                          f"{method.upper()} {path} must not be a profile editor (got {rr.status_code}: {rr.text[:200]})")

        # after onboarding, recommendations available and clean
        rr = c.get("/api/recommendations")
        self.assertStatus(rr, 200, "GET /api/recommendations after onboarding")
        rec = rr.json()
        self.assertTrue({"date", "items"}.issubset(rec.keys()))
        self.assertEqual(rec["date"], me["logical_date"])
        items = rec["items"]
        self.assertIsInstance(items, list)
        self.assertTrue(5 <= len(items) <= 12, f"new user should get 5–12 candidates, got {len(items)}")
        ids = [it["candidate_id"] for it in items]
        self.assertEqual(len(ids), len(set(ids)), "duplicate candidates")
        self.assertNotIn(me["user"]["id"], ids)
        self.assertNoForbidden(rec, "recommendations for new user")
        self.assertNoForbiddenRaw(rr, "recommendations for new user")
        for it in items:
            self.assertEqual(set(it.keys()), {"candidate_id", "display_name", "avatar_url", "profile_summary"})
            self.assertEqual(set(it["profile_summary"].keys()), {"public_tags", "public_line"})
            self.assertNoForbidden(it, "new-user recommendation item")

    # ------------------------------------------------------------------ B (seed questions / readonly)
    def test_b_seed_questions_state_and_readonly_profile(self):
        h = self.h
        c = h.demo_client("lin")
        me = c.get("/api/me").json()
        q = c.get("/api/questions")
        self.assertStatus(q, 200, "GET /api/questions (lin)")
        qd = q.json()
        self.assertIs(qd["completed"], True)
        self.assertEqual(qd["total"], 11)
        self.assertEqual(len(qd["questions"]), 11)
        self.assertEqual(len(qd["answered_ids"]), me["onboarding"]["answered_count"],
                         "answered_ids should agree with onboarding.answered_count")
        self.assertEqual(len(set(qd["answered_ids"])), len(qd["answered_ids"]))
        self.assertTrue(set(qd["answered_ids"]).issubset({x["id"] for x in qd["questions"]}))
        self.assertNoForbidden(qd, "GET /api/questions (seed)")
        self.assertNoForbiddenRaw(q, "GET /api/questions (seed)")
        # no profile-editing endpoint for seed user either
        for method, path in (("put", "/api/profile"), ("post", "/api/profile"), ("put", "/api/me/profile")):
            rr = getattr(c, method)(path, json={"public_line": "hack"})
            self.assertIn(rr.status_code, (404, 405), f"{method.upper()} {path} should not exist")


if __name__ == "__main__":
    unittest.main(verbosity=2)
