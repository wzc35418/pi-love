# pi-love API 契约说明（48h Demo-P0 原型）

> 配套文件：[openapi.yaml](openapi.yaml)（OpenAPI 3.1）、[`../data/data-model.md`](../data/data-model.md)、[`../data/schema.sql`](../data/schema.sql)。
> 依据：`软件设想-整理-v2.md`、`docs/开发计划书-v1.md` 第 2、4、5、6.10、7、8 节。
> 已确认口径：**48h × 2 人 + AI；允许第三方 LLM；撤回匹配同意 = 停止更新（不删除已有派生、不回溯重算），该对话动态冻结；淡化作用在会话列表卡片（排序 + 透明度）。**

本文档补齐 OpenAPI 难以表达的行为约定：鉴权、错误模型、分页、幂等矩阵、公开 DTO 禁出字段、WebSocket 消息包、撤回同意的 API 行为与读取逻辑、管理接口与演示数据、契约测试与校验记录。**字段名以 `openapi.yaml` 为准；行为以本文档 + data-model §6 为准。**

---

## 1. 通用约定

| 项 | 约定 |
| --- | --- |
| Base URL | 本地 `http://localhost:8000`；WebSocket `ws://localhost:8000/ws/chat`（生产 `https`/`wss`） |
| 内容类型 | 请求 `application/json`；成功响应 `application/json`（204 无 body）；错误统一 `application/problem+json`（RFC 9457 扩展） |
| 时间 | ISO-8601 UTC（`2026-12-26T10:00:00Z`）；业务日期 `YYYY-MM-DD` 按 **Asia/Shanghai** 自然日 |
| 逻辑日期 `logical_date` | 演示时间旅行下的「今天」：影响推荐业务日、结算默认 `day`、宽限期/recency 计算、`analytics_events.logical_date`；无时间旅行时 = 真实日期 |
| ID | UUID（string, format uuid）；对外只用 UUID，不暴露自增 ID（`analytics_events`/`consent_events` 的自增主键不对外） |
| 请求追踪 | 每个响应带 `X-Request-Id`；错误体 `request_id` 同值；服务端日志用同一 ID（不记录消息正文） |
| 版本 | 路径不带版本号（48h 单版本）；`info.version=1.1.1-prototype`（task-5 对齐修订 + task-8 收尾对齐）；破坏性改动需更新本文档与 `algorithm_version`/`algo_version` |
| 字符集 | UTF-8；消息正文 1–4000 字符（按 Unicode 字符计，纯文本，不做 markdown 渲染） |
| 时区/结算 | 默认每日 04:00 Asia/Shanghai；结算日 `T` 的窗口为 `T-7 ~ T-1`（可配置；48h 固定默认值） |

**不变量（API 层也必须成立）**：公开响应不得出现任何匹配相关数值/百分比/排名权重/问卷答案/内部置信度；推送/错误/日志同样；`GET /profile/me`、`GET /me`、`GET /recommendations*`、`GET /conversations*`、`GET /conversations/{id}/topics` 的 schema 均 `additionalProperties: false`，防止内部字段意外泄漏。

---

## 2. 鉴权与授权

### 2.1 用户认证（Bearer）

- **access token**：JWT（HS256 或 RS256，密钥走 env），默认 15 分钟；claims：`sub=user_id`、`sid=session_id`、`exp`、`iat`、`jti`。`Authorization: Bearer <access_token>`。
- **refresh token**：不透明随机串（≥256-bit），只把哈希存 `sessions.refresh_token_hash`；默认 30 天。`POST /auth/refresh` 轮换：旧会话 `revoked_at=now()`、`replaced_by_session_id=新会话`；旧 refresh 再用 → 401 `invalid_refresh_token`。
- **密码**：Argon2id 哈希；不做明文/可逆存储；`POST /auth/login` 失败统一 401 `invalid_credentials`（不区分账号是否存在）。
- **登出**：`POST /auth/logout`（Bearer + body `refresh_token`）→ 撤销该会话，204；access token 未到期仍有效（≤15 分钟），48h 接受。
- **注册**：`POST /auth/register` → 201 TokenPair；邮箱小写唯一，重复 409 `email_already_registered`（若产品要求不泄露邮箱存在性可改为 200 通用失败，48h 不做）。

### 2.2 WebSocket 票据

- `POST /auth/ws-ticket`（Bearer）→ `{ticket, expires_in:60, expires_at}`。
- 握手：`GET /ws/chat?ticket=...`（Upgrade）。服务端按 `sessions.ws_ticket_hash` 查找、校验未过期、`ws_ticket_used_at IS NULL`、会话未撤销；成功则一次性置 `ws_ticket_used_at=now()`，否则 401 拒绝升级。
- 浏览器 WebSocket 不能带 `Authorization` 头，因此不使用 Bearer；票据绑定 `session_id`，登出/刷新轮换后失效。票据不写日志明文。

### 2.3 管理接口

- `X-Admin-Token: <ADMIN_API_TOKEN>`（env 注入；不落库、不进仓库、不进前端；常量时间比较）。缺失/错误 → 401 `admin_token_invalid`。
- 生产环境必须关闭或限制在内网；`ALLOW_TIME_TRAVEL=true` 才允许 `/admin/time-travel`（否则 403 `demo_time_travel_disabled`）。48h 管理员可由种子账号登录后进入 `/admin` 页，但接口仍校验 `X-Admin-Token`（由 Admin 页/脚本注入；不要把它发给浏览器以外的不可信方）。

### 2.4 授权矩阵

| 资源/操作 | 规则 | 失败 |
| --- | --- | --- |
| 任何 `/me*`、`/profile/me`、`/questions*`、`/recommendations*`、`/conversations*`、`/friend-requests*`、`/contacts`、`/blocks`、`/reports` | 必须登录（Bearer） | 401 `unauthenticated` |
| 会话相关（`/conversations/{id}*`） | 当前用户必须是 `conversation_participants` 之一 | **404 `conversation_not_found`**（不泄露对象存在性；不区分「不存在」与「非参与者」） |
| 好友请求 accept | 当前用户必须是该会话参与者且**不是发起人** | 非参与者/不存在 404 `friend_request_not_found`；发起人 409 `cannot_accept_own_request` |
| 屏蔽/举报 | `target_user_id` 存在且 ≠ 自己 | 自己 → 422 `self_action_not_allowed`；重复屏蔽幂等 |
| `POST /conversations` | 目标存在且 ≠ 自己；任一方向无 active block | 自己 → 422 `self_action_not_allowed`；被屏蔽 → 403 `blocked_relationship`；目标不存在 → 404 `not_found` |
| 推荐详情 | 候选在当前业务日推荐批次中 | 404 `recommendation_not_found` |
| 管理接口 | `X-Admin-Token` | 401 `admin_token_invalid` |
| 已认证但禁止的操作（通用） | — | 403 `forbidden`（若出现，不用于会话对象级鉴权——统一用 404 掩盖） |

> **设计原则**：对象级越权（BOLA/IDOR）一律 404 掩盖；403 只用于「确实知道对象、但动作被业务禁止」（如被屏蔽关系新开会话、时间旅行关闭）。`GET /conversations/{id}`、`messages`、`topics`、`match-consent`、`hide/end/restore`、`friend-request` 均按「非参与者 → 404」处理。

---

## 3. 错误模型

所有 4xx/5xx 返回 `application/problem+json`（RFC 9457 扩展）：

```json
{
  "type": "about:blank",
  "title": "Conflict",
  "status": 409,
  "detail": "请求与当前状态冲突",
  "instance": null,
  "code": "answer_already_recorded",
  "request_id": "req_01HX...",
  "errors": [{"pointer": "/answers/0/question_id", "message": "must be a valid uuid", "code": "format_error"}]
}
```

- 必填：`type`、`title`、`status`、`code`、`request_id`；`detail`/`instance`/`errors` 可选；`errors[]` 用于 422 的字段级明细。
- 客户端按 `code` 分支，不要把 `detail` 当协议；`detail` 面向人（温和、不惩罚、不猎奇；不暴露内部/他人隐私）。
- `X-Request-Id` 响应头与 `request_id` 一致；日志可用它排障（不落消息正文/答案）。

### 3.1 错误码表

| HTTP | `code` | 出现场景 |
| --- | --- | --- |
| 401 | `unauthenticated` | 缺/过期/无效 access token、WS 票据无效 |
| 401 | `invalid_credentials` | 登录邮箱或密码错误（统一，不区分） |
| 401 | `invalid_refresh_token` | refresh 不存在/已轮换/已撤销/过期 |
| 401 | `admin_token_invalid` | 管理接口缺/错 `X-Admin-Token` |
| 403 | `forbidden` | 通用禁止 |
| 403 | `blocked_relationship` | 任一方向 active block，不能新开会话 |
| 403 | `demo_time_travel_disabled` | 环境未开启 `ALLOW_TIME_TRAVEL` 调用时间旅行 |
| 404 | `not_found` | 通用资源不存在（如目标用户不存在） |
| 404 | `conversation_not_found` | 会话不存在或当前用户非参与者 |
| 404 | `friend_request_not_found` | 好友请求不存在或当前用户非参与者 |
| 404 | `recommendation_not_found` | 候选不在当前业务日推荐批次 |
| 409 | `conflict` | 通用冲突（如并发状态冲突） |
| 409 | `email_already_registered` | 注册邮箱已存在 |
| 409 | `answer_already_recorded` | 同一题再次提交且回答内容不同（答案不可编辑） |
| 409 | `message_id_reused` | 同一 `client_message_id` 但 `body` 不同 |
| 409 | `invalid_state_transition` | 状态机不允许（如 `ended` 上 hide） |
| 409 | `cannot_accept_own_request` | 发起人确认自己的好友请求 |
| 409 | `settlement_already_running` | 同日结算任务正在运行 |
| 422 | `validation_error` | 请求 schema 校验失败（含 `errors[]`） |
| 422 | `self_action_not_allowed` | 对自己发起会话/屏蔽/举报/加好友等 |
| 429 | `rate_limited` | 预留：频率限制（P2；48h 可不实现） |
| 500 | `internal_error` | 未预期异常（不返回堆栈/内部细节） |

> FastAPI 默认 422 体是 `{detail:[...]}`；实现时注册 `RequestValidationError` 处理器改为本 Problem 模型（映射到 `errors[].pointer/message/code`），或在网关层转换。否则契约不一致。

---

## 4. 分页与排序

### 4.1 一般列表（会话列表、管理任务列表）

- `limit`（默认 20，1–100）+ `cursor`（不透明 base64url；上一页 `page.next_cursor`）。
- 响应：`{items:[...], page:{limit,next_cursor,has_more}}`；`next_cursor=null` 表示没有下一页。
- 排序：会话列表按展示规则（见 §4.3）；`GET /admin/jobs` 按 `started_at DESC, id DESC`。
- `cursor` 非法/过期 → 422 `validation_error`（不要静默忽略）。

### 4.2 消息（seq 游标；不用 offset）

