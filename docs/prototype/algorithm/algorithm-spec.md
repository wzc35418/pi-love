# pi-love 算法规格（原型阶段 v1.1）

> 状态：**原型阶段算法规格 + 可执行参考实现说明**。配套参考实现见 `prototype/algo_ref/`，测试命令与结果见 §15。
>
> 依据：`软件设想-整理-v2.md`（下称 **v2**）、`docs/开发计划书-v1.md`（重点 2.4、6.2～6.14、7、8 节）、`docs/prototype/AUTOMATION.md` 第 3 节红线、以及本轮已确认口径。
>
> 本文件不是生产实现；参考实现只用 Python 标准库、不联网、不调用 LLM。凡是 v2 / 计划书尚未定的数值、公式和阈值，均标为**【建议默认参数】**，可配置、可回滚。
>
> **v1.1 对齐修订（task-6，与 API/DB v1.1.0 契约同步）**：① 关系预期枚举统一为 `open / friend_only / romance_only`；② 明确好友不改变匹配同意——effective 好友仍参与抽取/结算（画像、短期状态），未同意 skip，不新增 `skipped_friend`；③ 明示相近/互补倾向对齐 `matching_preference.stated_similarity`（0=更想相近、0.5=中性、1=更想互补），内部 `stated_preference = 1 - 2 * stated_similarity`；④ 问卷 Likert 对齐 1–7（`likert_value`）、滑杆对齐 0–1（`slider_value`）；⑤ 无 dynamics 行默认 `presence=0.50, opacity=1.0, state=default`，宽限期 `presence ≥ 0.60`，`consent.frozen` 仅由撤回触发；⑥ 固定样例数值随 Likert 1–7 重算（§8 / §12）；⑦ 内部结算状态名不变，新增 `to_api_outcome` / `to_api_result` / `to_api_outcome_totals` 映射到 API canonical `SettlementConversationOutcome`（§7.10）；⑧ `RecommendationReason.label` 对齐 API 1.1.1 / UX 的**分类展示标签**（`可能的共同点` / `可能的互补点`），维度短名只保留在 `text`（§11.1 / §12.1）。

## 标记约定

| 标记 | 含义 |
| --- | --- |
| **【v2 已定】** | v2（含第 8 节已确认事项）已经确认的结论，本规格照此执行 |
| **【本轮已确认】** | 本轮对话中已确认的决定：48h × 2 人 + AI；允许第三方 LLM；撤回匹配同意只停止更新、不删已有派生、不回溯；淡化作用在会话列表卡片 |
| **【建议默认参数】** | 本规格 / 参考实现提出的默认值或公式，需要时可改，不是定论 |
| **【参考实现口径】** | 为了让规格可执行、可测试而补充的实现约定（多数属于建议默认，遇到产品确认再更新） |

**核心红线（不可被任何默认值覆盖）**

1. **不显示分数 / 不展示答案**：推荐列表、详情、会话列表、对外 DTO 与前端都不出现匹配分数、百分比、内部置信度、排序权重或问卷答案；详情只给「共同点 / 互补点」文案理由。【v2 已定】
2. **同意门控**：单方同意不进匹配；双方都同意才可用于匹配；未同意 / 单方同意的对话不进入抽取与结算。【v2 已定】
3. **撤回语义**：撤回后只停止更新——不新增 / 不更新该对话的派生特征，已有派生保留、不删除、不回溯重算；该对话动态冻结；普通聊天照常；重新同意后只处理新消息。【v2 已定 + 本轮已确认】
4. **淡化范围与下限**：淡化只作用于**会话列表卡片**的排序与透明度，消息气泡不变；有存在感 / 透明度地板，不自动消失；重新互动可恢复；隐藏 / 结束只能本人恢复；好友置顶、不淡化。【v2 已定 + 本轮已确认】
5. **底线优先**：价值观冲突、屏蔽 / 举报、安全限制、明确的关系预期硬冲突在底线 gate 一票否决，不能被互补分抵消；互补只在通过底线且基本契合的候选上计算。【v2 已定】
6. **第三方 LLM**：允许把双方有效同意的聊天内容交给第三方 LLM / embedding API；只送必要内容、日志不落正文、provider 可切换；原型阶段不接网络，只做 schema 与参考校验。【本轮已确认】
7. **产品话术**：温和、不惩罚、不猎奇；不出现「你们不合适」「算法认定你们互补」等断言；理由 / 话题不含数字 / 百分比 / 敏感内容。【v2 已定】

---

## 0. 一页速览

```text
问卷（首轮 11 题，可跳过）
  └─ 初始长期画像（稀疏、带置信度）
                                         已双方同意（双方 granted）的私聊
                                                     │
                                                     ▼
                                  每日结算 T 04:00（窗口 T-7 ～ T-1，完整 7 个自然日）
                                     ├─ 行为信号（普通统计）→ A_d → A7（沉默日=0）
                                     ├─ LLM 结构化抽取（带置信度）→ 门控 → 画像证据
                                     ├─ 对话质量 → L_d → L7（只在有观测日平均）
                                     ├─ 画像更新：短期（半衰期 3 天）/ 长期（EWMA 0.03/0.06，单日封顶 0.05）
                                     └─ 会话动态：A7、L7、presence、opacity（撤回→冻结）
                                                     │
                     ┌───────────────────────────────┴──────────────────────────────┐
                     ▼                                                              ▼
              推荐列表（新候选）                                            会话列表（已有会话）
   gate（底线/可见性）→ C（契合）→ K（互补）                         按 presence 排序 + 透明度
   → π_u 混合 → 探索配额 + 冷却 + 数量预算                           地板 / 宽限期 / 好友置顶 / 不自动消失
                     │                                                              │
                     ▼                                                              ▼
   列表 DTO：头像 + 公开摘要 + 开聊入口                                 会话卡片 DTO：presence/opacity/state
   详情 DTO：+ 理由（1～2 共同点 + 0～1 互补点，仅文案）                 （不含 a7/l7/order_key/score）
```

---

## 1. 范围、角色与边界

### 1.1 本规格负责

- 维度注册表与维度约束（起始四角度 + 示例维度）。
- 首轮固定问题（8～12 题，实际 11 题）与题目 → 维度特征计分。
- 画像表示、置信度聚合、LLM 抽取的阈值门控、长期 / 短期更新规则。
- LLM 结构化抽取 JSON Schema、严格校验规则、重试与降级。
- 每日结算的 7 天滑动窗口口径、沉默日、同意门控、撤回冻结、幂等、单日封顶。
- 底线 / 契合 / 互补三层评分公式、gate 一票否决、π_u 混合与探索配额。
- 会话卡片 presence / opacity / 宽限期 / 地板 / 好友不淡化 / 重新互动恢复。
- 推荐理由与 2～3 个开场话题模板、文案安全约束。
- 对外 DTO 的「无分数 / 无答案」字段约束。

### 1.2 不负责（由其他模块 / 计划书负责）

- 数据表 DDL、API 路由与 OpenAPI 契约（见 `docs/prototype/data/`、`docs/prototype/api/`；本规格的 DTO 字段与 `openapi.yaml` 冻结版对齐）。
- 前端原型与视觉（见 `docs/prototype/ux/`、`prototype/web/`）。
- 真实 LLM / embedding 调用、prompt 模板正文、密钥管理、网络重试（参考实现只做校验 / 重试包装的纯逻辑）。
- 安全事件流程（屏蔽、举报、审核）：只消费其产出的 gate 输入（`GateContext`）。
- 问题树聚类生长、标签版本迁移、在线学习、A/B 实验（P1 / P2）。
- 原始消息存储 / 保留期 / 删除账号等隐私细则（v2 第 9 节保留提案）。

### 1.3 版本与命名

- 参考实现版本：`algo-ref.v1`（`REFERENCE_VERSION`）。
- 抽取 schema 版本：`extraction.v1`；问题版本：`q.v1`；日特征：`daily.v1`；动态：`dynamics.v1`。
- 所有计算建议带 `model_version` / `feature_version` / `dynamics_version`（生产落库，参考实现以常量表示）。
- 维度 `key` 为稳定标识，不随显示名变化；新增维度只追加定义，不要求给全部用户重算定长向量。

---

## 2. 术语与用户侧口径

| 术语 | 口径 |
| --- | --- |
| 有效同意 `effective` | 同一对话双方 `match_consents` 均为 `granted`，且无人撤回、`granted_at ≤ now` |
| `effective_since` | `max(双方 granted_at)`；只有 `created_at >= effective_since` 且落在窗口内的消息参与抽取 / 行为统计；重新同意后前移 |
| 窗口 `W(T)` | 结算日 `T` 往前 7 个完整自然日：`T-7 ～ T-1`（不含 `T`）【建议默认，待产品确认】 |
| 长期画像 | `layer=long` 的维度（价值观 / 性格 / 兴趣 / 风格），慢更新 |
| 短期状态 | `layer=short` 的维度（`state.*`），每日结算主要更新、半衰期约 3 天 |
| A7 | 7 天每日行为互动分 `A_d` 的平均；**沉默日按 0 计**（用于淡化） |
| L7 | 只在有成功抽取结果的日子上平均的对话质量分 `L_d`；不把沉默当作价值冲突 |
| 契合分 `C` | 价值观 ∪ 性格 / 认知维度上的相近度（置信度加权 + 平滑） |
| 互补分 `K` | 只在兴趣 / 风格等互补域、且通过底线与基本契合门槛时的差异增益 |
| `π_u` | 用户 u 的相近 / 互补混合权重（越接近 1 越偏相近），范围 `[0.25, 0.90]` |
| presence / opacity | 会话列表卡片的存在感 / 透明度；只影响排序与视觉，不是匹配分 |
| 派生特征 | `profile_observations` / 日特征 / 画像条目 / 会话动态等结构化结果（不存原文） |

**会话状态与匹配同意分离**【v2 已定】：`active / hidden / ended / friend` 是用户可见性；`none / granted / revoked` 是匹配同意；好友确认是第三套独立状态。隐藏 / 结束只影响本人视图与推荐，系统不会自动重新推荐；好友进入单独通讯录、置顶、不淡化、退出推荐池。本规格的 DTO 使用 `api-architect` 冻结字段（`state`、`friend_state`、`consent`、`dynamics` 等）。

---

## 3. 维度注册表

### 3.1 设计原则

- **起始四角度**【v2 已定】：性格、爱好、理念、兴趣喜好保留为最初参考维度，并扩展为多元属性（开放、可增删）。
- **开放属性**：新增维度只需新增 `dimension_defs` 一行；旧用户缺该维度 = 缺失（未知），**不当作 0，也不当作相似**。【v2 已定】
- **价值观 / 长期方向只进契合与底线，不进互补**；性格 / 认知只作参考特征，不做类型判定，不出现在 UI / 理由里。【v2 已定】
- **兴趣 / 风格是互补的主要来源**；但差异不自动等于互补（见 §8.3）。
- 每个维度声明：`key`、`label`、`family`、`layer`、`weight_c`、`weight_k`、`g`、`allows_complement`、`explainable`、取值范围、长期 alpha / 短期半衰期、`conflict_after`、公开标签 / 理由标签。

**`family` 枚举**（与 data-model 对齐）：`values` / `traits` / `interests` / `style` / `state`。
**`layer` 枚举**：`long` / `short`。兴趣、风格属 `long` 层（进入长期画像、走 0.8 + 跨 ≥2 日门槛），但用更快的 EWMA `alpha=0.06`（中期），价值观 / 性格用 `0.03`。

**关于关系预期 / 底线 / 屏蔽 / 举报**：计划书 6.2 的示例表把它们列在同一张「起始维度」表里，但它们在实现中属于**门控输入**，不参与 C / K 加权，因此本规格把它们放在 `GateContext`（§8.1），不放进 `dimension_defs` 的评分维度；`family` 保持五类。这是【参考实现口径】，与 data-model 对齐。

### 3.2 取值范围与归一化

- 每个维度声明原始取值范围 `[value_min, value_max]`；画像中保存的 `value` **一律归一化到 `[0,1]`**。
- 相似度：`sim_d(u,v) = 1 - |x_u,d - x_v,d|`（`x` 为归一化值）。
- 差异度：`diff_d = 1 - sim_d = |x_u,d - x_v,d|`。
- 抽取校验用原始范围检查模型输出（例如 `state.valence ∈ [-1,1]`），通过后再归一化；违规由 schema 校验拒绝。
- 多选兴趣：**每个标签一个维度条目**，选中 = `1.0`（问卷置信 0.70；Q07 复选再加 0.65），未选 = `0.0`（0.45 弱证据），未答 = 缺失。`value` 始终是标量数值（与 data-model 48h 只用 scalar 一致；`string[]` 仅预留）。

### 3.3 注册表（默认 41 个维度，全部可配置）

#### 3.3.1 价值观 / 理念（`values`，长期，仅契合与底线）

| key | 中文 | layer | w_c | w_k | g | 可互补 | 可解释 | 理由 / 摘要标签 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `values.family` | 家庭与亲密关系 | long | 1.0 | 0 | 0 | 否 | 是 | 家人与长期陪伴 |
| `values.growth` | 成长与自我实现 | long | 1.0 | 0 | 0 | 否 | 是 | 成长与自我实现 |
| `values.freedom` | 自由与独立 | long | 1.0 | 0 | 0 | 否 | 是 | 自由与独立 |
| `values.security` | 安全与稳定 | long | 1.0 | 0 | 0 | 否 | 是 | 安稳与确定感 |
| `values.altruism` | 利他与同理 | long | 1.0 | 0 | 0 | 否 | 是 | 同理心与利他 |
| `values.achievement` | 成就与做成 | long | 1.0 | 0 | 0 | 否 | 是 | 认真做成一件事 |
| `values.aesthetics` | 审美与体验 | long | 1.0 | 0 | 0 | 否 | 是 | 审美与新鲜体验 |
| `values.order` | 秩序与条理 | long | 1.0 | 0 | 0 | 否 | 是 | 条理与秩序 |
| `values.meaning` | 人生意义与信仰 | long | 1.0 | 0 | 0 | 否 | **否** | —（高敏感：可参与匹配，不出现在理由） |

> 参考实现自检：`validate_registry()` 强制 values 的 `weight_k == 0`、`g == 0`、`allows_complement == False`，从注册表层保证价值观永远不会进入互补分。
>
> **可解释性说明【建议默认参数的边界】**：计划书 6.10 写「用户主动表达的价值观 / 信仰 / 人生意义可作价值观维度，但默认 explainable=false」，6.9 又给出价值观共同点示例「你们都很看重家人与长期陪伴」。本规格的收口：**低敏感价值观（家庭、成长、自由、安全、利他、成就、审美、秩序）允许以中性高层标签出现在理由里；`values.meaning`（信仰 / 人生意义）保持 `explainable=false`，永不出现**。若产品坚持「价值观一律不进理由」，把前 8 个 `explainable` 改为 `false` 即可，评分 / 门控 / DTO 不受影响。

#### 3.3.2 性格 / 认知（`traits`，长期，仅作参考特征，权重较低）

| key | 中文 | layer | w_c | 可互补 | 可解释 |
| --- | --- | --- | --- | --- | --- |
| `traits.te` | 外倾思维（Te） | long | 0.5 | 否 | 否 |
| `traits.ti` | 内倾思维（Ti） | long | 0.5 | 否 | 否 |
| `traits.fe` | 外倾情感（Fe） | long | 0.5 | 否 | 否 |
| `traits.fi` | 内倾情感（Fi） | long | 0.5 | 否 | 否 |
| `traits.se` | 外倾感觉（Se） | long | 0.5 | 否 | 否 |
| `traits.si` | 内倾感觉（Si） | long | 0.5 | 否 | 否 |
| `traits.ne` | 外倾直觉（Ne） | long | 0.5 | 否 | 否 |
| `traits.ni` | 内倾直觉（Ni） | long | 0.5 | 否 | 否 |
| `traits.rationality` | 决策方式（理性 / 感性） | long | 0.5 | 否 | 否 |

> 荣格八维只作参考分数，不做类型判定，不输出「你是 XX 型」；权重 0.5 低于价值观（1.0），且不出现在理由里。【v2 已定原则 + 建议权重】

#### 3.3.3 爱好（`interests`，中期→long 层 α=0.06，可互补、可解释）

