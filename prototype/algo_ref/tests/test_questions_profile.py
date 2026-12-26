"""题目计分、初始画像、置信度聚合与门控、长期 / 短期更新。"""
import unittest
from datetime import date
from dataclasses import replace

from pi_love_algo.config import DEFAULT_CONFIG
from pi_love_algo.dimensions import REGISTRY, validate_registry
from pi_love_algo.profile import (
    DimensionObservation,
    ProfileState,
    apply_long_term_update,
    apply_short_term_update,
    gate_observations,
    noisy_or,
    profile_summary,
    sigmoid,
)
from pi_love_algo.questions import (
    QUESTIONNAIRE,
    AnswerValidationError,
    build_initial_profile,
    get_question,
    onboarding_dimension_keys,
    score_answer,
)
from tests.helpers import fixture_profile

DAY = date(2026, 1, 1)


class TestRegistryAndQuestionnaire(unittest.TestCase):
    def test_registry_self_check_and_starting_four_angles(self):
        self.assertEqual(validate_registry(), ())
        families = {d.family for d in REGISTRY.values()}
        self.assertEqual(families, {"values", "traits", "interests", "style", "state"})
        # 价值观维度不允许成为互补来源（权重 / g 均为 0，allows_complement=False）
        for dim in REGISTRY.values():
            if dim.family == "values":
                self.assertFalse(dim.allows_complement)
                self.assertEqual(dim.weight_k, 0.0)
                self.assertEqual(dim.g, 0.0)
        # 高敏感维度默认不可解释
        self.assertFalse(REGISTRY["values.meaning"].explainable)
        self.assertFalse(REGISTRY["traits.ne"].explainable)

    def test_question_count_and_angle_coverage(self):
        self.assertGreaterEqual(len(QUESTIONNAIRE), 8)
        self.assertLessEqual(len(QUESTIONNAIRE), 12)
        self.assertEqual(len(QUESTIONNAIRE), 11)
        count_by_angle = {}
        for q in QUESTIONNAIRE:
            count_by_angle[q.angle] = count_by_angle.get(q.angle, 0) + 1
        self.assertGreaterEqual(count_by_angle["values"], 2)
        self.assertGreaterEqual(count_by_angle["interests"], 2)
        self.assertGreaterEqual(count_by_angle["traits"], 2)
        self.assertGreaterEqual(count_by_angle["style"], 2)
        keys = onboarding_dimension_keys()
        self.assertEqual(len(keys), 24)
        self.assertIn("values.family", keys)
        self.assertIn("interests.reading", keys)
        self.assertIn("traits.ne", keys)
        self.assertIn("style.communication", keys)


