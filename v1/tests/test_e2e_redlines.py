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
    def test_d_conversation_and_consent_flow(self):
        h = self.h
        lin = h.demo_client("lin")
        gu = h.demo_client("gu")
        T = self.logical_date(lin)
        cid, created = self.create_conv(lin, "gu")
        self.assertTrue(created)
        cid2, created2 = self.create_conv(lin, "gu")
        self.assertEqual((cid2, created2), (cid, False), "repeat open must return same conversation, created=false")
        self.assertError(lin.post("/api/conversations", json={"target_user_id": "lin"}),
                         422, None, "open conversation with self")
        self.assertError(lin.post("/api/conversations", json={"target_user_id": "no_such_user"}),
                         404, None, "open conversation with unknown target")

        # fresh conversation: default card
        card = self.card(lin, cid)
        self.check_card_shape(card, "new conv lin-gu")
        self.assertEqual(card["state"], "active")
        self.assertEqual(card["consent"], {"conversation_id": cid, "my_status": "none", "peer_status": "none",
                                           "effective": False, "effective_since": None, "frozen": False})
        self.assertEqual(card["dynamics"], {"presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": None})
        self.assertEqual(card["friend_state"], "none")
        self.assertFalse(card["pinned"] or card["is_friend"])
        self.assertIsNone(card["friend_request_id"])
        self.assertIsNone(card["last_message"])
        gcard = self.card(gu, cid)
        self.assertEqual(gcard["dynamics"]["state"], "default")
        self.assertEqual(gcard["consent"]["my_status"], "none")

        # messages before any consent are allowed & stored, but not eligible for settlement
        m1 = self.send(lin, cid, "同意前消息一")
        m2 = self.send(gu, cid, "同意前消息二")
        m3 = self.send(lin, cid, "  空格消息  ")
        self.assertEqual(m3["body"], "空格消息", "message body must be trimmed")
        self.assertEqual(m1["sender_id"], "lin")
        self.assertEqual(m2["sender_id"], "gu")
        for m in (m1, m2, m3):
            self.assertEqual(set(m.keys()), MESSAGE_KEYS, f"message keys: {m}")
            self.assertTrue(m["created_at"].startswith(T), f"message created_at: {m['created_at']} (logical {T})")
        # validation: blank / too long -> 4xx envelope
        self.assertError(lin.post(f"/api/conversations/{cid}/messages", json={"body": "   \n  "}),
                         (400, 422), None, "blank message")
        self.assertError(lin.post(f"/api/conversations/{cid}/messages", json={"body": "x" * 2001}),
                         (400, 422), None, "message > 2000 chars")
        msgs, last_seq = self.messages(lin, cid)
        self.assertEqual([m["id"] for m in msgs], [m1["id"], m2["id"], m3["id"]])
        self.assertEqual([m["seq"] for m in msgs], sorted(m["seq"] for m in msgs))
        self.assertEqual(last_seq, msgs[-1]["seq"])
        gmsgs, _ = self.messages(gu, cid)
        self.assertEqual([m["id"] for m in gmsgs], [m1["id"], m2["id"], m3["id"]])

        # ---- single consent: never effective, no extraction / dynamics
        lv = self.grant(lin, cid)
        self.assertEqual(set(lv.keys()), CONSENT_KEYS, f"ConsentView keys: {lv}")
        self.assertEqual(lv["conversation_id"], cid)
        self.assertEqual((lv["my_status"], lv["peer_status"]), ("granted", "none"))
        self.assertIs(lv["effective"], False)
        self.assertIsNone(lv["effective_since"])
        self.assertIs(lv["frozen"], False)
        c = self.card(lin, cid)
        self.assertEqual(c["consent"]["my_status"], "granted")
        self.assertIs(c["consent"]["effective"], False)
        cg = self.card(gu, cid)
        self.assertEqual((cg["consent"]["my_status"], cg["consent"]["peer_status"]), ("none", "granted"))
        self.assertIs(cg["consent"]["effective"], False)

        job = self.settle(lin)
        self.assertEqual(job["day"], T)
        self.assert_outcomes_canonical(job, "settle T (single consent)")
        o = self.outcomes_map(job)[cid]
        self.assertEqual(o["outcome"], "skipped_not_effective", f"single consent outcome: {o}")
        self.assertIs(o["consent_effective"], False)
        self.assertEqual(o["message_count"], 0, "pre-consent messages must not be counted")
        self.assertEqual(o["observations_written"], 0)
        self.assertIs(o["dynamics_updated"], False)
        self.assertIs(o["dynamics_frozen"], False)
        c = self.card(lin, cid)
        self.assertEqual(c["dynamics"]["state"], "default", "not effective -> no dynamics row")
        self.assertEqual(c["dynamics"]["presence"], 0.5)
        self.assertEqual(c["dynamics"]["opacity"], 1.0)

        # ---- both consent -> effective_since = max(granted_at)
        time.sleep(SLEEP)
        gv = self.grant(gu, cid)
        self.assertEqual(set(gv.keys()), CONSENT_KEYS)
        self.assertEqual((gv["my_status"], gv["peer_status"]), ("granted", "granted"))
        self.assertIs(gv["effective"], True)
        eff = gv["effective_since"]
        self.assertIsInstance(eff, str)
        self.assertTrue(eff.startswith(T), f"effective_since {eff} should be on logical date {T}")
        c = self.card(lin, cid)
        self.assertEqual(c["consent"]["effective_since"], eff)
        self.assertEqual((c["consent"]["my_status"], c["consent"]["peer_status"]), ("granted", "granted"))
        self.assertIs(c["consent"]["effective"], True)
        self.assertIs(c["consent"]["frozen"], False)
        self.assertEqual(self.card(gu, cid)["consent"]["effective_since"], eff)
        # effective_since must equal max(granted_at) across both parties (admin state exposes granted_at)
        st = self.admin_state(lin)
        cv = next(x for x in st["conversations"] if x["id"] == cid)
        g_at = [cv["consent"]["statuses"][u]["granted_at"] for u in ("lin", "gu")]
        self.assertTrue(all(g_at), f"granted_at missing in admin state: {cv['consent']['statuses']}")
        self.assertEqual(eff, max(g_at), "effective_since must be max(granted_at)")
        for m in (m1, m2, m3):
            self.assertLess(m["created_at"], eff, f"pre-consent message must predate effective_since: {m['created_at']} vs {eff}")

        time.sleep(SLEEP)
        post = self.send(lin, cid, "同意后消息")
        self.assertGreaterEqual(post["created_at"], eff)

        # same-day settlement: window T-7..T-1 has no message -> skipped_no_messages (today's message not in window)
        job2 = self.settle(lin)
        self.assertEqual(job2["day"], T)
        self.assert_outcomes_canonical(job2, "settle T (both consent, today msg)")
        o2 = self.outcomes_map(job2)[cid]
        self.assertEqual(o2["outcome"], "skipped_no_messages",
                         f"today's message must not enter today's settlement window: {o2}")
        self.assertIs(o2["consent_effective"], True)
        self.assertEqual(o2["message_count"], 0)
        self.assertIs(o2["dynamics_frozen"], False)

        # next day settlement: only the post-consent message is counted (pre-consent ones excluded)
        T1 = day_add(T, 1)
        self.time_travel(lin, T1)
        job3 = self.settle(lin)
        self.assertEqual(job3["day"], T1)
        self.assert_outcomes_canonical(job3, "settle T+1")
        o3 = self.outcomes_map(job3)[cid]
        self.assertEqual(o3["outcome"], "processed", f"post-consent message should process: {o3}")
        self.assertIs(o3["consent_effective"], True)
        self.assertEqual(o3["message_count"], 1,
                         f"only messages created_at >= effective_since may be counted: {o3}")
        self.assertIs(o3["dynamics_updated"], True)
        self.assertIs(o3["dynamics_frozen"], False)
        c = self.card(lin, cid)
        self.assertEqual(c["dynamics"]["state"], "active", "settled, unfrozen, non-friend -> active")
        self.assertIs(c["consent"]["frozen"], False)
        self.assertRegex(c["dynamics"]["computed_for_date"] or "", r"^\d{4}-\d{2}-\d{2}$")
        self.assertGreater(c["dynamics"]["presence"], 0.0)
        self.assertLessEqual(c["dynamics"]["opacity"], 1.0)
        self.assertGreaterEqual(c["dynamics"]["opacity"], 0.2)
        msgs2, _ = self.messages(lin, cid)
        self.assertEqual([m["id"] for m in msgs2], [m1["id"], m2["id"], m3["id"], post["id"]],
                         "all messages (incl. pre-consent) must be preserved")
        print(f"\n[OBS] lin-gu after processed: dynamics={c['dynamics']}")

    def test_d_revocation_freeze_and_reconsent_only_new(self):
        h = self.h
        lin = h.demo_client("lin")
        gu = h.demo_client("gu")
        T = self.logical_date(lin)
        cid, _ = self.create_conv(lin, "gu")
        self.grant(lin, cid)
        self.grant(gu, cid)
        eff0 = self.card(lin, cid)["consent"]["effective_since"]
        time.sleep(SLEEP)
        base_msg = self.send(lin, cid, "基线消息")
        T1 = day_add(T, 1)
        self.time_travel(lin, T1)
        job0 = self.settle(lin)
        self.assertEqual(job0["day"], T1)
        self.assert_outcomes_canonical(job0, "settle T+1 baseline")
        o0 = self.outcomes_map(job0)[cid]
        self.assertEqual(o0["outcome"], "processed", f"baseline should process: {o0}")
        self.assertEqual(o0["message_count"], 1)
        c0 = self.card(lin, cid)
        self.assertEqual(c0["dynamics"]["state"], "active")
        dyn0 = c0["dynamics"]
        p0, op0 = dyn0["presence"], dyn0["opacity"]
        self.assertIs(c0["consent"]["frozen"], False)
        self.assertEqual(len(self.messages(lin, cid)[0]), 1)

        exp_before = None
        rr = lin.get("/api/admin/export")
        if rr.status_code == 200:
            exp_before = rr.json()
            feats_before = _row_signature(_rows_matching(exp_before, "feature"))
            obs_before = _row_signature(_rows_matching(exp_before, "observation"))
        else:
            self.assertEqual(rr.status_code, 404, f"/api/admin/export unexpected status {rr.status_code}")

        # ---- revoke: freeze dynamics, keep values, keep messages, chat continues
        rv = self.revoke(lin, cid)
        self.assertEqual(set(rv.keys()), CONSENT_KEYS)
        self.assertEqual((rv["my_status"], rv["peer_status"]), ("revoked", "granted"))
        self.assertIs(rv["effective"], False)
        self.assertIsNone(rv["effective_since"])
        self.assertIs(rv["frozen"], True, "revoking a conversation with dynamics must freeze")
        c = self.card(lin, cid)
        self.assertEqual(c["consent"]["my_status"], "revoked")
        self.assertIs(c["consent"]["frozen"], True)
        self.assertEqual(c["dynamics"]["state"], "frozen")
        self.assertEqual(c["dynamics"]["presence"], p0, "frozen dynamics must retain presence")
        self.assertEqual(c["dynamics"]["opacity"], op0, "frozen dynamics must retain opacity")
        cg = self.card(gu, cid)
        self.assertEqual((cg["consent"]["my_status"], cg["consent"]["peer_status"]), ("granted", "revoked"))
        self.assertIs(cg["consent"]["effective"], False)
        self.assertIs(cg["consent"]["frozen"], True)
        self.assertEqual(cg["dynamics"]["state"], "frozen")
        self.assertEqual(cg["dynamics"]["presence"], p0)
        msgs, _ = self.messages(lin, cid)
        self.assertEqual([m["id"] for m in msgs], [base_msg["id"]], "revocation must not delete messages")
        self.assertEqual(self.messages(gu, cid)[0][0]["body"], "基线消息")

        # chat continues during revocation; these messages must never be counted after re-consent
        m2 = self.send(lin, cid, "撤回期间消息一")
        m3 = self.send(gu, cid, "撤回期间消息二")
        self.assertEqual(m2["sender_id"], "lin")
        self.assertEqual(m3["sender_id"], "gu")
        # both sides can still read each other's messages
        self.assertEqual([m["id"] for m in self.messages(gu, cid)[0]], [base_msg["id"], m2["id"], m3["id"]])

        # ---- next day settlement while revoked: outcome frozen, no updates
        T2 = day_add(T, 2)
        self.time_travel(lin, T2)
        job1 = self.settle(lin)
        self.assertEqual(job1["day"], T2)
        self.assert_outcomes_canonical(job1, "settle T+2 revoked")
        o1 = self.outcomes_map(job1)[cid]
        self.assertEqual(o1["outcome"], "frozen", f"revoked conversation with dynamics -> frozen: {o1}")
        self.assertIs(o1["consent_effective"], False)
        self.assertIs(o1["dynamics_updated"], False)
        self.assertIs(o1["dynamics_frozen"], True)
        c = self.card(lin, cid)
        self.assertEqual(c["dynamics"]["state"], "frozen")
        self.assertEqual(c["dynamics"]["presence"], p0, "frozen settle must not change presence")
        self.assertEqual(c["dynamics"]["opacity"], op0, "frozen settle must not change opacity")
        self.assertIs(c["consent"]["effective"], False)
        self.assertIs(c["consent"]["frozen"], True)
        # previous processed job & derived evidence still exist
        jobs = self.admin_jobs(lin)
        found_prev = [j for j in jobs if j.get("day") == T1 and self.outcomes_map(j).get(cid, {}).get("outcome") == "processed"]
        self.assertTrue(found_prev, "previous processed settlement history must be kept after revocation")
        if exp_before is not None:
            exp_now = lin.get("/api/admin/export")
            self.assertStatus(exp_now, 200, "GET /api/admin/export after revoke")
            feats_now = _row_signature(_rows_matching(exp_now.json(), "feature"))
            obs_now = _row_signature(_rows_matching(exp_now.json(), "observation"))
            self.assertEqual(feats_now, feats_before, "existing daily features must not be deleted/changed by revocation")
            self.assertEqual(obs_now, obs_before, "existing observations must not be deleted/changed by revocation")
        # messages count now 3
        self.assertEqual(len(self.messages(lin, cid)[0]), 3)

        # ---- re-consent: effective again, frozen is sticky until next successful settlement
        re = self.grant(lin, cid)
        self.assertEqual((re["my_status"], re["peer_status"]), ("granted", "granted"))
        self.assertIs(re["effective"], True)
        new_eff = re["effective_since"]
        self.assertIsInstance(new_eff, str)
        self.assertTrue(new_eff.startswith(T2), f"new effective_since {new_eff} should be on logical date {T2}")
        self.assertGreater(new_eff, eff0 or "", "new effective_since must be later than the first consent epoch")
        self.assertIs(re["frozen"], True, "dynamics stay frozen until the next successful settlement")
        c = self.card(lin, cid)
        self.assertIs(c["consent"]["effective"], True)
        self.assertIs(c["consent"]["frozen"], True)
        self.assertEqual(c["dynamics"]["state"], "frozen")

        new_msg = self.send(lin, cid, "新epoch消息")
        self.assertGreaterEqual(new_msg["created_at"], new_eff)

        # ---- T+3 settlement: only the new-epoch message counts; frozen clears; state active
        T3 = day_add(T, 3)
        self.time_travel(lin, T3)
        job2 = self.settle(lin)
        self.assertEqual(job2["day"], T3)
        self.assert_outcomes_canonical(job2, "settle T+3 re-consented")
        o2 = self.outcomes_map(job2)[cid]
        self.assertEqual(o2["outcome"], "processed", f"re-consented conversation should process new message: {o2}")
        self.assertIs(o2["consent_effective"], True)
        self.assertEqual(o2["message_count"], 1,
                         f"only messages after the new effective_since may count (old+revoked excluded): {o2}")
        self.assertIs(o2["dynamics_updated"], True)
        self.assertIs(o2["dynamics_frozen"], False)
        c = self.card(lin, cid)
        self.assertIs(c["consent"]["effective"], True)
        self.assertIs(c["consent"]["frozen"], False, "frozen must clear after a successful settlement")
        self.assertEqual(c["dynamics"]["state"], "active")
        self.assertEqual(c["consent"]["effective_since"], new_eff)
        msgs, _ = self.messages(lin, cid)
        self.assertEqual([m["id"] for m in msgs], [base_msg["id"], m2["id"], m3["id"], new_msg["id"]],
                         "no message may be deleted during revoke/re-consent")
        print(f"\n[OBS] lin-gu re-consent: old_eff={self.card(lin, cid)['consent']['effective_since']}, "
              f"dynamics after re-consent={c['dynamics']}")

    def test_d_never_effective_revoke_no_freeze(self):
        h = self.h
        lin = h.demo_client("lin")
        bai = h.demo_client("bai")
        T = self.logical_date(lin)
        cid, _ = self.create_conv(lin, "bai")
        self.grant(lin, cid)  # bai never grants -> never effective
        rv = self.revoke(lin, cid)
        self.assertEqual((rv["my_status"], rv["peer_status"]), ("revoked", "none"))
        self.assertIs(rv["effective"], False)
        self.assertIsNone(rv["effective_since"])
        self.assertIs(rv["frozen"], False, "never-effective revocation has no dynamics to freeze")
        c = self.card(lin, cid)
        self.assertIs(c["consent"]["frozen"], False)
        self.assertEqual(c["dynamics"], {"presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": None})
        T1 = day_add(T, 1)
        self.time_travel(lin, T1)
        job = self.settle(lin)
        self.assert_outcomes_canonical(job, "settle T+1 (never effective revoke)")
        o = self.outcomes_map(job)[cid]
        self.assertEqual(o["outcome"], "skipped_not_effective", f"never-effective revoke outcome: {o}")
        self.assertIs(o["consent_effective"], False)
        self.assertEqual(o["message_count"], 0)
        self.assertIs(o["dynamics_updated"], False)
        self.assertIs(o["dynamics_frozen"], False)
        c = self.card(lin, cid)
        self.assertEqual(c["dynamics"]["state"], "default")
        self.assertEqual(c["dynamics"]["presence"], 0.5)
        self.assertEqual(c["dynamics"]["opacity"], 1.0)
        st = self.admin_state(lin)
        cv = next(x for x in st["conversations"] if x["id"] == cid)
        self.assert_no_row_dynamics(cv.get("dynamics"), "admin state never-effective conv")
        self.assertIs(cv["consent"]["frozen"], False)
        dyn_ids = self.dynamics_row_ids(lin)
        if dyn_ids is not None:
            self.assertNotIn(cid, dyn_ids, "never-effective revoked conv must not have a dynamics row")
            self.assertNotIn(cid, self.feature_row_ids(lin) or set())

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

    def test_d_friend_never_effective_cancel_decline_autoaccept(self):
        h = self.h
        # --- friend + never effective: friend status does not imply consent/settlement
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
        job = self.settle(su)  # same-day settle: no consent -> skipped_not_effective
        self.assert_outcomes_canonical(job, "friend never effective settle")
        o = self.outcomes_map(job)[cid]
        self.assertEqual(o["outcome"], "skipped_not_effective", f"friend without consent: {o}")
        self.assertIs(o["consent_effective"], False)
        self.assertEqual(o["message_count"], 0)
        sc = self.card(su, cid)
        self.assertIs(sc["consent"]["effective"], False)
        self.assertEqual(sc["dynamics"]["state"], "friend", "friend card shows friend override regardless")
        self.assertEqual(sc["dynamics"]["presence"], 1.0)
        self.assertEqual(sc["dynamics"]["opacity"], 1.0)
        st = self.admin_state(su)
        cv = next(x for x in st["conversations"] if x["id"] == cid)
        self.assertEqual(cv["friend_state"], "friends")
        self.assertIs(cv["consent"]["effective"], False)
        # friend + no consent: card/admin state show the friend override; DB-level export must show no row
        dyn_cv = cv.get("dynamics")
        self.assertIsNotNone(dyn_cv, "admin state should expose the friend-card dynamics view")
        self.assertEqual(dyn_cv.get("state"), "friend", f"friend conv dynamics view: {dyn_cv!r}")
        self.assertEqual(dyn_cv.get("presence"), 1.0)
        self.assertEqual(dyn_cv.get("opacity"), 1.0)
        dyn_ids = self.dynamics_row_ids(su)
        if dyn_ids is not None:
            self.assertNotIn(cid, dyn_ids, "friend + no consent must not create a conversation_dynamics row")
            self.assertNotIn(cid, self.feature_row_ids(su) or set(),
                             "friend + no consent must not create daily feature rows")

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
        self.assertEqual(self.card(lin, cid_b)["consent"]["effective"], False)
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
        # seeded expectations (no revocation in seed): zhou/su/xu processed, lu skipped_not_effective
        for peer in ("zhou", "su", "xu"):
            self.assertEqual(om1[cards_before[peer]["conversation_id"]]["outcome"], "processed", f"{peer} run1")
        self.assertEqual(om1[cards_before["lu"]["conversation_id"]]["outcome"], "skipped_not_effective", "lu run1")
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
        self.assertEqual(cards1["lu"]["dynamics"], {"presence": 0.5, "opacity": 1.0, "state": "default",
                                                    "computed_for_date": None})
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
        self.assertEqual(om1[lu0["conversation_id"]]["outcome"], "skipped_not_effective",
                         "single-consent lu must stay skipped_not_effective after time travel")
        s1 = snap()
        su1, zhou1, lu1 = s1["su"], s1["zhou"], s1["lu"]
        self.assertLessEqual(su1["dynamics"]["presence"], su0["dynamics"]["presence"] + 1e-9,
                             f"su presence must not rise after +1 day: {su0['dynamics']} -> {su1['dynamics']}")
        self.assertLessEqual(su1["dynamics"]["opacity"], su0["dynamics"]["opacity"] + 1e-9)
        self.assertEqual(su1["dynamics"]["state"], "active")
        self.assertEqual(lu1["dynamics"], lu0["dynamics"], "lu defaults must be unchanged by settlement")
        self.assertEqual(lu1["dynamics"]["state"], "default")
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
        self.assertEqual(lu2["dynamics"], lu0["dynamics"], "lu defaults unchanged after T+2")
        self.assertEqual(self.outcomes_map(job2)[lu0["conversation_id"]]["outcome"], "skipped_not_effective")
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
        self.assertEqual(cards["lu"]["dynamics"], {"presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": None})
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