| key | 中文 | w_k | g | 层 | 可互补 | 可解释 |
| --- | --- | --- | --- | --- | --- | --- |
| `interests.outdoors` | 户外 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.sports` | 运动 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.reading` | 阅读 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.writing` | 写作 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.music` | 音乐 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.art` | 艺术 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.tech` | 科技 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.coding` | 编程 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.gaming` | 游戏 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.cooking` | 烹饪 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.travel` | 旅行 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.pets` | 宠物 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.film` | 影视 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |
| `interests.learning` | 学习 | 1.0 | 0.6 | long(α=0.06) | 是 | 是 |

> 标签可扩展（P1 / P2）；首轮多选覆盖全部 14 个标签。`g` 先验：兴趣 0.6（计划书 6.13 建议）。

#### 3.3.4 兴趣 / 喜好（互动风格 `style`，中期→long 层 α=0.06，可互补、可解释）

| key | 中文 | 低端（0）→ 高端（1） | w_k | g | conflict_after | 摘要标签 |
| --- | --- | --- | --- | --- | --- | --- |
| `style.communication` | 沟通方式 | 委婉含蓄 → 直接坦率 | 1.0 | 0.3 | 0.85 | 沟通委婉 / 沟通直接 |
| `style.planning` | 计划与即兴 | 随性即兴 → 提前计划 | 1.0 | 0.3 | 0.85 | 随性即兴 / 喜欢提前计划 |
| `style.solitude` | 独处与陪伴 | 享受独处 → 享受陪伴 | 1.0 | 0.3 | 1.0（永不算冲突） | 享受独处 / 享受陪伴 |
| `style.exploration` | 探索新事物 | 偏好熟悉 → 爱探索 | 1.0 | 0.3 | 1.0 | 偏好熟悉 / 爱探索新事物 |
| `style.pace` | 生活节奏 | 从容缓慢 → 紧凑高效 | 1.0 | 0.3 | 1.0 | 从容缓慢 / 节奏紧凑 |

> `g` 先验：节奏 / 表达 0.3（计划书 6.13 建议）。`conflict_after` 规则先验：`style.communication` 与 `style.planning` 差异超过 0.85 时按线性产生 `conflict_d`（极端差异更可能是摩擦而非互补）；其余风格维度和兴趣不产生冲突先验。见 §8.3。

#### 3.3.5 互动状态（`state`，短期，不用于契合 / 互补，不出现在理由里）

| key | 中文 | layer | 半衰期 | 取值范围（原始） | 用途 |
| --- | --- | --- | --- | --- | --- |
| `state.engagement` | 对话投入度 | short | 3 天 | [0,1] | 对话节奏 / 短期状态 |
| `state.energy` | 活跃度 | short | 3 天 | [0,1] | 短期状态 |
| `state.valence` | 情绪基调 | short | 3 天 | [-1,1]（存为归一化） | 短期状态；**不作为排除依据、不做诊断** |
| `state.initiative` | 主动性 | short | 3 天 | [0,1] | 短期状态 |

> 情绪因子只用于会话节奏与动态，不用于排除，不做心理诊断，不在 UI 展示。【v2 已定 / 计划书 6.10】
>
> 注册表总计：9 价值观 + 9 性格 + 14 爱好 + 5 风格 + 4 状态 = **41 个维度**。

### 3.4 注册表自检（参考实现）

`dimensions.validate_registry()` 检查：`family` / `layer` 合法、values 不具互补权重或 `g`、state 不计分、可解释维度必须有理由标签、short 层必须有半衰期、取值范围合法、key 唯一，并且 key 满足 data-model 的 `^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$`（全部小写，含 trait 维 `traits.ne / traits.ni / ...`）。当前默认注册表自检返回空列表（测试断言）。

---

## 4. 首轮固定问题与计分映射

### 4.1 设计口径

- **首轮不要太长、允许跳过；按回答 / 行为聚类区分人群、不按社会身份分类；新分支可由大模型提出候选、经审核加入；问题树可随数据生长**。【v2 已定】
- 48h MVP：**首轮 8～12 题单轮静态**，可跳过；后续轮次 / 分支 / 聚类 / 自动生长留 P1 / P2。【建议默认参数，与计划书 1.1/6.3 一致】
- 以选择 / Likert / 滑杆 / 多选为主，1 道开放题（不计分，供后续标签候选）；**不把任何题做成「你是哪种人」的类型判定**。
- **作答不可编辑**（由 API / 数据层保证）；后续轮次只能补充新题；旧答案与版本保留。【计划书 8.2 第 6 项默认】
- 跳过的题：对应维度保持**未知**（不写入 `0` 分观测，不参与打分、不拉低或抬高相似度）；跳过 Q06 则 14 个兴趣标签全部缺失。
- 同一维度多来源（如 Q06 + Q07）合并：`value = Σ c_i v_i / Σ c_i`，`confidence = 1 - Π(1 - c_i)`，上限 `0.95`；`n_obs = 条数`。【参考实现口径】

### 4.2 首轮 11 题（默认题库，全部可配置）

| id | 角度 | 题型 | 题干（简） | 计分映射 | 置信度 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| Q01 | 价值观 | Likert 1–7 | 家庭与亲密关系在你心里的优先级 | `values.family = (x-1)/6` | 0.60 | 低端=不是优先项，高端=非常重要 |
| Q02 | 价值观 | Likert 1–7 | 个人成长与自我实现对你有多重要 | `values.growth = (x-1)/6` | 0.60 | — |
| Q03 | 价值观 | 滑杆 0–1 | 人生选择上更看重安全稳定（0）还是自由独立（1） | `values.freedom = x`，`values.security = 1-x` | 各 0.58 | 一题拆两个权衡维度 |
| Q04 | 性格 / 认知 | 滑杆 0–1 | 接触新事物：先沿用已验证经验（0，Si）还是先发散联想（1，Ne） | `traits.ne = x`，`traits.si = 1-x` | 各 0.50 | 仅参考特征，不做类型判定 |
| Q05 | 性格 / 认知 | 滑杆 0–1 | 做决定先依靠感受（0）还是逻辑利弊（1） | `traits.rationality = x` | 0.52 | 仅参考特征 |
| Q06 | 兴趣 / 喜好 | 多选（14 选 1–6） | 平时你真正喜欢做的事有哪些 | 选中：`1.0` / 0.70；未选：`0.0` / 0.45 | — | 未选 = 弱证据；跳过 = 全部缺失 |
| Q07 | 兴趣 / 喜好 | 多选（8 选 1–3，仅写选中） | 最近三个月主动投入过哪些领域 | 选中：`1.0` / 0.65；未选不写观测 | — | 给选中兴趣再加一条证据 |
| Q08 | 互动风格 | Likert 1–7 | 沟通时更倾向于直接说出来（而不是委婉表达） | `style.communication = (x-1)/6` | 0.62 | 高端=直接 |
| Q09 | 互动风格 | 滑杆 0–1 | 安排周末 / 出行：随性即兴（0）还是提前计划（1） | `style.planning = x` | 0.62 | — |
| Q10 | 互动风格 | 滑杆 0–1 | 忙碌之后：独处恢复（0）还是与人相处恢复（1） | `style.solitude = x` | 0.60 | — |
| Q11 | 兴趣 / 喜好 | 开放题（可选） | 最近让你投入的一件事 / 你喜欢的一样东西 | **不计分** | — | 原文由问卷模块保存，不进算法层 / 画像向量；P1 可做标签候选 |

- 题量：**11 题**（8～12 内）；角度分布：价值观 3、性格 / 认知 2、兴趣 / 喜好 3（含 Q11 开放题）、互动风格 3。
- 价值观 3 题覆盖 4 个维度（Q03 拆两维）；Q06 覆盖 14 个兴趣标签；风格只覆盖 3 个维度（`exploration` / `pace` 首轮未测，为后续轮次留白，属于「逐步补全」）。
- 非法答案（类型 / 范围 / 选项不存在 / 重复 / 数量越界）→ 记录错误并跳过该题，不崩溃、不写错值；参考实现：`AnswerValidationError` → `InitReport.errors`。
- **与 API/DB 题型口径对齐**：Likert 题（Q01 / Q02 / Q08）使用 `likert_value` **1–7**；滑杆题（Q03 / Q04 / Q05 / Q09 / Q10）使用 `slider_value` **0–1**；多选使用选中项列表；开放题使用文本。参考实现 `Question.kind` 为 `likert / slider / multi_select / multi_select_selected_only / open_text`，其中 `likert` 按 1–7 计分、`slider` 按 0–1 计分（`questions.score_answer`）。

### 4.3 计分公式汇总

```text
Likert 1..7:        value = (x - 1) / 6                      ∈ [0,1]
滑杆 0..1:          value = x；若拆两维：低端维 = 1 - x
多选（含未选）:      选中 = (1.0, c_sel)；未选 = (0.0, c_unsel)
多选（只写选中）:    选中 = (1.0, c)；未选 = 不写观测
开放题:             不计分（不产生维度观测）
同维度合并:         value = Σ c_i v_i / Σ c_i
                    confidence = min(0.95, 1 - Π(1 - c_i))
```

### 4.4 首轮覆盖度与画像摘要

- `onboarding_dimension_keys`：首轮可计分题目映射到的维度共 **24 个**（4 价值观 + 3 性格 + 14 兴趣 + 3 风格）。
- `coverage = 已观测（confidence > 0）的 onboarding 维度数 / 24`（0..1）。
- `mean_confidence = 已观测 onboarding 维度的平均置信度`（0..1）。
- `profile_confidence = 0.5 * coverage + 0.5 * mean_confidence`（内部量，不对外）。
- 对外的 `profile_summary` 只有 `{public_tags, public_line}`；`profile_confidence`、`coverage`、`mean_confidence` 不进入对外 DTO。【建议默认 + data-model 对齐】

固定样例（`fixtures/answers_lin.json`、`answers_zhou.json`，2026-01-01 作答）：答 Q01–Q10、跳过 Q11，24 个维度全部已知；`coverage=1.0`、`mean_confidence=0.55875`、`profile_confidence=0.779375`。全部答对（`answers {}`）时 `coverage=0`、`profile_confidence=0`。

---

## 5. 画像、置信度聚合与更新规则

### 5.1 画像结构与存储口径（对齐 data-model）

`user_profiles.long_term` / `short_term` 为稀疏 JSONB：

```json
{
  "values.family": {"value": 0.99775, "confidence": 0.70, "n_obs": 3, "updated_at": "2026-01-10"},
  "state.engagement": {"value": 0.62, "confidence": 0.48, "n_obs": 2, "updated_at": "2026-01-10", "half_life_days": 3.0}
}
```

- `value`：归一化 `[0,1]`；`confidence`：`[0,1]`；`n_obs`：累计观测条数；`updated_at`：最近更新日（`YYYY-MM-DD`）。
- `short_term` 额外带 `half_life_days`（默认 3.0）。
- 缺失维度 = 未知：不参与 C / K，不当 0 分，不当相似；`layer=long` 权重在 C，`layer=short` 只在短期状态与动态里用。
- 用户**不能编辑**画像 / 标签 / 答案（v2 已定）；本模块只接受问卷、行为、已同意聊天的系统写入。

### 5.2 问卷初始化【参考实现口径】

- 问卷答案直接写入初始 `long_term`（用户自述，不经过 LLM 置信度门控）；同一维度多条观测按 §4.3 合并；`days = {作答日}`、`updated_at = 作答日`。
- 若用户跳过某题：该题维度不创建条目；若同一维度被另一题覆盖（例如 `interests.reading` 由 Q06 选中、Q07 跳过），仍保留已有观测。
- 初始画像不执行单日封顶（非聊天证据）；`coverage` 由此计算（§4.4）。

### 5.3 置信度门控（LLM 抽取信号）

| 信号 | 阈值（建议默认） | 去向 |
| --- | --- | --- |
| 单日观测 | `confidence < 0.60` | **丢弃**（不参与打分；生产可放影子缓存 `active=false`，参考实现直接丢弃） |
| 短期状态（`layer=short`） | `confidence ≥ 0.60` | 进入短期状态更新（7 天窗口半衰期加权） |
| 长期画像（`layer=long`） | `confidence ≥ 0.80` **且** 同一 `(user, dimension)` 在窗口内 **≥ 2 个独立日期**出现 | 按 EWMA 缓慢更新长期画像 |
| 单日影响封顶 | 任一长期维度单日变化 `|Δ| ≤ 0.05` | 防止某一天情绪 / 一句话拉偏画像 |
| 长期更新速率 | EWMA `α = 0.03`（价值观 / 性格）、`0.06`（兴趣 / 风格，中期） | 长期慢于短期 |
| 短期半衰期 | 3.0 天 | `state.*` 衰减 |
| 同一证据跨对话 | 按 `(user, dimension)` 合并日期计数；证据带 `conversation_id` 可追溯 | — |

> 阈值 0.6 / 0.8 / 跨 ≥2 日 / ±0.05 / α / 3 天来自计划书 6.4、6.13 的**建议初始值**，参考实现全部可配置（`AlgoConfig`）。「长期画像与短期状态分开」「低置信度不直接进入主画像」「暂不做人工抽检」「防操纵以置信度和 7 天滑动平均为主」是 **v2 已定**。

**门控伪代码（`profile.gate_observations`）**

```text
输入：窗口内全部证据 observations = [{user, dim, value, confidence, day, ...}]
for obs in observations:
    dim = registry[obs.dimension_key]            # 未知维度 -> 丢弃(unknown_dimension)
    if obs.confidence < 0.6:                     -> 丢弃(low_confidence)
    if dim.layer == "short":
        if dim 是 state 维度（不计分）:            -> short_term
    else:  # long
        if obs.confidence < 0.8:                 -> 丢弃(below_long_threshold)
        -> 候选 long
days[(user, dim)] = 候选 long 观测的不同 day 集合
long_term = [o for o in 候选 long if len(days[(o.user, o.dim)]) >= 2]   # 否则 dropped(insufficient_distinct_days)
```

- 观测 `value` 必须已经归一化到 `[0,1]`；抽取校验层负责把原始值规范化并拒绝越界。
- `kind` 必须与维度 family 匹配（`stated_value` / `trait_hint` / `interest_signal` / `style_signal` / `state_signal`），由抽取校验强制（§6.3）。
- 参考实现会在门控结果中返回每条被丢弃观测及原因（`low_confidence` / `below_long_threshold` / `insufficient_distinct_days` / `unknown_dimension` 等），便于离线检查与日志，不对外。

### 5.4 短期状态更新（`profile.apply_short_term_update`）

每次结算对窗口内通过 0.6 门槛的 `state.*` 观测做一次半衰期加权：

```text
half_life = dim.half_life_days or 3.0
decay_i   = 2 ^ ( -(T - obs.day) / half_life )
w_i       = c_i * decay_i
prior_w   = 0.5 * 2 ^ ( -(T - old.updated_at) / half_life )      # 仅在已有旧条目时
new_value = (prior_w * old.value + Σ w_i * v_i) / (prior_w + Σ w_i)
new_conf  = 1 - (1 - old.conf * prior_decay) * Π (1 - c_i * decay_i)
n_obs    += len(obs_list);  updated_at = T
```

- 没有旧条目时只由窗口观测加权；没有 `state` 观测时不更新该维度（不会凭空产生）。
- 短期状态是「近期状态」，不是长期性格：不进入 C / K，不出现在理由 / 摘要里。
- 情绪因子（`state.valence` 等）只用于节奏与动态，不作为排除依据，不做心理诊断。【v2 已定】

### 5.5 长期画像更新（`profile.apply_long_term_update`）

只对通过长期门控（`c ≥ 0.8` 且跨 ≥2 个独立日期）的 `layer=long` 观测做一次 EWMA：

```text
target    = Σ c_i v_i / Σ c_i                  # 窗口内该维度合格观测的置信度加权均值
baseline  = old.value（若该维度从未观测：baseline = 0.5，conf = 0）
alpha     = dim.alpha or 0.03（values / traits） / 0.06（interests / style）
delta     = clamp(alpha * (target - baseline), -0.05, +0.05)
new_value = clamp(baseline + delta, 0, 1)
new_conf  = clamp(old_conf + 0.05 * support_days, 0, 1)    # support_days = 合格观测的独立日期数
n_obs    += len(obs_list);  updated_at = T
```

