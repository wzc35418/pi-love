"""Unittest suite for the v1 algorithm bridge (v1/engine).

Covers: profile build/round-trip/public summary, question seed, recommendation
gate/ranking/reason labels, local + optional LLM extraction, settlement
(consent/revocation/re-consent/idempotency/canonical outcomes), card_dynamics,
topics, and JSON serialization round-trips.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

# Allow running from any cwd (e.g. ``python v1/engine/tests/test_engine.py`` or
# ``python -m unittest discover -s v1/engine/tests -t v1/engine``).
_TEST_ROOT = Path(__file__).resolve().parents[3]
for _path in (str(_TEST_ROOT), str(_TEST_ROOT / "prototype" / "algo_ref")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import v1.engine.extraction as extraction_mod
from v1.engine import (
    build_and_serialize_profile,
    card_dynamics,
    deserialize_profile,
    extract_for_day,
    profile_public_summary,
    question_seed,
    rank_candidates,
    recommend_detail,
    run_day,
    serialize_profile,
    suggest_topics,
)
from v1.engine._bootstrap import REPO_ROOT

FIXTURES = REPO_ROOT / "prototype" / "algo_ref" / "fixtures"
TODAY = date(2026, 1, 10)
SINCE = "2026-01-02T12:00:00"
DAY = date(2026, 1, 9)

CANONICAL_OUTCOMES = {
    "processed",
    "skipped_no_messages",
    "skipped_not_effective",
    "frozen",
    "failed",
}


def load_answers(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))["answers"]


def make_profiles() -> dict:
    return {
        "lin": build_and_serialize_profile("lin", load_answers("answers_lin.json"), day=date(2026, 1, 1)),
        "zhou": build_and_serialize_profile("zhou", load_answers("answers_zhou.json"), day=date(2026, 1, 1)),
    }


def third_answers() -> dict:
    # A third completed profile for limit/ordering tests (valid answers Q01–Q10).
    return {
        "Q01": 5,
        "Q02": 4,
        "Q03": 0.3,
        "Q04": 0.6,
        "Q05": 0.4,
        "Q06": ["interests.music", "interests.coding", "interests.film"],
        "Q07": ["interests.coding"],
        "Q08": 5,
        "Q09": 0.4,
        "Q10": 0.6,
    }


def g(at: str) -> dict:
    return {"status": "granted", "granted_at": at, "revoked_at": None}


def r(granted: str, revoked: str) -> dict:
    return {"status": "revoked", "granted_at": granted, "revoked_at": revoked}


def base_messages(day: str = "2026-01-09", prefix: str = "m") -> list:
    return [
        {"id": prefix + "1", "sender_id": "lin", "created_at": day + "T10:00:00",
         "body": "最近很喜欢听音乐，也在看书，周末想去爬山"},
        {"id": prefix + "2", "sender_id": "zhou", "created_at": day + "T10:05:00",
         "body": "我也是，最近在学做饭，哈哈，你喜欢什么歌？", "is_question": True},
        {"id": prefix + "3", "sender_id": "lin", "created_at": day + "T10:06:00",
         "body": "喜欢轻音乐，旅行的时候听"},
        {"id": prefix + "4", "sender_id": "zhou", "created_at": day + "T10:08:00",
         "body": "旅行真好，我也想去自驾"},
    ]


def make_conv(consents=None, messages=None, *, cid="c1", conv_day=SINCE, extractions=None, is_friend=False):
    if consents is None:
        consents = {"lin": g(SINCE), "zhou": g(SINCE)}
    conv = {
        "id": cid,
        "user_ids": ["lin", "zhou"],
        "created_at": conv_day,
        "is_friend": is_friend,
        "consents": consents,
        "messages": list(messages if messages is not None else base_messages()),
    }
    if extractions is not None:
        conv["extractions"] = extractions
    return conv


def roundtrip(obj):
    return json.loads(json.dumps(obj, ensure_ascii=False))


class EngineTestBase(unittest.TestCase):
    """Keep optional LLM disabled unless a test explicitly patches it."""

    def setUp(self) -> None:
        patcher = mock.patch.dict(
            os.environ,
            {
                "PI_LOVE_LLM_BASE_URL": "",
                "PI_LOVE_LLM_API_KEY": "",
                "PI_LOVE_LLM_MODEL": "",
            },
            clear=False,
        )
        patcher.start()
        self.addCleanup(patcher.stop)


# ---------------------------------------------------------------------------
# Profiles & questions
# ---------------------------------------------------------------------------
class TestProfiles(EngineTestBase):
    def test_build_serialize_roundtrip(self):
        data = build_and_serialize_profile(
            "lin", load_answers("answers_lin.json"), day=date(2026, 1, 1)
        )
        self.assertEqual(data["user_id"], "lin")
        self.assertEqual(data["settled_days"], [])
        self.assertEqual(len(data["entries"]), 24)
        family = data["entries"]["values.family"]
        self.assertAlmostEqual(family["value"], 1.0)
        self.assertAlmostEqual(family["confidence"], 0.60)
        self.assertEqual(family["days"], ["2026-01-01"])
        self.assertEqual(family["updated_day"], "2026-01-01")
        self.assertIsNone(family["half_life_days"])

        as_json = roundtrip(data)
        profile = deserialize_profile("lin", as_json)
        self.assertEqual(profile.user_id, "lin")
        self.assertEqual(len(profile.entries), 24)
        self.assertEqual(profile.entries["values.family"].days, {date(2026, 1, 1)})
        self.assertEqual(profile.entries["values.family"].updated_day, date(2026, 1, 1))
        self.assertEqual(serialize_profile(profile), as_json)

    def test_state_half_life_roundtrip(self):
        legacy = {
            "user_id": "u",
            "entries": {
                "state.energy": {
                    "value": 0.55, "confidence": 0.66, "n_obs": 2,
                    "days": ["2026-01-01"], "updated_day": "2026-01-01",
                    "half_life_days": 3.0,
                }
            },
            "settled_days": ["2026-01-02"],
        }
        profile = deserialize_profile("u", roundtrip(legacy))
        entry = profile.entries["state.energy"]
        self.assertEqual(entry.half_life_days, 3.0)
        data = serialize_profile(profile)
        self.assertEqual(data["settled_days"], ["2026-01-02"])
        self.assertEqual(data["entries"]["state.energy"]["half_life_days"], 3.0)

    def test_legacy_storage_shape_and_empty_profile(self):
        data = build_and_serialize_profile("zhou", load_answers("answers_zhou.json"), day=date(2026, 1, 1))
        profile = deserialize_profile("zhou", data)
        storage = profile.to_storage()
        restored = deserialize_profile("zhou", storage)
        self.assertAlmostEqual(restored.entries["values.family"].value, profile.entries["values.family"].value, places=5)
        self.assertEqual(len(restored.entries), 24)

        empty = deserialize_profile("new", {"entries": {}, "settled_days": []})
        self.assertEqual(empty.entries, {})

    def test_public_summary_only_exposes_safe_tags(self):
        profiles = make_profiles()
        summary = profile_public_summary(profiles["lin"])
        self.assertEqual(set(summary), {"public_tags", "public_line"})
        self.assertGreaterEqual(len(summary["public_tags"]), 3)
        self.assertLessEqual(len(summary["public_tags"]), 5)
        self.assertIn("音乐", summary["public_tags"])
        self.assertFalse(any(ch.isdigit() for ch in summary["public_line"]))
        text = json.dumps(summary, ensure_ascii=False)
        for forbidden in ("values.", "interests.", "style.", "confidence", "score"):
            self.assertNotIn(forbidden, text)
        self.assertEqual(profile_public_summary(None), {"public_tags": [], "public_line": ""})
        self.assertEqual(
            profile_public_summary({"user_id": "x", "entries": {}, "settled_days": []}),
            {"public_tags": [], "public_line": ""},
        )
        self.assertEqual(profile_public_summary("not-a-profile"), {"public_tags": [], "public_line": ""})

    def test_invalid_answers_raise_value_error(self):
        with self.assertRaises(ValueError):
            build_and_serialize_profile("u", {"Q01": 7, "Q99": 1}, day=date(2026, 1, 1))
        with self.assertRaises(ValueError):
            build_and_serialize_profile("u", {"Q01": 99}, day=date(2026, 1, 1))
        with self.assertRaises(ValueError):
            build_and_serialize_profile("u", {"Q06": ["interests.not_a_dim"]}, day=date(2026, 1, 1))


class TestQuestionSeed(EngineTestBase):
    def test_eleven_questions_and_fields(self):
        rows = question_seed()
        self.assertEqual(len(rows), 11)
        self.assertEqual([row["id"] for row in rows], ["Q%02d" % i for i in range(1, 12)])
        expected_keys = {
            "id", "kind", "prompt", "helper", "low_label", "high_label",
            "options", "min_select", "max_select", "scorable",
        }
        for row in rows:
            self.assertEqual(set(row.keys()), expected_keys)
            self.assertTrue(row["prompt"])
            self.assertTrue(row["helper"])
        by_id = {row["id"]: row for row in rows}
        self.assertEqual(by_id["Q01"]["kind"], "likert")
        self.assertEqual(by_id["Q03"]["kind"], "slider")
        self.assertEqual(by_id["Q06"]["kind"], "multi_select")
        self.assertEqual(len(by_id["Q06"]["options"]), 14)
        self.assertEqual(by_id["Q06"]["min_select"], 1)
        self.assertEqual(by_id["Q06"]["max_select"], 6)
        self.assertIsNone(by_id["Q06"]["low_label"])
        self.assertEqual(len(by_id["Q07"]["options"]), 8)
        self.assertEqual(by_id["Q07"]["max_select"], 3)
        self.assertFalse(by_id["Q11"]["scorable"])
        self.assertEqual(by_id["Q11"]["kind"], "open_text")
        self.assertIsNone(by_id["Q01"]["min_select"])


# ---------------------------------------------------------------------------
# Recommendations
# ---------------------------------------------------------------------------
class TestRecommend(EngineTestBase):
    def test_rank_candidates_reasons_are_classification_labels(self):
        profiles = make_profiles()
        result = rank_candidates(
            "lin", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
        )
        self.assertEqual(set(result), {"ranked", "excluded"})
        self.assertEqual([item["candidate_id"] for item in result["ranked"]], ["zhou"])
        first = result["ranked"][0]
        self.assertEqual(set(first), {"candidate_id", "reasons"})
        self.assertTrue(1 <= len(first["reasons"]) <= 3)
        labels = []
        for reason in first["reasons"]:
            self.assertEqual(set(reason), {"type", "label", "text"})
            expected = "可能的共同点" if reason["type"] == "common" else "可能的互补点"
            self.assertEqual(reason["label"], expected)
            labels.append(reason["label"])
            self.assertFalse(any(ch.isdigit() for ch in reason["text"]))
        self.assertIn("可能的共同点", labels)
        self.assertIn("音乐", first["reasons"][0]["text"])
        self.assertNotIn("音乐", first["reasons"][0]["label"])
        self.assertEqual(result["excluded"], [])

        text = json.dumps(result, ensure_ascii=False).lower()
        for forbidden in ("score", "confidence", "order_key", "a7", "l7", "rank_key", "compatibility"):
            self.assertNotIn(forbidden, text)
        for forbidden_answer in ("Q01", "values.family", "interests.music"):
            self.assertNotIn(forbidden_answer.lower(), text)

    def test_rank_candidates_limit_and_excluded_partition(self):
        profiles = make_profiles()
        profiles["mei"] = build_and_serialize_profile("mei", third_answers(), day=date(2026, 1, 1))
        full = rank_candidates(
            "lin", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
        )
        self.assertGreaterEqual(len(full["ranked"]), 2)
        self.assertEqual(full["excluded"], [])
        limited = rank_candidates(
            "lin", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY, limit=1
        )
        self.assertEqual(len(limited["ranked"]), 1)
        ranked_ids = {item["candidate_id"] for item in limited["ranked"]}
        excluded_ids = {item["candidate_id"] for item in limited["excluded"]}
        self.assertEqual(ranked_ids | excluded_ids, {"zhou", "mei"})
        self.assertEqual(ranked_ids & excluded_ids, set())
        self.assertEqual(limited["excluded"][0]["reasons"], ["limit"])

    def test_gate_exclusions_and_directed_hidden(self):
        profiles = make_profiles()
        cases = [
            ({"blocks": [["zhou", "lin"]]}, "blocked"),
            ({"reports": [["lin", "zhou"]]}, "reported"),
            ({"friends": [["lin", "zhou"]]}, "friend_exit_pool"),
            ({"existing_chats": [["lin", "zhou"]]}, "existing_chat"),
            ({"hidden": [["lin", "zhou"]]}, "hidden_or_ended"),
            ({"expectations": {"lin": "friend_only", "zhou": "romance_only"}}, "expectation_conflict"),
        ]
        for gate, expected in cases:
            with self.subTest(gate=gate):
                result = rank_candidates(
                    "lin", profiles=profiles, gate=gate, stated_similarity=0.5, today=TODAY
                )
                self.assertEqual(result["ranked"], [])
                by_id = {item["candidate_id"]: item for item in result["excluded"]}
                self.assertIn(expected, by_id["zhou"]["reasons"])
                self.assertNotIn(":", by_id["zhou"]["reasons"][0])

        # hidden is directed: zhou hidden lin does not remove zhou for lin
        result = rank_candidates(
            "lin", profiles=profiles, gate={"hidden": [["zhou", "lin"]]},
            stated_similarity=0.5, today=TODAY,
        )
        self.assertEqual([i["candidate_id"] for i in result["ranked"]], ["zhou"])

    def test_invalid_or_empty_profiles_are_excluded_not_raised(self):
        profiles = make_profiles()
        profiles["bad"] = "not-a-profile"
        profiles["empty"] = {"user_id": "empty", "entries": {}, "settled_days": []}
        result = rank_candidates(
            "lin", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
        )
        self.assertEqual([i["candidate_id"] for i in result["ranked"]], ["zhou"])
        excluded = {i["candidate_id"]: i["reasons"] for i in result["excluded"]}
        self.assertEqual(excluded["bad"], ["invalid_profile"])
        self.assertEqual(excluded["empty"], ["no_profile"])

        # viewer without a usable profile -> empty ranked, no exception
        none = rank_candidates(
            "ghost", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
        )
        self.assertEqual(none["ranked"], [])

    def test_stated_similarity_bounds_do_not_break(self):
        profiles = make_profiles()
        for sim in (0.0, 0.5, 1.0, -1, 2, "bad", float("nan")):
            with self.subTest(sim=sim):
                result = rank_candidates(
                    "lin", profiles=profiles, gate={}, stated_similarity=sim, today=TODAY
                )
                self.assertEqual([i["candidate_id"] for i in result["ranked"]], ["zhou"])

    def test_recommend_detail(self):
        profiles = make_profiles()
        detail = recommend_detail(
            "lin", "zhou", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
        )
        self.assertEqual(set(detail), {"candidate_id", "profile_summary", "reasons"})
        self.assertEqual(detail["candidate_id"], "zhou")
        self.assertEqual(set(detail["profile_summary"]), {"public_tags", "public_line"})
        self.assertTrue(1 <= len(detail["reasons"]) <= 3)
        for reason in detail["reasons"]:
            self.assertEqual(set(reason), {"type", "label", "text"})
            self.assertEqual(
                reason["label"],
                "可能的共同点" if reason["type"] == "common" else "可能的互补点",
            )
        text = json.dumps(detail, ensure_ascii=False).lower()
        for forbidden in ("score", "confidence", "dimension_key", "dimension_label", "q01"):
            self.assertNotIn(forbidden, text)

        self.assertIsNone(recommend_detail(
            "lin", "zhou", profiles=profiles, gate={"blocks": [["lin", "zhou"]]},
            stated_similarity=0.5, today=TODAY,
        ))
        self.assertIsNone(recommend_detail(
            "lin", "zhou", profiles=profiles, gate={"friends": [["lin", "zhou"]]},
            stated_similarity=0.5, today=TODAY,
        ))
        self.assertIsNone(recommend_detail(
            "lin", "nobody", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
        ))
        self.assertIsNone(recommend_detail(
            "lin", "lin", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
        ))
        self.assertIsNone(recommend_detail(
            "ghost", "zhou", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
        ))


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------
class TestExtraction(EngineTestBase):
    def test_local_extraction_is_valid_deterministic_and_safe(self):
        messages = base_messages()
        raw = extract_for_day("c1", DAY, messages, ["lin", "zhou"])
        self.assertEqual(raw["schema_version"], "extraction.v1")
        self.assertEqual(
            set(raw), {"schema_version", "observations", "conversation_state", "topics"}
        )
        self.assertNotIn("input_message_ids", raw)
        self.assertNotIn("body", json.dumps(raw, ensure_ascii=False))
        self.assertEqual(raw, extract_for_day("c1", DAY, messages, ["lin", "zhou"]))

        ids = {m["id"] for m in messages}
        self.assertGreater(len(raw["observations"]), 0)
        from pi_love_algo.dimensions import REGISTRY
        from pi_love_algo.extraction import validate_extraction

        for obs in raw["observations"]:
            self.assertIn(obs["subject_user_id"], {"lin", "zhou"})
            self.assertIn(obs["dimension_key"], REGISTRY)
            self.assertEqual(REGISTRY[obs["dimension_key"]].family in ("interests", "style", "state"), True)
            self.assertTrue(set(obs["evidence_message_ids"]) <= ids)
            self.assertTrue(obs["evidence_message_ids"])
            self.assertGreaterEqual(obs["confidence"], 0.0)
            self.assertLessEqual(obs["confidence"], 1.0)
        cs = raw["conversation_state"]
        self.assertTrue(0.0 <= cs["engagement"] <= 1.0)
        self.assertTrue(-1.0 <= cs["emotional_tone"] <= 1.0)
        self.assertTrue(0.0 <= cs["conflict_risk"] <= 1.0)
        self.assertTrue(set(cs["evidence_message_ids"]) <= ids)

        outcome = validate_extraction(
            raw, participants=["lin", "zhou"], input_message_ids=ids
        )
        self.assertTrue(outcome.ok, outcome.errors)
        self.assertEqual(outcome.result.conversation_state.engagement, cs["engagement"])

    def test_local_extraction_empty_messages_is_valid(self):
        raw = extract_for_day("c1", DAY, [], ["lin", "zhou"])
        self.assertEqual(raw["observations"], [])
        self.assertEqual(raw["conversation_state"]["engagement"], 0.0)
        from pi_love_algo.extraction import validate_extraction

        outcome = validate_extraction(raw, participants=["lin", "zhou"], input_message_ids=[])
        self.assertTrue(outcome.ok, outcome.errors)

    def test_local_extraction_ignores_other_days_and_sensitive_keywords(self):
        messages = base_messages() + [
            {"id": "old", "sender_id": "lin", "created_at": "2026-01-08T10:00:00",
             "body": "昨天聊到宗教和政治，还说了收入"},
        ]
        raw = extract_for_day("c1", DAY, messages, ["lin", "zhou"])
        all_evidence = {e for obs in raw["observations"] for e in obs["evidence_message_ids"]}
        all_evidence |= set(raw["conversation_state"]["evidence_message_ids"])
        self.assertNotIn("old", all_evidence)
        text = json.dumps(raw["observations"], ensure_ascii=False)
        for forbidden_dim in ("values.", "traits.", "religion", "health"):
            self.assertNotIn(forbidden_dim, text)
        # raw never contains the chat text
        self.assertNotIn("宗教", json.dumps(raw, ensure_ascii=False))

    def test_optional_llm_success_filters_unsafe_families(self):
        messages = base_messages()
        llm_raw = {
            "schema_version": "extraction.v1",
            "observations": [
                {"subject_user_id": "lin", "dimension_key": "state.engagement", "value": 0.77,
                 "confidence": 0.9, "evidence_message_ids": ["m1"], "kind": "state_signal"},
                {"subject_user_id": "lin", "dimension_key": "values.family", "value": 0.95,
                 "confidence": 0.95, "evidence_message_ids": ["m1"], "kind": "stated_value"},
            ],
            "conversation_state": {
                "engagement": 0.8, "emotional_tone": 0.2, "conflict_risk": 0.05,
                "evidence_message_ids": ["m1"],
            },
            "topics": ["最近在读什么书？", "我的政治立场 123"],
        }

        def fake_llm(**kwargs):
            return llm_raw

        with mock.patch.object(extraction_mod, "_llm_configured", return_value=True), \
                mock.patch.object(extraction_mod, "_llm_extract_raw", side_effect=fake_llm):
            raw = extract_for_day("c1", DAY, messages, ["lin", "zhou"])
        self.assertEqual(raw["observations"][0]["dimension_key"], "state.engagement")
        self.assertEqual(raw["observations"][0]["value"], 0.77)
        self.assertEqual([o["dimension_key"] for o in raw["observations"]], ["state.engagement"])
        self.assertEqual(raw["conversation_state"]["engagement"], 0.8)
        self.assertEqual(raw["topics"], ["最近在读什么书？"])
        from pi_love_algo.extraction import validate_extraction

        self.assertTrue(validate_extraction(
            raw, participants=["lin", "zhou"], input_message_ids={m["id"] for m in messages}
        ).ok)

    def test_optional_llm_failure_falls_back_to_local(self):
        messages = base_messages()
        local = extract_for_day("c1", DAY, messages, ["lin", "zhou"])

        with mock.patch.object(extraction_mod, "_llm_configured", return_value=True), \
                mock.patch.object(extraction_mod, "_llm_extract_raw", side_effect=RuntimeError("down")):
            raw = extract_for_day("c1", DAY, messages, ["lin", "zhou"])
        self.assertEqual(raw, local)
        from pi_love_algo.extraction import validate_extraction

        self.assertTrue(validate_extraction(
            raw, participants=["lin", "zhou"], input_message_ids={m["id"] for m in messages}
        ).ok)


# ---------------------------------------------------------------------------
# Settlement & dynamics
# ---------------------------------------------------------------------------
class TestSettlement(EngineTestBase):
    def test_run_day_auto_extract_processed_and_serializable(self):
        profiles = make_profiles()
        result = run_day(
            TODAY, profiles=profiles, conversations=[make_conv()], features=[], dynamics=[]
        )
        self.assertEqual(
            set(result), {"profiles", "features", "dynamics", "settlements", "counts"}
        )
        as_json = roundtrip(result)
        self.assertEqual(as_json, result)
        self.assertEqual(len(result["settlements"]), 1)
        settlement = result["settlements"][0]
        self.assertEqual(
            set(settlement),
            {"conversation_id", "consent_effective", "outcome", "message_count",
             "observations_written", "dynamics_updated", "dynamics_frozen", "note"},
        )
        self.assertEqual(settlement["outcome"], "processed")
        self.assertIn(settlement["outcome"], CANONICAL_OUTCOMES)
        self.assertTrue(settlement["consent_effective"])
        self.assertTrue(settlement["dynamics_updated"])
        self.assertEqual(settlement["message_count"], 4)
        self.assertGreater(settlement["observations_written"], 0)

        self.assertEqual(len(result["features"]), 1)
        feature = result["features"][0]
        self.assertEqual(feature["conversation_id"], "c1")
        self.assertEqual(feature["feature_date"], "2026-01-09")
        self.assertEqual(feature["status"], "extracted")
        self.assertTrue(feature["extraction_ok"])
        self.assertEqual(feature["message_count"], 4)
        self.assertIsNotNone(feature["quality_score"])
        self.assertTrue(feature["observations"])
        self.assertIsNotNone(feature["extraction"])
        self.assertNotIn("body", json.dumps(feature, ensure_ascii=False))

        self.assertEqual(len(result["dynamics"]), 1)
        dyn = result["dynamics"][0]
        self.assertEqual(dyn["conversation_id"], "c1")
        self.assertEqual(dyn["computed_for_date"], "2026-01-10")
        self.assertFalse(dyn["is_frozen"])
        self.assertGreaterEqual(dyn["presence"], 0.15)
        self.assertLessEqual(dyn["presence"], 1.0)
        self.assertEqual(dyn["order_key"], dyn["presence"])
        self.assertIn("2026-01-10", result["profiles"]["lin"]["settled_days"])
        self.assertEqual(result["counts"]["processed"], 1)
        self.assertEqual(result["counts"]["conversations_total"], 1)
        self.assertEqual(result["counts"]["skipped"], 0)
        self.assertEqual(result["counts"]["failed"], 0)
        self.assertEqual(result["counts"]["features_created"], 1)
        counts_text = json.dumps(result["counts"])
        for internal in ("skipped_no_consent", "skipped_revoked", "skipped_friend", "settled"):
            self.assertNotIn(internal, counts_text)

    def test_provided_extraction_is_used(self):
        raw = {
            "schema_version": "extraction.v1",
            "observations": [
                {"subject_user_id": "lin", "dimension_key": "state.engagement", "value": 0.9,
                 "confidence": 0.9, "evidence_message_ids": ["m1"], "kind": "state_signal"},
            ],
            "conversation_state": {
                "engagement": 0.9, "emotional_tone": 0.8, "conflict_risk": 0.0,
                "evidence_message_ids": ["m1"],
            },
            "topics": ["喜欢的话题"],
        }
        conv = make_conv(extractions={"2026-01-09": raw})
        result = run_day(
            TODAY, profiles=make_profiles(), conversations=[conv], features=[], dynamics=[]
        )
        feature = result["features"][0]
        self.assertTrue(feature["extraction_ok"])
        self.assertEqual(feature["conversation_state"]["engagement"], 0.9)
        self.assertEqual(feature["topics"], ["喜欢的话题"])
        self.assertAlmostEqual(feature["quality_score"], 0.60 * 0.9 + 0.25 * 0.9 + 0.15 * 1.0, places=6)

    def test_one_sided_consent_maps_skipped_not_effective(self):
        conv = make_conv(consents={"lin": g(SINCE), "zhou": {"status": "none"}})
        result = run_day(
            TODAY, profiles=make_profiles(), conversations=[conv], features=[], dynamics=[]
        )
        settlement = result["settlements"][0]
        self.assertEqual(settlement["outcome"], "skipped_not_effective")
        self.assertIn(settlement["outcome"], CANONICAL_OUTCOMES)
        self.assertFalse(settlement["consent_effective"])
        self.assertFalse(settlement["dynamics_updated"])
        self.assertFalse(settlement["dynamics_frozen"])
        self.assertEqual(result["features"], [])
        self.assertEqual(result["dynamics"], [])
        self.assertEqual(result["profiles"]["lin"]["settled_days"], [])
        self.assertEqual(
            card_dynamics(None, is_friend=False, today=TODAY),
            {"presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": None},
        )

    def test_no_messages_maps_skipped_no_messages(self):
        conv = make_conv(messages=[])
        result = run_day(
            TODAY, profiles=make_profiles(), conversations=[conv], features=[], dynamics=[]
        )
        settlement = result["settlements"][0]
        self.assertEqual(settlement["outcome"], "skipped_no_messages")
        self.assertEqual(settlement["message_count"], 0)
        self.assertEqual(result["features"], [])
        self.assertEqual(len(result["dynamics"]), 1)

    def test_revocation_freezes_and_keeps_derivation(self):
        profiles = make_profiles()
        first = run_day(TODAY, profiles=profiles, conversations=[make_conv()], features=[], dynamics=[])
        self.assertEqual(first["settlements"][0]["outcome"], "processed")
        first = roundtrip(first)

        revoked_conv = make_conv(
            consents={"lin": r(SINCE, "2026-01-11T10:00:00"), "zhou": g(SINCE)},
            messages=base_messages() + [
                {"id": "late", "sender_id": "lin", "created_at": "2026-01-11T11:00:00", "body": "撤回期间的消息"}
            ],
            extractions={"2026-01-11": {
                "schema_version": "extraction.v1", "observations": [],
                "conversation_state": {"engagement": 0.5, "emotional_tone": 0.0, "conflict_risk": 0.0},
            }},
        )
        second = run_day(
            date(2026, 1, 12),
            profiles=first["profiles"],
            conversations=[revoked_conv],
            features=first["features"],
            dynamics=first["dynamics"],
        )
        settlement = second["settlements"][0]
        self.assertEqual(settlement["outcome"], "frozen")
        self.assertFalse(settlement["consent_effective"])
        self.assertFalse(settlement["dynamics_updated"])
        self.assertTrue(settlement["dynamics_frozen"])
        self.assertEqual(second["features"], first["features"])
        self.assertEqual(second["profiles"], first["profiles"])
        dyn = second["dynamics"][0]
        self.assertTrue(dyn["is_frozen"])
        self.assertEqual(dyn["computed_for_date"], "2026-01-10")
        self.assertEqual(dyn["presence"], first["dynamics"][0]["presence"])
        self.assertEqual(dyn["opacity"], first["dynamics"][0]["opacity"])
        card = card_dynamics(dyn, is_friend=False, today=date(2026, 1, 12))
        self.assertEqual(card["state"], "frozen")
        self.assertEqual(card["presence"], first["dynamics"][0]["presence"])
        self.assertEqual(card["computed_for_date"], "2026-01-10")

    def test_revoked_without_dynamics_maps_skipped_not_effective(self):
        conv = make_conv(consents={"lin": r(SINCE, "2026-01-11T10:00:00"), "zhou": g(SINCE)})
        result = run_day(
            date(2026, 1, 12), profiles=make_profiles(), conversations=[conv], features=[], dynamics=[]
        )
        self.assertEqual(result["settlements"][0]["outcome"], "skipped_not_effective")
        self.assertEqual(result["settlements"][0]["dynamics_frozen"], False)
        self.assertEqual(result["features"], [])
        self.assertEqual(result["dynamics"], [])

    def test_reconsent_only_counts_new_messages(self):
        first = run_day(TODAY, profiles=make_profiles(), conversations=[make_conv()], features=[], dynamics=[])
        first = roundtrip(first)
        revoked_conv = make_conv(
            consents={"lin": r(SINCE, "2026-01-11T10:00:00"), "zhou": g(SINCE)}
        )
        frozen_run = run_day(
            date(2026, 1, 12), profiles=first["profiles"], conversations=[revoked_conv],
            features=first["features"], dynamics=first["dynamics"],
        )
        self.assertEqual(frozen_run["settlements"][0]["outcome"], "frozen")
        frozen_run = roundtrip(frozen_run)

        reconsent_messages = [
            {"id": "revoked1", "sender_id": "lin", "created_at": "2026-01-11T11:00:00",
             "body": "撤回期间的消息，不应被算"},
            {"id": "new1", "sender_id": "lin", "created_at": "2026-01-13T10:00:00",
             "body": "重新同意后我喜欢电影和音乐"},
            {"id": "new2", "sender_id": "zhou", "created_at": "2026-01-13T10:02:00",
             "body": "欢迎回来"},
        ]
        reconsent_conv = make_conv(
            consents={"lin": g("2026-01-13T09:00:00"), "zhou": g(SINCE)},
            messages=reconsent_messages,
        )
        third = run_day(
            date(2026, 1, 15),
            profiles=frozen_run["profiles"],
            conversations=[reconsent_conv],
            features=frozen_run["features"],
            dynamics=frozen_run["dynamics"],
        )
        settlement = third["settlements"][0]
        self.assertEqual(settlement["outcome"], "processed")
        self.assertEqual(settlement["message_count"], 2)
        feature_dates = [f["feature_date"] for f in third["features"]]
        self.assertEqual(feature_dates, ["2026-01-09", "2026-01-13"])
        # revoked-period message did not produce a feature (nor did it leak into evidence)
        all_evidence = {
            e
            for f in third["features"]
            for obs in f["observations"]
            for e in obs["evidence_message_ids"]
        }
        self.assertNotIn("revoked1", all_evidence)
        self.assertEqual(third["dynamics"][0]["is_frozen"], False)
        self.assertEqual(third["dynamics"][0]["computed_for_date"], "2026-01-15")
        self.assertEqual(
            card_dynamics(third["dynamics"][0], is_friend=False, today=date(2026, 1, 15))["state"],
            "active",
        )

    def test_idempotency_existing_feature_not_overwritten_and_profile_not_double_updated(self):
        profiles = make_profiles()
        conv = make_conv(extractions={"2026-01-09": {
            "schema_version": "extraction.v1",
            "observations": [
                {"subject_user_id": "lin", "dimension_key": "state.engagement", "value": 0.8,
                 "confidence": 0.9, "evidence_message_ids": ["m1"], "kind": "state_signal"},
            ],
            "conversation_state": {"engagement": 0.8, "emotional_tone": 0.4, "conflict_risk": 0.0,
                                    "evidence_message_ids": ["m1"]},
        }})
        first = run_day(TODAY, profiles=profiles, conversations=[conv], features=[], dynamics=[])
        first = roundtrip(first)
        first_feature = first["features"][0]
        lin_entry_before = first["profiles"]["lin"]["entries"]["state.engagement"]

        # Same day again, with a DIFFERENT extraction for the same date and a new message.
        changed_conv = make_conv(
            messages=base_messages() + [
                {"id": "extra", "sender_id": "lin", "created_at": "2026-01-09T12:00:00",
                 "body": "音乐音乐音乐"}
            ],
            extractions={"2026-01-09": {
                "schema_version": "extraction.v1",
                "observations": [
                    {"subject_user_id": "lin", "dimension_key": "state.engagement", "value": 0.2,
                     "confidence": 0.9, "evidence_message_ids": ["m1"], "kind": "state_signal"},
                ],
                "conversation_state": {"engagement": 0.2, "emotional_tone": -0.4,
                                        "conflict_risk": 0.5, "evidence_message_ids": ["m1"]},
            }},
        )
        second = run_day(
            TODAY,
            profiles=first["profiles"],
            conversations=[changed_conv],
            features=first["features"],
            dynamics=first["dynamics"],
        )
        self.assertEqual(second["settlements"][0]["outcome"], "processed")
        # existing successful feature is never overwritten
        self.assertEqual(second["features"][0]["observations"], first_feature["observations"])
        self.assertEqual(second["features"][0]["conversation_state"], first_feature["conversation_state"])
        self.assertEqual(second["features"][0]["message_count"], first_feature["message_count"])
        # same-day replay must not apply window observations to profiles twice
        self.assertEqual(second["profiles"]["lin"]["entries"], first["profiles"]["lin"]["entries"])
        self.assertEqual(
            second["profiles"]["lin"]["entries"]["state.engagement"]["confidence"],
            lin_entry_before["confidence"],
        )

    def test_friend_effective_is_settled_but_card_is_friend(self):
        conv = make_conv(is_friend=True)
        result = run_day(
            TODAY, profiles=make_profiles(), conversations=[conv], features=[], dynamics=[]
        )
        self.assertEqual(result["settlements"][0]["outcome"], "processed")
        self.assertEqual(result["settlements"][0]["consent_effective"], True)
        self.assertGreaterEqual(len(result["features"]), 1)
        card = card_dynamics(result["dynamics"][0], is_friend=True, today=TODAY)
        self.assertEqual(card["state"], "friend")
        self.assertEqual(card["presence"], 1.0)
        self.assertEqual(card["opacity"], 1.0)
        self.assertEqual(card["computed_for_date"], "2026-01-10")
        # friend even without a dynamics row -> friend 1.0/1.0 default not faded
        no_row = card_dynamics(None, is_friend=True, today=TODAY)
        self.assertEqual(no_row, {
            "presence": 1.0, "opacity": 1.0, "state": "friend", "computed_for_date": None,
        })

        # friend without effective consent -> skipped_not_effective (no skipped_friend)
        friend_one_sided = make_conv(
            consents={"lin": g(SINCE), "zhou": {"status": "none"}}, is_friend=True
        )
        skipped = run_day(
            TODAY, profiles=make_profiles(), conversations=[friend_one_sided],
            features=[], dynamics=[],
        )
        self.assertEqual(skipped["settlements"][0]["outcome"], "skipped_not_effective")
        self.assertEqual(skipped["features"], [])
        self.assertEqual(skipped["dynamics"], [])

    def test_extraction_failure_maps_failed_and_is_retryable(self):
        bad_raw = {
            "schema_version": "extraction.v1",
            "observations": [
                {"subject_user_id": "lin", "dimension_key": "values.family", "value": 0.9,
                 "confidence": 0.9, "evidence_message_ids": ["does_not_exist"], "kind": "stated_value"},
            ],
            "conversation_state": {"engagement": 0.5, "emotional_tone": 0.0, "conflict_risk": 0.0},
        }
        conv = make_conv(extractions={"2026-01-09": bad_raw})
        first = run_day(
            TODAY, profiles=make_profiles(), conversations=[conv], features=[], dynamics=[]
        )
        settlement = first["settlements"][0]
        self.assertEqual(settlement["outcome"], "failed")
        self.assertIn(settlement["outcome"], CANONICAL_OUTCOMES)
        feature = first["features"][0]
        self.assertEqual(feature["status"], "failed")
        self.assertFalse(feature["extraction_ok"])
        self.assertIsNone(feature["quality_score"])
        self.assertEqual(first["profiles"]["lin"]["settled_days"], [])
        first = roundtrip(first)

        # Retry: backend supplies a valid extraction for the same date; partial/
        # failed feature can be fixed without overwriting successful ones.
        good_raw = {
            "schema_version": "extraction.v1",
            "observations": [
                {"subject_user_id": "lin", "dimension_key": "state.engagement", "value": 0.7,
                 "confidence": 0.8, "evidence_message_ids": ["m1"], "kind": "state_signal"},
            ],
            "conversation_state": {"engagement": 0.7, "emotional_tone": 0.2, "conflict_risk": 0.0,
                                    "evidence_message_ids": ["m1"]},
        }
        retry_conv = make_conv(extractions={"2026-01-09": good_raw})
        second = run_day(
            TODAY, profiles=first["profiles"], conversations=[retry_conv],
            features=first["features"], dynamics=first["dynamics"],
        )
        self.assertEqual(second["features"][0]["status"], "extracted")
        self.assertTrue(second["features"][0]["extraction_ok"])
        self.assertEqual(second["settlements"][0]["outcome"], "processed")

    def test_malformed_conversation_does_not_crash(self):
        result = run_day(
            TODAY,
            profiles=make_profiles(),
            conversations=[{"id": "bad", "user_ids": ["lin"]}],
            features=[],
            dynamics=[],
        )
        self.assertEqual(result["settlements"][0]["outcome"], "failed")
        self.assertEqual(result["settlements"][0]["conversation_id"], "bad")
        self.assertEqual(result["features"], [])
        self.assertEqual(result["dynamics"], [])

    def test_deterministic_disabled_llm_provider_does_not_change_result(self):
        # With LLM env unset (base class setup), results are deterministic local.
        conv = make_conv()
        profiles = make_profiles()
        first = run_day(TODAY, profiles=profiles, conversations=[conv], features=[], dynamics=[])
        second = run_day(TODAY, profiles=profiles, conversations=[conv], features=[], dynamics=[])
        self.assertEqual(first, second)


class TestCardDynamics(EngineTestBase):
    def test_card_dynamics_states(self):
        default = card_dynamics(None, is_friend=False, today=TODAY)
        self.assertEqual(default, {
            "presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": None,
        })
        # row from a real settlement: active, with optional live recency boost
        first = run_day(
            TODAY, profiles=make_profiles(), conversations=[make_conv()], features=[], dynamics=[]
        )
        row = first["dynamics"][0]
        active = card_dynamics(row, is_friend=False, today=TODAY)
        self.assertEqual(active["state"], "active")
        self.assertEqual(active["computed_for_date"], "2026-01-10")
        self.assertAlmostEqual(active["presence"], row["presence"])
        self.assertAlmostEqual(active["opacity"], row["opacity"])

        boosted = card_dynamics(
            row, is_friend=False, today=date(2026, 1, 11),
            latest_message_at=datetime(2026, 1, 11, 9, 0),
        )
        self.assertEqual(boosted["state"], "active")
        self.assertGreater(boosted["presence"], row["presence"])
        # no new message -> no boost
        same = card_dynamics(row, is_friend=False, today=date(2026, 1, 11))
        self.assertAlmostEqual(same["presence"], row["presence"])

        # ISO string inputs are accepted too
        iso = card_dynamics(
            row, is_friend=False, today="2026-01-11",
            latest_message_at="2026-01-11T09:00:00",
        )
        self.assertAlmostEqual(iso["presence"], boosted["presence"])

        frozen_row = dict(row, is_frozen=True, frozen_at="2026-01-12T04:00:00")
        frozen = card_dynamics(
            frozen_row, is_friend=False, today=date(2026, 1, 12),
            latest_message_at=datetime(2026, 1, 12, 10, 0),
        )
        self.assertEqual(frozen["state"], "frozen")
        self.assertAlmostEqual(frozen["presence"], row["presence"])
        self.assertEqual(frozen["computed_for_date"], "2026-01-10")

        friend_row = card_dynamics(row, is_friend=True, today=TODAY)
        self.assertEqual(friend_row["state"], "friend")
        self.assertEqual(friend_row["presence"], 1.0)
        self.assertEqual(friend_row["opacity"], 1.0)

        # corrupt row must not explode the card endpoint; falls back to default
        corrupt = card_dynamics({"no": "fields"}, is_friend=False, today=TODAY)
        self.assertEqual(corrupt["state"], "default")


# ---------------------------------------------------------------------------
# Topics
# ---------------------------------------------------------------------------
class TestTopics(EngineTestBase):
    def test_suggest_topics_are_two_to_three_safe_strings(self):
        profiles = make_profiles()
        topics = suggest_topics(profiles["lin"], profiles["zhou"], ["最近在读的书"])
        self.assertTrue(2 <= len(topics) <= 3)
        self.assertTrue(all(isinstance(t, str) and t for t in topics))
        for topic in topics:
            self.assertFalse(any(ch.isdigit() for ch in topic))
            for forbidden in ("分数", "算法认为", "系统觉得", "信仰", "健康", "%"):
                self.assertNotIn(forbidden, topic)
        self.assertTrue(any("音乐" in t for t in topics))

    def test_topics_filter_unsafe_recent_messages_and_handle_empty_profiles(self):
        profiles = make_profiles()
        topics = suggest_topics(
            profiles["lin"], profiles["zhou"],
            ["我的手机号是 13800000000，政治立场不便透露", "最近在读的书"],
        )
        self.assertTrue(2 <= len(topics) <= 3)
        for topic in topics:
            self.assertNotIn("13800000000", topic)
            self.assertNotIn("政治", topic)
        empty = suggest_topics(None, None, [])
        self.assertTrue(2 <= len(empty) <= 3)
        for topic in empty:
            self.assertFalse(any(ch.isdigit() for ch in topic))


if __name__ == "__main__":
    unittest.main()
