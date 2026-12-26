"""推荐理由 / 话题模板 / 公开 DTO：无分数、无答案、无敏感内容。"""
import json
import unittest
from datetime import date

from pi_love_algo.dto import (
    DtoLeakError,
    PublicUser,
    assert_public_dto_clean,
    find_forbidden_fields,
    public_json,
    public_line,
    public_tags,
    recommendation_detail_dto,
    recommendation_list_dto,
)
from pi_love_algo.explanations import (
    REASON_LABEL_COMMON,
    REASON_LABEL_COMPLEMENT,
    REASON_LABELS,
    build_reasons,
    public_reasons,
)
from pi_love_algo.profile import ProfileState
from pi_love_algo.questions import onboarding_dimension_keys
from pi_love_algo.ranking import build_recommendation_plan
from pi_love_algo.scoring import GateContext
from pi_love_algo.text_safety import (
    UnsafePublicTextError,
    ensure_safe_public_text,
    public_text_problems,
)
from pi_love_algo.topics import suggest_topics
from tests.helpers import lin_zhou_profiles
from tests.test_scoring import conflict_profiles, mild_value_diff_profiles

LIN, ZHOU = "lin", "zhou"
TODAY = date(2026, 1, 10)
PUBLIC_USERS = {
    "lin": PublicUser("林一", "avatar://lin"),
    "zhou": PublicUser("周一", "avatar://zhou"),
    "u": PublicUser("用户甲", ""),
    "v": PublicUser("用户乙", ""),
}


class TestPublicSummary(unittest.TestCase):
    def test_public_tags_are_safe_and_3_to_5(self):
        profiles = lin_zhou_profiles()
        lin_tags = public_tags(profiles[LIN])
        zhou_tags = public_tags(profiles[ZHOU])
        self.assertGreaterEqual(len(lin_tags), 3)
        self.assertLessEqual(len(lin_tags), 5)
        self.assertGreaterEqual(len(zhou_tags), 3)
        self.assertLessEqual(len(zhou_tags), 5)
        for tag in lin_tags + zhou_tags:
            ensure_safe_public_text(tag)
        self.assertIn("阅读", lin_tags)
        self.assertIn("户外", lin_tags)
        self.assertIn("音乐", lin_tags)
        self.assertIn("烹饪", zhou_tags)
        self.assertIn("影视", zhou_tags)
        # 摘要不出现价值观 / 性格类型 / 分数等
        for tag in lin_tags + zhou_tags:
            self.assertNotIn("家人", tag)
            self.assertNotIn("性格", tag)
            self.assertNotIn("信仰", tag)

    def test_public_line_is_safe_and_not_an_answer(self):
        profiles = lin_zhou_profiles()
        line = public_line(public_tags(profiles[LIN]))
        ensure_safe_public_text(line)
        self.assertNotIn("分数", line)
        self.assertFalse(any(ch.isdigit() for ch in line))
        empty_line = public_line([])
        ensure_safe_public_text(empty_line)

    def test_public_text_safety_guard(self):
        self.assertTrue(public_text_problems("你们的匹配分数是 87 分"))
        self.assertTrue(public_text_problems("我觉得你们不合适"))
        self.assertTrue(public_text_problems("TA 是一个内向的人"))
        self.assertTrue(public_text_problems("聊聊健康问题"))
        with self.assertRaises(UnsafePublicTextError):
            ensure_safe_public_text("匹配度 90%")


