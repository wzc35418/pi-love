"""每日结算：窗口边界、沉默日、同意门控、撤回冻结、重新同意、幂等、抽取失败降级。"""
import copy
import unittest
from datetime import date, datetime, timedelta

from pi_love_algo.config import DEFAULT_CONFIG
from pi_love_algo.consent import ConsentRecord, granted_record, revoked_record
from pi_love_algo.daily_signals import daily_quality
from pi_love_algo.extraction import ConversationState
from pi_love_algo.profile import ProfileState
from pi_love_algo.settlement import (
    API_OUTCOMES,
    ConversationSettlement,
    ConversationSnapshot,
    SettlementEngine,
    to_api_outcome,
    to_api_outcome_totals,
    to_api_result,
    window_days,
)
from tests.helpers import (
    at,
    both_granted,
    extraction,
    lin_zhou_profiles,
    load_fixture,
    make_messages,
    observation,
)

CID = "c1"
LIN, ZHOU = "lin", "zhou"
SINCE = datetime(2026, 1, 2, 12, 0)
T1 = date(2026, 1, 10)  # 窗口 2026-01-03 ～ 2026-01-09


def msgs(day, senders=("lin", "zhou", "lin", "zhou"), **kwargs):
    return make_messages(CID, day, senders, **kwargs)


def m_id(day, idx=1):
    return "msg_%s_%d" % (day.strftime("%m%d"), idx)


def make_conv(messages, extractions=None, consents=None, created_at=None, is_friend=False):
    return ConversationSnapshot(
        id=CID,
        user_ids=(LIN, ZHOU),
        created_at=created_at or SINCE,
        consents=consents if consents is not None else both_granted(LIN, ZHOU, SINCE),
        messages=list(messages),
        extractions=dict(extractions or {}),
        is_friend=is_friend,
    )


def profile_entries(profile):
    return {
        key: (round(entry.value, 9), round(entry.confidence, 9), entry.n_obs)
        for key, entry in profile.entries.items()
    }


class TestWindowAndSilence(unittest.TestCase):
    def test_window_is_seven_full_days_excluding_today(self):
        window = window_days(T1)
        self.assertEqual(len(window), 7)
        self.assertEqual(window[0], date(2026, 1, 3))
        self.assertEqual(window[-1], date(2026, 1, 9))
        self.assertNotIn(T1, window)
        self.assertNotIn(date(2026, 1, 2), window)
        self.assertEqual(window, tuple(date(2026, 1, 3) + timedelta(days=i) for i in range(7)))

    def test_features_boundary_silence_a7_and_l7(self):
        days_with_msgs = [
            date(2026, 1, 2),  # T-8 窗口外
            date(2026, 1, 3),  # T-7 窗口内
            date(2026, 1, 5),  # T-5 窗口内（有抽取）
            date(2026, 1, 9),  # T-1 窗口内（有抽取）
            date(2026, 1, 10),  # 结算日当天，不含
        ]
        messages = []
        for d in days_with_msgs:
            messages.extend(msgs(d))
        ext_0105 = extraction(
            observations=[
                observation(LIN, "state.engagement", 0.8, 0.75, [m_id(date(2026, 1, 5))], "state_signal")
            ],
            engagement=0.8,
            emotional_tone=0.4,
            conflict_risk=0.05,
            topics=["最近在读的书"],
        )
        ext_0109 = extraction(
            observations=[
                observation(ZHOU, "state.engagement", 0.6, 0.7, [m_id(date(2026, 1, 9))], "state_signal")
            ],
            engagement=0.6,
            emotional_tone=0.2,
            conflict_risk=0.1,
        )
        conv = make_conv(
            messages,
            {date(2026, 1, 5): ext_0105, date(2026, 1, 9): ext_0109},
        )
        engine = SettlementEngine()
        result = engine.settle_day(T1, [conv], now=at(T1, 4, 0))

        self.assertEqual(result.idempotent_replay, False)
        self.assertEqual(result.conversations[0].status, "settled")
        feature_days = sorted(d for (cid, d) in engine.features.keys() if cid == CID)
        self.assertEqual(feature_days, [date(2026, 1, 3), date(2026, 1, 5), date(2026, 1, 9)])
        # Jan 2（同意之前且窗口外）、Jan 10（结算日当天）都没有被处理
        self.assertNotIn((CID, date(2026, 1, 2)), engine.features)
        self.assertNotIn((CID, date(2026, 1, 10)), engine.features)

        feats = [engine.features[(CID, d)] for d in feature_days]
        dyn = engine.dynamics[CID]
        # A7：7 天平均，沉默日按 0
        expected_a7 = sum(f.behavior_score for f in feats) / 7.0
        self.assertAlmostEqual(dyn.a7, expected_a7)
        naive_active_mean = sum(f.behavior_score for f in feats) / len(feats)
        self.assertLess(dyn.a7, naive_active_mean + 1e-12)

        # L7：只在有抽取结果的日子平均（Jan 5、Jan 9）；Jan 3 无抽取不参与
        q5 = daily_quality(engine.features[(CID, date(2026, 1, 5))].conversation_state)
        q9 = daily_quality(engine.features[(CID, date(2026, 1, 9))].conversation_state)
        self.assertAlmostEqual(dyn.l7, (q5 + q9) / 2.0)
        self.assertIsNone(engine.features[(CID, date(2026, 1, 3))].quality_score)
        self.assertEqual(engine.features[(CID, date(2026, 1, 3))].status, "partial")
        # 沉默日不会被当作负面质量证据：L7 只由两个有观测日构成
        self.assertNotAlmostEqual(dyn.l7, sum([q5, q9, 0.0]) / 3.0)

        self.assertEqual(dyn.window_start, date(2026, 1, 3))
        self.assertEqual(dyn.window_end, date(2026, 1, 9))
        self.assertEqual(dyn.computed_for_date, T1)
        self.assertEqual(dyn.last_message_day, date(2026, 1, 9))
        self.assertEqual(dyn.silent_days, 1)
        self.assertFalse(dyn.is_frozen)

        # 下一个结算日：窗口滑到 Jan 4..10，Jan 3 滑出、Jan 10 进入
        engine2 = SettlementEngine()
        engine2.settle_day(T1, [conv], now=at(T1, 4, 0))
        result2 = engine2.settle_day(T1 + timedelta(days=1), [conv], now=at(T1 + timedelta(days=1), 4, 0))
        self.assertEqual(result2.conversations[0].status, "settled")
        dyn2 = engine2.dynamics[CID]
        self.assertEqual(dyn2.window_start, date(2026, 1, 4))
        self.assertEqual(dyn2.window_end, date(2026, 1, 10))
        self.assertIn((CID, date(2026, 1, 10)), engine2.features)
        # Jan 3 的日特征仍作为已有派生保留，但已滑出本次窗口，不再计入 A7
        self.assertIn((CID, date(2026, 1, 3)), engine2.features)
        feats2 = [engine2.features[(CID, d)] for d in (date(2026, 1, 5), date(2026, 1, 9), date(2026, 1, 10))]
        self.assertAlmostEqual(dyn2.a7, sum(f.behavior_score for f in feats2) / 7.0)
        self.assertNotAlmostEqual(
            dyn2.a7, (engine2.features[(CID, date(2026, 1, 5))].behavior_score + engine2.features[(CID, date(2026, 1, 9))].behavior_score + engine2.features[(CID, date(2026, 1, 10))].behavior_score + engine2.features[(CID, date(2026, 1, 3))].behavior_score) / 7.0
        )


