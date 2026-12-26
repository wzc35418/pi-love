"""pi-love 算法参考实现（prototype/algo_ref）。

⚠️ 这是**参考实现**，不是生产代码：只用 Python 标准库、不联网、不接 LLM / 数据库；
生产实现见 docs/开发计划书-v1.md 第 3～6 节与 algorithm-spec.md。

模块对应 algorithm-spec.md：
- config          可配置参数（建议默认值）
- dimensions      维度注册表
- questions       首轮固定问题与计分
- profile         画像 / 置信度聚合 / 阈值门控 / 长期短期更新
- extraction      LLM 结构化抽取 JSON Schema、严格校验与重试
- consent         按对话的匹配同意 / 撤回 / effective_since
- daily_signals   日行为分 A_d、对话质量分 L_d、recency
- settlement      7 天滑动窗口结算（沉默日 / 撤回冻结 / 幂等 / 重试）
- scoring         底线 gate + 契合 C + 互补 K + 合成 S
- preferences     π_u、探索比例、推荐量
- ranking         推荐排序 / 探索名额 / 冷却 / 候选池排除
- dynamics        presence / opacity / 宽限期 / 地板 / 好友 / 冻结 / 重新互动
- explanations    推荐理由模板（共同点 / 可能的互补点）
- topics          开场话题模板（2～3 个）
- dto             对外 DTO 构建与无分数 / 无答案自检
- text_safety     对外文案安全过滤
"""
from .config import (
    DEFAULT_CONFIG,
    DYNAMICS_VERSION,
    EXTRACTION_PROMPT_VERSION,
    EXTRACTION_SCHEMA_VERSION,
    FEATURE_VERSION,
    QUESTIONNAIRE_VERSION,
    REFERENCE_VERSION,
    AlgoConfig,
)

__version__ = REFERENCE_VERSION

__all__ = [
    "AlgoConfig",
    "DEFAULT_CONFIG",
    "DYNAMICS_VERSION",
    "EXTRACTION_PROMPT_VERSION",
    "EXTRACTION_SCHEMA_VERSION",
    "FEATURE_VERSION",
    "QUESTIONNAIRE_VERSION",
    "REFERENCE_VERSION",
    "__version__",
]
