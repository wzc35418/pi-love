"""π_u、探索配额、推荐量、排序与候选池排除。"""
import math
import unittest
from datetime import date, timedelta

from pi_love_algo.config import DEFAULT_CONFIG
from pi_love_algo.preferences import (
    PreferenceEvidence,
    STATED_SIMILARITY_NEUTRAL,
    allocate_slots,
    compute_pi_u,
    compute_pi_u_from_similarity,
    explore_ratio,
    recommendation_budget,
    stated_preference_from_similarity,
    stated_similarity_from_preference,
    user_confidence,
)
from pi_love_algo.profile import ProfileState, sigmoid
from pi_love_algo.ranking import (
    RankedItem,
    build_recommendation_plan,
    interleave_explore,
)
from pi_love_algo.scoring import (
    GATE_COOLDOWN,
    GATE_EXISTING_CHAT,
    GATE_FRIEND,
    GATE_HIDDEN,
    GateContext,
    GATE_BLOCKED,
)
from tests.helpers import lin_zhou_profiles

LIN, ZHOU = "lin", "zhou"
TODAY = date(2026, 1, 10)


class TestPiU(unittest.TestCase):
    def test_stated_preference_only_affects_prior(self):
        self.assertAlmostEqual(compute_pi_u(0.0), 0.5)
        self.assertAlmostEqual(compute_pi_u(1.0), 0.75)
        self.assertAlmostEqual(compute_pi_u(-1.0), 0.25)
        self.assertAlmostEqual(compute_pi_u(0.5), 0.625)
        # clip 在 [pi_min, pi_max]
        self.assertGreaterEqual(compute_pi_u(-1.0), DEFAULT_CONFIG.pi_min)
        self.assertLessEqual(compute_pi_u(1.0), DEFAULT_CONFIG.pi_max)

    def test_behavior_evidence_updates_pi_with_beta_posterior(self):
        ev = PreferenceEvidence(
            similar_positive=9, similar_total=10,
            complement_positive=1, complement_total=10,
        )
        self.assertEqual(ev.total, 20)
        r_sim = (9 + 1) / (10 + 1 + 1)
        r_comp = (1 + 1) / (10 + 1 + 1)
        expected = sigmoid(0.0 + 1.5 * (r_sim - r_comp))
        self.assertAlmostEqual(compute_pi_u(0.0, ev), expected)
        self.assertGreater(compute_pi_u(0.0, ev), 0.5)

        # 样本不足（< 20）时只用先验
        small = PreferenceEvidence(similar_positive=5, similar_total=5, complement_positive=0, complement_total=5)
        self.assertEqual(small.total, 10)
        self.assertAlmostEqual(compute_pi_u(0.0, small), 0.5)

        # 极端行为 + 强明示倾向：仍被 clip 在 [pi_min, pi_max]
        strong = PreferenceEvidence(similar_positive=100, similar_total=100, complement_positive=0, complement_total=100)
        self.assertLessEqual(compute_pi_u(1.0, strong), DEFAULT_CONFIG.pi_max)
        self.assertGreaterEqual(compute_pi_u(-1.0, strong), DEFAULT_CONFIG.pi_min)

    def test_invalid_evidence_rejected(self):
        with self.assertRaises(ValueError):
            PreferenceEvidence(similar_positive=3, similar_total=2)

    def test_api_stated_similarity_mapping(self):
        # API/DB matching_preference.stated_similarity：0=更想认识相近的人，0.5=中性，1=更想认识互补的人
        self.assertEqual(STATED_SIMILARITY_NEUTRAL, 0.5)
        self.assertAlmostEqual(stated_preference_from_similarity(0.0), 1.0)
        self.assertAlmostEqual(stated_preference_from_similarity(0.25), 0.5)
        self.assertAlmostEqual(stated_preference_from_similarity(0.5), 0.0)
        self.assertAlmostEqual(stated_preference_from_similarity(0.75), -0.5)
        self.assertAlmostEqual(stated_preference_from_similarity(1.0), -1.0)
        # 越界 clamp；逆映射可逆
        self.assertAlmostEqual(stated_preference_from_similarity(-1.0), 1.0)
        self.assertAlmostEqual(stated_preference_from_similarity(2.0), -1.0)
        for sim in (0.0, 0.2, 0.5, 0.8, 1.0):
            pref = stated_preference_from_similarity(sim)
            self.assertAlmostEqual(stated_similarity_from_preference(pref), sim)
        # 与内部口径等价：similarity 0 (相近) == stated_preference +1；1 (互补) == -1；0.5 == 中性
        self.assertAlmostEqual(compute_pi_u_from_similarity(0.0), compute_pi_u(1.0))
        self.assertAlmostEqual(compute_pi_u_from_similarity(0.0), 0.75)
        self.assertAlmostEqual(compute_pi_u_from_similarity(0.5), 0.5)
        self.assertAlmostEqual(compute_pi_u_from_similarity(1.0), compute_pi_u(-1.0))
        self.assertAlmostEqual(compute_pi_u_from_similarity(1.0), 0.25)