class TestConsentGate(unittest.TestCase):
    def test_one_sided_consent_never_settles(self):
        conv = make_conv(
            msgs(date(2026, 1, 9)),
            {
                date(2026, 1, 9): extraction(
                    observations=[observation(LIN, "state.engagement", 0.9, 0.8, [m_id(date(2026, 1, 9))], "state_signal")]
                )
            },
            consents={
                LIN: granted_record(LIN, SINCE),
                ZHOU: ConsentRecord(ZHOU, "none"),
            },
        )
        engine = SettlementEngine()
        result = engine.settle_day(T1, [conv], now=at(T1, 4, 0))
        self.assertEqual(result.conversations[0].status, "skipped_no_consent")
        self.assertEqual(result.counts.get("settled", 0), 0)
        self.assertEqual(result.counts.get("skipped_no_consent"), 1)
        self.assertEqual(engine.features, {})
        self.assertEqual(engine.dynamics, {})
        self.assertEqual(engine.profiles, {})

    def test_no_consent_and_future_grant_not_settled(self):
        conv = make_conv(
            msgs(date(2026, 1, 9)),
            consents={LIN: ConsentRecord(LIN, "none"), ZHOU: ConsentRecord(ZHOU, "none")},
        )
        future = at(T1, 5, 0)
        conv2 = make_conv(
            msgs(date(2026, 1, 9)),
            consents=both_granted(LIN, ZHOU, future),
        )
        engine = SettlementEngine()
        result = engine.settle_day(T1, [conv, conv2], now=at(T1, 4, 0))
        self.assertEqual([c.status for c in result.conversations], ["skipped_no_consent", "skipped_no_consent"])
        self.assertEqual(engine.features, {})
        self.assertEqual(engine.dynamics, {})
        self.assertEqual(engine.profiles, {})


