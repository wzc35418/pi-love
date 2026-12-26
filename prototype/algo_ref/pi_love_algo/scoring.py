"""匹配评分：底线 gate、契合分 C、互补分 K 与合成 S（参考实现）。

对应 algorithm-spec.md 第 8 节，计划书 6.6。

三层：
1. 底线 gate（硬门控，一票否决，不进入加权求和）：
   屏蔽 / 举报 / 安全限制 / 严重冲突 / 关系预期硬冲突 / 显式底线不接受项 /
   价值观红线（双方置信度足够且差异 >= 阈值）/ 可见性排除（好友、已有会话、本人隐藏或结束）。
2. 契合分 C(u,v)：价值观 ∪ 性格/认知上的相近，置信度加权 + 平滑项 λ。
   C_V 为仅价值观的契合分；C_V < τ_compat 时不给互补分（K=0）。
3. 互补分 K(u,v)：只在兴趣 / 风格等互补域，按差异 × (1 - conflict_d) × g_d 加权；
   价值观维度永远不进入 K。
合成：S(u,v) = π_u * C(u,v) + (1 - π_u) * K(u,v)，仅对通过 gate 的候选；gate 失败时 S = 0。
"""
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .config import AlgoConfig, DEFAULT_CONFIG
from .dimensions import (
    REGISTRY,
    DimensionDef,
    clamp,
    complement_dims,
    traits_dims,
    values_dims,
)
from .profile import ProfileState

Pair = Tuple[str, str]


def pair_key(a: str, b: str) -> Pair:
    return (a, b) if a <= b else (b, a)


# ---------------------------------------------------------------------------
# 门控输入与结果
# ---------------------------------------------------------------------------
@dataclass
class GateContext:
    """所有门控 / 可见性输入。集合类字段接受任意可迭代对象，构造时归一化为 set。"""

    blocks: Iterable[Pair] = ()                 # 任一方屏蔽另一方（无序 pair）
    reports: Iterable[Pair] = ()                # 任一方举报另一方
    safety_restricted: Iterable[str] = ()       # 处于安全限制中的用户
    severe_conflict: Iterable[Pair] = ()        # 极其不和 / 强烈拒绝（安全流程给出）
    boundary_conflicts: Iterable[Pair] = ()     # 用户明确的底线不接受项冲突
    expectations: Mapping[str, str] = field(default_factory=dict)  # open | friend_only | romance_only（对齐 API/DB）
    friends: Iterable[Pair] = ()                # 已是好友
    existing_chats: Iterable[Pair] = ()         # 已有会话
    hidden: Iterable[Pair] = ()                 # 有向 (viewer, target)：本人隐藏或结束

    def __post_init__(self) -> None:
        self.blocks = {pair_key(a, b) for a, b in self.blocks}
        self.reports = {pair_key(a, b) for a, b in self.reports}
        self.safety_restricted = set(self.safety_restricted)
        self.severe_conflict = {pair_key(a, b) for a, b in self.severe_conflict}
        self.boundary_conflicts = {pair_key(a, b) for a, b in self.boundary_conflicts}
        self.expectations = dict(self.expectations)
        self.friends = {pair_key(a, b) for a, b in self.friends}
        self.existing_chats = {pair_key(a, b) for a, b in self.existing_chats}
        self.hidden = {(a, b) for a, b in self.hidden}


GATE_BLOCKED = "blocked"
GATE_REPORTED = "reported"
GATE_SAFETY_RESTRICTED = "safety_restricted"
GATE_SEVERE_CONFLICT = "severe_conflict"
GATE_EXPECTATION_CONFLICT = "expectation_conflict"
GATE_BOUNDARY_CONFLICT = "boundary_conflict"
GATE_VALUE_REDLINE = "value_redline"
GATE_FRIEND = "friend_exit_pool"
GATE_EXISTING_CHAT = "existing_chat"
GATE_HIDDEN = "hidden_or_ended"
GATE_COOLDOWN = "exposure_cooldown"