- `GET /conversations/{id}/messages?before_seq=&after_seq=&limit=`（limit 默认 50，1–200）。
- 始终返回 **`seq` 升序** 的 `items`；`page.newest_seq` / `page.oldest_seq` 为本页边界（空页为 null）；`has_more` 表示该请求方向还有更多。
- `before_seq`：加载更早历史（`seq < before_seq`，取最近的 limit 条再升序）；`after_seq`：断线补拉（`seq > after_seq`，取最早的 limit 条再升序）；两者互斥（同时给 → 422）；都不给 → 最新 limit 条。
- 会话列表的 `last_message` 仅用于预览，不替代消息分页。

### 4.3 会话列表展示顺序（`order` 的计算，不落库）

1. 当前用户 `conversation_participants.state` 过滤（`state=active|hidden|ended|all`，默认 `active`）；
2. 好友置顶：`friend_links.status='friends'` → `pinned=true, is_friend=true, friend_state=friends, dynamics.state=friend, dynamics.presence=1, dynamics.opacity=1`；
3. 其余按 `conversation_dynamics.order_key`（48h = `presence`）降序；**没有 dynamics 行（未同意/未结算/未进入匹配）统一用默认 `presence=0.50, opacity=1.0, state=default` 参与排序**（不再用 `1.0` 排最前）；宽限期由算法保证——当 `conversation_dynamics` 行存在且处于宽限期时 `presence ≥ 0.60`（`inputs.grace_applied=true`）。默认 `0.50` 可按 need 调整（仅改读取侧默认值，不改「无行」判定与表结构），不得把未进入匹配的会话默认写成 1.0；
4. **平局次级键统一为：最新消息时间降序 → `conversation_id` 升序**（无消息的会话视为最旧；最新消息日写入 `dynamics.inputs.last_message_day` 供审计；与算法 `dto.py` 与原型一致；48h 不再按「仅 conversation_id」或其他可配置键）；
5. `hidden`/`ended` 只在过滤 `hidden`、`ended`、`all` 时返回，且无论 presence 多低都不会自动从列表中消失（除非用户主动 hide/end；**好友会话恒为 active，不可 hide/end**）。

### 4.4 推荐列表

- 每次 `GET /recommendations` 取「当前业务日最新批次」；`refresh=true` 生成新批次（新 `batch_id`、新曝光记录）。
- 列表不是无限滚动：单次最多约 12 个候选（由算法按用户画像置信度收窄，4–12 个）；不分页。`GET /recommendations/{candidate_id}` 只查当前批次。

---

## 5. 幂等矩阵

> 48h 不引入独立 `Idempotency-Key` 存储；除下方注明外，所有变更端点均以**自然键 + 唯一约束 + 状态机**保证「重复请求不产生额外效果」。所有 PUT/DELETE/幂等 POST 重试都安全。

| 端点 | 幂等键/依据 | 重复请求行为 | 失败情况 |
| --- | --- | --- | --- |
| `POST /auth/register` | `auth_credentials.email` 唯一 | 409 `email_already_registered`（不视为成功重放） | 409 |
| `POST /questions/answers` | `(user_id, question_node_id)` 唯一；回答不可变 | 相同结构化回答：200 `already_recorded`；不同回答：409 `answer_already_recorded` | 409 |
| `POST /conversations` | `(user_min, user_max)` 唯一 | 已存在：200 `created=false` | 403/422 |
| `PUT /conversations/{id}/match-consent` | 状态机；`granted` 时不再刷新 `granted_at` | 已 granted：200 不变，不追加事件、不改变 `effective_since` | 404 |
| `DELETE /conversations/{id}/match-consent` | 状态机；仅 `granted→revoked` 生效一次 | 已 revoked 或 none：200 当前状态，不追加事件、不重复冻结 | 404 |
| `POST /conversations/{id}/messages` | `(conversation_id, sender_user_id, client_message_id)` 唯一 | 同正文：200 `deduplicated=true` 返回原消息；不同正文：409 `message_id_reused` | 409/422 |
| WS `message.send` | 同上 | 返回/广播已存在的消息（客户端按 `message.id`/`client_message_id` 对账） | error 帧 `message_id_reused` |
| `POST /conversations/{id}/friend-request` | `friend_links.conversation_id` 唯一 + 状态 | 自己已 pending：200 同一请求；对方已 pending：200 直接 friends；已 friends：200 | 404 |
| `POST /friend-requests/{id}/accept` | `friend_links.status` | 已 friends 且当前用户是确认人：200；发起人：409 | 409/404 |
| `POST /conversations/{id}/hide` | `conversation_participants.state` | 已 hidden：200 `changed=false`；`active→hidden` 才写事件 | 409（ended 或**好友** `invalid_state_transition`） |
| `POST /conversations/{id}/end` | 同上 | 已 ended：200 `changed=false`；`active/hidden→ended` 才写事件 | 409（**好友** `invalid_state_transition`） |
| `POST /conversations/{id}/restore` | 同上 | 已 active（含好友）：200 `changed=false`；`hidden/ended→active` 才写事件 | — |
| `POST /blocks` | `per-actor active block` 部分唯一 + `client_event_id` | 已有 active block 或相同 `client_event_id`：200 返回原事件 | 422 |
| `POST /reports` | `(actor, client_event_id)` 唯一（若带） | 相同 `client_event_id`：200 返回原事件；否则每次新建举报 | 422 |
| `PUT /me/relationship-expectation` | 单行 upsert | 200 相同值 | 422 |
| `PUT /me/matching-preference` | 单行 upsert（`user_matching_preferences.user_id`） | 200 相同值（不改变 `updated_at` 语义按实现；重复写幂等） | 422（越界/非数字） |
| `POST /admin/seed` | 确定性邮箱/自然键 + `job_runs` | 已 seed：200 `already_seeded=true`，不重复建 | 401/422 |
| `POST /admin/jobs/settlement` | `job_runs_one_success_per_day_uq` + advisory lock + 幂等键 | 同日已 succeeded：200 `idempotent_replay=true`（不重算）；`running`：409；`failed/partial`：新 attempt 重试（已 `extracted` 的日特征不重算） | 409 |
| `POST /admin/time-travel` | 单行设置（`app_settings.demo_time_travel`） | 200 相同值幂等 | 403/422 |
| `POST /auth/refresh` | 会话轮换 | 旧 refresh 再次使用 → 401（安全行为，非幂等重放） | 401 |
| `POST /auth/logout` | 撤销会话 | 204 幂等 | 401 |

**并发**：结算用 `pg_advisory_xact_lock(hashtextextended('settlement:'||day, 0))` 串行化；会话/同意/好友并发由唯一约束 + 行锁保证；消息 `seq` 在会话行锁内分配（`UPDATE conversations SET next_message_seq = next_message_seq + 1 RETURNING next_message_seq`）。

---

## 6. 撤回同意的 API 行为与读取逻辑（精确定义）

> 与 `data-model.md §6` 是同一份语义；这里给出 API 层的行为、示例与读取 SQL。**48h 测试必须覆盖本节 T1–T11。**

### 6.1 API 契约

| 端点 | 语义 | 响应 |
| --- | --- | --- |
| `PUT /conversations/{id}/match-consent` | 当前用户同意该对话用于匹配。已 granted 再 PUT：幂等（不刷新 `granted_at`、不产生新事件、不改变 `effective_since`）。从 none/revoked→granted：写 `granted_at=now()`、清除 `revoked_at`、追加 `consent_events(granted)`；若对方也 granted → `effective=true`、`effective_since=max(双方 granted_at)`。 | 200 `ConsentView` |
| `DELETE /conversations/{id}/match-consent` | 当前用户撤回。仅 `granted→revoked` 生效：写 `revoked_at=now()`（保留 `granted_at`）、追加 `consent_events(revoked)`；**立即冻结该会话动态**（`conversation_dynamics.is_frozen=true, frozen_at=now()`，数值不变）；`effective` 变 false。已 revoked 或 none：200 当前状态（无事件、无副作用）。 | 200 `ConsentView` |

`ConsentView` 字段（与 openapi 一致）：

```json
{
  "conversation_id": "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
  "my_status": "revoked",
  "peer_status": "granted",
  "effective": false,
  "effective_since": null,
  "frozen": true
}
```

- `my_status` / `peer_status` ∈ `none | granted | revoked`（`none` = 库中无行）。
- `effective` = 双方 granted。
- `effective_since` = 仅当 effective 为 true 时给出 `max(双方 granted_at)`，否则 `null`（见 §6.2）。
- `frozen` = `conversation_dynamics.is_frozen`（会话动态是否处于撤回冻结）；从未产生过动态（未双方同意过）时为 false。
- 非参与者一律 404 `conversation_not_found`；当前必须登录。
- **不影响**：普通聊天（发送/读取/WS 推送）、会话可见性（hide/restore/end）、好友确认、话题、屏蔽/举报；**与加好友确认相互独立**。

### 6.2 定义（读取侧唯一入口）

```sql
-- 视图 conversation_consent_status（data-model §4.6 / schema.sql §10）
effective       = 双方 match_consents.status = 'granted'   -- 无行=none
effective_since = CASE WHEN effective THEN GREATEST(low.granted_at, high.granted_at) END
```

- **epoch**：每次从「非 effective」变为 effective（首次双方同意 / 撤回后重新双方同意），`effective_since` 取双方当前 `granted_at` 的较大者。
  - 首次同意：`max(双方首次 grant 时间)`；
  - 撤回后重新同意：撤回方的新 `granted_at` 更大 → `effective_since` 前移（只处理该时刻之后的新消息）；
  - 重复 PUT（已 granted）不刷新 `granted_at` → `effective_since` 不变。
- **合格消息**：`created_at >= effective_since`，且落在结算窗口 `T-7 ~ T-1` 内的 `created_at` 自然日（Asia/Shanghai）。

### 6.3 撤回时到底发生什么（数据侧，必须与实现/测试一致）

当 `DELETE` 触发 `granted→revoked`：

1. `match_consents`：`status='revoked'`, `revoked_at=now()`；`granted_at` 保留；追加 `consent_events('revoked')`。
2. `effective=false`（立刻）。
3. 若 `conversation_dynamics` 行存在：立即 `is_frozen=true, frozen_at=now()`；**`presence`/`opacity`/`order_key` 保持最后一次结算结果不变**（DB 触发器 `match_consents_freeze_dynamics`；守卫触发器禁止在无有效同意时改这些列）。**`is_frozen`/`consent.frozen` 只由撤回（`granted→revoked`）触发**；block / report / hide / end / restore / 好友确认都不会置 frozen，也不改 dynamics 数值。
4. 之后的结算（定时或管理员手动）读取 `effective=false`：
   - 不创建、不更新该会话的 `conversation_daily_features`（含不重试旧的 `partial`）；
   - 不写 `profile_observations`（该会话无新证据）；
   - 不更新 `conversation_dynamics`（`job_runs.stats` 记 `outcome=frozen`；`dynamics_updated=false`、`dynamics_frozen=true`）；
   - **不调用 LLM** 处理该会话的消息。
5. **已有派生保留**：已写入的 `profile_observations`（含 `conversation_id`、`evidence_message_ids`）、`conversation_daily_features`、`user_profiles`、`conversation_dynamics` 不删除、不禁用、不改 `active`、不回溯重算；这些证据继续作为画像依据参与后续匹配。
6. **普通聊天照常**：消息发送/读取/WS 推送不受影响；会话卡片仍显示（按冻结的 presence/opacity 排序与透明度）；隐藏/结束/恢复、好友、安全操作、话题照常可用；只是卡片动态不再更新。
7. 撤回期间的消息保留（48h 不删除/不隔离）；**不用于匹配**。

