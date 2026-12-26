"""presence / opacity / 宽限期 / 地板 / 好友不淡化 / 冻结 / 重新互动与 DTO 排序。"""
import json
import unittest
from datetime import date, datetime, timedelta

from pi_love_algo.config import DEFAULT_CONFIG
from pi_love_algo.consent import ConsentRecord, granted_record, revoked_record
from pi_love_algo.dynamics import (
    build_dynamics,
    compute_presence,
    opacity_from_presence,
    presence_view,
)
from pi_love_algo.dto import (
    ConversationCardInput,
    PublicUser,
    conversation_list_dto,
    find_forbidden_fields,
    public_json,
)
from pi_love_algo.settlement import window_days

T = date(2026, 1, 10)
USERS = {"lin": PublicUser("林", "avatar://lin"), "zhou": PublicUser("周", "avatar://zhou"), "kai": PublicUser("凯", "avatar://kai")}


def dyn(conv_id, *, presence_a7=0.0, presence_l7=0.0, mutual=0.0, last_message_day=None, created_day=None, **kwargs):
    return build_dynamics(
        conversation_id=conv_id,
        computed_for_date=T,
        window_days=window_days(T),
        created_day=created_day or (T - timedelta(days=20)),
        a7=presence_a7,
        l7=presence_l7,
        mutual_score=mutual,
        last_message_day=last_message_day,
        behavior_by_day={},
        cfg=kwargs.get("cfg", DEFAULT_CONFIG),
    )


class TestPresenceFormula(unittest.TestCase):
    def test_floor_and_never_zero(self):
        floor = DEFAULT_CONFIG.floor_presence
        p = compute_presence(0.0, 0.0, 0.0, 0.0, 365)
        self.assertGreaterEqual(p, floor)
        self.assertLess(p, floor + 1e-6)
        self.assertGreater(p, 0.0)
        # 没有任何输入（刚建会话、非宽限期）也 ≥ floor，且不会自动消失
        self.assertAlmostEqual(compute_presence(0.0, 0.0, 0.0, 0.0, 0), floor + (1 - floor) * 0.5)
        # 任意极端参数都不为 0、不超过 1
        for a7 in (0.0, 0.5, 1.0):
            for silent in (0, 2, 7, 30, 365):
                val = compute_presence(a7, a7, 1.0 if silent == 0 else 0.0, 1.0 if a7 else 0.0, silent)
                self.assertGreaterEqual(val, floor)
                self.assertLessEqual(val, 1.0)

    def test_stronger_interaction_higher_presence(self):
        healthy = compute_presence(0.75, 0.8, 1.0, 1.0, 0)
        weak = compute_presence(0.05, 0.1, 0.1, 0.0, 6)
        floor = DEFAULT_CONFIG.floor_presence
        self.assertGreater(healthy, weak)
        self.assertGreater(weak, floor)
        self.assertGreater(healthy, 0.9)

    def test_grace_period_floor(self):
        grace = compute_presence(0.0, 0.0, 0.0, 0.0, 2, grace_active=True)
        normal = compute_presence(0.0, 0.0, 0.0, 0.0, 2, grace_active=False)
        self.assertAlmostEqual(grace, DEFAULT_CONFIG.grace_presence)
        self.assertGreater(grace, normal)
        self.assertGreaterEqual(normal, DEFAULT_CONFIG.floor_presence)

    def test_opacity_mapping_and_floor(self):
        cfg = DEFAULT_CONFIG
        self.assertAlmostEqual(opacity_from_presence(0.0), cfg.opacity_floor)
        self.assertAlmostEqual(opacity_from_presence(1.0), 1.0)
        self.assertAlmostEqual(
            opacity_from_presence(cfg.floor_presence),
            cfg.opacity_floor + (1 - cfg.opacity_floor) * cfg.floor_presence,
        )
        values = [opacity_from_presence(p) for p in (0.0, 0.15, 0.5, 0.9, 1.0)]
        self.assertEqual(values, sorted(values))
        self.assertGreaterEqual(min(values), cfg.opacity_floor)

    def test_preserved_defaults_for_unconsented_and_grace(self):
        # 与 API 新口径对齐并锁定：无 dynamics 行 = presence 0.50 / opacity 1.0 / state default；
        # 宽限期由算法保证 presence >= 0.60（不要改成 1.0）。
        cfg = DEFAULT_CONFIG
        self.assertEqual(cfg.unconsented_presence, 0.50)
        self.assertEqual(cfg.grace_presence, 0.60)
        self.assertEqual(cfg.floor_presence, 0.15)
        self.assertEqual(cfg.opacity_floor, 0.20)
        baseline = presence_view(None, today=T)
        self.assertEqual(baseline.state, "default")
        self.assertEqual(baseline.presence, 0.50)
        self.assertEqual(baseline.opacity, 1.0)
        self.assertFalse(baseline.frozen)
        self.assertFalse(baseline.pinned)


