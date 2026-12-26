"""pi-love 算法参考实现 · 可配置参数。

所有数值都是**建议默认参数**（见开发计划书 6.13 与 algorithm-spec.md），
不是产品定论；生产实现应把它们放进配置表 / 环境变量，可按实验回滚。

本模块只使用 Python 标准库。
"""
from dataclasses import dataclass, replace

REFERENCE_VERSION = "algo-ref.v1"
EXTRACTION_SCHEMA_VERSION = "extraction.v1"
EXTRACTION_PROMPT_VERSION = "prompt.v1"
QUESTIONNAIRE_VERSION = "q.v1"
FEATURE_VERSION = "daily.v1"
DYNAMICS_VERSION = "dynamics.v1"


@dataclass(frozen=True)
class AlgoConfig:
    """全部可调参数（建议默认值，可配置，不是定论）。"""

    # ---- 置信度门控（6.4 / 6.13）----
    min_conf_short: float = 0.6          # 短期状态进入门槛
    min_conf_long: float = 0.8           # 长期画像单条观测门槛
    min_long_days: int = 2               # 长期画像需要跨 >= 2 个独立日期
    max_daily_delta: float = 0.05        # 任一长期维度单日变化上限
    alpha_long: float = 0.03             # 长期画像 EWMA 速率（价值观 / 性格）
    alpha_mid: float = 0.06              # 中期画像 EWMA 速率（兴趣 / 风格，仍属 long 层）
    alpha_long_conf: float = 0.05        # 每个合格观测日带来的置信度增量
    half_life_short: float = 3.0         # 短期状态半衰期（天）
    short_prior_weight: float = 0.5      # 短期更新时旧值的先验权重
    questionnaire_conf_cap: float = 0.95  # 问卷多来源合并后的置信度上限

    # ---- 契合分 C（6.6.2）----
    lambda_c: float = 0.5                # C(V∪T) 的平滑项
    lambda_v: float = 0.35               # C_V（仅价值观）的平滑项
    tau_compat: float = 0.55             # 基本契合门槛：低于它不给互补分
    value_gate_min_conf: float = 0.5     # 价值观红线只在双方置信度足够时生效
    value_redline_diff: float = 0.8      # 价值观红线差异阈值（归一化 [0,1]）

    # ---- 互补分 K（6.6.3）----
    lambda_k: float = 0.4

    # ---- π_u 与行为学习（6.7）----
    beta_stated: float = 0.25            # 用户明示倾向 -> 先验的强度
    pi_min: float = 0.25
    pi_max: float = 0.90
    behavior_strength: float = 1.5       # 行为证据对 logit 的强度
    min_learning_samples: int = 20       # 行为学习最少曝光样本（P2 才启用）
    beta_prior_a: float = 1.0            # Beta 先验
    beta_prior_b: float = 1.0

    # ---- 推荐量 / 探索（6.7）----
    rec_n_min: int = 5
    rec_n_max: int = 12
    explore_ratio_min: float = 0.10
    explore_ratio_max: float = 0.50
    exposure_cooldown_days: int = 7
    session_saturation: int = 3          # 有效已结算会话数达到该值视为成熟
    profile_conf_coverage_weight: float = 0.5
    user_conf_profile_weight: float = 0.6  # 其余 0.4 来自有效会话数

    # ---- presence / opacity（6.8）----
    floor_presence: float = 0.15
    opacity_floor: float = 0.20
    w_a7: float = 1.8
    w_l7: float = 1.2
    w_recency: float = 1.0
    w_mutual: float = 1.0
    w_silent: float = 0.5
    recency_tau_days: float = 3.0
    grace_days: int = 3
    grace_presence: float = 0.60
    static_prior_weight: float = 0.05   # 预留；参考实现不参与已有会话排序
    unconsented_presence: float = 0.50  # 未进入匹配的会话：中性存在感，不淡化

    # ---- 日行为分 A_d（6.5 步骤 4）----
    msg_saturation: float = 8.0
    w_msg: float = 0.30
    w_balance: float = 0.25
    w_reply: float = 0.20
    w_question: float = 0.15
    w_length: float = 0.10
    length_saturation: float = 60.0
    question_saturation: float = 2.0

    # ---- 对话质量分 L_d（6.5 步骤 5）----
    w_l_engagement: float = 0.60
    w_l_tone: float = 0.25
    w_l_conflict_free: float = 0.15

    # ---- LLM 结构化抽取（6.4）----
    max_observations: int = 24
    max_evidence_per_observation: int = 8
    max_topics: int = 5
    max_attempts: int = 2
    topic_max_len: int = 40

    # ---- 理由 / 话题（6.9）----
    max_common_reasons: int = 2
    max_complement_reasons: int = 1
    reason_sim_threshold: float = 0.75
    reason_min_conf: float = 0.50
    reason_complement_min_conf: float = 0.40
    reason_value_high: float = 0.55
    reason_diff_threshold: float = 0.35
    topics_count: int = 3

    def with_overrides(self, **kwargs: object) -> "AlgoConfig":
        """返回一份覆盖了部分参数的新配置（方便测试 / 实验）。"""
        return replace(self, **kwargs)


DEFAULT_CONFIG = AlgoConfig()
