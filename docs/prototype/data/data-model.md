# pi-love 数据模型（48h Demo-P0 原型契约）

> 配套 DDL：[schema.sql](schema.sql)（PostgreSQL 16 草稿，不要求直接运行）。
> 依据：`软件设想-整理-v2.md`、`docs/开发计划书-v1.md`（第 2、4、5、6.10、7、8 节）与已确认口径：
> **48h × 2 人 + AI；允许第三方 LLM；撤回匹配同意 = 停止更新，不删除已有派生、不回溯重算，该对话动态冻结；淡化只作用于会话列表卡片（排序 + 透明度）。**

> **本版修订（v1.1.0-prototype / task-5）**：① 无 dynamics 行（未同意/未结算/未进入匹配）默认 `presence=0.50, opacity=1.0, state=default`，宽限期由算法保证（行存在时 `presence ≥ 0.60`）；② 问卷题型新增 `slider`（连续题 `slider_value` 0–1，likert 仍 1–7）；③ 新增明示的相近/互补倾向 `user_matching_preferences.stated_similarity`（默认 0.5）与 API `GET /me` → `matching_preference`、`GET/PUT /me/matching-preference`；④ 明确好友不改变匹配同意（effective 好友仍参与抽取/结算，未同意 skip，不新增 `skipped_friend`）；⑤ `consent.frozen` 只由撤回触发，block 不得置 frozen。变更明细见 [`../api/contract-notes.md`](../api/contract-notes.md) §14.1。
> **收尾对齐（v1.1.1-prototype / task-8，2026-12-26）**：M1 好友会话不可 hide/end（409 `invalid_state_transition`，§5.1/§5.3）；M2 重新同意**不重写**旧 `partial/failed/pending` 日特征行、`partial/failed` 不写观测/无需清理、沉默日/无消息日**可不落 feature 行**（缺失即沉默，`skipped` 仅可选表示、两者等价；§4.8/§6.3/§7）；T4 示例 `total_questions=11`、`public_tags≤5`；T6 `reason.label` 改为分类展示标签（「可能的共同点」/「可能的互补点」，§4.11）；T9 服务层用算法 `to_api_outcome` 映射（§4.16）；T10 会话列表平局次级键=最新消息时间降序 → `conversation_id`（§4.10）。

## 1. 范围与边界

- **48h 不启用 pgvector / Redis / embedding**。画像用「维度注册表 + 稀疏 JSONB 画像 + 置信度」；N 很小，全量两两计算足够。
- 只做 Demo-P0 需要的表与约束；全部字段以「API 契约可落地 + 红线可验证」为准。
- 不实现：原始聊天保留期清理、账号注销、硬删除、好友解除、问题树自动生长、在线学习、举报审核后台（P1/P2）。因此 schema 中 **没有硬删除路径**，外键统一 `ON DELETE RESTRICT`（日志类引用用 `SET NULL`）。
- 原始消息 **只存一份**（`messages`）；派生层（`conversation_daily_features` / `profile_observations` / `user_profiles` / `conversation_dynamics`）只存结构化特征、置信度、日期、来源 ID，**不复制原文**。

## 2. 约定

| 项 | 约定 |
| --- | --- |
| 主键 | 业务表 `uuid`（`gen_random_uuid()`，PG13+ 内置，无扩展）；追加型日志/埋点 `bigint identity` |
| 时间 | 一律 `timestamptz`（存 UTC）；对外 API 用 ISO-8601 UTC（`Z`） |
| 业务日期 | `YYYY-MM-DD`，按 **Asia/Shanghai** 自然日切分；结算日 `T` 的窗口为 `T-7 ~ T-1` |
| 枚举 | `text` + `CHECK`（不用 PG ENUM，48h 便于演进）；API 使用同一套字符串 |
| JSONB | 只用于稀疏画像、行为特征、LLM 结构化输出、内部快照；**所有 JSONB 列在 schema 中用 `jsonb_typeof` 约束形状** |
| 同意状态三值 | `none` 在库中 = **无 `match_consents` 行**；`granted` / `revoked` 为行内状态 |
| 不可变表 | `question_answers`、`messages`、`consent_events`、`profile_observations`：触发器禁止 UPDATE/DELETE |
| 用户可编辑性 | 没有任何「编辑画像/标签/答案」的接口或写入路径 |

## 3. 实体总览（对应计划书第 4 节）

| 表 | 作用 | 关键约束 / 说明 |
| --- | --- | --- |
| `users` | 账号与展示信息 | 昵称、头像、状态；不含画像字段 |
| `auth_credentials` | 邮箱 + Argon2id 密码哈希 | `email` 小写唯一 |
| `sessions` | refresh 会话 + WS 单次票据 | refresh 只存哈希；`ws_ticket_hash` 单次使用 |
| `dimension_defs` | 维度注册表 | `key` 唯一；`family`/`layer`/`allow_complement`/`explainable`；values 族不允许互补 |
| `question_nodes` | 固定问题树节点 | 题型、选项、计分映射、轮次、版本、状态；active 题目排序唯一 |
| `question_answers` | 用户回答（**不可编辑**） | `UNIQUE(user_id, question_node_id)`；保存题目版本快照；append-only |
| `profile_observations` | 每一条画像证据 | 维度、取值、`confidence`、来源（问卷/聊天/行为/seed）、`conversation_id`、`evidence_message_ids`、`active`；append-only |
| `user_profiles` | 画像快照（物化） | `long_term` / `short_term` / `summary`（JSONB）、版本、计算时间 |
| `conversations` | 私聊会话 | 规范序 `user_low_id < user_high_id`，`UNIQUE(user_low_id, user_high_id)`；`next_message_seq` 分配消息序号 |
| `conversation_participants` | 每个用户各自的会话可见性 | 状态 `active / hidden / ended`；`PK(conversation_id, user_id)`；会话创建自动插入两行 |
| `match_consents` | 匹配同意（核心门控，当前状态） | `UNIQUE(conversation_id, user_id)`；`status ∈ {granted, revoked}`；无行 = `none`；记录 `granted_at`/`revoked_at` |
| `consent_events` | 授权/撤回审计（追加） | 只在状态真实变化时追加 `granted` / `revoked` |
| `messages` | 原始聊天 | `UNIQUE(conversation_id, seq)`；`client_message_id` 发送幂等；append-only |
| `conversation_daily_features` | 每日会话特征 | **`UNIQUE(conversation_id, feature_date)`（即 (会话, 日期) 幂等）**；行为统计 + LLM 抽取结果 + 状态 |
| `conversation_dynamics` | 会话动态强度 | `presence`、`opacity`、`order_key`、`a7`/`l7`、`inputs`、`is_frozen`/`frozen_at`；只作用于会话列表卡片 |
| `recommendation_impressions` | 推荐曝光记录 | 批次、名次、公开理由、内部特征快照、模型版本 |
| `friend_links` | 好友关系 | 每会话最多一条；`pending → friends`；记录发起人与确认人 |
| `safety_events` | 安全事件 | `block / report / hide / end / restore`；active block 唯一；可带 `client_event_id` 幂等 |
| `user_expectations` | 关系预期 | `open / friend_only / romance_only`；`hard_constraint` 生成列（仅后两者为真） |
| `user_matching_preferences` | 明示的相近/互补倾向 | `stated_similarity`（0=更想相近，0.5=中性，1=更想互补）；默认 0.5；只作参考/探索先验，不硬门控、不进画像/理由 |
| `topic_suggestions` | 开场话题 | 每会话每批 2~3 条；`(conversation_id, batch_no, position)` 唯一 |
| `job_runs` | 批处理记录 | 日期、任务类型、状态、统计、可读错误；幂等键唯一；同一结算日最多一条 succeeded |
| `analytics_events` | 最小埋点 | 事件名 + 少量非敏感属性；禁止正文/答案/匹配分值 |
| `app_settings` | 运行期配置 | 当前只存 `demo_time_travel`（演示时间旅行状态） |

> 计划书 4 中的 `profile_embeddings` 为 **P1、48h 不建**，本 schema 不含。
> 计划书 4 的「双方各自的隐藏/结束标记」拆到 `conversation_participants`（每个用户一行），
> 好友状态由 `friend_links` 派生（不单独存 `friend` 状态），原因见 §5.1。

## 4. 表与字段详述

### 4.1 用户 / 认证

**`users`**：`id`、`display_name`（1–60）、`avatar_url`、`status(active|suspended)`、`created_at`、`updated_at`。
**不是**画像存储；画像只能由系统写入 `user_profiles`。

**`auth_credentials`**：`user_id PK/FK`、`email`（小写、唯一）、`password_hash`（Argon2id，≥20 字符）、时间戳。

**`sessions`**：`id`、`user_id`、`refresh_token_hash UNIQUE`、`expires_at`、`revoked_at`、`replaced_by_session_id`（轮换链）、`user_agent`、
`ws_ticket_hash UNIQUE`、`ws_ticket_expires_at`、`ws_ticket_used_at`。
- access token = 短期 JWT（默认 15 分钟，`sub=user_id, sid=session.id`）；refresh token = 不透明随机串，只存哈希；刷新时旧会话 `revoked_at` 并写 `replaced_by_session_id`（轮换）。
- WebSocket 票据由 `POST /auth/ws-ticket` 写入本行（只存哈希，60 秒有效），握手时原子校验 `ws_ticket_hash` 且 `used_at IS NULL` 并置 `ws_ticket_used_at`（单次使用，无需 Redis）。

### 4.2 维度注册表 `dimension_defs`