### 6.4 重新同意（双方再次都 granted）后

1. `effective=true`；`effective_since = max(双方当前 granted_at)`（= 撤回方重新同意的时刻；若双方都撤回后再同意，取较晚者）。
2. 只处理 `created_at >= 新 effective_since` 的新消息：撤回期间的消息**不补算**、不抽取、不计行为。
3. 旧 `conversation_daily_features`：**不重写旧行**——`extracted` 永不重算；旧的 `partial/failed/pending` 行保留原状态、不再按新 epoch 重试/改写（即使其所在日无 `created_at >= 新 effective_since` 的消息，也不改为 `skipped`；不调用 LLM 处理旧消息）；`skipped` 仅用于**新 epoch 下重新计算时确实无合格消息的新日期行**（无旧行；可选表示，参考实现不落行，见 §6.5）。有 `created_at >= 新 effective_since` 的新日期才按新 epoch 计算。
4. 旧 `profile_observations` 不重算、不删除；新证据只来自新 epoch 的合格消息。
5. `conversation_dynamics`：**下一次结算**在 `effective=true` 时更新数值并清除 `is_frozen`；在此之前仍显示冻结的最后结果（`frozen=true`）。
6. API 返回的 `ConsentView.frozen` 在重新同意后、下一次结算前仍为 `true`；结算后为 `false`。

### 6.5 读取逻辑（伪代码 / SQL）

```sql
-- 结算开始时逐会话读取（唯一门控）
SELECT effective, effective_since
  FROM conversation_consent_status
 WHERE conversation_id = :cid;
-- effective = false:
--   有 conversation_dynamics 行 → outcome='frozen'（dynamics_updated=false, dynamics_frozen=true）
--   无 dynamics 行            → outcome='skipped_not_effective'
--   continue（不读 messages、不调用 LLM、不写任何派生）

-- effective = true：对窗口内每个 feature_date 逐日判断
-- 已有行：extracted 跳过（永不覆盖）；partial/failed 仅同一 epoch 内可重试补齐；
--         跨 epoch 的旧 partial/failed/pending 行保留原状态、不重试、不重写为 skipped；skipped 行不再重算
-- 没有行：取合格消息：
SELECT id, sender_user_id, seq, body, created_at
  FROM messages
 WHERE conversation_id = :cid
   AND created_at >= :effective_since
   AND created_at >= (:feature_date::date AT TIME ZONE 'Asia/Shanghai')
   AND created_at <  ((:feature_date::date + 1) AT TIME ZONE 'Asia/Shanghai')
 ORDER BY seq;
-- 0 条 → 可不落行（缺失即沉默，A7 按 0）；可选写 status='skipped', message_count=0；
--        两种表示语义等价，参考实现不落行（算法 spec §7.5）
-- >0 条 → 算行为 + LLM 抽取 → extracted（写观测）/ partial（无抽取、无观测）/ failed（抽取非法、无观测）
```

**为什么统一用 `effective_since`**：首次同意时它保证「双方同意后的消息才进入匹配」（隐私最保守）；撤回/重新同意时它自动满足「只处理新消息、不补算撤回期间」；重复 PUT 不刷新 `granted_at`，因此不会因重试切掉未处理消息。**无需额外的消息游标表**（`feature_date` 幂等 + `effective_since` 过滤）。

### 6.6 示例（curl）

```bash
# A 同意
curl -X PUT "$API/conversations/$CID/match-consent" -H "Authorization: Bearer $TOKEN_A"
# → 200 {"my_status":"granted","peer_status":"none","effective":false,"effective_since":null,"frozen":false,...}

# B 同意
curl -X PUT "$API/conversations/$CID/match-consent" -H "Authorization: Bearer $TOKEN_B"
# → 200 {"my_status":"granted","peer_status":"granted","effective":true,
#        "effective_since":"2026-12-20T10:00:00Z","frozen":false,...}

# 管理员结算（T=2026-12-25）后，A 撤回
curl -X DELETE "$API/conversations/$CID/match-consent" -H "Authorization: Bearer $TOKEN_A"
# → 200 {"my_status":"revoked","peer_status":"granted","effective":false,
#        "effective_since":null,"frozen":true,...}

# 再跑结算：该会话 outcome=frozen，dynamics_updated=false，dynamics_frozen=true，presence/opacity 不变
curl -X POST "$API/admin/jobs/settlement" -H "X-Admin-Token: $ADMIN" \
     -H 'Content-Type: application/json' -d '{"day":"2026-12-25"}'

# 重新同意（A PUT；B 仍是 granted）
curl -X PUT "$API/conversations/$CID/match-consent" -H "Authorization: Bearer $TOKEN_A"
# → 200 {"my_status":"granted","peer_status":"granted","effective":true,
#        "effective_since":"2026-12-25T06:12:00Z","frozen":true,...}
# 注意 frozen 仍 true（等下一次结算）；effective_since 前移到重新同意时刻 → 只处理此刻之后的新消息
```

### 6.7 边界与测试用例（必测）

| # | 场景 | 期望 |
| --- | --- | --- |
| T1 | 仅 A 同意（B none） | `effective=false`；结算 `outcome=skipped_not_effective`；不调用 LLM；不产生 features/observations/dynamics；A 的 `ConsentView.peer_status=none` |
| T2 | A、B 都同意 | `effective=true`；`effective_since=max(granted_at)`；结算处理 `created_at>=effective_since` 的窗口内消息；写日特征/观测/动态 |
| T3 | T2 后 A 撤回，再结算 | `DELETE` 200 `frozen=true`；既有 observations/日特征/画像不删不改；`conversation_dynamics` 数值不变、`is_frozen=true`；结算 `outcome=frozen`、`dynamics_updated=false`；不调用 LLM |
| T4 | T3 后双方重新同意（A PUT；B 已 granted），再结算 | 新 `effective_since=A 新 granted_at`；撤回期间消息不抽取、不计行为；只有新消息进入新 `feature_date`；旧 `extracted` 日不重算；**旧 `partial/failed/pending` 行保留原状态、不重写为 `skipped`、不再重试**；旧观测保留；结算后 `is_frozen=false` |
| T5 | 已 granted 重复 PUT | 200；`granted_at` 不变；不追加 `consent_events`；`effective_since` 不变；不切掉未处理消息 |
| T6 | DELETE 时已 revoked 或 none | 200；不追加事件；不改变冻结/数值 |
| T7 | A 同意后撤回（B 从未同意），之后 A、B 都同意 | 从未 effective → 无冻结、无 dynamics；重新双方同意后 `effective_since=max(新 grants)`；只处理之后新消息 |
| T8 | hide/end/restore（非好友） | 不改变 `match_consents`/`effective`/`frozen`；只影响本人 `state` 与列表可见性；重复操作幂等 |
| T9 | 好友确认 + 好友 hide/end | 不改变 `match_consents`/`effective`；卡片置顶/`opacity=1`、退出推荐池；**好友会话 `hide`/`end` 返回 409 `invalid_state_transition`，`state` 保持 `active`、不追加 safety_events**；`restore` 对好友幂等 200 |
| T10 | block/report | 不改变 `match_consents`（48h 默认）；block 立即让双方退出推荐池；举报独立记录；都不通知对方；会话/消息保留 |
| T11 | 重新同意后的旧日特征 / 沉默日 / 观测（M2） | 跨 epoch 旧 `partial/failed/pending` 保留原状态不重试；`skipped` 仅可能出现在新 epoch 新日期（参考实现不落行）；`partial/failed` 无 `profile_observations`，重试不触发观测清理（append-only 触发器不被调用）；沉默日/无消息日缺失行与可选 `skipped` 行的 A7/L7 口径一致（A7 缺失按 0） |

> **未决点**：首次双方同意**之前**已发的旧消息是否要在首次同意后被补算？本契约统一**不补算**（`created_at >= effective_since`）。理由：隐私最保守、实现统一、避免为「首次」特判；若产品改为补算，只需把首次 epoch 的 `effective_since` 定义为会话创建时间（但会打破统一规则，48h 不建议）。

---

## 7. 公开 DTO 禁出字段（红线）

### 7.1 全局禁用键（任何公开响应 / WS 推送 / 错误 detail / 日志 / 埋点）

`score`、`match_score`、`compatibility`、`fit_score`、`complement_score`、`similarity`、`rank`、`rank_key`、`order_key`、`weight`、`percentage`、`percent`、`match_percent`、`answer`、`answers`、`raw_answer`、`selected_option_keys`、`question_answers`、`confidence`、`profile_confidence`、`a7`、`l7`、`feature_snapshot`、`feature_vector`、`dimension_key(s)`（理由/话题来源维度）、`score_breakdown` 等内部字段。
（`POST /questions/answers` 的**请求**与 `/questions/*` 题面属于问卷提交/题面展示，不在此列；其**答案原文**不得出现在 `/profile/me`、`/me`、推荐、会话等任何公开响应中。）

**允许出现在会话卡片的数值**：仅 `dynamics.presence` 与 `dynamics.opacity`（计划书 5.2 要求会话列表带 presence/opacity 计算结果；只用于排序/透明度，不是匹配分；聊天内消息气泡不变）。无 dynamics 行时默认 `presence=0.50, opacity=1.0, state=default`。

**本人明示倾向 `matching_preference.stated_similarity`（0–1）**：只允许出现在 `GET /me` / `GET/PUT /me/matching-preference`（本人视角）；它是用户自己表达的「相近/互补」偏好，不是匹配分、不是结果、不暴露给他人、不进推荐理由/会话卡片；不得与 `score`/`confidence` 等内部值混淆或合并。

### 7.2 端点 / Schema 对照

