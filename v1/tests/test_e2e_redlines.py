"""Independent QA — v1 redline acceptance (contract §7 C, D, E).

Covers: recommendation redlines & gates; consent / effective_since / window;
revocation freeze & re-consent only-new-messages; access control; friends;
hide / end / restore; block / report; admin settlement / idempotency /
time-travel / fade / reset.

Run (repo root):
    python -m unittest v1.tests.test_e2e_redlines -v
"""
from __future__ import annotations

import json
import time
import unittest
import uuid
from unittest import mock

from v1.tests.qa_support import (
    CARD_KEYS,
    CONSENT_KEYS,
    DYNAMICS_KEYS,
    FORBIDDEN_RAW_TOKENS,
    MESSAGE_KEYS,
    REASON_LABELS,
    ROOT,
    V1Case,
    day_add,
    has_digit,
)

SLEEP = 1.05  # contract timestamps are second-precision: separate events that must compare differently
BAD_PUBLIC_TEXT = ("算法", "系统", "分数", "%", "一定互补", "算法认定", "你们不合适", "匹配度", "置信度")


def _rows_matching(export_data, *keywords):
    """Best-effort extraction of row lists from the optional /api/admin/export payload."""
    found = []

    def rec(obj, path=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                p = f"{path}.{k}" if path else k
                if isinstance(v, list) and all(isinstance(x, dict) for x in v):
                    if any(kw in k.lower() for kw in keywords):
                        found.extend(v)
                else:
                    rec(v, p)
        elif isinstance(obj, list):
            for x in obj:
                rec(x, path)

    rec(export_data)
    return found


def _row_signature(rows):
    return sorted(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in rows)


class TestApiRedlines(V1Case):
    # ================================================================ C
    def _assert_rec_clean(self, resp):
        self.assertNoForbidden(resp.json(), "recommendations")
        self.assertNoForbiddenRaw(resp, "recommendations")

    def _check_detail(self, detail, candidate_id, ctx=""):
        self.assertEqual(detail.get("candidate_id"), candidate_id, ctx)
        required = {"candidate_id", "display_name", "avatar_url", "profile_summary", "reasons"}
        self.assertTrue(required.issubset(detail.keys()), f"{ctx}: detail keys {sorted(detail.keys())}")
        self.assertEqual(set(detail["profile_summary"].keys()), {"public_tags", "public_line"}, ctx)
        reasons = detail["reasons"]
        self.assertIsInstance(reasons, list, ctx)
        self.assertLessEqual(len(reasons), 3, ctx)
        for rsn in reasons:
            self.assertEqual(set(rsn.keys()), {"type", "label", "text"}, f"{ctx}: reason keys {sorted(rsn.keys())}")
            self.assertIn(rsn["type"], ("common", "complement"), ctx)
            self.assertEqual(rsn["label"], REASON_LABELS[rsn["type"]],
                             f"{ctx}: label for {rsn['type']} must be 分类展示标签")
            self.assertTrue(isinstance(rsn["text"], str) and rsn["text"], ctx)
            self.assertFalse(has_digit(rsn["label"]), f"{ctx}: label has digits: {rsn['label']!r}")
            self.assertFalse(has_digit(rsn["text"]), f"{ctx}: text has digits: {rsn['text']!r}")
            for bad in BAD_PUBLIC_TEXT:
                self.assertNotIn(bad, rsn["label"], f"{ctx}: forbidden phrase in label: {bad}")
                self.assertNotIn(bad, rsn["text"], f"{ctx}: forbidden phrase in text: {bad}")
        return reasons

    def test_c_recommendations_list_detail_and_gates(self):
        h = self.h
        lin = h.demo_client("lin")
        T = self.logical_date(lin)
        r = lin.get("/api/recommendations")
        self.assertStatus(r, 200, "GET /api/recommendations")
        self._assert_rec_clean(r)
        data = r.json()
        self.assertEqual(set(data.keys()), {"date", "items"}, "recommendations keys must be {date, items}")
        self.assertEqual(data["date"], T)
        items = data["items"]
        self.assertIsInstance(items, list)
        ids = [it["candidate_id"] for it in items]
        self.assertEqual(set(ids), {"gu", "bai", "wen", "jiang", "chen"},
                         f"seed candidates for lin: {ids}")
        self.assertEqual(len(ids), len(set(ids)))
        for it in items:
            self.assertEqual(set(it.keys()), {"candidate_id", "display_name", "avatar_url", "profile_summary"},
                             f"list item keys: {it}")
            self.assertEqual(set(it["profile_summary"].keys()), {"public_tags", "public_line"})
            self.assertTrue(it["avatar_url"] == f"/api/avatars/{it['candidate_id']}")
            self.assertNoForbidden(it, "recommendation item")
        # detail: shape + classification labels + both common & complement (demo 顾青柠)
        rd = lin.get("/api/recommendations/gu")
        self.assertStatus(rd, 200, "GET /api/recommendations/gu")
        self._assert_rec_clean(rd)
        detail = rd.json()
        reasons = self._check_detail(detail, "gu", "detail gu")
        self.assertEqual(detail["display_name"], "顾青柠")
        self.assertEqual(detail["avatar_url"], "/api/avatars/gu")
        self.assertGreaterEqual(len(reasons), 1, "gu detail should include reasons for the demo")
        types = [x["type"] for x in reasons]
        self.assertIn("common", types, f"gu detail should show a common reason (demo §7.2 step 2): {reasons}")
        self.assertIn("complement", types, f"gu detail should show a complement reason (demo §7.2 step 2): {reasons}")
        self.assertLessEqual(types.count("common"), 2)
        self.assertLessEqual(types.count("complement"), 1)
        # all remaining candidates' details are clean and valid
        for cid in ids:
            rr = lin.get(f"/api/recommendations/{cid}")
            self.assertStatus(rr, 200, f"GET /api/recommendations/{cid}")
            self.assertNoForbidden(rr.json(), f"detail {cid}")
            self.assertNoForbiddenRaw(rr, f"detail {cid}")
            self._check_detail(rr.json(), cid, f"detail {cid}")
        # non-recommendable / unknown -> 404 recommendation_not_found
        for peer, why in (("zhou", "existing chat"), ("su", "existing chat"), ("xu", "friend"),
                          ("lin", "self"), ("no_such_user", "unknown")):
            rr = lin.get(f"/api/recommendations/{peer}")
            self.assertError(rr, 404, "recommendation_not_found", f"detail {peer} ({why})")

        # existing chat removes candidate in both directions
        gu = h.demo_client("gu")
        gu_before = gu.get("/api/recommendations")
        self.assertStatus(gu_before, 200, "GET /api/recommendations (gu before chat)")
        gu_before_ids = [x["candidate_id"] for x in gu_before.json()["items"]]
        cid, created = self.create_conv(lin, "gu")
        self.assertTrue(created)
        r2 = lin.get("/api/recommendations")
        self._assert_rec_clean(r2)
        ids2 = [x["candidate_id"] for x in r2.json()["items"]]
        self.assertEqual(set(ids2), {"bai", "wen", "jiang", "chen"},
                         f"candidate must disappear after opening a chat: {ids2}")
        self.assertError(lin.get("/api/recommendations/gu"), 404, "recommendation_not_found",
                         "detail gu after opening chat")
        gu_after = gu.get("/api/recommendations")
        self.assertStatus(gu_after, 200, "GET /api/recommendations (gu after chat)")
        gu_after_ids = [x["candidate_id"] for x in gu_after.json()["items"]]
        self.assertNotIn("lin", gu_after_ids, f"lin must disappear from gu's recommendations after chat: {gu_after_ids}")
        if "lin" in gu_before_ids:
            self.assertIn("lin", gu_before_ids)
        self.assertError(gu.get("/api/recommendations/lin"), 404, "recommendation_not_found",
                         "detail lin for gu after opening chat")
        # existing_chats + friend (xu) already confirmed above
        self.assertNotIn("xu", ids)
        self.assertNotIn("zhou", ids)
        self.assertNotIn("lu", ids)

    def test_c_public_dto_forbidden_scan(self):
        h = self.h
        lin = h.demo_client("lin")
        peer = self.conv_with(lin, "zhou")["conversation_id"]
        checks = [
            ("/api/me", lin, True),
            ("/api/questions", lin, True),
            ("/api/recommendations", lin, True),
            ("/api/recommendations/gu", lin, True),
            ("/api/conversations?scope=active", lin, True),
            ("/api/conversations?scope=history", lin, True),
            ("/api/conversations?scope=all", lin, True),
            (f"/api/conversations/{peer}", lin, True),
            (f"/api/conversations/{peer}/messages", lin, True),
            (f"/api/conversations/{peer}/topics", lin, True),
            ("/api/contacts", lin, True),
            ("/api/me/blocks", lin, True),
            ("/api/me/matching-preference", lin, True),
            ("/api/demo/users", h.base, True),
            ("/api/admin/state", lin, True),
            ("/api/admin/jobs", lin, True),
        ]
        for path, client, raw in checks:
            rr = client.get(path)
            self.assertStatus(rr, 200, f"GET {path}")
            body = rr.json()
            self.assertNoForbidden(body, path)
            if raw:
                self.assertNoForbiddenRaw(rr, path)
        # topics: 2–3 safe text-only templates
        tr = lin.get(f"/api/conversations/{peer}/topics")
        self.assertEqual(set(tr.json().keys()), {"topics"})
        topics = tr.json()["topics"]
        self.assertIsInstance(topics, list)
        self.assertTrue(2 <= len(topics) <= 3, f"topics count: {topics}")
        for tp in topics:
            self.assertEqual(set(tp.keys()), {"text"}, f"topic keys: {tp}")
            self.assertTrue(tp["text"])
            self.assertFalse(has_digit(tp["text"]), f"topic text has digits: {tp['text']!r}")
            for bad in BAD_PUBLIC_TEXT:
                self.assertNotIn(bad, tp["text"], f"topic text contains {bad}: {tp['text']!r}")
        # message DTOs must not carry opacity / presence / dynamics fields
        mr = lin.get(f"/api/conversations/{peer}/messages?after_seq=0&limit=200")
        msgs = mr.json()["messages"]
        self.assertTrue(msgs)
        for m in msgs:
            self.assertEqual(set(m.keys()), MESSAGE_KEYS, f"message DTO keys: {m}")
            self.assertNotIn("opacity", m)
            self.assertNotIn("presence", m)

    def test_c_expectations_and_matching_preference(self):
        h = self.h
        lin = h.demo_client("lin")
        wen = h.demo_client("wen")
        # seed demo: bai is friend_only, wen is romance_only; lin (open) sees both
        ids_open = {x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]}
        self.assertIn("bai", ids_open)
        self.assertIn("wen", ids_open)
        self.assertEqual(lin.put("/api/me/relationship-expectation", json={"mode": "friend_only"}).status_code, 200)
        ids_friend = {x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]}
        self.assertNotIn("wen", ids_friend, "friend_only excludes seeded romance_only wen")
        self.assertIn("bai", ids_friend, "friend_only is compatible with seeded friend_only bai")
        self.assertEqual(lin.put("/api/me/relationship-expectation", json={"mode": "romance_only"}).status_code, 200)
        ids_romance = {x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]}
        self.assertNotIn("bai", ids_romance, "romance_only excludes seeded friend_only bai")
        self.assertIn("wen", ids_romance, "romance_only is compatible with seeded romance_only wen")
        self.assertEqual(lin.put("/api/me/relationship-expectation", json={"mode": "open"}).status_code, 200)
        # default/valid expectation
        self.assertIn(lin.get("/api/me").json()["relationship_expectation"], ("open", "friend_only", "romance_only"))
        r = lin.put("/api/me/relationship-expectation", json={"mode": "friend_only"})
        self.assertIn(r.status_code, (200, 201), f"PUT expectation lin: {r.status_code} {r.text[:200]}")
        self.assertEqual(r.json().get("mode"), "friend_only")
        self.assertEqual(lin.get("/api/me").json()["relationship_expectation"], "friend_only")
        r = wen.put("/api/me/relationship-expectation", json={"mode": "romance_only"})
        self.assertIn(r.status_code, (200, 201))
        self.assertEqual(wen.get("/api/me").json()["relationship_expectation"], "romance_only")
        # invalid enum -> 422
        self.assertError(lin.put("/api/me/relationship-expectation", json={"mode": "casual"}),
                         422, None, "invalid relationship expectation mode")
        self.assertError(lin.put("/api/me/relationship-expectation", json={}),
                         422, None, "missing relationship expectation mode")
        # mutual hard-conflict exclusion
        lin_ids = {x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]}
        wen_ids = {x["candidate_id"] for x in wen.get("/api/recommendations").json()["items"]}
        self.assertNotIn("wen", lin_ids, f"friend_only should exclude romance_only wen: {lin_ids}")
        self.assertNotIn("lin", wen_ids, f"romance_only should exclude friend_only lin: {wen_ids}")
        # restore open -> wen reappears for lin (and lin for wen if eligible)
        self.assertIn(lin.put("/api/me/relationship-expectation", json={"mode": "open"}).status_code, (200, 201))
        self.assertIn(wen.put("/api/me/relationship-expectation", json={"mode": "open"}).status_code, (200, 201))
        lin_ids2 = {x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]}
        self.assertIn("wen", lin_ids2, f"wen should reappear after resetting expectations: {lin_ids2}")

        # matching-preference defaults & validation
        g = lin.get("/api/me/matching-preference")
        self.assertStatus(g, 200, "GET /api/me/matching-preference")
        self.assertEqual(g.json(), {"stated_similarity": 0.5, "updated_at": None})
        for bad_val in (1.5, -0.1, "abc", None):
            rr = lin.put("/api/me/matching-preference", json={"stated_similarity": bad_val})
            self.assertError(rr, 422, "validation_error", f"matching-preference invalid {bad_val!r}")
        rr = lin.put("/api/me/matching-preference", json={"stated_similarity": 0.8})
        self.assertIn(rr.status_code, (200, 201), f"PUT matching-preference: {rr.status_code} {rr.text[:200]}")
        mp = rr.json()
        self.assertEqual(set(mp.keys()), {"stated_similarity", "updated_at"})
        self.assertEqual(mp["stated_similarity"], 0.8)
        self.assertIsInstance(mp["updated_at"], str)
        self.assertEqual(lin.get("/api/me").json()["matching_preference"], mp)
        self.assertEqual(lin.get("/api/me/matching-preference").json(), mp)
        # boundaries 0 / 1 accepted; record candidate ordering to observe π_u influence
        rr = lin.put("/api/me/matching-preference", json={"stated_similarity": 0.0})
        self.assertIn(rr.status_code, (200, 201), "PUT stated_similarity 0")
        order0 = [x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]]
        rr = lin.put("/api/me/matching-preference", json={"stated_similarity": 1.0})
        self.assertIn(rr.status_code, (200, 201), "PUT stated_similarity 1")
        order1 = [x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]]
        self.assertEqual(set(order0), {"gu", "bai", "wen", "jiang", "chen"})
        self.assertEqual(set(order1), {"gu", "bai", "wen", "jiang", "chen"})
        print(f"\n[OBS] stated_similarity ordering: 0.0 -> {order0}; 1.0 -> {order1} (changed={order0 != order1})")

        # hard conflict does not block opening chat / messaging
        self.assertIn(lin.put("/api/me/relationship-expectation", json={"mode": "friend_only"}).status_code, (200, 201))
        self.assertIn(wen.put("/api/me/relationship-expectation", json={"mode": "romance_only"}).status_code, (200, 201))
        cid, created = self.create_conv(lin, "wen")
        self.assertTrue(created, "hard expectation conflict must NOT block opening a chat")
        m = self.send(lin, cid, "关系预期不同也能正常聊天")
        self.assertEqual(m["sender_id"], "lin")
        msgs, _ = self.messages(wen, cid)
        self.assertEqual([x["id"] for x in msgs], [m["id"]])

    # ================================================================ D
    def test_d_conversation_and_matching_default_on(self):
        h = self.h
        lin = h.demo_client("lin")
        gu = h.demo_client("gu")
        T = self.logical_date(lin)
        cid, created = self.create_conv(lin, "gu")
        self.assertTrue(created)
        cid2, created2 = self.create_conv(lin, "gu")
        self.assertEqual((cid2, created2), (cid, False), "repeat open must return same conversation")
        self.assertError(lin.post("/api/conversations", json={"target_user_id": "lin"}),
                         422, None, "open conversation with self")
        self.assertError(lin.post("/api/conversations", json={"target_user_id": "no_such_user"}),
                         404, None, "open conversation with unknown target")

        card = self.card(lin, cid)
        self.check_card_shape(card, "new conv lin-gu")
        self.assertEqual(card["state"], "active")
        self.assertEqual(card["consent"]["my_status"], "granted")
        self.assertEqual(card["consent"]["peer_status"], "granted")
        self.assertIs(card["consent"]["effective"], True)
        self.assertIsInstance(card["consent"]["effective_since"], str)
        self.assertIs(card["consent"]["frozen"], False)
        self.assertEqual(card["dynamics"], {"presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": None})
        self.assertEqual(card["friend_state"], "none")
        self.assertFalse(card["pinned"] or card["is_friend"])
        self.assertIsNone(card["last_message"])
        gcard = self.card(gu, cid)
        self.assertEqual(gcard["consent"]["my_status"], "granted")
        self.assertEqual(gcard["dynamics"]["state"], "default")

        m1 = self.send(lin, cid, "消息一")
        m2 = self.send(gu, cid, "消息二")
        m3 = self.send(lin, cid, "  空格消息  ")
        self.assertEqual(m3["body"], "空格消息", "message body must be trimmed")
        for m in (m1, m2, m3):
            self.assertEqual(set(m.keys()), MESSAGE_KEYS, f"message keys: {m}")
            self.assertTrue(m["created_at"].startswith(T))
        self.assertError(lin.post(f"/api/conversations/{cid}/messages", json={"body": "   "}),
                         (400, 422), None, "blank message")
        self.assertError(lin.post(f"/api/conversations/{cid}/messages", json={"body": "x" * 2001}),
                         (400, 422), None, "message > 2000 chars")
        msgs, last_seq = self.messages(lin, cid)
        self.assertEqual([m["id"] for m in msgs], [m1["id"], m2["id"], m3["id"]])
        self.assertEqual(last_seq, msgs[-1]["seq"])

        # one participant off: the other still has matching on; conversation remains effective
        rv = self.revoke(gu, cid)
        self.assertEqual((rv["my_status"], rv["peer_status"]), ("revoked", "granted"))
        self.assertIs(rv["effective"], True)
        self.assertEqual(self.card(lin, cid)["consent"]["peer_status"], "revoked")
        job_t = self.settle(lin)
        self.assert_outcomes_canonical(job_t, "settle T (today's messages outside window)")
        self.assertEqual(self.outcomes_map(job_t)[cid]["outcome"], "skipped_no_messages")

        # both off -> skipped_not_effective
        self.revoke(lin, cid)
        job_off = self.settle(lin)
        self.assert_outcomes_canonical(job_off, "settle T (both switches off)")
        o = self.outcomes_map(job_off)[cid]
        self.assertEqual(o["outcome"], "skipped_not_effective", f"both off outcome: {o}")
        self.assertIs(o["consent_effective"], False)

        # both on again -> backfill window messages on next day's settlement
        self.grant(lin, cid)
        self.grant(gu, cid)
        T1 = day_add(T, 1)
        self.time_travel(lin, T1)
        job1 = self.settle(lin)
        self.assert_outcomes_canonical(job1, "settle T+1 (backfill)")
        o1 = self.outcomes_map(job1)[cid]
        self.assertEqual(o1["outcome"], "processed", f"backfilled messages should process: {o1}")
        self.assertIs(o1["consent_effective"], True)
        self.assertEqual(o1["message_count"], 3, "all 3 messages from the window must be backfilled")
        self.assertIs(o1["dynamics_updated"], True)
        c = self.card(lin, cid)
        self.assertEqual(c["dynamics"]["state"], "active")
        self.assertIs(c["consent"]["frozen"], False)
        self.assertGreater(c["dynamics"]["presence"], 0.0)
        self.assertLessEqual(c["dynamics"]["opacity"], 1.0)
        self.assertGreaterEqual(c["dynamics"]["opacity"], 0.2)
        msgs2, _ = self.messages(lin, cid)
        self.assertEqual([m["id"] for m in msgs2], [m1["id"], m2["id"], m3["id"]])

    def test_d_matching_one_side_updates_own_profile_only_and_dynamics_need_both(self):
        h = self.h
        lin = h.demo_client("lin")
        gu = h.demo_client("gu")
        T = self.logical_date(lin)
        cid, _ = self.create_conv(lin, "gu")
        self.revoke(gu, cid)
        self.send(lin, cid, "我喜欢周末去爬山和看展")
        self.send(gu, cid, "我最近在学摄影")
        exp0 = self.export_data(lin)
        profiles0 = {p["user_id"]: p["data_json"] for p in exp0["user_profiles"]}
        dyn0 = self.dynamics_row_ids(lin)
        T1 = day_add(T, 1)
        self.time_travel(lin, T1)
        job = self.settle(lin)
        self.assert_outcomes_canonical(job, "settle T+1 one side on")
        o = self.outcomes_map(job)[cid]
        self.assertEqual(o["outcome"], "processed")
        self.assertIs(o["consent_effective"], True)
        self.assertIs(o["dynamics_updated"], False, "dynamics require both sides on")
        exp1 = self.export_data(lin)
        profiles1 = {p["user_id"]: p["data_json"] for p in exp1["user_profiles"]}
        self.assertNotEqual(profiles0["lin"], profiles1["lin"])
        self.assertEqual(profiles0["gu"], profiles1["gu"], "gu is off -> own profile must not update")
        dyn1 = self.dynamics_row_ids(lin)
        self.assertNotIn(cid, dyn1 or set())
        if dyn0 is not None:
            self.assertNotIn(cid, dyn0)

        # gu re-enables -> backfilled profile update + dynamics computed
        self.grant(gu, cid)
        job2 = self.settle(lin)
        self.assert_outcomes_canonical(job2, "settle T+1 after gu re-enables")
        o2 = self.outcomes_map(job2)[cid]
        self.assertEqual(o2["outcome"], "processed")
        self.assertIs(o2["dynamics_updated"], True)
        exp2 = self.export_data(lin)
        profiles2 = {p["user_id"]: p["data_json"] for p in exp2["user_profiles"]}
        self.assertNotEqual(profiles1["gu"], profiles2["gu"])
        self.assertIn(cid, self.dynamics_row_ids(lin) or set())

    def test_d_matching_switch_is_account_level_and_legacy_alias_works(self):
        h = self.h
        lin = h.demo_client("lin")
        gu = h.demo_client("gu")
        T = self.logical_date(lin)
        cid, _ = self.create_conv(lin, "gu")
        cid_bai, _ = self.create_conv(lin, "bai")
        # legacy per-conversation alias now toggles the account-level switch
        rv = self.revoke(lin, cid)
        self.assertEqual(rv["my_status"], "revoked")
        self.assertEqual(rv["peer_status"], "granted")
        self.assertIs(lin.get("/api/me").json()["matching_enabled"], False)
        self.assertEqual(self.card(lin, cid_bai)["consent"]["my_status"], "revoked",
                         "switch must apply to every conversation")
        self.assertEqual(self.card(gu, cid)["consent"]["peer_status"], "revoked")
        r = lin.put("/api/me/matching-enabled", json={"enabled": True})
        self.assertEqual(r.status_code, 200)
        self.assertIs(lin.get("/api/me").json()["matching_enabled"], True)
        self.assertEqual(self.card(lin, cid_bai)["consent"]["my_status"], "granted")
        invalid = lin.put("/api/me/matching-enabled", json={"enabled": "yes"})
        self.assertEqual(invalid.status_code, 422)
        self.grant(lin, cid)
        self.assertEqual(self.card(lin, cid)["consent"]["my_status"], "granted")

    def test_d_access_control(self):
        h = self.h
        lin = h.demo_client("lin")
        gu = h.demo_client("gu")
        zhou = h.demo_client("zhou")
        cid, _ = self.create_conv(lin, "gu")
        # unauthenticated (no cookie) -> 401 unauthenticated
        unauth = h.base
        for method, path, kw in (
            ("get", "/api/me", {}), ("get", "/api/questions", {}), ("get", "/api/recommendations", {}),
            ("get", "/api/conversations", {}), ("get", f"/api/conversations/{cid}", {}),
            ("get", f"/api/conversations/{cid}/messages", {}), ("get", f"/api/conversations/{cid}/topics", {}),
            ("post", f"/api/conversations/{cid}/messages", {"json": {"body": "x"}}),
            ("put", f"/api/conversations/{cid}/match-consent", {}),
            ("delete", f"/api/conversations/{cid}/match-consent", {}),
            ("post", f"/api/conversations/{cid}/hide", {}), ("post", f"/api/conversations/{cid}/end", {}),
            ("post", "/api/blocks", {"json": {"target_user_id": "gu"}}),
            ("post", "/api/reports", {"json": {"target_user_id": "gu", "reason_code": "other"}}),
            ("get", "/api/admin/state", {}), ("get", "/api/admin/jobs", {}),
            ("get", "/api/admin/export", {}),
            ("post", "/api/admin/settlement", {"json": {}}),
            ("post", "/api/admin/time-travel", {"json": {"date": "2026-12-26"}}),
            ("post", "/api/admin/reset", {}),
        ):
            rr = getattr(unauth, method)(path, **kw)
            self.assertError(rr, 401, "unauthenticated", f"{method.upper()} {path} (no cookie)")
        # public endpoints still fine
        self.assertEqual(unauth.get("/api/demo/users").status_code, 200)
        self.assertEqual(unauth.get("/api/avatars/lin").status_code, 200)

        # non-participant -> 404 conversation_not_found for every conversation-scoped read/write
        for method, path, kw in (
            ("get", f"/api/conversations/{cid}", {}),
            ("get", f"/api/conversations/{cid}/messages", {}),
            ("post", f"/api/conversations/{cid}/messages", {"json": {"body": "越权消息"}}),
            ("put", f"/api/conversations/{cid}/match-consent", {}),
            ("delete", f"/api/conversations/{cid}/match-consent", {}),
            ("get", f"/api/conversations/{cid}/topics", {}),
            ("post", f"/api/conversations/{cid}/friend-request", {}),
            ("post", f"/api/conversations/{cid}/friend-request/cancel", {}),
            ("post", f"/api/conversations/{cid}/hide", {}),
            ("post", f"/api/conversations/{cid}/restore", {}),
            ("post", f"/api/conversations/{cid}/end", {}),
        ):
            rr = getattr(zhou, method)(path, **kw)
            self.assertError(rr, 404, "conversation_not_found", f"non-participant {method.upper()} {path}")
        zhou_all = [c["conversation_id"] for c in zhou.get("/api/conversations?scope=all").json()["items"]]
        self.assertNotIn(cid, zhou_all, "non-participant must not see the conversation in scope=all")
        # participant sanity after failed intrusion: nothing was written by zhou
        self.assertEqual(len(self.messages(lin, cid)[0]), 0, "unauthorized message must not be stored")

        # unknown conversation id -> 404 conversation_not_found (even for participant)
        self.assertError(lin.get("/api/conversations/conv_does_not_exist"), 404, "conversation_not_found",
                         "unknown conversation id")

        # non-admin registered user -> 403 admin_required on every /api/admin/*
        email = f"qa_{uuid.uuid4().hex[:10]}@example.com"
        c = h.new_client()
        rr = c.post("/api/auth/register", json={"display_name": "QA 非管理员", "email": email, "password": "qa-secret-123"})
        self.assertStatus(rr, 201, "register non-admin")
        for method, path, kw in (
            ("get", "/api/admin/state", {}), ("get", "/api/admin/jobs", {}),
            ("get", "/api/admin/export", {}),
            ("post", "/api/admin/settlement", {"json": {}}),
            ("post", "/api/admin/time-travel", {"json": {"date": "2026-12-26"}}),
            ("post", "/api/admin/reset", {}),
        ):
            rr = getattr(c, method)(path, **kw)
            self.assertError(rr, 403, "admin_required", f"non-admin {method.upper()} {path}")
        # failed reset attempt must not destroy the state / lin's session
        self.assertStatus(lin.get("/api/me"), 200, "lin still logged in after non-admin reset attempt")
        self.assertEqual(self.card(lin, cid)["conversation_id"], cid)

    def test_d_friends_pending_accept_and_settle(self):
        h = self.h
        lin = h.demo_client("lin")
        gu = h.demo_client("gu")
        zhou = h.demo_client("zhou")
        T = self.logical_date(lin)
        cid, _ = self.create_conv(lin, "gu")
        # request
        r = lin.post(f"/api/conversations/{cid}/friend-request")
        self.assertIn(r.status_code, (200, 201), f"friend request: {r.status_code} {r.text[:200]}")
        fr = r.json()
        self.assertEqual(set(fr.keys()), {"friend_state", "friend_request_id", "is_friend"}, f"friend-request resp: {fr}")
        self.assertEqual(fr["friend_state"], "pending_out")
        self.assertIsInstance(fr["friend_request_id"], str)
        self.assertIs(fr["is_friend"], False)
        fid = fr["friend_request_id"]
        lc = self.card(lin, cid)
        gc = self.card(gu, cid)
        self.assertEqual(lc["friend_state"], "pending_out")
        self.assertEqual(gc["friend_state"], "pending_in")
        self.assertEqual(lc["friend_request_id"], fid)
        self.assertEqual(gc["friend_request_id"], fid)
        self.assertFalse(lc["pinned"] or lc["is_friend"])
        self.assertEqual(lc["dynamics"]["state"], "default")
        # only the requested party may accept
        for who, client in (("requester lin", lin), ("unrelated zhou", zhou)):
            rr = client.post(f"/api/friend-requests/{fid}/accept")
            self.assertError(rr, 403, "forbidden", f"{who} must not accept someone else's friend request")
        # recipient accepts -> friends
        rr = gu.post(f"/api/friend-requests/{fid}/accept")
        self.assertIn(rr.status_code, (200, 201), f"recipient accept: {rr.status_code} {rr.text[:200]}")
        lc = self.card(lin, cid)
        gc = self.card(gu, cid)
        for card, name in ((lc, "lin"), (gc, "gu")):
            self.assertEqual(card["friend_state"], "friends", name)
            self.assertIsNone(card["friend_request_id"], name)
            self.assertIs(card["is_friend"], True, name)
            self.assertIs(card["pinned"], True, name)
            self.assertEqual(card["dynamics"]["state"], "friend", name)
            self.assertEqual(card["dynamics"]["presence"], 1.0, name)
            self.assertEqual(card["dynamics"]["opacity"], 1.0, name)
        # contacts contain both directions
        for client, other, self_id in ((lin, "gu", "lin"), (gu, "lin", "gu")):
            cr = client.get("/api/contacts")
            self.assertStatus(cr, 200, "GET /api/contacts")
            contacts = cr.json()
            self.assertIsInstance(contacts, list, f"GET /api/contacts should be a list (got {type(contacts).__name__}: {str(contacts)[:120]})")
            entry = next((c for c in contacts if c.get("user_id") == other), None)
            self.assertIsNotNone(entry, f"{self_id} contacts should include {other}: {contacts}")
            self.assertEqual(set(entry.keys()), {"user_id", "display_name", "avatar_url", "profile_summary", "conversation_id"})
            self.assertEqual(entry["conversation_id"], cid)
            self.assertEqual(set(entry["profile_summary"].keys()), {"public_tags", "public_line"})
            self.assertNoForbidden(entry, "contact entry")
        # both directions leave recommendation pools
        lin_ids = {x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]}
        self.assertNotIn("gu", lin_ids)
        gu_ids = {x["candidate_id"] for x in gu.get("/api/recommendations").json()["items"]}
        self.assertNotIn("lin", gu_ids)
        # friend hide/end -> 409; restore idempotent 200; state stays active
        for actor, client in (("lin", lin), ("gu", gu)):
            for action in ("hide", "end"):
                rr = client.post(f"/api/conversations/{cid}/{action}")
                self.assertError(rr, 409, "invalid_state_transition", f"friend {actor} {action}")
            self.assertEqual(self.card(client, cid)["state"], "active")
        for client in (lin, gu):
            rr = client.post(f"/api/conversations/{cid}/restore")
            self.assertIn(rr.status_code, (200, 201), f"friend restore: {rr.status_code} {rr.text[:200]}")
            self.assertEqual(self.card(client, cid)["state"], "active")
        active_ids = [x["conversation_id"] for x in lin.get("/api/conversations?scope=active").json()["items"]]
        self.assertIn(cid, active_ids, "friend conversation must stay in active list")
        hist_ids = [x["conversation_id"] for x in lin.get("/api/conversations?scope=history").json()["items"]]
        self.assertNotIn(cid, hist_ids, "friend conversation must not appear in history")
        st = self.admin_state(lin)
        acv = next(x for x in st["conversations"] if x["id"] == cid)
        self.assertEqual(acv["friend_state"], "friends")
        self.assertEqual(acv["states"]["lin"], "active")

        # friend + effective consent still settles (processed)
        time.sleep(SLEEP)
        self.grant(lin, cid)
        self.grant(gu, cid)
        time.sleep(SLEEP)
        msg = self.send(lin, cid, "好友有效消息")
        T1 = day_add(T, 1)
        self.time_travel(lin, T1)
        job = self.settle(lin)
        self.assert_outcomes_canonical(job, "settle T+1 friend")
        o = self.outcomes_map(job)[cid]
        self.assertEqual(o["outcome"], "processed", f"friend + effective must still be settled: {o}")
        self.assertIs(o["consent_effective"], True)
        self.assertEqual(o["message_count"], 1)
        self.assertIs(o["dynamics_updated"], True)
        # card display remains friend override
        for card in (self.card(lin, cid), self.card(gu, cid)):
            self.assertEqual(card["dynamics"]["state"], "friend")
            self.assertEqual(card["dynamics"]["presence"], 1.0)
            self.assertEqual(card["dynamics"]["opacity"], 1.0)
            self.assertEqual(card["friend_state"], "friends")
            self.assertTrue(card["pinned"])
        # friend request while already friends is idempotent
        rr = lin.post(f"/api/conversations/{cid}/friend-request")
        self.assertIn(rr.status_code, (200, 201), f"friend-request while friends: {rr.status_code}")
        self.assertEqual(rr.json().get("friend_state"), "friends")
        self.assertIs(rr.json().get("is_friend"), True)
        self.assertIsNone(rr.json().get("friend_request_id"))
        # unfriend: either participant may delete; mutual, idempotent, chat/consent retained
        rr = gu.delete(f"/api/conversations/{cid}/friend")
        self.assertIn(rr.status_code, (200, 201), f"unfriend: {rr.status_code} {rr.text[:200]}")
        self.assertEqual(rr.json(), {"friend_state": "none", "friend_request_id": None, "is_friend": False})
        for client, who in ((lin, "lin"), (gu, "gu")):
            card = self.card(client, cid)
            self.assertEqual(card["friend_state"], "none", who)
            self.assertIs(card["is_friend"], False, who)
            self.assertIs(card["pinned"], False, who)
            self.assertNotEqual(card["dynamics"]["state"], "friend", who)
            self.assertIs(card["consent"]["effective"], True, f"{who}: consent must not change")
            contacts = client.get("/api/contacts").json()
            others = {"gu"} if who == "lin" else {"lin"}
            self.assertFalse(any(c.get("user_id") in others for c in contacts), f"{who} contacts after unfriend: {contacts}")
        rr = lin.delete(f"/api/conversations/{cid}/friend")
        self.assertIn(rr.status_code, (200, 201), f"unfriend idempotent: {rr.status_code}")
        self.assertEqual(rr.json()["friend_state"], "none")
        # non-friend conversation can be hidden/restored again
        rr = lin.post(f"/api/conversations/{cid}/hide")
        self.assertIn(rr.status_code, (200, 201), f"hide after unfriend: {rr.status_code}")
        rr = lin.post(f"/api/conversations/{cid}/restore")
        self.assertIn(rr.status_code, (200, 201), f"restore after unfriend: {rr.status_code}")
        # can become friends again with a new request after unfriend
        rr = lin.post(f"/api/conversations/{cid}/friend-request")
        self.assertEqual(rr.json().get("friend_state"), "pending_out")
        self.assertIsInstance(rr.json().get("friend_request_id"), str)

    def test_d_friend_never_effective_cancel_decline_autoaccept(self):
        h = self.h
        # --- friend defaults to matching ON; no messages in window -> skipped_no_messages
        su = h.demo_client("su")
        bai = h.demo_client("bai")
        T = self.logical_date(su)
        cid, _ = self.create_conv(su, "bai")
        rr = su.post(f"/api/conversations/{cid}/friend-request")
        self.assertIn(rr.status_code, (200, 201))
        fid = rr.json()["friend_request_id"]
        rr = bai.post(f"/api/friend-requests/{fid}/accept")
        self.assertIn(rr.status_code, (200, 201))
        self.assertEqual(self.card(su, cid)["friend_state"], "friends")
        self.assertEqual(self.card(bai, cid)["friend_state"], "friends")
        job = self.settle(su)  # same-day settle: effective, no messages in window yet
        self.assert_outcomes_canonical(job, "friend default-on settle")
        o = self.outcomes_map(job)[cid]
        self.assertEqual(o["outcome"], "skipped_no_messages", f"friend with default-on matching: {o}")
        self.assertIs(o["consent_effective"], True)
        self.assertEqual(o["message_count"], 0)
        sc = self.card(su, cid)
        self.assertIs(sc["consent"]["effective"], True)
        self.assertEqual(sc["dynamics"]["state"], "friend", "friend card shows friend override regardless")
        self.assertEqual(sc["dynamics"]["presence"], 1.0)
        self.assertEqual(sc["dynamics"]["opacity"], 1.0)
        st = self.admin_state(su)
        cv = next(x for x in st["conversations"] if x["id"] == cid)
        self.assertEqual(cv["friend_state"], "friends")
        self.assertIs(cv["consent"]["effective"], True)
        # friend card/admin state show the friend override; no messages yet -> no feature rows
        dyn_cv = cv.get("dynamics")
        self.assertIsNotNone(dyn_cv, "admin state should expose the friend-card dynamics view")
        self.assertEqual(dyn_cv.get("state"), "friend", f"friend conv dynamics view: {dyn_cv!r}")
        self.assertEqual(dyn_cv.get("presence"), 1.0)
        self.assertEqual(dyn_cv.get("opacity"), 1.0)
        dyn_ids = self.dynamics_row_ids(su)
        if dyn_ids is not None:
            self.assertNotIn(cid, self.feature_row_ids(su) or set(),
                             "no messages in window -> no daily feature rows")

        # --- cancel / decline / auto-accept on a different pair (reset to keep demo state clean)
        h.reset()
        lin = h.demo_client("lin")
        bai = h.demo_client("bai")
        cid, _ = self.create_conv(lin, "bai")
        rr = lin.post(f"/api/conversations/{cid}/friend-request")
        self.assertIn(rr.status_code, (200, 201))
        f1 = rr.json()["friend_request_id"]
        rr = lin.post(f"/api/conversations/{cid}/friend-request/cancel")
        self.assertIn(rr.status_code, (200, 201), f"cancel pending: {rr.status_code} {rr.text[:200]}")
        cj = rr.json()
        self.assertEqual(cj.get("friend_state"), "none")
        self.assertIsNone(cj.get("friend_request_id"))
        self.assertIs(cj.get("is_friend"), False)
        self.assertEqual(self.card(lin, cid)["friend_state"], "none")
        self.assertIsNone(self.card(lin, cid)["friend_request_id"])
        # stale id cannot be accepted after cancel -> 404 friend_request_not_found
        self.assertError(bai.post(f"/api/friend-requests/{f1}/accept"), 404, "friend_request_not_found",
                         "accept cancelled friend request")

        # new request -> recipient declines
        rr = lin.post(f"/api/conversations/{cid}/friend-request")
        self.assertIn(rr.status_code, (200, 201))
        f2 = rr.json()["friend_request_id"]
        rr = bai.post(f"/api/friend-requests/{f2}/decline")
        self.assertIn(rr.status_code, (200, 201), f"decline: {rr.status_code} {rr.text[:200]}")
        self.assertEqual(self.card(lin, cid)["friend_state"], "none")
        self.assertEqual(self.card(bai, cid)["friend_state"], "none")
        # declined request cannot be accepted later -> 404 friend_request_not_found (CONTRACT:136 "否则 403/404")
        self.assertError(bai.post(f"/api/friend-requests/{f2}/accept"), 404, "friend_request_not_found",
                         "accept declined friend request")

        # mutual requests auto-accept: bai sends a request while lin's is pending
        rr = lin.post(f"/api/conversations/{cid}/friend-request")
        self.assertIn(rr.status_code, (200, 201))
        self.assertEqual(rr.json()["friend_state"], "pending_out")
        rr = bai.post(f"/api/conversations/{cid}/friend-request")
        self.assertIn(rr.status_code, (200, 201), f"mutual request: {rr.status_code} {rr.text[:200]}")
        mj = rr.json()
        self.assertEqual(mj.get("friend_state"), "friends", f"mutual request should auto-accept: {mj}")
        self.assertIs(mj.get("is_friend"), True)
        self.assertEqual(self.card(lin, cid)["friend_state"], "friends")
        self.assertEqual(self.card(bai, cid)["friend_state"], "friends")

    def test_d_hide_end_restore(self):
        h = self.h
        lin = h.demo_client("lin")
        zhou = h.demo_client("zhou")
        T = self.logical_date(lin)
        card0 = self.conv_with(lin, "zhou")
        cid = card0["conversation_id"]
        consent0 = card0["consent"]
        dyn0 = card0["dynamics"]
        self.assertEqual(card0["state"], "active")

        # hide: only my view; history; still readable/sendable; peer unaffected
        rr = lin.post(f"/api/conversations/{cid}/hide")
        self.assertIn(rr.status_code, (200, 201), f"hide: {rr.status_code} {rr.text[:200]}")
        lc = self.card(lin, cid)
        self.assertEqual(lc["state"], "hidden")
        self.assertEqual(lc["consent"], consent0, "hide must not change consent")
        self.assertEqual(lc["dynamics"], dyn0, "hide must not change dynamics")
        active = [x["conversation_id"] for x in lin.get("/api/conversations?scope=active").json()["items"]]
        self.assertNotIn(cid, active, "hidden conversation must leave my active list")
        hist = [x["conversation_id"] for x in lin.get("/api/conversations?scope=history").json()["items"]]
        self.assertIn(cid, hist, "hidden conversation must appear in my history")
        self.assertEqual(self.card(zhou, cid)["state"], "active", "peer's state must be unaffected")
        zactive = [x["conversation_id"] for x in zhou.get("/api/conversations?scope=active").json()["items"]]
        self.assertIn(cid, zactive)
        zh = [x["conversation_id"] for x in zhou.get("/api/conversations?scope=history").json()["items"]]
        self.assertNotIn(cid, zh)
        m_hidden = self.send(lin, cid, "隐藏时仍可发送")
        self.assertEqual(m_hidden["sender_id"], "lin")
        self.assertEqual(self.messages(zhou, cid)[0][-1]["body"], "隐藏时仍可发送")
        # only the owner restores; peer's restore does not affect my state
        self.assertIn(zhou.post(f"/api/conversations/{cid}/restore").status_code, (200, 201))
        self.assertEqual(self.card(lin, cid)["state"], "hidden", "peer restore must not restore my view")
        rr = lin.post(f"/api/conversations/{cid}/restore")
        self.assertIn(rr.status_code, (200, 201))
        self.assertEqual(self.card(lin, cid)["state"], "active")
        self.assertIn(cid, [x["conversation_id"] for x in lin.get("/api/conversations?scope=active").json()["items"]])
        self.assertNotIn(cid, [x["conversation_id"] for x in lin.get("/api/conversations?scope=history").json()["items"]])
        # idempotent restore on active
        self.assertIn(lin.post(f"/api/conversations/{cid}/restore").status_code, (200, 201))

        pre_end = self.card(lin, cid)
        dyn_after_hidden_msg = pre_end["dynamics"]
        print(f"\n[OBS] hide/end test: dynamics before hidden message={dyn0}, after sending a message={dyn_after_hidden_msg} "
              f"(engine card_dynamics may apply a display-time recency boost; stored row only changes at settlement)")

        # end: my state ended; I cannot send; peer can; history; restore
        rr = lin.post(f"/api/conversations/{cid}/end")
        self.assertIn(rr.status_code, (200, 201))
        lc = self.card(lin, cid)
        self.assertEqual(lc["state"], "ended")
        self.assertEqual(lc["consent"], pre_end["consent"], "end must not change consent")
        self.assertEqual(lc["dynamics"], pre_end["dynamics"], "end must not change dynamics")
        self.assertNotIn(cid, [x["conversation_id"] for x in lin.get("/api/conversations?scope=active").json()["items"]])
        self.assertIn(cid, [x["conversation_id"] for x in lin.get("/api/conversations?scope=history").json()["items"]])
        self.assertEqual(self.card(zhou, cid)["state"], "active")
        self.assertError(lin.post(f"/api/conversations/{cid}/messages", json={"body": "结束后发送"}),
                         409, "invalid_state_transition", "ended participant sends message")
        m_peer = self.send(zhou, cid, "对方仍可发送")
        self.assertEqual(m_peer["sender_id"], "zhou")
        self.assertEqual(self.messages(lin, cid)[0][-1]["body"], "对方仍可发送")
        # restore returns to active and sending works again
        self.assertIn(lin.post(f"/api/conversations/{cid}/restore").status_code, (200, 201))
        self.assertEqual(self.card(lin, cid)["state"], "active")
        m_again = self.send(lin, cid, "恢复后再次发送")
        self.assertEqual(m_again["sender_id"], "lin")
        self.assertIn(cid, [x["conversation_id"] for x in lin.get("/api/conversations?scope=active").json()["items"]])

        # end modes: closed blocks peer sending; notify allows sending + unread reminder; editable while ended
        bai = h.demo_client("bai")
        cid2, _ = self.create_conv(lin, "bai")
        rr = lin.post(f"/api/conversations/{cid2}/end", json={"mode": "closed"})
        self.assertIn(rr.status_code, (200, 201), f"end closed: {rr.status_code} {rr.text[:200]}")
        lc = self.card(lin, cid2)
        self.assertEqual(lc["state"], "ended")
        self.assertEqual(lc["end_mode"], "closed")
        self.assertIs(lc["can_send"], False)
        bc = self.card(bai, cid2)
        self.assertEqual(bc["peer_end_mode"], "closed")
        self.assertIs(bc["can_send"], False)
        self.assertError(bai.post(f"/api/conversations/{cid2}/messages", json={"body": "closed 下应被拒绝"}),
                         409, "conversation_closed", "peer sends to closed-ended conversation")
        rr = lin.put(f"/api/conversations/{cid2}/end-mode", json={"mode": "notify"})
        self.assertEqual(rr.status_code, 200, rr.text)
        self.assertEqual(self.card(lin, cid2)["end_mode"], "notify")
        self.assertIs(self.card(bai, cid2)["can_send"], True)
        self.send(bai, cid2, "notify 下的新消息")
        self.assertEqual(self.card(lin, cid2)["unread"], 1)
        self.assertEqual(lin.get("/api/me").json()["unread_total"], 1)
        hist_card = next(x for x in lin.get("/api/conversations?scope=history").json()["items"]
                         if x["conversation_id"] == cid2)
        self.assertEqual(hist_card["unread"], 1)
        rr = lin.post(f"/api/conversations/{cid2}/read")
        self.assertEqual(rr.status_code, 200, rr.text)
        self.assertEqual(self.card(lin, cid2)["unread"], 0)
        self.assertEqual(lin.get("/api/me").json()["unread_total"], 0)
        # changing back to closed clears unread and blocks peer again
        self.assertEqual(lin.put(f"/api/conversations/{cid2}/end-mode", json={"mode": "closed"}).status_code, 200)
        self.assertEqual(self.card(lin, cid2)["unread"], 0)
        self.assertError(bai.post(f"/api/conversations/{cid2}/messages", json={"body": "再次应被拒绝"}),
                         409, "conversation_closed", "peer sends after switching back to closed")
        # restore re-enables sending
        self.assertEqual(lin.post(f"/api/conversations/{cid2}/restore").status_code, 200)
        self.assertIs(self.card(bai, cid2)["can_send"], True)
        self.send(bai, cid2, "恢复后可以继续发送")
        # invalid mode / edit while active
        self.assertEqual(lin.post(f"/api/conversations/{cid2}/end", json={"mode": "bad"}).status_code, 422)
        self.assertEqual(lin.put(f"/api/conversations/{cid2}/end-mode", json={"mode": "notify"}).status_code, 409)

    def test_d_block_report_semantics(self):
        h = self.h
        lin = h.demo_client("lin")
        zhou = h.demo_client("zhou")
        gu = h.demo_client("gu")
        bai = h.demo_client("bai")
        cid_z = self.conv_with(lin, "zhou")["conversation_id"]
        card_before = self.card(lin, cid_z)
        consent_before = card_before["consent"]
        dyn_before = card_before["dynamics"]
        n_msgs_before = len(self.messages(lin, cid_z)[0])

        # block an existing-chat partner: conversation + consent + dynamics untouched; still sendable
        rr = lin.post("/api/blocks", json={"target_user_id": "zhou"})
        self.assertIn(rr.status_code, (200, 201), f"block: {rr.status_code} {rr.text[:200]}")
        self.assertEqual(rr.json().get("blocked"), True)
        card_after = self.card(lin, cid_z)
        self.assertEqual(card_after["consent"], consent_before, "block must not change consent")
        self.assertEqual(card_after["dynamics"], dyn_before, "block must not change dynamics")
        self.assertIs(card_after["consent"]["frozen"], False, "block must never freeze")
        self.assertEqual(card_after["state"], "active", "block must not hide the conversation")
        self.assertEqual(self.card(zhou, cid_z)["state"], "active")
        self.assertIn(cid_z, [x["conversation_id"] for x in lin.get("/api/conversations?scope=active").json()["items"]],
                      "blocked conversation must remain in active list")
        self.assertIn(cid_z, [x["conversation_id"] for x in zhou.get("/api/conversations?scope=active").json()["items"]])
        m1 = self.send(lin, cid_z, "屏蔽后仍可发送")
        self.assertEqual(m1["sender_id"], "lin")
        m2 = self.send(zhou, cid_z, "对方也仍可发送")
        self.assertEqual(m2["sender_id"], "zhou")
        self.assertEqual(len(self.messages(lin, cid_z)[0]), n_msgs_before + 2)
        # my block list is read-only; block visible to me, not to the peer (not their block)
        bl = lin.get("/api/me/blocks")
        self.assertStatus(bl, 200, "GET /api/me/blocks")
        blocks = bl.json()
        self.assertIsInstance(blocks, list)
        entry = next((b for b in blocks if b.get("user_id") == "zhou"), None)
        self.assertIsNotNone(entry, f"block list should contain zhou: {blocks}")
        self.assertEqual(set(entry.keys()), {"user_id", "display_name", "avatar_url", "blocked_at"})
        self.assertNoForbidden(entry, "block entry")
        for b in blocks:
            self.assertNotIn("unblock", " ".join(map(str, b.keys())).lower())
        zhou_blocks = zhou.get("/api/me/blocks").json()
        self.assertNotIn("lin", [b.get("user_id") for b in zhou_blocks], "peer's block list is not mine")
        # no unblock endpoint in v1
        for method, path, kw in (
            ("delete", "/api/blocks/zhou", {}),
            ("delete", "/api/me/blocks/zhou", {}),
            ("post", "/api/unblock", {"json": {"target_user_id": "zhou"}}),
        ):
            rr = getattr(lin, method)(path, **kw)
            self.assertIn(rr.status_code, (404, 405), f"{method.upper()} {path} must not exist (got {rr.status_code})")

        # Lead-confirmed v1 block semantics: block only removes from recommendation pools + gate; it does NOT
        # change consent/dynamics and does NOT exclude a conversation from settlement.
        job_b = self.settle(lin)
        self.assert_outcomes_canonical(job_b, "settle while blocked")
        ob = self.outcomes_map(job_b).get(cid_z)
        self.assertIsNotNone(ob, "blocked + effective conversation must still appear in settlement outcomes")
        self.assertEqual(ob["outcome"], "processed", f"block must not change settlement outcome: {ob}")
        self.assertIs(ob["consent_effective"], True)
        self.assertIs(ob["dynamics_frozen"], False)
        self.assertIs(job_b["counts"]["frozen"], 0, "block must never produce frozen outcomes")
        cblocked = self.card(lin, cid_z)
        self.assertIs(cblocked["consent"]["frozen"], False, "settlement while blocked must not freeze dynamics")
        self.assertEqual(cblocked["consent"], consent_before, "block must not change consent (even after settlement)")
        self.assertEqual(cblocked["dynamics"]["state"], "active")

        # block a candidate without conversation: mutual recommendation exclusion + cannot open chat
        rr = lin.post("/api/blocks", json={"target_user_id": "gu"})
        self.assertIn(rr.status_code, (200, 201))
        lin_ids = {x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]}
        gu_ids = {x["candidate_id"] for x in gu.get("/api/recommendations").json()["items"]}
        self.assertNotIn("gu", lin_ids, f"blocked gu must disappear from lin's recommendations: {lin_ids}")
        self.assertNotIn("lin", gu_ids, f"blocked lin must disappear from gu's recommendations too: {gu_ids}")
        for actor, client in (("lin", lin), ("gu", gu)):
            rr = client.post("/api/conversations", json={"target_user_id": "gu" if actor == "lin" else "lin"})
            self.assertError(rr, 403, "blocked_relationship", f"{actor} opens chat with blocked pair")
        # block must not affect unrelated candidates
        self.assertIn("bai", lin_ids)

        # report: excluded from reporter's recommendations only; chat unaffected; report != block
        rr = lin.post("/api/reports", json={"target_user_id": "bai", "reason_code": "harassment",
                                            "reason_text": "QA 验收用举报记录"})
        self.assertIn(rr.status_code, (200, 201), f"report: {rr.status_code} {rr.text[:200]}")
        self.assertEqual(rr.json().get("reported"), True)
        lin_ids2 = {x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]}
        self.assertNotIn("bai", lin_ids2, f"reported bai must leave my recommendations: {lin_ids2}")
        cid_b, created = self.create_conv(lin, "bai")
        self.assertTrue(created, "report must not block opening a chat (report != block)")
        m3 = self.send(lin, cid_b, "举报后仍可聊天")
        self.assertEqual(m3["sender_id"], "lin")
        self.assertEqual(self.card(lin, cid_b)["peer"]["id"], "bai")
        self.assertEqual(self.card(lin, cid_b)["consent"]["effective"], True)
        # invalid report payloads -> 422
        self.assertError(lin.post("/api/reports", json={"target_user_id": "bai", "reason_code": "not_a_code"}),
                         422, "validation_error", "report invalid reason_code")
        self.assertError(lin.post("/api/reports", json={"target_user_id": "bai"}),
                         422, "validation_error", "report missing reason_code")
        # existing-chat report doesn't alter consent/dynamics
        # (snapshot right before the report: messages sent earlier may have raised the
        #  display-only live recency value, so compare against the immediately-preceding card)
        pre_report = self.card(lin, cid_z)
        rr = lin.post("/api/reports", json={"target_user_id": "zhou", "reason_code": "spam"})
        self.assertIn(rr.status_code, (200, 201))
        self.assertEqual(self.card(lin, cid_z)["consent"], pre_report["consent"], "report must not change consent")
        self.assertEqual(self.card(lin, cid_z)["dynamics"], pre_report["dynamics"], "report must not change dynamics")
        self.assertIs(self.card(lin, cid_z)["consent"]["frozen"], False)

    def test_d_ai_simulation_whale_aiconfig_memory_and_disable(self):
        from v1.backend import ai

        h = self.h
        lin = h.demo_client("lin")
        gu = h.demo_client("gu")
        r = lin.post("/api/me/ai/enable", json={})
        self.assertError(r, 422, "invalid_api_key", "AI enable without key")
        self.assertEqual(r.json()["error"]["message"], "请输入正确api")
        with mock.patch("v1.backend.ai.validate_api_key", return_value=False):
            r = lin.post("/api/me/ai/enable", json={"api_key": "sk-wrong"})
        self.assertError(r, 422, "invalid_api_key", "AI enable with wrong key")
        self.assertEqual(r.json()["error"]["message"], "请输入正确api")
        self.assertNotIn("whale", [x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]])

        with mock.patch("v1.backend.ai.validate_api_key", return_value=True):
            r = lin.post("/api/me/ai/enable", json={"api_key": "sk-test-e2e"})
        self.assertStatus(r, 200, "AI enable success")
        self.assertEqual(r.json().get("message"), "接入成功")
        self.assertTrue(lin.get("/api/me").json()["ai_simulation"]["enabled"])
        recs = lin.get("/api/recommendations").json()["items"]
        self.assertEqual(recs[0]["candidate_id"], "whale")
        self.assertEqual(recs[0]["display_name"], "鲸鱼")
        self.assertNoForbidden(recs, "recommendations with whale")
        detail = lin.get("/api/recommendations/whale")
        self.assertStatus(detail, 200, "whale detail")
        self.assertTrue(detail.json()["reasons"])
        self.assertNoForbidden(detail.json(), "whale detail")
        self.assertNotIn("sk-test-e2e", r.text)

        # other users do not get the AI companion
        self.assertNotIn("whale", [x["candidate_id"] for x in gu.get("/api/recommendations").json()["items"]])
        self.assertError(gu.post("/api/conversations", json={"target_user_id": "whale"}),
                         403, "ai_not_enabled", "non-enabled user opens whale chat")

        data_dir = h.db_path.parent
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
        self.assertIn("知心大哥哥", aic)
        self.assertIn("可靠的前辈", aic)
        self.assertIn("角色边界（禁止OOC）", aic)
        self.assertIn("0.5–1 秒", aic)
        self.assertNotIn("sk-test-e2e", aic)
        ai_info = lin.get("/api/me").json()["ai_simulation"]
        self.assertEqual(ai_info["selected_role_card_id"], "gentle_sister")
        self.assertEqual(
            [c["name"] for c in ai_info["role_cards"][:3]],
            ["温柔大姐姐", "知心大哥哥", "可靠的前辈"],
        )
        # custom role card is written into aiconfig, selectable, and deletable
        r = lin.post(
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
        self.assertStatus(r, 200, "add custom role card")
        custom_id = r.json()["role_card"]["id"]
        self.assertEqual(r.json()["ai_simulation"]["selected_role_card_id"], custom_id)
        self.assertIn("爱操心的邻居姐姐", aic_path.read_text(encoding="utf-8"))
        self.assertError(lin.delete("/api/me/ai/role-cards/gentle_sister"),
                         403, "builtin_role_card", "delete built-in role card")
        r = lin.delete(f"/api/me/ai/role-cards/{custom_id}")
        self.assertStatus(r, 200, "delete custom role card")
        self.assertEqual(r.json()["selected_role_card_id"], "gentle_sister")
        aic_after_delete = aic_path.read_text(encoding="utf-8")
        self.assertNotIn("爱操心的邻居姐姐", aic_after_delete)
        self.assertIn("当前使用角色卡：温柔大姐姐（gentle_sister）", aic_after_delete)

        cid, _ = self.create_conv(lin, "whale")
        with mock.patch(
            "v1.backend.ai.generate_reply_for_user",
            return_value=("你好，我是鲸鱼。", None),
        ):
            r = lin.post(f"/api/conversations/{cid}/messages", json={"body": "你好鲸鱼"})
        self.assertStatus(r, 200, "AI proxied chat")
        self.assertEqual(r.json()["reply"]["sender_id"], "whale")
        self.assertEqual(r.json()["reply"]["body"], "你好，我是鲸鱼。")
        self.assertEqual([x["body"] for x in r.json()["replies"]], ["你好，我是鲸鱼。"])
        msgs, _ = self.messages(lin, cid)
        self.assertEqual([m["sender_id"] for m in msgs], ["lin", "whale"])
        mem = mem_path.read_text(encoding="utf-8")
        self.assertIn("## 用户：lin", mem)
        self.assertIn("你好鲸鱼", mem)
        self.assertIn("你好，我是鲸鱼。", mem)

        # the DeepSeek call receives both aiconfig and memory context
        captured = {}

        def fake_post(api_key, messages, **kwargs):
            captured["messages"] = list(messages)
            return "第二轮回复"

        with mock.patch("v1.backend.ai._post_chat", side_effect=fake_post):
            reply, err = ai.generate_reply_for_user("lin", "第二轮", "sk-test-e2e")
        self.assertIsNone(err)
        self.assertEqual(reply, "第二轮回复")
        system_text = captured["messages"][0]["content"]
        self.assertIn("aiconfig", system_text)
        self.assertIn("memory.md", system_text)
        self.assertIn("你好，我是鲸鱼。", system_text)
        self.assertIn("禁止OOC", system_text)
        self.assertIn("0.5–1 秒", system_text)
        self.assertIn("当前角色锁定", system_text)

        # admin-only 爽文模式 is not exposed to users; it maxes favorability and accepts proposals
        r = lin.post("/api/admin/ai-harem-mode", json={"enabled": True})
        self.assertStatus(r, 200, "enable harem debug mode")
        self.assertTrue(lin.get("/api/admin/state").json()["ai_harem_mode"])
        self.assertNotIn("ai_harem_mode", lin.get("/api/me").text)
        aic = aic_path.read_text(encoding="utf-8")
        self.assertIn("爽文模式：已开启", aic)
        self.assertIn("好感度：100/100", aic)
        with mock.patch("v1.backend.ai._post_chat", return_value="好啊，那我们现在就是对象了。"):
            r = lin.post(f"/api/conversations/{cid}/messages", json={"body": "我想和你处对象"})
        self.assertStatus(r, 200, "harem partner request")
        self.assertIn("关系状态：对象", aic_path.read_text(encoding="utf-8"))
        r = lin.post("/api/admin/ai-harem-mode", json={"enabled": False})
        self.assertStatus(r, 200, "disable harem debug mode")
        aic = aic_path.read_text(encoding="utf-8")
        self.assertIn("爽文模式：未开启", aic)
        self.assertIn("关系状态：默认", aic)
        captured_guard = {}

        def fake_guard(api_key, messages, **kwargs):
            captured_guard["messages"] = list(messages)
            return "我觉得还需要再相处看看。"

        with mock.patch("v1.backend.ai._post_chat", side_effect=fake_guard):
            reply, err = ai.generate_reply_for_user("lin", "我想和你处对象", "sk-test-e2e")
        self.assertIsNone(err)
        self.assertEqual(reply, "我觉得还需要再相处看看。")
        self.assertIn("【正常模式关系规则】", captured_guard["messages"][0]["content"])

        r = lin.get("/api/me/ai/memory")
        self.assertStatus(r, 200, "export memory")
        self.assertIn("你好鲸鱼", r.json()["content"])
        r = lin.post("/api/me/ai/memory/clear")
        self.assertStatus(r, 200, "clear memory")
        self.assertTrue(r.json()["cleared"])
        self.assertTrue(r.json()["conversation_cleared"])
        self.assertEqual(lin.get(f"/api/conversations/{cid}").status_code, 404)
        mem_after_clear = mem_path.read_text(encoding="utf-8")
        self.assertNotIn("## 用户：lin", mem_after_clear)
        self.assertNotIn("你好鲸鱼", mem_after_clear)
        r = lin.post(
            "/api/me/ai/memory/import",
            json={"content": "## 用户：lin\n\n### 2026-12-26T13:00:00\n- 用户：外部导入\n- 鲸鱼：收到\n"},
        )
        self.assertStatus(r, 200, "import memory")
        self.assertIn("外部导入", mem_path.read_text(encoding="utf-8"))
        self.assertIn("外部导入", lin.get("/api/me/ai/memory").json()["content"])
        r = lin.post("/api/conversations", json={"target_user_id": "whale"})
        self.assertStatus(r, 200, "reopen whale chat after memory clear")
        cid2 = r.json()["conversation_id"]

        r = lin.post("/api/me/ai/disable")
        self.assertStatus(r, 200, "AI disable")
        self.assertFalse(lin.get("/api/me").json()["ai_simulation"]["enabled"])
        self.assertNotIn("whale", [x["candidate_id"] for x in lin.get("/api/recommendations").json()["items"]])
        self.assertError(lin.post(f"/api/conversations/{cid2}/messages", json={"body": "关闭后发送"}),
                         409, "ai_disabled", "send after disabling AI")
        self.assertEqual(len(self.messages(lin, cid2)[0]), 0)
        self.assertIn("AI 模拟状态：已关闭", aic_path.read_text(encoding="utf-8"))

    # ================================================================ E
    def test_e_settlement_idempotent_and_canonical(self):
        h = self.h
        lin = h.demo_client("lin")
        T = self.logical_date(lin)
        cards_before = {it["peer"]["id"]: it for it in lin.get("/api/conversations?scope=active").json()["items"]}
        exp_before = None
        rr = lin.get("/api/admin/export")
        if rr.status_code == 200:
            exp_before = rr.json()
            sig_before = {
                "features": _row_signature(_rows_matching(exp_before, "feature")),
                "observations": _row_signature(_rows_matching(exp_before, "observation")),
            }
        else:
            self.assertEqual(rr.status_code, 404, f"/api/admin/export unexpected status {rr.status_code}")

        jobs_before = self.admin_jobs(lin)
        job1 = self.settle(lin, T)
        self.assertEqual(job1["day"], T)
        self.assert_outcomes_canonical(job1, "settlement run 1")
        self.assertEqual(job1["status"], "succeeded")
        self.assertTrue(job1.get("id"))
        om1 = self.outcomes_map(job1)
        # seeded expectations: account-level matching defaults ON -> all four seed conversations process
        for peer in ("zhou", "su", "xu", "lu"):
            self.assertEqual(om1[cards_before[peer]["conversation_id"]]["outcome"], "processed", f"{peer} run1")
        self.assertEqual(job1["counts"].get("processed"),
                         sum(1 for o in job1["outcomes"] if o["outcome"] == "processed"))

        job2 = self.settle(lin, T)  # repeat same day
        self.assertEqual(job2["day"], T)
        self.assert_outcomes_canonical(job2, "settlement run 2 (same day)")
        self.assertEqual(job2["status"], "succeeded")
        self.assertTrue(job2.get("id"))
        self.assertNotEqual(job1.get("id"), job2.get("id"), "each settlement run should produce its own job record")
        om2 = self.outcomes_map(job2)
        for cid, o1 in om1.items():
            self.assertIn(cid, om2, f"run2 missing outcome for {cid}")
            o2 = om2[cid]
            self.assertEqual(o2["outcome"], o1["outcome"], f"outcome changed on repeat for {cid}: {o1} vs {o2}")
            for field in ("consent_effective", "message_count", "observations_written",
                          "dynamics_updated", "dynamics_frozen"):
                self.assertEqual(o2[field], o1[field],
                                 f"idempotency: {field} changed for {cid}: {o1} vs {o2}")
        # cards after two runs: values equal those right after run 1; no duplicate effects
        cards1 = {it["peer"]["id"]: it for it in lin.get("/api/conversations?scope=active").json()["items"]}
        self.assertEqual(cards1["su"]["dynamics"], cards_before["su"]["dynamics"],
                         "same-day settlement must not drift su's stored dynamics")
        self.assertEqual(cards1["zhou"]["dynamics"], cards_before["zhou"]["dynamics"])
        self.assertEqual(cards1["lu"]["dynamics"]["state"], "active")
        jobs_after = self.admin_jobs(lin)
        self.assertGreaterEqual(len(jobs_after), len(jobs_before) + 2,
                                "two new settlement jobs should be recorded")
        self.assertEqual(len({j.get("id") for j in jobs_after}), len(jobs_after), "job ids must be unique")
        for j in jobs_after:
            self.assert_outcomes_canonical(j, f"jobs list job {j.get('id')}")
        day_jobs = [j for j in jobs_after if j.get("day") == T]
        self.assertGreaterEqual(len(day_jobs), 2)
        self.assertEqual(len({j.get("id") for j in day_jobs}), len(day_jobs))
        self.assertIn("conversations_total", job1["counts"]) if job1["counts"] else None
        # export: existing successful features/observations must not be overwritten/duplicated
        rr = lin.get("/api/admin/export")
        if rr.status_code == 200 and exp_before is not None:
            exp_after = rr.json()
            sig_after = {
                "features": _row_signature(_rows_matching(exp_after, "feature")),
                "observations": _row_signature(_rows_matching(exp_after, "observation")),
            }
            self.assertEqual(sig_after, sig_before,
                             "re-running the same logical day must not overwrite/duplicate features or observations")
        else:
            print("\n[NOTE] /api/admin/export not available; feature-level idempotency verified indirectly via outcomes/dynamics")

    def test_e_admin_job_counts_match_outcomes_for_ui(self):
        """Admin chips must show real canonical counts (frontend countsFor reads outcome_totals, then top-level)."""
        h = self.h
        lin = h.demo_client("lin")
        T = self.logical_date(lin)
        job = self.settle(lin, T)
        self.assert_outcomes_canonical(job, "counts check")
        counts = job.get("counts")
        self.assertIsInstance(counts, dict, f"job.counts missing: {job!r}")
        tally = {k: 0 for k in ("processed", "skipped_no_messages", "skipped_not_effective", "frozen", "failed")}
        for o in job["outcomes"]:
            tally[o["outcome"]] += 1
        totals = counts.get("outcome_totals") if isinstance(counts.get("outcome_totals"), dict) else counts
        missing = [k for k in tally if k not in totals]
        self.assertEqual(missing, [], f"canonical counts unavailable to admin UI (counts={counts!r}); missing={missing}")
        for k, v in tally.items():
            self.assertEqual(int(totals[k]), v, f"admin-visible count for {k} wrong: totals={totals!r} outcomes={tally!r}")
        # also exposed identically via /api/admin/jobs and /api/admin/state (same job record)
        jobs = self.admin_jobs(lin)
        j2 = next(j for j in jobs if j.get("id") == job.get("id"))
        self.assertEqual(j2.get("counts"), counts)
        st = self.admin_state(lin)
        j3 = next((j for j in st.get("jobs", []) if j.get("id") == job.get("id")), None)
        self.assertIsNotNone(j3, "job must also be visible in /api/admin/state.jobs")
        self.assertEqual(j3.get("counts"), counts)
        # observation only: internal engine counter names currently kept inside counts (not part of outcomes)
        internal = [k for k in ("skipped_no_consent", "skipped_revoked", "skipped_friend", "settled") if k in counts]
        print(f"\n[OBS] job.counts keys={sorted(counts.keys())}; internal_status_counter_keys={internal}; "
              f"canonical_totals={'outcome_totals' if 'outcome_totals' in counts else 'top-level'}")

    def test_e_time_travel_and_fade(self):
        h = self.h
        lin = h.demo_client("lin")
        T = self.logical_date(lin)

        def snap():
            return {it["peer"]["id"]: it for it in lin.get("/api/conversations?scope=active").json()["items"]}

        s0 = snap()
        su0, zhou0, lu0 = s0["su"], s0["zhou"], s0["lu"]
        self.assertEqual(su0["dynamics"]["state"], "active")
        self.assertIs(su0["consent"]["effective"], True)

        # invalid time travel rejected, date unchanged
        for bad in ("2026-13-40", "not-a-date", ""):
            rr = lin.post("/api/admin/time-travel", json={"date": bad})
            self.assertError(rr, (400, 422), None, f"invalid time-travel date {bad!r}")
        self.assertEqual(self.logical_date(lin), T, "invalid time-travel must not change logical_date")

        # +1 day
        T1 = day_add(T, 1)
        self.time_travel(lin, T1)
        self.assertEqual(self.logical_date(lin), T1)
        self.assertEqual(lin.get("/api/me").json()["logical_date"], T1)
        self.assertEqual(self.admin_state(lin)["logical_date"], T1)
        rrec = lin.get("/api/recommendations")
        self.assertStatus(rrec, 200, "GET /api/recommendations after time travel")
        self.assertEqual(rrec.json()["date"], T1)
        job1 = self.settle(lin)  # default day = logical date
        self.assertEqual(job1["day"], T1)
        self.assert_outcomes_canonical(job1, "settle T+1")
        om1 = self.outcomes_map(job1)
        self.assertEqual(om1[lu0["conversation_id"]]["outcome"], "processed",
                         "lu is past-participating now (default-on matching); its 2 messages are in window")
        s1 = snap()
        su1, zhou1, lu1 = s1["su"], s1["zhou"], s1["lu"]
        self.assertLessEqual(su1["dynamics"]["presence"], su0["dynamics"]["presence"] + 1e-9,
                             f"su presence must not rise after +1 day: {su0['dynamics']} -> {su1['dynamics']}")
        self.assertLessEqual(su1["dynamics"]["opacity"], su0["dynamics"]["opacity"] + 1e-9)
        self.assertEqual(su1["dynamics"]["state"], "active")
        self.assertEqual(lu1["dynamics"]["state"], "active")
        self.assertEqual(su1["dynamics"]["state"] if su1["dynamics"]["presence"] > 0 else "active", "active")
        self.assertGreaterEqual(su1["dynamics"]["opacity"], 0.2, "fade floor 0.2 must hold")
        # ordering: pinned first, presence desc
        items = lin.get("/api/conversations?scope=active").json()["items"]
        self.assertTrue(items[0]["pinned"])
        pres = [it["dynamics"]["presence"] for it in items if not it["pinned"]]
        self.assertEqual(pres, sorted(pres, reverse=True), f"order after T+1: {pres}")

        # +2 days: low-activity su visibly fainter; still present (never auto-removed)
        T2 = day_add(T, 2)
        self.time_travel(lin, T2)
        job2 = self.settle(lin)
        self.assertEqual(job2["day"], T2)
        self.assert_outcomes_canonical(job2, "settle T+2")
        s2 = snap()
        su2, lu2 = s2["su"], s2["lu"]
        self.assertIn("su", s2, "su must never auto-disappear from the list")
        self.assertLess(su2["dynamics"]["presence"], su0["dynamics"]["presence"],
                        f"su presence should decay by T+2: {su0['dynamics']} -> {su1['dynamics']} -> {su2['dynamics']}")
        self.assertLess(su2["dynamics"]["opacity"], su0["dynamics"]["opacity"],
                        f"su card should be fainter by T+2: {su0['dynamics']} -> {su2['dynamics']}")
        self.assertGreaterEqual(su2["dynamics"]["opacity"], 0.2, "fade floor 0.2 must hold")
        self.assertEqual(su2["dynamics"]["state"], "active")
        self.assertEqual(lu2["dynamics"]["state"], "active")
        self.assertEqual(self.outcomes_map(job2)[lu0["conversation_id"]]["outcome"], "processed")
        print(f"\n[OBS] fade su: T={su0['dynamics']} | T+1={su1['dynamics']} | T+2={su2['dynamics']} ; "
              f"zhou T={zhou0['dynamics']}")

    def test_e_reset_restores_seed(self):
        h = self.h
        lin = h.demo_client("lin")
        T = self.logical_date(lin)
        base = {it["peer"]["id"]: it for it in lin.get("/api/conversations?scope=active").json()["items"]}
        base_su = base["su"]["dynamics"]
        # mutate state: chat, time travel, register user
        cid, _ = self.create_conv(lin, "gu")
        T2 = day_add(T, 2)
        self.time_travel(lin, T2)
        self.assertEqual(self.logical_date(lin), T2)
        email = f"qa_{uuid.uuid4().hex[:10]}@example.com"
        c = h.new_client()
        rr = c.post("/api/auth/register", json={"display_name": "QA 重置测试", "email": email, "password": "qa-secret-123"})
        self.assertStatus(rr, 201, "register before reset")
        cid_check = self.card(lin, cid)["conversation_id"]
        # reset (lin is admin)
        rr = lin.post("/api/admin/reset")
        self.assertStatus(rr, 200, "POST /api/admin/reset")
        self.assertEqual(rr.json().get("ok"), True)
        # old cookies invalidated
        self.assertError(lin.get("/api/me"), 401, "unauthenticated", "old lin cookie after reset")
        self.assertError(c.get("/api/me"), 401, "unauthenticated", "old registered cookie after reset")
        # fresh login -> seed state restored
        lin2 = h.demo_client("lin")
        me = lin2.get("/api/me").json()
        self.assertEqual(me["logical_date"], T, "reset must restore logical_date to seed day")
        recs = lin2.get("/api/recommendations").json()
        self.assertEqual({x["candidate_id"] for x in recs["items"]}, {"gu", "bai", "wen", "jiang", "chen"})
        cards = {it["peer"]["id"]: it for it in lin2.get("/api/conversations?scope=active").json()["items"]}
        self.assertEqual(set(cards.keys()), {"zhou", "su", "lu", "xu"})
        self.assertEqual(cards["su"]["dynamics"], base_su, "reset must restore seed dynamics exactly")
        self.assertEqual(cards["lu"]["dynamics"], base["lu"]["dynamics"], "reset must restore seeded lu dynamics")
        # test conversations gone; registered user gone; seed initial job only
        self.assertError(lin2.get(f"/api/conversations/{cid_check}"), 404, "conversation_not_found",
                         "test conversation must not survive reset")
        cc = h.new_client()
        rr = cc.post("/api/auth/login", json={"email": email, "password": "qa-secret-123"})
        self.assertError(rr, 401, "invalid_credentials", "registered user must be gone after reset")
        jobs = self.admin_jobs(lin2)
        self.assertEqual(len(jobs), 1, f"reset should leave exactly the seed initial settlement job (got {[(j.get('day'), j.get('id')) for j in jobs]})")
        self.assertEqual(jobs[0]["day"], T)
        self.assert_outcomes_canonical(jobs[0], "seed job after reset")
        st = self.admin_state(lin2)
        self.assertEqual(len(st["users"]), 10)
        pairs = {frozenset(cv["users"]) for cv in st["conversations"]}
        self.assertEqual(pairs, {frozenset(("lin", "zhou")), frozenset(("lin", "su")),
                                 frozenset(("lin", "lu")), frozenset(("lin", "xu"))})


if __name__ == "__main__":
    unittest.main(verbosity=2)
