"""红线集成测试（对应 AUTOMATION.md 第 3 节 / task-3 验收项）。

每条红线在各自的单元测试文件里也有更细的测试；这里用端到端组合再确认一次：
1. 无分数 / 无答案：推荐列表、详情、会话列表、理由、话题全部对外输出干净；
2. 同意门控：单方同意不进结算；双方同意才处理；
3. 撤回语义：不新增 / 不更新、已有派生保留、动态冻结；重新同意只处理新消息；
4. 淡化范围与下限：只作用于会话卡片；有存在感 / 透明度地板；不自动消失；好友置顶不淡化；
5. 底线优先：价值观冲突 / 屏蔽举报 / 关系预期硬冲突一票否决，不能被互补分抵消；
6. 第三方 LLM：只做结构化抽取（schema 校验），派生层不保存聊天原文。
"""
import dataclasses
import json
import unittest
from datetime import date, datetime, timedelta

from pi_love_algo.consent import ConsentRecord, granted_record, revoked_record
from pi_love_algo.config import DEFAULT_CONFIG
from pi_love_algo.daily_signals import Message
from pi_love_algo.dynamics import compute_presence, opacity_from_presence
from pi_love_algo.dto import (
    ConversationCardInput,
    PublicUser,
    conversation_list_dto,
    find_forbidden_fields,
    public_json,
    recommendation_detail_dto,
    recommendation_list_dto,
)
from pi_love_algo.profile import ProfileState
from pi_love_algo.ranking import build_recommendation_plan
from pi_love_algo.scoring import GateContext, score_pair
from pi_love_algo.settlement import ConversationSnapshot, DailyFeature, SettlementEngine
from pi_love_algo.text_safety import ensure_safe_public_text
from tests.helpers import (
    at,
    both_granted,
    extraction,
    lin_zhou_profiles,
    load_fixture,
    make_messages,
    observation,
)
from tests.test_scoring import conflict_profiles

LIN, ZHOU, KAI = "lin", "zhou", "kai"
T = date(2026, 1, 10)
SINCE = datetime(2026, 1, 2, 12, 0)
USERS = {
    LIN: PublicUser("林一", "avatar://lin"),
    ZHOU: PublicUser("周一", "avatar://zhou"),
    KAI: PublicUser("凯", "avatar://kai"),
}


def _extraction_day(day: date, sender_id: str = LIN):
    mids = ["msg_%s_1" % day.strftime("%m%d")]
    return extraction(
        observations=[
            observation(sender_id, "state.engagement", 0.72, 0.7, mids, "state_signal"),
        ],
        engagement=0.78,
        emotional_tone=0.3,
        conflict_risk=0.05,
        topics=["最近在读的书"],
    )