| 字段 | 说明 |
| --- | --- |
| `key` | 稳定点分键（正则 `^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$`），如 `values.family`、`traits.ne`、`interests.outdoor`、`style.direct`、`state.energy`；唯一 |
| `family` | `values` / `traits` / `interests` / `style` / `state`（对应 6.2 五族） |
| `layer` | `long` / `short`；`state` 族映射 `short`，其余 `long` |
| `value_type` | `scalar`（数值，带 `value_min/value_max`）或 `multi_label`（字符串数组） |
| `allow_complement` | 是否允许进入互补计算；`values` 族恒 `false`（CHECK 强制） |
| `explainable` | 是否允许出现在推荐理由 / 公开摘要；敏感维度默认 `false` |
| `initial_weight` | 初始权重 0–1（启发式先验） |
| `version` / `status` | `draft / active / deprecated`；48h 只保留版本字段，不做自动迁移（P2） |

示例起始维度（非最终问卷，由算法与 seed 定稿）：`values.*`（家庭、成长、自由、安全、利他、成就、审美、秩序、意义/信仰）、
`traits.*`（Te/Ti/Fe/Fi/Se/Si/Ne/Ni 参考分、理性/感性）、`interests.*`（户外/阅读/音乐/科技/游戏/烹饪/旅行…）、
`style.*`（直接/委婉、计划/即兴、独处/陪伴、探索欲、日常节奏）、`state.*`（活跃度、主动性、回应方式、情绪基调、话题投入）。
**不采集**性别、学历、地域、收入等社会身份/财富特征。

### 4.3 问题树 `question_nodes` 与回答 `question_answers`

`question_nodes`：`id`、`parent_id`（自引用，可为空）、`question_text`、`question_type(single_choice|multi_choice|likert|slider|ranking|open_text)`、
`options`（JSONB 数组，只含展示字段）、`scoring`（JSONB 对象：选项/数值 → 维度贡献配置，不对外）、`branch_condition`（P1/P2 预留）、
`round`（48h 首轮 = 1）、`depth`、`sort_order`、`is_skippable`（默认 true）、`version`、`status(draft|active|retired)`。
- 48h 只做一轮静态题（8–12 题），可跳过；跳过会写入 `question_answers(is_skipped=true, raw_response='{}')`，该维度 `confidence=0`，不参与打分。
- 轮次/排序：`UNIQUE (round, sort_order) WHERE status='active'` 保证 `/questions/next` 顺序确定。
- 题型口径：`likert` 为离散量表（`likert_value` 取 **1–7**，供 Likert 题）；`slider` 为连续滑块（`slider_value` 取 **0–1**，供连续题）；两者并存、互不混用。算法 spec 的 Q03/Q04/Q05/Q09/Q10 使用 `slider`（连续 0–1），其余量表题可用 `likert`。

`question_answers`：`id`、`user_id`、`question_node_id`、`question_version`（回答时的题目版本快照）、`raw_response` JSONB（仅原始回答结构化，如 `{selected_option_keys:[...]}` / `{likert_value:4}` / `{slider_value:0.7}` / `{text:"..."}`）、`is_skipped`、`created_at`。
- **不可编辑**：`UNIQUE(user_id, question_node_id)` + 触发器禁止 UPDATE/DELETE；API 无修改/重答端点。后续轮次只能出**新题**（P1）。
- 问卷答案原始内容 **不进入任何对外 DTO**（`/profile/me` 只有摘要，推荐列表/详情只有理由）。

### 4.4 画像证据 `profile_observations` 与画像快照 `user_profiles`

`profile_observations`（append-only）：

| 字段 | 说明 |
| --- | --- |
| `user_id` / `dimension_key` | 证据归属；`dimension_key` FK → `dimension_defs.key`（未知维度写不进） |
| `value` | JSONB：48h 算法**只写 scalar 数值**（每个标签/维度统一归一化，通常 `[0,1]`，在维度 `[value_min, value_max]` 内）；多选兴趣按 tag 拆成多个维度条目；`multi_label` 仅预留（array/string 不入画像聚合） |
| `kind` | 问卷/seed/行为：`questionnaire_answer` / `seed` / `behavior_signal`；LLM 抽取：`stated_value` / `trait_hint` / `interest_signal` / `style_signal` / `state_signal`（与维度 family 对应）；`inferred_signal` 预留 |
| `confidence` | 0–1；低置信度（默认 <0.6）证据以 `active=false` 写入影子区，不参与聚合/匹配；长期入画像需 ≥0.8 且跨 ≥2 个独立日期重复（参数可配） |
| `observed_on` | 证据对应的业务日期（问卷 = 作答日；聊天 = `feature_date`） |
| `source_kind` | `questionnaire` / `chat` / `behavior` / `seed`，配合 CHECK 约束形状 |
| `source_answer_id` | 问卷证据来源回答（`questionnaire` 必填；`UNIQUE(user_id, source_answer_id, dimension_key)` 保证问卷重算幂等） |
| `conversation_id` | 聊天/行为证据来源对话（`chat`/`behavior` 必填） |
| `evidence_message_ids` | 证据消息 ID 数组（**只存 ID，不存原文**）；`chat` 证据至少 1 个；触发器校验这些消息存在且属于 `conversation_id` |
| `feature_id` / `job_run_id` / `model_version` | 可追溯：来自哪条日特征、哪次任务、哪个模型版本 |
| `active` | 是否参与聚合/匹配；写入时决定，**之后不可修改**（append-only） |

`user_profiles`（每个用户一行，物化快照）：

```jsonc
// long_term：每个维度一条；缺失维度 = 未知，不当作 0
{
  "values.family": { "value": 0.78, "confidence": 0.72, "n_obs": 5, "updated_at": "2026-12-26" },
  "traits.ne":     { "value": 0.58, "confidence": 0.41, "n_obs": 2, "updated_at": "2026-12-26" }
}
// short_term：情绪/互动状态，半衰期约 3 天
{
  "state.energy":    { "value": 0.55, "confidence": 0.66, "half_life_days": 3, "updated_at": "2026-12-26" },
  "state.valence":   { "value": 0.10, "confidence": 0.70, "half_life_days": 3, "updated_at": "2026-12-26" }
}
// summary
{
  "coverage": 0.64,
  "mean_confidence": 0.58,
  "public_tags": ["喜欢户外", "享受阅读", "偏好直接沟通"], // 3–5 个非敏感标签（来自 explainable 维度）
  "public_line": "喜欢在慢节奏里认真聊想法的人",           // 模板句，不含类型/分数/答案
  "profile_confidence": 0.58                              // 内部字段（可选）；不对外
}
```

> 对外 DTO 命名（与 `algo-designer` 参考实现对齐，以 `openapi.yaml` 为准）：`profile_summary = {public_tags, public_line}`；
> 推荐列表 item `{candidate_id, display_name, avatar_url, profile_summary}`；推荐详情 `reasons[{type, label, text}]`。

- **用户不能编辑画像**，无 `PUT /profile` 之类端点；画像只由问卷、行为与有效同意的聊天产生。
- 聊天证据的写入只发生在结算任务中：`active = (confidence ≥ 短期阈值)` 等门控由算法决定；低置信度写影子（`active=false`）或丢弃。
- 撤回同意 **不会** 改变已有 `profile_observations`（不删、不禁用、不改 `active`）；这些证据继续参与后续画像与匹配——这是已确认口径，见 §6。

### 4.5 会话 `conversations` 与可见性 `conversation_participants`

`conversations`：
- `user_low_id < user_high_id`（uuid 字典序）保证一对用户唯一：`UNIQUE(user_low_id, user_high_id)`。
- `opener_user_id` 必须 ∈ {low, high}（CHECK）；`opened_from ∈ {recommendation, direct}`。
- `next_message_seq`：同事务 `UPDATE conversations SET next_message_seq = next_message_seq + 1 WHERE id=$1 RETURNING next_message_seq` 得到 `messages.seq`；游标分页与抽取窗口都以 `seq`/`created_at` 为准。
- 会话本身没有「已关闭」状态：结束/隐藏是**每个用户各自的可见性**。

`conversation_participants`（`PK(conversation_id, user_id)`，创建会话时触发器自动插入两行）：

| `state` | 含义 | 进入 | 离开 | 对匹配/结算的影响 |
| --- | --- | --- | --- | --- |
| `active` | 正常在会话列表 | 默认 / `restore` | `hide` / `end`（仅非好友） | 无影响 |
| `hidden` | 本人隐藏；只在历史页（`GET /conversations?state=hidden`） | `hide` | `restore` | 无影响（不撤回同意、不停止画像更新） |
| `ended` | 本人结束；只在历史页 | `end` | `restore` | 无影响（同上） |
| （派生）`friend` | 双方确认好友 | `friend_links.status='friends'` | 48h 不支持解除好友；**好友会话不可 hide/end（state 恒为 active）** | 卡片置顶、`opacity=1`、不参与淡化；双方退出推荐池 |

- 状态转换：`active→hidden`、`active→ended`、`hidden→ended`、`hidden→active`、`ended→active`；`hidden↔ended` 之间再 hide/end 也允许（见 API 合同）。**好友会话（`friend_links.status='friends'`）恒为 `active`，不允许 hide/end（返回 409 `invalid_state_transition`，状态与事件均不变）；对好友 `restore` 自然幂等 200（不会把好友置为 hidden/ended）**。重复 hide/restore/end 幂等（非好友）。
- **不允许**：自动隐藏、自动结束、自动删除、把 hidden/ended 的人重新推荐给本人（推荐池排除规则见 §9）。
- 隐藏/结束只影响本人视图，**不影响对方**、不撤回匹配同意；`restore` 只恢复本人列表，不把对方放回推荐池。好友会话永久保留、不可隐藏/结束（「永久保留」的产品意图；见 §5.3 与 contract-notes §9.1/§9.3）。

### 4.6 匹配同意 `match_consents` 与审计 `consent_events`