| 端点 / Schema | 允许的字段（要点） | 明确禁止 |
| --- | --- | --- |
| `RecommendationItem` | `candidate_id`, `display_name`, `avatar_url`, `profile_summary{public_tags, public_line}` | 任何数值/百分比/权重/置信度/维度取值/答案原文/理由（理由只在详情） |
| `RecommendationsListResponse` | `date`, `generated_at`, `items` | 同上；`batch_id` 可选不返回 |
| `RecommendationReason` | `type`(`common`/`complement`) 区分共同点/互补点；`label` 为**分类展示标签**（「可能的共同点」/「可能的互补点」类，不是维度名）；`text` 为模板句 | 任何数字/百分比、答案原文、敏感维度、对他人定性；48h 不返回维度展示名（如需由展示层另定/另加字段，本 DTO 不加） |
| `RecommendationDetail` | `candidate_id`, `display_name`, `avatar_url`, `profile_summary`, `reasons[]` | 同列表；内部 `feature_snapshot`/分值/置信度/`order_key`/`a7`/`l7` |
| `ProfileSummary` / `ProfileMeResponse` / `MeResponse` | `public_tags`, `public_line`；onboarding 计数；关系预期（`MeResponse` 另含 `matching_preference{stated_similarity, updated_at}`） | 维度原始值、置信度、答案原文、题目原文、匹配数值 |
| `MatchingPreferenceView`（仅 `GET/PUT /me/matching-preference` 与 `MeResponse`） | `stated_similarity`（0–1，0=更想相近/0.5=中性/1=更想互补）、`updated_at` | 对方的倾向；任何匹配分值/置信度；理由/卡片中不得出现 |
| `QuestionNode` / `QuestionsNextResponse` | 题面、选项 `key/label`、题型、顺序、可跳过、进度 | 维度映射、计分规则、`scoring`、分支条件、他人答案 |
| `ConversationCard` / `ConversationListResponse` | `conversation_id`, `peer{id,display_name,avatar_url}`, `state`, `friend_state`, `friend_request_id`, `consent`, `dynamics{presence,opacity,state,computed_for_date}`, `pinned`, `is_friend`, `last_message` | `order_key`、`a7`、`l7`、`inputs`、`algo_version`、匹配数值、问卷答案、画像维度/理由 |
| `ConsentView` | 见 §6.1 | 内部时间戳以外无（`granted_at` 明细不单独给；`effective_since` 可给） |
| `Message` / `MessagePage` | 双方会话内的 `body`、`seq`、`client_message_id`、时间 | 他人会话消息；非参与者不可读 |
| `TopicsResponse` / `TopicSuggestion` | `id`, `position`, `text` | `kind`、`source_dimension_keys`、画像细节、聊天原文引用 |
| `FriendRequestView` / `ContactsResponse` | 请求双方 ID、状态、时间；联系人用户公开信息 | 对方的匹配同意/画像/理由 |
| `SafetyEventView` | 事件元信息（不含 `reason_text`） | 举报正文（仅内部）；内部处理备注 |
| `BlockedListResponse` | 被屏蔽用户的公开信息、屏蔽时间 | 对方是否屏蔽了我 |
| `WsMessageCreated*` / `WsConversationUpdated*` | 与 HTTP 同构的 `Message` / `ConversationCard` | 同 ConversationCard 禁出项 |
| 错误 Problem | `code`/`title`/`detail`（温和）/`errors[]` | 内部异常栈、SQL、聊天原文、答案、分值 |
| Admin `SettlementResponse` / `AdminJob` | 每会话 outcome/计数/冻结标记、totals | 聊天原文、匹配数值、问卷答案 |

**机制**：① 所有公开响应 schema `additionalProperties: false`（OpenAPI 3.1）；② 服务层使用显式 DTO builder（白名单字段），不直接序列化 ORM 对象；③ 契约测试：对 `RecommendationItem`、`RecommendationDetail`、`ConversationCard`、`ConsentView`、`ProfileMeResponse`、`TopicsResponse` 断言键集合与禁用键不在 JSON 中；④ `recommendation_impressions.feature_snapshot`、`conversation_dynamics.a7/l7/order_key/inputs`、`profile_observations` 永不进入公开层。

**`presence`/`opacity` 不是匹配分**：它们由 7 天行为 + 质量 + recency 等计算，用于卡片排序与透明度；`order_key`、`a7`、`l7`、`inputs` 不返回。理由中也不出现这些数值。前端文案不写「匹配度/百分比」，只做排序与透明度。

---

## 8. WebSocket 契约

### 8.1 握手

```
GET /ws/chat?ticket=<one-time-ticket> HTTP/1.1
Upgrade: websocket
```

- 票据：`POST /auth/ws-ticket`（Bearer）→ 60 秒、单次使用；握手时服务端校验 `sessions.ws_ticket_hash`、未过期、未使用、会话未撤销；失败返回 401（升级前 HTTP 响应）。
- 连接成功后服务端立即发送 `hello` 帧（`user_id`、`logical_date`、`server_time`、`heartbeat_interval_seconds`、`max_message_length`）。
- 连接不是「按会话订阅」：一个连接接收当前用户作为参与者的所有会话事件；没有订阅帧。只推送当前用户参与（`conversation_participants`）的会话。
- 心跳：客户端每 25 秒发 `ping`，服务端回 `pong`；空闲 90 秒服务端可断开。浏览器/客户端断线重连需重新申请票据。

### 8.2 帧格式（envelope）

```json
{ "v": 1, "type": "<event>", "ts": "2026-12-26T10:00:00Z", "data": { } }
```

- `v` 固定 `1`；`type` 决定 `data` 结构；服务端帧均带 `ts`（UTC ISO-8601）；客户端帧可省略 `ts`。
- 未知 `type` 或未知字段：客户端应忽略并继续；服务端对非法帧回 `error` 帧（`validation_error`）而不是断连（连续非法可断开）。

### 8.3 客户端 → 服务端

| `type` | `data` | 说明 |
| --- | --- | --- |
| `message.send` | `{conversation_id, client_message_id, body}` | 发送消息；`client_message_id` 必填（幂等键）；`body` 1–4000 字符 |
| `ping` | `{}` 或省略 | 心跳 |

示例：

```json
{"v":1,"type":"message.send","data":{"conversation_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","client_message_id":"10000000-0000-4000-8000-000000000001","body":"你好，看到你也喜欢户外"}}
```

### 8.4 服务端 → 客户端

| `type` | `data` | 触发 |
| --- | --- | --- |
| `hello` | `{user_id, logical_date, server_time, heartbeat_interval_seconds, max_message_length}` | 握手成功后的第一帧 |
| `message.created` | `{message: Message}` | 新消息已落库（先写库后广播）并推送给双方在线连接；发送方按 `message.id` / `client_message_id` 对账 |
| `conversation.updated` | `{conversation_id, reason, conversation: ConversationCard}` | 会话状态变化：`consent_changed`（任一方同意/撤回）、`friend_changed`（请求/确认/双方点击）、`visibility_changed`（hide/end/restore）、`dynamics_updated`（结算更新动态；48h MAY 在结算后推送，未推送时客户端在管理端结算/时间旅行后刷新列表） |
| `pong` | `{server_time}` | 回应 `ping` |
| `error` | `{code, message, request_id?, client_message_id?, conversation_id?}` | 帧级错误（`code` 与 Problem 同枚举：`conversation_not_found`、`validation_error`、`message_id_reused`、`blocked_relationship`、`rate_limited` 等） |

示例：

```json
{"v":1,"type":"hello","ts":"2026-12-26T10:00:00Z","data":{"user_id":"11111111-1111-4111-8111-111111111111","logical_date":"2026-12-26","server_time":"2026-12-26T10:00:00Z","heartbeat_interval_seconds":25,"max_message_length":4000}}
```

```json
{"v":1,"type":"message.created","ts":"2026-12-26T10:00:02Z","data":{"message":{"id":"ffffffff-ffff-4fff-8fff-ffffffffffff","conversation_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","sender_user_id":"11111111-1111-4111-8111-111111111111","seq":7,"body":"你好，看到你也喜欢户外","client_message_id":"10000000-0000-4000-8000-000000000001","created_at":"2026-12-26T10:00:02Z"}}}
```

```json
{"v":1,"type":"conversation.updated","ts":"2026-12-26T10:05:00Z","data":{"conversation_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","reason":"consent_changed","conversation":{"conversation_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","peer":{"id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","display_name":"小B","avatar_url":null},"state":"active","friend_state":"none","friend_request_id":null,"consent":{"conversation_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","my_status":"revoked","peer_status":"granted","effective":false,"effective_since":null,"frozen":true},"dynamics":{"presence":0.61,"opacity":0.688,"state":"frozen","computed_for_date":"2026-12-24"},"pinned":false,"is_friend":false,"last_message":{"sender_user_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","body_preview":"好呀，明天聊","seq":8,"created_at":"2026-12-24T20:10:00Z"}}}}
```

```json
{"v":1,"type":"error","ts":"2026-12-26T10:00:03Z","data":{"code":"message_id_reused","message":"同一 client_message_id 的消息正文不一致","request_id":null,"client_message_id":"10000000-0000-4000-8000-000000000001","conversation_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc"}}
```

### 8.5 顺序、可靠性与补拉

1. **先落库后推送**：消息在事务内分配 `seq` 并插入 `messages`，提交后才广播 `message.created`；数据库是唯一事实源。
2. 推送语义是**至多一次**的实时通知（单实例内存连接表；48h 无 Redis/多实例）；客户端没收到不能假定消息没发成功。
3. 发送方对账：用 `client_message_id` 匹配；未收到 `message.created` 可重发 `message.send`（幂等）或 `POST /conversations/{id}/messages`；收到重复的 `message.created` 按 `message.id` 去重。
4. 断线重连：`GET /conversations/{id}/messages?after_seq={last_seen_seq}&limit=200` 补拉（可能需多页直到 `has_more=false`），再恢复 WS；会话列表/详情用 `GET /conversations` / `GET /conversations/{id}` 刷新。
5. 同一连接内事件按服务端产生顺序发送；不保证不同连接间严格顺序，但 `message.seq` 提供会话内全序。
6. `message.send` 的权限/校验与 REST 完全一致：非参与者 → `error{code: conversation_not_found}`；正文越界 → `validation_error`；重复 `client_message_id` 不同正文 → `message_id_reused`；撤回同意**不影响**发送。

### 8.6 限制与未实现

- 48h 不做已读回执、正在输入、在线状态、消息编辑/删除、附件；不推送未读计数。
- 单连接限流（如 10 条/秒）与全局频率限制列为 P2；触发时用 `error{code: rate_limited}`。
- 多实例广播（Redis pub/sub）为 P1；单机够用。

---

## 9. 其他行为约定

### 9.1 可见性（hide / end / restore）

- 只改当前用户的 `conversation_participants.state`；不影响对方、不撤回匹配同意、不停止画像/动态更新、不删除消息。
- 状态转换见 data-model §5.1；重复操作幂等（`changed=false`，不重复写 `safety_events`）。
- `ended` 调 `hide` → 409 `invalid_state_transition`；其余按表。
- **好友会话不可隐藏 / 结束（M1，方案 A）**：`friend_links.status='friends'` 时，`POST /conversations/{id}/hide` 与 `POST /conversations/{id}/end` 返回 **409 `invalid_state_transition`**；`conversation_participants.state` 保持 `active`，不写 hide/end 事件、不改任何可见性；`restore` 对好友自然幂等 200（不会把好友置为 hidden/ended）。好友会话永久保留在 active（好友置顶）列表；不进入 hidden/ended 历史过滤。
- 恢复仅本人可做；恢复不把对方放回推荐池；不发通知；系统永不自动恢复/自动隐藏/自动结束/自动删除。
- 读取：`GET /conversations?state=active`（默认）不含 hidden/ended；`state=hidden|ended|all` 用于历史页/聚合视图。

### 9.2 屏蔽（block）与举报（report）

- **block**：立即生效（`active_blocks` 视图）：双方互不进推荐池（推荐列表生成时排除）；作为底线 gate 输入；不通知对方；不删除会话/消息；不改变匹配同意/好友/可见性；**不改变 `conversation_dynamics`，也不得把 `consent.frozen` 置为 true（`consent.frozen` 只由撤回 `granted→revoked` 触发）**；历史会话仍可打开；48h **不解除屏蔽**、**不禁止消息发送**、不自动隐藏入口（未决，见 §15）。
- **report**：独立 `safety_events` 记录（不自动等于 block）；不通知对方；不删除消息；可带 `conversation_id`；`reason_code` 枚举见 openapi；`reason_text` 不对外返回；P1 再做审核流。
- 幂等：重复 block 返回既有 active 事件；带 `client_event_id` 的重复 block/report 返回原事件。
- 屏蔽/举报与「匹配同意」是独立维度：一个用户可以在撤回匹配同意后屏蔽对方，也可以屏蔽但保留聊天。block/report 既不撤回同意，也不冻结会话动态。