class TestExploreAndBudget(unittest.TestCase):
    def test_user_confidence_and_explore_ratio(self):
        empty = {"profile_confidence": 0.0}
        self.assertEqual(user_confidence(empty, 0), 0.0)
        self.assertAlmostEqual(explore_ratio(0.0), 0.5)
        self.assertEqual(recommendation_budget(0.0), 12)

        full = {"profile_confidence": 1.0}
        self.assertEqual(user_confidence(full, 3), 1.0)
        self.assertAlmostEqual(explore_ratio(1.0), 0.10)
        self.assertEqual(recommendation_budget(1.0), 5)

        # 只做了问卷、还没有有效会话：中间状态
        mid = user_confidence({"profile_confidence": 0.779375}, 0)
        self.assertAlmostEqual(mid, 0.6 * 0.779375)
        self.assertAlmostEqual(explore_ratio(mid), 0.5 - 0.4 * mid)
        self.assertEqual(recommendation_budget(mid), 9)

    def test_allocate_slots(self):
        self.assertEqual(allocate_slots(12, 0.5), (6, 6))
        self.assertEqual(allocate_slots(5, 0.1), (4, 1))
        self.assertEqual(allocate_slots(8, 0.3), (6, 2))
        self.assertEqual(allocate_slots(1, 0.5), (1, 0))
        self.assertEqual(allocate_slots(0, 0.5), (0, 0))
        self.assertEqual(allocate_slots(4, 0.0), (4, 0))
        for n in range(2, 13):
            for r in (0.1, 0.3, 0.5):
                e, x = allocate_slots(n, r)
                self.assertEqual(e + x, n)
                self.assertGreaterEqual(x, 1)
                self.assertLessEqual(x, n - 1)