`match_consents`（当前状态；**每个用户每个会话唯一**）：

| 字段 | 说明 |
| --- | --- |
| `conversation_id` / `user_id` | FK → `conversation_participants`，保证只有参与者能授权 |
| `status` | `granted` / `revoked`（**无行 = `none`**） |
| `granted_at` | 最近一次授予时间；`revoked` 时**保留**（用于 `effective_since` 与审计） |
| `revoked_at` | 最近一次撤回时间；`granted` 时为 NULL |

CHECK：`granted ⇒ granted_at NOT NULL AND revoked_at IS NULL`；`revoked ⇒ granted_at NOT NULL AND revoked_at IS NOT NULL AND revoked_at ≥ granted_at`。

`consent_events`（append-only 审计）：`id`、`conversation_id`、`user_id`、`action(granted|revoked)`、`occurred_at`。
**只有状态真实变化**（none→granted、revoked→granted、granted→revoked）才追加；重复 PUT/DELETE 幂等、不追加。

视图 `conversation_consent_status`（读取侧唯一入口）：

```sql
effective       = (low.status = 'granted' AND high.status = 'granted')   -- 无行按 none 处理
effective_since = CASE WHEN effective THEN GREATEST(low.granted_at, high.granted_at) END
any_revoked     = 任一方为 revoked
```

- **`effective_since` 是「当前有效同意 epoch 的起点」**；它的语义与用法是所有撤回/恢复行为的核心，见 §6。

### 4.7 原始消息 `messages`

`id`、`conversation_id`、`sender_user_id`、`seq`（会话内 1 起递增）、`body`（1–4000 字符、纯文本）、`client_message_id`（可空，发送幂等）、
`is_flagged`/`flagged_reason`（写入时确定，只读）、`created_at`。
- `UNIQUE(conversation_id, seq)`；`UNIQUE(conversation_id, sender_user_id, client_message_id)`（NULL 互不冲突）。
- `sender_user_id` 必须是该会话参与者（复合 FK → `conversation_participants`）。
- **append-only**：触发器禁止 UPDATE/DELETE；没有编辑/撤回消息功能。
- 访问规则：仅聊天模块与结算抽取读取；推荐/画像/管理 DTO 不返回 `body`；应用日志不落 `body`。

### 4.8 每日特征 `conversation_daily_features`

**`UNIQUE(conversation_id, feature_date)`** 保证重跑幂等。`feature_date` 为 Asia/Shanghai 自然日。

| 字段 | 说明 |
| --- | --- |
| `status` | `pending`（未处理）/ `extracted`（LLM 成功）/ `partial`（行为已算、未拿到抽取结果）/ `failed`（抽取结果非法）/ `skipped`（无合格消息的**可选**表示；参考实现不落行、缺失即沉默；见规则 7） |
| `consent_epoch_started_at` | 计算时使用的 `effective_since` 快照；`extracted`/`partial` 必填 |
| `message_seq_from` / `message_seq_to` | 本次纳入的消息序号最小/最大（可空） |
| `message_count` | 纳入抽取的消息条数 |
| `behavior` | 行为统计 JSONB：如 `{messages, balance, reply_rate, median_reply_latency_sec, question_count, avg_length, active_users}`（由算法定义，**不含原文**） |
| `behavior_score` | `A_d` 0–1：当日行为互动分 |
| `extraction` | LLM 校验后的结构化输出 JSONB：`{observations:[{subject_user_id, dimension_key, value, confidence, evidence_message_ids, kind}], conversation_state:{engagement,emotional_tone,conflict_risk}, topics:[...]}`；`subject_user_id` 必填且必须是会话双方之一；`kind ∈ {stated_value, trait_hint, interest_signal, style_signal, state_signal}`（与维度 family 对应）；`evidence_message_ids` 必须属于本次输入；**不含原文** |
| `quality_score` | `L_d` 0–1：当日对话质量分（来自 LLM，置信度加权）；仅成功抽取时有值 |
| `model_version` / `prompt_version` | 抽取模型与提示版本 |
| `error` / `job_run_id` / `processed_at` | 失败原因、产生/更新该行的任务、处理时间 |

写入规则（与 §6、§7 及算法参考实现 `algorithm-spec §7.6` 一致）：
1. 仅当**读取时** `effective = true` 才允许创建/更新该表的行；无有效同意时不动任何行。
2. 只统计/抽取 `created_at >= effective_since` 且属于 `feature_date` 自然日的消息（`message_seq_*` 记录范围）。
3. `status='extracted'` 的行**不可再改**（成功抽取永不覆盖）；`partial/failed`（以及未完成的 `pending`）可在**同一有效同意 epoch 内**重试补齐：本次拿到合法抽取结果时补齐/更新抽取字段（保留已有行为统计），非法则保持 `failed` 并更新 `error`。**`partial/failed` 行不写观测**——`profile_observations` 只由成功抽取（`extracted`）原子写入；因此重试**无需按 `feature_id` 清理旧观测**，也永远不得修改旧证据（`profile_observations` 为 append-only，触发器保护）。
4. **跨 epoch（撤回后重新同意）不重写旧行**：旧的 `partial/failed/pending/extracted/skipped` 行**保留原状态**、不再按新 epoch 重试/改写（即使其所在日无 `created_at >= 新 effective_since` 的消息，也不改为 `skipped`）；`skipped` 仅用于**新 epoch 下的新日期**（无旧行、重新计算时确实无合格消息）的可选表示（参考实现不落行）。有 `created_at >= 新 effective_since` 的**新日期**才按新 epoch 计算。
5. 特征表**不复制 `messages.body`**；`extraction.topics` 只是主题标签字符串，不是聊天原文。
6. 查询「待处理消息」的增量逻辑：日特征行按 `feature_date` 幂等；**同 epoch 内**缺失/未成功（`partial/failed/pending`）的日期在 `T-7~T-1` 窗口内被补算；`extracted`/`skipped` 不再重算；**跨 epoch 的旧行不补算、不重写**。
7. **沉默日 / 同意前 / 撤回期间的无消息日：可不落 feature 行**（缺失即沉默：A7 对缺失按 0、L7 只在有观测日平均）；也可选写 `status='skipped', message_count=0` 行——**两种表示语义等价**；算法参考实现采用**不落行**（`algorithm-spec §7.5`：「不为沉默日 / 同意前 / 撤回期间的无消息日创建 feature 行」）。`skipped` 不是必写状态，`/admin` 的日特征数统计与行数会随表示不同而不同，但 A7/L7 口径相同。

### 4.9 画像快照更新与结算的关系

`user_profiles` 由结算更新：只聚合 `profile_observations WHERE active = true`。撤回同意后不再新增该对话证据；既有证据仍在，因此每次结算得到的画像与撤回前一致（「不回溯」）。`user_profiles.version` 递增、`computed_at`/`last_job_run_id` 记录最近一次。

### 4.10 会话动态 `conversation_dynamics`

**只用于会话列表卡片的排序与透明度**；聊天内消息气泡不变。

| 字段 | 对外? | 说明 |
| --- | --- | --- |
| `conversation_id PK` | — | 每个会话一行当前结果 |
| `computed_for_date` | 否 | 结算日 `T`（窗口 `T-7 ~ T-1`） |
| `window_start_date` / `window_end_date` | 否 | 应为 `T-7` / `T-1`；CHECK `window_end_date < computed_for_date` |
| `presence` | **是**（`GET /conversations`） | 0 < presence ≤ 1；地板约 0.15（参数可配，**硬约束不允许 0**） |
| `opacity` | **是** | 0 < opacity ≤ 1；由 `opacity_floor + (1-opacity_floor)*presence` 映射，地板约 0.2；好友恒 1 |
| `order_key` | 否 | 服务端排序键；48h 取值 = `presence`（已有会话排序只用动态强度；静态先验不参与已有会话排序）；不进入任何公开 DTO |
| `a7` / `l7` | 否 | 7 天行为互动均值 / 有观测日质量均值；内部字段 |
| `inputs` | 否 | 组成明细：`A7/L7/recency_score/mutual_score/silent_days/grace_applied/last_message_day/参数版本` 等；用于排查与审计；`last_message_day` 同时作为会话列表平局次级键的审计依据（最新消息时间降序 → `conversation_id`） |
| `is_frozen` / `frozen_at` | 派生暴露为 `consent.frozen` | **仅由撤回触发**（`granted→revoked`）：`is_frozen=true`，`presence/opacity/order_key` 保持最后一次结算结果；block 等其他操作不得置 frozen |
| `algo_version` / `job_run_id` / `computed_at` | 否 | 版本与任务追溯 |

- 触发器 `conversation_dynamics_guard`：无有效同意时**不能 INSERT**；有效同意缺失时**禁止改** `presence/opacity/order_key/a7/l7/窗口/inputs/algo_version`（只允许冻结簿记）；冻结状态下无有效同意**不能解冻**。
- 触发器 `match_consents_freeze_dynamics`：某用户 `granted→revoked` 时立即把该会话 `is_frozen=true, frozen_at=now()`（若已有动态行）。
- 重新同意后：下一次结算在 `effective=true` 时更新动态并清除冻结（`is_frozen=false, frozen_at=NULL`）；结算前仍显示冻结的最后结果。
- **默认（无 dynamics 行：未同意 / 未结算 / 未进入匹配）**：对外统一返回 `presence=0.50, opacity=1.0, state=default`（`computed_for_date=null`）；此时按 `presence=0.50` 参与会话列表排序，不再当作 `1.0` 排最前。
- **宽限期**：由算法保证——当 `conversation_dynamics` 行存在且处于新会话宽限期时，`presence ≥ 0.60`（`inputs.grace_applied=true`）；宽限期不靠 API 默认值伪造。