class TestQuestionScoring(unittest.TestCase):
    def test_likert7_mapping_is_deterministic(self):
        # 与 API/DB 对齐：likert 题为 1–7 离散量表（likert_value），value = (x - 1) / 6
        obs_high = score_answer(get_question("Q01"), 7, user_id="u", day=DAY)
        self.assertEqual(len(obs_high), 1)
        self.assertEqual(obs_high[0].dimension_key, "values.family")
        self.assertAlmostEqual(obs_high[0].value, 1.0)
        self.assertAlmostEqual(obs_high[0].confidence, 0.60)
        self.assertEqual(obs_high[0].kind, "stated_value")
        obs_low = score_answer(get_question("Q01"), 1, user_id="u", day=DAY)
        self.assertAlmostEqual(obs_low[0].value, 0.0)
        obs_mid = score_answer(get_question("Q01"), 4, user_id="u", day=DAY)
        self.assertAlmostEqual(obs_mid[0].value, 0.5)
        obs_six = score_answer(get_question("Q01"), 6, user_id="u", day=DAY)
        self.assertAlmostEqual(obs_six[0].value, 5.0 / 6.0)

    def test_slider_pair_maps_opposite_ends(self):
        obs = score_answer(get_question("Q03"), 0.8, user_id="u", day=DAY)
        by_dim = {o.dimension_key: o for o in obs}
        self.assertAlmostEqual(by_dim["values.freedom"].value, 0.8)
        self.assertAlmostEqual(by_dim["values.security"].value, 0.2)
        self.assertAlmostEqual(by_dim["values.freedom"].confidence, 0.58)

    def test_single_slider_only_high_dim(self):
        obs = score_answer(get_question("Q05"), 0.6, user_id="u", day=DAY)
        self.assertEqual([o.dimension_key for o in obs], ["traits.rationality"])
        self.assertAlmostEqual(obs[0].value, 0.6)

    def test_multi_select_selected_and_unselected(self):
        q = get_question("Q06")
        selected = ["interests.outdoors", "interests.reading", "interests.music"]
        obs = score_answer(q, selected, user_id="u", day=DAY)
        self.assertEqual(len(obs), 14)
        by_dim = {o.dimension_key: o for o in obs}
        for key in selected:
            self.assertAlmostEqual(by_dim[key].value, 1.0)
            self.assertAlmostEqual(by_dim[key].confidence, 0.70)
        self.assertAlmostEqual(by_dim["interests.cooking"].value, 0.0)
        self.assertAlmostEqual(by_dim["interests.cooking"].confidence, 0.45)

    def test_multi_select_limits_and_duplicates_rejected(self):
        q = get_question("Q06")
        with self.assertRaises(AnswerValidationError):
            score_answer(q, [], user_id="u")
        with self.assertRaises(AnswerValidationError):
            score_answer(q, ["interests.reading", "interests.reading"], user_id="u")
        with self.assertRaises(AnswerValidationError):
            score_answer(q, ["not.a.dim"], user_id="u")
        with self.assertRaises(AnswerValidationError):
            score_answer(q, "interests.reading", user_id="u")

    def test_invalid_answer_values_rejected(self):
        with self.assertRaises(AnswerValidationError):
            score_answer(get_question("Q01"), 9, user_id="u")
        with self.assertRaises(AnswerValidationError):
            score_answer(get_question("Q01"), "5", user_id="u")
        with self.assertRaises(AnswerValidationError):
            score_answer(get_question("Q03"), 1.2, user_id="u")
        with self.assertRaises(AnswerValidationError):
            score_answer(get_question("Q03"), True, user_id="u")

    def test_skip_returns_no_observation(self):
        self.assertEqual(score_answer(get_question("Q01"), None, user_id="u"), [])
        self.assertEqual(score_answer(get_question("Q11"), "最近在读一本关于散步的书", user_id="u"), [])

    def test_q07_reinforces_interest_confidence(self):
        answers = {
            "Q06": ["interests.reading", "interests.travel", "interests.music"],
            "Q07": ["interests.reading", "interests.travel"],
        }
        profile, report = build_initial_profile("u", answers, day=DAY)
        self.assertEqual(report.errors, ())
        entry = profile.get("interests.reading")
        self.assertIsNotNone(entry)
        self.assertAlmostEqual(entry.confidence, 1 - (1 - 0.70) * (1 - 0.65))
        self.assertAlmostEqual(entry.value, 1.0)
        # 仅 Q07 选中、Q06 未选中的标签仍为 0 置信 0.45（弱证据）
        music = profile.get("interests.music")
        self.assertAlmostEqual(music.confidence, 0.70)

    def test_missing_and_invalid_answers_are_skipped_not_zero(self):
        profile, report = build_initial_profile("u", {}, day=DAY)
        self.assertEqual(profile.entries, {})
        self.assertEqual(len(report.skipped), len(QUESTIONNAIRE))
        self.assertEqual(report.answered, ())

        profile2, report2 = build_initial_profile("u", {"Q01": 99, "Q06": None}, day=DAY)
        self.assertNotIn("values.family", profile2.entries)
        self.assertNotIn("interests.reading", profile2.entries)
        self.assertTrue(any(qid == "Q01" for qid, _ in report2.errors))
        self.assertIn("Q06", report2.skipped)
        self.assertNotIn("Q01", report2.answered)

    def test_open_text_is_unscored(self):
        profile, report = build_initial_profile(
            "u", {"Q01": 7, "Q11": "最近在学做咖啡"}, day=DAY
        )
        self.assertIn("Q11", report.answered)
        self.assertEqual(len(profile.entries), 1)
        self.assertEqual(profile.get("values.family").value, 1.0)


class TestConfidenceGating(unittest.TestCase):
    def _obs(self, key, value=0.7, conf=0.9, day=DAY, user="u", kind="stated_value"):
        return DimensionObservation(
            user_id=user, dimension_key=key, value=value, confidence=conf, day=day, kind=kind
        )

    def test_low_confidence_dropped(self):
        gated = gate_observations([self._obs("values.family", conf=0.59)])
        self.assertEqual(gated.long_term, ())
        self.assertEqual(gated.short_term, ())
        self.assertEqual(gated.dropped[0][1], "low_confidence")

    def test_short_term_threshold_is_060(self):
        ok = self._obs("state.engagement", conf=0.60, kind="state_signal")
        low = self._obs("state.engagement", conf=0.59, kind="state_signal")
        gated = gate_observations([ok, low])
        self.assertEqual(gated.short_term, (ok,))
        self.assertEqual([r for _, r in gated.dropped], ["low_confidence"])

    def test_long_term_needs_080_and_two_distinct_days(self):
        one_day = [self._obs("values.family", conf=0.85, day=DAY)]
        gated = gate_observations(one_day)
        self.assertEqual(gated.long_term, ())
        self.assertEqual(gated.dropped[0][1], "insufficient_distinct_days")

        two_days = [
            self._obs("values.family", conf=0.80, day=DAY),
            self._obs("values.family", conf=0.85, day=date(2026, 1, 2)),
        ]
        gated2 = gate_observations(two_days)
        self.assertEqual(len(gated2.long_term), 2)

        below = [
            self._obs("values.family", conf=0.79, day=DAY),
            self._obs("values.family", conf=0.79, day=date(2026, 1, 2)),
        ]
        gated3 = gate_observations(below)
        self.assertEqual(gated3.long_term, ())
        self.assertEqual({r for _, r in gated3.dropped}, {"below_long_threshold"})

    def test_unknown_dimension_and_state_misuse_dropped(self):
        gated = gate_observations([self._obs("not.registered", conf=0.9, kind="stated_value")])
        self.assertEqual(gated.dropped[0][1], "unknown_dimension")

    def test_noisy_or(self):
        self.assertAlmostEqual(noisy_or([0.7, 0.65]), 1 - 0.3 * 0.35)
        self.assertAlmostEqual(noisy_or([0.7, 0.65], cap=0.5), 0.5)


