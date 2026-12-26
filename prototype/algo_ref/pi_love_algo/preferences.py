"""每个用户的相近 / 互补权重 π_u、探索配额与推荐量（参考实现）。

对应 algorithm-spec.md 第 9 节，计划书 6.7 / 6.13。

- 用户明确表达的「更想认识相近 / 互补的人」只影响先验 prior_u，不直接决定结果。
- 行为证据：对相近型 / 互补型曝光的后续结果做 Beta 计数；样本足够时以 Beta 后验均值
  （经收缩）更新 π_u。48h 不启用在线学习，只记录快照；本模块提供 P2 预留的纯函数。
- 探索比例随用户成熟度（画像置信度 + 有效会话数）从约 0.5 降到 0.1 下限；
  推荐量从约 12 个收窄到 5 个左右。
- **与 API/DB 字段对齐**：API `matching_preference.stated_similarity` ∈ [0,1]
  （0 = 更想认识相近的人，0.5 = 中性，1 = 更想认识互补的人）；
  算法内部 `stated_preference` ∈ [-1,1]（+1 = 更想认识相近的人，-1 = 更想认识互补的人）。
  映射：`stated_preference = 1 - 2 * stated_similarity`（互为可逆）。
  该偏好只作 π_u 先验，不进入画像维度、不作为硬门控、不对外展示。
"""
from dataclasses import dataclass
from math import floor
from typing import Mapping, Optional

from .config import AlgoConfig, DEFAULT_CONFIG
from .dimensions import clamp
from .profile import logit, sigmoid


# API/DB：user_matching_preferences.stated_similarity 的取值约定（0=相近，0.5=中性，1=互补）
STATED_SIMILARITY_MIN = 0.0
STATED_SIMILARITY_NEUTRAL = 0.5
STATED_SIMILARITY_MAX = 1.0


def stated_preference_from_similarity(stated_similarity: float) -> float:
    """把 API/DB 的 `matching_preference.stated_similarity` 映射为算法内部 `stated_preference`。

    API：0 = 更想认识相近的人；0.5 = 中性；1 = 更想认识互补的人。
    内部：+1 = 更想认识相近的人；0 = 中性；-1 = 更想认识互补的人。
    映射：stated_preference = 1 - 2 * stated_similarity（0 -> +1, 0.5 -> 0, 1 -> -1）。
    输入会被 clamp 到 [0,1]；无行 / 缺省时按 0.5（中性）处理。
    """
    sim = clamp(float(stated_similarity), STATED_SIMILARITY_MIN, STATED_SIMILARITY_MAX)
    return clamp(1.0 - 2.0 * sim, -1.0, 1.0)


def stated_similarity_from_preference(stated_preference: float) -> float:
    """逆映射：内部 stated_preference -> API stated_similarity（用于写库 / 展示同步）。"""
    pref = clamp(float(stated_preference), -1.0, 1.0)
    return clamp((1.0 - pref) / 2.0, STATED_SIMILARITY_MIN, STATED_SIMILARITY_MAX)


@dataclass(frozen=True)
class PreferenceEvidence:
    """相近 / 互补曝光的 Beta 计数（P2 预留；48h 只记录、不学习）。"""

    similar_positive: int = 0
    similar_total: int = 0
    complement_positive: int = 0
    complement_total: int = 0

    def __post_init__(self) -> None:
        for name in ("similar_positive", "complement_positive"):
            pos = getattr(self, name)
            total = self.similar_total if name == "similar_positive" else self.complement_total
            if pos < 0 or total < 0 or pos > total:
                raise ValueError("invalid preference evidence: %s" % name)

    @property
    def total(self) -> int:
        return self.similar_total + self.complement_total