**「order」的口径**：每用户的展示顺序在读取时计算，**不落库**，因为好友置顶与 hidden/ended 是 per-user 的。推荐排序：

```
1) friend_links.status = 'friends' 的会话置顶（pinned, opacity=1, 不参与淡化；好友会话恒 active、不可 hide/end）
2) 其余 active 会话按 order_key（= presence）降序；无 dynamics 行时用默认 presence=0.50 参与排序（state=default, opacity=1.0）
3) 平局次级键统一为：最新消息时间降序（无消息视为最旧；对应 inputs.last_message_day / last_message.created_at）→ conversation_id 升序
   （与算法 dto 与原型一致；48h 不再按「仅 conversation_id」或可配置的其它键）
4) hidden / ended 不出现在 state=active 列表；只在各自历史过滤中返回（好友不会进入 hidden/ended）
```

> 备注：0.50 默认 + 宽限期 ≥0.60 为 Lead 决策（task-5）；若后续要按「need」调整（如新会话/未同意会话默认靠前或靠后），只改读取侧默认值，不影响 `conversation_dynamics` 表与「无行」判定。不得把默认值写成 1.0 导致未进入匹配的会话排最前。

### 4.11 推荐曝光 `recommendation_impressions`

`id`、`batch_id`（一次推荐列表生成一个批次）、`user_id`（看到推荐的人）、`candidate_user_id`、`impression_date`（逻辑业务日）、`rank`（名次，1 起）、
`reasons` JSONB（**公开理由快照**：`[{"type":"common"|"complement","label":"可能的共同点"|"可能的互补点","text":"模板句"}]`，1–2 条共同点 + 0–1 条互补点；无证据可为空；`type` 区分 common/complement；`label` 为**分类展示标签**（UX 现有：「可能的共同点」/「可能的互补点」这类，**不是**单个维度展示名）；48h 不额外返回维度名；三字段均不含数字/答案/敏感内容）、
`feature_snapshot` JSONB（**内部**：维度贡献、分值与特征，绝不进公开 DTO）、`algorithm_version`、`created_at`。

- 约束：`UNIQUE(batch_id, user_id, candidate_user_id)`、`UNIQUE(batch_id, user_id, rank)`、`user_id <> candidate_user_id`。
- 推荐列表读取当前业务日最新批次；推荐详情读取该批次中的候选与 `reasons`。不在当前批次 → 404（合同见 `contract-notes.md`）。
- 曝光记录只增不改；用于后续离线评估/学习（P1/P2），48h 只记录。
- **`feature_snapshot` 中可有内部匹配分值；`reasons` 与公开 DTO 禁止任何数值、百分比、答案、敏感维度。**

### 4.12 话题 `topic_suggestions`

`id`、`conversation_id`、`batch_no`（默认 1；P1 换一批时递增）、`position`（1–3，最多 5 容错）、`text`（1–200 字符）、
`kind(shared|complement|template)`、`source_dimension_keys text[]`（内部审计，不对用户展示）、`generated_by(template|llm)`、`model_version`、`active`、`first_shown_at`、`created_at`。
- `UNIQUE(conversation_id, batch_no, position)`；首次 `GET /conversations/{id}/topics` 若没有 active 话题则生成 2–3 条并写入；已存在则直接返回。
- 约束（内容）：不暴露画像细节、不引用聊天原文、不提「系统觉得你们匹配」、不涉及敏感维度。

### 4.13 好友 `friend_links`

`id`、`conversation_id UNIQUE`、`requested_by_user_id`、`requested_at`、`accepted_by_user_id`、`accepted_at`、`status(pending|friends)`、`updated_at`。
- 双方必须是会话参与者（复合 FK）；`accepted_by <> requested_by`；`status='friends'` ⇔ `accepted_by_user_id/accepted_at` 非空。
- 行为（API 层）：
  - `POST /conversations/{id}/friend-request`：无记录 → 创建 `pending`（requested_by=当前用户）；自己已发起的 `pending` → 幂等返回；**对方已有 `pending`** → 视为确认，直接 `friends`（accepted_by=当前用户）；已是 `friends` → 幂等返回。
  - `POST /friend-requests/{id}/accept`：只有对方（非发起人）可确认；已经是 `friends` → 幂等；发起人确认自己的请求 → 409。
- 好友生效后：会话卡片置顶、`opacity=1`、不参与淡化（即使 `dynamics` 有值，API 以 friend 状态覆盖展示）；双方互相退出推荐池；通讯录 `GET /contacts` 由此表派生。
- **好友关系不改变匹配同意**：`friend_links` 与 `match_consents` 相互独立。只要双方 `effective=true`，**好友会话仍参与每日抽取/结算**（画像、短期状态、动态照常更新；`outcome` 仍为 `processed` / `skipped_no_messages` 等）；**未同意则照常 skip**（`skipped_not_effective`）。卡片展示层的「置顶/不淡化」只是展示覆盖，**不**把 `dynamics` 数值改成 1，也不阻止结算；**不新增** `skipped_friend` 等 outcome。
- API 的 `friend_state` 映射：无记录 → `none`；`pending` 且 requested_by=我 → `pending_out`；`pending` 且 requested_by=对方 → `pending_in`；`friends` → `friends`。`friend_request_id` = `friend_links.id`（仅 pending 时非空）。
- 与 `match_consents` **相互独立**：可以「好友但未同意匹配」，也可以「双方同意匹配但非好友」。加好友不自动授予匹配同意，反之亦然。
- 48h 不支持解除好友；也不删除 `friend_links`。

### 4.14 安全事件 `safety_events`

`id`、`event_type(block|report|hide|end|restore)`、`actor_user_id`、`target_user_id`、`conversation_id`、`reason_code`、`reason_text`（≤1000）、
`status(recorded|active|reviewing|resolved|dismissed)`、`client_event_id`、`created_at`、`updated_at`。
- 形状 CHECK：`block`/`report` 必有 `target_user_id`；`hide/end/restore` 必有 `conversation_id`；`actor <> target`。
- 唯一性：同一对用户仅一条 active/reviewing 的 `block`（部分唯一索引）；`(actor_user_id, client_event_id)` 幂等（重复提交返回原事件）。
- 语义与边界（48h 默认，详见 contract-notes §9）：
  - **block**：立即生效；双方互不进对方推荐池（`active_blocks` 视图）；不通知对方；**不删除会话/消息**；不改变匹配同意；**不改变 `conversation_dynamics`，也不得把 `consent.frozen` 置为 true**（`consent.frozen` 只由撤回 `granted→revoked` 触发；block 不属于撤回）；不自动解除好友；历史会话仍可打开（被屏蔽方仍能看到自己的会话卡片）。是否进一步禁止消息发送/隐藏入口属于**未决点**，48h 不实现。
  - **report**：独立记录，不自动等于 block；不通知对方；可带 `conversation_id`。`status` 由应用层设置：`block`/`report` 写入 `active`（P1 可转 `reviewing/resolved/dismissed`），`hide/end/restore` 记 `recorded`（schema 默认 `recorded`）。
  - **hide / end / restore**：除更新 `conversation_participants.state` 外，追加一条事件用于审计/埋点（只在状态真实变化时追加；重复操作不追加）。
  - 好友、匹配、推荐读取 `active_blocks`；举报/屏蔽作为底线 gate 的输入（算法侧）；**不能靠互补抵消**。

### 4.15 关系预期 `user_expectations`

`user_id PK`、`mode(open|friend_only|romance_only)`、`hard_constraint`（生成列 `mode <> 'open'`）、`updated_at`。
- 无行 = `open`（顺其自然，仅作参考）。`friend_only` 与 `romance_only` 为硬条件：
  - 硬冲突示例：A=`friend_only` 且 B=`romance_only`（双方都明确时）→ 底线 gate 排除；`open` 与任何模式兼容。
  - 预期不进入画像/维度，也不出现在推荐理由；API 只对本人返回（`GET /me/relationship-expectation`），不暴露对方的预期。
  - 与「相近/互补倾向」（§4.18）是两组独立偏好：关系预期是关系目标（可硬约束）；`stated_similarity` 只作参考与探索先验，**永不硬门控**。

### 4.16 任务 `job_runs` 与配置 `app_settings`

`job_runs`：`id`、`job_type(daily_settlement|seed)`、`target_date`（结算日 `T`；seed 为 NULL）、`attempt`、`idempotency_key UNIQUE`、`status(running|succeeded|partial|failed)`、
`trigger_source(scheduler|admin|seed|time_travel)`、`triggered_by`（管理员用户，可空）、`is_demo_batch`（时间旅行/演示批次标记）、`stats` JSONB、`error_summary`、`started_at`、`finished_at`。
- **幂等键**：`daily_settlement:{YYYY-MM-DD}:a{attempt}`；`seed:{scenario}:a{attempt}`。
- **同一结算日最多一个 succeeded**（部分唯一索引）；并发由 `pg_advisory_xact_lock(hashtextextended('settlement:'||day, 0))` + 该索引双重保证。
- `stats` 形状：`{ "conversations": [{ "conversation_id", "consent_effective", "outcome", "message_count", "observations_written", "dynamics_updated", "dynamics_frozen", "note" }], "totals": { "processed", "skipped", "frozen", "failed" } }`。
  `outcome ∈ {processed, skipped_no_messages, skipped_not_effective, frozen, failed}`，语义固定如下（**不新增 `skipped_friend`**）：
  - `processed`：`effective=true` 且窗口内有合格新消息被处理（至少一个 `feature_date` 被新建/更新，可能伴随抽取与观测写入）；dynamics 按算法重算/更新。
  - `skipped_no_messages`：`effective=true` 但窗口内**无可处理的新消息**（`message_count=0`，不调用 LLM）；仍可依据已有观测/宽限期重算或保留 dynamics（`dynamics_updated` 按算法与 `inputs.grace_applied` 决定，可为 true）。
  - `skipped_not_effective`：`effective=false` 且**没有 dynamics 行**（未同意/从未有效）→ 不抽取、不写派生、不更新 dynamics（`dynamics_updated=false, dynamics_frozen=false`）。
  - `frozen`：`effective=false` 且**已有 dynamics 行**（撤回冻结）→ 不更新；`dynamics_updated=false, dynamics_frozen=true`。
  - `failed`：单会话异常，保留旧值等待窗口内重试。
  （管理端日志可证明：单方同意 → `skipped_not_effective`；撤回 → `frozen`；有效同意无新消息 → `skipped_no_messages`；好友且 effective 仍走上述规则而非 `skipped_friend`。）
