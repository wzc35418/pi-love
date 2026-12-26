"""每日结算：7 天滑动窗口、同意门控、撤回冻结、幂等与画像更新（参考实现）。

对应 algorithm-spec.md 第 7 节，计划书 6.4 / 6.5 / 2.4。

核心口径（与本轮确认一致）：
- 结算日 T 的窗口 = T-7 ～ T-1 共 7 个完整自然日；窗口不含当天。
- 只处理「双方有效同意」的会话；未同意 / 单方同意不进结算（不产生派生）。
- effective_since = max(两人 granted_at)；只有 created_at >= effective_since 且落在窗口内的
  消息才参与行为统计 / 抽取证据校验。
- A7 = 7 天每日行为分平均，**沉默日按 0 计**。
- L7 = 只在有成功抽取结果的日子上平均（**不把沉默当作价值冲突**）。
- 撤回：不新增 / 不更新该对话的派生；dynamics 只标记 is_frozen / frozen_at，值冻结在最后一次结果；
  已有派生特征保留、不删除、不回溯；普通聊天不受影响。
- 重新同意：effective_since 前移，只处理恢复时点之后的新消息；撤回期间的消息不补算。
- 幂等：同一结算日重复触发直接返回既有结果（idempotent_replay=True），不重复更新画像 / 动态；
  日特征唯一键 (conversation_id, feature_date)，成功抽取的日特征不会被覆盖。
- LLM 失败 / 输出非法：行为信号照常计算，该会话标记 partial / failed；L7 跳过该日；
  下一次结算若拿到合法抽取结果，可补齐该日抽取，不覆盖已有成功结果。
"""
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time as dtime, timedelta
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .config import AlgoConfig, DEFAULT_CONFIG, FEATURE_VERSION
from .consent import ConsentRecord, effective_consent
from .daily_signals import BehaviorDay, Message, daily_behavior, daily_quality
from .dimensions import REGISTRY, DimensionDef
from .dynamics import Dynamics, build_dynamics
from .extraction import ConversationState, ExtractionResult, validate_extraction
from .profile import (
    DimensionObservation,
    ProfileState,
    apply_long_term_update,
    apply_short_term_update,
    gate_observations,
)


# ---------------------------------------------------------------------------
# 输入 / 输出对象
# ---------------------------------------------------------------------------
@dataclass
class ConversationSnapshot:
    id: str
    user_ids: Tuple[str, str]
    created_at: datetime
    consents: Mapping[str, ConsentRecord] = field(default_factory=dict)
    messages: Sequence[Message] = field(default_factory=tuple)
    # 日期 -> 原始 LLM 输出（dict 或 JSON 字符串）；真实系统中由抽取步骤写入
    extractions: Mapping[date, Any] = field(default_factory=dict)
    # 是否已是好友：只影响会话卡片展示（置顶、不淡化）与推荐池排除；
    # 不改变匹配同意 / 结算口径——好友且双方 effective 仍参与抽取/结算（画像、短期状态），
    # 好友但未有效同意则同样 skip（不新增 skipped_friend 结果）。
    is_friend: bool = False


@dataclass(frozen=True)
class DailyFeature:
    conversation_id: str
    feature_date: date
    behavior: BehaviorDay
    behavior_score: float          # A_d
    extraction_present: bool
    extraction_ok: bool
    extraction_errors: Tuple[str, ...]
    observations: Tuple[DimensionObservation, ...]
    conversation_state: Optional[ConversationState]
    quality_score: Optional[float]  # L_d；没有成功抽取则为 None
    topics: Tuple[str, ...]
    consent_epoch_started_at: datetime
    status: str                    # extracted | partial | failed

    @property
    def a_d(self) -> float:
        return self.behavior_score

    @property
    def l_d(self) -> Optional[float]:
        return self.quality_score