class TestReasons(unittest.TestCase):
    def test_fixture_pair_reasons_structure_and_safety(self):
        profiles = lin_zhou_profiles()
        reasons = build_reasons(LIN, ZHOU, profiles, GateContext())
        public = [r.to_public() for r in reasons]
        types = [r["type"] for r in public]
        self.assertGreaterEqual(len(public), 1)
        self.assertLessEqual(len(public), 3)
        self.assertLessEqual(types.count("common"), 2)
        self.assertLessEqual(types.count("complement"), 1)
        self.assertEqual(types.count("complement"), 1)  # 该样例对通过底线且 C_V >= τ_compat
        self.assertEqual(types[-1], "complement")        # 共同点在前，互补点在后
        for item in public:
            self.assertEqual(set(item.keys()), {"type", "label", "text"})
            # R2：label 是分类展示标签（与 type 对应），不是单个维度名
            self.assertEqual(item["label"], REASON_LABELS[item["type"]])
            self.assertIn(item["label"], {"可能的共同点", "可能的互补点"})
            self.assertEqual(item["label"], REASON_LABEL_COMMON if item["type"] == "common" else REASON_LABEL_COMPLEMENT)
            self.assertFalse(any(ch.isdigit() for ch in item["text"]))
            self.assertFalse(any(ch.isdigit() for ch in item["label"]))
            ensure_safe_public_text(item["label"])
            ensure_safe_public_text(item["text"])
            self.assertNotIn("算法", item["text"])
            self.assertNotIn("系统", item["text"])
            self.assertNotIn("分数", item["text"])
            self.assertNotIn("%", item["text"])
        # 维度短名只出现在 text 中；公共 label 不承载维度名
        self.assertEqual(public[0]["text"], "你们都喜欢音乐，可以从这里聊起。")
        self.assertEqual(public[0]["label"], "可能的共同点")
        self.assertEqual(public[1]["label"], "可能的共同点")
        self.assertEqual(public[2]["label"], "可能的互补点")
        self.assertIn("烹饪", public[2]["text"])
        self.assertNotIn("音乐", public[0]["label"])
        self.assertNotIn("烹饪", public[2]["label"])
        # 互补只能是「可能的互补点」口吻
        complement_text = public[-1]["text"]
        self.assertTrue(("也许" in complement_text) or ("可以" in complement_text))
        self.assertNotIn("一定互补", complement_text)
        self.assertNotIn("算法认定", complement_text)

    def test_public_reason_label_is_classification_not_dimension(self):
        profiles = lin_zhou_profiles()
        reasons = build_reasons(LIN, ZHOU, profiles, GateContext())
        public = public_reasons(LIN, ZHOU, profiles, GateContext())
        self.assertEqual(len(public), len(reasons))
        self.assertTrue(reasons)
        for internal, item in zip(reasons, public):
            self.assertEqual(set(item.keys()), {"type", "label", "text"})
            self.assertEqual(item["label"], internal.label)
            self.assertEqual(item["label"], REASON_LABELS[internal.type])
            # 内部维度短名仍保留用于事实核查 / 调试，但不进入公开 dict，只出现在 text
            self.assertTrue(internal.dimension_key)
            self.assertTrue(internal.dimension_label)
            self.assertIn(internal.dimension_label, item["text"])
            self.assertNotEqual(item["label"], internal.dimension_label)
            self.assertNotIn("dimension_key", item)
            self.assertNotIn("dimension_label", item)
        self.assertEqual(
            [r["label"] for r in public],
            ["可能的共同点", "可能的共同点", "可能的互补点"],
        )
        self.assertEqual(public[2]["type"], "complement")
        self.assertIn("烹饪", public[2]["text"])


    def test_blocked_pair_has_no_reasons(self):
        profiles = lin_zhou_profiles()
        ctx = GateContext(blocks=[(LIN, ZHOU)])
        self.assertEqual(build_reasons(LIN, ZHOU, profiles, ctx), [])

    def test_value_conflict_pair_has_no_reasons(self):
        profiles = conflict_profiles()
        reasons = build_reasons("u", "v", profiles, GateContext())
        self.assertEqual(reasons, [])

    def test_complement_reason_absent_below_compat_threshold(self):
        profiles = mild_value_diff_profiles()
        reasons = build_reasons("u", "v", profiles, GateContext())
        self.assertFalse(any(r.type == "complement" for r in reasons))
        # 没有共同点证据时降级为不显示理由（不编造）
        self.assertEqual(reasons, [])

    def test_common_reason_fact_check_requires_evidence(self):
        profiles = lin_zhou_profiles()
        # 把共同兴趣与价值观证据去掉后，共同点理由也应减少
        minimal = {LIN: ProfileState(LIN), ZHOU: ProfileState(ZHOU)}
        self.assertEqual(build_reasons(LIN, ZHOU, minimal, GateContext()), [])