def compute_pi_u(
    stated_preference: float = 0.0,
    evidence: Optional[PreferenceEvidence] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> float:
    """π_u ∈ [pi_min, pi_max]，越接近 1 越偏相近。

    stated_preference ∈ [-1, 1]（-1=更想认识互补的人，+1=更想认识相近的人）。
    prior_u = clip(0.5 + beta * stated_preference, 0.05, 0.95)
    π_u = clip(sigmoid(logit(prior_u) + behavior_evidence), pi_min, pi_max)
    """
    stated = clamp(float(stated_preference), -1.0, 1.0)
    prior = clamp(0.5 + cfg.beta_stated * stated, 0.05, 0.95)

    behavior = 0.0
    if evidence is not None and evidence.total >= cfg.min_learning_samples:
        r_sim = (evidence.similar_positive + cfg.beta_prior_a) / (
            evidence.similar_total + cfg.beta_prior_a + cfg.beta_prior_b
        )
        r_comp = (evidence.complement_positive + cfg.beta_prior_a) / (
            evidence.complement_total + cfg.beta_prior_a + cfg.beta_prior_b
        )
        behavior = cfg.behavior_strength * (r_sim - r_comp)

    pi = sigmoid(logit(prior) + behavior)
    return clamp(pi, cfg.pi_min, cfg.pi_max)


def compute_pi_u_from_similarity(
    stated_similarity: float = STATED_SIMILARITY_NEUTRAL,
    evidence: Optional[PreferenceEvidence] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> float:
    """直接用 API/DB 的 `matching_preference.stated_similarity`（0=相近，0.5=中性，1=互补）计算 π_u。"""
    return compute_pi_u(stated_preference_from_similarity(stated_similarity), evidence, cfg)


def user_confidence(
    summary: Mapping[str, object],
    effective_sessions: int = 0,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> float:
    """用户成熟度（0..1）：画像置信度 + 已产生有效结算的会话数。"""
    profile_conf = clamp(float(summary.get("profile_confidence", 0.0)))
    sessions = clamp(float(max(0, effective_sessions)) / float(max(1, cfg.session_saturation)))
    w = clamp(cfg.user_conf_profile_weight)
    return clamp(w * profile_conf + (1.0 - w) * sessions)


def explore_ratio(confidence: float, cfg: AlgoConfig = DEFAULT_CONFIG) -> float:
    """探索名额比例：新用户约 explore_ratio_max，成熟后降到 explore_ratio_min。"""
    c = clamp(float(confidence))
    ratio = cfg.explore_ratio_max - (cfg.explore_ratio_max - cfg.explore_ratio_min) * c
    return clamp(ratio, cfg.explore_ratio_min, cfg.explore_ratio_max)


def recommendation_budget(confidence: float, cfg: AlgoConfig = DEFAULT_CONFIG) -> int:
    """每日推荐量：N = round(N_min + (N_max - N_min) * (1 - confidence))。"""
    c = clamp(float(confidence))
    raw = cfg.rec_n_min + (cfg.rec_n_max - cfg.rec_n_min) * (1.0 - c)
    n = int(floor(raw + 0.5))
    return max(cfg.rec_n_min, min(cfg.rec_n_max, n))


def allocate_slots(n: int, ratio: float, cfg: AlgoConfig = DEFAULT_CONFIG) -> tuple:
    """把 n 个名额拆成 (exploit_slots, explore_slots)。

    当 n > 0 且 ratio > 0 时至少保留 1 个探索名额（保证探索机制存在）。
    """
    if n <= 0:
        return (0, 0)
    if n == 1:
        return (1, 0)
    r = clamp(ratio, 0.0, 1.0)
    if r <= 0:
        return (n, 0)
    explore = int(floor(n * r + 0.5))
    explore = max(1, min(n - 1, explore))
    return (n - explore, explore)


__all__ = [
    "PreferenceEvidence",
    "STATED_SIMILARITY_MAX",
    "STATED_SIMILARITY_MIN",
    "STATED_SIMILARITY_NEUTRAL",
    "allocate_slots",
    "compute_pi_u",
    "compute_pi_u_from_similarity",
    "explore_ratio",
    "recommendation_budget",
    "stated_preference_from_similarity",
    "stated_similarity_from_preference",
    "user_confidence",
]