class TestRevocation(unittest.TestCase):
    def _base_conversation(self):
        d8, d9 = date(2026, 1, 8), date(2026, 1, 9)
        messages = msgs(d8) + msgs(d9)
        ext8 = extraction(
            observations=[
                observation(
                    LIN, "values.family", 0.9, 0.9,
                    [m_id(d8), m_id(d8, 2)], "stated_value",
                ),
                observation(
                    ZHOU, "values.family", 0.9, 0.9,
                    [m_id(d8, 2)], "stated_value",
                ),
            ],
            engagement=0.7,
        )
        ext9 = extraction(
            observations=[
                observation(LIN, "values.family", 0.95, 0.9, [m_id(d9)], "stated_value"),
                observation(LIN, "state.engagement", 0.8, 0.75, [m_id(d9)], "state_signal"),
            ],
            engagement=0.8,
        )
        return make_conv(messages, {d8: ext8, d9: ext9}), d8, d9

    def test_revocation_freezes_dynamics_keeps_existing_derivation(self):
        profiles = lin_zhou_profiles()
        before_lin = profile_entries(profiles[LIN])
        conv, d8, d9 = self._base_conversation()
        engine = SettlementEngine(profiles=profiles)
        res1 = engine.settle_day(T1, [conv], now=at(T1, 4, 0))
        self.assertEqual(res1.conversations[0].status, "settled")

        # 撤回前：已有派生特征 / 画像更新 / 动态
        self.assertEqual(sorted(d for (cid, d) in engine.features if cid == CID), [d8, d9])
        lin_after_first = profile_entries(profiles[LIN])
        self.assertNotEqual(lin_after_first, before_lin)
        self.assertIn("values.family", profiles[LIN].entries)
        self.assertNotIn("state.engagement", before_lin)
        self.assertIn("state.engagement", profiles[LIN].entries)
        self.assertTrue(any(item.endswith(":values.family") for item in res1.conversations[0].long_updated))

        dyn_before = engine.dynamics[CID]
        snapshot_dyn = (dyn_before.presence, dyn_before.opacity, dyn_before.order_key, dyn_before.a7, dyn_before.l7)
        snapshot_profile = {uid: profile_entries(p) for uid, p in profiles.items()}
        snapshot_features = dict(engine.features)

        # 撤回 lin（zhou 仍 granted）
        revoked_at = at(date(2026, 1, 11), 10, 0)
        consents = {
            LIN: revoked_record(LIN, revoked_at, previous_granted_at=SINCE),
            ZHOU: granted_record(ZHOU, SINCE),
        }
        d10, d11 = date(2026, 1, 10), date(2026, 1, 11)
        extractions = dict(conv.extractions)
        extractions[d10] = extraction(
            observations=[observation(LIN, "values.growth", 0.95, 0.95, [m_id(d10)], "stated_value")],
            engagement=0.9,
        )
        extractions[d11] = extraction(
            observations=[observation(LIN, "state.engagement", 0.95, 0.9, [m_id(d11)], "state_signal")],
            engagement=0.9,
        )
        conv_revoked = make_conv(
            list(conv.messages) + msgs(d10) + msgs(d11),
            extractions,
            consents=consents,
            created_at=conv.created_at,
        )
        now2 = at(date(2026, 1, 12), 4, 0)
        res2 = engine.settle_day(date(2026, 1, 12), [conv_revoked], now=now2)
        self.assertEqual(res2.conversations[0].status, "skipped_revoked")
        self.assertEqual(res2.counts.get("settled", 0), 0)
        self.assertEqual(res2.counts.get("skipped_revoked"), 1)

        dyn_after = engine.dynamics[CID]
        self.assertTrue(dyn_after.is_frozen)
        self.assertEqual(dyn_after.frozen_at, now2)
        # 动态强度值冻结在最后一次结算结果
        self.assertEqual(
            (dyn_after.presence, dyn_after.opacity, dyn_after.order_key, dyn_after.a7, dyn_after.l7),
            snapshot_dyn,
        )
        # 不新增派生：features 未增加；profile 未变化
        self.assertEqual(engine.features, snapshot_features)
        self.assertEqual({uid: profile_entries(p) for uid, p in profiles.items()}, snapshot_profile)
        # 已有派生保留
        self.assertIn("state.engagement", profiles[LIN].entries)
        self.assertIn("values.family", profiles[LIN].entries)
        self.assertIn((CID, d8), engine.features)
        self.assertIn((CID, d9), engine.features)

    def test_reconsent_only_new_messages_used(self):
        profiles = lin_zhou_profiles()
        conv, d8, d9 = self._base_conversation()
        engine = SettlementEngine(profiles=profiles)
        engine.settle_day(T1, [conv], now=at(T1, 4, 0))

        revoked_at = at(date(2026, 1, 11), 10, 0)
        revoked_consents = {
            LIN: revoked_record(LIN, revoked_at, previous_granted_at=SINCE),
            ZHOU: granted_record(ZHOU, SINCE),
        }
        d10, d11, d12, d14 = date(2026, 1, 10), date(2026, 1, 11), date(2026, 1, 12), date(2026, 1, 14)
        # 撤回期间（Jan 12）的新消息与抽取；恢复后（Jan 14 10:00 之后）的新消息
        messages = (
            list(conv.messages)
            + msgs(d10)
            + msgs(d11)
            + msgs(d12)
            + msgs(d14, start_hour=10)
        )
        reconsent_at = at(d14, 9, 0)
        consents = {
            LIN: granted_record(LIN, reconsent_at),
            ZHOU: granted_record(ZHOU, SINCE),
        }
        ext12 = extraction(
            observations=[observation(LIN, "state.engagement", 0.95, 0.9, [m_id(d12)], "state_signal")],
            engagement=0.95,
        )
        ext14 = extraction(
            observations=[
                observation(LIN, "values.family", 0.9, 0.9, [m_id(d14)], "stated_value"),
                observation(LIN, "state.engagement", 0.5, 0.7, [m_id(d14)], "state_signal"),
            ],
            engagement=0.6,
        )
        extractions = dict(conv.extractions)
        extractions.update({d12: ext12, d14: ext14})
        conv2 = make_conv(messages, extractions, consents=consents, created_at=conv.created_at)

        T3 = date(2026, 1, 15)  # 窗口 Jan 8..14
        res3 = engine.settle_day(T3, [conv2], now=at(T3, 4, 0))
        self.assertEqual(res3.conversations[0].status, "settled")
        feature_days = sorted(d for (cid, d) in engine.features.keys() if cid == CID)
        # Jan 10 / Jan 11（撤回后、重新同意前）与 Jan 12（撤回期间）都没有被补算
        self.assertNotIn(d10, feature_days)
        self.assertNotIn(d11, feature_days)
        self.assertNotIn(d12, feature_days)
        # 只处理恢复时点之后的新消息
        self.assertIn(d14, feature_days)
        self.assertIn(d8, feature_days)
        self.assertIn(d9, feature_days)
        self.assertEqual(res3.conversations[0].features_created, 1)
        # 动态解冻并按保留的旧特征 + 新特征重算
        dyn3 = engine.dynamics[CID]
        self.assertFalse(dyn3.is_frozen)
        self.assertEqual(dyn3.last_message_day, d14)
        # Jan 12 的 state.engagement=0.95 观测没有被使用
        all_obs = [
            o
            for (cid, d), f in engine.features.items()
            if cid == CID
            for o in f.observations
        ]
        self.assertFalse(any(o.day == d12 for o in all_obs))
        # 短期状态只由 Jan 9 与 Jan 14 的观测（0.8 / 0.5）以及旧值先验决定，不应被 0.95 拉高
        self.assertLess(engine.profiles[LIN].get("state.engagement").value, 0.9)
        # 旧派生保留
        self.assertIn((CID, d8), engine.features)
        self.assertIn("values.family", engine.profiles[LIN].entries)