class TestRecommendationDTO(unittest.TestCase):
    def _plan(self, profiles):
        return build_recommendation_plan(
            LIN, [ZHOU], profiles, GateContext(), today=TODAY
        )

    def test_list_dto_has_no_score_or_answer(self):
        profiles = lin_zhou_profiles()
        plan = self._plan(profiles)
        dto = recommendation_list_dto(plan, profiles, PUBLIC_USERS)
        self.assertEqual(find_forbidden_fields(dto), ())
        self.assertEqual(list(dto.keys()), ["items"])
        item = dto["items"][0]
        self.assertEqual(set(item.keys()), {"candidate_id", "display_name", "avatar_url", "profile_summary"})
        self.assertEqual(item["candidate_id"], ZHOU)
        self.assertEqual(item["display_name"], "周一")
        self.assertEqual(item["avatar_url"], "avatar://zhou")
        self.assertEqual(set(item["profile_summary"].keys()), {"public_tags", "public_line"})
        self.assertGreaterEqual(len(item["profile_summary"]["public_tags"]), 3)
        text = public_json(dto)
        for forbidden in ("score", "answer", "confidence", "order_key", "a7", "l7", "rank"):
            self.assertNotIn(forbidden, text.lower())
        self.assertNotIn("Q01", text)
        self.assertNotIn("values.family", text)

    def test_detail_dto_reasons_and_no_leak(self):
        profiles = lin_zhou_profiles()
        dto = recommendation_detail_dto(LIN, ZHOU, profiles, GateContext(), PUBLIC_USERS)
        self.assertEqual(find_forbidden_fields(dto), ())
        self.assertEqual(
            set(dto.keys()),
            {"candidate_id", "display_name", "avatar_url", "profile_summary", "reasons"},
        )
        self.assertTrue(1 <= len(dto["reasons"]) <= 3)
        for reason in dto["reasons"]:
            self.assertEqual(set(reason.keys()), {"type", "label", "text"})
            self.assertIn(reason["type"], {"common", "complement"})
            self.assertEqual(
                reason["label"],
                "可能的共同点" if reason["type"] == "common" else "可能的互补点",
            )
            self.assertNotIn(reason["label"], {"音乐", "成长与自我实现", "烹饪", "阅读"})
            self.assertFalse(any(ch.isdigit() for ch in reason["text"]))
        text = public_json(dto)
        # 公开 JSON 中 labels 只用分类展示标签，且不新增维度展示名字段
        self.assertIn('"label": "可能的共同点"', text)
        self.assertIn('"label": "可能的互补点"', text)
        self.assertNotIn('"label": "音乐"', text)
        self.assertNotIn("dimension_key", text)
        self.assertNotIn("dimension_label", text)
        self.assertNotIn('"score"', text)
        self.assertNotIn("answer", text.lower())
        self.assertNotIn("confidence", text.lower())
        # 详情里不出现问卷答案编号 / 维度内部 key / 分数百分比
        self.assertNotIn("Q01", text)
        self.assertNotIn("values.family", text)
        self.assertNotIn("%", text)

    def test_detail_dto_blocked_pair_has_empty_reasons(self):
        profiles = lin_zhou_profiles()
        dto = recommendation_detail_dto(
            LIN, ZHOU, profiles, GateContext(blocks=[(LIN, ZHOU)]), PUBLIC_USERS
        )
        self.assertEqual(dto["reasons"], [])
        self.assertEqual(find_forbidden_fields(dto), ())
        self.assertNotIn("score", public_json(dto).lower())

    def test_summary_tags_do_not_include_sensitive_facets(self):
        profiles = lin_zhou_profiles()
        dto = recommendation_detail_dto(LIN, ZHOU, profiles, GateContext(), PUBLIC_USERS)
        tags = dto["profile_summary"]["public_tags"]
        for forbidden in ("信仰", "宗教", "性格", "分数", "匹配"):
            for tag in tags:
                self.assertNotIn(forbidden, tag)
        ensure_safe_public_text(dto["profile_summary"]["public_line"])


class TestTopics(unittest.TestCase):
    def test_topics_use_shared_interest_and_filter_unsafe_recent(self):
        profiles = lin_zhou_profiles()
        topics = suggest_topics(
            profiles[LIN],
            profiles[ZHOU],
            recent_topics=["健康问题", "你们匹配分多高", "最近在读的书"],
        )
        self.assertGreaterEqual(len(topics), 2)
        self.assertLessEqual(len(topics), 3)
        for topic in topics:
            ensure_safe_public_text(topic)
            self.assertFalse(any(ch.isdigit() for ch in topic))
        joined = "\n".join(topics)
        self.assertIn("音乐", topics[0])  # 共享兴趣优先
        self.assertIn("最近在读的书", joined)
        self.assertIn("接着上次聊到", joined)
        self.assertNotIn("健康", joined)
        self.assertNotIn("匹配分", joined)

    def test_topics_fallback_when_no_profile_evidence(self):
        topics = suggest_topics(ProfileState("a"), ProfileState("b"))
        self.assertEqual(len(topics), 3)
        for topic in topics:
            ensure_safe_public_text(topic)
        self.assertEqual(len(set(topics)), 3)

    def test_topics_ignore_only_unsafe_recent_topics(self):
        profiles = lin_zhou_profiles()
        topics = suggest_topics(
            profiles[LIN],
            profiles[ZHOU],
            recent_topics=["聊聊健康问题", "你们的分数", "A" * 100],
        )
        joined = "\n".join(topics)
        self.assertNotIn("健康", joined)
        self.assertNotIn("分数", joined)
        self.assertGreaterEqual(len(topics), 2)


class TestSanitizer(unittest.TestCase):
    def test_find_forbidden_fields_nested(self):
        bad = {
            "items": [
                {"candidate_id": "x", "match_score": 0.9, "nested": {"a7": 0.5, "confidence": 0.7}},
                {"answers": ["Q01"]},
            ]
        }
        found = find_forbidden_fields(bad)
        self.assertIn("items[0].match_score", found)
        self.assertIn("items[0].nested.a7", found)
        self.assertIn("items[0].nested.confidence", found)
        self.assertIn("items[1].answers", found)
        with self.assertRaises(DtoLeakError):
            assert_public_dto_clean(bad)

    def test_clean_dto_passes(self):
        self.assertEqual(find_forbidden_fields({"items": [{"candidate_id": "x", "profile_summary": {"public_tags": []}}]}), ())
        profiles = lin_zhou_profiles()
        dto = recommendation_list_dto(
            build_recommendation_plan(LIN, [ZHOU], profiles, GateContext(), today=TODAY),
            profiles,
            PUBLIC_USERS,
        )
        # JSON 文本中不出现禁出字段名
        dumped = json.dumps(dto, ensure_ascii=False)
        for token in ('"score"', '"answer"', '"confidence"', '"order_key"', '"a7"', '"l7"'):
            self.assertNotIn(token, dumped)


if __name__ == "__main__":
    unittest.main()
