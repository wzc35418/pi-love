"""维度注册表（参考实现）。

对应 algorithm-spec.md 第 3 节 / 计划书 6.2。

约定：
- 每个维度有稳定 key、family、layer、权重、是否允许互补、是否可解释、取值范围。
- 画像中保存的 value 一律**归一化到 [0,1]**（原始取值范围见 value_min/value_max）。
- `family` 枚举：values / traits / interests / style / state（与 data-model 一致）。
- `layer` 只有 long / short；兴趣、风格属 long 层，但使用更快的 EWMA alpha（中期）。
- 关系预期、屏蔽 / 举报、底线不接受项属于**门控输入**（见 scoring.GateContext），
  不进入 dimension_defs 的评分维度。
"""
import re
from dataclasses import dataclass
from typing import Dict, Iterable, Optional, Tuple

FAMILIES: Tuple[str, ...] = ("values", "traits", "interests", "style", "state")
LAYERS: Tuple[str, ...] = ("long", "short")

KIND_BY_FAMILY: Dict[str, str] = {
    "values": "stated_value",
    "traits": "trait_hint",
    "interests": "interest_signal",
    "style": "style_signal",
    "state": "state_signal",
}
KINDS: Tuple[str, ...] = (
    "stated_value",
    "trait_hint",
    "interest_signal",
    "style_signal",
    "state_signal",
)


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


@dataclass(frozen=True)
class DimensionDef:
    key: str
    label: str
    family: str
    layer: str
    weight_c: float = 0.0          # 契合分 C 的维度权重（仅 values / traits）
    weight_k: float = 0.0          # 互补分 K 的维度权重（仅 interests / style）
    g: float = 0.0                 # 互补增益先验 g_d（价值观恒为 0）
    allows_complement: bool = False
    explainable: bool = False      # 是否允许出现在推荐理由里
    value_min: float = 0.0
    value_max: float = 1.0
    alpha: Optional[float] = None  # 长期 EWMA 速率（long 层）
    half_life_days: Optional[float] = None  # 短期状态半衰期（short 层）
    conflict_after: float = 1.0    # 差异超过该值时按线性规则产生 conflict_d
    reason_label: str = ""         # 理由里的中性标签（可解释时非空）
    tag_high: str = ""             # 画像摘要标签（高侧）
    tag_low: str = ""              # 画像摘要标签（低侧）
    pole_high: str = ""            # 互补理由里的中性描述（高侧）
    pole_low: str = ""             # 互补理由里的中性描述（低侧）
    version: int = 1

    # ---- 基础方法 ----
    def in_range(self, raw_value: float) -> bool:
        return self.value_min <= raw_value <= self.value_max

    def normalize(self, raw_value: float) -> float:
        """把注册表原始取值范围映射到 [0,1]。"""
        span = self.value_max - self.value_min
        if span <= 0:
            raise ValueError("invalid dimension range: %r" % (self.key,))
        return clamp((raw_value - self.value_min) / span)

    def denormalize(self, normalized_value: float) -> float:
        return self.value_min + clamp(normalized_value) * (self.value_max - self.value_min)

    @property
    def is_scored(self) -> bool:
        return self.weight_c > 0 or self.weight_k > 0

    @property
    def kind(self) -> str:
        return KIND_BY_FAMILY[self.family]


def _values(key: str, label: str, reason_label: str, explainable: bool = True) -> DimensionDef:
    return DimensionDef(
        key=key,
        label=label,
        family="values",
        layer="long",
        weight_c=1.0,
        allows_complement=False,
        explainable=explainable,
        alpha=None,  # 使用 config.alpha_long
        reason_label=reason_label if explainable else "",
    )


def _trait(key: str, label: str) -> DimensionDef:
    return DimensionDef(
        key=key,
        label=label,
        family="traits",
        layer="long",
        weight_c=0.5,  # 荣格八维 / 认知风格只作参考特征，权重低于价值观
        allows_complement=False,
        explainable=False,
    )


def _interest(key: str, label: str) -> DimensionDef:
    return DimensionDef(
        key=key,
        label=label,
        family="interests",
        layer="long",  # 中期：long 层 + 更快的 alpha
        weight_k=1.0,
        g=0.6,
        allows_complement=True,
        explainable=True,
        reason_label=label,
        tag_high=label,
    )