- **内部 status → API outcome 的映射（T9）**：服务层**必须**使用算法参考实现的 `to_api_outcome`（`prototype/algo_ref/pi_love_algo/settlement.py` / `algorithm-spec §7.10`）把内部 `ConversationSettlement.status`（`settled` / `skipped_no_consent` / `skipped_revoked` 等）映射为 API canonical outcome 后再写入 `job_runs.stats` / 响应；**不得把内部 status 名直接写入 `outcome`**。映射规则（与算法测试 `TestApiOutcomeMapping` 一致）：`skipped_no_consent`→`skipped_not_effective`；`skipped_revoked` 且有 dynamics 行→`frozen`、无 dynamics 行→`skipped_not_effective`；`settled` 且窗口内无合格消息且无可用行为/抽取→`skipped_no_messages`；`settled` 其余→`processed`；单会话异常/抽取全失败并按算法判定的 `failed` 情形→`failed`。
- **沉默日 / 无消息日的表示（M2-c）**：沉默日 / 同意前 / 撤回期间的无消息日**可不落 `conversation_daily_features` 行**（缺失即沉默，A7 按 0）；`status='skipped'` 只是可选表示，两者语义等价；参考实现采用**不落行**（见 §4.8 规则 7 与 `algorithm-spec §7.5`）。
  **stats 不含聊天原文与匹配分值。**

`app_settings`：`key PK`、`value JSONB`、`updated_at`。默认行：
`demo_time_travel = {"enabled": false, "target_date": null}`；时间旅行只改「业务逻辑日期」（影响推荐业务日、默认结算日、宽限期/recency 计算、埋点 `logical_date`），
**不改写** 既有行的时间戳，也不伪造消息时间（历史消息由 seed 生成）；`target_date` 为 `YYYY-MM-DD` 或 `null`（清除）。

### 4.17 埋点 `analytics_events`

`id`、`event_name`、`user_id`、`conversation_id`、`peer_user_id`、`logical_date`、`properties JSONB`、`created_at`。
48h 最小事件名（建议）：`user_registered`、`question_answered`、`question_skipped`、`recommendations_served`、`recommendation_detail_viewed`、
`conversation_opened`、`message_sent`、`consent_granted`、`consent_revoked`、`friend_requested`、`friend_accepted`、`conversation_hidden`、
`conversation_restored`、`conversation_ended`、`user_blocked`、`user_reported`、`expectation_updated`、`topic_shown`、`settlement_completed`。
- `properties` 只允许非敏感属性（如 `source=recommendation`、`consent_effective=true`、`list_position` 变化标记）。**禁止**：聊天正文、问卷答案、匹配分值、敏感维度内容、第三方模型输入原文。

### 4.18 明示的相近/互补倾向 `user_matching_preferences`

`user_id PK FK users`、`stated_similarity numeric(4,3) NOT NULL DEFAULT 0.500 CHECK (0..1)`、`updated_at`。
- **语义**：`0` = 更想认识**相近**的人；`0.5` = 中性（默认）；`1` = 更想认识**互补**的人。无行等价于 `0.5`。
- 与算法参考实现对齐：内部 `stated_preference = 1 - 2 * stated_similarity`（`+1` = 更想相近、`-1` = 更想互补），保留原有 `stated_preference ∈ [-1,1]` 入参；排序/探索权重学习由算法决定。
- **只作参考**：不进入 `user_profiles` / `dimension_defs` / `profile_observations`；不作为底线 gate 或硬条件；不影响 `match_consents`；不出现在推荐理由、会话卡片、话题或对方可见的任何 DTO。
- API：`GET /me` 返回 `matching_preference{stated_similarity, updated_at}`；`GET /me/matching-preference` 读取；`PUT /me/matching-preference {stated_similarity}` 设置（幂等，单行 upsert；写 `analytics_events(matching_preference_updated)` 可选）。默认（无行）返回 `stated_similarity=0.5, updated_at=null`。
- 校验：`stated_similarity` 必须在 `[0,1]`（API 422 `validation_error`；DB CHECK）；越界不写入。

## 5. 状态机

### 5.1 用户侧会话可见性（`conversation_participants.state`，每人一份）

| 当前 | 动作 | 目标 | 幂等/说明 |
| --- | --- | --- | --- |
| （无） | 创建会话 | `active` | 两人各一行；可由推荐或直接打开 |
| `active` | `hide` | `hidden` | 仅非好友；追加 safety_event(hide)；只影响本人 |
| `active` | `end` | `ended` | 仅非好友；追加 safety_event(end)；只影响本人 |
| `hidden` | `end` | `ended` | 允许；追加 safety_event(end) |
| `hidden` | `restore` | `active` | 追加 safety_event(restore)；只恢复本人列表 |
| `ended` | `restore` | `active` | 同上 |
| `active` | `hide`/`restore` | 不变 | 幂等 200，不再追加事件 |
| `hidden` | `hide` | 不变 | 幂等 200 |
| `ended` | `end` | 不变 | 幂等 200 |
| `ended` | `hide` | — | 409 `invalid_state_transition`（先 restore 或保持 ended） |
| `friend`（`friend_links.status='friends'`） | `hide` / `end` | 不变（仍 `active`） | **409 `invalid_state_transition`**（好友会话不可隐藏/结束；不写事件、不改 state） |
| `friend` | `restore` | 不变（`active`） | 幂等 200（不会把好友置为 hidden/ended） |
| 任意 | 自动删除/关闭 | — | **禁止**（无此路径） |

> `friend` 不是本表的状态；`friend_links.status='friends'` 时，API 对双方的 active 卡片显示 `friend_state=friends`、`pinned=true`、`dynamics.state=friend`（`presence=1, opacity=1`）。
> 好友状态与匹配同意相互独立：好友关系不改变 `match_consents`；只要双方 `effective=true`，好友会话仍参与抽取/结算；未同意则照常 skip；结算 outcome 不新增 `skipped_friend`。
> **好友会话恒为 `active`：不可 hide/end（`POST /hide`、`POST /end` 返回 409 `invalid_state_transition`）；`restore` 自然幂等 200。** 好友会话不进入 hidden/ended 历史过滤。

### 5.2 匹配同意（`match_consents` + `consent_events`）

```
         PUT (grant)                    DELETE (revoke)                PUT (re-grant)
none ───────────────▶ granted ─────────────────────▶ revoked ──────────────────────▶ granted
(无行)                 │ effective = 对方也 granted    │ effective = false              │ 新 granted_at；
                       │ effective_since 随之推进      │ dynamics 冻结（若存在）         │ effective_since = max(双方 granted_at)
                       ▼                              ▼                                ▼
                   进入结算                       停止抽取/画像更新/动态更新          恢复增量结算（只处理新消息）
```

| 维度 | `none` | `granted` | `revoked` |
| --- | --- | --- | --- |
| 该用户行 | 不存在 | `status='granted'`, `granted_at=T`, `revoked_at=NULL` | `status='revoked'`, 保留 `granted_at`, `revoked_at=T'` |
| 审计 | — | 追加 `granted` | 追加 `revoked` |
| 有效同意 | 否 | 仅当对方也 `granted` | 否 |
| 抽取/画像/动态更新 | 否 | 双方都 granted 时为是（且仅 `created_at >= effective_since` 的消息） | **否**；既有派生保留；动态冻结 |
| 普通聊天/消息/可见性 | 照常 | 照常 | **照常** |

- `PUT` 幂等：若已经 `granted`，不改 `granted_at`、不追加事件、不改变 `effective_since`（保证重复调用不会切掉未处理消息窗口）。
- `DELETE` 幂等：若当前已是 `revoked` 或从无记录（`none`），返回当前状态 200，不追加事件；仅 `granted→revoked` 触发冻结与事件。
- 一个用户撤回不影响另一用户的 `match_consents` 行本身；但 `effective` 立即变 false。

### 5.3 好友（`friend_links`）

```
none ──(A: friend-request)──▶ pending(A 发起) ──(B: accept 或 B 再发 friend-request)──▶ friends
```

- 只有一条记录（`UNIQUE(conversation_id)`）；`pending` 只能被「非发起人」确认。
- 已是 `friends` 后的重复请求/确认 → 幂等 200。
- 无解除好友、无拒绝/取消（48h）。重复 `friend-request` 由发起人自己发 → 幂等返回同一 pending。
- 好友形成不改 `match_consents`；也不改 `conversation_participants.state`（会话仍在 active；API 以 `friend_state` 与置顶规则覆盖展示）。
- **好友会话不可隐藏/结束（M1，方案 A）**：`friend_links.status='friends'` 时，`POST /conversations/{id}/hide` 与 `POST /conversations/{id}/end` 返回 **409 `invalid_state_transition`**；`conversation_participants.state` 保持 `active`，不写 `safety_events(hide/end)`、不改任何可见性；`restore` 对好友自然幂等 200（不会把好友置为 hidden/ended）。好友会话永久保留在「active（好友置顶）」列表；这是「好友永久保留」产品意图的落地（见 contract-notes §9.1/§9.3）。
- **好友不改变匹配同意**：只要双方 `effective=true`，好友会话仍进入每日抽取/结算（画像/短期状态/动态照常更新，`outcome` 仍为 `processed` / `skipped_no_messages` 等）；未同意则照常 `skipped_not_effective`。展示层的置顶/不淡化（`dynamics.state=friend`、`opacity=1`）只是读取覆盖，不写回 `conversation_dynamics` 数值，也不产生 `skipped_friend` 等新 outcome。好友会话的结算遵循 §4.8/§7 的同一套日特征规则（沉默日/无消息日可不落 feature 行，缺失即沉默；`skipped` 可选且与缺失语义等价；见 §4.16 与 contract-notes §9.3）。