@dataclass(frozen=True)
class ConversationSettlement:
    """单个会话的内部结算结果（内部状态名，不直接落 API）。

    `status` 是**内部模型**：settled | skipped_no_consent | skipped_revoked
    （不为了 API 重命名）。写入 API / job_runs.stats 前请用 `to_api_outcome()` /
    `to_api_result()` 转成 canonical `SettlementConversationOutcome`
    （processed | skipped_no_messages | skipped_not_effective | frozen | failed）。
    """

    conversation_id: str
    status: str                   # 内部：settled | skipped_no_consent | skipped_revoked
    features_created: int = 0
    features_in_window: int = 0
    observations_in_window: int = 0
    # 本次结算窗口内、created_at >= effective_since 且发送者为参与者的消息数（API message_count 口径）
    eligible_message_count: int = 0
    # 窗口内已尝试过 LLM 抽取的日数（含成功 / 失败）；用于映射 failed / skipped_no_messages
    extraction_attempted_days: int = 0
    # 窗口内抽取成功的日数
    extraction_succeeded_days: int = 0
    long_updated: Tuple[str, ...] = ()
    short_updated: Tuple[str, ...] = ()
    extraction_failed_days: Tuple[date, ...] = ()
    extraction_retried: int = 0
    dynamics: Optional[Dynamics] = None
    note: str = ""
    # 单会话处理异常标记（参考实现不主动抛；生产 adapter 捕获异常 / 写库失败时置 True → failed）
    failed: bool = False


@dataclass(frozen=True)
class DayResult:
    day: date
    idempotent_replay: bool
    conversations: Tuple[ConversationSettlement, ...]
    counts: Mapping[str, int]
    feature_version: str = FEATURE_VERSION


# ---------------------------------------------------------------------------
# 与 API SettlementConversationOutcome 的映射（canonical enum，勿把内部状态名写 API）
# ---------------------------------------------------------------------------
API_OUTCOME_PROCESSED = "processed"
API_OUTCOME_SKIPPED_NO_MESSAGES = "skipped_no_messages"
API_OUTCOME_SKIPPED_NOT_EFFECTIVE = "skipped_not_effective"
API_OUTCOME_FROZEN = "frozen"
API_OUTCOME_FAILED = "failed"
API_OUTCOMES: Tuple[str, ...] = (
    API_OUTCOME_PROCESSED,
    API_OUTCOME_SKIPPED_NO_MESSAGES,
    API_OUTCOME_SKIPPED_NOT_EFFECTIVE,
    API_OUTCOME_FROZEN,
    API_OUTCOME_FAILED,
)


def to_api_outcome(settlement: ConversationSettlement) -> str:
    """内部 ConversationSettlement → API `SettlementConversationOutcome`（canonical enum）。

    映射规则（详见 spec §7.10）：
    - 内部 `failed=True` 或 `status="failed"`（单会话处理异常 / 写库失败）→ `failed`；
    - `status="skipped_no_consent"`（无/单方同意、未到生效时间）→ `skipped_not_effective`；
    - `status="skipped_revoked"`：有 dynamics 行（已冻结在最后一次结果）→ `frozen`；
      无 dynamics 行（从未结算过，没有可冻结的结果）→ `skipped_not_effective`
      （对齐 contract-notes：effective=false 时「有 dynamics 行 → frozen；无 dynamics 行 → skipped_not_effective」）；
    - `status="settled"`：
      * 窗口内已尝试 LLM 抽取、但全部尝试日都失败（`extraction_attempted_days>0`
        且 `extraction_succeeded_days==0` 且无观测）→ `failed`（行为信号仍已计算；
        日特征为 failed / partial；run 级状态可由任务层置 partial；下次结算可重试）；
      * 窗口内无合格消息（`eligible_message_count==0`）且窗口内没有任何可用日特征
        （`features_in_window==0`，因此既无行为也无抽取）→ `skipped_no_messages`；
      * 其余（有合格消息 / 有窗口内行为或旧派生证据参与本次结算；含部分抽取失败、
        LLM 不可用未尝试但行为已处理）→ `processed`；部分失败细节见
        `extraction_failed_days` 与日特征 `status=failed/partial`，由任务层决定 run 级 `partial`。
    - 未知内部 status → 抛 ValueError（不静默落成 API 值）。
    """
    if settlement.failed or settlement.status == "failed":
        return API_OUTCOME_FAILED
    if settlement.status == "skipped_no_consent":
        return API_OUTCOME_SKIPPED_NOT_EFFECTIVE
    if settlement.status == "skipped_revoked":
        # 对齐 API：有 dynamics 行 → frozen；没有可冻结的行 → skipped_not_effective
        return (
            API_OUTCOME_FROZEN
            if settlement.dynamics is not None
            else API_OUTCOME_SKIPPED_NOT_EFFECTIVE
        )
    if settlement.status == "settled":
        if (
            settlement.extraction_attempted_days > 0
            and settlement.extraction_succeeded_days == 0
            and settlement.observations_in_window == 0
        ):
            return API_OUTCOME_FAILED
        if settlement.eligible_message_count == 0 and settlement.features_in_window == 0:
            return API_OUTCOME_SKIPPED_NO_MESSAGES
        return API_OUTCOME_PROCESSED
    raise ValueError("unknown settlement status: %r" % (settlement.status,))