EXPECTATION_OPEN = "open"
EXPECTATION_FRIEND_ONLY = "friend_only"
EXPECTATION_ROMANCE_ONLY = "romance_only"
EXPECTATION_MODES = (EXPECTATION_OPEN, EXPECTATION_FRIEND_ONLY, EXPECTATION_ROMANCE_ONLY)


@dataclass(frozen=True)
class GateResult:
    passed: bool
    reasons: Tuple[str, ...] = ()

    def has_prefix(self, prefix: str) -> bool:
        return any(r == prefix or r.startswith(prefix + ":") for r in self.reasons)


def _expectation_conflict(mode_a: str, mode_b: str) -> bool:
    """API/DB 命名：open=顺其自然（只作参考）；friend_only / romance_only 为硬条件。

    只有一方 friend_only 且另一方 romance_only 才冲突；open 与任何模式兼容。
    未知模式按 open（非硬条件）处理，避免脏数据误杀。
    """
    hard = {EXPECTATION_FRIEND_ONLY, EXPECTATION_ROMANCE_ONLY}
    return mode_a in hard and mode_b in hard and mode_a != mode_b


def value_redline_dimensions(
    viewer_id: str,
    candidate_id: str,
    profiles: Mapping[str, ProfileState],
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> Tuple[str, ...]:
    """返回触发价值观红线的维度 key。

    只在双方置信度都 >= value_gate_min_conf 且归一化差异 >= value_redline_diff 时触发；
    阈值偏保守，避免误杀信息不足的人。
    """
    reg = REGISTRY if registry is None else registry
    pu = profiles.get(viewer_id)
    pv = profiles.get(candidate_id)
    if pu is None or pv is None:
        return ()
    hits = []
    for dim in values_dims(reg):
        eu = pu.get(dim.key)
        ev = pv.get(dim.key)
        if eu is None or ev is None:
            continue
        if eu.confidence < cfg.value_gate_min_conf or ev.confidence < cfg.value_gate_min_conf:
            continue
        if abs(eu.value - ev.value) >= cfg.value_redline_diff:
            hits.append(dim.key)
    return tuple(hits)


def check_gate(
    viewer_id: str,
    candidate_id: str,
    profiles: Mapping[str, ProfileState],
    ctx: GateContext,
    *,
    include_visibility: bool = False,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> GateResult:
    """底线 gate：收集全部命中的一票否决原因。"""
    pair = pair_key(viewer_id, candidate_id)
    reasons: List[str] = []

    if pair in ctx.blocks:
        reasons.append(GATE_BLOCKED)
    if pair in ctx.reports:
        reasons.append(GATE_REPORTED)
    if viewer_id in ctx.safety_restricted or candidate_id in ctx.safety_restricted:
        reasons.append(GATE_SAFETY_RESTRICTED)
    if pair in ctx.severe_conflict:
        reasons.append(GATE_SEVERE_CONFLICT)

    mode_v = ctx.expectations.get(viewer_id, EXPECTATION_OPEN)
    mode_c = ctx.expectations.get(candidate_id, EXPECTATION_OPEN)
    if _expectation_conflict(mode_v, mode_c):
        reasons.append(GATE_EXPECTATION_CONFLICT)

    if pair in ctx.boundary_conflicts:
        reasons.append(GATE_BOUNDARY_CONFLICT)

    for dim_key in value_redline_dimensions(
        viewer_id, candidate_id, profiles, registry=registry, cfg=cfg
    ):
        reasons.append("%s:%s" % (GATE_VALUE_REDLINE, dim_key))

    if include_visibility:
        if pair in ctx.friends:
            reasons.append(GATE_FRIEND)
        if pair in ctx.existing_chats:
            reasons.append(GATE_EXISTING_CHAT)
        if (viewer_id, candidate_id) in ctx.hidden:
            reasons.append(GATE_HIDDEN)

    unique = tuple(dict.fromkeys(reasons))
    return GateResult(passed=len(unique) == 0, reasons=unique)


# ---------------------------------------------------------------------------
# 契合分 C
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CompatResult:
    c_raw: float            # V ∪ T 的契合分（含 λ_c）
    c_values: float         # 仅价值观（含 λ_v），用于 τ_compat 门槛
    c_traits: float         # 仅性格 / 认知（含 λ_v，仅诊断用）
    support_values: float   # Σ w c_u c_v（价值观）
    support_traits: float
    support_all: float


def _compat_component(
    pu: ProfileState,
    pv: ProfileState,
    dims: Sequence[DimensionDef],
    lam: float,
) -> Tuple[float, float]:
    num = 0.0
    den = 0.0
    for dim in dims:
        if dim.weight_c <= 0:
            continue
        eu = pu.get(dim.key)
        ev = pv.get(dim.key)
        if eu is None or ev is None:
            continue
        if eu.confidence <= 0 or ev.confidence <= 0:
            continue
        w = dim.weight_c * eu.confidence * ev.confidence
        den += w
        num += w * (1.0 - abs(eu.value - ev.value))
    if den <= 0:
        return 0.0, 0.0
    return clamp(num / (den + lam)), den


def compatibility(
    profile_u: ProfileState,
    profile_v: ProfileState,
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> CompatResult:
    """C(u,v) 与 C_V(u,v)。缺失维度不参与，也不当作 0 或相似。"""
    reg = REGISTRY if registry is None else registry
    vals = values_dims(reg)
    trs = traits_dims(reg)

    c_values, support_values = _compat_component(profile_u, profile_v, vals, cfg.lambda_v)
    c_traits, support_traits = _compat_component(profile_u, profile_v, trs, cfg.lambda_v)
    c_raw, support_all = _compat_component(
        profile_u, profile_v, tuple(vals) + tuple(trs), cfg.lambda_c
    )
    return CompatResult(
        c_raw=c_raw,
        c_values=c_values,
        c_traits=c_traits,
        support_values=support_values,
        support_traits=support_traits,
        support_all=support_all,
    )


# ---------------------------------------------------------------------------
# 互补分 K
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ComplementTerm:
    dimension_key: str
    weight: float          # w_d^K * c_u * c_v
    diff: float
    conflict: float
    g: float
    contribution: float    # weight * diff * (1 - conflict) * g


@dataclass(frozen=True)
class ComplementResult:
    k_raw: float
    support: float
    terms: Tuple[ComplementTerm, ...]


def conflict_value(dim: DimensionDef, diff: float) -> float:
    """规则先验：差异超过 conflict_after 的部分按线性产生冲突（0..1）。"""
    if dim.conflict_after >= 1.0 or diff <= dim.conflict_after:
        return 0.0
    span = 1.0 - dim.conflict_after
    if span <= 0:
        return 0.0
    return clamp((diff - dim.conflict_after) / span)


def complementarity(
    profile_u: ProfileState,
    profile_v: ProfileState,
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> ComplementResult:
    """K_raw(u,v)：只来自互补域（interests / style），包含 λ_K 平滑。"""
    reg = REGISTRY if registry is None else registry
    num = 0.0
    support = 0.0
    terms: List[ComplementTerm] = []
    for dim in complement_dims(reg):
        if dim.weight_k <= 0 or dim.g <= 0:
            continue
        eu = profile_u.get(dim.key)
        ev = profile_v.get(dim.key)
        if eu is None or ev is None:
            continue
        if eu.confidence <= 0 or ev.confidence <= 0:
            continue
        weight = dim.weight_k * eu.confidence * ev.confidence
        support += weight
        diff = abs(eu.value - ev.value)  # = 1 - sim_d
        conflict = conflict_value(dim, diff)
        contribution = weight * diff * (1.0 - conflict) * dim.g
        num += contribution
        terms.append(
            ComplementTerm(
                dimension_key=dim.key,
                weight=weight,
                diff=diff,
                conflict=conflict,
                g=dim.g,
                contribution=contribution,
            )
        )
    k_raw = clamp(num / (support + cfg.lambda_k)) if support > 0 else 0.0
    return ComplementResult(k_raw=k_raw, support=support, terms=tuple(terms))


# ---------------------------------------------------------------------------
# 合成与单对评分
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MatchScore:
    viewer_id: str
    candidate_id: str
    gate: GateResult
    pi: float
    c_raw: float
    c_values: float
    c_traits: float
    k_raw: float
    c: float              # 通过 gate 的 C；gate 失败时为 0
    k: float              # K = 1[gate] * 1[C_V >= tau] * K_raw
    s: float              # S = π*C + (1-π)*K（仅通过 gate；否则 0）
    complement_terms: Tuple[ComplementTerm, ...] = ()


def score_pair(
    viewer_id: str,
    candidate_id: str,
    profiles: Mapping[str, ProfileState],
    ctx: GateContext,
    *,
    pi_u: float,
    include_visibility: bool = False,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> MatchScore:
    """计算一对用户的 gate + C + K + S。

    - gate 失败：c = k = s = 0（但 c_raw / k_raw 保留供诊断，证明互补分没有抵消底线）。
    - gate 通过但 C_V < tau_compat：K = 0，不把差异当作互补。
    - 只有通过 gate 且基本契合的候选才可能有正的互补贡献。
    """
    reg = REGISTRY if registry is None else registry
    pi = clamp(float(pi_u))
    gate = check_gate(
        viewer_id,
        candidate_id,
        profiles,
        ctx,
        include_visibility=include_visibility,
        registry=reg,
        cfg=cfg,
    )
    pu = profiles.get(viewer_id) or ProfileState(viewer_id)
    pv = profiles.get(candidate_id) or ProfileState(candidate_id)
    compat = compatibility(pu, pv, registry=reg, cfg=cfg)
    comp = complementarity(pu, pv, registry=reg, cfg=cfg)

    if gate.passed:
        c_final = compat.c_raw
        k_final = comp.k_raw if compat.c_values >= cfg.tau_compat else 0.0
        s_final = clamp(pi * c_final + (1.0 - pi) * k_final)
    else:
        c_final = 0.0
        k_final = 0.0
        s_final = 0.0

    return MatchScore(
        viewer_id=viewer_id,
        candidate_id=candidate_id,
        gate=gate,
        pi=pi,
        c_raw=compat.c_raw,
        c_values=compat.c_values,
        c_traits=compat.c_traits,
        k_raw=comp.k_raw,
        c=c_final,
        k=k_final,
        s=s_final,
        complement_terms=comp.terms,
    )


__all__ = [
    "CompatResult",
    "ComplementResult",
    "ComplementTerm",
    "EXPECTATION_FRIEND_ONLY",
    "EXPECTATION_MODES",
    "EXPECTATION_OPEN",
    "EXPECTATION_ROMANCE_ONLY",
    "GATE_BLOCKED",
    "GATE_BOUNDARY_CONFLICT",
    "GATE_COOLDOWN",
    "GATE_EXISTING_CHAT",
    "GATE_EXPECTATION_CONFLICT",
    "GATE_FRIEND",
    "GATE_HIDDEN",
    "GATE_REPORTED",
    "GATE_SAFETY_RESTRICTED",
    "GATE_SEVERE_CONFLICT",
    "GATE_VALUE_REDLINE",
    "GateContext",
    "GateResult",
    "MatchScore",
    "check_gate",
    "compatibility",
    "complementarity",
    "conflict_value",
    "pair_key",
    "score_pair",
    "value_redline_dimensions",
]