class TestIdempotency(unittest.TestCase):
    def test_replay_same_day_returns_existing_result_without_changes(self):
        conv = make_conv(
            msgs(date(2026, 1, 9)),
            {
                date(2026, 1, 9): extraction(
                    observations=[
                        observation(LIN, "values.family", 0.9, 0.85, [m_id(date(2026, 1, 9))], "stated_value"),
                    ]
                )
            },
        )
        profiles = lin_zhou_profiles()
        engine = SettlementEngine(profiles=profiles)
        first = engine.settle_day(T1, [conv], now=at(T1, 4, 0))
        self.assertFalse(first.idempotent_replay)
        snap_features = dict(engine.features)
        snap_profile = {uid: profile_entries(p) for uid, p in profiles.items()}
        snap_dyn = engine.dynamics[CID]
        self.assertIn("values.family", profiles[LIN].entries)

        # 事后补新消息 / 换抽取结果，再触发同一天：直接返回既有结果，不重复计算
        late_messages = list(conv.messages) + msgs(date(2026, 1, 8))
        extractions = dict(conv.extractions)
        extractions[date(2026, 1, 9)] = extraction(
            observations=[
                observation(LIN, "values.growth", 0.1, 0.9, [m_id(date(2026, 1, 9))], "stated_value"),
            ]
        )
        conv2 = make_conv(late_messages, extractions)
        second = engine.settle_day(T1, [conv2], now=at(T1, 6, 0))
        self.assertTrue(second.idempotent_replay)
        self.assertEqual(second.counts, first.counts)
        self.assertEqual(engine.features, snap_features)
        self.assertEqual({uid: profile_entries(p) for uid, p in profiles.items()}, snap_profile)
        self.assertEqual(engine.dynamics[CID], snap_dyn)
        self.assertEqual(len(engine.run_log), 1)

        # 第二天照常结算（非 replay），新一天的消息被处理
        next_day = T1 + timedelta(days=1)
        conv3 = make_conv(late_messages, extractions)
        third = engine.settle_day(next_day, [conv3], now=at(next_day, 4, 0))
        self.assertFalse(third.idempotent_replay)
        self.assertIn((CID, date(2026, 1, 8)), engine.features)
        self.assertEqual(len(engine.run_log), 2)