class TestFullFlowRedlines(unittest.TestCase):
    def setUp(self):
        self.profiles = lin_zhou_profiles()
        # 用一个与 zhou 画像相同、但独立的用户 kai 作为推荐候选（zhou 已与 lin 有会话）
        zhou = self.profiles[ZHOU]
        self.profiles[KAI] = ProfileState(
            KAI, {k: v.clone() for k, v in zhou.entries.items()}
        )
        self.ctx = GateContext(existing_chats=[(LIN, ZHOU)])
        d5, d9 = date(2026, 1, 5), date(2026, 1, 9)
        messages = make_messages("c1", d5, (LIN, ZHOU, LIN)) + make_messages("c1", d9, (LIN, ZHOU, LIN, ZHOU))
        ext5 = load_fixture("extraction_2026-01-05.json")
        ext9 = extraction(
            observations=[
                observation(LIN, "values.family", 0.92, 0.9, ["msg_0109_1"], "stated_value"),
                observation(LIN, "state.engagement", 0.8, 0.75, ["msg_0109_1"], "state_signal"),
            ],
            engagement=0.8,
            emotional_tone=0.35,
            conflict_risk=0.03,
            topics=["周末的城市散步路线"],
        )
        self.conv = ConversationSnapshot(
            id="c1",
            user_ids=(LIN, ZHOU),
            created_at=SINCE,
            consents=both_granted(LIN, ZHOU, SINCE),
            messages=tuple(messages),
            extractions={d5: ext5, d9: ext9},
        )
        self.now = at(T, 4, 0)
        self.engine = SettlementEngine(profiles=self.profiles)
        self.result = self.engine.settle_day(T, [self.conv], now=self.now)
        self.plan = build_recommendation_plan(
            LIN, [ZHOU, KAI], self.profiles, self.ctx, today=T
        )

    def test_redline_no_score_or_answer_in_public_dtos(self):
        self.assertEqual(self.result.conversations[0].status, "settled")
        # 推荐列表 / 详情（lin -> kai）
        list_dto = recommendation_list_dto(self.plan, self.profiles, USERS)
        detail_dto = recommendation_detail_dto(LIN, KAI, self.profiles, self.ctx, USERS)
        # 会话列表（lin 视角的 c1）
        card = ConversationCardInput(
            conversation_id="c1",
            peer_id=ZHOU,
            created_at=SINCE,
            consents=both_granted(LIN, ZHOU, SINCE),
            latest_message_at=datetime(2026, 1, 9, 12, 0),
        )
        conv_dto = conversation_list_dto(
            LIN, [card], dynamics=self.engine.dynamics, now=self.now, public_users=USERS
        )
        for name, dto in (("list", list_dto), ("detail", detail_dto), ("conversations", conv_dto)):
            with self.subTest(dto=name):
                self.assertEqual(find_forbidden_fields(dto), (), name)
                text = public_json(dto)
                for token in ('"score"', '"answer"', '"confidence"', '"order_key"', '"a7"', '"l7"', "Q01", "values.family"):
                    self.assertNotIn(token, text, "%s leaked %s" % (name, token))
                self.assertNotIn("%", text)
        self.assertEqual([i["candidate_id"] for i in list_dto["items"]], [KAI])
        self.assertTrue(1 <= len(detail_dto["reasons"]) <= 3)
        for reason in detail_dto["reasons"]:
            # R2：label 为分类展示标签，维度短名只在 text 里；公开键只有 type/label/text
            self.assertEqual(set(reason.keys()), {"type", "label", "text"})
            self.assertIn(reason["label"], {"可能的共同点", "可能的互补点"})
            self.assertEqual(
                reason["label"],
                "可能的共同点" if reason["type"] == "common" else "可能的互补点",
            )
            ensure_safe_public_text(reason["label"])
            ensure_safe_public_text(reason["text"])
            self.assertFalse(any(ch.isdigit() for ch in reason["text"]))
        self.assertIn("c1", [i["conversation_id"] for i in conv_dto["items"]])
        # 已有会话不再进推荐池
        self.assertNotIn(ZHOU, [i["candidate_id"] for i in list_dto["items"]])
        self.assertIn("existing_chat", self.plan.excluded[ZHOU])

    def test_redline_derived_layer_keeps_no_raw_chat_text(self):
        feature_fields = {f.name for f in dataclasses.fields(DailyFeature)}
        for name in ("text", "body", "raw_text", "message_text", "excerpt"):
            self.assertNotIn(name, feature_fields)
        # 抽取只保存结构化字段 + 证据消息 ID
        for (cid, day), feature in self.engine.features.items():
            for obs in feature.observations:
                self.assertTrue(obs.evidence_message_ids)
                self.assertTrue(all(isinstance(mid, str) for mid in obs.evidence_message_ids))
        # Message 元数据不含正文
        message_fields = {f.name for f in dataclasses.fields(Message)}
        self.assertNotIn("text", message_fields)
        self.assertNotIn("body", message_fields)

    def test_redline_presence_floor_and_card_never_disappears(self):
        dyn = self.engine.dynamics["c1"]
        self.assertGreaterEqual(dyn.presence, DEFAULT_CONFIG.floor_presence)
        self.assertGreaterEqual(dyn.opacity, DEFAULT_CONFIG.opacity_floor)
        self.assertGreaterEqual(dyn.presence, 0.0)
        # 极端低输入：仍在地板上；会话仍在列表里（不自动消失）
        worst = compute_presence(0.0, 0.0, 0.0, 0.0, 9999)
        self.assertGreaterEqual(worst, DEFAULT_CONFIG.floor_presence)
        self.assertGreater(worst, 0.0)
        self.assertGreaterEqual(opacity_from_presence(worst), DEFAULT_CONFIG.opacity_floor)
        # 未进入匹配 / 同意未生效的普通私聊也会留在列表：中性存在感、不淡化
        cards = [
            ConversationCardInput(
                conversation_id="c1", peer_id=ZHOU, created_at=SINCE,
                consents=both_granted(LIN, ZHOU, SINCE),
                latest_message_at=datetime(2026, 1, 9, 12, 0),
            ),
            ConversationCardInput(
                conversation_id="c2", peer_id=KAI, created_at=SINCE, consents={},
            ),
        ]
        dto = conversation_list_dto(
            LIN, cards, dynamics=self.engine.dynamics, now=self.now, public_users=USERS
        )
        self.assertEqual({i["conversation_id"] for i in dto["items"]}, {"c1", "c2"})

    def test_redline_revocation_freezes_card_and_keeps_derivation(self):
        dyn_before = self.engine.dynamics["c1"]
        snapshot = (dyn_before.presence, dyn_before.opacity, dyn_before.order_key)
        profiles_before = {
            uid: {k: (e.value, e.confidence, e.n_obs) for k, e in p.entries.items()}
            for uid, p in self.profiles.items()
        }
        features_before = dict(self.engine.features)

        # 撤回 lin 的匹配同意，并继续发新消息（普通聊天照常）
        revoked = revoked_record(LIN, at(date(2026, 1, 11), 10, 0), previous_granted_at=SINCE)
        consents = {LIN: revoked, ZHOU: granted_record(ZHOU, SINCE)}
        d10 = date(2026, 1, 10)
        messages = list(self.conv.messages) + make_messages("c1", d10, (LIN, ZHOU))
        extractions = dict(self.conv.extractions)
        extractions[d10] = _extraction_day(d10)
        conv_revoked = ConversationSnapshot(
            id="c1", user_ids=(LIN, ZHOU), created_at=SINCE, consents=consents,
            messages=tuple(messages), extractions=extractions,
        )
        T2 = date(2026, 1, 12)
        res2 = self.engine.settle_day(T2, [conv_revoked], now=at(T2, 4, 0))
        self.assertEqual(res2.conversations[0].status, "skipped_revoked")
        self.assertEqual(res2.counts.get("settled", 0), 0)
        # 不新增 / 不更新派生、已有派生保留
        self.assertEqual(self.engine.features, features_before)
        self.assertEqual(
            {uid: {k: (e.value, e.confidence, e.n_obs) for k, e in p.entries.items()} for uid, p in self.profiles.items()},
            profiles_before,
        )
        # 动态冻结在最后一次结果；卡片 DTO 读到最后结果
        dyn_after = self.engine.dynamics["c1"]
        self.assertTrue(dyn_after.is_frozen)
        self.assertEqual((dyn_after.presence, dyn_after.opacity, dyn_after.order_key), snapshot)
        card = ConversationCardInput(
            conversation_id="c1", peer_id=ZHOU, created_at=SINCE, consents=consents,
            latest_message_at=datetime(2026, 1, 10, 12, 0),
        )
        dto = conversation_list_dto(
            LIN, [card], dynamics=self.engine.dynamics, now=at(T2, 5, 0), public_users=USERS
        )
        item = dto["items"][0]
        self.assertEqual(item["dynamics"]["state"], "frozen")
        self.assertAlmostEqual(item["dynamics"]["presence"], round(snapshot[0], 4))
        self.assertTrue(item["consent"]["frozen"])
        self.assertFalse(item["consent"]["effective"])
        self.assertIsNone(item["consent"]["effective_since"])
        self.assertEqual(find_forbidden_fields(dto), ())

    def test_redline_values_conflict_not_offset_by_complement(self):
        profiles = conflict_profiles()
        score = score_pair("u", "v", profiles, GateContext(), pi_u=0.2)
        self.assertFalse(score.gate.passed)
        self.assertTrue(any(r.startswith("value_redline") for r in score.gate.reasons))
        self.assertGreater(score.k_raw, 0.2)  # 原始互补分存在
        self.assertEqual(score.k, 0.0)
        self.assertEqual(score.s, 0.0)
        detail = recommendation_detail_dto("u", "v", profiles, GateContext(), USERS)
        self.assertEqual(detail["reasons"], [])
        self.assertEqual(find_forbidden_fields(detail), ())

    def test_redline_friend_not_faded(self):
        # 好友即使动态强度很低也置顶、presence=1、opacity=1
        now = datetime(2026, 1, 10, 9, 0)
        card = ConversationCardInput(
            conversation_id="c_friend", peer_id=ZHOU, created_at=SINCE,
            is_friend=True, friend_state="friends",
            consents=both_granted(LIN, ZHOU, SINCE),
            latest_message_at=datetime(2026, 1, 1, 9, 0),
        )
        dto = conversation_list_dto(
            LIN, [card], dynamics=self.engine.dynamics, now=now, public_users=USERS
        )
        item = dto["items"][0]
        self.assertTrue(item["pinned"])
        self.assertTrue(item["is_friend"])
        self.assertEqual(item["dynamics"]["state"], "friend")
        self.assertEqual(item["dynamics"]["presence"], 1.0)
        self.assertEqual(item["dynamics"]["opacity"], 1.0)
        self.assertEqual(find_forbidden_fields(dto), ())

    def test_redline_one_sided_consent_does_not_enter_settlement(self):
        one_sided = ConversationSnapshot(
            id="c_side", user_ids=(LIN, ZHOU), created_at=SINCE,
            consents={LIN: granted_record(LIN, SINCE), ZHOU: ConsentRecord(ZHOU, "none")},
            messages=tuple(make_messages("c_side", date(2026, 1, 9), (LIN, ZHOU))),
            extractions={date(2026, 1, 9): _extraction_day(date(2026, 1, 9))},
        )
        profiles = lin_zhou_profiles()
        snapshot = {
            uid: {k: (e.value, e.confidence, e.n_obs) for k, e in p.entries.items()}
            for uid, p in profiles.items()
        }
        engine = SettlementEngine(profiles=profiles)
        res = engine.settle_day(T, [one_sided], now=self.now)
        self.assertEqual(res.conversations[0].status, "skipped_no_consent")
        self.assertEqual(res.counts.get("settled", 0), 0)
        self.assertEqual(engine.features, {})
        self.assertEqual(engine.dynamics, {})
        # 未同意：画像也不被更新
        self.assertEqual(
            {uid: {k: (e.value, e.confidence, e.n_obs) for k, e in p.entries.items()} for uid, p in profiles.items()},
            snapshot,
        )


if __name__ == "__main__":
    unittest.main()
