"""推荐理由（模板化、非分数、事实性检查）——参考实现。

对应 algorithm-spec.md 第 11 节，计划书 6.9。

规则：
- 结构：1～2 条共同点 + 0～1 条互补点（只在 K > 0，即通过底线且 C_V >= τ_compat 时）。
- 只用 explainable=true 且非敏感的维度；价值观里只有低敏感维度可解释（人生意义 / 信仰默认 false），
  性格 / 认知维度（荣格八维等）一律不出现在理由里。
- 每条理由必须对应一个实际计算过贡献的维度（事实性检查），没有证据就不显示理由，不编造。
- 模板化生成，不用模型自由发挥；不出现分数、百分比、问题答案原文、对他人的定性。
- 互补只能说「可能的互补点」/「也许」，不能说「算法认定你们互补」。
- **对外 `RecommendationReason.label` 是分类展示标签**（「可能的共同点」/「可能的互补点」），
  与 `type` 一一对应；维度短名（`dimension_label`）只保留在内部用于事实检查 / 调试，
  并出现在 `text` 的模板句里，不单独进公开 DTO（对齐 API 1.1.1 / UX；48h 不返回维度展示名字段）。
"""
from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from .config import AlgoConfig, DEFAULT_CONFIG
from .dimensions import (
    REGISTRY,
    DimensionDef,
    complement_dims,
    interests_dims,
    style_dims,
    values_dims,
)
from .profile import ProfileState
from .scoring import GateContext, compatibility, complementarity, check_gate, score_pair
from .text_safety import ensure_safe_public_text


# API/UX：RecommendationReason.label 是**分类展示标签**，不是单个维度名
REASON_LABEL_COMMON = "可能的共同点"
REASON_LABEL_COMPLEMENT = "可能的互补点"
REASON_LABELS = {
    "common": REASON_LABEL_COMMON,
    "complement": REASON_LABEL_COMPLEMENT,
}


@dataclass(frozen=True)
class Reason:
    """内部理由对象。

    - `type`：common | complement
    - `dimension_key` / `dimension_label`：内部事实核查、排序与调试用；**不进入公开 DTO**
    - `text`：模板句（可包含维度短名 / 极性词；不含数字、敏感词、分数）
    - 对外 `label` 由 `type` 决定（分类展示标签「可能的共同点」/「可能的互补点」）
    """

    type: str
    dimension_key: str
    dimension_label: str   # 内部：维度短标签（来自 dim.reason_label），仅出现在 text 中；不是对外 label
    text: str              # 模板句（不含数字 / 敏感词 / 分数）

    @property
    def label(self) -> str:
        """对外分类展示标签；未知 type 抛 ValueError（不编造展示标签）。"""
        try:
            return REASON_LABELS[self.type]
        except KeyError:
            raise ValueError("unknown reason type: %r" % (self.type,))

    def to_public(self) -> Dict[str, str]:
        label = self.label
        ensure_safe_public_text(label)
        ensure_safe_public_text(self.text)
        return {"type": self.type, "label": label, "text": self.text}


def _entry(profile: Optional[ProfileState], key: str):
    return None if profile is None else profile.get(key)


# ---------------------------------------------------------------------------
# 共同点
# ---------------------------------------------------------------------------
def _common_candidates(
    pu: ProfileState,
    pv: ProfileState,
    *,
    registry: Mapping[str, DimensionDef],
    cfg: AlgoConfig,
) -> List[Tuple[float, DimensionDef, str]]:
    out: List[Tuple[float, DimensionDef, str]] = []

    # 价值观：都处于高侧且相近 -> 「都很看重 X」（避免把都低误说成看重）
    for dim in values_dims(registry):
        if not dim.explainable or not dim.reason_label:
            continue
        eu, ev = _entry(pu, dim.key), _entry(pv, dim.key)
        if eu is None or ev is None:
            continue
        if eu.confidence < cfg.reason_min_conf or ev.confidence < cfg.reason_min_conf:
            continue
        sim = 1.0 - abs(eu.value - ev.value)
        if sim < cfg.reason_sim_threshold:
            continue
        if eu.value < cfg.reason_value_high or ev.value < cfg.reason_value_high:
            continue
        contribution = dim.weight_c * eu.confidence * ev.confidence * sim
        text = "你们都很看重%s，这一点上应该很容易聊到一起。" % dim.reason_label
        out.append((contribution, dim, text))

    # 兴趣 / 爱好：双方都选中（value >= 0.5）
    for dim in interests_dims(registry):
        if not dim.explainable or not dim.reason_label:
            continue
        eu, ev = _entry(pu, dim.key), _entry(pv, dim.key)
        if eu is None or ev is None:
            continue
        if eu.confidence < cfg.reason_min_conf or ev.confidence < cfg.reason_min_conf:
            continue
        if eu.value < 0.5 or ev.value < 0.5:
            continue
        sim = 1.0 - abs(eu.value - ev.value)
        if sim < cfg.reason_sim_threshold:
            continue
        contribution = dim.weight_k * eu.confidence * ev.confidence * sim
        text = "你们都喜欢%s，可以从这里聊起。" % dim.reason_label
        out.append((contribution, dim, text))

    # 风格：相近且都较确定
    for dim in style_dims(registry):
        if not dim.explainable or not dim.reason_label:
            continue
        eu, ev = _entry(pu, dim.key), _entry(pv, dim.key)
        if eu is None or ev is None:
            continue
        if eu.confidence < cfg.reason_min_conf or ev.confidence < cfg.reason_min_conf:
            continue
        sim = 1.0 - abs(eu.value - ev.value)
        if sim < cfg.reason_sim_threshold:
            continue
        contribution = dim.weight_k * eu.confidence * ev.confidence * sim
        text = "你们在%s上比较合拍。" % dim.reason_label
        out.append((contribution, dim, text))

    out.sort(key=lambda item: (-item[0], item[1].key))
    return out