def to_api_outcome_totals(
    settlements: Iterable[ConversationSettlement],
) -> Dict[str, int]:
    """按 API `SettlementTotals` 口径汇总：conversations_total / processed / skipped / frozen / failed。

    `skipped` = skipped_no_messages + skipped_not_effective；conversations_total 含全部会话。
    """
    outcomes = [to_api_outcome(s) for s in settlements]
    return {
        "conversations_total": len(outcomes),
        "processed": outcomes.count(API_OUTCOME_PROCESSED),
        "skipped": outcomes.count(API_OUTCOME_SKIPPED_NO_MESSAGES)
        + outcomes.count(API_OUTCOME_SKIPPED_NOT_EFFECTIVE),
        "frozen": outcomes.count(API_OUTCOME_FROZEN),
        "failed": outcomes.count(API_OUTCOME_FAILED),
    }


def to_api_result(settlement: ConversationSettlement) -> Dict[str, Any]:
    """内部结果 → API `SettlementConversationResult` 子集（canonical enum）。

    字段命名对齐 openapi 的结算结果（conversation_id / consent_effective / outcome /
    message_count / observations_written / dynamics_updated / dynamics_frozen / note）。
    生产持久化 / 响应以 canonical outcome 为准；参考实现的内部 status 不对外。
    """
    outcome = to_api_outcome(settlement)
    dyn = settlement.dynamics
    # API consent_effective = 结算读取时该会话的 effective 快照；只有内部 settled 曾通过同意门控
    consent_effective = settlement.status == "settled"
    return {
        "conversation_id": settlement.conversation_id,
        "consent_effective": consent_effective,
        "outcome": outcome,
        "message_count": settlement.eligible_message_count,
        "observations_written": settlement.observations_in_window,
        "dynamics_updated": consent_effective and not settlement.failed,
        "dynamics_frozen": bool(dyn is not None and dyn.is_frozen),
        "note": settlement.note or None,
    }


# ---------------------------------------------------------------------------
# 窗口
# ---------------------------------------------------------------------------
def window_days(settlement_day: date) -> Tuple[date, ...]:
    """结算日 T 的 7 天窗口：T-7 ～ T-1（含两端），升序。"""
    return tuple(settlement_day - timedelta(days=k) for k in range(7, 0, -1))