### 9.3 好友（friend request / accept / contacts）

- 双向确认：A 发起 `pending` → B 确认 `friends`；若 B 在 A 的 `pending` 上也点「加好友」（`POST friend-request`），直接视为确认成为 `friends`。
- `POST /friend-requests/{id}/accept` 只能由非发起人调用；发起人调用 409 `cannot_accept_own_request`；已是 friends 且当前是确认人 → 200 幂等。
- 好友生效：`friend_links.status='friends'`；通讯录（`GET /contacts`）生效；会话卡片置顶、`opacity=1`、不参与淡化、`dynamics.state=friend`；双方退出推荐池。**不改变**匹配同意与 `conversation_participants.state`。
- **好友会话不可隐藏 / 结束（M1）**：`POST /conversations/{id}/hide`、`/end` 对好友返回 409 `invalid_state_transition`，`conversation_participants.state` 保持 `active`（不写事件）；`restore` 对好友幂等 200。好友会话不受 hidden/ended 过滤影响。
- **好友不改变匹配同意**：`friend_links` 与 `match_consents` 相互独立。只要双方 `effective=true`，好友会话**仍参与每日抽取/结算**（画像、短期状态、动态照常更新；`outcome` 仍为 `processed` / `skipped_no_messages` 等）；未同意则照常 `skipped_not_effective`。卡片置顶/不淡化只是展示覆盖（`dynamics.state=friend`、`opacity=1`），不写回 dynamics 数值；结算 outcome **不新增 `skipped_friend`**。
- **好友会话的日特征/沉默日（M2）**：与普通会话同一套规则——沉默日 / 同意前 / 撤回期间无消息日**可不落 `conversation_daily_features` 行**（缺失即沉默，A7 按 0；`status='skipped'` 仅可选表示，两者语义等价；算法参考实现采用不落行）；`partial/failed` 行不写观测；跨 epoch 旧行保留原状态、不重试、不重写为 `skipped`。详见 data-model §4.8/§4.16/§7 与 §6.4。
- 48h 无解除好友、无拒绝/取消请求。
- 发现待确认请求：`GET /friend-requests?direction=incoming|outgoing|all`；同时通过 `conversation.updated(reason=friend_changed)` 实时通知。

### 9.4 关系预期

- `GET/PUT /me/relationship-expectation`；`mode ∈ open|friend_only|romance_only`；`hard_constraint = mode != open`。
- 仅明确选择的 `friend_only`/`romance_only` 作为硬条件进入底线 gate；`open` 只作参考。
- 硬冲突（如 A=friend_only 且 B=romance_only）不可匹配，互补不能抵消；`open` 与任何模式兼容。
- 不进入画像/理由；只对本人返回；不暴露对方预期。

### 9.5 问题与画像

- 首轮 8–12 题、可跳过、不可重答、不可编辑；`POST /questions/answers` 支持批量；提交后该用户对应维度初始证据由服务端写入（响应不返回数值）。
- **题型与取值**：`QuestionNode.question_type ∈ single_choice | multi_choice | likert | slider | ranking | open_text`；`likert` 题用 `likert_value`（**1–7**，离散量表）；`slider` 题用 `slider_value`（**0–1**，连续滑块）；两者可并存、按题目类型填写对应字段（服务端校验）。算法 spec 的 Q03/Q04/Q05/Q09/Q10 使用 `slider`。`answer` 级字段只出现在 `/questions/answers` 请求与问卷 schema，不进入任何其他公开响应。
- 跳过：记 `question_answers(is_skipped=true)`，该维度 `confidence=0`，不参与打分；不阻塞推荐。
- 无任何编辑画像/标签/答案的端点；用户不能手改摘要。`GET /profile/me` 只读。
- 摘要 `public_tags`/`public_line` 只来自 `explainable` 且非敏感维度；不含类型判定/分数/答案。

### 9.6 话题

- `GET /conversations/{id}/topics` 首次自动生成 2–3 条；之后返回同一批；48h 不做手动换一批（P1）。
- 内容约束：不暴露画像细节、不引用聊天原文、不提匹配/算法判断、不涉及敏感维度；模板优先，LLM 只可选润色；不满足约束时不生成该条。
- 非参与者 404；不要求双方同意匹配（未同意也可有话题，话题只用于聊天破冰）。

### 9.7 推荐

- `GET /recommendations`：当前业务日批次；`refresh=true` 重新生成；最多约 12 个；无分页；无理由（理由只在详情）。
- 排除：自己、好友、已有会话、hidden/ended（对彼此）、active block 任一方向、关系预期硬冲突、底线 gate 不通过、已退出推荐池的。
- `GET /recommendations/{candidate_id}`：仅当前批次；理由 1–2 条 common + 0–1 条 complement；无证据时 `reasons=[]`；不写新的曝光名次（只记 `recommendation_detail_viewed` 埋点）。
- 前端的「进入私聊」调用 `POST /conversations {target_user_id: candidate_id}`；可在推荐详情或列表直接开聊（无需对方同意）。

### 9.8 明示的相近/互补倾向（matching preference）

- 端点：`GET /me` 返回 `matching_preference{stated_similarity, updated_at}`（默认 `stated_similarity=0.5, updated_at=null`）；`GET /me/matching-preference` 读取；`PUT /me/matching-preference` body `{stated_similarity}`（number，0–1）设置（单行 upsert，幂等；越界 → 422 `validation_error`）。
- 语义：`stated_similarity = 0` 表示**更想认识相近的人**；`0.5` **中性（默认）**；`1` 表示**更想认识互补的人**。它是用户明示的偏好，**不是**匹配结果/分数。
- 与算法对齐：内部 `stated_preference = 1 - 2 * stated_similarity`（`+1` 更想相近、`-1` 更想互补），保留 `stated_preference ∈ [-1,1]`；`preferences.py` 使用 `stated_similarity` 入参与该映射，作为排序/探索权重的参考先验。
- 边界：只作参考与探索先验；**不作为硬门控/底线 gate**，不进入画像维度/观测/聚合，不改变匹配同意/关系预期，不影响好友/屏蔽/可见性；**不暴露给他人**、不出现在推荐理由/会话卡片/话题；与 `relationship-expectation`（关系目标，可为硬条件）是两组独立偏好。
- 埋点：`matching_preference_updated`（可选；`properties` 仅记录新值是否变化，不记录其他敏感信息）。

---

## 10. 管理接口（演示用）

### 10.1 鉴权与开关

- 所有 `/admin/*` 需要 `X-Admin-Token`（env `ADMIN_API_TOKEN`；常量时间比较）；缺失/错误 401 `admin_token_invalid`。
- 仅演示/内网环境启用；生产应移除路由或网关拦截。
- `ALLOW_TIME_TRAVEL=true` 才允许 `/admin/time-travel`，否则 403 `demo_time_travel_disabled`。
- **不把密钥写进仓库/前端**；`.env` 由部署/本地生成；管理页通过输入框让演示者填 token（不持久化到 localStorage 以外，或仅 sessionStorage）。

### 10.2 `POST /admin/seed`（幂等）

- 请求：`{scenario?: "demo", include_history?: true}`（默认 `demo`, `true`）。
- 生成内容（默认场景，具体数据由 seed 脚本/算法种子定稿；以下为契约要求）：
  - 维度注册表（`dimension_defs`）与首轮题目（`question_nodes`，8–12 题，active）；
  - 演示账号：`demo-a@pi-love.local`、`demo-b@pi-love.local`、`demo-c@pi-love.local` 等（确定性邮箱），口令取 env `DEMO_ACCOUNT_PASSWORD`（缺省 `pi-love-demo-2026`，**仅演示，不可用于生产**），并写入 `auth_credentials`（Argon2id）；
  - 画像/答题（A、B 完成首轮；C 未完成或部分跳过，用于冷启动演示）；
  - 会话 A↔B（双方同意，7 天历史消息；用于展示结算后排序/透明度差异）与 A↔C 或 B↔C（仅一方同意，用于展示不进结算）；
  - 历史消息（`include_history=true` 时按过去 7 天时间戳写入，`created_at` 落在结算窗口），`client_message_id` 可为 null；
  - 不创建任何匹配分值字段的对外数据；`recommendation_impressions` 可在首次 `GET /recommendations` 时生成。
- 幂等：按确定性邮箱 upsert + 自然键判重；重复调用返回 200 `already_seeded=true`，不重复建会话/消息/用户；不覆盖已有用户的手动改动（如 consent 状态）。
- 响应 `{scenario, already_seeded, users:[{user_id,email,display_name}], conversations_seeded, messages_seeded, seeded_at}`；不返回密码哈希。
- 写 `job_runs(job_type=seed, status=succeeded, stats)` 与 `analytics_events(seed_completed)`（可选）。

### 10.3 `POST /admin/jobs/settlement`（幂等）

- 请求：`{day?: "YYYY-MM-DD"}`；缺省 `day` = 当前 `logical_date`；窗口 `day-7 ~ day-1`。
- 语义见 data-model §7 与 openapi description；关键点：
  - 读 `conversation_consent_status`：`effective=false` 的会话不抽取/不写派生，`results` 记 `skipped_not_effective`（从未有效）或 `frozen`（有 dynamics 行，撤回冻结）；`dynamics_updated=false`；
  - 有效会话：只处理 `created_at >= effective_since` 且在窗口自然日内的消息；`(conversation_id, feature_date)` 幂等；`extracted` 永不覆盖；`partial/failed` 仅**同一 epoch** 内可重试补齐；**跨 epoch 旧 `partial/failed/pending` 行保留原状态、不重试、不重写为 `skipped`**；沉默日/无消息日可不落 `conversation_daily_features` 行（缺失即沉默，A7 按 0；`status='skipped'` 可选且等价；参考实现不落行）；
  - **好友会话**：不因 `friend_links.status='friends'` 而跳过或改变 outcome——只要双方 `effective=true` 仍按有效会话处理（`processed`/`skipped_no_messages`）；未同意则 `skipped_not_effective`。**outcome 只有** `processed | skipped_no_messages | skipped_not_effective | frozen | failed`，不新增 `skipped_friend`；
  - 只有撤回触发冻结：block/report/hide/end/restore 不改变 `effective`/`frozen`，不影响结算 outcome（block 仍可因推荐池/bottom-line gate 影响推荐，但不改变结算）；
  - 结果里**不包含**聊天原文、任意匹配数值；`message_count` 为纳入的合格消息数；
  - 成功/部分/失败对应 `job_runs.status`；单会话失败 `outcome=failed` 不影响整批；`stats.error_summary` 汇总可读错误；
  - 幂等：同日已有 succeeded → 200 `idempotent_replay=true` 返回既有 run（不重算、不写新派生）；running → 409 `settlement_already_running`；failed/partial → 新 attempt（`idempotency_key` 递增 `a{n}`）重试；
  - 并发：advisory lock + `job_runs_one_success_per_day_uq`；
  - 时间旅行下触发：`trigger_source='time_travel'`、`is_demo_batch=true`（管理员手动触发时 `trigger_source='admin'`；定时 `scheduler`）。