class TestExtractionDegradation(unittest.TestCase):
    def test_invalid_extraction_degrades_then_retries(self):
        d9, d10 = date(2026, 1, 9), date(2026, 1, 10)
        bad = load_fixture("extraction_invalid_evidence.json")
        conv = make_conv(msgs(d9), {d9: copy.deepcopy(bad)})
        engine = SettlementEngine()
        res1 = engine.settle_day(T1, [conv], now=at(T1, 4, 0))
        self.assertEqual(res1.conversations[0].status, "settled")
        f9 = engine.features[(CID, d9)]
        self.assertEqual(f9.status, "failed")
        self.assertFalse(f9.extraction_ok)
        self.assertEqual(f9.observations, ())
        self.assertIsNone(f9.quality_score)
        self.assertIsNone(f9.l_d)
        self.assertGreater(f9.behavior_score, 0.0)  # 行为信号照常计算
        self.assertEqual(engine.dynamics[CID].l7, 0.0)
        self.assertEqual(res1.counts.get("extraction_failed_days"), 1)
        # 抽取失败不写入画像（画像对象可以为空条目，但没有任何派生特征）
        self.assertTrue(all(not p.entries for p in engine.profiles.values()))

        # 下一天：Jan 9 修好的抽取 + Jan 10 新抽取
        T2 = T1 + timedelta(days=1)
        ext9 = extraction(
            observations=[observation(LIN, "values.family", 0.9, 0.85, [m_id(d9)], "stated_value")],
            engagement=0.7,
        )
        ext10 = extraction(
            observations=[observation(LIN, "values.family", 0.9, 0.85, [m_id(d10)], "stated_value")],
            engagement=0.6,
        )
        conv2 = make_conv(msgs(d9) + msgs(d10), {d9: ext9, d10: ext10})
        res2 = engine.settle_day(T2, [conv2], now=at(T2, 4, 0))
        self.assertEqual(res2.conversations[0].status, "settled")
        f9_after = engine.features[(CID, d9)]
        self.assertTrue(f9_after.extraction_ok)
        self.assertEqual(f9_after.status, "extracted")
        self.assertEqual(len(f9_after.observations), 1)
        self.assertIsNotNone(f9_after.quality_score)
        self.assertEqual(res2.counts.get("extraction_retried"), 1)
        self.assertIn((CID, d10), engine.features)
        dyn2 = engine.dynamics[CID]
        q9 = engine.features[(CID, d9)].quality_score
        q10 = engine.features[(CID, d10)].quality_score
        self.assertAlmostEqual(dyn2.l7, (q9 + q10) / 2.0)
        # 两天高置信度观测 -> 长期画像缓慢更新
        self.assertIn("values.family", engine.profiles[LIN].entries)
        self.assertAlmostEqual(engine.profiles[LIN].get("values.family").value, 0.5 + 0.03 * (0.9 - 0.5))


class TestLongShortUpdates(unittest.TestCase):
    def test_long_term_requires_two_days_and_cap_respected(self):
        d9, d10 = date(2026, 1, 9), date(2026, 1, 10)
        ext9 = extraction(
            observations=[
                observation(LIN, "values.family", 0.9, 0.85, [m_id(d9)], "stated_value"),
                observation(LIN, "values.growth", 0.1, 0.79, [m_id(d9)], "stated_value"),  # 低于长期阈值
                observation(LIN, "state.engagement", 0.8, 0.7, [m_id(d9)], "state_signal"),
            ],
            engagement=0.75,
        )
        profiles = {LIN: ProfileState(LIN), ZHOU: ProfileState(ZHOU)}
        engine = SettlementEngine(profiles=profiles)
        conv1 = make_conv(msgs(d9), {d9: ext9})
        engine.settle_day(T1, [conv1], now=at(T1, 4, 0))
        # 单日高置信度长期观测：不进入长期画像
        self.assertIsNone(profiles[LIN].get("values.family"))
        self.assertIsNone(profiles[LIN].get("values.growth"))
        # 短期状态当日生效（confidence 0.7 >= 0.6），按半衰期衰减
        short_entry = profiles[LIN].get("state.engagement")
        self.assertIsNotNone(short_entry)
        self.assertAlmostEqual(short_entry.value, 0.8)
        decay = 2 ** (-1 / 3.0)  # settlement day T1=Jan10, obs day Jan 9
        self.assertAlmostEqual(short_entry.confidence, 0.7 * decay)

        # 第二天：窗口内出现 2 个独立日期 -> 进入长期画像（EWMA + 单日封顶）
        T2 = T1 + timedelta(days=1)
        ext10 = extraction(
            observations=[
                observation(LIN, "values.family", 0.9, 0.85, [m_id(d10)], "stated_value"),
                observation(LIN, "values.growth", 0.1, 0.79, [m_id(d10)], "stated_value"),
            ],
            engagement=0.75,
        )
        conv2 = make_conv(msgs(d9) + msgs(d10), {d9: ext9, d10: ext10})
        engine.settle_day(T2, [conv2], now=at(T2, 4, 0))
        fam = profiles[LIN].get("values.family")
        self.assertIsNotNone(fam)
        self.assertAlmostEqual(fam.value, 0.5 + 0.03 * (0.9 - 0.5))
        self.assertLessEqual(abs(fam.value - 0.5), 0.05)
        self.assertAlmostEqual(fam.confidence, 0.05 * 2)
        # 低于 0.8 的 growth 观测始终未进入长期画像
        self.assertIsNone(profiles[LIN].get("values.growth"))