class TestRanking(unittest.TestCase):
    def test_visibility_gate_and_pool_exclusion(self):
        profiles = lin_zhou_profiles()
        for extra in ("f", "b", "e", "h"):
            profiles[extra] = ProfileState(extra)
        ctx = GateContext(
            friends=[(LIN, "f")],
            blocks=[(LIN, "b")],
            existing_chats=[(LIN, "e")],
            hidden=[(LIN, "h")],
        )
        plan = build_recommendation_plan(
            LIN,
            [ZHOU, "f", "b", "e", "h", LIN],
            profiles,
            ctx,
            today=TODAY,
        )
        self.assertEqual([i.candidate_id for i in plan.items], [ZHOU])
        self.assertEqual(plan.items[0].mode, "exploit")
        self.assertEqual(plan.excluded["f"], (GATE_FRIEND,))
        self.assertEqual(plan.excluded["b"], (GATE_BLOCKED,))
        self.assertEqual(plan.excluded["e"], (GATE_EXISTING_CHAT,))
        self.assertEqual(plan.excluded["h"], (GATE_HIDDEN,))
        self.assertNotIn(LIN, plan.excluded)
        # 内部计划有分数（仅服务端），但 DTO 层会移除（见 test_dto_explanations）
        self.assertGreater(plan.items[0].score, 0.0)

    def test_cooldown_and_opened_bypass(self):
        profiles = lin_zhou_profiles()
        # 冷却期内：排除
        plan = build_recommendation_plan(
            LIN, [ZHOU], profiles, GateContext(),
            today=TODAY,
            last_exposed_day={ZHOU: TODAY - timedelta(days=2)},
        )
        self.assertEqual(plan.items, ())
        self.assertEqual(plan.excluded[ZHOU], (GATE_COOLDOWN,))
        # 超过冷却期：允许
        plan2 = build_recommendation_plan(
            LIN, [ZHOU], profiles, GateContext(),
            today=TODAY,
            last_exposed_day={ZHOU: TODAY - timedelta(days=7)},
        )
        self.assertEqual([i.candidate_id for i in plan2.items], [ZHOU])
        # 对方已打开会话 / 加好友：绕过冷却（用于策略校验；可见性 gate 会另行处理）
        profiles2 = dict(profiles)
        profiles2.pop(ZHOU)
        profiles2[ZHOU] = profiles[ZHOU]
        plan3 = build_recommendation_plan(
            LIN, [ZHOU], profiles2, GateContext(),
            today=TODAY,
            last_exposed_day={ZHOU: TODAY - timedelta(days=1)},
            opened_candidates=[ZHOU],
        )
        self.assertEqual([i.candidate_id for i in plan3.items], [ZHOU])

    def test_explore_pool_prefers_uncertain_and_underexposed(self):
        viewer = "v"
        profiles = {viewer: ProfileState(viewer)}
        candidates = []
        for i in range(14):
            cid = "c%02d" % i
            candidates.append(cid)
            profiles[cid] = ProfileState(cid)
        exposure_counts = {
            "c06": 5, "c07": 4, "c08": 3, "c09": 2, "c10": 1,
            "c11": 0, "c12": 0, "c13": 0,
        }
        plan = build_recommendation_plan(
            viewer,
            candidates,
            profiles,
            GateContext(),
            today=TODAY,
            exposure_counts=exposure_counts,
        )
        # 空画像：user_conf=0 -> budget=12, explore_ratio=0.5 -> exploit 6 / explore 6
        self.assertEqual(plan.requested_n, 12)
        self.assertAlmostEqual(plan.explore_ratio, 0.5)
        self.assertEqual(len(plan.items), 12)
        self.assertEqual(plan.exploit_slots, 6)
        self.assertEqual(plan.explore_slots, 6)
        exploit_ids = [i.candidate_id for i in plan.items if i.mode == "exploit"]
        explore_ids = [i.candidate_id for i in plan.items if i.mode == "explore"]
        self.assertEqual(exploit_ids, ["c00", "c01", "c02", "c03", "c04", "c05"])
        # 剩余 8 个里按 (画像置信度, 曝光次数, id) 选 6 个：曝光最少的 c11,c12,c13,c10,c09,c08
        self.assertEqual(sorted(explore_ids), ["c08", "c09", "c10", "c11", "c12", "c13"])
        self.assertNotIn("c06", explore_ids)
        self.assertNotIn("c07", explore_ids)
        # 探索名额穿插而非全部堆在末尾
        first_explore_pos = min(idx for idx, item in enumerate(plan.items) if item.mode == "explore")
        self.assertLess(first_explore_pos, 6)

    def test_pi_mixing_in_plan_order(self):
        profiles = lin_zhou_profiles()
        # 较高 π（更偏相近）时 lin 的 S 高于低 π；单个候选时预算不受影响
        high = build_recommendation_plan(LIN, [ZHOU], profiles, GateContext(), today=TODAY, stated_preference=1.0)
        low = build_recommendation_plan(LIN, [ZHOU], profiles, GateContext(), today=TODAY, stated_preference=-1.0)
        self.assertGreater(high.items[0].pi, low.items[0].pi)
        self.assertGreater(high.items[0].score, low.items[0].score)
        self.assertAlmostEqual(high.items[0].pi, 0.75)
        self.assertAlmostEqual(low.items[0].pi, 0.25)

    def test_api_stated_similarity_in_plan(self):
        profiles = lin_zhou_profiles()
        # API matching_preference.stated_similarity：0=相近、0.5=中性、1=互补
        similar = build_recommendation_plan(
            LIN, [ZHOU], profiles, GateContext(), today=TODAY, stated_similarity=0.0
        )
        neutral = build_recommendation_plan(
            LIN, [ZHOU], profiles, GateContext(), today=TODAY, stated_similarity=0.5
        )
        complement = build_recommendation_plan(
            LIN, [ZHOU], profiles, GateContext(), today=TODAY, stated_similarity=1.0
        )
        self.assertAlmostEqual(similar.items[0].pi, 0.75)
        self.assertAlmostEqual(neutral.items[0].pi, 0.5)
        self.assertAlmostEqual(complement.items[0].pi, 0.25)
        self.assertGreater(similar.items[0].score, neutral.items[0].score)
        self.assertGreater(neutral.items[0].score, complement.items[0].score)
        # 与内部口径等价：stated_similarity=0.0 等价于 stated_preference=+1.0（更想认识相近的人）
        internal = build_recommendation_plan(
            LIN, [ZHOU], profiles, GateContext(), today=TODAY, stated_preference=1.0
        )
        self.assertAlmostEqual(similar.items[0].score, internal.items[0].score)
        # 两者同时提供时 API 口径（stated_similarity）优先
        override = build_recommendation_plan(
            LIN, [ZHOU], profiles, GateContext(), today=TODAY,
            stated_preference=1.0, stated_similarity=1.0,
        )
        self.assertAlmostEqual(override.items[0].pi, 0.25)

    def test_interleave_keeps_relative_orders(self):
        def item(cid, mode):
            return RankedItem(candidate_id=cid, mode=mode, score=0.0, c=0.0, k=0.0, pi=0.5)

        exploits = [item("e%d" % i, "exploit") for i in range(6)]
        explores = [item("x%d" % i, "explore") for i in range(2)]
        out = interleave_explore(exploits, explores, 8)
        self.assertEqual(len(out), 8)
        self.assertEqual([i.candidate_id for i in out if i.mode == "exploit"], [i.candidate_id for i in exploits])
        self.assertEqual([i.candidate_id for i in out if i.mode == "explore"], [i.candidate_id for i in explores])
        explore_positions = [idx for idx, i in enumerate(out) if i.mode == "explore"]
        self.assertNotEqual(explore_positions, [6, 7])
        self.assertEqual(interleave_explore(exploits[:2], [], 2), exploits[:2])


if __name__ == "__main__":
    unittest.main()
