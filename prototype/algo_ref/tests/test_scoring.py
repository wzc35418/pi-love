"""三层评分：底线 gate 一票否决、价值观冲突不可被互补抵消、契合门槛、π 混合。"""
import unittest
from datetime import date

from pi_love_algo.dimensions import REGISTRY
from pi_love_algo.explanations import build_reasons
from pi_love_algo.profile import ProfileEntry, ProfileState
from pi_love_algo.scoring import (
    GATE_BLOCKED,
    GATE_BOUNDARY_CONFLICT,
    GATE_EXISTING_CHAT,
    GATE_EXPECTATION_CONFLICT,
    GATE_FRIEND,
    GATE_HIDDEN,
    GATE_REPORTED,
    GATE_SAFETY_RESTRICTED,
    GATE_SEVERE_CONFLICT,
    GATE_VALUE_REDLINE,
    GateContext,
    check_gate,
    compatibility,
    complementarity,
    score_pair,
    value_redline_dimensions,
)
from tests.helpers import lin_zhou_profiles

LIN, ZHOU = "lin", "zhou"
DAY = date(2026, 1, 1)


def make_profile(uid, values=None, interests=None):
    profile = ProfileState(uid)
    for key, val in (values or {}).items():
        if isinstance(val, tuple):
            v, c = val
        else:
            v, c = val, 0.7
        profile.entries[key] = ProfileEntry(value=v, confidence=c, n_obs=1, days={DAY}, updated_day=DAY)
    for key, val in (interests or {}).items():
        if isinstance(val, tuple):
            v, c = val
        else:
            v, c = val, 0.7
        profile.entries[key] = ProfileEntry(value=v, confidence=c, n_obs=1, days={DAY}, updated_day=DAY)
    return profile


def conflict_profiles():
    """价值观红线冲突 + 强互补兴趣：互补分原始值为正，但必须被 gate 否决。"""
    u = make_profile(
        "u",
        {
            "values.family": (1.0, 0.8),
            "values.growth": (0.75, 0.7),
            "values.freedom": (0.8, 0.7),
            "values.security": (0.2, 0.7),
        },
        {
            "interests.reading": (1.0, 0.7),
            "interests.outdoors": (1.0, 0.7),
            "interests.travel": (1.0, 0.7),
        },
    )
    v = make_profile(
        "v",
        {
            "values.family": (0.05, 0.8),
            "values.growth": (0.75, 0.7),
            "values.freedom": (0.8, 0.7),
            "values.security": (0.2, 0.7),
        },
        {
            "interests.reading": (0.0, 0.45),
            "interests.outdoors": (0.0, 0.45),
            "interests.travel": (0.0, 0.45),
        },
    )
    return {"u": u, "v": v}


def mild_value_diff_profiles():
    """价值观中等差异（通过底线，但 C_V < τ_compat）+ 强互补兴趣。"""
    u = make_profile(
        "u",
        {
            "values.family": (0.75, 0.7),
            "values.growth": (0.75, 0.7),
            "values.freedom": (0.75, 0.7),
            "values.security": (0.75, 0.7),
        },
        {"interests.reading": (1.0, 0.7), "interests.outdoors": (1.0, 0.7), "interests.travel": (1.0, 0.7)},
    )
    v = make_profile(
        "v",
        {
            "values.family": (0.25, 0.7),
            "values.growth": (0.25, 0.7),
            "values.freedom": (0.25, 0.7),
            "values.security": (0.25, 0.7),
        },
        {"interests.reading": (0.0, 0.45), "interests.outdoors": (0.0, 0.45), "interests.travel": (0.0, 0.45)},
    )
    return {"u": u, "v": v}