def _style(
    key: str,
    label: str,
    pole_low: str,
    pole_high: str,
    tag_low: str,
    tag_high: str,
    conflict_after: float = 1.0,
) -> DimensionDef:
    return DimensionDef(
        key=key,
        label=label,
        family="style",
        layer="long",
        weight_k=1.0,
        g=0.3,
        allows_complement=True,
        explainable=True,
        conflict_after=conflict_after,
        reason_label=label,
        tag_low=tag_low,
        tag_high=tag_high,
        pole_low=pole_low,
        pole_high=pole_high,
    )


def _state(
    key: str,
    label: str,
    value_min: float = 0.0,
    value_max: float = 1.0,
    half_life_days: float = 3.0,
) -> DimensionDef:
    return DimensionDef(
        key=key,
        label=label,
        family="state",
        layer="short",
        weight_c=0.0,
        weight_k=0.0,
        allows_complement=False,
        explainable=False,
        value_min=value_min,
        value_max=value_max,
        half_life_days=half_life_days,
    )


def build_registry() -> Dict[str, DimensionDef]:
    dims = [
        # ---- 价值观 / 理念（起始四角度之一）----
        _values("values.family", "家庭与亲密关系", "家人与长期陪伴"),
        _values("values.growth", "成长与自我实现", "成长与自我实现"),
        _values("values.freedom", "自由与独立", "自由与独立"),
        _values("values.security", "安全与稳定", "安稳与确定感"),
        _values("values.altruism", "利他与同理", "同理心与利他"),
        _values("values.achievement", "成就与做成", "认真做成一件事"),
        _values("values.aesthetics", "审美与体验", "审美与新鲜体验"),
        _values("values.order", "秩序与条理", "条理与秩序"),
        # 信仰 / 人生意义属高敏感：可参与匹配，但默认不进入任何理由
        _values("values.meaning", "人生意义与信仰", "", explainable=False),
        # ---- 性格 / 认知（起始四角度之一；只作参考特征，不做类型判定）----
        _trait("traits.te", "外倾思维（Te）"),
        _trait("traits.ti", "内倾思维（Ti）"),
        _trait("traits.fe", "外倾情感（Fe）"),
        _trait("traits.fi", "内倾情感（Fi）"),
        _trait("traits.se", "外倾感觉（Se）"),
        _trait("traits.si", "内倾感觉（Si）"),
        _trait("traits.ne", "外倾直觉（Ne）"),
        _trait("traits.ni", "内倾直觉（Ni）"),
        _trait("traits.rationality", "决策方式（理性 / 感性）"),
        # ---- 爱好（起始四角度之一；可互补、可扩展）----
        _interest("interests.outdoors", "户外"),
        _interest("interests.sports", "运动"),
        _interest("interests.reading", "阅读"),
        _interest("interests.writing", "写作"),
        _interest("interests.music", "音乐"),
        _interest("interests.art", "艺术"),
        _interest("interests.tech", "科技"),
        _interest("interests.coding", "编程"),
        _interest("interests.gaming", "游戏"),
        _interest("interests.cooking", "烹饪"),
        _interest("interests.travel", "旅行"),
        _interest("interests.pets", "宠物"),
        _interest("interests.film", "影视"),
        _interest("interests.learning", "学习"),
        # ---- 兴趣 / 喜好（互动风格；起始四角度之一，互补的主要来源）----
        _style(
            "style.communication",
            "沟通方式",
            pole_low="委婉含蓄",
            pole_high="直接坦率",
            tag_low="沟通委婉",
            tag_high="沟通直接",
            conflict_after=0.85,
        ),
        _style(
            "style.planning",
            "计划与即兴",
            pole_low="随性即兴",
            pole_high="提前计划",
            tag_low="随性即兴",
            tag_high="喜欢提前计划",
            conflict_after=0.85,
        ),
        _style(
            "style.solitude",
            "独处与陪伴",
            pole_low="享受独处",
            pole_high="享受陪伴",
            tag_low="享受独处",
            tag_high="享受陪伴",
        ),
        _style(
            "style.exploration",
            "探索新事物",
            pole_low="偏好熟悉",
            pole_high="爱探索",
            tag_low="偏好熟悉",
            tag_high="爱探索新事物",
        ),
        _style(
            "style.pace",
            "生活节奏",
            pole_low="从容缓慢",
            pole_high="紧凑高效",
            tag_low="从容缓慢",
            tag_high="节奏紧凑",
        ),
        # ---- 互动状态（短期；只用于会话节奏与动态，不用于互补 / 契合）----
        _state("state.engagement", "对话投入度"),
        _state("state.energy", "活跃度"),
        _state("state.valence", "情绪基调", value_min=-1.0, value_max=1.0),
        _state("state.initiative", "主动性"),
    ]
    registry: Dict[str, DimensionDef] = {}
    for dim in dims:
        if dim.key in registry:
            raise ValueError("duplicate dimension key: %s" % dim.key)
        registry[dim.key] = dim
    return registry