class TestProfileUpdates(unittest.TestCase):
    def test_fixture_initial_summary(self):
        lin, report = fixture_profile("lin")
        self.assertEqual(report.errors, ())
        self.assertEqual(report.skipped, ("Q11",))
        self.assertAlmostEqual(lin.get("values.family").value, 1.0)
        self.assertAlmostEqual(lin.get("values.growth").value, 5.0 / 6.0)
        self.assertAlmostEqual(lin.get("values.freedom").value, 0.8)
        self.assertAlmostEqual(lin.get("values.security").value, 0.2)
        self.assertAlmostEqual(lin.get("style.communication").value, 5.0 / 6.0)
        summary = profile_summary(lin, onboarding_keys=onboarding_dimension_keys())
        self.assertAlmostEqual(summary["coverage"], 1.0)
        self.assertAlmostEqual(summary["mean_confidence"], 0.55875)
        self.assertAlmostEqual(summary["profile_confidence"], 0.779375)

    def test_long_term_ewma_and_daily_cap(self):
        profile = ProfileState("u")
        obs = [
            DimensionObservation("u", "values.family", 0.95, 0.9, day=date(2026, 1, 1), kind="stated_value"),
            DimensionObservation("u", "values.family", 0.95, 0.9, day=date(2026, 1, 2), kind="stated_value"),
        ]
        changes = apply_long_term_update(profile, obs, day=date(2026, 1, 3))
        self.assertIn("values.family", changes)
        entry = profile.get("values.family")
        # 无旧值时从 0.5 中性开始，delta = alpha * (target - 0.5)
        self.assertAlmostEqual(entry.value, 0.5 + 0.03 * (0.95 - 0.5))
        self.assertAlmostEqual(entry.confidence, 0.05 * 2)
        self.assertLessEqual(abs(entry.value - 0.5), 0.05)

        # 单日封顶：即使 alpha 很大，单次变化也 ≤ 0.05
        profile2 = ProfileState("u")
        cfg = DEFAULT_CONFIG.with_overrides(alpha_long=0.5)
        apply_long_term_update(profile2, obs, day=date(2026, 1, 3), cfg=cfg)
        self.assertAlmostEqual(profile2.get("values.family").value, 0.55)

    def test_long_term_ignores_short_layer_observations(self):
        profile = ProfileState("u")
        obs = [
            DimensionObservation("u", "state.engagement", 0.9, 0.9, day=DAY, kind="state_signal"),
        ]
        changes = apply_long_term_update(profile, obs, day=date(2026, 1, 2))
        self.assertEqual(changes, {})
        self.assertEqual(profile.entries, {})

    def test_short_term_decay_update_formula(self):
        profile = ProfileState("u")
        obs1 = [DimensionObservation("u", "state.engagement", 0.8, 0.8, day=date(2026, 1, 1), kind="state_signal")]
        apply_short_term_update(profile, obs1, day=date(2026, 1, 2))
        first = profile.get("state.engagement")
        decay1 = 2 ** (-1 / 3.0)
        self.assertAlmostEqual(first.value, 0.8)
        self.assertAlmostEqual(first.confidence, 0.8 * decay1)

        obs2 = [DimensionObservation("u", "state.engagement", 0.2, 0.8, day=date(2026, 1, 2), kind="state_signal")]
        apply_short_term_update(profile, obs2, day=date(2026, 1, 3))
        second = profile.get("state.engagement")
        prior_w = 0.5 * (2 ** (-(3 - 2) / 3.0))
        w_new = 0.8 * (2 ** (-(3 - 2) / 3.0))
        expected = (prior_w * 0.8 + w_new * 0.2) / (prior_w + w_new)
        self.assertAlmostEqual(second.value, expected)
        self.assertLess(second.value, 0.8)
        self.assertGreater(second.value, 0.2)

    def test_sigmoid_and_summary_clamps(self):
        self.assertAlmostEqual(sigmoid(0.0), 0.5)
        summary = profile_summary(ProfileState("empty"), onboarding_keys=onboarding_dimension_keys())
        self.assertEqual(summary["coverage"], 0.0)
        self.assertEqual(summary["mean_confidence"], 0.0)
        self.assertEqual(summary["profile_confidence"], 0.0)


if __name__ == "__main__":
    unittest.main()
