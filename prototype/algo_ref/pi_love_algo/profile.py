"""画像表示、置信度聚合与阈值门控（参考实现）。

对应 algorithm-spec.md 第 4、5 节，计划书 6.2 / 6.4 / 6.5。

- 画像 = user_profiles.long_term / short_term 的稀疏映射，value 一律归一化到 [0,1]。
- 每条画像证据是 DimensionObservation；缺失维度是「未知」，不是 0。
- 置信度门控：
  - 单日观测 confidence < 0.6 -> 丢弃（不参与打分；生产可放影子缓存）；
  - 短期状态（state.*，layer=short）confidence >= 0.6 -> 进入短期状态（7 天半衰期平滑）；
  - 长期画像（layer=long）confidence >= 0.8 且跨 >= 2 个独立日期重复出现 -> 缓慢进入长期画像；
  - 长期更新 EWMA（价值观 / 性格 alpha=0.03；兴趣 / 风格 alpha=0.06），单日变化封顶 ±0.05。
- 问卷答案属于用户自述，直接写入初始长期画像（不经过 LLM 置信度门控），
  但同样遵守「跳过 = 未知」与多来源置信度合并规则。
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .config import AlgoConfig, DEFAULT_CONFIG
from .dimensions import DimensionDef, REGISTRY, clamp


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def sigmoid(x: float) -> float:
    if x >= 0:
        z = 1.0 + pow(2.718281828459045, -x)
        return 1.0 / z
    e = pow(2.718281828459045, x)
    return e / (1.0 + e)


def logit(p: float) -> float:
    p = clamp(p, 1e-9, 1.0 - 1e-9)
    import math

    return math.log(p / (1.0 - p))


def noisy_or(confidences: Sequence[float], cap: float = 1.0) -> float:
    """多来源置信度合并：1 - Π(1 - c_i)。"""
    survival = 1.0
    for c in confidences:
        survival *= 1.0 - clamp(c)
    return clamp(1.0 - survival, 0.0, cap)


# ---------------------------------------------------------------------------
# 数据对象
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class DimensionObservation:
    """一条画像证据。不包含聊天原文，只含结构化取值与消息 ID。"""

    user_id: str
    dimension_key: str
    value: float                 # 归一化到 [0,1]
    confidence: float            # [0,1]
    day: Optional[date] = None
    source: str = "chat"         # questionnaire | chat | behavior | seed
    conversation_id: Optional[str] = None
    evidence_message_ids: Tuple[str, ...] = ()
    kind: str = ""


@dataclass
class ProfileEntry:
    value: float                          # 归一化 [0,1]
    confidence: float                     # [0,1]
    n_obs: int = 1
    days: Set[date] = field(default_factory=set)
    updated_day: Optional[date] = None
    half_life_days: Optional[float] = None  # 仅 short_term 序列化时带

    def clone(self) -> "ProfileEntry":
        return ProfileEntry(
            value=self.value,
            confidence=self.confidence,
            n_obs=self.n_obs,
            days=set(self.days),
            updated_day=self.updated_day,
            half_life_days=self.half_life_days,
        )


@dataclass
class ProfileState:
    """一个用户的稀疏画像（long_term + short_term）。"""

    user_id: str
    entries: Dict[str, ProfileEntry] = field(default_factory=dict)

    def get(self, key: str) -> Optional[ProfileEntry]:
        return self.entries.get(key)

    def conf(self, key: str, default: float = 0.0) -> float:
        entry = self.entries.get(key)
        return default if entry is None else entry.confidence

    def value(self, key: str, default: Optional[float] = None) -> Optional[float]:
        entry = self.entries.get(key)
        return default if entry is None else entry.value

    def copy(self) -> "ProfileState":
        return ProfileState(self.user_id, {k: v.clone() for k, v in self.entries.items()})

    # ---- 序列化（对齐 data-model：user_profiles.long_term / short_term）----
    def to_storage(self, registry: Optional[Mapping[str, DimensionDef]] = None) -> Dict[str, dict]:
        reg = REGISTRY if registry is None else registry
        long_term: Dict[str, dict] = {}
        short_term: Dict[str, dict] = {}
        for key, entry in sorted(self.entries.items()):
            dim = reg.get(key)
            item = {
                "value": round(entry.value, 6),
                "confidence": round(entry.confidence, 6),
                "n_obs": entry.n_obs,
                "updated_at": entry.updated_day.isoformat() if entry.updated_day else None,
            }
            if dim is not None and dim.layer == "short":
                item["half_life_days"] = dim.half_life_days or entry.half_life_days
                short_term[key] = item
            else:
                long_term[key] = item
        return {"long_term": long_term, "short_term": short_term}


# ---------------------------------------------------------------------------
# 问卷 / 多来源观测合并为初始画像
# ---------------------------------------------------------------------------
def entry_from_observations(
    observations: Sequence[DimensionObservation],
    *,
    cap: float = 1.0,
    half_life_days: Optional[float] = None,
) -> Optional[ProfileEntry]:
    """把同维度的一组观测聚合成一个画像条目（置信度加权均值 + noisy-or）。"""
    if not observations:
        return None
    total_weight = sum(clamp(o.confidence) for o in observations)
    if total_weight <= 0:
        return None
    value = sum(clamp(o.confidence) * clamp(o.value) for o in observations) / total_weight
    confidence = noisy_or([o.confidence for o in observations], cap=cap)
    days = {o.day for o in observations if o.day is not None}
    updated = max(days) if days else None
    return ProfileEntry(
        value=clamp(value),
        confidence=clamp(confidence),
        n_obs=len(observations),
        days=days,
        updated_day=updated,
        half_life_days=half_life_days,
    )


# ---------------------------------------------------------------------------
# 置信度门控（6.4）
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class GatedObservations:
    short_term: Tuple[DimensionObservation, ...]
    long_term: Tuple[DimensionObservation, ...]
    dropped: Tuple[Tuple[DimensionObservation, str], ...]

    @property
    def used(self) -> Tuple[DimensionObservation, ...]:
        return self.short_term + self.long_term


def gate_observations(
    observations: Iterable[DimensionObservation],
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
    allowed_users: Optional[Iterable[str]] = None,
) -> GatedObservations:
    """按 6.4 的阈值把观测分成短期 / 长期 / 丢弃三类。

    - 位置参数为全部证据（同一窗口，跨日重复的判定在此完成）。
    - 未知维度 / 未注册维度丢弃。
    - confidence < min_conf_short 丢弃。
    - layer == short: confidence >= min_conf_short 进入 short_term。
    - layer == long: confidence >= min_conf_long 且同一 (user, dim) 在
      >= min_long_days 个独立日期出现，才进入 long_term。
    """
    reg = REGISTRY if registry is None else registry
    allowed = None if allowed_users is None else set(allowed_users)
    short_candidates: List[DimensionObservation] = []
    long_candidates: List[DimensionObservation] = []
    dropped: List[Tuple[DimensionObservation, str]] = []

    for obs in observations:
        if allowed is not None and obs.user_id not in allowed:
            dropped.append((obs, "subject_not_allowed"))
            continue
        dim = reg.get(obs.dimension_key)
        if dim is None:
            dropped.append((obs, "unknown_dimension"))
            continue
        if not (0.0 <= obs.confidence <= 1.0):
            dropped.append((obs, "confidence_out_of_range"))
            continue
        if not (0.0 <= obs.value <= 1.0):
            dropped.append((obs, "value_not_normalized"))
            continue
        if obs.confidence < cfg.min_conf_short:
            dropped.append((obs, "low_confidence"))
            continue
        if dim.layer == "short":
            if dim.weight_c == 0 and dim.weight_k == 0:
                short_candidates.append(obs)
            else:
                dropped.append((obs, "state_dim_misconfigured"))
            continue
        # long layer
        if obs.confidence < cfg.min_conf_long:
            dropped.append((obs, "below_long_threshold"))
            continue
        long_candidates.append(obs)

    # 长期：跨 >= min_long_days 个独立日期重复出现
    days_by_key: Dict[Tuple[str, str], Set[date]] = {}
    for obs in long_candidates:
        days_by_key.setdefault((obs.user_id, obs.dimension_key), set())
        if obs.day is not None:
            days_by_key[(obs.user_id, obs.dimension_key)].add(obs.day)
    long_term: List[DimensionObservation] = []
    for obs in long_candidates:
        days = days_by_key[(obs.user_id, obs.dimension_key)]
        # 没有日期（理论上不会出现）视为只有一天，不满足跨日重复
        if len(days) >= cfg.min_long_days:
            long_term.append(obs)
        else:
            dropped.append((obs, "insufficient_distinct_days"))

    return GatedObservations(tuple(short_candidates), tuple(long_term), tuple(dropped))


# ---------------------------------------------------------------------------
# 更新规则（6.5 步骤 6 / 7）
# ---------------------------------------------------------------------------
def _ensure_profile(profiles: Dict[str, ProfileState], user_id: str) -> ProfileState:
    profile = profiles.get(user_id)
    if profile is None:
        profile = ProfileState(user_id)
        profiles[user_id] = profile
    return profile


def apply_long_term_update(
    profile: ProfileState,
    observations: Sequence[DimensionObservation],
    *,
    day: date,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> Dict[str, Tuple[float, float]]:
    """把已通过长期门控的观测按 EWMA 缓慢写入长期画像。

    返回 {dimension_key: (old_value, new_value)}（仅含实际变化的维度）。
    规则：
      target = Σ c_i v_i / Σ c_i
      baseline = 旧值；若该维度从未观测，baseline=0.5、conf=0（缺失不是 0 分，但从中性开始）
      alpha = 维度 alpha（或 cfg.alpha_long / cfg.alpha_mid）
      delta = clip(alpha * (target - baseline), -max_daily_delta, +max_daily_delta)
      new_conf = clip(old_conf + alpha_long_conf * 支持日数, 0, 1)
    """
    reg = REGISTRY if registry is None else registry
    grouped: Dict[str, List[DimensionObservation]] = {}
    for obs in observations:
        grouped.setdefault(obs.dimension_key, []).append(obs)

    changes: Dict[str, Tuple[float, float]] = {}
    for key, obs_list in grouped.items():
        dim = reg.get(key)
        if dim is None or dim.layer != "long":
            continue
        total_w = sum(clamp(o.confidence) for o in obs_list)
        if total_w <= 0:
            continue
        target = sum(clamp(o.confidence) * clamp(o.value) for o in obs_list) / total_w
        support_days = len({o.day for o in obs_list if o.day is not None})
        old = profile.entries.get(key)
        baseline_value = old.value if old is not None else 0.5
        baseline_conf = old.confidence if old is not None else 0.0
        if dim.alpha is not None:
            alpha = dim.alpha
        elif dim.family in ("interests", "style"):
            alpha = cfg.alpha_mid
        else:
            alpha = cfg.alpha_long
        delta = alpha * (target - baseline_value)
        delta = clamp(delta, -cfg.max_daily_delta, cfg.max_daily_delta)
        new_value = clamp(baseline_value + delta, dim.value_min, dim.value_max)
        if new_value > 1.0:  # 归一化值始终限制在 [0,1]
            new_value = 1.0
        new_conf = clamp(baseline_conf + cfg.alpha_long_conf * support_days)
        days = set(old.days) if old is not None else set()
        days.update(o.day for o in obs_list if o.day is not None)
        profile.entries[key] = ProfileEntry(
            value=new_value,
            confidence=new_conf,
            n_obs=(old.n_obs if old is not None else 0) + len(obs_list),
            days=days,
            updated_day=day,
            half_life_days=old.half_life_days if old is not None else None,
        )
        changes[key] = (baseline_value, new_value)
    return changes


def apply_short_term_update(
    profile: ProfileState,
    observations: Sequence[DimensionObservation],
    *,
    day: date,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> Dict[str, Tuple[float, float]]:
    """用窗口内高置信度短期观测按置信度 + 半衰期加权更新短期状态。

    规则：
      w_i = c_i * 2^(-(day - obs.day)/half_life)
      prior = short_prior_weight * 2^(-(day - old.updated_day)/half_life)（有旧值时才计）
      new_value = (prior * old_value + Σ w_i v_i) / (prior + Σ w_i)
      new_conf  = 1 - (1 - old_conf * prior_decay) * Π (1 - c_i * decay_i)
    """
    reg = REGISTRY if registry is None else registry
    grouped: Dict[str, List[DimensionObservation]] = {}
    for obs in observations:
        grouped.setdefault(obs.dimension_key, []).append(obs)

    changes: Dict[str, Tuple[float, float]] = {}
    for key, obs_list in grouped.items():
        dim = reg.get(key)
        if dim is None or dim.layer != "short":
            continue
        half_life = dim.half_life_days or cfg.half_life_short
        weighted: List[Tuple[float, float, float]] = []  # (weight, value, confidence_with_decay)
        for obs in obs_list:
            age = 0
            if obs.day is not None:
                age = max(0, (day - obs.day).days)
            decay = pow(2.0, -age / half_life)
            c = clamp(obs.confidence) * decay
            if c <= 0:
                continue
            weighted.append((c, clamp(obs.value), c))
        if not weighted:
            continue
        total_w = sum(w for w, _, _ in weighted)
        weighted_value = sum(w * v for w, v, _ in weighted) / total_w

        old = profile.entries.get(key)
        prior_term = 0.0
        prior_value_part = 0.0
        old_survival = 1.0
        if old is not None:
            gap = 0
            if old.updated_day is not None:
                gap = max(0, (day - old.updated_day).days)
            prior_decay = pow(2.0, -gap / half_life)
            prior_w = cfg.short_prior_weight * prior_decay
            prior_term = prior_w
            prior_value_part = prior_w * clamp(old.value)
            old_survival = 1.0 - clamp(old.confidence) * prior_decay
        denom = prior_term + total_w
        new_value = clamp((prior_value_part + weighted_value * total_w) / denom) if denom > 0 else weighted_value
        survival = old_survival
        for _, _, c in weighted:
            survival *= 1.0 - c
        new_conf = clamp(1.0 - survival)
        days = set(old.days) if old is not None else set()
        days.update(o.day for o in obs_list if o.day is not None)
        profile.entries[key] = ProfileEntry(
            value=clamp(new_value, dim.value_min, dim.value_max),
            confidence=new_conf,
            n_obs=(old.n_obs if old is not None else 0) + len(obs_list),
            days=days,
            updated_day=day,
            half_life_days=half_life,
        )
        changes[key] = (old.value if old is not None else None, profile.entries[key].value)
    return changes


# ---------------------------------------------------------------------------
# 画像摘要（coverage / mean_confidence / profile_confidence）
# ---------------------------------------------------------------------------
def profile_summary(
    profile: ProfileState,
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    onboarding_keys: Optional[Sequence[str]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> Dict[str, object]:
    """计算画像摘要（对齐 data-model：coverage / mean_confidence / public_tags 等）。

    - coverage: onboarding 目标维度中已有观测（confidence > 0）的比例。
    - mean_confidence: 已覆盖维度上的平均置信度（0..1）。
    - profile_confidence: 0.5 * coverage + 0.5 * mean_confidence（内部用）。
    - public_tags / public_line 只由 dto 层根据 explainable 维度生成（此处不生成，避免循环依赖）。
    """
    reg = REGISTRY if registry is None else registry
    if onboarding_keys is None:
        onboarding_keys = tuple(d.key for d in reg.values() if d.is_scored)
    keys = [k for k in onboarding_keys if k in reg]
    known = [k for k in keys if profile.conf(k) > 0.0]
    coverage = (len(known) / len(keys)) if keys else 0.0
    if known:
        mean_conf = sum(profile.conf(k) for k in known) / len(known)
    else:
        mean_conf = 0.0
    coverage = clamp(coverage)
    mean_conf = clamp(mean_conf)
    cov_w = clamp(cfg.profile_conf_coverage_weight)
    profile_conf = cov_w * coverage + (1.0 - cov_w) * mean_conf
    return {
        "coverage": coverage,
        "mean_confidence": mean_conf,
        "profile_confidence": clamp(profile_conf),
        "n_onboarding_dims": len(keys),
        "n_known_dims": len(known),
    }


__all__ = [
    "DimensionObservation",
    "GatedObservations",
    "ProfileEntry",
    "ProfileState",
    "apply_long_term_update",
    "apply_short_term_update",
    "entry_from_observations",
    "gate_observations",
    "logit",
    "noisy_or",
    "profile_summary",
    "sigmoid",
]