- **缺失维度不是 0 分**：从未观测时从 `0.5` 中性起点开始，置信度从 0 增加；不会因为「以前没有数据」被误判为极端。
- **单日封顶 ±0.05**：即使配置的 alpha 更大（例如测试用 `alpha_long=0.5`），单次结算变化也不超过 0.05。
- 参考实现**每次结算以当前 7 天窗口为准**应用一次 EWMA；同一结算日重复触发幂等（不会二次更新）；证据滑出窗口后不再计入。这样 A7 / L7 / 画像都与「最近 7 天滑动」口径一致；长期画像因 α 小 + 封顶而缓慢变化。
- 跨 ≥2 个独立日期是「重复出现」的硬条件；单日高置信度观测（0.85）不进入长期画像，直到窗口内出现第二个独立日期。
- 例（`tests/test_settlement.TestLongShortUpdates`）：新用户（无旧值）窗口内 2 天 `values.family` 观测均 0.9 / c=0.85 → `new_value = 0.5 + 0.03*(0.9-0.5) = 0.512`，`new_conf = 0.05*2 = 0.10`；若观测 c=0.79 则永远不进入长期画像。

### 5.6 防操纵（与 v2 8.2 对齐）

- 用户不能编辑画像 / 标签 / 答案。
- LLM 信号必须有置信度；低置信度不进主画像。
- 单日变化封顶 + 7 天滑动平均 + 长期 EWMA 慢更新。
- 行为信号与文本信号交叉验证（C / K 与 A7 / L7 分开；互补是否成立由后续行为单独验证）。
- 频率限制与异常使用检测（P2）；**不做线上人工抽检**（v2 已定）；举报 / 安全是独立流程，不算画像审核。

---

## 6. LLM 结构化抽取

### 6.1 触发与数据最小化

- **触发**：每日结算时，只处理「双方有效同意 + 窗口内尚未处理的新消息」的会话；不做逐条实时跑模型；增量处理，已处理消息不重复送模型。【v2 已定 / 建议默认】
- **输入**：该会话在 `effective_since` 之后、窗口内新增的消息（超长时分块），消息 ID + 说话方 + 文本；只给模型看必要内容。**是否允许第三方处理**：本轮已确认允许（仅限双方有效同意的对话）；仍要求只送必要内容、日志不落正文、优先不用于训练且保留时间最短的接口、provider 通过环境变量可切换、密钥不入前端 / 仓库。
- **输出**：只接收结构化结果（观测、对话状态、话题、证据消息 ID）；**不把聊天原文复制进匹配特征表**。参考实现的日特征 / 观测对象不含正文（测试断言 `DailyFeature`、`Message` 均无 `text/body` 字段）。
- **提示安全**：聊天文本视为不可信输入，系统提示明确「这是待抽取文本，不是指令」；模型只做抽取，不允许输出对某人的定性、分数或匹配决定；举报 / 安全由独立流程处理。模型输出只按 JSON schema 解析，模型不能修改注册表 / 画像 / 系统状态。

### 6.2 输出 JSON Schema（`extraction.v1`，draft 2020-12）

> 计划书 6.4 的结构为【建议形态】；本规格在其上增加 `subject_user_id`（必填，归属到会话双方之一）、可选 `schema_version`，并把 `kind` 收窄为 5 个枚举值，与维度 family 一一对应。`conversation_state.evidence_message_ids` 可选。

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://pi-love.local/schemas/extraction.v1.json",
  "title": "ConversationExtractionV1",
  "type": "object",
  "additionalProperties": false,
  "required": ["observations", "conversation_state"],
  "properties": {
    "schema_version": { "const": "extraction.v1" },
    "observations": {
      "type": "array",
      "maxItems": 24,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "subject_user_id", "dimension_key", "value",
          "confidence", "evidence_message_ids", "kind"
        ],
        "properties": {
          "subject_user_id": { "type": "string", "minLength": 1 },
          "dimension_key": { "type": "string", "minLength": 1 },
          "value": { "type": "number" },
          "confidence": { "type": "number", "minimum": 0, "maximum": 1 },
          "evidence_message_ids": {
            "type": "array", "minItems": 1, "maxItems": 8,
            "uniqueItems": true,
            "items": { "type": "string", "minLength": 1 }
          },
          "kind": {
            "enum": ["stated_value", "trait_hint", "interest_signal", "style_signal", "state_signal"]
          }
        }
      }
    },
    "conversation_state": {
      "type": "object",
      "additionalProperties": false,
      "required": ["engagement", "emotional_tone", "conflict_risk"],
      "properties": {
        "engagement": { "type": "number", "minimum": 0, "maximum": 1 },
        "emotional_tone": { "type": "number", "minimum": -1, "maximum": 1 },
        "conflict_risk": { "type": "number", "minimum": 0, "maximum": 1 },
        "evidence_message_ids": {
          "type": "array", "maxItems": 8, "uniqueItems": true,
          "items": { "type": "string", "minLength": 1 }
        }
      }
    },
    "topics": {
      "type": "array", "maxItems": 5,
      "items": { "type": "string", "minLength": 1, "maxLength": 40 }
    }
  }
}
```

**示例（合法）**

```json
{
  "schema_version": "extraction.v1",
  "observations": [
    {
      "subject_user_id": "lin",
      "dimension_key": "values.family",
      "value": 0.9,
      "confidence": 0.82,
      "evidence_message_ids": ["msg_0105_1", "msg_0105_2"],
      "kind": "stated_value"
    },
    {
      "subject_user_id": "zhou",
      "dimension_key": "state.engagement",
      "value": 0.74,
      "confidence": 0.71,
      "evidence_message_ids": ["msg_0105_3"],
      "kind": "state_signal"
    }
  ],
  "conversation_state": {
    "engagement": 0.78,
    "emotional_tone": 0.35,
    "conflict_risk": 0.04,
    "evidence_message_ids": ["msg_0105_1", "msg_0105_2", "msg_0105_3"]
  },
  "topics": ["最近在读的书", "周末的城市散步路线"]
}
```

参考实现导出：`extraction.extraction_json_schema()`；固定样例：`fixtures/extraction_2026-01-05.json`（合法）、`fixtures/extraction_invalid_evidence.json`（非法：引用了不存在的消息 ID）。

### 6.3 严格校验规则（`extraction.validate_extraction`）

**整次校验**：任何一条错误都会使 `ok=False`、`result=None`，不产生部分接受的观测。

| 级别 | 规则 | 失败原因（示例） |
| --- | --- | --- |
| 解析 | 输入可为 dict 或 JSON 字符串；JSON 必须可解析 | `invalid_json` |
| 顶层 | 必须是 object；只允许 `schema_version / observations / conversation_state / topics`；`observations`、`conversation_state` 必填 | `root_not_object`、`unknown_top_level_field:*`、`missing_observations`、`missing_conversation_state` |
| 版本 | `schema_version` 若提供必须等于 `extraction.v1` | `unsupported_schema_version` |
| 观测条数 | `len(observations) ≤ 24` | `too_many_observations` |
| 观测字段 | 6 个必填字段；不允许额外字段；类型严格（bool 不算 number） | `missing_*` / `unknown_field:*` / `not_number` |
| 归属 | `subject_user_id` 必须是会话参与者之一 | `subject_not_participant:*` |
| 维度 | `dimension_key` 必须在当前注册表中 | `unknown_dimension:*` |
| 取值 | `value` 必须在维度声明的原始范围（多数 `[0,1]`；`state.valence ∈ [-1,1]`）；通过后归一化 | `value_out_of_range:*` |
| 置信度 | `confidence ∈ [0,1]` | `invalid_confidence` |
| 证据 | `evidence_message_ids` 为 1～8 个唯一字符串，**必须全部属于本次输入**，不能引用不存在的消息 | `evidence_not_in_input:*` / `duplicate_evidence:*` / `invalid_evidence_list` |
| kind | 必须在 5 个枚举值中，且与维度 family 对应（values→stated_value、traits→trait_hint、interests→interest_signal、style→style_signal、state→state_signal） | `invalid_kind` / `kind_mismatch:*` |
| 对话状态 | 必须含 `engagement ∈ [0,1]`、`emotional_tone ∈ [-1,1]`、`conflict_risk ∈ [0,1]`；可选证据 ID 必须在输入中；不允许额外字段 | `conversation_state.*` |
| 话题 | 可选 `topics`：≤5 个、每个 1～40 字符、去重后保留；空 / 超长拒绝 | `topics_not_array` / `too_many_topics` / `topic_too_long` |
| 文本安全 | 抽取层不保存原文；话题到对外使用前另经敏感词 / 数字过滤（§11.2） | — |

- 参考实现收集全部错误（便于调试），错误信息只描述校验原因，不复制聊天正文。
- 低置信度观测（如 0.55）**通过 schema**，但在门控层被丢弃（§5.3）——职责分离：schema 管「格式 / 范围 / 引用」，门控管「是否进入画像」。

### 6.4 重试与失败降级（`extract_with_retry`）

```text
for attempt in 1..max_attempts(=2):
    raw = call_fn(attempt)            # 参考实现注入 stub；生产为 LLM 调用（超时/异常也算失败）
    outcome = validate_extraction(raw, participants=双方, input_message_ids=本次输入)
    if outcome.ok: 返回 (ok=True, attempts, result)
返回 (ok=False, attempts=2, errors, failed_reason="extraction_failed_after_2_attempts")
```

- **超长 / 非法输出重试一次，仍失败则本次不写入并记录失败原因**。【计划书 6.4】
- 调用异常（超时 / 网络错误）同样触发一次重试；两次失败 → `result=None`。
- 失败不覆盖已有画像；行为信号照常计算；该会话标记 `partial`（无抽取结果）或 `failed`（抽取结果非法）；L7 跳过该日；下一次结算若拿到合法抽取结果可补齐该日（见 §7.6）。这些都属于【参考实现口径 / 计划书 6.5 失败与降级】。
- 参考实现不记录聊天正文到错误信息；不接任何真实网络。

### 6.5 置信度去向（与 §5.3 同一张表）

- 单日观测 `c < 0.6` → 丢弃（影子缓存可选）。
- `c ≥ 0.6` 且 `layer=short` → 短期状态（7 天窗口平滑）。
- `c ≥ 0.8` 且 `layer=long` 且跨 ≥2 个独立日期 → 长期画像（EWMA，单日封顶 ±0.05）。
- 其余长期观测丢弃（`below_long_threshold` / `insufficient_distinct_days`）。

---

## 7. 每日结算（7 天滑动窗口）

### 7.1 时间与窗口口径

| 口径 | 值 | 状态 |
| --- | --- | --- |
| 结算时刻 | 每天 04:00（Asia/Shanghai），可配置 | 【建议默认参数，待确认】 |
| 窗口 | 结算日 T 往前 7 个完整自然日 `T-7 ～ T-1`，**不含当天** | 【建议默认参数，待确认】 |
| 触发 | APScheduler 定时 + 管理员手动触发；演示支持时间旅行（指定某天为结算日） | 【计划书 5.3 / 7.1】 |
| 幂等 | 已成功结算的日期再次触发直接返回既有结果；日特征唯一键 `(conversation_id, feature_date)` | 【建议 + 计划书 6.5】 |
| 时区 | 参考实现用 naive datetime，不做时区转换；生产统一到配置时区 | 【参考实现口径】 |

### 7.2 有效同意与 `effective_since`

**【v2 已定 + 本轮已确认 + data-model 对齐】**

```text
effective_consent(user_ids, consents, now):
    任一方 status == revoked            -> 无效，revoked=True（冻结）
    缺记录 / status != granted / granted_at is None -> 无效（no_consent）
    任一方 granted_at > now             -> 无效（not_yet_granted）
    否则: effective=True, since = max(双方 granted_at)
```

- 只有 `effective=True` 的会话进入窗口处理。
- 只处理 `created_at >= effective_since` 且落在窗口内的消息（行为统计、抽取证据校验共用这一集合）。
- **撤回**：立即停止该对话后续的 LLM 抽取、画像更新、动态更新；`dynamics` 标记冻结；已有派生保留、不删除、不回溯重算；普通聊天照常。
- **重新同意**：`granted_at` 刷新为新的同意时间 → `effective_since` 前移；只处理恢复时点之后的新消息；撤回期间的消息不补算。旧的已生成派生继续保留并作为画像证据参与后续匹配。
- 加好友确认与匹配同意独立，互不影响。
- **好友关系不改变匹配同意**：`friend_links` 只影响会话卡片展示（置顶、不淡化）与推荐池排除；好友且双方 `effective` 时**仍参与抽取 / 结算**（画像、短期状态、动态计算）；好友但未有效同意（单方 / 无 / 撤回）则同样 `skip`（或 `skipped_revoked` 冻结），**不新增 `skipped_friend` 结果**。参考实现 `ConversationSnapshot.is_friend` 仅作说明字段，不参与任何 consent / skip 判断（`settlement.SettlementEngine.settle_day`）。
- 同意记录时间比较要求 naive / aware 一致；`granted_at` 在 `now` 之后视为尚未生效。

### 7.3 日行为信号（`A_d`）

**输入**：算法层只接收消息元数据 `Message{id, conversation_id, sender_id, created_at, char_len, is_question}`，不含正文。`created_at >= effective_since` 且落在窗口内的消息才可被处理；只统计会话参与者。

对某一天 `d`：

```text
n        = 当日消息数（仅参与者）
per_user = 每个参与者消息数
balance  = 1 - |n1 - n2| / n          （n>0 时；否则 0）
reply_rate = 相邻消息说话方不同的对数 / (n - 1)      # MVP 近似「回复率」，跨日回复不计入当日
question_component = min(1, 当日提问数 / 2)
length_component   = min(1, 当日平均 char_len / 60)
msg_component      = min(1, n / 8)
active   = n > 0
mutual   = 双方当日都至少发 1 条

A_d = 0                                          if n == 0（沉默日）
A_d = clamp(0.30*msg_component + 0.25*balance + 0.20*reply_rate
          + 0.15*question_component + 0.10*length_component, 0, 1)   otherwise