class TestFriendSettlement(unittest.TestCase):
    """好友关系不改变匹配同意：effective 好友仍结算；未同意则 skip；不出现 skipped_friend。"""

    def _extraction(self, day):
        return extraction(
            observations=[
                observation(LIN, "state.engagement", 0.8, 0.75, [m_id(day)], "state_signal"),
                observation(ZHOU, "state.engagement", 0.7, 0.7, [m_id(day)], "state_signal"),
            ],
            engagement=0.8,
            emotional_tone=0.3,
            conflict_risk=0.04,
        )

    def test_friend_with_effective_consent_is_still_settled(self):
        day = date(2026, 1, 9)
        conv = make_conv(
            msgs(day),
            {day: self._extraction(day)},
            consents=both_granted(LIN, ZHOU, SINCE),
            is_friend=True,
        )
        profiles = {LIN: ProfileState(LIN), ZHOU: ProfileState(ZHOU)}
        engine = SettlementEngine(profiles=profiles)
        result = engine.settle_day(T1, [conv], now=at(T1, 4, 0))
        self.assertEqual(result.conversations[0].status, "settled")
        self.assertNotIn("skipped_friend", result.conversations[0].status)
        self.assertEqual(result.counts.get("settled"), 1)
        self.assertEqual(result.counts.get("skipped_no_consent", 0), 0)
        self.assertIn((CID, day), engine.features)
        self.assertTrue(engine.features[(CID, day)].extraction_ok)
        self.assertIn(CID, engine.dynamics)
        self.assertGreater(engine.dynamics[CID].presence, 0.0)
        # 好友会话仍参与画像 / 短期状态更新
        self.assertIn("state.engagement", profiles[LIN].entries)
        self.assertIn("state.engagement", profiles[ZHOU].entries)
        self.assertGreaterEqual(engine.dynamics[CID].presence, DEFAULT_CONFIG.floor_presence)

    def test_friend_without_effective_consent_is_skipped(self):
        day = date(2026, 1, 9)
        # 单方同意：好友也要 skip（不建 feature / 不改画像 / 不建 dynamics）
        one_sided = make_conv(
            msgs(day),
            {day: self._extraction(day)},
            consents={LIN: granted_record(LIN, SINCE), ZHOU: ConsentRecord(ZHOU, "none")},
            is_friend=True,
        )
        engine = SettlementEngine()
        result = engine.settle_day(T1, [one_sided], now=at(T1, 4, 0))
        self.assertEqual(result.conversations[0].status, "skipped_no_consent")
        self.assertNotIn("skipped_friend", [c.status for c in result.conversations])
        self.assertEqual(engine.features, {})
        self.assertEqual(engine.dynamics, {})
        self.assertEqual(engine.profiles, {})

        # 双方都未同意：同样 skip
        none_consent = make_conv(
            msgs(day),
            {day: self._extraction(day)},
            consents={LIN: ConsentRecord(LIN, "none"), ZHOU: ConsentRecord(ZHOU, "none")},
            is_friend=True,
        )
        result2 = engine.settle_day(T1, [none_consent], now=at(T1, 4, 0))
        self.assertEqual(result2.conversations[0].status, "skipped_no_consent")
        self.assertEqual(engine.features, {})
        self.assertEqual(engine.dynamics, {})

    def test_friend_with_revoked_consent_is_frozen_not_settled(self):
        day = date(2026, 1, 9)
        T0 = date(2026, 1, 10)
        conv = make_conv(
            msgs(day),
            {day: self._extraction(day)},
            consents=both_granted(LIN, ZHOU, SINCE),
            is_friend=True,
        )
        engine = SettlementEngine(profiles={LIN: ProfileState(LIN), ZHOU: ProfileState(ZHOU)})
        engine.settle_day(T0, [conv], now=at(T0, 4, 0))
        dyn_before = engine.dynamics[CID]
        features_before = dict(engine.features)

        # 撤回 lin 的同意（好友关系不变）
        revoked = {
            LIN: revoked_record(LIN, at(date(2026, 1, 11), 10, 0), previous_granted_at=SINCE),
            ZHOU: granted_record(ZHOU, SINCE),
        }
        conv_revoked = make_conv(
            msgs(day) + msgs(date(2026, 1, 11)),
            {day: self._extraction(day), date(2026, 1, 11): self._extraction(date(2026, 1, 11))},
            consents=revoked,
            is_friend=True,
        )
        T2 = date(2026, 1, 12)
        result = engine.settle_day(T2, [conv_revoked], now=at(T2, 4, 0))
        self.assertEqual(result.conversations[0].status, "skipped_revoked")
        self.assertTrue(engine.dynamics[CID].is_frozen)
        self.assertEqual(engine.dynamics[CID].presence, dyn_before.presence)
        self.assertEqual(engine.dynamics[CID].opacity, dyn_before.opacity)
        self.assertEqual(engine.features, features_before)