- **outcome 映射（T9，必须使用算法 helper）**：服务层**必须**调用算法参考实现的 `to_api_outcome`（`prototype/algo_ref/pi_love_algo/settlement.py` / `algorithm-spec §7.10`）把内部 `ConversationSettlement.status`（`settled` / `skipped_no_consent` / `skipped_revoked` 等）映射为 API canonical outcome 后再写入 `job_runs.stats` / 响应；**不能直接把内部 status 名写入 `outcome`**（`to_api_result` / `to_api_outcome_totals` 同理；映射由 `TestApiOutcomeMapping` 锁定）。
- **日特征/观测/沉默日（M2）**：`profile_observations` 只由成功抽取（`extracted`）原子写入；`partial/failed` 行无观测，重试**无需按 `feature_id` 清理旧观测**（append-only 触发器保护，不得删除/修改旧证据）；跨 epoch 旧日特征行保留原状态、不重写为 `skipped`；沉默日/同意前/撤回期间无消息日可不落 feature 行（缺失即沉默，A7 按 0；`skipped` 仅可选表示，两者等价；算法参考实现不落行）。
- **outcome 语义（固定）**：
  - `processed`：`effective=true` 且窗口内有合格新消息被处理（至少一个 `feature_date` 新建/更新；可能有抽取/观测写入）；dynamics 按算法重算。
  - `skipped_no_messages`：`effective=true` 但窗口内**无可处理的新消息**（`message_count=0`、不调用 LLM）；仍可依据已有观测/宽限期重算或保留 dynamics（`dynamics_updated` 可为 true，取决于算法与 `inputs.grace_applied`）。
  - `skipped_not_effective`：`effective=false` 且**无 dynamics 行**（未同意/从未有效）→ 不抽取/不写派生/不更新 dynamics（`dynamics_updated=false, dynamics_frozen=false`）。
  - `frozen`：`effective=false` 且**已有 dynamics 行**（撤回冻结）→ 不更新；`dynamics_updated=false`、`dynamics_frozen=true`。
  - `failed`：单会话异常，保留旧值等待窗口内重试。
  - 不新增 `skipped_friend`：好友且双方 effective 走 `processed` / `skipped_no_messages`；好友但未双方同意 → `skipped_not_effective`。
- 管理员日志的「可证明性」：`results` / `AdminJob.stats` 中的 `consent_effective` 与 `outcome`：单方同意 → `skipped_not_effective` + `message_count=0`；撤回后 → `frozen` + `dynamics_frozen=true` + `dynamics_updated=false`；有效同意无新消息 → `skipped_no_messages`（可重算动态）；有效同意有新消息 → `processed`。**不记录 LLM 输入的正文**。

### 10.4 `GET /admin/jobs` 与 `GET /admin/jobs/{job_run_id}`

- 列表：按 `started_at DESC, id DESC`；过滤 `job_type`、`date`；`limit`+`cursor`；每项含 `stats`（结算为 `SettlementStats` 形状；种子为自身统计）。
- 详情：`id` 查询；不存在 404 `not_found`。**不返回聊天原文/匹配数值**。
- 失败明细：`stats.conversations[]` 每项 `outcome`/`note`；LLM 失败 `outcome='failed'` 或日特征 `status='partial'`，`error` 存在 `conversation_daily_features.error`（不存模型输入正文）。

### 10.5 `POST /admin/time-travel`

- 请求：`{target_date: "YYYY-MM-DD" | null}`；`null` 清除。写 `app_settings.demo_time_travel`；`updated_at`。
- 响应：`{enabled, target_date, logical_date, real_date, offset_days, updated_at}`；`offset_days = target_date - real_date`（天，Asia/Shanghai）；`enabled` 反映 env。
- 语义：只影响业务逻辑日期相关的计算（推荐批次日、结算默认 `day`、宽限期/recency、埋点 `logical_date`）；**不改写**既有行时间戳、不伪造消息时间；种子历史消息按过去时间写入。
- 演示流程建议（对应计划书 7.4）：seed（含 7 天历史）→ `POST /admin/time-travel {target_date:"2026-12-25"}`（可选）→ 依次 `POST /admin/jobs/settlement {day:"2026-12-19" ... "2026-12-25"}` 或按种子设计；观察两个会话的 `presence/opacity` 差异；A 撤回 → 再结算同一天 → 该会话 `frozen`、卡片数值不变；A 再同意 → 发新消息 → 结算 → 恢复更新（新消息才计入）。

### 10.6 演示数据口径（建议，seed 脚本落地）

- 初始维度：values（家庭/成长/自由/安全/利他/成就/审美/秩序/意义）、traits（te/ti/fe/fi/se/si/ne/ni、理性感性）、interests（阅读/户外/音乐/科技/游戏/烹饪/旅行…）、style（直接委婉/计划即兴/独处陪伴/探索欲/节奏）、state（energy/valence/engagement/initiative 等）。
- 演示账号口令只用于本地/演示；上线前移除或改为环境注入；文档与日志不得输出口令哈希以外的凭据。
- 种子数据必须走真实表与真实门控（可以预置历史消息与已同意状态），**不得伪造未同意会话的抽取结果**。

---

## 11. 示例流程（从推荐到好友，对应演示脚本）

```text
1. A 登录 → GET /profile/me（只读摘要，无答案）→ GET /questions/next → POST /questions/answers（可跳过）
2. GET /recommendations → 列表（candidate_id/display_name/avatar_url/profile_summary；无 score/答案）
3. GET /recommendations/{candidate_id} → reasons（common/complement；label+text）
4. POST /conversations {target_user_id: B} → 201 conversation（consent 双方 none；无 dynamics 行 → dynamics 默认 presence=0.50 / opacity=1.0 / state=default；state active）
5. GET /conversations/{id}/topics → 2~3 条话题
6. PUT /conversations/{id}/match-consent（A）→ effective=false（peer none）→ 结算：该会话 skipped_not_effective
7. PUT /conversations/{id}/match-consent（B）→ effective=true；effective_since=max(granted_at)
8. 发消息（WS message.send 或 POST messages）→ message.created；双方实时
9. 管理员 POST /admin/jobs/settlement（按天）→ 结算 → 会话列表 dynamics 变化（presence/opacity 排序）
10. A DELETE /conversations/{id}/match-consent → effective=false, frozen=true；再发消息仍可收发；再结算 → outcome=frozen，dynamics 不变
11. A PUT 重新同意 → effective=true，effective_since 前移；发新消息；再结算 → 只处理新消息，动态恢复
12. B POST /conversations/{id}/friend-request → pending；A POST /friend-requests/{id}/accept → friends
13. GET /contacts → B 在通讯录；会话卡片 pinned=true/opacity=1/dynamics.state=friend；双方推荐列表不再出现彼此
14. POST /conversations/{id}/hide → state=hidden（默认列表消失；**非好友**——好友会话 hide/end 返回 409 `invalid_state_transition`）；GET /conversations?state=hidden 可见；POST /restore → active
15. POST /blocks {target_user_id:C} → 推荐列表立即排除 C；POST /reports {target_user_id:C, reason_code:...} → 安全事件
16. PUT /me/relationship-expectation {mode: friend_only} → hard_constraint=true；与 romance_only 的候选不可匹配
17. GET /me → matching_preference{stated_similarity:0.5, updated_at:null}；PUT /me/matching-preference {stated_similarity:0.8} → 更想认识互补的人（只作参考/探索先验，不影响硬门控，不暴露给他人）
```

对应请求/响应示例见 openapi.yaml 各 operation 的 `examples` 与本文档 §6.6、§8.4、§10。

---

## 12. 契约测试清单（建议实现为 pytest / 前端 mock 断言）

**红线**
1. 推荐列表 / 详情 / 会话列表 / 资料摘要响应 JSON 的键集合与 §7.2 一致；不含 `score`、`confidence`、`order_key`、`a7`、`l7`、`answer` 等禁用键；`profile_summary` 只有 `public_tags`/`public_line`；`reasons[].label` 为分类展示标签（「可能的共同点」/「可能的互补点」），不含维度名，`text` 不含数字/百分比。
2. 单方同意：结算不处理该会话（`outcome=skipped_not_effective`、`message_count=0`），LLM 适配层未被调用（可用 mock 断言）。
3. 撤回：`DELETE` 后 `frozen=true`；再结算 `outcome=frozen`、`dynamics_updated=false`；既有 observations/features/dynamics 行内容逐字段不变（DB 快照对比）；普通发消息/读消息成功。
4. 重新同意：撤回期间消息 `created_at < new effective_since` 不出现在任何特征/证据中；旧 evidence 仍在；`is_frozen` 在结算后清除。
5. 重复 PUT/DELETE 幂等：`granted_at`/`effective_since`/`consent_events` 计数不变；hide/restore/end 重复调用 `changed=false`。
6. 结算幂等：同 `day` 重复 POST → 200 `idempotent_replay=true`，`conversation_daily_features` 行数与内容不变；`job_runs` 仅一条 succeeded。
7. 推荐/会话 API 对非参与者返回 404（不泄露）；非参与者不能读消息/改同意/看话题。
8. 会话卡片排序：好友置顶；二级键 presence 降序（default 0.50）；平局按 最新消息时间降序 → `conversation_id` 升序；hidden/ended 只在对应过滤返回；presence/opacity 有下限（>0），不自动消失；消息气泡 DTO 不受影响（纯消息页无 presence 字段）。
9. 好友 / block / 关系预期：好友置顶且退出推荐池；block 后推荐列表立即排除；`friend_only` vs `romance_only` 不匹配。
10. 隐私：应用日志/错误/埋点/管理 stats 不包含消息正文、问卷答案原文、匹配数值；`analytics_events.properties` 白名单。

**契约一致性**
11. 用 openapi.yaml 生成客户端/mock 的字段名与 `examples` 一致；所有 `$ref` 可解析（见 §13 命令）。
12. FastAPI 422 已适配为 Problem（`application/problem+json`、`code` 字段、`errors[]`）。
13. WS 帧：`hello` → `message.send` → 双方收到 `message.created`（同 `message.id`/`seq`）；重复 `client_message_id` 不重复建消息；`conversation.updated` 在同意/好友/可见性变化时收到；`error` 帧 code 与 HTTP 同枚举。
14. 默认 dynamics：新打开/未同意/未结算会话 → `presence=0.50, opacity=1.0, state=default, computed_for_date=null`；不得返回 `presence=1.0`；宽限期（行存在）presence ≥ 0.60。
15. 问卷滑块：`GET /questions/next` 可出现 `question_type=slider`；`POST /questions/answers` 的 `slider_value` 0–1 通过、`likert_value` 1–7 通过；越界 422 `validation_error`。
16. 匹配倾向：`GET /me` 默认 `matching_preference{stated_similarity:0.5, updated_at:null}`；`PUT /me/matching-preference {stated_similarity:0.8}` 后为 0.8；越界 422；重复 PUT 幂等；不出现在他人 DTO、推荐理由、会话卡片、话题中。
17. 好友口径：好友且双方 effective → 结算 `processed`/`skipped_no_messages` 且 dynamics 照常更新；好友但未同意 → `skipped_not_effective`；outcome 集合不含 `skipped_friend`。
18. block 口径：block 前后 `consent.frozen`、`conversation_dynamics` 数值与 `match_consents` 均不变；block 不得置 frozen；不撤回同意。
19. 好友 hide/end：`POST /conversations/{id}/hide`、`/end` 对好友返回 409 `invalid_state_transition`；`state` 仍 `active`、不追加 `safety_events(hide/end)`；`restore` 对好友 200 `changed=false`；好友会话不被 hidden/ended 过滤掉。
20. M2 日特征/观测/沉默日：重新同意后旧 `partial/failed/pending` 行状态不变、不重试、不写为 `skipped`；`skipped` 仅出现在新 epoch 新日期（参考实现不落行）；`partial/failed` 无 `profile_observations`，重试不触发观测清理/更新（append-only 触发器不被调用）；沉默日缺失行与可选 `skipped` 行的 A7/L7 结果一致（缺失按 0）。
21. 排序 tie-break：presence 相同（含 default 0.50）时最新消息时间更晚者在前；无消息视为最旧；时间相同按 `conversation_id` 升序；`dynamics.inputs.last_message_day` 可供审计。