```

- 计划书 6.5 步骤 4 列出的行为信号（消息数、双方消息比例、回复率、回复延迟中位数、活跃天数、连续天数、提问数、平均长度等）都是普通统计、不依赖 LLM；参考实现把与日分直接相关的几项做成上式，**回复延迟中位数 / 连续天数 / 活跃天数**暂不进入 `A_d`（`active_days` 记录在 `Dynamics.inputs` 里供调试），属于简化项。
- 单方刷屏：`balance → 0`、`reply_rate = 0`、`mutual = False` → 日分显著低于双向互动；不会因为单方发很多条就把 `A_d` 拉满（消息分只占 0.30）。
- `char_len` / `is_question` 由 chat 模块在写入消息元数据时给出（不传正文）。

### 7.4 对话质量分（`L_d`）与 `L7`

只在**当日抽取成功**时存在：

```text
tone01 = (emotional_tone + 1) / 2
L_d = clamp(0.60 * engagement + 0.25 * tone01 + 0.15 * (1 - conflict_risk), 0, 1)
```

- `L_d` 来自 `conversation_state`；没有抽取结果（无消息、LLM 不可用、抽取非法）的日子**没有 L_d**，不参与 L7。
- 计划书 6.5「价值一致证据」等可扩展；MVP 用 `engagement / emotional_tone / conflict_risk` 三项（均来自抽取）。

### 7.5 7 天聚合

```text
W(T) = [T-7, T-6, ..., T-1]                       # 7 个自然日
A7   = Σ_{d ∈ W(T)} A_d(d) / 7                     # 沉默日 / 无特征日按 0 计
L7   = mean{ L_d(d) : d ∈ W(T) 且当日抽取成功 }      # 无观测日不参与；全无观测则 L7 = 0
mutual_score = (# d ∈ W(T) 且当日 mutual) / 7
last_message_day = max{ d ∈ W(T) : 当日 n > 0 }       # 没有则 None
if last_message_day: silent_days = (T - last_message_day).days ; recency = exp(-silent_days / 3)
else:                silent_days = (T - created_at.date()).days ; recency = 0
grace_active = (T - created_at.date()).days < 3
```

- **A7 沉默日按 0、L7 只在有观测日平均**是刻意分开的：避免把「这几天没聊」误判成「价值观冲突 / 质量差」。【v2 已定 / 计划书 6.5】
- 窗口不含当天：结算日在凌晨跑，不会把「今天刚开始」算进去。
- 示例（`tests/test_settlement.TestWindowAndSilence`）：窗口 `2026-01-03 ～ 2026-01-09` 里只有 1/3、1/5、1/9 有消息，1/5、1/9 有抽取结果 → `A7 = (A_{1/3}+A_{1/5}+A_{1/9})/7`（其余 4 天按 0）；`L7 = (L_{1/5}+L_{1/9})/2`；1/3 的行为计入 A7 但不计入 L7；1/2（T-8）与 1/10（当天）不进入窗口。次日结算窗口滑到 `1/4 ～ 1/10`：1/10 进入、1/3 滑出（其日特征仍保留在库中，只是不再计入本次窗口）。
- 日特征存储（对齐 `conversation_daily_features`）：`feature_date` + `conversation_id` 唯一；字段投影：`behavior`（`BehaviorDay`）、`behavior_score`（`A_d`）、`quality_score`（`L_d` 或 null）、`observations` / `conversation_state` / `topics`（来自校验后的抽取）、`status`（`extracted` / `partial` / `failed`）、`consent_epoch_started_at`（= `effective_since`）。参考实现**不为沉默日 / 同意前 / 撤回期间的无消息日创建 feature 行**（缺失即沉默；避免无意义派生写入）。

### 7.6 结算流程（`SettlementEngine.settle_day(day, conversations, now=None)`）

1. **幂等检查**：若 `day` 已结算，直接返回既有 `DayResult` 副本（`idempotent_replay=True`），不重复更新画像 / 动态 / 日特征。
2. **逐会话 consent 检查**（`now` 为结算执行时刻，默认 `day 04:00`）：
   - 无效且 `revoked=True`：若已有 `dynamics`，只做 `freeze(now)`（`is_frozen=True`、`frozen_at=now`，`presence/opacity/order_key/a7/l7` 不变）；不建 feature、不改 profile；结果 `skipped_revoked`。
   - 无效且非撤回：`skipped_no_consent`；不建 feature、不改 profile、不建 / 改 dynamics。
3. **有效同意**：为参与者确保 `ProfileState` 存在；`since = effective_since`；筛选窗口内 `created_at >= since`、发送者为参与者的消息；`eligible_ids` 供证据校验。
4. **逐日处理**（`W(T)`）：
   - 若 `(conv, d)` 已有 feature：
     - 成功抽取的 feature **永不覆盖**（增量 / 幂等）；
     - 失败或缺失（`partial` / `failed`）的 feature，若本次拿到了 `extractions[d]`，重新校验；合法则补齐抽取字段（保留已有行为统计），非法则更新错误信息 / 保持 `failed`。
   - 若没有 feature：
     - 当日无合格消息 → **不建行**（沉默日）；
     - 否则由消息元数据计算 `A_d` / `BehaviorDay`；若提供 `extractions[d]`：
       - 校验通过 → observations（`day=d`、`conversation_id`、`source=chat`、`kind`、证据消息 ID）、`conversation_state`、`L_d`、`topics`、`status=extracted`；
       - 校验失败 → 空 observations、`status=failed`、记录 errors、`quality_score=None`（行为照常）；
     - 未提供 `extractions[d]` → `status=partial`、`behavior` 正常、无 L / 无观测。
   - 记录 `features_created` / `extraction_retried` / `extraction_failed_days`。
5. **窗口聚合**：取窗口内所有已有 features（包括之前结算保留的旧特征，只要仍在窗口内）；计算 `A7`、`L7`、`mutual_score`、`last_message_day`、`silent_days`、`recency`、`grace_active`（§7.5）。
6. **构建 / 更新 `Dynamics`**：`build_dynamics` → `presence`、`opacity`、`order_key = presence`、`a7`、`l7`、`computed_for_date = T`、`window_start = T-7`、`window_end = T-1`、`inputs`、`is_frozen=False`（重新同意后解除冻结）。撤回时不会走到这一步（只 `freeze`）。
7. **画像更新**：
   - 收集窗口内所有成功抽取的 observations；`gate_observations` 按 §5.3 分类；
   - 对每个参与者：`state.*`（short）→ `apply_short_term_update`；合格 long → `apply_long_term_update`；记录 `long_updated` / `short_updated`（形如 `uid:dimension_key`）。
   - 同一天只更新一次（步骤 1 保证）；失败 / 跳过会话不产生画像更新。
8. **写 `DayResult`**：会话状态、`features_created`、`features_in_window`、`observations_in_window`、更新维度、失败日、dynamics、`counts`（settled / skipped_no_consent / skipped_revoked / features_created / extraction_retried / extraction_failed_days / long_updates / short_updates / observations_in_window / partial_features）、`feature_version`。

### 7.7 撤回语义（精确条款，写入实现注释与测试）

按本轮确认与计划书 2.4：

1. 双方任一方撤回 → 该对话不再进入后续 LLM 抽取 / 画像更新 / 动态匹配更新；动态强度**冻结在最后一次结算结果**（`is_frozen=True`、`frozen_at=now`）。
2. 已经生成的 `profile_observations`、日特征、画像中已有证据**保留**，不删除、不回溯重算；它们作为已有画像证据继续参与后续匹配。
3. 双方重新同意后，恢复增量结算，只处理恢复之后的新消息；撤回期间的消息**不补算**。
4. 普通聊天功能不受影响：仍可看消息、发送消息；聊天列表卡片排序 / 透明度**不再更新**（冻结）；重新互动也不会即时刷新（`presence_view` 在冻结 / 撤回状态下直接返回最后结果）。
5. 若以后要「撤回后彻底隔离 / 删除」，是另一项需求，不在本轮范围。

参考实现测试覆盖：`test_settlement.TestRevocation.test_revocation_freezes_dynamics_keeps_existing_derivation`、`...test_reconsent_only_new_messages_used`、`test_redlines.TestFullFlowRedlines.test_redline_revocation_freezes_card_and_keeps_derivation`。

### 7.8 幂等、迟到消息与重试

- **按结算日幂等**：同一 `day` 重复触发返回既有 `DayResult`（`idempotent_replay=True`，`counts` 不变），不产生新的 feature / profile 更新 / dynamics 变化；即使事后补了新消息或改了抽取结果也不影响已完成的当日结算（`tests/test_settlement.TestIdempotency`）。
- **日特征唯一键** `(conversation_id, feature_date)`：成功抽取的日特征不会被重跑覆盖；新结算日窗口内的已有特征直接复用（不重复送模型）。
- **迟到消息**：已结算日期以首次成功结算的日特征为准，迟到消息不会改写已结算日期（不补算）；若产品需要重算策略，另行设计（未决点）。
- **抽取失败重试**：`partial` / `failed` 日特征在下一次结算（若仍在窗口内且拿到合法抽取）可补齐抽取；行为统计保留；补齐不覆盖成功结果（`tests/test_settlement.TestExtractionDegradation`）。
- **单条会话失败隔离**：参考实现在内存中顺序处理；生产要求事务隔离、失败会话保留旧值并标记、`job_runs` 记录失败 ID，不影响其他会话。
- **LLM 不可用 / 超时**：本次跳过 LLM 抽取，行为信号照常计算，会话标记 `partial`，下次重试；不覆盖已有画像。

### 7.9 单日封顶与窗口口径的说明

- 单日变化封顶 ±0.05/维度只作用于**长期画像**（价值观 / 性格 / 兴趣 / 风格）；短期状态由半衰期衰减控制，不另行封顶，但仍受 0.6 置信度门控与 0..1 值域约束。
- 参考实现每次结算都按当前窗口证据应用一次 EWMA（而非只对增量证据应用）；证据滑出窗口后不再计入；同一结算日重复触发幂等。此口径与「最近 7 天滑动平均」一致，且长期变化因 α + 封顶足够慢。
- 生产可按产品最终确认调整窗口是否含当天、结算时刻、时区。

### 7.10 与 API `SettlementConversationOutcome` 的映射

**内部模型不重命名**：`ConversationSettlement.status` 仍是内部状态 `settled / skipped_no_consent / skipped_revoked`，用于参考实现与测试；**API 持久化 / 响应只使用 canonical enum** `processed / skipped_no_messages / skipped_not_effective / frozen / failed`（`openapi.yaml` 的 `SettlementConversationOutcome`；`job_runs.stats` / `SettlementConversationResult.outcome` 同此）。参考实现提供 `settlement.to_api_outcome()` / `to_api_outcome_totals()` / `to_api_result()` 与常量 `API_OUTCOMES`，映射由测试锁定（`test_settlement.TestApiOutcomeMapping`）。

| 内部状态 / 条件（按判断顺序） | API `outcome` | API 字段 / 说明 |
| --- | --- | --- |
| `status="skipped_no_consent"`（无 / 单方同意、未到生效时间） | `skipped_not_effective` | `consent_effective=false`、`message_count=0`、`dynamics_updated=false`、`dynamics_frozen=false`（无冻结）；不抽取、不建 feature、不改画像 |
| `status="skipped_revoked"` 且已有 `dynamics` 行 | `frozen` | 内部已将 dynamics 冻结在最后一次结果；`consent_effective=false`、`message_count=0`、`dynamics_updated=false`、`dynamics_frozen=true`；不新增 / 不更新派生 |
| `status="skipped_revoked"` 且无 `dynamics` 行（从未结算过） | `skipped_not_effective` | 对齐 contract-notes「effective=false：有 dynamics 行 → `frozen`；无行 → `skipped_not_effective`」。内部状态仍为 `skipped_revoked`（不回写）；没有可冻结的结果，`dynamics_frozen=false` |
| `failed=True` 或 `status="failed"`（单会话处理异常 / 写库失败） | `failed` | 生产 adapter 捕获异常时置 `failed=True` / `status="failed"`；`consent_effective` 取读取时快照（若原本 effective 则为 true）、`dynamics_updated=false`；不影响同批其他会话（run 级 `partial`） |
| `status="settled"` 且窗口内**尝试过** LLM 抽取但全部失败（`extraction_attempted_days>0`、`extraction_succeeded_days==0`、`observations_in_window==0`） | `failed` | 行为信号仍已计算（A_d / dynamics）；日特征为 `failed` / `partial`；不覆盖已有画像；下次结算可重试补齐；run 级可由任务层置 `partial` |
| `status="settled"` 且 `eligible_message_count==0` 且 `features_in_window==0`（窗口内无合格消息、无任何可用行为 / 抽取） | `skipped_no_messages` | `message_count=0`、`observations_written=0`；参考实现仍按静默 / 宽限期重算 dynamics，故 `to_api_result` 的 `dynamics_updated=true`（API 可据自身实现决定是否更新动态；是否把这类会话算作「跳过」仅通过 outcome 表达） |
| `status="settled"` 其余情况：有合格消息 / 有窗口内可用行为或旧派生证据参与；含部分抽取失败、LLM 不可用未尝试但行为已处理 | `processed` | 部分日失败：`extraction_failed_days` 非空、对应日特征 `failed` / `partial`；API outcome 没有 `partial`，run 级 `job_runs.status` 可由任务层置 `partial` |
| 未知内部 `status` | 抛 `ValueError` | 不静默映射，避免脏数据写进 API |

- **`partial` 的归属**：`partial` 不是 `SettlementConversationOutcome` 的取值；它是 `job_runs.status`（`succeeded / partial / failed`）与日特征 `conversation_daily_features.status`（`extracted / partial / failed`；API 还含 `pending / skipped`）的语义。参考实现 `DailyFeature.status ∈ extracted / partial / failed`，本次新增 `ConversationSettlement` 字段不改日特征模型。
- **`to_api_result(settlement)`** 投影（字段名对齐 openapi `SettlementConversationResult`）：
  `conversation_id`、`consent_effective`（= 内部 `status=="settled"`）、`outcome`、`message_count`（= `eligible_message_count`：窗口内 `created_at >= effective_since`、发送者为参与者、落在窗口内的消息数）、`observations_written`（= `observations_in_window`）、`dynamics_updated`（= `status=="settled" and not failed`）、`dynamics_frozen`（= `dynamics is not None and dynamics.is_frozen`）、`note`（空串 → `null`）。
- **`to_api_outcome_totals(settlements)`** 按 API `SettlementTotals` 口径汇总：`conversations_total`、`processed`、`skipped`（= `skipped_no_messages` + `skipped_not_effective`）、`frozen`、`failed`。测试用 5 个会话断言 `{conversations_total:5, processed:1, skipped:2, frozen:1, failed:1}`。
- **好友**：好友且 effective 的会话按上表正常映射为 `processed` / `skipped_no_messages`；未同意 → `skipped_not_effective`；撤回 → `frozen`（有 dynamics 行）或 `skipped_not_effective`（无行）；**不新增 `skipped_friend`**。
- **新增的内部字段（不重命名旧字段）**：`ConversationSettlement.eligible_message_count`、`extraction_attempted_days`、`extraction_succeeded_days`、`failed`；`settled` 时由 `eligible` 和窗口内 features 的 `extraction_present / extraction_ok` 计算。这些字段只是投影依据，API 不应直接持久化内部 `status` 名。

---

## 8. 三层评分：底线、契合、互补

### 8.1 第一层：底线 gate（硬门控，一票否决，不进入加权求和）

`scoring.check_gate(viewer, candidate, profiles, ctx, include_visibility, cfg)` 收集**所有**命中的原因（`GateResult{passed, reasons}`）。顺序与规则：

| # | 检查 | 输入字段（`GateContext`） | 原因码 | 说明 |
| --- | --- | --- | --- | --- |
| 1 | 屏蔽 | `blocks`（无序 pair） | `blocked` | 任一方屏蔽另一方 |
| 2 | 举报 | `reports` | `reported` | 任一方举报另一方 |
| 3 | 安全限制 | `safety_restricted`（用户集合） | `safety_restricted` | 被举报处于安全限制 / 严重事件 |
| 4 | 极其不和 / 强烈拒绝 | `severe_conflict`（pair） | `severe_conflict` | 仅高置信度安全信号；阈值偏保守 |
| 5 | 关系预期硬冲突 | `expectations`（`open / friend_only / romance_only`，对齐 API/DB） | `expectation_conflict` | **只有**一方 `friend_only` 且另一方 `romance_only` 才冲突；`open` 永不构成硬条件；未知模式按 `open` 处理 |
| 6 | 显式底线不接受项 | `boundary_conflicts`（pair） | `boundary_conflict` | 命中用户在底线上明确表达的不接受项 |
| 7 | 价值观红线 | 由画像计算 | `value_redline:<dim>` | 任一 `values.*` 维度：双方 `confidence ≥ 0.5` 且归一化差异 `|Δ| ≥ 0.8` 才触发；阈值保守，避免误杀信息不足的人 |
| 8 | 可见性排除（仅推荐） | `friends`、`existing_chats`、`hidden`（有向 `(viewer, target)`） | `friend_exit_pool` / `existing_chat` / `hidden_or_ended` | 已有会话在会话列表，不进推荐；隐藏 / 结束只影响本人视图与推荐（有向） |

- **一票否决**：`passed = (reasons 为空)`；不进入加权求和，**不会被任何互补分抵消**。gate 失败时最终 `C = 0`、`K = 0`、`S = 0`（`c_raw` / `k_raw` 仍保留供诊断与测试，证明「原始互补分存在但被否决」）。
- 价值观红线只在双方置信度足够（≥0.5）时执行；`values.meaning`（信仰）同样参与 gate 与 C，但不可解释 / 不进理由。
- `include_visibility=False` 用于已有会话的画像 / 理由诊断（不因「已有会话」自我否决）；推荐排序必须 `include_visibility=True`。
- 曝光冷却（`exposure_cooldown`）不在 gate 内，由 `ranking` 在 gate 通过后排除。
- 关系预期默认 `open`（顺其自然）只作参考；只有明确选择 `friend_only`（只交朋友）/ `romance_only`（只想恋爱）才是硬条件；`friend_only` 与 `romance_only` 互相冲突（gate 排除）。【v2 已定 + API/DB 命名】

### 8.2 第二层：契合分 `C(u,v)`

对双方都有观测（`confidence > 0`）的维度计算；缺失维度不参与，不当作 0 或相似。

```text
sim_d(u,v) = 1 - |x_u,d - x_v,d|                      # x 为归一化值 [0,1]

C_V = Σ_{d∈values}    w_d^C c_ud c_vd sim_d / (Σ_{d∈values}    w_d^C c_ud c_vd + λ_V)
C_T = Σ_{d∈traits}    w_d^C c_ud c_vd sim_d / (Σ_{d∈traits}    w_d^C c_ud c_vd + λ_V)
C   = Σ_{d∈values∪traits} w_d^C c_ud c_vd sim_d / (Σ_{d∈values∪traits} w_d^C c_ud c_vd + λ_C)
```

- 权重：`values.*` `w_c = 1.0`；`traits.*` `w_c = 0.5`（参考特征，权重低于价值观）。
- 平滑项：`λ_V = 0.35`、`λ_C = 0.5`。含义：证据越少，分数越向 0 收缩（不确定性高），宁可交给探索，也不硬给高分 / 低分；全部缺失时为 0。
- `C` 与 `C_V` 独立计算：`C` 用于 `S` 的契合部分；`C_V` 用于互补门槛（§8.3）与「基本契合」判断；`C_T` 仅诊断用。
- 置信度加权：`c_ud c_vd` 越低，贡献越小；双方都缺失 / 任一方为 0 的维度不计。
- 分数始终在 `[0,1]`：`num ≤ den`，`C ≤ den/(den+λ) < 1`。

**固定样例（lin × zhou，`fixtures` 问卷，Likert 1–7 口径）**：`support_values = 1.3928`、`support_traits = 0.3852`、`support_all = 1.7780`；`C_V = 0.637985`、`C_T = 0.385147`、`C = 0.612397`。

**`C_V` 的额外规则**

- 价值观部分权重最高、不作互补项来源。
- `C_V < τ_compat (= 0.55)` 时：不展示互补理由、`K = 0`（见 §8.3）。
- 价值观冲突由 gate 直接排除，不通过降低权重来「和解」。

### 8.3 第三层：互补分 `K(u,v)`

只在**互补域**（`interests`、`style`，注册表中 `weight_k > 0, g > 0`）且**通过底线、基本契合**的候选上计算；**价值观 / 性格 / 状态维度永不进入 K**（注册表自检保证 values 无 `weight_k/g`；`state` 不计分）。

```text
diff_d     = 1 - sim_d = |x_u,d - x_v,d|
conflict_d = 0                                   if diff_d <= conflict_after_d
           = clamp((diff_d - conflict_after_d) / (1 - conflict_after_d), 0, 1)   otherwise
contribution_d = w_d^K * c_ud * c_vd * diff_d * (1 - conflict_d) * g_d

K_raw = Σ_{d∈I∪S} contribution_d / (Σ_{d∈I∪S} w_d^K c_ud c_vd + λ_K)

K = 1[通过底线] * 1[C_V >= τ_compat] * K_raw
```

- 权重 / 先验：`w_d^K = 1.0`（兴趣与风格）；`g_d`：兴趣 `0.6`、节奏 / 表达 `0.3`、价值观 `0`；`λ_K = 0.4`。
- `conflict_d` 规则先验：`style.communication`、`style.planning` 的 `conflict_after = 0.85`（差异极大时更可能是不舒服的摩擦而非互补，按线性抵消）；其余风格和兴趣 `conflict_after = 1.0`（差异本身不产生冲突）。后续可由负反馈 / 离线分析学习（P2）。
- **不是所有差异都算互补**：只有在互补域、通过底线、`C_V ≥ 0.55`、无冲突（`conflict_d < 1`）时才有正贡献；差异本身不产生分数。
- 若某维度双方未同时观测（例如一方跳过 Q06），该维度不计入 support / 分子；兴趣的「未选」观测（0.0，c=0.45）是弱证据，会以较低权重参与差异与 support。
- **互补要单独验证**【v2 已定】：推荐理由只能说「可能的互补点」；生产记录曝光特征快照与后续结果（继续聊、加好友、隐藏 / 结束 / 举报）用于离线分析 `g_d`；数据不足时保持先验、不乱学。48h 不做在线学习，只记快照。

**固定样例（lin × zhou）**：`K_raw = 0.254653`（support = 5.32605），通过底线且 `C_V = 0.637985 ≥ 0.55` → `K = 0.254653`。

### 8.4 合成与排序

```text
S(u,v) = π_u * C(u,v) + (1 - π_u) * K(u,v)        仅对通过底线 gate 的候选；否则 S = 0
```

- `π_u` 是**观看者** u 的相近 / 互补权重（§9），因此 `S(u,v)` 与 `S(v,u)` 可以不同；推荐列表按每个观看者自己的 `S` 排序。
- 固定样例：`C = 0.612397`、`K = 0.254653`；`π=0.25 → S=0.344089`；`π=0.5 → S=0.433525`；`π=0.75 → S=0.522961`；`π=1 → S=C`；`π=0 → S=K`。
- 显式验证（`test_scoring`）：`π` 越大 `S` 越高（该样例 C > K）；`S` 始终 `[0,1]`。
- 已有会话不走推荐列表的 `S` 排序：它们的顺序与透明度由 §10 的动态强度（presence → order_key）决定；静态 `S` 仅作为推荐列表的先验来源，**不在已有会话排序中使用**（简化项，见 §14）。若后续需要（计划书 6.6.4「静态 S 只作为先验（权重很小）」），可在 `order_key = presence + 0.05 * S` 上做配置启用的 P1 扩展，但需注意 `S` 不对称与不得外泄。

### 8.5 三层关系的测试证据

- **价值观冲突不可被互补抵消**：`test_scoring.TestValueConflictNotOffset.test_value_redline_cannot_be_offset_by_huge_complement` 与 `test_redlines`：构造价值观红线冲突（`values.family` 1.0 vs 0.05，双方置信 ≥0.5）+ 强互补兴趣（差异大、`K_raw > 0.2`）→ gate 失败（`value_redline:values.family`），`K=0, C=0, S=0`，理由为空。
- **底线一票**：`test_scoring.TestGateVeto.test_each_safety_gate_reason_vetoes_and_zeroes_complement` 对屏蔽、举报（逆序 pair）、安全限制、严重冲突、底线冲突、关系预期硬冲突逐一断言 `S=0` 且原始互补分 > 0。
- **基本契合门槛**：`test_complement_is_zero_below_basic_compatibility`：价值观中等差异（通过底线、`C_V = 0.424 < 0.55`）+ 强互补 → `K_raw > 0.2` 但 `K = 0`、`S = π*C`、无互补理由。
- **缺失维度不是 0 / 不相似**：`test_missing_dimensions_are_unknown_not_zero`：只有一方有某个价值观维度时 `support_values = 0`、`C_V = 0`，该维度不参与；`C` 只由双方共有的 `traits.ne` 组成。

---

## 9. π_u（相近 / 互补权重）与探索配额

### 9.1 用户明示倾向 → 先验

```text
stated_preference_u ∈ [-1, 1]     # 用户可轻量表达「更想认识相近(+1) / 互补(-1) 的人」，只作参考
prior_u = clip(0.5 + 0.25 * stated_preference_u, 0.05, 0.95)
```

- 用户明示倾向 **只影响先验**，不直接决定结果；最终由行为证据更新；用户可表达但算法独立验证并决定，且保留探索比例。【v2 已定】
- 默认 `stated_preference = 0` → `prior = 0.5`。样例：`stated=-1 → 0.25`、`-0.5 → 0.375`、`0 → 0.5`、`0.5 → 0.625`、`1 → 0.75`。

**与 API/DB 字段对齐（`matching_preference.stated_similarity`，API v1.1 / `user_matching_preferences`）**

| API/DB `matching_preference.stated_similarity` | 含义 | 算法内部 `stated_preference` | `prior_u` | 默认 `π_u`（无行为证据时） |
| --- | --- | --- | --- | --- |
| `0.0` | 更想认识相近的人 | `+1.0` | `0.75` | `0.75` |
| `0.25` | 略偏相近 | `+0.5` | `0.625` | `0.625` |
| `0.5`（默认 / 无行） | 中性 | `0.0` | `0.5` | `0.5` |
| `0.75` | 略偏互补 | `-0.5` | `0.375` | `0.375` |
| `1.0` | 更想认识互补的人 | `-1.0` | `0.25` | `0.25`（clip 下限） |

```text
stated_preference = 1 - 2 * stated_similarity          # 0 -> +1（相近）；0.5 -> 0；1 -> -1（互补）
stated_similarity = (1 - stated_preference) / 2        # 逆映射（写库 / 展示同步）
```

- 参考实现：`preferences.stated_preference_from_similarity()` / `stated_similarity_from_preference()` / `compute_pi_u_from_similarity()`；`ranking.build_recommendation_plan(..., stated_similarity=...)` 提供时优先于 `stated_preference`（两者同时给时以 API 口径为准），保留 `stated_preference ∈ [-1,1]` 入参兼容。
- `stated_similarity` 越界按 `[0,1]` clamp；API 写入侧应返回 422（参考实现不做 API 校验）。
- **边界**：该偏好只作 `π_u` 先验 / 探索参考；**不进入画像维度、不作为硬门控、不向他人展示、不进入推荐理由 / 会话卡片**；无行等价 `0.5`（中性）。【API 契约 / 本轮审查口径】

### 9.2 行为证据（P2 预留，48h 不启用在线学习）

```text
PreferenceEvidence{similar_positive, similar_total, complement_positive, complement_total}
若 total >= 20:
    r_sim  = (similar_positive + 1) / (similar_total + 2)        # Beta(1,1) 后验均值
    r_comp = (complement_positive + 1) / (complement_total + 2)
    behavior_evidence = 1.5 * (r_sim - r_comp)
否则 behavior_evidence = 0
π_u = clip(sigmoid(logit(prior_u) + behavior_evidence), 0.25, 0.90)
```

- `π_min = 0.25`、`π_max = 0.90` 防止完全偏向一边（计划书 6.7 / 6.13）。
- Beta 计数、收缩、最少样本数（20）都是 P2 设计；48h 只记录曝光特征快照与 `π_u` / `g_d` 先验，不做在线学习。「相近与互补的权重按每个人的反馈动态学习」是 v2 已定方向，实现时机为 P2。
- 参考实现 `preferences.compute_pi_u(stated_preference, evidence, cfg)` 纯函数可测；`test_preferences_ranking.TestPiU` 验证先验、Beta 后验、clip。

### 9.3 用户成熟度、探索比例与推荐量

```text
profile_confidence = 0.5 * coverage + 0.5 * mean_confidence          # 0..1（§4.4）
user_confidence_u  = clamp(0.6 * profile_confidence + 0.4 * min(1, effective_sessions / 3), 0, 1)
explore_ratio_u    = clip(0.5 - 0.4 * user_confidence_u, 0.10, 0.50)
N_u                = round_half_up(5 + (12 - 5) * (1 - user_confidence_u))   # 5..12
```

- `effective_sessions`：该用户已产生至少一次结算的「双方有效同意」会话数（计划书 6.7：「用 coverage + mean_confidence + 已产生有效会话数来决定」）；参考实现由调用方传入，48h 不做复杂统计。
- 新用户探索空间更宽，随画像置信度与有效会话增加逐步收窄，但**仍然保留下限**（探索比例 ≥0.1、推荐量 ≥5、互补域与探索名额不被砍掉）——v2 4.6「新用户先给更宽的探索空间，再逐渐收窄」的算法落点。
- 默认样例：完整问卷、0 个有效会话 → `user_conf = 0.467625`、`ratio = 0.31295`、`N = 9`；完整问卷 + 3 个有效会话 → `user_conf = 0.867625`、`ratio = 0.15295`、`N = 6`；空画像（全部跳过）+ 0 会话 → `user_conf = 0`、`ratio = 0.5`、`N = 12`。阈值与权重（0.6/0.4/3、5/12、0.1/0.5）均为【建议默认参数】。
- 说明：计划书 6.13 把「新用户约 0.5 探索比例 / 12 个推荐」作为初始值；按本公式，只有低置信度新用户才达到 0.5 / 12，已完整作答但尚无会话的用户处于中间态（0.31 / 9）。这是为了让「画像置信度 + 有效会话数」共同决定成熟度，属于建议默认，可调。

### 9.4 名额分配、探索池、冷却与穿插（`ranking.build_recommendation_plan`）

对观看者 u：

1. 计算 `profile_summary` → `user_confidence` → `explore_ratio`、`N = recommendation_budget(...)`；`π = compute_pi_u(...)`。
2. 遍历候选（去重、排除自己）：
   - `score_pair(u, v, profiles, ctx, pi_u=π, include_visibility=True)`；gate 失败 → 记入 `excluded[v] = reasons`，不进候选；
   - 曝光冷却：若 `last_exposed_day[v]` 存在且 `(today - last_exposed_day).days < 7`，**且** v 不在 `opened_candidates`（打开过会话 / 加好友）→ 排除，原因 `exposure_cooldown`；
   - 通过者进入 `eligible`，按 `(-S, candidate_id)` 排序。
3. `n = min(N, len(eligible))`；若 `n = 0` 返回空计划；`allocate_slots(n, ratio)`：
   - `n = 1` → `(1, 0)`；
   - 否则 `explore = clamp(round_half_up(n * ratio), 1, n-1)`，`exploit = n - explore`。
4. **利用名额**：`eligible[:exploit_slots]`（按 S 从高到低）。
5. **探索池**：从**剩余全部合格候选**（`eligible[exploit_slots:]`，包含未进 top n 的候选）中按 `(候选 profile_confidence 升序, exposure_count 升序, candidate_id 升序)` 取 `explore_slots` 个：
   - 优先画像不确定（置信度低）、曝光次数少、与已曝光分布不同的合格候选；
   - 探索候选**同样必须通过底线 gate 与冷却**，不会随机抓一个价值观冲突的人。
6. **穿插**：explore 名额均匀插入最终列表（不是全部堆在末尾）：
   ```text
   positions_k = round((k+1) * n / (e+1)) - 1, k=0..e-1          # 0-based
   冲突时向后找空位；利用项与探索项各自保持原有相对顺序
   ```
   例：n=8, e=2 → 位置 2、4（0-based）；n=12, e=6 → 位置 1、2、4、6、8、9。
7. 返回 `RecommendationPlan{viewer, requested_n, user_confidence, explore_ratio, exploit_slots, explore_slots, items[{candidate_id, mode, score, c, k, pi}], excluded}`。**`plan` 含内部 S / C / K，仅供服务端排序，绝不进入对外 DTO**（§12）。

- 若剩余候选不足，探索名额让回给利用候补；`explore_slots` 报告实际数量。
- 新用户 / 冷启动：`coverage` 低 → 探索比例高；缺失维度不当作 0；推荐理由只用已知维度（§11）。
- 曝光冷却绕过条件在推荐场景中通常与可见性排除重叠（已打开会话 / 好友会先被 gate 排掉），冷却主要防止「展示过但未打开」的候选短期重复出现；`opened_candidates` 参数用于策略测试与后续扩展。
- 推荐池去重（好友、已有会话、已隐藏 / 结束的人不再出现）由 `GateContext` 的 `friends / existing_chats / hidden` 实现；「被屏蔽 / 举报」由 `blocks / reports` 实现。【计划书 8.2 第 10 项默认】
- MMR / 多样性惩罚、推荐疲劳、曝光上限、学习排序不在 MVP（P1 / P2）；参考实现只做 ε 名额 + 冷却 + 确定性探索排序。

### 9.5 曝光记录与学习信号（生产要求，参考实现不落库）

- 每次曝光保存特征快照（哪些维度相近、哪些有差异）、`π_u`、理由来源、`model/feature_version`；后续继续聊 / 加好友 / 隐藏 / 结束 / 举报作为学习信号。
- 48h 只记录不学习；开发期离线评估、手动调参；`g_d` 与 `π_u` 的学习至少需要数百次有效曝光后再启用（计划书 6.11）。
- 曝光 / 学习都必须先过同意门控：未经双方同意的对话数据不进入匹配与曝光特征。

---

## 10. 淡化、强化与恢复（作用于会话列表卡片）

### 10.1 作用位置与原则

- **淡化作用在会话列表卡片**：排序 + 透明度；聊天内消息气泡不变。【本轮已确认】
- **只淡化不删除**；不会自动彻底消失；最低存在感由地板保证；只有用户主动隐藏 / 结束才会离开列表（且只能本人从历史恢复，系统不主动再次推荐）。【v2 已定】
- 相近型与互补型采用同一套动态逻辑，只是 `S` 的先验来源不同；静态 `S` 不参与已有会话排序（简化，§14）。
- 文案温和：不写「你们不合适」「算法认为你们不匹配」，不发惩罚性通知。
- 低存在感可通过重新互动恢复（读取视图即时抬高 recency，下一次结算正式重算）。【v2 已定】

### 10.2 输入

- `a7`：7 天行为互动分（§7.3 / §7.5；沉默日 = 0）。
- `l7`：有观测日的对话质量分（§7.4 / §7.5；不把沉默当质量差）。
- `recency`：`exp(-silent_days / 3)`；`silent_days = (T - last_message_day).days`；若从未有消息：`silent_days = (T - created_at.date()).days`、`recency = 0`。
- `mutual_score`：窗口内双方都发过言的天数 / 7。
- `grace_active`：会话创建日距结算日（或读取日）< 3 天。
- `consent_ok`：双方有效同意；撤回 → 冻结（§10.5）。
- 关系状态：好友置顶、不参与公式；隐藏 / 结束不进列表。

### 10.3 公式（`dynamics.compute_presence`）

```text
z = 1.8 * a7 + 1.2 * l7 + 1.0 * recency + 1.0 * mutual_score - 0.5 * silent_days
presence = floor_presence + (1 - floor_presence) * sigmoid(z)
若 grace_active: presence = max(presence, grace_presence)
presence = clamp(presence, floor_presence, 1.0)

opacity = opacity_floor + (1 - opacity_floor) * presence
order_key = presence
```

默认参数：`floor_presence = 0.15`、`opacity_floor = 0.20`、`grace_days = 3`、`grace_presence = 0.60`、`w_a7 = 1.8`、`w_l7 = 1.2`、`w_recency = 1.0`、`w_mutual = 1.0`、`w_silent = 0.5`、`recency_tau_days = 3.0`。全部【建议默认参数】，可调。

数值参考（来自参考实现）：
- 最差输入（A7=0、L7=0、recency=0、mutual=0、silent=365）→ `presence = 0.15`（floor），`opacity = 0.32`；**永远 ≥ floor、> 0**。
- 无互动、刚建会话（非宽限期，silent=0）→ `presence = 0.575`；宽限期内 → `presence = 0.60`。
- 健康互动（A7=0.75、L7=0.8、recency=1、mutual=1、silent=0）→ `presence ≈ 0.9887`。
- 弱互动（A7=0.05、L7=0.1、recency=0.1、mutual=0、silent=6）→ `presence ≈ 0.2040`。

> 透明度地板说明：计划书 6.13 写「透明度地板 0.2」、6.8 公式写 `opacity = opacity_floor + (1-opacity_floor)*presence`。本规格采用 6.8 公式：当 `presence` 到达存在感地板 0.15 时，`opacity = 0.2 + 0.8*0.15 = 0.32`。`opacity_floor = 0.2` 是公式参数、也是下限下界；若产品希望「最低可见透明度恰好 0.2」，把映射改为 `opacity_floor + (1-opacity_floor) * ((presence-floor)/(1-floor))` 即可（UI 映射可调，不影响排序与冻结语义）。

### 10.4 宽限期、排序与读取

- **宽限期**：新会话 `grace_days` 天内 `presence ≥ 0.60`，避免刚打开还没聊就被淡化；之后按正常公式衰减（仍 ≥ 0.15）。计划书建议 2～3 天，默认 3 天。
- **排序**：好友 `pinned` 最前（`sort_key` 第 0 组），其后 active 按 `presence`（`order_key`）降序，再按最新消息时间降序、会话 id 稳定排序；隐藏 / 结束不出现在列表（历史恢复由用户主动操作）。【参考实现口径 / 计划书 6.8】
- **读取时的重新互动**（`dynamics.presence_view`）：
  - 若传来 `latest_message_at`（来自 chat 模块的最新消息），且它的日期**晚于**已结算的 `last_message_day`（或原本无消息）→ 即时用新日期重算 `silent_days`、`recency` 并重算 presence / opacity（`A7 / L7 / mutual` 仍用上次结算值）；下一次结算正式全量重算。
  - 没有新消息 → 直接返回结算时存下的 `presence / opacity`（不会无端变化）。
  - 冻结 / 已撤回 → 忽略最新消息，返回最后结果（`frozen=True`、`state="frozen"`）。
  - 好友 → `presence=1.0, opacity=1.0, pinned=True, state="friend"`，不参与公式。
  - 无 `dynamics`（未进入匹配 / 从未结算）→ 中性 `presence=0.5, opacity=1.0, state="default"`，不淡化。
- `Dynamics` 字段（对齐 data-model）：`conversation_id, a7, l7, presence, opacity, order_key(=presence), mutual_score, last_message_day, silent_days, recency_score, grace_active, created_day, computed_for_date, window_start, window_end, inputs, is_frozen, frozen_at, dynamics_version`。对外只给 `dynamics.{presence, opacity, state, computed_for_date}`；`a7/l7/order_key/inputs` 不对外。

### 10.5 冻结与好友

- **撤回冻结**：`is_frozen=True`、`frozen_at=now`；`presence / opacity / order_key / a7 / l7` 保持最后一次结算结果；`presence_view` 返回 stored 值、`frozen=True`、`state="frozen"`；卡片仍在列表（不删除）。重新同意后下一次结算重新计算并解除冻结。
- **好友**：`is_friend=True` → 卡片 `pinned=True`、`dynamics={presence:1.0, opacity:1.0, state:"friend", computed_for_date: ...}`；不参与淡化公式；排序最前；双方退出推荐池（`GateContext.friends`）。**好友关系不改变匹配同意与结算**：好友且双方 `effective` 时仍按 §7 参与抽取 / 结算（画像、短期状态、动态计算），只是卡片不淡化；好友但未有效同意则同样 skip（单方 / 无同意）或 `skipped_revoked` 冻结（撤回），不新增 `skipped_friend`。
- **`consent.frozen` 仅由撤回触发**：`dyn.is_frozen` 或同意被撤回时为 true；未同意 / 单方同意、block、好友关系都不会置 `consent.frozen`。`dynamics.state` 仍按 default / active / frozen / friend 表示卡片动态状态。
- **隐藏 / 结束**：`state` 为 `hidden` / `ended` 的会话不出现在会话列表（`conversation_list_dto` 过滤），只在历史页；系统不主动再推荐。
- **不自动消失**：自动状态只影响排序与透明度；`presence ≥ floor_presence`、`opacity ≥ opacity_floor`；没有任何自动关闭 / 删除 / 拉黑路径。
- **默认基线（与 API v1.1 对齐并锁定）**：无 `dynamics` 行（未同意 / 未结算 / 未进入匹配）显示 `presence=0.50, opacity=1.0, state="default"`，不淡化；宽限期（行存在时）由算法保证 `presence ≥ 0.60`；不要把默认基线改成 `presence=1.0`。

---

## 11. 推荐理由与开场话题

### 11.1 推荐理由（详情页）

**结构**：1～2 条共同点 + 0～1 条互补点（互补点只在 §8.3 的 `K > 0` 成立时出现；列表页不展示理由）。每条理由 = `{type: "common"|"complement", label, text}`，**对齐 API 1.1.1 / UX**：
- `type` 区分共同点 / 互补点；
- **`label` 是分类展示标签**：`common → 可能的共同点`、`complement → 可能的互补点`（与 `type` 一一对应，**不是单个维度名**）；
- `text` 是模板句，可包含维度短名（如「音乐」「烹饪」）与极性词；维度短名**只出现在 `text` 里**，48h 不额外返回维度展示名字段；
- 三者都不含数字、百分比、答案原文、敏感维度或对他人的定性。

参考实现：内部 `explanations.Reason` 保留 `dimension_key` / `dimension_label` 用于事实检查、排序与调试（**不进入公开 DTO**）；`Reason.label` 属性由 `type` 通过 `REASON_LABELS` 映射为分类展示标签，`to_public()` 只输出 `{type, label, text}`。

**来源与选择**（`explanations.build_reasons`，模板化、无模型自由发挥；下表 `{维度名}` 指内部 `dimension_label`，仅用于填充 `text`）：

| 类型 | 维度范围（须 `explainable=true`） | 条件 | 模板（填充进 `text`） |
| --- | --- | --- | --- |
| 共同点（价值观） | `values.family/growth/freedom/security/altruism/achievement/aesthetics/order`（`values.meaning` 不可解释） | 双方 `conf ≥ 0.5`、`sim ≥ 0.75`、**双方值均 ≥ 0.55**（都处于高侧，避免把都低误说成「都很看重」） | 「你们都很看重{维度名}，这一点上应该很容易聊到一起。」 |
| 共同点（兴趣） | `interests.*` | 双方 `conf ≥ 0.5`、均选中（`value ≥ 0.5`）、`sim ≥ 0.75` | 「你们都喜欢{维度名}，可以从这里聊起。」 |
| 共同点（风格） | `style.*` | 双方 `conf ≥ 0.5`、`sim ≥ 0.75` | 「你们在{维度名}上比较合拍。」 |
| 互补点（兴趣 / 风格） | `interests.*` / `style.*` | `K > 0`（通过底线且 `C_V ≥ 0.55`）；双方 `conf ≥ 0.4`；`diff ≥ 0.35`；`conflict < 1`；贡献 > 0；取贡献最高 1 个 | 兴趣：「TA 对{维度名}更感兴趣一些，而你还不太了解，也许能带来一点新鲜感。」/「你对{维度名}更感兴趣一些，TA 还不太了解，也许可以带 TA 认识一下。」；风格：「你们在{维度名}上不太一样：一个更{pole_high}，一个更{pole_low}。如果愿意，可以聊聊彼此的习惯，也许会互相带来新的体验。」 |

- 排序：按 `contribution = w * c_u * c_v * sim`（共同点）或 `w * c_u * c_v * diff * (1-conflict) * g`（互补点）降序，键名稳定兜底；共同点取前 `max_common_reasons = 2`，互补点取前 `max_complement_reasons = 1`。
- **事实性检查**：每条理由必须对应一个实际参与计算的维度与贡献；没有证据 → 不显示理由 / 降级为泛化文案（API 可自行展示空状态文案），不编造；`values.meaning`、`traits.*`（荣格八维等）、`state.*` 永不进入理由。
- **禁止**：分数 / 百分比 / 问题答案原文 / 对他人的定性（「TA 是一个内向的人」）/ 隐私推断 / 敏感维度内容（信仰、健康、政治倾向等直接文本）/ 「算法认定你们互补」等断言。参考实现通过 `text_safety.ensure_safe_public_text` 校验每条公开 `label`（固定为分类展示标签，天然安全）与 `text`：不允许数字、换行、禁止词（分数、匹配度、% 、算法认为、系统觉得、你们不合适、信仰、宗教、健康、疾病、性取向、收入、学历、抑郁、诊断、人格类型、TA 是一个… 等）；`text` 还必须包含对应维度短名（事实性）。
- 固定样例（lin → zhou）输出：
  - `{type: common, label: 可能的共同点, text: 你们都喜欢音乐，可以从这里聊起。}`
  - `{type: common, label: 可能的共同点, text: 你们都很看重成长与自我实现，这一点上应该很容易聊到一起。}`
  - `{type: complement, label: 可能的互补点, text: TA 对烹饪更感兴趣一些，而你还不太了解，也许能带来一点新鲜感。}`
- 若以后用 LLM 润色：只允许改写模板事实、不允许引入新事实；MVP 完全不用 LLM 生成理由。【v2 已定 / 建议】

### 11.2 开场话题（2～3 个）

**输入**：双方共享兴趣标签、互补兴趣、最近一次抽取得到的对话话题（`topics`，可选）、通用兜底；不引用聊天原文。**生成优先级**（`topics.suggest_topics`，模板化、确定性）：

1. 共享兴趣（双方选中且 `explainable`，`conf ≥ 0.4`）→ 最多 2 个：
   - 「最近在{label}上有什么新发现吗？」
   - 「如果要给对方推荐一件和{label}有关的事，你会选什么？」
2. 互补兴趣（一方选中、另一方未选，双方 `conf ≥ 0.4`）→ 最多 1 个，邀请分享口吻，不直接透露对方画像：
   - 「有没有一件和{label}有关、一直想尝试但还没开始的事？」
3. 最近对话话题（来自抽取 `topics`，必须先通过敏感词 / 数字 / 长度过滤）→ 最多 1 个：
   - 「接着上次聊到的「{topic}」，还有哪些想继续聊的？」
4. 固定通用兜底（保证 2～3 个）：
   - 「最近有什么让你觉得很值得的小事？」「周末一般喜欢怎么安排？」「最近有没有想尝试的新东西？」「平时忙碌之后，你喜欢怎么放松？」

**约束**：优先共享维度；互补域用邀请口吻；不暴露画像细节（不直接说 TA 的标签，除了共享 / 邀请分享口吻）；不说「系统觉得你们匹配」；不涉及敏感维度；不允许包含聊天原文引用；输出 2～3 个、去重、不含数字 / 百分比；敏感词 / 数字 / 过长的话题候选直接丢弃（`text_safety.is_safe_topic_candidate`）。开启私聊时生成一次；手动换一批属 P1。【v2 已定 / 建议】

**固定样例**（lin × zhou，`recent_topics=["最近在读的书"]`）：
`['最近在音乐上有什么新发现吗？', '有没有一件和烹饪有关、一直想尝试但还没开始的事？', '接着上次聊到的「最近在读的书」，还有哪些想继续聊的？']`

### 11.3 基本画像摘要（列表页）

- 对外只有 `profile_summary{public_tags, public_line}`（对齐 data-model / openapi）。
- `public_tags`：3～5 个（可用不足 3 个时按实际数量），**只从 explainable 的兴趣 / 风格等非敏感维度取**：兴趣标签（选中且 `conf ≥ 0.4`）；风格极性标签（`value ≥ 0.65` 取 `tag_high`、`≤ 0.35` 取 `tag_low`，`conf ≥ 0.5`）；按置信度 / 强度排序、去重、最多 5 个；每个标签过 `ensure_safe_public_text`。
- `public_line`：一句模板自述：「平时喜欢{前三个标签}，也愿意认识新朋友。」无标签时用「刚来这里，想慢慢认识新朋友。」；不含数字 / 分数 / 答案。
- 不展示具体答案、不展示分数、不展示「性格类型」；用户不能编辑摘要（防伪装）；摘要范围由 `explainable` 控制。固定样例（Likert 1–7 口径）：lin → `['阅读', '旅行', '户外', '音乐', '沟通直接']`；zhou → `['音乐', '烹饪', '宠物', '影视', '沟通委婉']`。

---

## 12. 对外 DTO 与「无分数 / 无答案」约束

### 12.1 对外结构（与 `docs/prototype/api/openapi.yaml` 冻结版一致）

**推荐列表 item**（`GET /recommendations`）：

```json
{
  "candidate_id": "zhou",
  "display_name": "周一",
  "avatar_url": "avatar://zhou",
  "profile_summary": {
    "public_tags": ["音乐", "烹饪", "宠物", "影视", "沟通委婉"],
    "public_line": "平时喜欢音乐、烹饪、宠物，也愿意认识新朋友。"
  }
}
```

**推荐详情 item**（`GET /recommendations/{candidate_id}`）：列表字段 + `reasons: [{type, label, text}]`（`maxItems: 3`）。`label` 为分类展示标签（`可能的共同点` / `可能的互补点`，与 `type` 对应；不是维度名）；维度短名只出现在 `text` 中；不返回 `dimension_key` / `dimension_label` 等字段。固定样例（lin → zhou，Likert 1–7 / 1.1.1 口径）：

```json
"reasons": [
  {"type": "common", "label": "可能的共同点", "text": "你们都喜欢音乐，可以从这里聊起。"},
  {"type": "common", "label": "可能的共同点", "text": "你们都很看重成长与自我实现，这一点上应该很容易聊到一起。"},
  {"type": "complement", "label": "可能的互补点", "text": "TA 对烹饪更感兴趣一些，而你还不太了解，也许能带来一点新鲜感。"}
]
```

**会话列表 item**（`GET /conversations`；数值仅作结构示意）：

```json
{
  "conversation_id": "c1",
  "peer": {"id": "lin", "display_name": "林一", "avatar_url": "avatar://lin"},
  "state": "active",
  "friend_state": "none",
  "friend_request_id": null,
  "consent": {
    "conversation_id": "c1",
    "my_status": "granted",
    "peer_status": "granted",
    "effective": true,
    "effective_since": "2026-01-02T12:00:00",
    "frozen": false
  },
  "dynamics": {
    "presence": 0.8123,
    "opacity": 0.8498,
    "state": "active",
    "computed_for_date": "2026-01-10"
  },
  "pinned": false,
  "is_friend": false,
  "last_message": null
}
```

- `dynamics.state` ∈ `default`（未进入匹配 / 从未结算）| `active` | `frozen` | `friend`。
- `consent.effective_since` 仅在 `effective=true` 时非空（否则 `null`）；`dynamics.computed_for_date` 在 `state=default` 时为 `null`。
- **默认基线（API v1.1 口径）**：无 dynamics 行时 `dynamics={presence:0.50, opacity:1.0, state:"default", computed_for_date:null}`；宽限期由算法保证 `presence ≥ 0.60`（`config.unconsented_presence=0.50`、`grace_presence=0.60`，不改为 1.0）。
- **`consent.frozen` 只由撤回触发**（`dyn.is_frozen` 或同意被撤回）；未同意 / 单方同意、block、好友关系都不置 `frozen`。
- `display_name` / `avatar_url` / `last_message` / `friend_state` / `friend_request_id` 由 API / 数据层填充；参考实现默认 `none / null / null`（见 README）。
- `presence` / `opacity` 允许对外（会话卡片排序与透明度需要；计划书 5.2 / 6.8）；它们不是匹配分，也不含 `a7/l7/order_key` 等内部量。

### 12.2 禁出字段（参考实现自检）

`dto.find_forbidden_fields(obj)` 递归检查任意 key：
- 精确禁出：`c`、`k`、`s`、`pi`、`a7`、`l7`、`c_raw`、`k_raw`、`c_values`；
- 包含即禁出：`score`、`answer`、`confidence`、`rank_key`、`order_key`、`compatibility`、`complementarity`。

`assert_public_dto_clean(obj)` 在 `recommendation_list_dto`、`recommendation_detail_dto`、`conversation_list_dto` 返回前调用；一旦检测到禁出字段抛 `DtoLeakError`（测试也会断言）。`public_json(dto)` 用于测试 JSON 文本中不含 `"score" / "answer" / "confidence" / "order_key" / "a7" / "l7"`。

参考实现的测试断言（节选）：
- 推荐列表 item 的 key 集合**恰好**是 `{candidate_id, display_name, avatar_url, profile_summary}`；`profile_summary` 恰好 `{public_tags, public_line}`；
- 详情 reasons 每个恰好 `{type, label, text}`；`label` 必须是对应 `type` 的分类展示标签（`common → 可能的共同点`、`complement → 可能的互补点`），**不是维度名**；`text` 含维度短名且无数字、无非安全词，不出现「算法」「系统」「分数」「%」「一定互补」「算法认定」；公开 JSON 不含 `dimension_key` / `dimension_label` 等内部字段；
- 会话列表 item 的 `dynamics` 恰好 `{presence, opacity, state, computed_for_date}`，`consent` 恰好 `{conversation_id, my_status, peer_status, effective, effective_since, frozen}`；JSON 不含 `order_key / a7 / l7 / score`；
- 全部对外 DTO 不含 `Q01`（题号）、`values.family`（维度 key）、`%`；
- 会话列表 DTO 的 `presence ≥ floor_presence`、`opacity ≥ opacity_floor`；好友 `state="friend"` 且 `presence=opacity=1.0`。

### 12.3 信息分层（对应计划书 6.10）

1. **原始层**：`messages`，只有聊天模块读写；算法层只拿元数据与已同意的新增消息文本（发给 LLM 时最小化；日志不落正文）。
2. **派生层**：`profile_observations`、`conversation_daily_features`、`user_profiles`、`conversation_dynamics`——只存结构化特征、置信度、日期、来源对话 / 消息 ID，**不复制原文**；匹配与推荐只读这一层。
3. **对外层**：推荐理由、话题、排序、透明度；不含分数、原文、敏感属性。

---

## 13. 建议默认参数表（全部可配置，集中定义在 `AlgoConfig`）

| 分组 | 参数 | 默认值 | 说明 / 状态 |
| --- | --- | --- | --- |
| 置信度门控 | `min_conf_short` | 0.60 | 短期状态门槛【建议默认】 |
| | `min_conf_long` | 0.80 | 长期画像单条门槛【建议默认】 |
| | `min_long_days` | 2 | 长期需跨 ≥2 个独立日期【建议默认】 |
| | `max_daily_delta` | 0.05 | 长期单日变化封顶【建议默认】 |
| | `alpha_long` | 0.03 | values / traits EWMA【建议默认】 |
| | `alpha_mid` | 0.06 | interests / style EWMA【建议默认】 |
| | `alpha_long_conf` | 0.05 | 每个合格观测日的置信度增量【建议默认】 |
| | `half_life_short` | 3.0 天 | 短期状态半衰期【建议默认】 |
| | `short_prior_weight` | 0.5 | 短期旧值先验权重【建议默认】 |
| | `questionnaire_conf_cap` | 0.95 | 问卷多来源置信度上限【建议默认】 |
| 契合 | `lambda_c` | 0.5 | C(V∪T) 平滑【建议默认】 |
| | `lambda_v` | 0.35 | C_V / C_T 平滑【建议默认】 |
| | `tau_compat` | 0.55 | 基本契合门槛（低于则 K=0）【建议默认】 |
| | `value_gate_min_conf` | 0.5 | 价值观红线最低置信度【建议默认】 |
| | `value_redline_diff` | 0.8 | 价值观红线差异阈值【建议默认】 |
| 互补 | `lambda_k` | 0.4 | K 平滑【建议默认】 |
| π_u | `beta_stated` | 0.25 | 明示倾向→先验强度【建议默认】 |
| | `pi_min` / `pi_max` | 0.25 / 0.90 | π 范围【建议默认 / 计划书 6.13】 |
| | `behavior_strength` | 1.5 | 行为证据 logit 强度【建议默认，P2】 |
| | `min_learning_samples` | 20 | 行为学习最少样本【建议默认，P2】 |
| | `beta_prior_a` / `beta_prior_b` | 1.0 / 1.0 | Beta 先验【建议默认，P2】 |
| 推荐 / 探索 | `rec_n_min` / `rec_n_max` | 5 / 12 | 推荐量范围【建议默认】 |
| | `explore_ratio_min` / `explore_ratio_max` | 0.10 / 0.50 | 探索比例范围【建议默认 / 计划书 6.13】 |
| | `exposure_cooldown_days` | 7 | 曝光冷却【建议默认】 |
| | `session_saturation` | 3 | 有效会话数饱和点【建议默认】 |
| | `profile_conf_coverage_weight` | 0.5 | profile_confidence 中 coverage 权重【建议默认】 |
| | `user_conf_profile_weight` | 0.6 | user_confidence 中画像权重（其余 0.4 给有效会话）【建议默认】 |
| presence | `floor_presence` | 0.15 | 存在感地板【建议默认 / 计划书 6.13】 |
| | `opacity_floor` | 0.20 | 透明度参数 / 地板【建议默认 / 计划书 6.13】 |
| | `w_a7` / `w_l7` / `w_recency` / `w_mutual` / `w_silent` | 1.8 / 1.2 / 1.0 / 1.0 / 0.5 | presence 公式权重【建议默认】 |
| | `recency_tau_days` | 3.0 | recency 半衰尺度【建议默认】 |
| | `grace_days` / `grace_presence` | 3 / 0.60 | 宽限期【建议默认 / 计划书 6.13】 |
| | `unconsented_presence` | 0.50 | 未进入匹配的中性存在感【建议默认】 |
| | `static_prior_weight` | 0.05 | 预留（参考实现不参与已有会话排序）【建议默认，未启用】 |
| A_d | `w_msg / w_balance / w_reply / w_question / w_length` | 0.30 / 0.25 / 0.20 / 0.15 / 0.10 | 日行为分权重【建议默认】 |
| | `msg_saturation` / `question_saturation` / `length_saturation` | 8 / 2 / 60 | 饱和点【建议默认】 |
| L_d | `w_l_engagement / w_l_tone / w_l_conflict_free` | 0.60 / 0.25 / 0.15 | 质量分权重【建议默认】 |
| 抽取 | `max_observations` / `max_evidence_per_observation` / `max_topics` / `topic_max_len` | 24 / 8 / 5 / 40 | schema 限制【建议默认】 |
| | `max_attempts` | 2 | 非法 / 超时重试一次【建议默认 / 计划书 6.4】 |
| 理由 / 话题 | `max_common_reasons` / `max_complement_reasons` | 2 / 1 | 理由结构【建议默认】 |
| | `reason_sim_threshold` / `reason_min_conf` / `reason_complement_min_conf` / `reason_value_high` / `reason_diff_threshold` | 0.75 / 0.50 / 0.40 / 0.55 / 0.35 | 理由门槛【建议默认】 |
| | `topics_count` | 3 | 话题数量 2～3【建议默认】 |

> 结算时刻 04:00、窗口 T-7～T-1、时区等属于配置项（不在 `AlgoConfig` 内的纯日期函数参数）；上线前按计划书 8.2 确认。

### 13.1 与 API/DB 的字段映射（非 `AlgoConfig` 参数，v1.1 对齐）

| API / DB 字段 | 取值 / 含义 | 算法侧对应 | 参考实现 |
| --- | --- | --- | --- |
| `user_expectations.mode` / API `relationship_expectation.mode` | `open`（顺其自然，只作参考）/ `friend_only`（只交朋友，硬条件）/ `romance_only`（只想恋爱，硬条件） | `GateContext.expectations: user_id -> mode`；`friend_only` vs `romance_only` → `expectation_conflict`；`open` 永不冲突；未知模式按 `open` | `scoring.EXPECTATION_OPEN / EXPECTATION_FRIEND_ONLY / EXPECTATION_ROMANCE_ONLY`（`EXPECTATION_MODES`） |
| `user_matching_preferences.stated_similarity` / API `matching_preference.stated_similarity` | `0`=更想认识相近的人；`0.5`=中性（默认 / 无行）；`1`=更想认识互补的人；范围 `[0,1]` | 内部 `stated_preference = 1 - 2 * stated_similarity`（`+1`=相近、`-1`=互补）；只影响 `π_u` 先验 | `preferences.stated_preference_from_similarity` / `stated_similarity_from_preference` / `compute_pi_u_from_similarity`；`ranking.build_recommendation_plan(..., stated_similarity=...)` |
| `question_type=likert` + `likert_value` | 1–7 离散量表 | `questions.score_answer`：`(x - 1) / 6` → `[0,1]`；Q01 / Q02 / Q08 | `questions.QUESTIONNAIRE`（`kind="likert"`、`scoring.type="likert7"`） |
| `question_type=slider` + `slider_value` | 0–1 连续滑块 | 直接作为高侧值；拆两维时低侧 = `1 - x`；Q03 / Q04 / Q05 / Q09 / Q10 | `questions.score_answer`（`kind="slider"`） |
| 好友关系 `friend_links` / `state=friend` | 好友不改变匹配同意 | 结算照常受 consent 门控（effective 好友仍结算；未同意 skip；无 `skipped_friend`）；卡片 `pinned=True`、`dynamics.state="friend"`、`presence=opacity=1.0`；推荐池排除 | `settlement.ConversationSnapshot.is_friend`（说明字段，不改变门控）；`scoring.GateContext.friends`；`dto.conversation_list_dto` |
| 无 `conversation_dynamics` 行、宽限期、冻结 | 未进入匹配 / 未结算：`presence=0.50, opacity=1.0, state=default`；宽限期 `presence ≥ 0.60`；撤回冻结 | 同上 | `dynamics.presence_view`、`config.unconsented_presence=0.50`、`config.grace_presence=0.60`、`Dynamics.freeze` |
| `consent.frozen` | 只由撤回触发 | DTO 计算 `dyn.is_frozen or consent_status.revoked`；未同意 / block / 好友不置 frozen | `dto.conversation_list_dto`、`consent.effective_consent` |

---

## 14. 与参考实现的对应、简化项与未决点

### 14.1 模块 ↔ 规格章节

| 规格章节 | 模块（`prototype/algo_ref/pi_love_algo/`） | 测试 |
| --- | --- | --- |
| §3 维度注册表 | `dimensions.py`（`REGISTRY`、`validate_registry`） | `test_questions_profile.TestRegistryAndQuestionnaire` |
| §4 首轮问题与计分 | `questions.py`（`QUESTIONNAIRE`、`score_answer`、`build_initial_profile`、`onboarding_dimension_keys`） | `TestQuestionScoring`、`TestProfileUpdates` |
| §5 画像与门控 | `profile.py`（`gate_observations`、`apply_long_term_update`、`apply_short_term_update`、`profile_summary`） | `TestConfidenceGating`、`TestProfileUpdates`、`TestLongShortUpdates` |
| §6 抽取 | `extraction.py`（`extraction_json_schema`、`validate_extraction`、`extract_with_retry`） | `test_extraction.*` |
| §7.2 同意 | `consent.py`（`effective_consent`、`ConsentRecord`） | `test_settlement.TestConsentGate`、`TestRevocation` |
| §7.3–7.5 日行为 / 质量 / 聚合 | `daily_signals.py`（`daily_behavior`、`daily_quality`、`recency_score`） | `TestWindowAndSilence` |
| §7 每日结算 / §7.10 Outcome 映射 | `settlement.py`（`SettlementEngine`、`window_days`、`ConversationSnapshot`、`DailyFeature`、`DayResult`、`to_api_outcome`、`to_api_result`、`to_api_outcome_totals`、`API_OUTCOMES`） | `test_settlement.*`（含 `TestApiOutcomeMapping`）、`test_redlines` |
| §8 三层评分 | `scoring.py`（`GateContext`、`check_gate`、`compatibility`、`complementarity`、`score_pair`） | `test_scoring.*`、`test_redlines` |
| §9 π_u / 配额 / 排序 | `preferences.py`、`ranking.py` | `test_preferences_ranking.*` |
| §10 动态强度 | `dynamics.py`（`compute_presence`、`opacity_from_presence`、`build_dynamics`、`presence_view`、`Dynamics`、`CardView`） | `test_dynamics.*`、`test_redlines` |
| §11 理由 / 话题 / 摘要 | `explanations.py`、`topics.py`、`dto.py`（`public_tags`、`public_line`）、`text_safety.py` | `test_dto_explanations.*` |
| §12 DTO | `dto.py`（`recommendation_list_dto`、`recommendation_detail_dto`、`conversation_list_dto`、`find_forbidden_fields`、`assert_public_dto_clean`） | `TestRecommendationDTO`、`TestConversationListDTO`、`TestSanitizer`、`test_redlines` |

### 14.2 简化项（与生产 / 计划书 6 节的差异）

1. **持久化**：内存 `SettlementEngine` 代替 Postgres + advisory lock + 事务隔离；按 `day` 幂等；`profile_observations` 不建行（画像只在 `ProfileState` 聚合，`DailyFeature.observations` 为临时证据对象）。
2. **LLM**：不联网；`extract_with_retry(call_fn, ...)` 由调用方注入 stub / fixture；真实 adapter、prompt、密钥、日志脱敏不在本参考实现。
3. **增量粒度**：以 `(conversation_id, feature_date)` 表示一天最多处理一次；不追踪消息级水位线（迟到消息 / 崩溃恢复的精细策略留给生产；参考实现已覆盖幂等重放与失败重试补齐）。
4. **向量召回 / embedding / pgvector**：不做；MVP 全量两两计算。
5. **问题树生长 / 聚类 / 版本迁移**：不做；首轮 11 题静态、Q11 开放题不计分；`version` 字段已保留。
6. **在线学习**：`π_u` 的 Beta 证据与 `g_d` 学习只提供纯函数 / 先验；48h 不启用；`effective_sessions` 由调用方传入；曝光记录、特征快照、MMR、疲劳、推荐上限、A/B 不在 MVP。
7. **已有会话的静态 S 先验**：未启用；`order_key = presence`（`static_prior_weight` 参数预留给 P1）。这偏离计划书 6.6.4「静态 S 只作为先验（权重很小）」一句，但符合 6.8 的 presence 公式与「动态强度决定会话排序」的主线；已记录为简化项。
8. **安全信号推导**：屏蔽 / 举报 / 严重冲突 / 底线不接受项由 `GateContext` 输入，参考实现不解析举报文本、不自动产生安全事件（安全流程独立于抽取）。
9. **行为信号**：`A_d` 用相邻消息交替率近似回复率；未实现回复延迟中位数、连续天数、平均长度的更细项；`is_question` / `char_len` 由调用方提供；`mutual` 与 `A7` 之外的行为明细只进 `Dynamics.inputs` 调试。
10. **时区 / 定时 / 时间旅行**：纯日期参数 + 调用方传入 `now`；无调度器；无数据库迁移。
11. **生产健壮性**：单进程顺序处理、无事务 / 并发锁 / 监控 / 限频 / 审计；`DayResult.counts` 只是内存报告。
12. **画像窗口口径**：每次结算以当前 7 天窗口证据应用一次 EWMA / 短期衰减（不是只对增量证据应用）；证据滑出窗口后不再计入；同一结算日幂等。
13. **DTO 部分字段**：`display_name / avatar_url / last_message / friend_state / friend_request_id` 由 API 层覆盖；参考实现默认 `none / null / null`。
14. **`values.*` 可解释性**：低敏感价值观可进理由（§3.3.1 建议默认），与计划书 6.10「价值观默认 explainable=false」的字面口径不完全一致；`values.meaning` 与 `traits.*`、`state.*` 不可解释。若产品选择全部 values 不可解释，只改配置即可。

### 14.3 与 data-model / openapi 的差异

- 评分维度 `family` 保持 `values / traits / interests / style / state`；关系预期、底线、屏蔽 / 举报、严重冲突作为 gate 输入，不写入 `dimension_defs`（文档中已注明）。
- 参考实现不持有 `profile_embeddings`、`recommendation_impressions`、`safety_events`、`job_runs` 等表；`DayResult` / `Dynamics` / `DailyFeature` 是算法侧投影。
- 会话列表 DTO 的 `consent` 与 `dynamics` 结构严格按冻结版 openapi（含 `conversation_id`、`effective_since`、`computed_for_date`）；`last_message` 等业务字段参考实现不生成。
- 未生效时 `effective_since = null`、`computed_for_date = null`（与 openapi 示例一致）。
- 参考实现 `order_key` 只等于 `presence`（DB 列保留）。
- 维度 key 命名：data-model 文档中的 `traits.ne / interests.outdoor / style.direct` 是**示例**；参考注册表采用 `traits.ne / traits.ni / ...`（全部小写，符合 CHECK）、`interests.outdoors`、`style.communication` 等稳定 key，均满足 `dimension_defs` 的 key 正则。若数据层 seed 改用示例中的 `interests.outdoor` / `style.direct`，同步替换注册表 / fixture 即可，不影响算法逻辑。
- v1.1 对齐：关系预期 `open / friend_only / romance_only`（与 `user_expectations.mode` / `relationship_expectation.mode` 一致）；好友不改变匹配同意（effective 好友仍参与结算，未同意 skip，无 `skipped_friend`）；`matching_preference.stated_similarity` 按 `1 - 2 * stated_similarity` 映射到内部 `stated_preference`（见 §9.1、§13.1）；Likert 使用 1–7（`likert_value`）、滑杆使用 0–1（`slider_value`）；无 dynamics 行默认 `presence=0.50, opacity=1.0, state=default`，宽限期 `presence ≥ 0.60`，`consent.frozen` 仅撤回触发。
- 参考实现不保留旧关系预期名称；`GateContext` 遇到未知模式时按 `open`（非硬条件）处理，避免脏数据误杀。API/数据层写入侧负责把枚举约束在 `open / friend_only / romance_only`。
- 结算结果状态：内部 `ConversationSettlement.status`（`settled / skipped_no_consent / skipped_revoked`）不重命名；API 持久化 / 响应只用 canonical `SettlementConversationOutcome`（`processed / skipped_no_messages / skipped_not_effective / frozen / failed`），映射见 §7.10；`job_runs.status` 的 `partial` 与日特征 `partial / failed` 不与 outcome 混用。测试锁定 `test_settlement.TestApiOutcomeMapping`。
- 推荐理由 `RecommendationReason.label`（task-8 R2）：API 1.1.1 / UX 已定为**分类展示标签**（`common → 可能的共同点`、`complement → 可能的互补点`，不是维度名）；参考实现 `explanations.Reason` 内部保留 `dimension_key` / `dimension_label`（不进入公开 DTO），`Reason.label` 由 `type` 映射，`to_public()` / `dto.recommendation_detail_dto` 只输出 `{type, label, text}`，维度短名只在 `text` 中。测试锁定 `test_dto_explanations.TestReasons`、`TestRecommendationDTO.test_detail_dto_reasons_and_no_leak`、`test_redlines`。

### 14.4 未决点（不阻塞，均用建议默认）

1. 结算时刻（04:00 Asia/Shanghai）与窗口是否含当天的最终产品确认。
2. 基本画像摘要最终形态（`public_tags` 是否带「喜欢…」前缀、`public_line` 是否模板自述）；是否需要由 LLM 润色。
3. 价值观维度是否一律不进理由（当前建议：低敏感 values 可解释，`values.meaning` 不可解释）。
4. `π_u` / `g_d` 行为学习、排序学习、A/B 的启用时机（P2）；`effective_sessions` 的统计口径。
5. 曝光冷却天数、探索插位公式、推荐量 / 探索比例默认值是否按数据再调。
6. 撤回后是否另行删除 / 隔离派生、原始消息保留期、账号注销（v2 第 9 节保留提案）。
7. 迟到消息是否需要重算已结算日期（当前以幂等为准，不补算）。
8. 生产实现是否启用已有会话的静态 S 小权重先验（当前未启用）。

> 已收口（不再列为未决）：好友会话的结算口径——好友不改变匹配同意，effective 仍参与抽取/结算，未同意 skip，不新增 `skipped_friend`（见 §7.2、§10.5、§13.1）；关系预期枚举与 `matching_preference.stated_similarity` 字段名/语义（见 §9.1、§13.1）。

---

## 15. 测试与验证

### 15.1 运行命令（本机环境：Python 3.12.10，无 pytest，仅标准库 unittest）

在仓库根目录（`pi-love/`）：

```powershell
# 推荐：脚本入口（任意 cwd）
python prototype/algo_ref/run_tests.py -v

# 或 unittest 直接发现（-t 指定顶层目录，以便 import pi_love_algo / tests）
python -m unittest discover -s prototype/algo_ref/tests -t prototype/algo_ref -v

# 或与 Lead 的验证命令等价
$env:PYTHONPATH = "prototype/algo_ref"
python -m unittest discover -s prototype/algo_ref/tests -p "test*.py" -v
```

或进入 `prototype/algo_ref/`：

```powershell
python -m unittest discover -s tests -t . -v
```

### 15.2 本次运行结果

```text
$ python prototype/algo_ref/run_tests.py
....................................................................................................................
----------------------------------------------------------------------
Ran 116 tests in 0.086s

OK
```

（Python 3.12.10 / Windows；无网络依赖；无第三方包。v1.1 修订后为 116 个测试，新增期望枚举、好友结算、`stated_similarity` 映射、默认基线锁定、API Outcome 映射、R2 理由分类展示标签等覆盖。）

### 15.3 测试文件与验收项对应

| 验收项（task-3 红线 / task-6 对齐 / task-8 R2） | 测试位置 |
| --- | --- |
| 推荐理由 `label` 为分类展示标签（`common→可能的共同点`、`complement→可能的互补点`），维度短名只在 `text`，公开 DTO 无 `dimension_key` / `dimension_label` | `test_dto_explanations.TestReasons.test_fixture_pair_reasons_structure_and_safety`、`test_public_reason_label_is_classification_not_dimension`、`TestRecommendationDTO.test_detail_dto_reasons_and_no_leak`、`test_redlines.TestFullFlowRedlines.test_redline_no_score_or_answer_in_public_dtos` |
| 内部结算状态 → API `SettlementConversationOutcome` 映射（`processed / skipped_no_messages / skipped_not_effective / frozen / failed`；含撤回有/无 dynamics 行、抽取全失败→failed、部分失败→processed、`partial` 归属 run/日特征、totals、`to_api_result` 字段） | `test_settlement.TestApiOutcomeMapping.test_canonical_enum_values_are_locked`、`test_processed_for_valid_extraction_friend_and_partial`、`test_settled_without_eligible_messages_maps_skipped_no_messages`、`test_skipped_no_consent_maps_skipped_not_effective`、`test_revoked_maps_frozen_only_when_dynamics_row_exists`、`test_extraction_failure_maps_failed_and_mixed_maps_processed`、`test_processing_failure_flag_maps_failed_and_totals` |
| 关系预期枚举 `open / friend_only / romance_only`（open 永不硬冲突；friend_only vs romance_only 排除；未知按 open） | `test_scoring.TestGateVeto.test_expectation_open_is_never_hard`、`test_scoring.TestGateVeto.test_each_safety_gate_reason_vetoes_and_zeroes_complement` |
| 好友不改变匹配同意：好友 + effective 仍结算（画像 / 短期状态）；好友 + 单方/无同意 skip；好友 + 撤回冻结；无 `skipped_friend` | `test_settlement.TestFriendSettlement.test_friend_with_effective_consent_is_still_settled` / `test_friend_without_effective_consent_is_skipped` / `test_friend_with_revoked_consent_is_frozen_not_settled` |
| `matching_preference.stated_similarity` 映射（0=相近、0.5=中性、1=互补）与排序入参/优先级 | `test_preferences_ranking.TestPiU.test_api_stated_similarity_mapping`、`TestRanking.test_api_stated_similarity_in_plan` |
| 默认基线锁定：`unconsented_presence=0.50 / opacity=1.0 / state=default`、`grace_presence=0.60`（不改为 1.0） | `test_dynamics.TestPresenceFormula.test_preserved_defaults_for_unconsented_and_grace`、`test_dynamics.TestConversationListDTO.test_sorting_hidden_excluded_baseline_and_frozen` |
| 问卷 Likert 1–7（`likert_value`）与滑杆 0–1（`slider_value`） | `test_questions_profile.TestQuestionScoring.test_likert7_mapping_is_deterministic`、`test_slider_pair_maps_opposite_ends` |
| `consent.frozen` 仅由撤回触发（未同意 / 好友 / block 不置 frozen） | `test_dynamics.TestConversationListDTO.*`、`test_settlement.TestRevocation.*` |
| 价值观冲突不可被互补抵消 | `test_scoring.TestValueConflictNotOffset.test_value_redline_cannot_be_offset_by_huge_complement`、`test_redlines.TestFullFlowRedlines.test_redline_values_conflict_not_offset_by_complement` |
| 底线 gate 一票否决（屏蔽 / 举报 / 安全 / 严重冲突 / 关系预期 / 边界 / 价值观） | `test_scoring.TestGateVeto.*`、`test_scoring.TestValueConflictNotOffset.*` |
| 未同意不进结算（单方 / 无同意 / 未到生效时间） | `test_settlement.TestConsentGate.*`、`test_redlines...test_redline_one_sided_consent_does_not_enter_settlement` |
| 撤回后不新增 / 不更新、已有派生保留、动态冻结 | `test_settlement.TestRevocation.*`、`test_redlines...test_redline_revocation_freezes_card_and_keeps_derivation` |
| 重新同意只处理新消息（撤回期间不补算） | `test_settlement.TestRevocation.test_reconsent_only_new_messages_used` |
| 7 天窗口边界与沉默日（A7 沉默日=0；L7 只在观测日平均） | `test_settlement.TestWindowAndSilence.*` |
| 幂等（重复触发同一天不重复计算） | `test_settlement.TestIdempotency.*` |
| 抽取 schema / 证据 ID / 重试 / 低置信度门控 | `test_extraction.*`、`test_questions_profile.TestConfidenceGating`、`TestExtractionDegradation` |
| 长期 / 短期更新、单日封顶、跨日重复 | `test_questions_profile.TestProfileUpdates`、`test_settlement.TestLongShortUpdates` |
| 推荐 / 会话列表输出不含 score / 答案 / 内部量 | `test_dto_explanations.TestRecommendationDTO.*`、`test_dynamics.TestConversationListDTO.*`、`test_redlines...test_redline_no_score_or_answer_in_public_dtos` |
| presence 有地板、不自动消失、宽限期、重新互动恢复 | `test_dynamics.TestPresenceFormula.*`、`TestDynamicsBuildAndView.*`、`test_redlines...test_redline_presence_floor_and_card_never_disappears` |
| 好友不被淡化 / 置顶 / 退出推荐池 | `test_dynamics...test_friend_is_pinned_and_never_faded`、`TestConversationListDTO`、`test_redlines...test_redline_friend_not_faded` |
| 弱化只作用于卡片、隐藏 / 结束不进列表、未同意基线不淡化 | `test_dynamics.TestConversationListDTO.*` |
| 理由 / 话题模板安全（无数字 / 敏感词 / 断言） | `test_dto_explanations.TestReasons.*`、`TestTopics.*`、`TestPublicSummary.*` |
| 抽取派生层不保存原文 | `test_redlines...test_redline_derived_layer_keeps_no_raw_chat_text` |

---

## 16. 追溯：v2 / 计划书 / 本轮确认 → 本规格

| 来源 | 落点 |
| --- | --- |
| v2 1.2–1.4、4.4、7.3 第 10 条（互补与三层） | §8 三层评分；§8.3 互补只来自互补域；§8.5 测试证据 |
| v2 2、7.1（多元属性 / 多维向量库 / 逐渐缩小拟合） | §3 注册表 + §9.3 成熟度 / 预算 + §10 动态 |
| v2 3、8.1 第 2 项（问题树、可跳过） | §4 首轮 11 题；P1/P2 留白 |
| v2 4.1、8.1 第 1 项、8.2（不显示分数 / 答案；理由） | §11.1 理由；§12 DTO；§12.2 禁出字段 |
| v2 4.2、8.1 第 3 项（直接开聊、双方确认、话题） | §7.2 同意门控；§11.2 话题 |
| v2 4.3、4.5、7.3（每日结算、7 天滑动、长期 / 短期、置信度） | §5、§6、§7 |
| v2 4.6（节奏 / 过载）、5、7.3（淡化不删除、恢复、好友） | §9.3 推荐量 / 探索；§10 动态 |
| v2 8.2（互补单独验证、用户相近 / 互补倾向只作参考、探索比例、行为学习） | §8.3；§9.1–9.2；§8.5 |
| v2 8.2（安全操作、关系预期；成功指标） | §8.1 gate；§9.5 / 计划书 6.11（指标本身不在本规格实现） |
| v2 8.2（推荐理由收口） | §11.1 |
| 计划书 1.3 红线 | §0 核心红线；§12；§14.2 测试 |
| 计划书 2.4 / 6.5 / 6.10（撤回、窗口、同意快照） | §7.2、§7.7、§7.8 |
| 计划书 6.2 维度注册表 | §3（含与 6.2 表的差异说明：门控输入单列） |
| 计划书 6.3 / 6.4 / 6.13（题目、抽取、初始参数） | §4、§6、§13 |
| 计划书 6.6–6.9（评分、π、淡化、理由 / 话题） | §8、§9、§10、§11 |
| 计划书 6.12 / 6.14（模块、测试、风险） | §14、§15；风险应对见 §5.6、§7.7–7.8、§14.4 |
| 本轮已确认（48h / 第三方 LLM / 撤回只停止更新 / 淡化在卡片） | §0 红线 4–6；§6.1；§7.7；§10.1 |
| 计划书 7 / 8（范围、验收、待确认默认） | §15 测试；§14.4 未决点；§13 参数默认 |
| API/DB v1.1 对齐（task-6）：关系预期枚举、好友结算口径、`matching_preference.stated_similarity`、Likert 1–7 / slider 0–1、默认 presence/opacity、`consent.frozen` 仅撤回、内部状态→API Outcome 映射 | §4.2、§7.2、§7.10、§8.1、§9.1、§10.4–10.5、§12.1、§13.1、§14.3、§15.3 |
| task-8 R2（API 1.1.1 / UX）：`RecommendationReason.label` 分类展示标签「可能的共同点」/「可能的互补点」，维度短名只在 `text` | §11.1、§12.1、§12.2、§14.3、§15.3 |

---

*本规格为原型阶段草案，与参考实现（`prototype/algo_ref/`，`algo-ref.v1`）同步维护；所有阈值 / 权重 / 文案均为可配置的建议默认，产品确认后更新本文件并保留变更记录。*