class TestApiOutcomeMapping(unittest.TestCase):
    """内部 status 不改名；API 持久化/响应统一用 canonical SettlementConversationOutcome。"""

    T0 = date(2026, 1, 10)
    T2 = date(2026, 1, 12)

    def _settle_single(self, conv, day=T1):
        engine = SettlementEngine(profiles={LIN: ProfileState(LIN), ZHOU: ProfileState(ZHOU)})
        return engine.settle_day(day, [conv], now=at(day, 4, 0)).conversations[0]

    def _valid_extraction(self, day):
        return extraction(
            observations=[
                observation(LIN, "state.engagement", 0.8, 0.75, [m_id(day)], "state_signal"),
            ],
            engagement=0.8,
            emotional_tone=0.3,
            conflict_risk=0.04,
        )

    def _frozen_settlement(self):
        day = date(2026, 1, 9)
        conv = make_conv(
            msgs(day),
            {day: self._valid_extraction(day)},
            consents=both_granted(LIN, ZHOU, SINCE),
        )
        engine = SettlementEngine(profiles={LIN: ProfileState(LIN), ZHOU: ProfileState(ZHOU)})
        engine.settle_day(self.T0, [conv], now=at(self.T0, 4, 0))
        revoked = {
            LIN: revoked_record(LIN, at(date(2026, 1, 11), 10, 0), previous_granted_at=SINCE),
            ZHOU: granted_record(ZHOU, SINCE),
        }
        result = engine.settle_day(
            self.T2,
            [make_conv(msgs(day), {}, consents=revoked)],
            now=at(self.T2, 4, 0),
        )
        return result.conversations[0]

    def test_canonical_enum_values_are_locked(self):
        self.assertEqual(
            API_OUTCOMES,
            ("processed", "skipped_no_messages", "skipped_not_effective", "frozen", "failed"),
        )

    def test_processed_for_valid_extraction_friend_and_partial(self):
        day = date(2026, 1, 9)
        valid = self._valid_extraction(day)
        settled = self._settle_single(make_conv(msgs(day), {day: valid}))
        # 内部模型仍叫 settled；只有 API 投影是 processed
        self.assertEqual(settled.status, "settled")
        self.assertEqual(to_api_outcome(settled), "processed")
        r = to_api_result(settled)
        self.assertEqual(
            set(r),
            {
                "conversation_id", "consent_effective", "outcome", "message_count",
                "observations_written", "dynamics_updated", "dynamics_frozen", "note",
            },
        )
        self.assertEqual(r["outcome"], "processed")
        self.assertTrue(r["consent_effective"])
        self.assertTrue(r["dynamics_updated"])
        self.assertFalse(r["dynamics_frozen"])
        self.assertIsNone(r["note"])
        self.assertEqual(r["message_count"], 4)
        self.assertEqual(r["observations_written"], settled.observations_in_window)
        self.assertEqual(settled.extraction_attempted_days, 1)
        self.assertEqual(settled.extraction_succeeded_days, 1)

        # 好友 + 双方 effective：仍 processed（不是 skipped_friend）
        friend = self._settle_single(make_conv(msgs(day), {day: valid}, is_friend=True))
        self.assertEqual(friend.status, "settled")
        self.assertEqual(to_api_outcome(friend), "processed")

        # 未提供抽取（行为已处理，日特征 partial）→ processed；run 级 partial 由任务层决定
        partial = self._settle_single(make_conv(msgs(day), {}))
        self.assertGreater(partial.eligible_message_count, 0)
        self.assertEqual(partial.extraction_attempted_days, 0)
        self.assertEqual(to_api_outcome(partial), "processed")

    def test_settled_without_eligible_messages_maps_skipped_no_messages(self):
        # 内部仍 settled（会按静默重算动态），API outcome = skipped_no_messages
        settled = self._settle_single(make_conv([], {}, consents=both_granted(LIN, ZHOU, SINCE)))
        self.assertEqual(settled.status, "settled")
        self.assertEqual(settled.eligible_message_count, 0)
        self.assertEqual(settled.features_in_window, 0)
        self.assertEqual(to_api_outcome(settled), "skipped_no_messages")
        r = to_api_result(settled)
        self.assertEqual(r["outcome"], "skipped_no_messages")
        self.assertEqual(r["message_count"], 0)
        self.assertTrue(r["dynamics_updated"])  # 参考实现仍重算了动态（静默/宽限期）

        # 只有窗口外 / effective_since 之前的消息：同样 skipped_no_messages
        outside = self._settle_single(
            make_conv(msgs(date(2026, 1, 2)), {}, consents=both_granted(LIN, ZHOU, SINCE))
        )
        self.assertEqual(outside.eligible_message_count, 0)
        self.assertEqual(to_api_outcome(outside), "skipped_no_messages")

    def test_skipped_no_consent_maps_skipped_not_effective(self):
        one_sided = self._settle_single(
            make_conv(
                msgs(date(2026, 1, 9)),
                consents={LIN: granted_record(LIN, SINCE), ZHOU: ConsentRecord(ZHOU, "none")},
            )
        )
        self.assertEqual(one_sided.status, "skipped_no_consent")
        self.assertEqual(to_api_outcome(one_sided), "skipped_not_effective")
        r = to_api_result(one_sided)
        self.assertFalse(r["consent_effective"])
        self.assertFalse(r["dynamics_updated"])
        self.assertFalse(r["dynamics_frozen"])
        self.assertEqual(r["message_count"], 0)

    def test_revoked_maps_frozen_only_when_dynamics_row_exists(self):
        frozen = self._frozen_settlement()
        self.assertEqual(frozen.status, "skipped_revoked")
        self.assertEqual(to_api_outcome(frozen), "frozen")
        r = to_api_result(frozen)
        self.assertEqual(r["outcome"], "frozen")
        self.assertFalse(r["consent_effective"])
        self.assertFalse(r["dynamics_updated"])
        self.assertTrue(r["dynamics_frozen"])

        # 从未结算过 → 没有可冻结的 dynamics 行：内部 skipped_revoked，
        # API 按 contract-notes「effective=false 无 dynamics 行 → skipped_not_effective」映射
        revoked = {
            LIN: revoked_record(LIN, at(date(2026, 1, 11), 10, 0), previous_granted_at=SINCE),
            ZHOU: granted_record(ZHOU, SINCE),
        }
        never = self._settle_single(
            make_conv(msgs(date(2026, 1, 9)), {}, consents=revoked), day=self.T2
        )
        self.assertEqual(never.status, "skipped_revoked")
        self.assertIsNone(never.dynamics)
        self.assertEqual(to_api_outcome(never), "skipped_not_effective")
        self.assertFalse(to_api_result(never)["dynamics_frozen"])

    def test_extraction_failure_maps_failed_and_mixed_maps_processed(self):
        # 窗口内尝试抽取但全部失败（无成功、无观测）→ failed；行为信号仍已计算
        invalid = load_fixture("extraction_invalid_evidence.json")
        bad_day = date(2026, 1, 6)
        failed = self._settle_single(make_conv(msgs(bad_day), {bad_day: invalid}))
        self.assertEqual(failed.status, "settled")
        self.assertEqual(failed.extraction_attempted_days, 1)
        self.assertEqual(failed.extraction_succeeded_days, 0)
        self.assertEqual(failed.observations_in_window, 0)
        self.assertEqual(len(failed.extraction_failed_days), 1)
        self.assertEqual(to_api_outcome(failed), "failed")
        r = to_api_result(failed)
        self.assertEqual(r["outcome"], "failed")
        self.assertTrue(r["consent_effective"])
        self.assertEqual(r["message_count"], 4)
        self.assertEqual(r["observations_written"], 0)

        # 部分日成功 + 部分日失败 → processed；失败细节在 extraction_failed_days / 日特征 failed
        # （不是 API outcome 的 partial；run 级 job status 可由任务层置 partial）
        valid = load_fixture("extraction_2026-01-05.json")
        mixed = self._settle_single(
            make_conv(
                msgs(date(2026, 1, 5)) + msgs(bad_day),
                {date(2026, 1, 5): valid, bad_day: invalid},
            )
        )
        self.assertEqual(mixed.status, "settled")
        self.assertEqual(mixed.extraction_attempted_days, 2)
        self.assertEqual(mixed.extraction_succeeded_days, 1)
        self.assertEqual(len(mixed.extraction_failed_days), 1)
        self.assertGreater(mixed.observations_in_window, 0)
        self.assertEqual(to_api_outcome(mixed), "processed")
        self.assertNotIn(to_api_outcome(mixed), ("partial",))

    def test_processing_failure_flag_maps_failed_and_totals(self):
        manual = ConversationSettlement(conversation_id="c_manual", status="settled", failed=True)
        self.assertEqual(to_api_outcome(manual), "failed")
        r = to_api_result(manual)
        self.assertEqual(r["outcome"], "failed")
        self.assertTrue(r["consent_effective"])   # 读取时 effective 快照
        self.assertFalse(r["dynamics_updated"])   # 处理异常，未更新动态
        with self.assertRaises(ValueError):
            to_api_outcome(ConversationSettlement(conversation_id="c_x", status="mystery"))

        day = date(2026, 1, 9)
        processed = self._settle_single(make_conv(msgs(day), {day: self._valid_extraction(day)}))
        no_messages = self._settle_single(make_conv([], {}, consents=both_granted(LIN, ZHOU, SINCE)))
        not_effective = self._settle_single(
            make_conv(
                msgs(day),
                consents={LIN: granted_record(LIN, SINCE), ZHOU: ConsentRecord(ZHOU, "none")},
            )
        )
        frozen = self._frozen_settlement()
        totals = to_api_outcome_totals([processed, no_messages, not_effective, frozen, manual])
        self.assertEqual(
            totals,
            {
                "conversations_total": 5,
                "processed": 1,
                "skipped": 2,   # skipped_no_messages + skipped_not_effective
                "frozen": 1,
                "failed": 1,
            },
        )