# ---------------------------------------------------------------------------
# 互补点
# ---------------------------------------------------------------------------
def _complement_text(
    dim: DimensionDef,
    eu_value: float,
    ev_value: float,
) -> str:
    label = dim.reason_label
    if dim.family == "interests":
        if ev_value > eu_value:
            return "TA 对%s更感兴趣一些，而你还不太了解，也许能带来一点新鲜感。" % label
        return "你对%s更感兴趣一些，TA 还不太了解，也许可以带 TA 认识一下。" % label
    if dim.family == "style" and dim.pole_high and dim.pole_low:
        return (
            "你们在%s上不太一样：一个更%s，一个更%s。如果愿意，可以聊聊彼此的习惯，"
            "也许会互相带来新的体验。" % (label, dim.pole_high, dim.pole_low)
        )
    return "你们在%s上不太一样，也许能互相带来新的体验。" % label


def _complement_candidate(
    pu: ProfileState,
    pv: ProfileState,
    *,
    registry: Mapping[str, DimensionDef],
    cfg: AlgoConfig,
    c_values: float,
    k_final: float,
    complement_terms,
) -> Optional[Tuple[DimensionDef, str]]:
    # 只有 K > 0（通过底线且 C_V >= tau_compat）才可能展示互补点
    if k_final <= 0:
        return None
    if c_values < cfg.tau_compat:
        return None
    scored = []
    terms_by_key = {t.dimension_key: t for t in complement_terms}
    for term in complement_terms:
        dim = registry.get(term.dimension_key)
        if dim is None or not dim.allows_complement or not dim.explainable or not dim.reason_label:
            continue
        if dim.family not in ("interests", "style"):
            continue
        eu, ev = _entry(pu, dim.key), _entry(pv, dim.key)
        if eu is None or ev is None:
            continue
        if eu.confidence < cfg.reason_complement_min_conf or ev.confidence < cfg.reason_complement_min_conf:
            continue
        if term.diff < cfg.reason_diff_threshold:
            continue
        if term.conflict >= 1.0 or term.contribution <= 0:
            continue
        scored.append((term.contribution, dim, eu.value, ev.value))
    if not scored:
        return None
    scored.sort(key=lambda item: (-item[0], item[1].key))
    _, dim, eu_value, ev_value = scored[0]
    return dim, _complement_text(dim, eu_value, ev_value)


# ---------------------------------------------------------------------------
# 对外入口
# ---------------------------------------------------------------------------
def build_reasons(
    viewer_id: str,
    candidate_id: str,
    profiles: Mapping[str, ProfileState],
    ctx: GateContext,
    *,
    include_visibility: bool = False,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> List[Reason]:
    """生成推荐理由（列表不展示理由；详情页展示这些文案）。

    安全底线未通过（屏蔽、举报、价值观红线等）时不生成任何理由。
    """
    reg = REGISTRY if registry is None else registry
    pu = profiles.get(viewer_id)
    pv = profiles.get(candidate_id)
    if pu is None or pv is None:
        return []

    gate = check_gate(
        viewer_id,
        candidate_id,
        profiles,
        ctx,
        include_visibility=include_visibility,
        registry=reg,
        cfg=cfg,
    )
    if not gate.passed:
        return []

    score = score_pair(
        viewer_id,
        candidate_id,
        profiles,
        ctx,
        pi_u=0.5,
        include_visibility=include_visibility,
        registry=reg,
        cfg=cfg,
    )

    reasons: List[Reason] = []
    commons = _common_candidates(pu, pv, registry=reg, cfg=cfg)
    for _, dim, text in commons[: cfg.max_common_reasons]:
        # 维度短名只进 dimension_label（内部）与 text；公开 label 由 type 映射为分类展示标签
        reasons.append(Reason("common", dim.key, dim.reason_label, text))

    complement = _complement_candidate(
        pu,
        pv,
        registry=reg,
        cfg=cfg,
        c_values=score.c_values,
        k_final=score.k,
        complement_terms=score.complement_terms,
    )
    if complement is not None and cfg.max_complement_reasons > 0:
        dim, text = complement
        reasons.append(Reason("complement", dim.key, dim.reason_label, text))
    return reasons


def public_reasons(
    viewer_id: str,
    candidate_id: str,
    profiles: Mapping[str, ProfileState],
    ctx: GateContext,
    *,
    include_visibility: bool = False,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> List[Dict[str, str]]:
    return [
        r.to_public()
        for r in build_reasons(
            viewer_id,
            candidate_id,
            profiles,
            ctx,
            include_visibility=include_visibility,
            registry=registry,
            cfg=cfg,
        )
    ]


__all__ = [
    "REASON_LABELS",
    "REASON_LABEL_COMMON",
    "REASON_LABEL_COMPLEMENT",
    "Reason",
    "build_reasons",
    "public_reasons",
]