# ---------------------------------------------------------------------------
# 引擎
# ---------------------------------------------------------------------------
class SettlementEngine:
    """参考实现的内存版结算引擎（生产应落库 + advisory lock + 事务隔离）。"""

    def __init__(
        self,
        *,
        cfg: AlgoConfig = DEFAULT_CONFIG,
        registry: Optional[Mapping[str, DimensionDef]] = None,
        profiles: Optional[Dict[str, ProfileState]] = None,
    ) -> None:
        self.cfg = cfg
        self.registry = REGISTRY if registry is None else registry
        self.profiles: Dict[str, ProfileState] = profiles if profiles is not None else {}
        self.features: Dict[Tuple[str, date], DailyFeature] = {}
        self.dynamics: Dict[str, Dynamics] = {}
        self.settled: Dict[date, DayResult] = {}
        self.run_log: List[DayResult] = []
        # 最近一次结算被跳过的会话状态（调试 / 日志用）
        self.skipped: Dict[str, str] = {}

    # ---- 内部：构建日特征 ----
    def _observations_from_result(
        self, conv: ConversationSnapshot, result: ExtractionResult, feature_epoch: datetime
    ) -> Tuple[DimensionObservation, ...]:
        obs = []
        for item in result.observations:
            obs.append(
                DimensionObservation(
                    user_id=item.subject_user_id,
                    dimension_key=item.dimension_key,
                    value=item.value,
                    confidence=item.confidence,
                    day=None,  # 调用处填 feature_date
                    source="chat",
                    conversation_id=conv.id,
                    evidence_message_ids=item.evidence_message_ids,
                    kind=item.kind,
                )
            )
        return tuple(obs)

    def _build_feature(
        self,
        conv: ConversationSnapshot,
        feature_date: date,
        day_messages: Sequence[Message],
        eligible_message_ids: Iterable[str],
        ext_raw: Any,
        consent_since: datetime,
    ) -> DailyFeature:
        cfg = self.cfg
        behavior = daily_behavior(day_messages, feature_date, conv.user_ids, cfg)
        if ext_raw is not None:
            outcome = validate_extraction(
                ext_raw,
                registry=self.registry,
                participants=conv.user_ids,
                input_message_ids=eligible_message_ids,
                cfg=cfg,
            )
            if outcome.ok and outcome.result is not None:
                result = outcome.result
                obs = tuple(
                    replace(o, day=feature_date)
                    for o in self._observations_from_result(conv, result, consent_since)
                )
                state = result.conversation_state
                quality = daily_quality(state, cfg)
                return DailyFeature(
                    conversation_id=conv.id,
                    feature_date=feature_date,
                    behavior=behavior,
                    behavior_score=behavior.score,
                    extraction_present=True,
                    extraction_ok=True,
                    extraction_errors=(),
                    observations=obs,
                    conversation_state=state,
                    quality_score=quality,
                    topics=result.topics,
                    consent_epoch_started_at=consent_since,
                    status="extracted",
                )
            return DailyFeature(
                conversation_id=conv.id,
                feature_date=feature_date,
                behavior=behavior,
                behavior_score=behavior.score,
                extraction_present=True,
                extraction_ok=False,
                extraction_errors=outcome.errors,
                observations=(),
                conversation_state=None,
                quality_score=None,
                topics=(),
                consent_epoch_started_at=consent_since,
                status="failed",
            )
        return DailyFeature(
            conversation_id=conv.id,
            feature_date=feature_date,
            behavior=behavior,
            behavior_score=behavior.score,
            extraction_present=False,
            extraction_ok=False,
            extraction_errors=(),
            observations=(),
            conversation_state=None,
            quality_score=None,
            topics=(),
            consent_epoch_started_at=consent_since,
            status="partial",
        )

    def _apply_extraction_to_feature(
        self,
        existing: DailyFeature,
        feature_date: date,
        conv: ConversationSnapshot,
        result: ExtractionResult,
    ) -> DailyFeature:
        obs = tuple(
            replace(o, day=feature_date)
            for o in self._observations_from_result(conv, result, existing.consent_epoch_started_at)
        )
        state = result.conversation_state
        return replace(
            existing,
            extraction_present=True,
            extraction_ok=True,
            extraction_errors=(),
            observations=obs,
            conversation_state=state,
            quality_score=daily_quality(state, self.cfg),
            topics=result.topics,
            status="extracted",
        )

    # ---- 结算入口 ----
    def settle_day(
        self,
        day: date,
        conversations: Sequence[ConversationSnapshot],
        *,
        now: Optional[datetime] = None,
    ) -> DayResult:
        if day in self.settled:
            existing = self.settled[day]
            return replace(existing, idempotent_replay=True)

        now = now or datetime.combine(day, dtime(4, 0))
        window = window_days(day)
        window_set = set(window)
        counts: Counter = Counter()
        settlements: List[ConversationSettlement] = []

        for conv in conversations:
            # 好友关系（conv.is_friend）不改变匹配同意与结算：
            # effective 好友照常抽取/结算（画像、短期状态），未 effective 则 skip；
            # 好友只影响会话卡片（置顶、不淡化）与推荐池排除（该部分由 ranking/dto 负责）。
            participants = tuple(conv.user_ids)
            consent = effective_consent(participants, conv.consents, now)

            if not consent.effective:
                if consent.revoked:
                    old_dyn = self.dynamics.get(conv.id)
                    if old_dyn is not None:
                        # 冻结：只标记，不改 presence / opacity / order_key
                        self.dynamics[conv.id] = old_dyn.freeze(now)
                    self.skipped[conv.id] = "skipped_revoked"
                    counts["skipped_revoked"] += 1
                    settlements.append(
                        ConversationSettlement(
                            conversation_id=conv.id,
                            status="skipped_revoked",
                            dynamics=self.dynamics.get(conv.id),
                            note="revoked: no new derivation; existing derivation kept; dynamics frozen",
                        )
                    )
                else:
                    self.skipped[conv.id] = "skipped_no_consent"
                    counts["skipped_no_consent"] += 1
                    settlements.append(
                        ConversationSettlement(
                            conversation_id=conv.id,
                            status="skipped_no_consent",
                            dynamics=self.dynamics.get(conv.id),
                            note="no effective consent: not extracted / not scored",
                        )
                    )
                continue

            since = consent.since
            assert since is not None
            for uid in participants:
                self.profiles.setdefault(uid, ProfileState(uid))

            # 只有 effective_since 之后、落在窗口内、由参与者发出的消息才可被处理
            eligible = [
                m for m in conv.messages
                if since <= m.created_at
                and m.sender_id in participants
                and m.created_at.date() in window_set
            ]
            eligible_ids = {m.id for m in eligible}
            features_created = 0
            extraction_retried = 0
            extraction_failed_days: List[date] = []

            for wd in window:
                key = (conv.id, wd)
                existing_feature = self.features.get(key)
                day_msgs = [m for m in eligible if m.created_at.date() == wd]
                ext_raw = conv.extractions.get(wd)

                if existing_feature is None:
                    if not day_msgs:
                        # 沉默日 / 同意之前的日期：不建 feature（A=0；L 不参与；无派生写入）
                        continue
                    feature = self._build_feature(
                        conv, wd, day_msgs, eligible_ids, ext_raw, since
                    )
                    self.features[key] = feature
                    features_created += 1
                    if feature.status == "failed":
                        extraction_failed_days.append(wd)
                    elif feature.status == "partial":
                        counts["partial_features"] += 1
                    continue

                # 已有日特征：成功结果绝不覆盖（幂等 / 增量）；失败或缺失时可重试抽取
                if existing_feature.extraction_ok:
                    continue
                if not day_msgs:
                    continue
                if ext_raw is not None:
                    outcome = validate_extraction(
                        ext_raw,
                        registry=self.registry,
                        participants=participants,
                        input_message_ids=eligible_ids,
                        cfg=self.cfg,
                    )
                    if outcome.ok and outcome.result is not None:
                        self.features[key] = self._apply_extraction_to_feature(
                            existing_feature, wd, conv, outcome.result
                        )
                        extraction_retried += 1
                    else:
                        if (
                            existing_feature.status != "failed"
                            or existing_feature.extraction_errors != outcome.errors
                        ):
                            self.features[key] = replace(
                                existing_feature,
                                extraction_present=True,
                                status="failed",
                                extraction_errors=outcome.errors,
                            )
                        extraction_failed_days.append(wd)
                elif existing_feature.status == "failed":
                    extraction_failed_days.append(wd)

            window_features = [
                self.features[(conv.id, wd)]
                for wd in window
                if (conv.id, wd) in self.features
            ]

            # ---- A7 / L7 / mutual ----
            a7 = sum(f.behavior_score for f in window_features) / float(len(window))
            observed_quality = [f.quality_score for f in window_features if f.quality_score is not None]
            l7 = (sum(observed_quality) / len(observed_quality)) if observed_quality else 0.0
            mutual_score = sum(1 for f in window_features if f.behavior.mutual) / float(len(window))
            last_message_day = max(
                (f.feature_date for f in window_features if f.behavior.total > 0),
                default=None,
            )
            behavior_by_day = {
                f.feature_date: f.behavior for f in window_features if f.behavior.active
            }
            created_day = conv.created_at.date()
            dyn = build_dynamics(
                conversation_id=conv.id,
                computed_for_date=day,
                window_days=window,
                created_day=created_day,
                a7=a7,
                l7=l7,
                mutual_score=mutual_score,
                last_message_day=last_message_day,
                behavior_by_day=behavior_by_day,
                cfg=self.cfg,
            )
            self.dynamics[conv.id] = dyn

            # ---- 画像更新 ----
            all_obs = [o for f in window_features for o in f.observations]
            gated = gate_observations(
                all_obs,
                registry=self.registry,
                cfg=self.cfg,
                allowed_users=participants,
            )
            long_updated: List[str] = []
            short_updated: List[str] = []
            for uid in participants:
                prof = self.profiles[uid]
                long_obs = [o for o in gated.long_term if o.user_id == uid]
                short_obs = [o for o in gated.short_term if o.user_id == uid]
                if long_obs:
                    changes = apply_long_term_update(
                        prof, long_obs, day=day, registry=self.registry, cfg=self.cfg
                    )
                    long_updated.extend("%s:%s" % (uid, k) for k in sorted(changes))
                if short_obs:
                    changes_s = apply_short_term_update(
                        prof, short_obs, day=day, registry=self.registry, cfg=self.cfg
                    )
                    short_updated.extend("%s:%s" % (uid, k) for k in sorted(changes_s))

            counts["settled"] += 1
            counts["features_created"] += features_created
            counts["extraction_retried"] += extraction_retried
            counts["extraction_failed_days"] += len(extraction_failed_days)
            counts["long_updates"] += len(long_updated)
            counts["short_updates"] += len(short_updated)
            counts["observations_in_window"] += len(all_obs)

            settlements.append(
                ConversationSettlement(
                    conversation_id=conv.id,
                    status="settled",
                    features_created=features_created,
                    features_in_window=len(window_features),
                    observations_in_window=len(all_obs),
                    eligible_message_count=len(eligible),
                    extraction_attempted_days=sum(
                        1 for f in window_features if f.extraction_present
                    ),
                    extraction_succeeded_days=sum(
                        1 for f in window_features if f.extraction_ok
                    ),
                    long_updated=tuple(long_updated),
                    short_updated=tuple(short_updated),
                    extraction_failed_days=tuple(extraction_failed_days),
                    extraction_retried=extraction_retried,
                    dynamics=dyn,
                )
            )

        result = DayResult(
            day=day,
            idempotent_replay=False,
            conversations=tuple(settlements),
            counts=dict(counts),
        )
        self.settled[day] = result
        self.run_log.append(result)
        return result


__all__ = [
    "API_OUTCOMES",
    "API_OUTCOME_FAILED",
    "API_OUTCOME_FROZEN",
    "API_OUTCOME_PROCESSED",
    "API_OUTCOME_SKIPPED_NO_MESSAGES",
    "API_OUTCOME_SKIPPED_NOT_EFFECTIVE",
    "ConversationSettlement",
    "ConversationSnapshot",
    "DailyFeature",
    "DayResult",
    "SettlementEngine",
    "to_api_outcome",
    "to_api_outcome_totals",
    "to_api_result",
    "window_days",
]