class TestGracePeriod(unittest.TestCase):
    def test_new_conversation_gets_grace_period(self):
        created = datetime(2026, 1, 9, 20, 0)
        conv = make_conv([], {}, consents=both_granted(LIN, ZHOU, created), created_at=created)
        engine = SettlementEngine()
        engine.settle_day(T1, [conv], now=at(T1, 4, 0))
        dyn = engine.dynamics[CID]
        self.assertTrue(dyn.grace_active)
        self.assertAlmostEqual(dyn.presence, 0.6)  # grace_presence 地板
        self.assertAlmostEqual(dyn.opacity, 0.2 + 0.8 * 0.6)
        self.assertGreaterEqual(dyn.presence, DEFAULT_CONFIG.floor_presence)

        # 宽限期过后（created Jan 9 -> Jan 13 结算 age=4）：正常公式，但仍有地板
        later = date(2026, 1, 13)
        conv_late = make_conv([], {}, consents=both_granted(LIN, ZHOU, created), created_at=created)
        engine.settle_day(later, [conv_late], now=at(later, 4, 0))
        dyn_late = engine.dynamics[CID]
        self.assertFalse(dyn_late.grace_active)
        self.assertLess(dyn_late.presence, 0.6)
        self.assertGreaterEqual(dyn_late.presence, DEFAULT_CONFIG.floor_presence)
        self.assertGreaterEqual(dyn_late.opacity, DEFAULT_CONFIG.opacity_floor)


if __name__ == "__main__":
    unittest.main()
