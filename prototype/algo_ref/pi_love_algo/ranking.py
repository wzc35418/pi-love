"""推荐排序：π_u 混合、探索名额、曝光冷却与候选池排除（参考实现）。

对应 algorithm-spec.md 第 9.4 节，计划书 6.6.4 / 6.7。

- 候选必须先通过底线 gate（含可见性排除：好友、已有会话、本人隐藏/结束）与曝光冷却。
- S(u,v) = π_u * C(u,v) + (1 - π_u) * K(u,v)；按 S 从高到低取利用名额。
- 探索名额从「剩余合格候选」中选：优先画像不确定（置信度低）、曝光次数少、id 稳定兜底；
  探索候选同样必须通过底线。
- 探索名额均匀穿插在最终列表里（不是全部堆在末尾）。
- 输出对象含内部分数，只供服务端排序；对外 DTO 由 dto.py 生成，绝不包含分数。
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from .config import AlgoConfig, DEFAULT_CONFIG
from .dimensions import REGISTRY, DimensionDef, clamp
from .preferences import (
    PreferenceEvidence,
    allocate_slots,
    compute_pi_u,
    explore_ratio,
    recommendation_budget,
    stated_preference_from_similarity,
    user_confidence,
)
from .profile import ProfileState, profile_summary
from .questions import onboarding_dimension_keys
from .scoring import GATE_COOLDOWN, GateContext, MatchScore, score_pair


@dataclass(frozen=True)
class RankedItem:
    candidate_id: str
    mode: str            # exploit | explore
    score: float         # 内部 S（绝不对外）
    c: float
    k: float
    pi: float
    gate_reasons: Tuple[str, ...] = ()


@dataclass(frozen=True)
class RecommendationPlan:
    viewer_id: str
    requested_n: int
    user_confidence: float
    explore_ratio: float
    exploit_slots: int
    explore_slots: int
    items: Tuple[RankedItem, ...]
    excluded: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)


def interleave_explore(
    exploit_items: Sequence[RankedItem],
    explore_items: Sequence[RankedItem],
    total_n: int,
) -> List[RankedItem]:
    """把探索名额均匀穿插到利用名额中（确定性位置，无随机）。"""
    if total_n <= 0:
        return []
    exploit = list(exploit_items)
    explore = list(explore_items[:total_n])
    e = len(explore)
    if e == 0:
        return exploit[:total_n]
    positions: List[int] = []
    for k in range(e):
        pos = int(round((k + 1) * total_n / (e + 1))) - 1
        pos = max(0, min(total_n - 1, pos))
        while pos in positions:
            pos = (pos + 1) % total_n
        positions.append(pos)
    positions.sort()
    out: List[Optional[RankedItem]] = [None] * total_n
    for pos, item in zip(positions, explore):
        out[pos] = item
    it = iter(exploit)
    for i in range(total_n):
        if out[i] is None:
            out[i] = next(it)
    return [item for item in out if item is not None]


def build_recommendation_plan(
    viewer_id: str,
    candidate_ids: Sequence[str],
    profiles: Mapping[str, ProfileState],
    ctx: GateContext,
    *,
    cfg: AlgoConfig = DEFAULT_CONFIG,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    stated_preference: float = 0.0,
    stated_similarity: Optional[float] = None,
    preference_evidence: Optional[PreferenceEvidence] = None,
    effective_sessions: int = 0,
    today: Optional[date] = None,
    last_exposed_day: Optional[Mapping[str, date]] = None,
    exposure_counts: Optional[Mapping[str, int]] = None,
    opened_candidates: Optional[Sequence[str]] = None,
) -> RecommendationPlan:
    """生成一名用户的推荐计划（内部含分数，仅供服务端排序）。

    偏好入参二选一（都只影响 π_u 先验）：
    - `stated_preference` ∈ [-1,1]：算法内部口径，+1=更想认识相近的人，-1=更想认识互补的人；
    - `stated_similarity` ∈ [0,1]：API/DB `matching_preference.stated_similarity` 口径，
      0=更想认识相近的人，0.5=中性，1=更想认识互补的人；提供时优先于 stated_preference，
      映射为 stated_preference = 1 - 2 * stated_similarity。
    """
    reg = REGISTRY if registry is None else registry
    today = today or date.today()
    if stated_similarity is not None:
        effective_stated_preference = stated_preference_from_similarity(stated_similarity)
    else:
        effective_stated_preference = stated_preference
    opened = set(opened_candidates or ())
    exposure_counts = exposure_counts or {}
    last_exposed_day = last_exposed_day or {}
    onboarding_keys = onboarding_dimension_keys(reg)

    viewer_profile = profiles.get(viewer_id) or ProfileState(viewer_id)
    viewer_summary = profile_summary(
        viewer_profile, registry=reg, onboarding_keys=onboarding_keys, cfg=cfg
    )
    u_conf = user_confidence(viewer_summary, effective_sessions, cfg)
    ratio = explore_ratio(u_conf, cfg)
    budget = recommendation_budget(u_conf, cfg)
    pi = compute_pi_u(effective_stated_preference, preference_evidence, cfg)

    excluded: Dict[str, Tuple[str, ...]] = {}
    eligible: List[MatchScore] = []
    seen = set()
    for cand in candidate_ids:
        if cand == viewer_id or cand in seen:
            continue
        seen.add(cand)
        score = score_pair(
            viewer_id,
            cand,
            profiles,
            ctx,
            pi_u=pi,
            include_visibility=True,
            registry=reg,
            cfg=cfg,
        )
        if not score.gate.passed:
            excluded[cand] = score.gate.reasons
            continue
        # 曝光冷却：同一候选 N 天内不重复推，除非对方打开了会话 / 加了好友
        last = last_exposed_day.get(cand)
        if last is not None and cand not in opened:
            if (today - last).days < cfg.exposure_cooldown_days:
                excluded[cand] = (GATE_COOLDOWN,)
                continue
        eligible.append(score)

    eligible.sort(key=lambda s: (-s.s, s.candidate_id))
    n = min(budget, len(eligible))
    if n <= 0:
        return RecommendationPlan(
            viewer_id=viewer_id,
            requested_n=budget,
            user_confidence=u_conf,
            explore_ratio=ratio,
            exploit_slots=0,
            explore_slots=0,
            items=(),
            excluded=excluded,
        )
    exploit_slots, explore_slots = allocate_slots(n, ratio, cfg)

    exploit_pick = eligible[:exploit_slots]
    remaining = eligible[exploit_slots:]

    # 探索：从「剩余合格候选」（含未进 top n 的候选）中优先画像不确定（置信度低）、
    # 曝光次数少、id 稳定；探索候选同样必须通过底线与冷却。
    def candidate_conf(cid: str) -> float:
        prof = profiles.get(cid) or ProfileState(cid)
        summary = profile_summary(prof, registry=reg, onboarding_keys=onboarding_keys, cfg=cfg)
        return float(summary["profile_confidence"])

    explore_pick: List[MatchScore] = []
    if explore_slots > 0 and remaining:
        ordered = sorted(
            remaining,
            key=lambda s: (
                round(candidate_conf(s.candidate_id), 6),
                int(exposure_counts.get(s.candidate_id, 0)),
                s.candidate_id,
            ),
        )
        explore_pick = ordered[:explore_slots]
    # 若剩余候选不足，探索名额让回给利用名额
    shortfall = explore_slots - len(explore_pick)
    if shortfall > 0:
        extra = [s for s in eligible if s not in exploit_pick and s not in explore_pick][:shortfall]
        exploit_pick = exploit_pick + extra

    def to_item(score: MatchScore, mode: str) -> RankedItem:
        return RankedItem(
            candidate_id=score.candidate_id,
            mode=mode,
            score=score.s,
            c=score.c,
            k=score.k,
            pi=score.pi,
        )

    exploit_items = [to_item(s, "exploit") for s in exploit_pick]
    explore_items = [to_item(s, "explore") for s in explore_pick]
    total = len(exploit_items) + len(explore_items)
    items = interleave_explore(exploit_items, explore_items, total)
    return RecommendationPlan(
        viewer_id=viewer_id,
        requested_n=budget,
        user_confidence=u_conf,
        explore_ratio=ratio,
        exploit_slots=len(exploit_items),
        explore_slots=len(explore_items),
        items=tuple(items),
        excluded=excluded,
    )


__all__ = [
    "RankedItem",
    "RecommendationPlan",
    "build_recommendation_plan",
    "interleave_explore",
]