---

## 13. 校验命令与结果

> 环境：Windows（PowerShell 7）、Python 3.12.10、PyYAML 6.0.4、jsonschema 4.26.0、Node 24.19.0。
> 本机**没有** `psql` / `docker`；`openapi-spec-validator` 未预装且 pip 安装在沙箱内报权限错误（无法写入临时目录），因此改用「PyYAML 解析 + 官方 OpenAPI 3.1 meta-schema（JSON Schema 2020-12）+ 自写结构检查」组合校验。

### 13.1 OpenAPI

**A. YAML 解析 + 结构/引用检查**（临时脚本在 `%TEMP%`，不写入仓库）：

```powershell
# 核心逻辑：yaml.safe_load(openapi.yaml) → 遍历全部 $ref 解析 JSON Pointer；
# 检查 operationId 唯一、每个 operation 有 responses、路径参数已声明、
# 公开 DTO schema 键集合不含禁用字段、统计字面量。
python "$env:TEMP\pi_love_validate_openapi.py"
```

实际输出（2026-12-26，task-5 修订后；**task-8 收尾重跑计数保持一致**，`info.version=1.1.1-prototype`）：

```text
YAML parse OK; top-level keys: ['openapi', 'info', 'servers', 'tags', 'security', 'paths', 'x-websocket', 'components']
openapi: 3.1.0 | paths: 34 | schemas: 89
refs: 237
unresolved refs (raw regex): []
loaded-doc refs: 237 | unresolved: []
operations: 39 | duplicate operationIds: []
methods: ['DELETE', 'GET', 'POST', 'PUT']
public-DTO forbidden-key hits: []
literal 'score' occurrences (case-insensitive): 0
literal 'confidence' occurrences (case-insensitive): 0
literal 'answer' occurrences (case-insensitive): 30   # 全部位于 /questions/* 与 Answer* 问卷提交 schema/示例/错误码
ops missing responses: []
security schemes: ['bearerAuth', 'adminToken']
# 无 "MISSING path params" 输出 → 34 条路径的 {conversation_id}/{candidate_id}/{friend_request_id}/{job_run_id} 均已声明
```

> 相对 v1.0.0 的变化：新增 `/me/matching-preference`（GET + PUT）→ paths 34 / operations 39 / schemas 89（+`MatchingPreferenceView`、`UpdateMatchingPreferenceRequest`）/ refs 237；`QuestionNode.question_type` 增 `slider`；`AnswerResponse` 增 `slider_value`；`MeResponse` 增 `matching_preference`；新增 default dynamics 示例（presence=0.5）；公开 DTO 禁用键命中仍为 0。
>
> **task-8 收尾重跑（2026-12-26）**：`info.version` 升至 `1.1.1-prototype`；仅改描述/示例/约束上限（好友 hide/end 409、排序 tie-break、`reason.label` 分类展示标签、`total_questions` 10→11、`public_tags.maxItems` 6→5、`to_api_outcome` 提示），paths/schemas/refs/operations 计数不变；官方 OAS 3.1 meta-schema **0 errors**；独立审查脚本 `review/checks/check_openapi.py` 同样通过（paths=34 / schemas=89 / refs=237 / unresolved=0 / operations=39 / duplicate operationIds=[] / public DTO forbidden-key scan 16 schemas 0 hits / literal `score`/`confidence` 0 / `answer` 30 全部在问卷相关 schema/端点）；`review/checks/check_schema.py` exit 0（tables=24 / views=3 / functions=8 / triggers=23 / FK missing=[] / paren balance 0；schema 未改动）。

**B. 官方 OpenAPI 3.1 meta-schema 校验**：从 `https://spec.openapis.org/oas/3.1/schema/2022-10-07` 下载 schema（33,992 bytes），用 `jsonschema.Draft202012Validator` 校验：

```text
OAS 3.1 meta-schema validation errors: 0
```

**C. 被否定的替代校验（记录在案）**：`pip install openapi-spec-validator` 在沙箱内失败：

```text
ERROR: Could not install packages due to an OSError: [Errno 13] Permission denied:
'D:\AgentProject\Hackson\.pip-tmp\pip-unpack-...\openapi_spec_validator-0.9.0-py3-none-any.whl.metadata'
```

（联网可下载元数据，但解包/安装被文件沙箱阻止；未请求提权。已改用 A+B 组合，等价覆盖语法 + 结构 + 官方 schema。临时目录已清理。）

### 13.2 SQL（静态检查；未在 PostgreSQL 上执行）

```powershell
python "$env:TEMP\pi_love_sql_check.py"
```

实际输出：

```text
tables: 24 views: 3 functions: 8 triggers: 23
FK/reference table targets not defined: []
trigger functions missing: []
OK   UNIQUE (conversation_id, user_id)
OK   UNIQUE (conversation_id, feature_date)
OK   UNIQUE (user_low_id, user_high_id)
OK   UNIQUE (user_id, question_node_id)
OK   UNIQUE (conversation_id, sender_user_id, client_message_id)
paren balance: open 409 close 409 diff 0
```

- 24 张表 / 3 个视图 / 8 个函数 / 23 个触发器（task-5 新增 `user_matching_preferences` 表与 `user_matching_preferences_set_updated_at` 触发器；`question_nodes.question_type` 增 `slider`）；所有 `REFERENCES`（含复合 FK）目标均在本文件定义；触发器引用的函数均存在；括号平衡。
- **未做**：真实 PostgreSQL 16 上的 `psql -f schema.sql` 执行（本机无 psql/docker；DDL 为草稿，任务不要求运行）。首次落地到 Postgres 时建议跑一次 `CREATE TABLE` 全量 + 最小 smoke：插入 users/conversation→participants 自动建行、match_consents 双方 granted→effective、`conversation_dynamics` 插入被允许、revoked 后 UPDATE dynamics 被拒。

### 13.3 文档一致性人工核对

- 表/字段名：`data-model.md`、`schema.sql`、`openapi.yaml` 三处一致（如 `ConsentView.{my_status,peer_status,effective,effective_since,frozen}` ↔ `match_consents` + `conversation_consent_status` + `conversation_dynamics.is_frozen`）。
- 公开 DTO 命名与 `algo-designer` 参考实现、`ux-prototyper` mock 对齐：推荐 item `{candidate_id, display_name, avatar_url, profile_summary{public_tags, public_line}}`；详情 `reasons[{type,label,text}]`；会话卡片 `{conversation_id, peer, state, friend_state, friend_request_id, consent, dynamics{presence,opacity,state}, pinned, is_friend, last_message}`。
- 撤回语义四处一致：计划书 2.4 / 6.10、data-model §6、本文件 §6、`job_runs.stats` 的 outcome。
- task-5 对齐核对：`GET /me`/`GET/PUT /me/matching-preference` ↔ `user_matching_preferences.stated_similarity` ↔ 算法 `preferences.py` 的 `stated_similarity` / `stated_preference = 1 - 2*stated_similarity`；`slider` / `slider_value` ↔ `question_nodes.question_type` CHECK ↔ 算法 Q03/Q04/Q05/Q09/Q10；默认 dynamics `0.50/1.0/default` + 宽限期 `≥0.60` 在 data-model §4.10/§9、openapi 描述与示例、本文件 §4.3 一致；好友口径与 `skipped_friend` 不新增在 openapi `SettlementConversationOutcome` / 本文件 §9.3/§10.3 / data-model §4.13/§5.3 一致；`consent.frozen` 只由撤回触发在 openapi `ConsentView.frozen` / `/blocks` / 本文件 §6.3/§9.2 / data-model §4.10/§4.14/§6.3 一致。
- task-8 收尾对齐核对：① 好友 hide/end 409 在 openapi `/hide` `/end` `/restore` 描述 + `ConversationState`、本文件 §5 幂等矩阵/§6.7 T8/T9/§9.1/§9.3/§12 测试 19、data-model §4.5/§5.1/§5.3 一致，且 UX 已按「好友不可 hide/end」实现（保持）；② M2-a 旧 `partial/failed/pending` 不重写/不重试、`skipped` 仅新 epoch 新日期（可选）在 data-model §4.8/§6.3/§7 与本文件 §6.4/§6.5/§6.7 T4/T11/§9.3/§10.3 一致，并对照算法 `settlement.py` / `algorithm-spec §7.5–7.7`；③ M2-b `partial/failed` 无观测、无需清理（schema 触发器未改）；④ M2-c 沉默日可不落 feature 行（缺失即沉默 A7=0；`skipped` 可选等价；参考实现不落行）在 data-model §4.8/§4.16/§5、本文件 §6.5/§9.3/§10.3 一致；⑤ T4 示例 11 题 / `public_tags≤5`、T6 `label` 分类展示标签（openapi 示例 `可能的共同点`/`可能的互补点` 与 UX `mock-data.js` 一致）、T9 服务层 `to_api_outcome`、T10 平局次级键「最新消息时间降序 → conversation_id」（对齐算法 `dto.py:324-327` 与原型 `store.js:415-420`）已写入；⑥ 版本 `info.version=1.1.1-prototype`。

---

## 14. 本版修订与变更记录

### 14.1 本版修订（task-5，版本 1.1.0-prototype，2026-12-26）

依据 Lead 独立审查决策，对数据模型 / API 契约做以下对齐修订（同步更新 `openapi.yaml`、`contract-notes.md`、`data-model.md`、`schema.sql`）：