class TestDynamicsBuildAndView(unittest.TestCase):
    def test_dynamics_fields_and_grace(self):
        created_recent = T - timedelta(days=1)
        d = build_dynamics(
            conversation_id="c1",
            computed_for_date=T,
            window_days=window_days(T),
            created_day=created_recent,
            a7=0.0, l7=0.0, mutual_score=0.0,
            last_message_day=None,
            behavior_by_day={},
        )
        self.assertTrue(d.grace_active)
        self.assertAlmostEqual(d.presence, DEFAULT_CONFIG.grace_presence)
        self.assertAlmostEqual(d.opacity, opacity_from_presence(d.presence))
        self.assertEqual(d.order_key, d.presence)
        self.assertEqual(d.window_start, T - timedelta(days=7))
        self.assertEqual(d.window_end, T - timedelta(days=1))
        self.assertEqual(d.computed_for_date, T)
        self.assertFalse(d.is_frozen)

        d_old = build_dynamics(
            conversation_id="c2",
            computed_for_date=T,
            window_days=window_days(T),
            created_day=T - timedelta(days=10),
            a7=0.0, l7=0.0, mutual_score=0.0,
            last_message_day=None,
            behavior_by_day={},
        )
        self.assertFalse(d_old.grace_active)
        self.assertLess(d_old.presence, d.presence)
        self.assertGreaterEqual(d_old.presence, DEFAULT_CONFIG.floor_presence)

    def test_live_reboost_after_new_message_but_not_when_frozen(self):
        old_created = T - timedelta(days=20)
        d = dyn("c_live", presence_a7=0.15, presence_l7=0.1, mutual=0.1, last_message_day=T - timedelta(days=6), created_day=old_created)
        self.assertLess(d.presence, 0.5)
        # 重新互动：最新消息发生在最后结算的消息日之后 -> 即时抬高 recency / presence
        boosted = presence_view(d, today=T, latest_message_at=datetime(2026, 1, 10, 11, 0), active_consent=True)
        self.assertFalse(boosted.frozen)
        self.assertEqual(boosted.state, "active")
        self.assertGreater(boosted.presence, d.presence)
        # 没有新消息：保持结算结果（不会无端变化）
        same = presence_view(d, today=T, latest_message_at=None, active_consent=True)
        self.assertAlmostEqual(same.presence, d.presence)
        self.assertFalse(same.frozen)
        # 只有「最新消息日期晚于已结算的最后消息日」才刷新；当天早些消息不会重复触发
        same_day_message = presence_view(d, today=T, latest_message_at=datetime(2026, 1, 4, 9, 0), active_consent=True)
        self.assertAlmostEqual(same_day_message.presence, d.presence)
        # 冻结后：即使有新消息，也读最后一次结果
        frozen = d.freeze(datetime(2026, 1, 9, 4, 0))
        view_frozen = presence_view(frozen, today=T, latest_message_at=datetime(2026, 1, 10, 11, 0))
        self.assertTrue(view_frozen.frozen)
        self.assertEqual(view_frozen.state, "frozen")
        self.assertAlmostEqual(view_frozen.presence, d.presence)
        self.assertAlmostEqual(view_frozen.opacity, d.opacity)
        # 撤回但尚未标记冻结：presentation 层也不刷新
        view_revoked = presence_view(d, today=T, latest_message_at=datetime(2026, 1, 10, 11, 0), active_consent=False)
        self.assertTrue(view_revoked.frozen)
        self.assertAlmostEqual(view_revoked.presence, d.presence)

    def test_friend_is_pinned_and_never_faded(self):
        d = dyn("c_friend", presence_a7=0.0, presence_l7=0.0, mutual=0.0, last_message_day=T - timedelta(days=30))
        view = presence_view(d, today=T, friend=True)
        self.assertEqual(view.presence, 1.0)
        self.assertEqual(view.opacity, 1.0)
        self.assertTrue(view.frozen is False)
        self.assertTrue(view.pinned)
        self.assertTrue(view.is_friend)
        self.assertEqual(view.state, "friend")

        now = datetime(2026, 1, 10, 9, 0)
        card = ConversationCardInput(
            conversation_id="c_friend",
            peer_id="lin",
            created_at=datetime(2026, 1, 1, 9, 0),
            is_friend=True,
            friend_state="friends",
            consents={"lin": granted_record("lin", datetime(2026, 1, 1, 9, 0)), "zhou": granted_record("zhou", datetime(2026, 1, 1, 9, 0))},
            latest_message_at=now,
        )
        dto = conversation_list_dto("zhou", [card], dynamics={"c_friend": d}, now=now, public_users=USERS)
        item = dto["items"][0]
        self.assertTrue(item["pinned"])
        self.assertTrue(item["is_friend"])
        self.assertTrue(item["consent"]["effective"])
        self.assertFalse(item["consent"]["frozen"])  # 好友 / 有效同意不置 frozen；frozen 只由撤回触发
        self.assertEqual(item["dynamics"], {
            "presence": 1.0,
            "opacity": 1.0,
            "state": "friend",
            "computed_for_date": d.computed_for_date.isoformat(),
        })