### 5.4 结算任务（`job_runs`）

`running → succeeded | partial | failed`。
- `succeeded`：所有有效同意会话处理成功（允许没有有效同意会话 → 空成功）。
- `partial`：部分会话失败（`stats` 记录失败明细；日特征保留旧值/标记，窗口内下次可重试）。
- 同一天：已有 `succeeded` → 重复触发直接返回既有结果（幂等，不重算）；`running` → 409；`failed/partial` → 新 `attempt` 重试。

## 6. 同意与撤回的精确语义（数据侧，API 侧见 contract-notes §6）

这是本轮已确认口径的**唯一实现定义**；任何抽取/画像/结算代码在读取一段对话前，先读 `conversation_consent_status`。

### 6.1 定义

- **有效同意** `effective(conversation) = 双方 match_consents.status='granted'`（无行视为 none → false）。
- **epoch**：每次从「非 effective」变为「effective」（首次双方同意，或撤回后重新双方同意），`effective_since = GREATEST(双方当前 granted_at)`。因为 `granted_at` 只在状态变为 granted 时刷新，所以：
  - 首次同意：`effective_since = max(双方首次 grant 时间)`；
  - 一方撤回后重新同意：撤回方的新 `granted_at` 更大 → `effective_since` 前移到重新同意时刻（若另一方未撤回，其 `granted_at` 较旧，取 max 仍是前者）；
  - 重复 `PUT` 不刷新 `granted_at` → `effective_since` 不变。
- **合格消息**：属于当前 epoch、落在结算窗口内、且位于其 `feature_date` 自然日的消息：`created_at >= effective_since`。

### 6.2 撤回（任一方 `DELETE`，且当前为 granted）时发生什么

1. 更新该用户 `match_consents`：`status='revoked'`, `revoked_at=now()`；`granted_at` 保留；追加 `consent_events(revoked)`。
2. `effective` 立即变 `false`。
3. 若该会话已有 `conversation_dynamics`：触发器立即置 `is_frozen=true, frozen_at=now()`；`presence/opacity/order_key` **保持最后一次结算结果**（会话卡片继续按此排序/透明度显示；冻结后不再随结算变化）。**冻结只由 `granted→revoked` 触发**；block / report / hide / end / restore / 好友确认都不会置 `is_frozen`，也不会改变 `consent.frozen`。
4. **之后**的结算（定时或管理员触发）读取 `effective=false`：
   - 不创建、不更新该会话的 `conversation_daily_features`（包括不重试旧的 `partial`）；
   - 不向 `profile_observations` 写入任何该会话的新证据；
   - 不更新 `conversation_dynamics`（冻结；`outcome=frozen` 记入 `job_runs.stats`）；
   - 不调用 LLM 处理该会话消息。
5. **已有派生保留**：`profile_observations`（含 `conversation_id`、`evidence_message_ids`）、`conversation_daily_features`、`user_profiles` 中已有内容 **不删除、不禁用、不改 `active`、不回溯重算**；它们继续作为画像证据参与后续画像与匹配。
6. **普通聊天不受影响**：消息可发送/读取、会话可打开、可见性/好友/安全操作照常；只是会话卡片排序/透明度不再更新（动态冻结）。
7. 该会话的历史消息在撤回期间**保留**（48h 不做删除/隔离）；不用于匹配。

### 6.3 重新同意（双方再次都 `granted`）

1. `effective` 恢复 true；`effective_since = GREATEST(双方当前 granted_at)`（= 双方最近一次 grant 的较晚者；实际是撤回方重新 grant 的时刻）。
2. 只处理 `created_at >= 新 effective_since` 的「新消息」：
   - 撤回期间（旧 epoch 之后、重新同意之前）的消息 **不补算**、不抽取、不计行为；
   - 撤回前已抽取的日特征与观测保留；
   - **旧 `partial/failed/pending` 行保留原状态、不重写、不再按新 epoch 重试**（即使其 `feature_date` 当日没有 `created_at >= 新 effective_since` 的消息，也不改为 `skipped`；不调用 LLM 处理旧消息；与算法参考实现 `settlement.py` 的 `continue` 行为一致）。`skipped` 仅用于**新 epoch 下重新计算时确实无合格消息的新日期行**（无旧行；可选表示，参考实现不落行——见 §4.8 规则 7）；
   - 若 `feature_date` 已有 `extracted` 行 → 永不重算（包括跨 epoch 的新消息；新消息属于其发送日，通常在新日期，由新的一天特征处理）。
3. 下一次结算时，若 `effective=true`，`conversation_dynamics` 可恢复更新（清除 `is_frozen`）——**只在结算时**，撤回期间与重新同意后未结算前仍显示冻结的最后结果。
4. 旧的 `profile_observations` 不重算、不删除；新证据追加。

### 6.4 读取逻辑（伪 SQL）

```sql
-- 结算开始时，逐会话检查
SELECT effective, effective_since
  FROM conversation_consent_status
 WHERE conversation_id = :conversation_id;
-- effective = false  → outcome = 'frozen'（若曾结算过/有 dynamics 行）或 'skipped_not_effective'；跳过

-- 某地 feature_date 的合格消息（effective 必须为 true）
SELECT m.id, m.sender_user_id, m.seq, m.body, m.created_at
  FROM messages m
 WHERE m.conversation_id = :conversation_id
   AND m.created_at >= :effective_since
   AND m.created_at >= (date :feature_date AT TIME ZONE 'Asia/Shanghai')
   AND m.created_at <  ((date :feature_date + 1) AT TIME ZONE 'Asia/Shanghai')
 ORDER BY m.seq;
```

**为什么用 `effective_since` 一刀切**：对首次同意是隐私最保守的实现（双方都同意后的消息才进入匹配）；对撤回/重新同意自动满足「仅处理新消息、不补算撤回期间消息」，无需额外的游标/补算逻辑。`feature_date` 幂等由 `(conversation_id, feature_date)` 保证。

> 未决点（需产品确认，不阻塞实现）：首次双方同意前、但发生在同一会话里的旧消息是否应在**首次**同意后被补算？本契约选择**不补算**（`created_at >= effective_since` 统一规则，更保守、实现统一）。若产品希望首次同意后补算，只需把首次 epoch 的 `effective_since` 设为会话创建时间——但这会让「撤回期间不补算」需要额外特判，48h 不建议。

## 7. 每日结算数据流（与 schema/API 对齐）

### 7.1 步骤

1. **入口**：APScheduler 每日 04:00（Asia/Shanghai）或管理员 `POST /admin/jobs/settlement`（可指定 `day`）；结算日 `T`，窗口 `T-7 ~ T-1`。
2. **取锁**：`pg_advisory_xact_lock(hashtextextended('settlement:'||T, 0))`；检查 `job_runs` 是否已有 `succeeded`（有 → 直接返回既有 run，幂等）；有 `running` → 409；否则插入 `job_runs(attempt=...)`（`idempotency_key` 唯一）。
3. **筛会话**：读取 `conversation_consent_status`。`effective=false` 的会话不进入抽取/更新；在 `stats.conversations` 记 `skipped_not_effective`（从未有效过）或 `frozen`（有 `conversation_dynamics`）。
4. **逐会话处理**（每会话独立事务 / savepoint，单条失败不拖垮整批）：
   - 对窗口内每个 `feature_date`（T-7~T-1）按以下规则处理（与算法 `algorithm-spec §7.6` 对齐）：
     - 若已有 `extracted` 行 → **跳过**（成功抽取永不覆盖）；
     - 若已有 `partial/failed` 行：只在**同一 epoch**（`consent_epoch_started_at == 当前 effective_since`）且本次拿到合法抽取结果时补齐抽取字段（保留已有行为统计）；**跨 epoch 的旧行保留原状态、不重写、不重试**；已有 `skipped` 行不再重算；
     - 若**没有行**且该日无合格消息（`created_at >= effective_since`）→ **不落行**（沉默/缺失即 A7=0、L7 不计；可选写 `status='skipped', message_count=0`，两种表示语义等价；参考实现采用不落行）；不调用 LLM；
     - 若没有行且该日有合格消息 → 计算 `behavior` + `behavior_score`（A_d），调用 LLM 抽取（仅新消息、增量、上限/重试），校验输出（维度在注册表、消息 ID 在输入内、值域）：校验通过 → 写 `extraction` + `quality_score`（L_d）+ `status='extracted'` + 观测；**未拿到抽取结果（LLM 不可用/超时/未提供）→ `status='partial'`（保留行为分、无抽取、无观测、不覆盖已有画像）**；**抽取结果非法（重试后仍失败）→ `status='failed'`（无抽取、无观测、记 error）**。日行为信号不依赖 LLM。
   - 汇总窗口：`A7` = 7 天 `behavior_score` 的均值（**沉默日/缺失行按 0**）；`L7` = 有观测日 `quality_score` 均值；计算 `presence`/`opacity`/`order_key`/`inputs`（含 `last_message_day` 用于列表平局次级键），upsert `conversation_dynamics`（`effective=true` 才允许；清除 `is_frozen`）；若该会话在窗口内无任何有效处理且已有 dynamics → 保持旧值。
   - 生成/更新 `profile_observations`：仅来自**成功抽取（`extracted`）**的日特征（`source_kind='chat'`，`evidence_message_ids`，`observed_on=feature_date`，`feature_id`）；`partial/failed` 行**不写观测**，因此重试无需清理旧观测，也永远不修改旧证据（append-only 触发器保护）；`active` 依置信度门控（低置信度影子 `active=false` 或丢弃）；不再重算旧 evidence。
   - 更新 `user_profiles`：聚合 `profile_observations WHERE active`（长期 EWMA / 短期半衰期；单日封顶；参数由算法定义）；更新 `summary`（`coverage`、`mean_confidence`、`public_tags`、`public_line`）。
