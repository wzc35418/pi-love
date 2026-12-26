"""Unittest suite for the admin-only Lab debug bridge (v1/engine/debug.py)."""
from __future__ import annotations

import copy
import json
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

# Allow running from any cwd / discover target.
_TEST_ROOT = Path(__file__).resolve().parents[3]
for _path in (str(_TEST_ROOT), str(_TEST_ROOT / "prototype" / "algo_ref")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import v1.engine.extraction as extraction_mod
from v1.engine import (
    build_and_serialize_profile,
    debug_recommendations,
    deserialize_profile,
    extract_for_day,
    extract_preview,
    lab_meta,
    profile_debug,
    rank_candidates,
    recommend_detail,
)
from v1.engine.tests.test_engine import (
    base_messages,
    load_answers,
    make_profiles,
    roundtrip,
    third_answers,
)

from pi_love_algo.config import DEFAULT_CONFIG
from pi_love_algo.dimensions import REGISTRY
from pi_love_algo.profile import profile_summary
from pi_love_algo.questions import QUESTIONNAIRE, onboarding_dimension_keys
from pi_love_algo.settlement import API_OUTCOMES

TODAY = date(2026, 1, 10)
DAY = date(2026, 1, 9)
REQUIRED_CONFIG_KEYS = (
    "min_conf_short",
    "min_conf_long",
    "min_long_days",
    "alpha_long",
    "alpha_mid",
    "half_life_short",
    "lambda_c",
    "lambda_v",
    "tau_compat",
    "lambda_k",
    "pi_min",
    "pi_max",
    "floor_presence",
    "opacity_floor",
    "w_a7",
    "w_l7",
    "w_recency",
    "w_mutual",
    "w_silent",
    "grace_days",
    "grace_presence",
    "recency_tau_days",
    "unconsented_presence",
    "default_opacity",
)
GATE_SHORT_CODES = {
    "blocked",
    "reported",
    "safety_restricted",
    "severe_conflict",
    "boundary_conflict",
    "value_redline",
    "expectation_conflict",
    "friend",
    "existing_chat",
    "hidden",
    "cooldown",
}


def profiles_with_mei() -> dict:
    profiles = make_profiles()
    profiles["mei"] = build_and_serialize_profile(
        "mei", third_answers(), day=date(2026, 1, 1)
    )
    return profiles


def opposite_answers() -> dict:
    answers = dict(third_answers())
    answers.update(
        {
            "Q01": 1,
            "Q02": 1,
            "Q03": 0.0,
            "Q04": 0.2,
            "Q05": 0.1,
            "Q06": ["interests.music"],
            "Q07": ["interests.music"],
            "Q08": 2,
            "Q09": 0.2,
            "Q10": 0.2,
        }
    )
    return answers


class DebugTestBase(unittest.TestCase):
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
# lab_meta
# ---------------------------------------------------------------------------
class TestLabMeta(DebugTestBase):
    def test_lab_meta_shape_engine_versions_and_json(self):
        meta = lab_meta()
        self.assertEqual(
            set(meta),
            {
                "engine",
                "question_count",
                "outcome_values",
                "config",
                "dimensions",
                "gate_reason_labels",
            },
        )
        self.assertEqual(meta["engine"], "algo-ref.v1")
        self.assertEqual(meta["question_count"], len(QUESTIONNAIRE))
        self.assertEqual(meta["question_count"], 11)
        self.assertEqual(meta["outcome_values"], list(API_OUTCOMES))
        self.assertEqual(
            meta["outcome_values"],
            ["processed", "skipped_no_messages", "skipped_not_effective", "frozen", "failed"],
        )
        # logical date is backend state, not engine meta; no profiles/answers leak
        self.assertNotIn("logical_date", meta)
        self.assertNotIn("profiles", meta)
        self.assertNotIn("answers", meta)
        self.assertEqual(meta, roundtrip(meta))
        # returned structures must not alias internal constants
        meta["config"]["alpha_long"] = 999
        meta["dimensions"].clear()
        again = lab_meta()
        self.assertEqual(again["config"]["alpha_long"], DEFAULT_CONFIG.alpha_long)
        self.assertEqual(len(again["dimensions"]), 41)

    def test_lab_meta_config_has_all_required_keys_and_current_defaults(self):
        config = lab_meta()["config"]
        for key in REQUIRED_CONFIG_KEYS:
            self.assertIn(key, config)
        for key in REQUIRED_CONFIG_KEYS:
            if key == "default_opacity":
                self.assertEqual(config[key], 1.0)
            else:
                self.assertEqual(config[key], getattr(DEFAULT_CONFIG, key), key)
        self.assertEqual(config["alpha_long"], 0.03)
        self.assertEqual(config["alpha_mid"], 0.06)
        self.assertEqual(config["tau_compat"], 0.55)
        self.assertEqual(config["unconsented_presence"], 0.5)
        self.assertEqual(config["opacity_floor"], 0.2)
        self.assertIsInstance(config["min_long_days"], int)
        self.assertGreater(len(config), len(REQUIRED_CONFIG_KEYS))
        for value in config.values():
            self.assertIsInstance(value, (int, float, str, bool))

    def test_lab_meta_dimensions_registry_41(self):
        dims = lab_meta()["dimensions"]
        self.assertEqual(len(dims), 41)
        self.assertEqual(len(dims), len(REGISTRY))
        self.assertEqual({d["key"] for d in dims}, set(REGISTRY))
        expected_keys = {"key", "label", "family", "layer", "explainable", "complement"}
        families = set()
        layers = set()
        for row in dims:
            self.assertEqual(set(row), expected_keys)
            self.assertIsInstance(row["label"], str)
            self.assertTrue(row["label"])
            self.assertIn(row["family"], ("values", "traits", "interests", "style", "state"))
            self.assertIn(row["layer"], ("long", "short"))
            self.assertIsInstance(row["explainable"], bool)
            self.assertIsInstance(row["complement"], bool)
            self.assertEqual(row["complement"], REGISTRY[row["key"]].allows_complement)
            self.assertEqual(row["explainable"], REGISTRY[row["key"]].explainable)
            families.add(row["family"])
            layers.add(row["layer"])
        self.assertEqual(families, {"values", "traits", "interests", "style", "state"})
        self.assertEqual(layers, {"long", "short"})
        by_key = {row["key"]: row for row in dims}
        self.assertEqual(by_key["values.family"]["family"], "values")
        self.assertEqual(by_key["values.family"]["layer"], "long")
        self.assertEqual(by_key["interests.music"]["complement"], True)
        self.assertEqual(by_key["state.engagement"]["layer"], "short")
        self.assertEqual(by_key["traits.ne"]["explainable"], False)

    def test_lab_meta_gate_reason_labels_cover_codes_and_aliases(self):
        labels = lab_meta()["gate_reason_labels"]
        self.assertTrue(GATE_SHORT_CODES <= set(labels))
        for key in ("friend_exit_pool", "hidden_or_ended", "exposure_cooldown"):
            self.assertIn(key, labels)
        for code in GATE_SHORT_CODES:
            self.assertIsInstance(labels[code], str)
            self.assertTrue(labels[code].strip())
        self.assertEqual(labels["friend"], "已是好友")
        self.assertEqual(labels["existing_chat"], "已有会话")
        self.assertEqual(labels["friend_exit_pool"], labels["friend"])
        self.assertEqual(labels["hidden"], "已隐藏/结束")
        self.assertEqual(labels["cooldown"], "曝光冷却")
        self.assertEqual(labels["value_redline"], "价值观红线")
        self.assertEqual(labels["expectation_conflict"], "关系预期冲突")


# ---------------------------------------------------------------------------
# profile_debug
# ---------------------------------------------------------------------------
class TestProfileDebug(DebugTestBase):
    def test_profile_debug_none_and_empty_are_zero_structures(self):
        expected = {
            "entries": [],
            "coverage": 0.0,
            "mean_confidence": 0.0,
            "profile_confidence": 0.0,
        }
        self.assertEqual(profile_debug(None), expected)
        self.assertEqual(profile_debug({}), expected)
        self.assertEqual(
            profile_debug({"user_id": "x", "entries": {}, "settled_days": []}), expected
        )
        self.assertEqual(profile_debug("not-a-profile"), expected)  # type: ignore[arg-type]
        self.assertEqual(profile_debug({"entries": "broken"}), expected)  # type: ignore[arg-type]

    def test_profile_debug_entries_shape_values_and_no_mutation(self):
        profiles = make_profiles()
        raw = profiles["lin"]
        before = copy.deepcopy(raw)
        result = profile_debug(raw)
        self.assertEqual(raw, before, "profile_debug must not mutate the input")
        self.assertEqual(set(result), {"entries", "coverage", "mean_confidence", "profile_confidence"})
        self.assertEqual(len(result["entries"]), 24)
        keys = [row["key"] for row in result["entries"]]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(set(keys), set(raw["entries"]))
        expected_entry_keys = {
            "key", "label", "family", "layer", "explainable", "complement",
            "value", "confidence", "n_obs", "updated_day", "days",
        }
        for row in result["entries"]:
            self.assertEqual(set(row), expected_entry_keys)
            self.assertIsInstance(row["value"], float)
            self.assertIsInstance(row["confidence"], float)
            self.assertIsInstance(row["n_obs"], int)
            self.assertTrue(0.0 <= row["value"] <= 1.0)
            self.assertTrue(0.0 <= row["confidence"] <= 1.0)
            self.assertEqual(row["days"], sorted(row["days"]))
        by_key = {row["key"]: row for row in result["entries"]}
        family = by_key["values.family"]
        self.assertEqual(family["label"], "家庭与亲密关系")
        self.assertEqual(family["family"], "values")
        self.assertEqual(family["layer"], "long")
        self.assertEqual(family["explainable"], True)
        self.assertEqual(family["complement"], False)
        self.assertAlmostEqual(family["value"], raw["entries"]["values.family"]["value"])
        self.assertAlmostEqual(family["confidence"], raw["entries"]["values.family"]["confidence"])
        self.assertEqual(family["days"], ["2026-01-01"])
        self.assertEqual(family["updated_day"], "2026-01-01")
        music = by_key["interests.music"]
        self.assertEqual(music["label"], "音乐")
        self.assertEqual(music["family"], "interests")
        self.assertEqual(music["complement"], True)
        self.assertEqual(result, roundtrip(result))

    def test_profile_debug_summary_matches_algo_profile_summary(self):
        raw = make_profiles()["lin"]
        result = profile_debug(raw)
        profile = deserialize_profile("lin", raw)
        summary = profile_summary(
            profile,
            onboarding_keys=onboarding_dimension_keys(),
        )
        self.assertAlmostEqual(result["coverage"], summary["coverage"])
        self.assertAlmostEqual(result["mean_confidence"], summary["mean_confidence"])
        self.assertAlmostEqual(result["profile_confidence"], summary["profile_confidence"])
        self.assertAlmostEqual(result["coverage"], 1.0)
        self.assertGreater(result["profile_confidence"], 0.0)
        self.assertLessEqual(result["profile_confidence"], 1.0)

    def test_profile_debug_includes_short_term_state_entries(self):
        raw = copy.deepcopy(make_profiles()["zhou"])
        raw["entries"]["state.engagement"] = {
            "value": 0.7,
            "confidence": 0.66,
            "n_obs": 2,
            "days": ["2026-01-02", "2026-01-01"],
            "updated_day": "2026-01-02",
            "half_life_days": 3.0,
        }
        result = profile_debug(raw)
        by_key = {row["key"]: row for row in result["entries"]}
        self.assertIn("state.engagement", by_key)
        state = by_key["state.engagement"]
        self.assertEqual(state["layer"], "short")
        self.assertEqual(state["family"], "state")
        self.assertEqual(state["explainable"], False)
        self.assertEqual(state["complement"], False)
        self.assertEqual(state["days"], ["2026-01-01", "2026-01-02"])
        self.assertEqual(state["updated_day"], "2026-01-02")
        # state dims are not part of the onboarding coverage denominator
        self.assertAlmostEqual(result["coverage"], 1.0)


# ---------------------------------------------------------------------------
# debug_recommendations
# ---------------------------------------------------------------------------
class TestDebugRecommendations(DebugTestBase):
    def _run(self, profiles=None, gate=None, sim=0.5, limit=None):
        return debug_recommendations(
            "lin",
            profiles=make_profiles() if profiles is None else profiles,
            gate={} if gate is None else gate,
            stated_similarity=sim,
            today=TODAY,
            limit=limit,
        )

    def test_plan_fields_and_candidate_shapes(self):
        debug = self._run(profiles_with_mei())
        self.assertEqual(set(debug), {"plan", "candidates"})
        self.assertEqual(debug, roundtrip(debug))
        plan = debug["plan"]
        self.assertEqual(
            set(plan),
            {
                "requested_n", "user_confidence", "explore_ratio",
                "exploit_slots", "explore_slots", "items",
            },
        )
        self.assertIsInstance(plan["requested_n"], int)
        self.assertIsInstance(plan["exploit_slots"], int)
        self.assertIsInstance(plan["explore_slots"], int)
        self.assertTrue(0.0 <= plan["user_confidence"] <= 1.0)
        self.assertTrue(0.0 <= plan["explore_ratio"] <= 1.0)
        self.assertGreaterEqual(len(plan["items"]), 2)
        item_keys = {"candidate_id", "mode", "score", "c", "k", "pi", "gate_reasons"}
        for item in plan["items"]:
            self.assertEqual(set(item), item_keys)
            self.assertIn(item["mode"], ("exploit", "explore"))
            self.assertIsInstance(item["gate_reasons"], list)
            for field in ("score", "c", "k", "pi"):
                self.assertIsInstance(item[field], (int, float))

        self.assertEqual([c["candidate_id"] for c in debug["candidates"]], ["mei", "zhou"])
        candidate_keys = {
            "candidate_id", "has_profile", "gate", "score", "in_plan", "mode",
            "reasons", "excluded_reason",
        }
        score_keys = {
            "c", "k", "s", "pi", "c_raw", "c_values", "c_traits", "k_raw",
            "complement_terms", "gate_reasons",
        }
        for candidate in debug["candidates"]:
            self.assertEqual(set(candidate), candidate_keys)
            self.assertIsInstance(candidate["has_profile"], bool)
            self.assertEqual(set(candidate["gate"]), {"passed", "reasons"})
            self.assertIsInstance(candidate["gate"]["passed"], bool)
            self.assertTrue(candidate["in_plan"])
            self.assertIn(candidate["mode"], ("exploit", "explore"))
            self.assertIsNone(candidate["excluded_reason"])
            self.assertEqual(set(candidate["score"]), score_keys)
            self.assertIsInstance(candidate["score"]["complement_terms"], list)
            self.assertTrue(candidate["score"]["complement_terms"])
            for term in candidate["score"]["complement_terms"]:
                self.assertIsInstance(term, str)
                self.assertIn(term, REGISTRY)
            self.assertEqual(candidate["score"]["gate_reasons"], [])
            for reason in candidate["reasons"]:
                self.assertEqual(set(reason), {"type", "label", "text"})
                self.assertEqual(
                    reason["label"],
                    "可能的共同点" if reason["type"] == "common" else "可能的互补点",
                )

    def test_plan_items_order_matches_public_rank_candidates(self):
        profiles = profiles_with_mei()
        for sim in (0.0, 0.5, 1.0):
            with self.subTest(sim=sim):
                debug = self._run(profiles=profiles, sim=sim)
                public = rank_candidates(
                    "lin",
                    profiles=profiles,
                    gate={},
                    stated_similarity=sim,
                    today=TODAY,
                    limit=None,
                )
                debug_ids = [item["candidate_id"] for item in debug["plan"]["items"]]
                public_ids = [item["candidate_id"] for item in public["ranked"]]
                self.assertEqual(debug_ids, public_ids)
                self.assertEqual(len(debug_ids), 2)
                # in_plan is exactly plan.items membership; mode matches
                plan_by_id = {item["candidate_id"]: item for item in debug["plan"]["items"]}
                for candidate in debug["candidates"]:
                    self.assertEqual(candidate["in_plan"], candidate["candidate_id"] in plan_by_id)
                    if candidate["in_plan"]:
                        self.assertEqual(candidate["mode"], plan_by_id[candidate["candidate_id"]]["mode"])
                        self.assertEqual(
                            candidate["score"]["pi"], plan_by_id[candidate["candidate_id"]]["pi"]
                        )
                        self.assertAlmostEqual(
                            candidate["score"]["s"], plan_by_id[candidate["candidate_id"]]["score"]
                        )
                    else:
                        self.assertIsNone(candidate["mode"])
                        self.assertEqual(candidate["excluded_reason"], "not_in_plan")

    def test_limit_keeps_public_order_and_marks_not_in_plan(self):
        profiles = profiles_with_mei()
        full = self._run(profiles=profiles)
        self.assertEqual(len(full["plan"]["items"]), 2)
        limited = self._run(profiles=profiles, limit=1)
        public = rank_candidates(
            "lin", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY, limit=1
        )
        self.assertEqual(
            [i["candidate_id"] for i in limited["plan"]["items"]],
            [i["candidate_id"] for i in public["ranked"]],
        )
        self.assertEqual(
            [i["candidate_id"] for i in limited["plan"]["items"]],
            [full["plan"]["items"][0]["candidate_id"]],
        )
        self.assertEqual(len(limited["plan"]["items"]), 1)
        in_plan = [c for c in limited["candidates"] if c["in_plan"]]
        not_in_plan = [c for c in limited["candidates"] if not c["in_plan"]]
        self.assertEqual(len(in_plan), 1)
        self.assertEqual(len(not_in_plan), 1)
        cut = not_in_plan[0]
        self.assertTrue(cut["gate"]["passed"])
        self.assertIsNotNone(cut["score"])
        self.assertIsNone(cut["mode"])
        self.assertEqual(cut["excluded_reason"], "not_in_plan")
        self.assertEqual(cut["gate"]["reasons"], [])
        # limit=0 -> nothing in plan, all eligible candidates not_in_plan
        zero = self._run(profiles=profiles, limit=0)
        self.assertEqual(zero["plan"]["items"], [])
        self.assertTrue(all(not c["in_plan"] for c in zero["candidates"]))
        self.assertTrue(all(c["excluded_reason"] == "not_in_plan" for c in zero["candidates"]))

    def test_gate_failures_reasons_objects_and_score_null(self):
        profiles = make_profiles()
        cases = [
            ({"friends": [["lin", "zhou"]]}, "friend", "已是好友"),
            ({"existing_chats": [["lin", "zhou"]]}, "existing_chat", "已有会话"),
            ({"blocks": [["zhou", "lin"]]}, "blocked", "已屏蔽"),
            ({"reports": [["lin", "zhou"]]}, "reported", "已举报"),
            ({"hidden": [["lin", "zhou"]]}, "hidden", "已隐藏/结束"),
            ({"expectations": {"lin": "friend_only", "zhou": "romance_only"}}, "expectation_conflict", "关系预期冲突"),
            ({"safety_restricted": ["zhou"]}, "safety_restricted", "安全保护限制"),
            ({"severe_conflict": [["lin", "zhou"]]}, "severe_conflict", "严重冲突"),
            ({"boundary_conflicts": [["lin", "zhou"]]}, "boundary_conflict", "底线不接受项冲突"),
        ]
        for gate, code, label in cases:
            with self.subTest(code=code):
                debug = debug_recommendations(
                    "lin", profiles=profiles, gate=gate, stated_similarity=0.5, today=TODAY
                )
                self.assertEqual(debug["plan"]["items"], [])
                self.assertEqual(len(debug["candidates"]), 1)
                candidate = debug["candidates"][0]
                self.assertEqual(candidate["candidate_id"], "zhou")
                self.assertTrue(candidate["has_profile"])
                self.assertEqual(candidate["gate"]["passed"], False)
                self.assertIn({"code": code, "label": label}, candidate["gate"]["reasons"])
                self.assertEqual(candidate["excluded_reason"], code)
                self.assertIsNone(candidate["score"])
                self.assertEqual(candidate["reasons"], [])
                self.assertFalse(candidate["in_plan"])
                self.assertIsNone(candidate["mode"])

    def test_gate_reason_order_and_multiple_reasons(self):
        profiles = make_profiles()
        gate = {
            "friends": [["lin", "zhou"]],
            "existing_chats": [["lin", "zhou"]],
            "blocks": [["lin", "zhou"]],
        }
        debug = debug_recommendations(
            "lin", profiles=profiles, gate=gate, stated_similarity=0.5, today=TODAY
        )
        candidate = debug["candidates"][0]
        self.assertEqual(
            [r["code"] for r in candidate["gate"]["reasons"]],
            ["blocked", "friend", "existing_chat"],
        )
        self.assertEqual(candidate["excluded_reason"], "blocked")
        self.assertEqual(
            [r["label"] for r in candidate["gate"]["reasons"]],
            ["已屏蔽", "已是好友", "已有会话"],
        )
        # directed hidden only affects the viewer side
        reverse_hidden = debug_recommendations(
            "lin",
            profiles=profiles,
            gate={"hidden": [["zhou", "lin"]]},
            stated_similarity=0.5,
            today=TODAY,
        )
        self.assertEqual(
            [i["candidate_id"] for i in reverse_hidden["plan"]["items"]], ["zhou"]
        )
        self.assertEqual(reverse_hidden["candidates"][0]["gate"]["passed"], True)

    def test_value_redline_gate_is_normalized_and_deduped(self):
        profiles = make_profiles()
        profiles["opp"] = build_and_serialize_profile(
            "opp", opposite_answers(), day=date(2026, 1, 1)
        )
        debug = debug_recommendations(
            "lin", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
        )
        by_id = {c["candidate_id"]: c for c in debug["candidates"]}
        opp = by_id["opp"]
        self.assertEqual(opp["gate"]["passed"], False)
        redline_reasons = [r for r in opp["gate"]["reasons"] if r["code"] == "value_redline"]
        self.assertEqual(len(redline_reasons), 1)
        self.assertEqual(redline_reasons[0]["label"], "价值观红线")
        self.assertEqual(opp["excluded_reason"], "value_redline")
        self.assertIsNone(opp["score"])
        # public rank applies the same gate and excludes opp too
        public = rank_candidates(
            "lin", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
        )
        self.assertNotIn("opp", [item["candidate_id"] for item in public["ranked"]])
        self.assertEqual(
            [i["candidate_id"] for i in debug["plan"]["items"]],
            [i["candidate_id"] for i in public["ranked"]],
        )

    def test_no_profile_candidate_is_listed_with_no_profile_reason(self):
        profiles = profiles_with_mei()
        profiles["ghost"] = {"user_id": "ghost", "entries": {}, "settled_days": []}
        profiles["broken"] = "not-a-profile"
        debug = self._run(profiles=profiles)
        self.assertEqual(
            [c["candidate_id"] for c in debug["candidates"]],
            ["broken", "ghost", "mei", "zhou"],
        )
        by_id = {c["candidate_id"]: c for c in debug["candidates"]}
        for cid in ("ghost", "broken"):
            candidate = by_id[cid]
            self.assertFalse(candidate["has_profile"])
            self.assertEqual(candidate["gate"], {"passed": False, "reasons": []})
            self.assertIsNone(candidate["score"])
            self.assertFalse(candidate["in_plan"])
            self.assertIsNone(candidate["mode"])
            self.assertEqual(candidate["reasons"], [])
            self.assertEqual(candidate["excluded_reason"], "no_profile")
        # public rank ignores the same unprofiled entries -> plan order unchanged
        public = rank_candidates(
            "lin", profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
        )
        self.assertEqual(
            [i["candidate_id"] for i in debug["plan"]["items"]],
            [i["candidate_id"] for i in public["ranked"]],
        )
        self.assertEqual(
            {c["candidate_id"] for c in debug["candidates"] if c["in_plan"]},
            {i["candidate_id"] for i in debug["plan"]["items"]},
        )

    def test_debug_reasons_match_public_detail_and_are_safe(self):
        profiles = profiles_with_mei()
        debug = self._run(profiles=profiles)
        by_id = {c["candidate_id"]: c for c in debug["candidates"]}
        in_plan = [c for c in debug["candidates"] if c["in_plan"]]
        self.assertTrue(in_plan)
        for candidate in in_plan:
            cid = candidate["candidate_id"]
            self.assertTrue(candidate["reasons"])
            detail = recommend_detail(
                "lin", cid, profiles=profiles, gate={}, stated_similarity=0.5, today=TODAY
            )
            self.assertEqual(candidate["reasons"], detail["reasons"])
            for reason in candidate["reasons"]:
                self.assertEqual(
                    reason["label"],
                    "可能的共同点" if reason["type"] == "common" else "可能的互补点",
                )
                self.assertFalse(any(ch.isdigit() for ch in reason["text"]))
        # reasons are identical for non-planned gate-passed candidates as well
        limited = self._run(profiles=profiles, limit=1)
        for candidate in limited["candidates"]:
            if candidate["gate"]["passed"] and not candidate["in_plan"]:
                detail = recommend_detail(
                    "lin", candidate["candidate_id"], profiles=profiles, gate={},
                    stated_similarity=0.5, today=TODAY,
                )
                self.assertEqual(candidate["reasons"], detail["reasons"])

    def test_debug_is_pure_readonly_and_deterministic(self):
        profiles = profiles_with_mei()
        gate = {
            "friends": [],
            "blocks": [],
            "reports": [],
            "existing_chats": [],
            "hidden": [],
            "expectations": {"lin": "open", "zhou": "open"},
        }
        profiles_before = copy.deepcopy(profiles)
        gate_before = copy.deepcopy(gate)
        first = debug_recommendations(
            "lin", profiles=profiles, gate=gate, stated_similarity=0.5, today=TODAY
        )
        self.assertEqual(profiles, profiles_before)
        self.assertEqual(gate, gate_before)
        second = debug_recommendations(
            "lin", profiles=profiles, gate=gate, stated_similarity=0.5, today=TODAY
        )
        self.assertEqual(first, second)
        self.assertEqual(profiles, profiles_before)
        self.assertEqual(gate, gate_before)

    def test_viewer_missing_returns_empty_plan_and_candidates(self):
        debug = debug_recommendations(
            "ghost",
            profiles=profiles_with_mei(),
            gate={},
            stated_similarity=0.5,
            today=TODAY,
        )
        self.assertEqual(debug["candidates"], [])
        self.assertEqual(
            debug["plan"],
            {
                "requested_n": 0,
                "user_confidence": 0.0,
                "explore_ratio": 0.0,
                "exploit_slots": 0,
                "explore_slots": 0,
                "items": [],
            },
        )
        self.assertEqual(debug, roundtrip(debug))

    def test_debug_stated_similarity_changes_public_order_identically(self):
        profiles = profiles_with_mei()
        seen = {}
        for sim in (0.0, 0.5, 1.0):
            debug = self._run(profiles=profiles, sim=sim)
            public = rank_candidates(
                "lin", profiles=profiles, gate={}, stated_similarity=sim, today=TODAY
            )
            debug_ids = [i["candidate_id"] for i in debug["plan"]["items"]]
            public_ids = [i["candidate_id"] for i in public["ranked"]]
            self.assertEqual(debug_ids, public_ids)
            seen[sim] = debug_ids
            pi = debug["candidates"][0]["score"]["pi"]
            self.assertTrue(0.25 <= pi <= 0.9)
        # pi should be non-increasing as stated_similarity moves from similar to complement
        self.assertGreaterEqual(
            self._run(profiles=profiles, sim=0.0)["plan"]["items"][0]["pi"],
            self._run(profiles=profiles, sim=1.0)["plan"]["items"][0]["pi"],
        )


# ---------------------------------------------------------------------------
# extract_preview
# ---------------------------------------------------------------------------
class TestExtractPreview(DebugTestBase):
    def test_extract_preview_local_valid_and_pure(self):
        messages = base_messages()
        users = ["lin", "zhou"]
        before_messages = copy.deepcopy(messages)
        before_users = list(users)
        preview = extract_preview("c1", DAY, messages, users)
        self.assertEqual(set(preview), {"provider", "raw", "validation"})
        self.assertEqual(preview["provider"], "local")
        self.assertEqual(set(preview["validation"]), {"ok", "errors"})
        self.assertTrue(preview["validation"]["ok"])
        self.assertEqual(preview["validation"]["errors"], [])
        raw = preview["raw"]
        self.assertEqual(
            set(raw), {"schema_version", "observations", "conversation_state", "topics"}
        )
        self.assertNotIn("input_message_ids", raw)
        self.assertEqual(raw["schema_version"], "extraction.v1")
        self.assertEqual(messages, before_messages, "messages must not be mutated")
        self.assertEqual(users, before_users, "user_ids must not be mutated")
        self.assertEqual(preview, roundtrip(preview))
        # matches extract_for_day's local output under the offline default
        self.assertEqual(
            raw, extract_for_day("c1", DAY, messages, users),
        )
        ids = {m["id"] for m in messages}
        for obs in raw["observations"]:
            self.assertTrue(set(obs["evidence_message_ids"]) <= ids)
        self.assertTrue(set(raw["conversation_state"]["evidence_message_ids"]) <= ids)

    def test_extract_preview_empty_messages_returns_error_without_llm(self):
        with mock.patch.object(extraction_mod, "_llm_configured", return_value=True), \
                mock.patch.object(extraction_mod, "_llm_extract_raw", side_effect=AssertionError("must not call LLM")):
            preview = extract_preview("c1", DAY, [], ["lin", "zhou"])
        self.assertEqual(preview["provider"], "local")
        self.assertIsNone(preview["raw"])
        self.assertEqual(preview["validation"], {"ok": False, "errors": ["no_messages"]})
        self.assertEqual(preview, roundtrip(preview))

    def test_extract_preview_llm_success_reports_llm(self):
        messages = base_messages()
        llm_raw = {
            "schema_version": "extraction.v1",
            "observations": [
                {"subject_user_id": "lin", "dimension_key": "state.engagement", "value": 0.77,
                 "confidence": 0.9, "evidence_message_ids": ["m1"], "kind": "state_signal"},
            ],
            "conversation_state": {
                "engagement": 0.8, "emotional_tone": 0.2, "conflict_risk": 0.05,
                "evidence_message_ids": ["m1"],
            },
            "topics": ["最近在读什么书？"],
        }

        def fake_llm(**kwargs):
            return llm_raw

        with mock.patch.object(extraction_mod, "_llm_configured", return_value=True), \
                mock.patch.object(extraction_mod, "_llm_extract_raw", side_effect=fake_llm):
            preview = extract_preview("c1", DAY, messages, ["lin", "zhou"])
        self.assertEqual(preview["provider"], "llm")
        self.assertTrue(preview["validation"]["ok"])
        self.assertEqual(preview["validation"]["errors"], [])
        self.assertEqual(preview["raw"]["observations"][0]["value"], 0.77)
        self.assertEqual(preview["raw"]["conversation_state"]["engagement"], 0.8)
        self.assertEqual(preview["raw"]["topics"], ["最近在读什么书？"])
        self.assertNotIn("input_message_ids", preview["raw"])

    def test_extract_preview_llm_failure_falls_back_to_local_provider(self):
        messages = base_messages()
        with mock.patch.object(extraction_mod, "_llm_configured", return_value=True), \
                mock.patch.object(extraction_mod, "_llm_extract_raw", side_effect=RuntimeError("down")):
            preview = extract_preview("c1", DAY, messages, ["lin", "zhou"])
        self.assertEqual(preview["provider"], "local")
        self.assertTrue(preview["validation"]["ok"])
        self.assertEqual(preview["validation"]["errors"], [])
        self.assertEqual(
            preview["raw"], extract_for_day("c1", DAY, messages, ["lin", "zhou"])
        )

    def test_extract_preview_does_not_use_untrusted_ids_in_validation(self):
        # raw evidence must only reference supplied message ids; if the caller's
        # message list has only one id, extraction uses only that id.
        messages = [base_messages()[0]]
        preview = extract_preview("c1", DAY, messages, ["lin", "zhou"])
        self.assertTrue(preview["validation"]["ok"])
        raw = preview["raw"]
        for obs in raw["observations"]:
            self.assertEqual(set(obs["evidence_message_ids"]), {"m1"})
        self.assertTrue(set(raw["conversation_state"]["evidence_message_ids"]) <= {"m1"})


if __name__ == "__main__":
    unittest.main()