1. **默认 dynamics（未进入匹配）**：无 dynamics 行（未同意 / 未结算 / 未进入匹配）统一为 `presence=0.50, opacity=1.0, state=default, computed_for_date=null`；会话列表该行按 `presence=0.50` 参与排序，**不再**用 `1.0` 排最前。宽限期由算法保证：`conversation_dynamics` 行存在且处于宽限期时 `presence ≥ 0.60`。已更新：openapi `GET /conversations` 描述、`DynamicsState`、`DynamicsView.presence/opacity`、`ConversationCard` 描述与新增 default 示例（presence 0.5 / opacity 1.0 / state default）；contract-notes §4.3、§11 步骤 4；data-model §4.10、§9、§13 未决点 4。
2. **问卷滑块 `slider`**：`question_type` 增加 `slider`（开放枚举：single_choice / multi_choice / likert / slider / ranking / open_text）；`AnswerResponse` 增加 `slider_value`（number，0–1）；`likert_value` 仍为 1–7（Likert 离散题），`slider_value` 为连续题 0–1，两者可并存按题型校验。`schema.sql` 的 `question_nodes.question_type` CHECK 与注释已更新；算法 spec 的 Q03/Q04/Q05/Q09/Q10 使用 slider。
3. **相近/互补明示倾向 `matching_preference`**：新增 `user_matching_preferences` 表（`user_id PK`、`stated_similarity numeric(4,3) NOT NULL DEFAULT 0.500 CHECK 0..1`、`updated_at`；无行等价 0.5）；API 新增 `GET /me` → `matching_preference{stated_similarity, updated_at}`、`GET /me/matching-preference`、`PUT /me/matching-preference {stated_similarity}`。语义：**0 = 更想认识相近的人，0.5 = 中性，1 = 更想认识互补的人**；与算法 `preferences.py` 对齐：内部 `stated_preference = 1 - 2 * stated_similarity`（+1=更想相近、-1=更想互补）。只作参考与探索先验：**不进入画像维度、不作为硬门控/底线 gate、不暴露给他人、不进推荐理由/会话卡片/话题**。与 `relationship-expectation` 是两组独立偏好。
4. **好友口径**：明确「好友关系不改变匹配同意」——只要双方 `effective=true`，好友会话**仍参与每日抽取/结算**（画像、短期状态、动态照常更新，outcome 仍为 `processed`/`skipped_no_messages` 等）；未同意则 `skipped_not_effective`。卡片置顶/不淡化只是展示覆盖（`dynamics.state=friend`、`opacity=1`），不写回 dynamics 数值；结算 outcome **只有** `processed / skipped_no_messages / skipped_not_effective / frozen / failed`，**不新增 `skipped_friend`**。已同步 openapi `friend-request` / `settlement` 描述、`SettlementConversationOutcome`、contract-notes §9.3/§10.3、data-model §4.13/§5.1/§5.3。
5. **block 与 `consent.frozen`**：block 保持原默认（不改变匹配同意 / dynamics / 好友 / 可见性，不禁止发送，不自动隐藏入口，不解除屏蔽）；明确 **`consent.frozen`（`conversation_dynamics.is_frozen`）只由撤回 `granted→revoked` 触发，block/report/hide/end/restore 与好友确认都不得置 frozen**。已同步 openapi `ConsentView.frozen`、`/blocks`、contract-notes §6.3/§9.2、data-model §4.10/§4.14/§6.3。
6. **校验**：重跑 OpenAPI YAML 解析 + `$ref`/结构检查 + 官方 OAS 3.1 meta-schema，结果见 §13（YAML OK、237 refs 全解析、39 操作、OAS meta-schema 0 errors、公开 DTO 禁用键 0 命中、字面量 `score`/`confidence` 0）；SQL 静态检查 24 表 / 3 视图 / 8 函数 / 23 触发器、FK 目标齐全、括号平衡（未在真实 PG 执行）。
7. **outcome 语义澄清（与 ux-prototyper 对齐，2026-12-26 补充）**：不改变任何字段名/枚举。明确 `skipped_no_messages` = **有效同意但窗口内无可处理新消息**（`message_count=0`、不调用 LLM；仍可按已有观测/宽限期重算或保留 dynamics，`dynamics_updated` 可为 true）；`processed` = 有效同意且有合格新消息被处理；`skipped_not_effective` = effective=false 且无 dynamics 行；`frozen` = effective=false 且已有 dynamics 行（撤回冻结）；`failed` = 单会话异常。已同步 openapi `SettlementConversationOutcome`、data-model §4.16 与本文件 §10.3。UX 原型中 T7（撤回但从未 effective → 不冻结、frozen=false、state default、结算 skipped_not_effective）与本契约一致；`failed` 原型不模拟属 OK（真实实现保留该 outcome）。
8. **收尾对齐（task-8，版本 1.1.1-prototype，2026-12-26）**：按独立审查 M1/M2 与 Lead 裁决、以算法参考实现为准完成最后一轮文档对齐（不写生产代码、不改 schema 触发器）：
   - **M1（方案 A）**：好友会话（`friend_links.status='friends'`）不可 hide/end——`POST /conversations/{id}/hide`、`/end` 返回 **409 `invalid_state_transition`**，`conversation_participants.state` 保持 `active`，不写 `safety_events`；`restore` 对好友自然幂等 200。已同步 openapi hide/end/restore 描述与 `ConversationState`、本文件 §9.1/§9.3/§5 幂等矩阵、data-model §4.5/§5.1/§5.3。
   - **M2-a**：重新同意后**不重写**旧的 `partial/failed/pending` 日特征行——旧行保留原状态、不再按新 epoch 重试/改写（不改为 `skipped`）；`skipped` 仅用于新 epoch 下重新计算时确实无合格消息的新日期行。已改 data-model §4.8/§6.3/§7 与 contract-notes §6.4/§6.5。
   - **M2-b**：`partial/failed` 日特征**不写观测**（`profile_observations` 只由成功抽取 `extracted` 原子写入）；重试无需按 `feature_id` 清理旧观测，也不得修改旧证据；删除/改写「先清理再重写」表述；schema 触发器不变。
   - **M2-c**：沉默日 / 同意前 / 撤回期间无消息日**可不落 `conversation_daily_features` 行**（缺失即沉默，A7 按 0）；`status='skipped'` 仅可选表示；两种表示语义等价；参考实现采用不落行（`algorithm-spec §7.5`）。写入 data-model §4.8/§4.16/§5、contract-notes §6.5/§9.3/§10.3。
   - **T4**：openapi 示例 `total_questions` 10→11（`/me`、`/profile/me`、`/questions/next`、`/questions/answers` 共 4 处；同步示例的 answered/skipped 计数保持一致）；`ProfileSummary.public_tags.maxItems` 6→5（按契约 3–5）。
   - **T6**：`RecommendationReason.label` 语义改为 **分类展示标签**（UX 现有：「可能的共同点」/「可能的互补点」类），`type` 区分 common/complement；不是维度展示名，48h 不额外返回维度名。已同步 openapi 描述/示例、contract-notes §7.2、data-model §4.11。
   - **T9**：在 contract-notes §10.3 outcome 映射旁与 data-model §4.16 明确：**服务层必须用算法 `to_api_outcome`（`settlement.py` / `algorithm-spec §7.10`）做内部 status → API outcome 映射，不能直接写内部 status**；openapi 结算描述同步提示。
   - **T10**：会话列表平局次级键统一为「最新消息时间降序 → `conversation_id` 升序」（与算法 `dto.py` 与原型一致；无消息视为最旧；`dynamics.inputs.last_message_day` 供审计）。已改 openapi `/conversations` 描述、contract-notes §4.3、data-model §4.10。
   - **校验**：task-8 后重跑 OpenAPI YAML 解析 + `$ref`/结构检查 + 官方 OAS 3.1 meta-schema，结果见 §13（34 路径 / 39 操作 / 89 schema / 237 refs 全解析、OAS meta-schema 0 errors、公开 DTO 禁用键 0 命中）；SQL 静态检查不变（24 表 / 3 视图 / 8 函数 / 23 触发器）。

### 14.2 版本表

| 版本 | 日期 | 变更 |
| --- | --- | --- |
| 1.1.1-prototype | 2026-12-26 | task-8 收尾对齐：M1 好友会话 hide/end → 409 `invalid_state_transition`（恒 active、不写事件、restore 幂等）；M2 重新同意不重写旧 `partial/failed/pending` 行、`partial/failed` 不写观测/无需清理、沉默日可不落 feature 行（缺失即沉默，`skipped` 可选且等价）；T4 `total_questions` 10→11、`public_tags.maxItems` 6→5；T6 `reason.label` 改分类展示标签（`可能的共同点`/`可能的互补点`）；T9 服务层用算法 `to_api_outcome` 映射；T10 平局次级键=最新消息时间降序 → `conversation_id`；OpenAPI 描述/示例同步（计数不变：34/39/89/237）。 |
| 1.1.0-prototype | 2026-12-26 | task-5 对齐修订：默认 dynamics `0.50/1.0/default` + 宽限期 `≥0.60`；问卷 `slider`/`slider_value`；`matching_preference.stated_similarity`（+ `user_matching_preferences` 表、`GET/PUT /me/matching-preference`）；好友不改变匹配同意且不新增 `skipped_friend`；`consent.frozen` 仅由撤回触发、block 不得置 frozen；校验结果更新（34 路径 / 39 操作 / 89 schema / 237 refs；24 表 / 23 触发器）。 |
| 1.0.0-prototype | 2026-12-26 | 初版：23 表 DDL 草稿 + OpenAPI 3.1（33 路径 / 37 操作 / 87 schema）+ 契约说明；撤回语义、WS 帧、幂等矩阵、禁出字段、管理接口与校验记录。 |

---

## 15. 未决点（不阻塞，按默认实现；与 data-model §13 同步）

1. **首次双方同意前的旧消息**：默认**不补算**（统一 `created_at >= effective_since`）。若产品要补算首次旧消息，需另行确认并改首次 epoch 定义（不推荐 48h 改）。
2. **block 的消息发送/入口**：plan 6.10 留了「或按产品策略隐藏入口，需确认」。48h 默认：只做推荐池排除 + 底线 gate + 不通知 + 保留会话/消息；**不**禁止发送、不自动隐藏入口、不解除屏蔽、**不改变 consent/dynamics**；`consent.frozen` 只由撤回触发，block 不得置 frozen。
3. **好友请求发现**：`GET /friend-requests` 已定义；若前端不想用，可改由 `conversation.updated(friend_changed)` 携带 `friend_request_id` 触发刷新（可选实现）。
4. **`conversation.updated(reason=dynamics_updated)`**：48h MAY 不推送（管理员结算/时间旅行后前端刷新列表）；若实现，单实例可直接广播。
   （默认 dynamics 口径已由 Lead 决策固定为 `presence=0.50, opacity=1.0, state=default`；宽限期 `presence ≥ 0.60` 由算法保证；若未来按 need 调整默认值，只改读取侧，不影响 `conversation_dynamics` 表与「无行」判定。）
5. **推荐的 `refresh=true`**：UI 是否给「换一批」入口未定；默认列表每日一个批次（无疲劳模型）；`refresh` 已预留。
6. **结算异步化**：48h 同步执行（N 小）；若 LLM 慢可改成 202 + 轮询 `GET /admin/jobs/{id}`（当前契约为同步 201/200；若改异步需同步更新 openapi，属于破坏性变更）。
7. **管理员鉴权**：默认 `X-Admin-Token`（env）；如需管理员账号/角色（P1），需扩表与登录流程。
8. **`GET /me` 的同意记录展示**：`/me` 页“隐私与同意记录”可由 `GET /conversations?state=all` 的 `consent` 派生；若要做独立 `GET /me/consents` 明细（含 `consent_events` 时间线）为 P1，48h 不新增接口。
9. **关系预期硬冲突规则**：`friend_only` vs `romance_only` 明确冲突；`open` 兼容；其余由算法 gate 定义（数据/API 只承载 `mode` 与 `hard_constraint`）。
10. **密码策略/登录限流**：注册密码 ≥8 字符；登录限流/锁定列为 P2（错误码 `rate_limited` 已预留）。