class TestConversationListDTO(unittest.TestCase):
    def _cards(self, now):
        created = datetime(2026, 1, 1, 9, 0)
        granted = granted_record("lin", created)
        granted_zhou = granted_record("zhou", created)
        granted_kai = granted_record("kai", created)
        revoked_zhou = revoked_record("zhou", datetime(2026, 1, 9, 10, 0), previous_granted_at=created)
        return [
            ConversationCardInput(
                conversation_id="c_friend",
                peer_id="lin",
                created_at=created,
                is_friend=True,
                friend_state="friends",
                consents={"lin": granted, "zhou": granted_zhou},
                latest_message_at=datetime(2026, 1, 5, 10, 0),
            ),
            ConversationCardInput(
                conversation_id="c_high",
                peer_id="lin",
                created_at=created,
                consents={"lin": granted, "zhou": granted_zhou},
                latest_message_at=now,
            ),
            ConversationCardInput(
                conversation_id="c_low",
                peer_id="kai",
                created_at=created,
                consents={"kai": granted_kai, "zhou": granted_zhou},
                latest_message_at=datetime(2026, 1, 2, 10, 0),
            ),
            ConversationCardInput(
                conversation_id="c_hidden",
                peer_id="kai",
                created_at=created,
                state="hidden",
                consents={"kai": granted_kai, "zhou": granted_zhou},
            ),
            ConversationCardInput(
                conversation_id="c_ended",
                peer_id="kai",
                created_at=created,
                state="ended",
                consents={"kai": granted_kai, "zhou": granted_zhou},
            ),
            ConversationCardInput(
                conversation_id="c_default",
                peer_id="kai",
                created_at=created,
                consents={},
            ),
            ConversationCardInput(
                conversation_id="c_revoked",
                peer_id="kai",
                created_at=created,
                consents={"kai": granted_kai, "zhou": revoked_zhou},
            ),
        ]

    def test_sorting_hidden_excluded_baseline_and_frozen(self):
        now = datetime(2026, 1, 10, 9, 0)
        d_friend = dyn("c_friend", presence_a7=0.05, presence_l7=0.0, mutual=0.0, last_message_day=T - timedelta(days=30))
        d_high = dyn("c_high", presence_a7=0.8, presence_l7=0.8, mutual=0.9, last_message_day=T - timedelta(days=1))
        d_low = dyn("c_low", presence_a7=0.0, presence_l7=0.0, mutual=0.0, last_message_day=T - timedelta(days=8))
        d_revoked = dyn("c_revoked", presence_a7=0.6, presence_l7=0.5, mutual=0.5, last_message_day=T - timedelta(days=2)).freeze(now)
        dynamics = {
            "c_friend": d_friend,
            "c_high": d_high,
            "c_low": d_low,
            "c_revoked": d_revoked,
        }
        dto = conversation_list_dto(
            "zhou",
            self._cards(now),
            dynamics=dynamics,
            now=now,
            public_users=USERS,
        )
        items = dto["items"]
        ids = [i["conversation_id"] for i in items]
        # 隐藏 / 结束不在列表；好友置顶
        self.assertNotIn("c_hidden", ids)
        self.assertNotIn("c_ended", ids)
        self.assertEqual(ids[0], "c_friend")
        # 其余 active 按 presence 降序
        self.assertLess(ids.index("c_high"), ids.index("c_low"))
        self.assertLess(ids.index("c_revoked"), ids.index("c_default"))  # 0.6+ > baseline 0.5

        by_id = {i["conversation_id"]: i for i in items}
        self.assertEqual(
            by_id["c_friend"]["dynamics"],
            {
                "presence": 1.0,
                "opacity": 1.0,
                "state": "friend",
                "computed_for_date": d_friend.computed_for_date.isoformat(),
            },
        )
        self.assertTrue(by_id["c_friend"]["pinned"])
        self.assertFalse(by_id["c_high"]["pinned"])
        self.assertEqual(by_id["c_high"]["dynamics"]["state"], "active")
        # c_high 在结算后（今天）有新消息 -> 读视图即时抬高 recency（重新互动可恢复），
        # 应等于 presence_view 用最新消息日期重算后的值，且不低于结算值
        expected_high = presence_view(
            d_high, today=T, latest_message_at=now, active_consent=True
        ).presence
        self.assertGreater(expected_high, d_high.presence)
        self.assertAlmostEqual(by_id["c_high"]["dynamics"]["presence"], round(expected_high, 4))
        # 没有新消息的 active 卡片保持结算值
        self.assertAlmostEqual(by_id["c_low"]["dynamics"]["presence"], round(d_low.presence, 4))
        # 未进入匹配（无 dynamics）：中性存在感、透明度 1、不淡化
        default_item = by_id["c_default"]
        self.assertEqual(
            default_item["dynamics"],
            {"presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": None},
        )
        self.assertFalse(default_item["consent"]["effective"])
        self.assertIsNone(default_item["consent"]["effective_since"])
        self.assertFalse(default_item["consent"]["frozen"])  # 未同意不置 frozen；frozen 仅由撤回触发
        # 撤回：动态冻结在最后结果（值不因最新消息变化）
        revoked_item = by_id["c_revoked"]
        self.assertEqual(revoked_item["dynamics"]["state"], "frozen")
        self.assertAlmostEqual(revoked_item["dynamics"]["presence"], round(d_revoked.presence, 4))
        self.assertTrue(revoked_item["consent"]["frozen"])
        self.assertFalse(revoked_item["consent"]["effective"])
        self.assertEqual(revoked_item["consent"]["my_status"], "revoked")

    def test_dto_shape_and_no_forbidden_fields(self):
        now = datetime(2026, 1, 10, 9, 0)
        cards = [
            ConversationCardInput(
                conversation_id="c1",
                peer_id="lin",
                created_at=datetime(2026, 1, 1, 9, 0),
                consents={"lin": granted_record("lin", datetime(2026, 1, 1, 9, 0)), "zhou": granted_record("zhou", datetime(2026, 1, 1, 9, 0))},
                latest_message_at=now,
            )
        ]
        d = dyn("c1", presence_a7=0.6, presence_l7=0.6, mutual=0.8, last_message_day=T - timedelta(days=1))
        dto = conversation_list_dto("zhou", cards, dynamics={"c1": d}, now=now, public_users=USERS)
        self.assertEqual(find_forbidden_fields(dto), ())
        item = dto["items"][0]
        self.assertEqual(
            set(item.keys()),
            {
                "conversation_id", "peer", "state", "friend_state", "friend_request_id",
                "consent", "dynamics", "pinned", "is_friend", "last_message",
            },
        )
        self.assertEqual(set(item["peer"].keys()), {"id", "display_name", "avatar_url"})
        self.assertEqual(
            set(item["consent"].keys()),
            {"conversation_id", "my_status", "peer_status", "effective", "effective_since", "frozen"},
        )
        self.assertEqual(
            set(item["dynamics"].keys()),
            {"presence", "opacity", "state", "computed_for_date"},
        )
        self.assertEqual(item["consent"]["effective_since"], "2026-01-01T09:00:00")
        self.assertEqual(item["dynamics"]["computed_for_date"], "2026-01-10")
        text = public_json(dto)
        for forbidden in ("score", "order_key", "a7", "l7", "rank_key"):
            self.assertNotIn(forbidden, text)
        # presence / opacity 数值合法
        self.assertTrue(0.0 <= item["dynamics"]["presence"] <= 1.0)
        self.assertTrue(0.0 <= item["dynamics"]["opacity"] <= 1.0)
        self.assertGreaterEqual(item["dynamics"]["presence"], DEFAULT_CONFIG.floor_presence)
        self.assertGreaterEqual(item["dynamics"]["opacity"], DEFAULT_CONFIG.opacity_floor)


if __name__ == "__main__":
    unittest.main()