5. **写报告**：`job_runs.status`（全部成功→`succeeded`；有失败→`partial`/`failed`）、`stats`（每会话 outcome、失败原因）、`finished_at`；写 `analytics_events(settlement_completed)`。

### 7.2 幂等与重跑

- 相同 `target_date` 再次触发：已有 `succeeded` → 返回既有 `job_run`（HTTP 200，`idempotent_replay=true`），不重算、不写新特征。
- `partial/failed` 重试（**同一 epoch 内**）：新 `attempt`；已 `extracted` 的 `(conversation, feature_date)` 行跳过；只补齐/重算缺失或未成功的日期；`profile_observations` 只由成功抽取（`extracted`）原子写入——**`partial/failed` 行没有观测，因此重试无需按 `feature_id` 清理旧观测**，也不得修改旧证据（`profile_observations` 为 append-only，触发器拒绝 UPDATE/DELETE）。**跨 epoch（撤回后重新同意）的旧 `partial/failed/pending` 行保留原状态、不再重试、不重写为 `skipped`**（与算法参考实现一致）。
- `profile_observations.feature_id` 可追溯；`conversation_daily_features.job_run_id` 记录最后一次更新它的任务。
- 并发：advisory lock + `job_runs_one_success_per_day_uq` + `(conversation_id, feature_date)` 唯一键。

### 7.3 失败与降级

- LLM 不可用/超时或本次未拿到抽取结果：该会话当日 `partial`（行为分照算、无抽取、无观测），不覆盖已有画像；**同 epoch** 窗口内下次可补齐；`stats` 记失败。
- 单会话异常：独立事务回滚、旧值保留、`outcome='failed'`；整批 `partial`。
- 序列化/校验失败：重试一次；仍失败 → `status='failed'`（无观测、记 `error`；不写入非法维度/消息 ID）；**同 epoch** 窗口内可重试补齐。`partial`/`failed` 均无观测，无需清理旧证据。
- 跨 epoch 的旧 `partial/failed/pending` 不重试（重新同意后旧行保留原状态；只有新日期按新 epoch 计算）。
- 无有效同意会话：永不调用 LLM（隐私门控），仅记 outcome。

### 7.4 演示时间旅行

- `POST /admin/time-travel` 设置 `app_settings.demo_time_travel.target_date`（或清除）。
- 业务逻辑日期 `logical_today` = `target_date`（若设置）否则真实日期。影响：`impression_date`、`settlement` 默认 `day`、宽限期/recency 计算、`analytics_events.logical_date`。
- **不修改**已有 `created_at`/`feature_date`；历史消息由 seed 脚本写入过去时间；每次时间旅行结算写正式表但 job `is_demo_batch=true`、`trigger_source='time_travel'`。
- 仅当环境 `ALLOW_TIME_TRAVEL=true`（非生产）可用；否则 403 `demo_time_travel_disabled`。

## 8. 画像表示：稀疏、可扩展、带置信度

- 新维度只需插入 `dimension_defs`；老用户缺失该维度 = **未知**（不当作 0、不当作相似），在已覆盖维度上按置信度加权。
- 每个观测独立、可追溯（问卷回答 / 会话 / 消息 ID / 模型版本）；聚合逻辑放在算法层（`user_profiles` 是物化结果）。
- **公开摘要**只来自 `explainable=true` 且非敏感的维度：`summary.public_tags`（3–5 个）+ `summary.public_line`；不含答案原文、不含分数、不含类型判定。
- **推荐理由**来自 `explainable=true` 维度的贡献：`1–2 条 common + 0–1 条 complement`（互补分成立时才有）；模板化，经过事实性检查（每个理由对应已计算维度）；不编造、不出现数字/答案/敏感维度。
- `allow_complement`：`values` 族恒 false；只有兴趣/风格/表达节奏等可互补，且需先过底线 gate 与契合门槛（算法侧）。

## 9. 推荐、会话列表与「无分数 / 无答案」

**公开 DTO 不得出现**（详见 `contract-notes.md` §7）：
- 任何匹配相关数值：分值、百分比、排名权重、`feature_snapshot`、`order_key`、`a7`、`l7`、置信度明细、维度原始取值；
- 任何问题答案：题目原文、选项 key、原始回答、开放题文本、问卷维度映射；
- 任何敏感维度内容/对他人定性。

允许对外出现的：推荐列表的 `candidate_id`、`display_name`、`avatar_url`、`profile_summary{public_tags,public_line}`；详情的 `reasons[{type,label,text}]`（`type ∈ common|complement`，仅此两个公开值，**无任何数字**）；
会话卡片的 `dynamics.presence`/`dynamics.opacity`（计划书 5.2 明确要求会话列表带 presence/opacity 计算结果；它们只用于排序/透明度，不是匹配分）、
`consent{conversation_id,my_status,peer_status,effective,effective_since,frozen}`、`state`、`friend_state`、`friend_request_id`、`pinned`、`is_friend`、`last_message` 预览。
本人的 `matching_preference{stated_similarity, updated_at}` 可在 `GET /me` 返回（这是用户自己表达的倾向，不是匹配分；不暴露给他人、不进推荐理由/会话卡片）。
公开 DTO 的精确结构见 `openapi.yaml` 的 `RecommendationItem` / `RecommendationDetail` / `ConversationCard` / `MatchingPreferenceView`（均 `additionalProperties: false`）。

**推荐池排除规则**（读取/生成推荐时，在服务端执行；细节由算法与 API 合同定）：
- 排除：自己；已是好友；已有会话（在聊）；对彼此 hide/end 的；任一方向 active block 的；关系预期硬冲突的；底线 gate 不通过（价值观冲突/举报标记等）的；已从推荐池退出的人。
- 新用户探索配额、推荐量收窄、MMR 多样性等由算法决定，数据模型只承载 `recommendation_impressions`。

**会话列表读取**：见 §4.10；`presence`/`opacity` 来自 `conversation_dynamics`；**无行（未同意/未结算/未进入匹配）默认 `presence=0.50, opacity=1.0, state=default`**（不再用 1.0）；宽限期由算法保证（行存在时 `presence ≥ 0.60`）；好友卡片展示覆盖为 `pinned=true`、`opacity=1`、`dynamics.state=friend`（不改存量 dynamics 数值，不阻止结算）；`hidden/ended` 只在对应 `state` 过滤器返回。

## 10. 安全、隐私与数据分层

| 层 | 表 | 访问规则 |
| --- | --- | --- |
| 原始层 | `messages` | 只有聊天模块 + 结算抽取读取；append-only；应用日志不得记录 `body`；任何公开 DTO 不返回他人消息（只返回本会话消息） |
| 派生层 | `profile_observations`、`conversation_daily_features`、`user_profiles`、`conversation_dynamics` | 匹配/推荐只读这一层；只存结构化特征/ID/置信度；不复制原文；`active=false` 的影子证据不参与 |
| 对外层 | 推荐列表/详情、会话列表/详情、话题、画像摘要 | 只经 API 层投影；无分数/无答案/无敏感维度；理由/话题只含模板化文本 |

- **第三方 LLM**：仅对 `effective=true` 的会话、仅对 `created_at >= effective_since` 的新增消息发送抽取；发送前校验会话仍有效同意（读取时快照）；请求日志只记请求 ID/token 数/状态，不落正文；模型/Provider 通过 env 切换，密钥不落库、不进前端。
- **Prompt 注入**：聊天文本是不可信数据；模型输出只按 JSON Schema 解析；模型不能写画像之外的系统状态；安全/举报是独立流程，不依赖 LLM 抽取。
- **敏感与公平**：不采集/不使用社会身份/财富/学历；不从聊天推断健康/性取向/政治立场用于匹配；情绪因子只用于会话节奏/动态，不用于排除，不做诊断；不用荣格八型做类型判定/展示。
- **数据最小化**：`analytics_events.properties`、`job_runs.stats`、推荐 `reasons`、话题文本、`summary.public_*` 均不得含原文/答案/分值。

## 11. 不变量清单

**数据库层强制（schema.sql 已写）**