class TestGateVeto(unittest.TestCase):
    def test_fixture_pair_scores_are_bounded_and_expected(self):
        profiles = lin_zhou_profiles()
        compat = compatibility(profiles[LIN], profiles[ZHOU])
        self.assertAlmostEqual(compat.c_raw, 0.612397, places=5)
        self.assertAlmostEqual(compat.c_values, 0.637985, places=5)
        self.assertAlmostEqual(compat.c_traits, 0.385147, places=5)
        comp = complementarity(profiles[LIN], profiles[ZHOU])
        self.assertAlmostEqual(comp.k_raw, 0.254653, places=5)
        score = score_pair(LIN, ZHOU, profiles, GateContext(), pi_u=0.5)
        self.assertTrue(score.gate.passed)
        self.assertGreaterEqual(score.s, 0.0)
        self.assertLessEqual(score.s, 1.0)
        self.assertAlmostEqual(score.c, compat.c_raw)
        self.assertAlmostEqual(score.k, comp.k_raw)
        self.assertAlmostEqual(score.s, 0.5 * compat.c_raw + 0.5 * comp.k_raw)

    def test_each_safety_gate_reason_vetoes_and_zeroes_complement(self):
        profiles = lin_zhou_profiles()
        cases = [
            ("blocked", GateContext(blocks=[(LIN, ZHOU)]), GATE_BLOCKED),
            ("reported-reversed-pair", GateContext(reports=[(ZHOU, LIN)]), GATE_REPORTED),
            ("safety-restricted", GateContext(safety_restricted=[ZHOU]), GATE_SAFETY_RESTRICTED),
            ("severe-conflict", GateContext(severe_conflict=[(LIN, ZHOU)]), GATE_SEVERE_CONFLICT),
            ("boundary-conflict", GateContext(boundary_conflicts=[(ZHOU, LIN)]), GATE_BOUNDARY_CONFLICT),
            (
                "expectation-hard-conflict",
                GateContext(expectations={LIN: "friend_only", ZHOU: "romance_only"}),
                GATE_EXPECTATION_CONFLICT,
            ),
        ]
        for name, ctx, reason in cases:
            with self.subTest(case=name):
                score = score_pair(LIN, ZHOU, profiles, ctx, pi_u=0.5)
                self.assertFalse(score.gate.passed)
                self.assertIn(reason, score.gate.reasons)
                self.assertEqual(score.s, 0.0)
                self.assertEqual(score.k, 0.0)
                self.assertEqual(score.c, 0.0)
                # 原始互补分与契合分存在，但被底线一票否决——互补不能抵消底线
                self.assertGreater(score.k_raw, 0.0)
                self.assertGreater(score.c_raw, 0.0)

    def test_visibility_exclusions_only_in_recommendation_pool(self):
        profiles = lin_zhou_profiles()
        ctx = GateContext(
            friends=[(ZHOU, LIN)],
            existing_chats=[(LIN, ZHOU)],
            hidden=[(LIN, ZHOU)],
        )
        with_vis = score_pair(LIN, ZHOU, profiles, ctx, pi_u=0.5, include_visibility=True)
        self.assertFalse(with_vis.gate.passed)
        self.assertIn(GATE_FRIEND, with_vis.gate.reasons)
        self.assertIn(GATE_EXISTING_CHAT, with_vis.gate.reasons)
        self.assertIn(GATE_HIDDEN, with_vis.gate.reasons)
        self.assertEqual(with_vis.s, 0.0)

        without_vis = score_pair(LIN, ZHOU, profiles, ctx, pi_u=0.5, include_visibility=False)
        self.assertTrue(without_vis.gate.passed)
        self.assertGreater(without_vis.s, 0.0)

    def test_hidden_is_directed(self):
        profiles = lin_zhou_profiles()
        # 对方隐藏了我：只影响对方的推荐视图，不应把我对他的推荐排除
        ctx = GateContext(hidden=[(ZHOU, LIN)])
        score = score_pair(LIN, ZHOU, profiles, ctx, pi_u=0.5, include_visibility=True)
        self.assertTrue(score.gate.passed)
        score_other = score_pair(ZHOU, LIN, profiles, ctx, pi_u=0.5, include_visibility=True)
        self.assertFalse(score_other.gate.passed)
        self.assertIn(GATE_HIDDEN, score_other.gate.reasons)

    def test_expectation_open_is_never_hard(self):
        # API/DB 命名：open / friend_only / romance_only（0 个 hard 或含 open 永不冲突）
        from pi_love_algo.scoring import (
            EXPECTATION_FRIEND_ONLY,
            EXPECTATION_MODES,
            EXPECTATION_OPEN,
            EXPECTATION_ROMANCE_ONLY,
        )

        self.assertEqual(EXPECTATION_MODES, ("open", "friend_only", "romance_only"))
        self.assertEqual(EXPECTATION_OPEN, "open")
        self.assertEqual(EXPECTATION_FRIEND_ONLY, "friend_only")
        self.assertEqual(EXPECTATION_ROMANCE_ONLY, "romance_only")

        profiles = lin_zhou_profiles()
        cases_open = [
            {},
            {LIN: "open", ZHOU: "open"},
            {LIN: "friend_only", ZHOU: "open"},
            {LIN: "open", ZHOU: "romance_only"},
            {LIN: "friend_only", ZHOU: "friend_only"},
            {LIN: "romance_only", ZHOU: "romance_only"},
            {LIN: "open", ZHOU: "unknown_mode"},  # 未知模式按 open 处理（非硬条件，避免脏数据误杀）
        ]
        for expectations in cases_open:
            with self.subTest(expectations=expectations):
                ctx = GateContext(expectations=expectations)
                self.assertTrue(score_pair(LIN, ZHOU, profiles, ctx, pi_u=0.5).gate.passed)

        # friend_only 与 romance_only（无论方向）都硬冲突
        for expectations in (
            {LIN: "friend_only", ZHOU: "romance_only"},
            {LIN: "romance_only", ZHOU: "friend_only"},
        ):
            with self.subTest(hard=expectations):
                ctx = GateContext(expectations=expectations)
                score = score_pair(LIN, ZHOU, profiles, ctx, pi_u=0.5)
                self.assertFalse(score.gate.passed)
                self.assertIn(GATE_EXPECTATION_CONFLICT, score.gate.reasons)
                self.assertEqual(score.s, 0.0)