REGISTRY: Dict[str, DimensionDef] = build_registry()


def get_dimension(key: str, registry: Optional[Dict[str, DimensionDef]] = None) -> DimensionDef:
    reg = REGISTRY if registry is None else registry
    try:
        return reg[key]
    except KeyError as exc:
        raise KeyError("unknown dimension key: %r" % (key,)) from exc


def dims_by_family(family: str, registry: Optional[Dict[str, DimensionDef]] = None) -> Tuple[DimensionDef, ...]:
    reg = REGISTRY if registry is None else registry
    return tuple(d for d in reg.values() if d.family == family)


def values_dims(registry: Optional[Dict[str, DimensionDef]] = None) -> Tuple[DimensionDef, ...]:
    return dims_by_family("values", registry)


def traits_dims(registry: Optional[Dict[str, DimensionDef]] = None) -> Tuple[DimensionDef, ...]:
    return dims_by_family("traits", registry)


def interests_dims(registry: Optional[Dict[str, DimensionDef]] = None) -> Tuple[DimensionDef, ...]:
    return dims_by_family("interests", registry)


def style_dims(registry: Optional[Dict[str, DimensionDef]] = None) -> Tuple[DimensionDef, ...]:
    return dims_by_family("style", registry)


def complement_dims(registry: Optional[Dict[str, DimensionDef]] = None) -> Tuple[DimensionDef, ...]:
    reg = REGISTRY if registry is None else registry
    return tuple(d for d in reg.values() if d.weight_k > 0)


def scorable_dims(registry: Optional[Dict[str, DimensionDef]] = None) -> Tuple[DimensionDef, ...]:
    reg = REGISTRY if registry is None else registry
    return tuple(d for d in reg.values() if d.is_scored)


def required_kind_for(dim: DimensionDef) -> str:
    return KIND_BY_FAMILY[dim.family]


def validate_registry(registry: Optional[Dict[str, DimensionDef]] = None) -> Tuple[str, ...]:
    """自检注册表约束；返回错误列表（空表示通过）。"""
    reg = REGISTRY if registry is None else registry
    errors = []
    # 与 data-model 的 dimension_defs key CHECK 一致：全小写、点分 key
    key_pattern = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")
    for key, dim in reg.items():
        if dim.key != key:
            errors.append("key mismatch: %s != %s" % (key, dim.key))
        if not key_pattern.match(key):
            errors.append("key shape mismatch (data-model regex): %s" % key)
        if dim.family not in FAMILIES:
            errors.append("unknown family: %s" % dim.family)
        if dim.layer not in LAYERS:
            errors.append("unknown layer: %s" % dim.layer)
        if dim.family == "values" and (dim.allows_complement or dim.weight_k > 0 or dim.g > 0):
            errors.append("values dim must not be complement source: %s" % dim.key)
        if dim.family == "state" and (dim.weight_c > 0 or dim.weight_k > 0):
            errors.append("state dim must not be scored: %s" % dim.key)
        if dim.explainable and not dim.reason_label:
            errors.append("explainable dim needs reason_label: %s" % dim.key)
        if dim.layer == "short" and dim.half_life_days is None:
            errors.append("short dim needs half_life_days: %s" % dim.key)
        if dim.value_max <= dim.value_min:
            errors.append("invalid range: %s" % dim.key)
    return tuple(errors)


if __name__ == "__main__":  # pragma: no cover - 手工自检
    problems = validate_registry()
    print("dimensions:", len(REGISTRY))
    print("self-check:", "OK" if not problems else problems)
    for e in problems:
        print(" -", e)


__all__ = [
    "DimensionDef",
    "FAMILIES",
    "KINDS",
    "KIND_BY_FAMILY",
    "LAYERS",
    "REGISTRY",
    "build_registry",
    "clamp",
    "complement_dims",
    "dims_by_family",
    "get_dimension",
    "interests_dims",
    "required_kind_for",
    "scorable_dims",
    "style_dims",
    "traits_dims",
    "validate_registry",
    "values_dims",
]