| # | 不变量 | 实现 |
| --- | --- | --- |
| D1 | 每个用户每题最多一条回答，且不可改 | `question_answers` 唯一 + 不可变触发器 |
| D2 | 每个用户每个会话的同意唯一 | `match_consents_conversation_user_key UNIQUE(conversation_id, user_id)` |
| D3 | 同意状态一致（granted 有 granted_at、revoked 有 revoked_at ≥ granted_at） | CHECK |
| D4 | 每日特征 (会话, 日期) 幂等 | `conversation_daily_features_conversation_date_key UNIQUE(conversation_id, feature_date)` |
| D5 | 一对用户只有一个会话；消息 seq 唯一；client_message_id 幂等 | `conversations_pair_unique`、`messages_conversation_seq_key`、`messages_client_idempotency_key` |
| D6 | 只有参与者能出现在同意/消息/好友里 | 复合 FK → `conversation_participants(conversation_id, user_id)` |
| D7 | 消息/回答/同意审计/画像证据 append-only | 不可变触发器 |
| D8 | 画像证据引用的消息必须属于其会话 | `profile_observations_validate_messages` 触发器 |
| D9 | 没有有效同意时不能创建会话动态，且不能修改动态数值 | `conversation_dynamics_guard` 触发器 |
| D10 | 撤回同意立即冻结动态 | `match_consents_freeze_dynamics` 触发器 |
| D11 | 淡化有地板：`presence > 0`、`opacity > 0` | CHECK |
| D12 | 同一结算日最多一个成功 job | `job_runs_one_success_per_day_uq` 部分唯一索引 |
| D13 | 同一对用户最多一条 active block | `safety_events_active_block_uq` 部分唯一索引 |
| D14 | 价值观维度不允许互补 | `dimension_defs_values_not_complementable` CHECK |
| D15 | 好友状态一致；确认人 ≠ 发起人 | `friend_links_state_consistent` CHECK |

**服务层强制（代码 + 测试；DB 只提供字段/结构）**

| # | 不变量 | 说明 |
| --- | --- | --- |
| S1 | 任何抽取/结算/匹配读对话前检查 `effective` | 读 `conversation_consent_status`；未同意不调用 LLM/不写派生 |
| S2 | 抽取/行为只覆盖 `created_at >= effective_since` 的消息 | §6.4 SQL |
| S3 | 撤回后不新增/不更新该对话派生；不删已有；不回溯 | §6.2；`job_runs.stats` 记 `frozen` |
| S4 | 重新同意后只处理新消息 | §6.3；`effective_since` 前移 |
| S5 | 公开 DTO 无分数/答案/敏感维度；`additionalProperties:false` + 契约测试 | openapi.yaml + contract-notes §7 |
| S6 | 用户不可编辑画像/答案；无相关端点 | API 无 `PUT /profile`、无答案修改 |
| S7 | 好友会话置顶、不淡化；hidden/ended 仅本人可恢复；系统不主动再推荐 | 读取逻辑 + 状态机 |
| S8 | 屏蔽/举报/预期硬冲突在底线 gate 生效，不可被互补抵消 | 算法 gate + 推荐排除 |
| S9 | 日志/埋点/stats 不含正文、答案、分值 | 代码审查 + 隐私测试 |
| S10 | 画像 `public_tags/public_line` 只来自 explainable 维度 | 摘要生成器 |

## 12. 示例数据片段

```jsonc
// match_consents（双方均已同意；effective_since = 2026-12-20T10:00:00Z）
[
  { "conversation_id": "c_1", "user_id": "u_a", "status": "granted", "granted_at": "2026-12-19T08:00:00Z", "revoked_at": null },
  { "conversation_id": "c_1", "user_id": "u_b", "status": "granted", "granted_at": "2026-12-20T10:00:00Z", "revoked_at": null }
]
```

```jsonc
// conversation_daily_features：conversation=c_1, feature_date=2026-12-21
{
  "status": "extracted",
  "consent_epoch_started_at": "2026-12-20T10:00:00Z",
  "message_seq_from": 12, "message_seq_to": 19, "message_count": 8,
  "behavior": { "balance": 0.5, "reply_rate": 0.86, "median_reply_latency_sec": 240, "question_count": 3, "active_users": 2 },
  "behavior_score": 0.72,
  "extraction": {
    "observations": [
      { "dimension_key": "values.growth", "value": 0.62, "confidence": 0.84,
        "evidence_message_ids": ["m_12", "m_15"], "kind": "stated_value" }
    ],
    "conversation_state": { "engagement": 0.71, "emotional_tone": 0.15, "conflict_risk": 0.05 },
    "topics": ["阅读", "周末安排"]
  },
  "quality_score": 0.68,
  "model_version": "deepseek-chat-2026-xx", "prompt_version": "extract-v1"
}
```

```jsonc
// conversation_dynamics（撤回后冻结）
{
  "conversation_id": "c_1",
  "computed_for_date": "2026-12-25",
  "window_start_date": "2026-12-18", "window_end_date": "2026-12-24",
  "presence": 0.61, "opacity": 0.688, "order_key": 0.61,
  "a7": 0.54, "l7": 0.66,
  "inputs": { "recency_score": 0.8, "mutual_score": 1.0, "silent_days": 1, "grace_applied": false, "params_version": "presence-v1" },
  "is_frozen": true, "frozen_at": "2026-12-25T06:12:00Z"
}
```

```jsonc
// profile_observations（一条聊天证据 + 一条低置信度影子证据）
[
  { "user_id": "u_a", "dimension_key": "values.growth", "value": 0.62, "kind": "stated_value",
    "confidence": 0.84, "observed_on": "2026-12-21", "source_kind": "chat",
    "conversation_id": "c_1", "evidence_message_ids": ["m_12", "m_15"],
    "feature_id": "f_1", "active": true },
  { "user_id": "u_a", "dimension_key": "traits.ne", "value": 0.55, "kind": "inferred_signal",
    "confidence": 0.42, "observed_on": "2026-12-21", "source_kind": "chat",
    "conversation_id": "c_1", "evidence_message_ids": ["m_14"],
    "feature_id": "f_1", "active": false }
]
```

## 13. 48h 不做 / 未决点 / 与其他文档的衔接

**不做**
- pgvector / embedding / Redis / 多实例 pub-sub；`profile_embeddings` 表不建（P1）。
- 硬删除、账号注销、保留期清理、原始消息导出/删除；撤回后「隔离/删除派生」（另行立项）。
- 好友解除、拒绝好友请求、取消好友请求。
- 举报审核后台/处理流；屏蔽解除（`DELETE /blocks`）；`block` 是否禁止消息发送（未决，见下）。
- 问题树分支/聚类/生长/迁移；标签版本迁移。
- 在线学习、排序学习、推荐疲劳模型（只落 `recommendation_impressions` 特征快照）。

**未决点（不阻塞，按建议默认）**
1. **首次双方同意前已发的旧消息**是否补算：本契约默认**不补算**（统一 `created_at >= effective_since`）。若产品改为补算，只影响首次 epoch 的 `effective_since` 定义与 `conversation_daily_features` 计算；需产品确认后再改。
2. **block 是否禁止消息发送 / 是否隐藏被屏蔽方会话入口**：plan 6.10 留了括号（「或按产品策略隐藏入口，需确认」）；48h 默认仅：退出推荐池 + 底线 gate + 不通知对方 + 保留会话与消息。屏蔽与匹配同意相互独立。
3. **结算时刻/时区/窗口**：默认 04:00 Asia/Shanghai、`T-7~T-1`，均可配置；schema 用 `feature_date` 自然日 + `T-7~T-1` 约束。
4. **透明度/存在感地板、默认值与宽限期**：默认 presence floor 0.15、opacity floor 0.2、宽限 2–3 天；**无 dynamics 行的默认 `presence=0.50, opacity=1.0, state=default`；宽限期（行存在时）`presence ≥ 0.60` 由算法保证**；DB 只强制 `> 0`，具体常数由算法参数与 `algo_version` 化。
5. **`order_key` 的 tie-breaker**：默认 presence 降序 + `conversation_id`；算法可加最近互动时间；只要不暴露内部值即可。
6. **`profile_observations.active=false` 影子证据是否落库**：schema 支持；算法可只保留高置信度（或保留影子用于离线评估），但影子不参与聚合/匹配。
7. **关系预期硬冲突的精确规则**：`friend_only` vs `romance_only` 明确冲突；其余组合由算法 gate 定义（数据模型只保证 `hard_constraint` 派生正确）。
8. **`friend_requests` 列表接口**：48h 增加 `GET /friend-requests` 供聊天页显示「对方请求加好友」；若不做，WS 的 `conversation.updated` 事件里带 `friend_request_id` 也可。OpenAPI 已定义，可实现为可选。
9. **管理员鉴权方式**：默认 `X-Admin-Token`（env 注入、常量时间比较、仅内网），不做 DB 角色；若后续要管理员账号，另加 `users.role` 或独立表。

**与其它文档的衔接**
- API 契约：[`../api/openapi.yaml`](../api/openapi.yaml)；行为/鉴权/WS/幂等/禁出字段：[`../api/contract-notes.md`](../api/contract-notes.md)。
- 算法参考实现：`docs/prototype/algorithm/algorithm-spec.md` 与 `prototype/algo_ref/`（`algo-designer`）。本文档为算法约定以下接口面（若算法实现采用不同命名，以算法文档为准并在 API 映射层适配；语义不得变）：
  - `A7`/`L7` → `conversation_dynamics.a7/l7`；`presence/opacity/order_key` → 同名/同义列；`presence` 公式输入 → `inputs` JSONB。
  - 画像聚合形状 → `user_profiles.long_term/short_term/summary`（§4.4）；日特征 → `conversation_daily_features`（§4.8）；证据 → `profile_observations`（§4.4）。
  - 抽取输出 JSON Schema → `conversation_daily_features.extraction`（`observations[]`、`conversation_state`、`topics`）。
  - 理由结构 → `recommendation_impressions.reasons` / API `RecommendationReason {type, label, text}`；话题 → `topic_suggestions.text`。
  - 相近/互补倾向 → `user_matching_preferences.stated_similarity`（0=相近，0.5=中性，1=互补）；算法侧 `stated_preference = 1 - 2*stated_similarity`（+1=相近、-1=互补，`preferences.py`）。
- 前端原型：`docs/prototype/ux/`（`ux-prototyper`）；界面展示字段以 `openapi.yaml` 的公开 DTO 为准。