class TestValueConflictNotOffset(unittest.TestCase):
    def test_value_redline_cannot_be_offset_by_huge_complement(self):
        profiles = conflict_profiles()
        red = value_redline_dimensions("u", "v", profiles)
        self.assertEqual(red, ("values.family",))
        score = score_pair("u", "v", profiles, GateContext(), pi_u=0.3)
        self.assertFalse(score.gate.passed)
        self.assertTrue(score.gate.has_prefix(GATE_VALUE_REDLINE))
        self.assertIn("value_redline:values.family", score.gate.reasons)
        # 兴趣差异非常大 -> 原始互补分 K_raw > 0；但最终 K=0、C=0、S=0
        self.assertGreater(score.k_raw, 0.2)
        self.assertEqual(score.k, 0.0)
        self.assertEqual(score.c, 0.0)
        self.assertEqual(score.s, 0.0)
        # 底线下不生成任何理由（更不会出现互补理由）
        self.assertEqual(build_reasons("u", "v", profiles, GateContext()), [])

    def test_redline_requires_sufficient_confidence(self):
        profiles = {
            "u": make_profile("u", {"values.family": (1.0, 0.8), "values.growth": (0.6, 0.7)}),
            "v": make_profile("v", {"values.family": (0.0, 0.3), "values.growth": (0.6, 0.7)}),
        }
        self.assertEqual(value_redline_dimensions("u", "v", profiles), ())
        score = score_pair("u", "v", profiles, GateContext(), pi_u=0.5)
        self.assertTrue(score.gate.passed)

    def test_complement_is_zero_below_basic_compatibility(self):
        profiles = mild_value_diff_profiles()
        compat = compatibility(profiles["u"], profiles["v"])
        self.assertLess(compat.c_values, 0.55)
        comp = complementarity(profiles["u"], profiles["v"])
        self.assertGreater(comp.k_raw, 0.2)
        score = score_pair("u", "v", profiles, GateContext(), pi_u=0.5)
        self.assertTrue(score.gate.passed)
        self.assertGreater(score.k_raw, 0.2)
        self.assertEqual(score.k, 0.0)  # 基本契合门槛未过：差异不算互补
        self.assertAlmostEqual(score.s, 0.5 * score.c)
        # 不展示互补理由（也没有共同点证据 -> 空理由，降级为泛化文案 / 不显示）
        reasons = build_reasons("u", "v", profiles, GateContext())
        self.assertFalse(any(r.type == "complement" for r in reasons))

    def test_missing_dimensions_are_unknown_not_zero(self):
        profiles = {
            "u": make_profile("u", {"values.family": (0.9, 0.7)}, {"traits.ne": (0.8, 0.6)}),
            "v": make_profile("v", {"values.growth": (0.1, 0.7)}, {"traits.ne": (0.8, 0.6)}),
        }
        compat = compatibility(profiles["u"], profiles["v"])
        # 只有 traits.ne 双方都有：support_values=0 -> C_V=0；C 只由 traits 组成
        self.assertEqual(compat.support_values, 0.0)
        self.assertEqual(compat.c_values, 0.0)
        self.assertGreater(compat.c_raw, 0.0)
        self.assertGreaterEqual(compat.c_raw, 0.0)
        score = score_pair("u", "v", profiles, GateContext(), pi_u=0.8)
        self.assertTrue(score.gate.passed)
        self.assertEqual(score.k, 0.0)  # C_V=0 < τ
        self.assertAlmostEqual(score.s, 0.8 * score.c)

    def test_pi_mixing_monotonic_in_fixture(self):
        profiles = lin_zhou_profiles()
        scores = {}
        for pi in (0.25, 0.5, 0.75, 1.0, 0.0):
            sc = score_pair(LIN, ZHOU, profiles, GateContext(), pi_u=pi)
            scores[pi] = sc
            self.assertAlmostEqual(sc.s, pi * sc.c + (1 - pi) * sc.k)
        # 契合分高于互补分，所以 π 越大 S 越高
        self.assertGreater(scores[1.0].s, scores[0.5].s)
        self.assertGreater(scores[0.5].s, scores[0.0].s)
        self.assertAlmostEqual(scores[1.0].s, scores[1.0].c)
        self.assertAlmostEqual(scores[0.0].s, scores[0.0].k)

    def test_check_gate_direct(self):
        profiles = conflict_profiles()
        res = check_gate("u", "v", profiles, GateContext(blocks=[("u", "v")]))
        self.assertFalse(res.passed)
        self.assertIn(GATE_BLOCKED, res.reasons)
        self.assertIn("value_redline:values.family", res.reasons)
        res2 = check_gate("u", "v", profiles, GateContext())
        self.assertFalse(res2.passed)


if __name__ == "__main__":
    unittest.main()
