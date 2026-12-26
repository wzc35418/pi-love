# pi-love v1 本地可验收版 · 接口与集成约定（冻结）

> 目标：在 48h × 2 人 + AI 的原型阶段内，把静态原型推进为**可一键运行的本地全栈 v1**。
> 本文件是后端（`v1/backend/`）、算法桥（`v1/engine/`）、前端（`v1/web/`）与 QA（`v1/tests/`、`scripts/verify_v1.py`）之间的唯一接口约定；如实现需要偏离，先由 owner 通知 Lead，并同步本文件与受影响方。
> 日期：2026-12-26；状态：冻结。

## 0. 运行形态

- 启动：`python v1/run.py`（仓库根目录 `pi-love/`），默认监听 `http://127.0.0.1:8000`；环境变量 `PI_LOVE_PORT` 可覆盖端口。
- 后端：Starlette + uvicorn（本机已安装；**不要求 pip install**；不要求 Docker / PostgreSQL）。
- 持久化：SQLite，文件默认 `v1/data/v1.sqlite3`（可用 `PI_LOVE_DB_PATH` 覆盖），启动时自动建表；测试用独立临时 DB。
- 前端：`v1/web/` 纯静态 HTML/CSS/JS（无构建、无外网依赖），由后端同源托管在 `/`；所有 API 在 `/api/*`。
- 认证：**HttpOnly 会话 Cookie** `pilove_session`（SameSite=Lax；本地演示；不要求 Bearer）；所有 `/api/*`（除登录、注册、演示账号列表、头像）要求已登录。
- 时间：v1 使用**逻辑日期** `logical_date`（`YYYY-MM-DD`，存于设置表）。所有应用内"现在"= `logical_date` + 当前本机时分秒，格式 `YYYY-MM-DDTHH:MM:SS`（naive 本地时间字符串，**无时区**，可直接按字符串比较/排序）。管理端可时间旅行修改 `logical_date`。
- 响应：JSON；错误统一 `{ "error": { "code": "...", "message": "中文提示" } }`，HTTP 400/401/403/404/409/422/500。前端只展示 `message`，按 `code` 做分支（可选）。
- 管理员：种子演示账号 `is_admin=1`；通过注册新建的账号 `is_admin=0`。所有 `/api/admin/*` 要求已登录 + `is_admin=1`，否则 403。
- 本版本不做：真实 WebSocket（用轮询）、真实第三方 LLM 必须可用、邮箱验证/找回密码、审核后台、pgvector/Redis、JWT/refresh token、生产级 CSRF/限流。第 6 节说明与生产契约的偏差。

## 1. 认证与"我"

### 1.1 端点

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/auth/register` | `{display_name,email,password}` → 创建普通用户并登录（201）；`email` 小写去重；密码 ≥ 6 |
| POST | `/api/auth/login` | `{email,password}` → 登录（200）；错误 401 `invalid_credentials` |
| POST | `/api/auth/demo` | `{user_id}` → 以种子演示账号登录（仅 `is_seed=1` 的账号；否则 403 `demo_login_not_allowed`）；**本地演示后门** |
| POST | `/api/auth/logout` | 清 Cookie/session（200） |
| GET | `/api/demo/users` | 公开；种子演示账号列表，供登录页一键登录：`[{id,display_name,avatar_url,tagline}]`（不包含 email） |
| GET | `/api/avatars/{user_id}` | 公开；返回 SVG 头像（彩色圆底 + 名字首字）；找不到 404 |
| GET | `/api/me` | 已登录；见 1.2；未登录 401 |
| PUT | `/api/me/relationship-expectation` | `{mode:"open"|"friend_only"|"romance_only"}`；返回 `{mode}` |
| GET | `/api/me/matching-preference` | 返回 `{stated_similarity, updated_at}` |
| PUT | `/api/me/matching-preference` | `{stated_similarity: 0..1}`（0=更想相近，0.5=中性，1=更想互补）；越界 422；返回同上 |
| PUT | `/api/me/matching-enabled` | 账号级匹配开关：`{enabled: true\|false}`；默认开启；返回 `{matching_enabled}` |
| POST | `/api/me/ai/enable` | `{api_key}`；校验 DeepSeek API Key：缺失/错误 → 422 `invalid_api_key`，message 为 `请输入正确api`；成功 → `{enabled:true, message:"接入成功", ai_simulation}`，并初始化 `aiconfig` / `memory.md` |
| POST | `/api/me/ai/disable` | 关闭当前用户的 AI 模拟；返回 `{enabled:false, ai_simulation}` |
| PUT | `/api/me/ai/role-card` | `{card_id}` 选择内置或自己创建的角色卡；无效 id → 404 `role_card_not_found` |
| POST | `/api/me/ai/role-cards` | 添加自定义角色卡（酒馆 AI 字段：`name` 必填，`description` / `personality` / `scenario` / `first_mes` / `mes_example`）；添加后自动选中并写入 aiconfig |
| DELETE | `/api/me/ai/role-cards/{card_id}` | 删除自己的自定义角色卡；内置角色卡 → 403 `builtin_role_card`；删除正在使用的卡会回退到 `gentle_sister`；aiconfig 同步移除 |
| GET | `/api/me/ai/memory` | 导出当前用户的 memory 段落；返回 `{filename, content}`（content 为可下载/再导入的 markdown） |
| POST | `/api/me/ai/memory/import` | `{content}` 读取外部 memory（最多 200000 字符）：若文件含 `## 用户：` 段则只取当前用户段，否则整体作为当前用户段；替换当前用户段落，其他用户不变 |
| POST | `/api/me/ai/memory/clear` | 清除当前用户的 memory 段落，并删除当前用户与 `whale` 的本地会话/聊天记录/派生动态（其他用户不受影响）；返回 `{ok, cleared, conversation_cleared, message}` |
| GET | `/api/me/blocks` | 返回 `[{user_id, display_name, avatar_url, blocked_at}]`（只读；v1 不提供解除屏蔽） |

### 1.2 `GET /api/me` 响应

```json
{
  "user": {"id": "lin", "display_name": "林夏", "avatar_url": "/api/avatars/lin", "is_admin": true},
  "onboarding": {"completed": true, "answered_count": 10, "total": 11},
  "profile_summary": {"public_tags": ["音乐", "旅行"], "public_line": "喜欢音乐和旅行，也愿意认真倾听。"},
  "relationship_expectation": "open",
  "matching_preference": {"stated_similarity": 0.5, "updated_at": null},
  "matching_enabled": true,
  "unread_total": 0,
  "ai_simulation": {"enabled": false, "has_api_key": false, "status": "not_connected", "selected_role_card_id": "gentle_sister", "role_cards": []},
  "logical_date": "2026-12-26"
}
```

- 用户未完成问卷时 `profile_summary` 为 `{"public_tags": [], "public_line": ""}`；`onboarding.completed=false`。
- `unread_total`：本人已结束且选择「未读提醒」的会话中，尚未阅读的对方消息总数；打开该会话并标记已读后减少。
- **不返回**任何原始答案、维度数值、分数、置信度或 A7/L7。

## 2. 首轮问卷 / 画像

### 2.1 端点

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/questions` | 已登录；返回 11 题（算法种子 Q01–Q11）与我的作答状态；未完成/完成都返回同一结构 |
| POST | `/api/questions/answers` | 已登录；提交答案并锁定；`{answers: {"Q01": 7, "Q03": 0.8, "Q06": ["interests.music"], "Q11": "..."}}`；未出现的题=跳过；仅允许提交一次，重复 409 `answers_locked` |

`GET /api/questions` 响应：

```json
{
  "round": 1, "total": 11, "completed": false, "answered_ids": [],
  "questions": [
    {"id": "Q01", "kind": "likert", "prompt": "…", "helper": "…",
     "low_label": "一点也不重要", "high_label": "非常重要",
     "options": [], "min_select": null, "max_select": null, "scorable": true},
    {"id": "Q03", "kind": "slider", "prompt": "…", "low_label": "安全与稳定", "high_label": "自由与空间", "options": [], "min_select": null, "max_select": null, "scorable": true},
    {"id": "Q06", "kind": "multi_select", "prompt": "…", "low_label": null, "high_label": null,
     "options": [{"id": "interests.outdoors", "label": "户外"}], "min_select": 1, "max_select": 6, "scorable": true},
    {"id": "Q07", "kind": "multi_select_selected_only", "options": [], "min_select": 1, "max_select": 3, "scorable": true},
    {"id": "Q11", "kind": "open_text", "prompt": "…", "options": [], "min_select": null, "max_select": null, "scorable": false}
  ]
}
```

- `kind` 取值：`likert`（整数 1–7）、`slider`（数字 0–1）、`multi_select`、`multi_select_selected_only`（选项 id 数组）、`open_text`（字符串，未计分）。
- `POST /api/questions/answers` 成功后：用算法 `build_initial_profile` 建立初始画像；`onboarding.completed=true`；返回 `{completed:true, answered_count, profile_summary, onboarding}`。开放题原文只存答案表、不进算法；不展示给他人。
- 非法答案（类型/范围/未知题号/未知选项）→ 422 `validation_error`，不写入任何答案；**整批原子**。
- 画像只读：**没有** `PUT /api/profile` / 修改维度端点。
- 跳过的题留下未知维度；`answered_count` 为实际提交的题数（开放题也计入 `answered_count`，但不进画像）。

## 3. 推荐

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/recommendations` | 已登录且已完成问卷；未完成 409 `onboarding_required`。返回 `{date, items:[...]}` |
| GET | `/api/recommendations/{candidate_id}` | 已登录；返回详情；不可推荐/不存在 → 404 `recommendation_not_found` |

- 列表项（**严格禁止** score/confidence/order_key/rank_key/A7/L7 或任何答案）：

```json
{"candidate_id":"gu","display_name":"顾青柠","avatar_url":"/api/avatars/gu",
 "profile_summary":{"public_tags":["阅读","音乐"],"public_line":"喜欢阅读和音乐，享受慢一点的相处。"}}
```

- 详情：

```json
{"candidate_id":"gu","display_name":"顾青柠","avatar_url":"/api/avatars/gu",
 "profile_summary":{...},
 "reasons":[
   {"type":"common","label":"可能的共同点","text":"你们都喜欢音乐，可以从这里聊起。"},
   {"type":"complement","label":"可能的互补点","text":"TA 对烹饪更感兴趣一些，而你还不太了解，也许能带来一点新鲜感。"}
 ]}
```

- 理由必须来自 `type`（common/complement）与模板文本；`label` 固定为 `可能的共同点` / `可能的互补点`；**禁止**暴露维度键、数值、原始答案、confidence。无理由时 `reasons: []`。
- 候选集合由后端按以下规则计算（与已冻结契约一致）：
  1. 排除自己、已是好友（`friend_links.status='accepted'`）、已有会话（任意可见状态）、我屏蔽的人、屏蔽我的人、我举报过的人；
  2. 用算法 `score_pair`/gate 通过底线：屏蔽/举报、明确关系预期硬冲突（`friend_only` vs `romance_only`）、价值观红线、已有聊天/好友/隐藏 gate 等；
  3. 用 `build_recommendation_plan` 排序/探索（`stated_similarity` 作为 π_u 先验；`stated_preference = 1 - 2*stated_similarity`），取 5–12 个（演示用户少时返回可推荐的全体）；
  4. 未完成问卷或没有画像的候选不返回。
- 已打开会话后，该人从后续推荐中消失（`existing_chats` gate）。推荐列表读取逻辑日期并存于响应 `date`。
- 关系预期：`relationship_expectation` 为 `open/friend_only/romance_only`；`friend_only` 与 `romance_only` 互相硬冲突（双向）；`open` 永不硬冲突。

## 4. 会话、消息、匹配开关、话题

### 4.1 端点

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/conversations` | `{target_user_id}` → `{conversation_id, created}`；若互为屏蔽 → 403 `blocked_relationship`；目标不存在 404；自己是 422；已有会话直接返回（created=false）。**不需要开启匹配即可开聊** |
| GET | `/api/conversations?scope=active` | `scope`：`active`（默认，仅本人 state=active）/`history`（本人 hidden + ended）/`all`；返回 `{items:[ConversationCard]}` |
| GET | `/api/conversations/{id}` | 参与者可读；返回 `ConversationCard`（即使 hidden/ended，用于直接链接） |
| GET | `/api/conversations/{id}/messages?after_seq=0&limit=200` | 参与者可读；返回 `{messages:[{id,seq,sender_id,body,created_at}], last_seq}`，按 seq 升序；`after_seq` 为已见最大 seq |
| POST | `/api/conversations/{id}/messages` | `{body, client_message_id?}`；`body` 去首尾空白后 1–2000 字；本人 state=ended → 409 `invalid_state_transition`（请先恢复）；hidden 仍可发送；屏蔽不禁止发送；返回 `{message:{...}}`。若对方是 `whale` 且 AI 已启用，额外返回 `replies:[...]`（每条鲸鱼气泡）与兼容字段 `reply`（= `replies[0]`），失败时返回 `ai_error`。服务端 `seq=max+1`，客户端轮询可见 |
| PUT | `/api/conversations/{id}/match-consent` | 兼容旧客户端的别名：把当前账号的匹配开关设为开启；返回 `ConsentView` |
| DELETE | `/api/conversations/{id}/match-consent` | 兼容旧客户端的别名：把当前账号的匹配开关设为关闭；返回 `ConsentView`；不冻结/不删除已有派生 |
| GET | `/api/conversations/{id}/topics` | 返回 `{topics:[{text}]}`，2–3 条安全话题模板；不读 LLM、不暴露隐私 |
| POST | `/api/conversations/{id}/friend-request` | 发起/完成好友申请：若对方已有待处理申请 → 自动接受（双方确认）；否则新建 `pending`；已是好友则原样返回。返回 `{friend_state, friend_request_id, is_friend}` |
| POST | `/api/conversations/{id}/friend-request/cancel` | 撤回本人发出的 pending；返回同上（无 pending 则幂等） |
| POST | `/api/friend-requests/{id}/accept` | 仅被请求方可接受；成功 → friends；否则 403/404 |
| POST | `/api/friend-requests/{id}/decline` | 仅被请求方；pending → declined |
| DELETE | `/api/conversations/{id}/friend` | 删除已生效好友（任一参与者可操作，幂等）：删除 `friend_links` 记录，双方从通讯录移除、卡片恢复普通排序/淡化；不改变匹配状态、消息、动态、会话状态；非好友幂等返回 `friend_state=none` |
| POST | `/api/conversations/{id}/hide` | 本人 state → hidden；好友会话 → 409 `invalid_state_transition`；不改变对方/匹配/动态/消息 |
| POST | `/api/conversations/{id}/restore` | 本人 state → active；幂等；好友会话幂等 200（不会置 hidden/ended） |
| POST | `/api/conversations/{id}/end` | 可选 `{mode:"closed"\|"notify"}`（默认 `notify`）：本人 state → ended；`closed`=结束后对方不能再发送（发送方 409 `conversation_closed`）；`notify`=对方仍可发送，但我方产生未读提醒；好友会话 → 409；不改变对方/匹配/动态/消息 |
| PUT | `/api/conversations/{id}/end-mode` | 仅当本人 state=ended 可改；`{mode:"closed"\|"notify"}`；重置未读边界；非 ended → 409 `invalid_state_transition` |
| POST | `/api/conversations/{id}/read` | 标记本人已读（推进 `last_read_seq`）；返回 `{conversation_id, unread:0}` |
| GET | `/api/contacts` | 好友列表 `[{user_id, display_name, avatar_url, profile_summary, conversation_id}]` |
| POST | `/api/blocks` | `{target_user_id}` → 立即加入彼此推荐池排除；不通知；不改会话/匹配/动态；不禁止发送；v1 不提供解除；返回 `{blocked:true}` |
| POST | `/api/reports` | `{target_user_id, conversation_id?, reason_code:"harassment"|"spam"|"fake"|"safety"|"other", reason_text?}`；返回 `{reported:true}`；不影响聊天；我举报过的人不再出现在我的推荐 |

### 4.2 `ConversationCard`

```json
{
  "conversation_id": "c_lin_zhou",
  "peer": {"id":"zhou","display_name":"周屿","avatar_url":"/api/avatars/zhou"},
  "state": "active",
  "end_mode": null,
  "peer_end_mode": null,
  "can_send": true,
  "unread": 0,
  "pinned": false,
  "is_friend": false,
  "friend_state": "none",
  "friend_request_id": null,
  "consent": {"conversation_id":"c_lin_zhou","my_status":"granted","peer_status":"granted","effective":true,"effective_since":"2026-12-18T10:00:00","frozen":false},
  "dynamics": {"presence":0.72,"opacity":0.65,"state":"default","computed_for_date":"2026-12-26"},
  "last_message": {"id":"m_101","seq":12,"body":"…","created_at":"2026-12-25T20:00:00","sender_id":"lin"}
}
```

- `state` 是**当前用户**的 participant state（`active|hidden|ended`）。
- `end_mode`：本人 state=ended 时的结束方式，`closed`（彻底不接收消息）或 `notify`（未读提醒），否则 `null`；`peer_end_mode` 是对方的对应值。`can_send`：本人能否发送（本人 ended 或对方 ended+closed 时为 false）。`unread`：仅本人 ended+notify 时为对方后续未读消息数，其他情况为 0。
- `consent.my_status`/`peer_status`：直接反映双方账号级匹配开关，`granted`=开启、`revoked`=关闭（默认均为开启，不再出现 `none`）；`effective = 至少一方开启`；`effective_since = 会话创建时间`（开启且可参与时非 null）；`frozen` 仅兼容旧冻结数据，新语义下不再由关闭开关触发。
- `friend_state`：`none|pending_out|pending_in|friends`；`friend_request_id` 仅在 pending_out/pending_in 时非 null；`is_friend` 等价 `friend_state==friends`；`pinned=is_friend`。
- `dynamics`：
  - 默认（无 dynamics 行）：`presence=0.50, opacity=1.00, state="default", computed_for_date=null`；
  - 有行且未冻结：`state="active"`（对齐 API `DynamicsState` 枚举 `default|active|frozen|friend`），数值来自最近结算；若最新消息晚于已结算日，展示层可按算法 recency 做即时抬升（不写回存储，重新互动可恢复；下一次结算才正式落库）；
  - 动态只在**双方都开启**匹配时于结算窗口更新；一方关闭期间保留已有存储值，不更新；好友覆盖优先。
  - 好友：`presence=1.0, opacity=1.0, state="friend"`（即使有 dynamics 行；不写回表）；好友置顶、不淡化；
  - `opacity` 是卡片透明度（越低越淡，有地板 0.20），**只用于会话列表卡片**；聊天气泡永不应用。
- 排序（`scope=active`）：好友置顶 → `dynamics.presence` 降序（好友按 1.0，默认 0.50）→ 最新消息时间降序（无消息最后）→ `conversation_id` 升序。`scope=history` 按最新消息时间降序、再 id；`scope=all` 同 active 排序但包含全部 state。前端不得自行改变排序。
- `friend_state` 变更后，card 中 pinned/dynamics 覆盖即时生效（不需要等结算）。
- **禁止字段**：score、match_score、total_score、confidence、order_key、rank_key、a7、l7、维度键/原始答案。`presentation` 可由前端根据 presence/opacity 显示；不得暴露公式。

### 4.3 匹配开关精确规则（账号级 opt-out）

- **默认开启、账号级**：不要求双方同意；每个用户有自己的 `match_enabled`（默认 1），可随时通过 `/api/me/matching-enabled` 关闭/开启，影响其所有会话。
- **一方开启即参与**：只要至少一方开启，会话进入每日结算；系统只把开启者自己的画像更新持久化（关闭者的画像不更新）。会话动态（presence/opacity/排序）**只有双方都开启时才计算/更新**。
- **关闭期间与重新开启**：关闭期间不更新该用户画像；重新开启后，下一次结算会把窗口 `T-7..T-1` 内关闭期间的消息**补算**进来（不做 per-toggle 的 effective_since 截断）。
- **派生保留**：关闭/重开都不删除已有日特征、观测、dynamics 或画像证据；普通聊天照常。
- **双方都关闭**：会话不进入抽取/画像/动态更新，结算 outcome 为 `skipped_not_effective`。
- block **不改变**匹配开关/好友/可见性/dynamics，也不影响结算 outcome；block 仅作为推荐池排除与底线 gate 输入。
- 聊天列表的卡片淡化为**动态展示值**，不改变消息气泡；隐藏/结束只影响本人列表可见性，不自动删除会话或消息；只有本人能从历史（`scope=history`）恢复到 active（好友会话不可隐藏/结束）。
- 结束后的消息设置：选择 `closed` 时对方无法继续发送（`409 conversation_closed`），选择 `notify` 时对方可继续发送并给我方累计未读；本人可在已结束会话里通过 `PUT /end-mode` 随时切换，切换时重置未读边界；打开会话并 `POST /read` 后未读清零；恢复为 active 后双方恢复可发送（除非对方仍处于 ended+closed）。
- 好友确认（`friend_links.status='accepted'`）：双方退出彼此推荐池；会话卡片置顶且 presence/opacity 以 1.0 展示、不淡化；**不改变匹配开关**：好友只要至少一方开启就仍参与每日结算（双方都开启时更新动态）；好友会话 `hide/end` 返回 409 `invalid_state_transition`，`restore` 幂等 200。
- 删除好友：任一参与者可删除，删除后双方 `friend_state=none`，卡片不再置顶/全亮（按既有 dynamics 正常展示），通讯录互相移除；聊天记录、消息、匹配开关与已有动态均保留，普通聊天照常；之后可重新发起好友申请，隐藏/结束恢复可用。

### 4.4 AI 模拟（DeepSeek / 鲸鱼）

- **个人开关**：每个用户独立启用/关闭 AI 模拟；`api_key` 仅保存在本机 SQLite `ai_settings` 表，不写入 `aiconfig`、`memory.md`、管理导出或公开 DTO。
- **校验**：启用时后端会真实调用 DeepSeek 做一次最小鉴权；缺 key 或鉴权失败统一返回 422 `invalid_api_key`，message 为 `请输入正确api`；成功时返回 message `接入成功`。
- **鲸鱼账号**：启用成功后懒创建固定用户 `whale`（显示名「鲸鱼」，非种子、非管理员、不可登录）。只有已启用 AI 模拟的用户能在推荐列表顶部看到鲸鱼；其详情可打开、可开始聊天；其他用户看不到也无法打开。
- **aiconfig 文件**：位于当前 SQLite 数据库同目录（默认 `v1/data/aiconfig`）；按 `## 用户：<id>` 分段记录 AI 状态、关系预期、算法画像摘要与维度 value/confidence、聊天偏好（`stated_similarity`）、以及“扮演用户理想聊天对象”的角色指令。启用、每次 AI 对话前、关闭时都会刷新；关系预期/聊天偏好修改后也会刷新。
- **角色卡**：沿用酒馆 AI（SillyTavern）V1/V2 字段：`name`、`description`、`personality`、`scenario`、`first_mes`、`mes_example`、`system_prompt`。内置三张卡为「温柔大姐姐」「知心大哥哥」「可靠的前辈」（参考公开酒馆角色卡改写，`source` 字段标注参考来源），初始默认使用「温柔大姐姐」；用户可切换、添加自定义卡、删除自己的自定义卡（内置卡不可删）。三张内置卡与当前用户的自定义卡都会写入该用户 aiconfig 段；删除自定义卡后 aiconfig 同步移除该卡信息，正在使用则回退到默认卡。
- **扮演规则**：回复使用第一人称，只输出角色本人会在聊天里说出口的话；括号里的动作、神态、语气、心理、场景或旁白只供模型内部理解，禁止显示在会话里。aiconfig 会写入硬性输出规则（`aiconfig-version: 13`），后端还会在保存/返回回复前剥离自然语言中的全角/半角括号内容，避免模型忽略提示时把括号带进聊天。针对用户这次说的具体内容回应，表达自己的理解，并明确认同或不认同其观点及理由，可以温和地不同意，不要一味附和、和稀泥或复读。代码/命令必须放在反引号或代码块中；上述剥离逻辑会保留反引号/代码块里的括号，多气泡拆分也会保护代码块不被拆散。
- **不预设拒绝**：用户没有明确表示不想说、不想聊时，禁止主动说“不想说也没关系”“不想聊也可以”等预设拒绝的话；只有用户明确表现出回避或拒绝时，才接住情绪并换个话题或安静陪着。
- **角色边界（禁止OOC）**：每个角色有自己的生活经历、知识范围和方向。温柔大姐姐懂生活、会安慰人，但不懂写代码、计算机和项目工作；知心大哥哥更懂运动（跑步、球类、健身、运动恢复等）、情绪倾听和鼓励，但也不懂项目/代码。两位遇到项目、技术、写代码问题应坦诚不熟、不装懂、不给专业方案，可以把话题带回自己的方向或建议去问可靠的前辈。可靠的前辈技术和工作经验扎实，会写代码、读代码、检查项目、排查实现问题，负责项目/职场/执行/复盘并直接给出可操作解法，不得推说不会写代码。三张内置卡的 `description`、`mes_example` 和 `system_prompt` 都写入该边界，aiconfig 与系统提示同步强调「禁止OOC」。
- **切换角色卡立即生效**：切换后 aiconfig 写入「角色锁定」，系统提示末尾追加 `【当前角色锁定】`：温柔大姐姐/知心大哥哥要忽略历史与 memory 中前辈写过的代码或项目解法，不延续前一个角色的能力；可靠的前辈也要忽略历史中其他角色“不会代码”的自我描述，直接解决项目问题。角色卡是当前唯一身份，历史中的其他角色发言不代表当前角色具备相应能力。
- **多气泡拆分**：aiconfig 与系统提示要求模型在连发多条消息时用 `|` 分隔（也兼容全角 `｜`），禁止用空行或换行分段代替 `|`；后端仅在鲸鱼回复中按 `|` 切分，如果模型遗漏了 `|`，则按空行/换行段落兜底拆分；只有一个段落时再按句号/问号/感叹号等句子边界拆分。每段作为独立的鲸鱼消息落库并返回 `replies`，从而在前端自然显示为多条气泡，不影响普通用户消息、其他会话或消息渲染规则。最多 6 条；超过上限时剩余内容合并进最后一条。memory.md 将该轮气泡内容按换行合并记录。
- **发送节奏**：aiconfig 记录按气泡字数延迟并逐条显示：20 字以内 0.5–1 秒，21–50 字 1–3 秒，超过 50 字 3–5 秒（区间内随机取值）。前端发送后立即显示用户消息，然后按每条鲸鱼气泡的正文长度计算随机延迟并逐条合并渲染，展示期间暂停聊天轮询，避免多条同时出现。历史加载/刷新时仍按数据库顺序直接展示已有消息。
- **爽文模式（管理端调试）**：全局设置 `ai_harem_mode`，仅管理端可见可改，普通用户 `/api/me` 不暴露。开启后 aiconfig 写入「爽文模式：已开启」「好感度：100/100（拉满）」及爽文行为说明；用户向鲸鱼发送类似「想和你交朋友」「想和你处对象」的话时，后端在生成回复前识别并自动写入 `relation_mode`（`friend` / `partner`，只升级不降级），aiconfig 标注当前关系，AI 按朋友 / 对象关系继续聊天。关闭后重置所有 `relation_mode` 为 `default`，aiconfig 写入正常模式关系规则：用户提出关系请求时不要一句就答应，先表达感受、节奏和边界，需要更多了解；历史/memory 中与当前关系状态不一致的旧关系一律视为失效。正常模式关系请求发生时，系统提示还会追加 `【正常模式关系规则】` 强制模型不要立刻同意。该行为只影响鲸鱼聊天与 aiconfig，不影响普通用户会话、匹配或消息发送。
- **对话节奏与反鱼八股**：多倾听、少盘问；不要连续追问或把聊天变成采访，大多数回复不提问，确实需要时最多问一个真正想知道的问题；让用户来提问，用户提问时先认真回答。用户不想回答时不要追问，可以换个话题或安静陪着。避免鱼八股：不要用无意义的前缀/后缀/语气词硬凑人味，不要主语后置，不要使用 `这句话稳`、`比之前的都重`、`我记下了`、`这个账我记住了`、`我不拦`、`你掂量`、`认下来`、`这话我收下了`、`声音没抖但比刚才稳` 等套路化金句及同类句式；用日常、具体、像真人的话。
- **memory.md 文件**：位于同一目录；记录所有用户的 AI 聊天轮次，按 `## 用户：<id>` 分段，每轮包含时间、用户消息、鲸鱼回复。每次成功回复追加一轮。
- **memory 工具**：AI 模拟区（角色卡上方）提供「导出 memory」「读取外部 memory」「清除 memory」；清除/导出/导入都只作用于当前用户的段落，其他用户的 memory 保留。清除前弹出确认弹窗（取消 / 红色确定按钮）；确认后同时删除当前用户与「鲸鱼」的本地会话、消息和派生动态，重新开聊即从空白开始。导入内容会在下一次 AI 回复时被读取；空内容、超长内容或文件含其他用户段但没有当前用户段时返回 422。
- **API 上下文**：调用 DeepSeek 时，system prompt 会包含当前用户对应的 `aiconfig` 段与 `memory.md` 最近 20 轮；然后发送当前用户消息。AI 被要求像正常推荐用户一样问好、倾听、提问、回应，不暴露内部配置/分数/算法。
- **聊天代理**：与 `whale` 的会话中，用户发送消息成功后，后端调用 DeepSeek 生成鲸鱼回复，按 `|` 切成多条鲸鱼消息落库，并在响应中返回 `replies`（同时 1.2s 轮询也可看到）；兼容字段 `reply` 为第一条气泡。调用失败时用户消息仍保留，响应带 `ai_error`，由前端 Toast 提示。
- **关闭**：关闭后鲸鱼从推荐消失；已有会话/消息保留，继续发送返回 409 `ai_disabled`。重置演示数据会同时清除 `ai_settings`、`aiconfig` 与 `memory.md`。
- **环境变量（可选）**：`PI_LOVE_AI_BASE_URL`（默认 `https://api.deepseek.com`）、`PI_LOVE_AI_MODEL`（默认 `deepseek-chat`）、`PI_LOVE_AI_DATA_DIR`（默认与当前 SQLite 同目录）。

## 5. 管理端（v1 演示）

所有 `/api/admin/*` 需 `is_admin=1`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/admin/state` | 管理态：`{logical_date, users, conversations:[{id, users, states, consent, dynamics, friend_state}], jobs:[...], seeded_at, ai_harem_mode}`；仅供管理页 |
| POST | `/api/admin/time-travel` | `{date:"YYYY-MM-DD"}`；设置 `logical_date`；返回 `{logical_date}` |
| POST | `/api/admin/ai-harem-mode` | `{enabled: bool}`；管理员调试开关：开启 AI 爽文模式（好感度拉满、关系请求直接同意）；关闭并重置关系状态；返回 `{ai_harem_mode}` |
| POST | `/api/admin/settlement` | `{day?}`（默认 `logical_date`）；触发一次结算；返回 `{job:{id, day, status:"succeeded", outcomes:[...], counts:{...}}}`；同一逻辑日期可重复运行（读取当前派生/消息后重算窗口；已有成功日特征不覆盖） |
| GET | `/api/admin/jobs` | 最近 50 条 job，按时间倒序 |
| POST | `/api/admin/reset` | 清空并重新 seed 演示数据（含初始结算）；仅本地演示；返回 `{ok:true}`；登录会话全部失效（前端回到登录页） |
| GET | `/api/admin/export` | 可选；返回当前核心表 JSON 供验收检查（无密钥） |

- 结算 outcome 必须使用 canonical API 枚举：`processed | skipped_no_messages | skipped_not_effective | frozen | failed`。每条 outcome 字段与算法 `to_api_result` 对齐：`{conversation_id, consent_effective, outcome, message_count, observations_written, dynamics_updated, dynamics_frozen, note}`（可由后端补充中文 `label`，但内部/持久化 code 用 canonical；不要 `skipped_no_consent`/`skipped_revoked`/`skipped_friend` 直接落库）。
- 结算规则（v1，账号级匹配开关）：
  - 至少一方开启匹配的会话参与结算（好友同样处理）；窗口 `T-7 .. T-1`；窗口内参与者消息均可进入抽取（重新开启会补算关闭期间消息）；沉默日 A7=0；L7 只在有成功抽取的日期平均；
  - 已有成功日特征（`extraction_ok=1`）不覆盖（幂等）；`partial/failed` 可在后续结算重试；成功抽取的观测只追加，不清理；沉默日可不落 feature 行；
  - 双方都关闭匹配 → `skipped_not_effective`；窗口内无可处理消息/无可用观测 → `skipped_no_messages`；有合格消息被处理 → `processed`；`failed`：单会话异常（v1 不模拟）；`frozen` 仅作为 legacy/历史 outcome 保留（新开关不触发冻结）。
  - 画像更新只持久化开启者的 profile；dynamics 仅在双方都开启时持久化，否则该会话 outcome 的 `dynamics_updated=false`。
  - 具体数值计算与 `algo_ref` 对齐（见 `docs/prototype/algorithm/algorithm-spec.md` 与 `v1/engine/`）。
- 页面需展示"未开启匹配不抽取；关闭后停止更新，重新开启会补算窗口内关闭期间的消息，已有派生保留"的可视化说明；`/api/admin/state` 中的 dynamics 值只给管理员看，不通过普通 DTO 暴露。
- `POST /api/admin/reset` 会重新 seed 全部演示数据并重跑初始结算；默认 seed 用户数 10（见第 7 节）。

## 6. 与生产契约的已知偏差（v1 本地验收版）

1. 认证用 **HttpOnly Session Cookie**，不是生产 OpenAPI 的 Bearer JWT/refresh token；注册/登录路径也不完全对应 `docs/prototype/api/openapi.yaml`。
2. API 路径统一加 `/api` 前缀，字段名与响应形状为 v1 精简版（但公开 DTO 的禁出字段规则相同：**无分数/无答案/无 confidence**）。
3. 实时聊天使用 **1.2s 轮询**（`GET /messages?after_seq=`），不是 WebSocket；本地单进程够用，生产阶段替换。
4. 持久化用 **SQLite**，不是 PostgreSQL；`schema.sql` 是生产蓝图，不作为 v1 运行时依赖。
5. 每日结算 v1 使用 `algo_ref` 的算法函数/引擎，本地确定性抽取（可切换真实 OpenAI-compatible provider 为可选）；不是生产任务调度（APScheduler/advisory lock）。
6. 题目种子使用算法 Q01–Q11（含 Likert 1–7 / slider 0–1 / 多选 / 开放题）；原型 UX mock 的 11 题是示意，不复用。
7. 所有种子账号 `is_admin=1` 以便本地验收；注册新用户 `is_admin=0`。演示后门 `/api/auth/demo` 生产中必须移除/限制。
8. 不做删除账号、原始消息保留期/清理、解除屏蔽、审核后台、通知系统、推荐曝光冷却的完整实现（v1 简化）。

## 7. 种子与验收剧本（供 seed / QA / 前端共用）

### 7.1 种子账号（10 个，全部已完成问卷；全部 is_admin=1；密码统一 `pilove-demo-2026`）

| user_id | 名字 | 角色 / 说明 |
| --- | --- | --- |
| `lin` | 林夏 | 主演示账号；有高活跃会话、低活跃会话、普通会话、好友置顶会话、可推荐候选 |
| `zhou` | 周屿 | 与林夏高活跃会话（双方默认开启匹配） |
| `su` | 苏小满 | 与林夏低活跃/衰减会话（双方默认开启匹配） |
| `lu` | 陆澈 | 与林夏普通会话（默认开启匹配，参与结算） |
| `xu` | 许青禾 | 与林夏是好友（已接受），默认开启匹配，卡片置顶 |
| `gu` | 顾青柠 | 林夏的推荐候选 |
| `bai` | 白露 | 林夏的推荐候选 |
| `wen` | 温以宁 | 林夏的推荐候选 |
| `jiang` | 江晚 | 林夏的推荐候选 |
| `chen` | 陈予安 | 林夏的推荐候选 |

- 所有种子用户有头像颜色与首字、有一句公开摘要（由算法公共标签/模板生成）；种子答案用算法 fixtures 与合成答案组合，保证可推荐/有共同点/互补点理由。
- 种子关系预期：`lin` 等默认 `open`；`bai` = `friend_only`、`wen` = `romance_only`，用于演示关系预期硬过滤（林夏切换 `friend_only` 时隐藏 `wen`，切换 `romance_only` 时隐藏 `bai`）。
- 演示时间：seed 将 `logical_date` 设为**实际当天**（YYYY-MM-DD）；种子消息时间相对它生成；所有种子用户默认开启匹配：
  - `lin↔zhou`：消息每天 2–4 条，day-6..day-1（尽量多）；初始结算后 presence 高。
  - `lin↔su`：仅在 day-5 有 2 条消息；初始结算后 presence 低（展示淡化；不能消失）。
  - `lin↔lu`：day-3 有 2 条消息；初始结算后产生 dynamics（active），不再是 default。
  - `lin↔xu`：好友（`friend_links.status=accepted`）；消息 day-3..day-1（少量）；初始结算后好友置顶、presence 展示 1.0。
  - 其他用户之间可无会话。
  - 初始 seed 后自动运行一次 `logical_date` 的结算（使用本地确定性抽取），使林夏登录后聊天列表已出现动态差异；`job_runs` 有记录。
- 建议登录页展示 10 个演示账号（或至少林夏、周屿、苏小满、陆澈、许青禾）；前端顶部显示逻辑日期；管理员页可一键切换逻辑日期 +1 天、运行结算、重置数据。

### 7.2 主验收剧本（人工/自动）

1. 打开 `http://127.0.0.1:8000/` → 演示账号一键登录 **林夏**；进入推荐列表，看到 5 位候选（顾青柠、白露、温以宁、江晚、陈予安）；**页面无任何分数、百分比、原始答案**。
2. 打开 **顾青柠** 详情 → 显示「可能的共同点 / 可能的互补点」理由（无数字）；点击「开始聊天」→ 进入会话（林夏↔顾青柠），默认开启匹配，可直接聊。
3. 进入聊天页：新会话默认双方都开启匹配；可在聊天页或「我的」关闭自己的匹配（账号级，影响所有会话）；关闭方自己的画像不再更新，会话卡片动态仅在双方都开启时计算；普通聊天始终照常（1.2s 轮询）。
4. 重新开启匹配：下一次结算会补算结算窗口 `T-7..T-1` 内关闭期间的消息；已有画像证据/日特征保留、不删除。
5. 林夏的会话列表：周屿高 presence 排在前面；苏小满低 presence 更淡但仍在；许青禾好友置顶、不淡化；陆澈为普通 active 动态；所有卡片排序与透明度符合规则；**聊天气泡不淡化**。
6. 好友：与任意推荐对象「开始聊天」后发起好友申请；对方登录后接受；联系人出现；会话置顶不淡化；该好友从推荐中移除；隐藏/结束该好友会话应被拒绝（409），恢复幂等；删除好友后双方通讯录移除、会话不再置顶、匹配状态与消息保留，可重新加好友。
7. 林夏→任意会话：隐藏 → 主列表消失 → 历史页出现 → 恢复 → 主列表恢复；结束同理（历史页可恢复）。非好友会话。
8. 屏蔽某候选：其从推荐列表消失；双方会话仍可打开、历史保留（仍可发消息）；管理/设置页「已屏蔽」只读。
9. 关系预期：林夏设为 `friend_only`，对方（如某候选）设为 `romance_only`；双方互不推荐（底线冲突），聊天仍可开/正常。
10. 管理员页：显示逻辑日期；运行结算（重复点击幂等）、`+1 天`、再次结算展示 low-presence 卡片更淡；`重置演示数据` 恢复初始；日志包含 canonical outcome（processed / skipped_no_messages / skipped_not_effective / frozen / failed）以及"未开启匹配不抽取；关闭后停止更新，重开补算窗口内消息"的说明。
11. 新用户注册 → 问卷（11 题，可跳过）→ 画像摘要只读 → 推荐 → 开聊；不出现修改画像入口。
12. 全局检查：页面/接口不出现 `score`/`confidence`/分数/百分比/原始答案；搜索响应中不出现 `a7`/`l7`/`order_key` 等内部字段。

### 7.3 验收自动化

- `python v1/run.py` 可启动；`scripts/verify_v1.py` 启动独立临时端口/临时 DB（或测试内使用 Starlette TestClient）运行 API 流程检查、红线断言、静态前端检查，写入 `docs/v1/verification-report.md`。
- 后端/算法/前端团队各自的自测命令写在自己的 README / 任务完成消息里；QA 独立验收不得只依赖自测。
- 红线（必须自动化断言）：无分数/无答案（公开 API 与前端静态文案）、匹配默认开启且可账号级关闭、关闭方画像不更新、动态仅在双方开启时更新、重开补算窗口内关闭期间消息且不删除已有派生、淡化只在卡片（消息端点/前端不暴露 opacity 对气泡）、底线冲突不可被互补抵消、好友置顶/不淡化/不可 hide-end。

## 8. 文件与写入边界

| 范围 | Owner | 内容 |
| --- | --- | --- |
| `v1/backend/**` | 后端 owner | Starlette app、DB、auth、路由、seed、调用 `v1/engine`、静态托管 |
| `v1/engine/**` | 算法 owner | 画像构建/序列化、推荐/理由、结算 runtime（封装 algo_ref）、本地抽取 + 可选 LLM provider、话题；`v1/engine/tests/**` |
| `v1/web/**` | 前端 owner | HTML/CSS/JS SPA；允许复制/裁剪 `prototype/web/css/app.css` 的视觉样式；不使用外网资源 |
| `v1/tests/**`、`scripts/verify_v1.py`、`docs/v1/QA-REPORT.md` | QA owner | 独立验收脚本与报告；不改实现 |
| `v1/run.py`、`v1/README.md`、`docs/v1/CONTRACT.md`、`docs/v1/README.md`、最终 `docs/v1/verification-report.md` | Lead | 启动入口、契约、总说明、最终报告；集成修补 |
| `v1/data/**` | runtime | SQLite 文件；加入 `.gitignore` |

- 不许 git commit（用户未要求）；所有内容留在工作区。
- 不改 `prototype/`、`docs/prototype/`（历史原型/文档）；v1 自包含，可参考。
- 跨范围需要对方改动时先发消息；接口变更必须更新本文件（Lead 负责）或至少通知全体。

## 9. 引擎桥接接口（`v1/engine/` 对后端的公开函数）

> 后端只依赖这一节；`v1/engine/` 内部可自由使用 `prototype/algo_ref`。实现完成后由 Lead 最终确认签名；如有小调整由双方同步并在本节记录。

```python
# v1/engine/profiles.py
def build_and_serialize_profile(user_id: str, answers: dict, *, day: date) -> dict:
    """返回可 JSON 序列化的 ProfileState 结构（entries 等），用于存库。"""

def deserialize_profile(user_id: str, data: dict) -> ProfileState: ...

def serialize_profile(profile: ProfileState) -> dict: ...

def profile_public_summary(profile_data: dict) -> dict:
    """返回 {'public_tags': [...], 'public_line': '...'}；只暴露 interests/style 等可解释公开标签。"""

# v1/engine/recommend.py
def rank_candidates(
    viewer_id: str,
    *,
    profiles: Mapping[str, dict],      # user_id -> serialized ProfileState
    gate: dict,                        # {'friends':[[a,b]], 'blocks':[[a,b]], 'reports':[[a,b]], 'existing_chats':[[a,b]], 'hidden':[[a,b]], 'expectations':{uid:mode}}
    stated_similarity: float,
    today: date,
    opened_candidates: Sequence[str] = (),
    limit: int | None = None,
) -> dict:
    """返回 {'ranked':[{'candidate_id':..., 'reasons':[{'type','label','text'}]}], 'excluded':[...]}；
    ranked 只含通过底线且可推荐的候选；分数/置信度绝不返回给 API 层。"""

def recommend_detail(viewer_id: str, candidate_id: str, *, profiles, gate, stated_similarity, today) -> dict | None: ...

# v1/engine/settlement.py
def run_day(
    day: date,
    *,
    profiles: Mapping[str, dict],      # serialized initial/current ProfileState
    conversations: Sequence[dict],     # 见下
    features: Sequence[dict],          # 已持久化的日特征（可空）
    dynamics: Sequence[dict],          # 已持久化的 dynamics（可空）
    now: datetime | None = None,
) -> dict:
    """用 algo_ref SettlementEngine 执行一天结算并返回可持久化结果：
    {
      'profiles': {user_id: serialized_profile},
      'features': [serialized_feature, ...],
      'dynamics': [serialized_dynamics, ...],
      'settlements': [api outcome dict, ...],
      'counts': {...},
    }
    conversations item:
      {'id','user_ids':[a,b],'created_at':iso,'is_friend':bool,
       'consents':{'uid': {'status':'granted|revoked|none','granted_at':iso|None,'revoked_at':iso|None}},
       'messages':[{'id','sender_id','created_at':iso,'body':str,'is_question':bool?}],
    'extractions':{'YYYY-MM-DD': raw_extraction_json}}
    """

# 注意：v1 运行时对账号级匹配开关做了 backend 侧映射：任意一方开启即向
# engine 传入 granted 让会话进入结算，关闭者的 profile 结果不持久化，dynamics
# 仅在双方都开启时持久化。对外语义以 §4.3 为准。

def card_dynamics(dynamics_row: dict | None, *, is_friend: bool, today: date, latest_message_at: datetime | None = None) -> dict:
    """返回卡片 DTO {'presence','opacity','state','computed_for_date'}；state 取 default(无行)/active(有行未冻结)/frozen/friend；
好友置顶不淡化；默认 0.5/1.0/default；没有 dynamics 行、双方关闭匹配、未结算均不得淡化。"""

# v1/engine/topics.py
def suggest_topics(profile_a_data: dict, profile_b_data: dict, recent_messages: Sequence[str]) -> list[str]: ...

# v1/engine/extraction.py
def extract_for_day(conversation_id: str, day: date, messages: Sequence[dict], user_ids: Sequence[str]) -> dict:
    """返回符合 algo extraction schema 的 raw JSON；顶层字段为 schema_version/observations/conversation_state/topics，
    不含顶层 input_message_ids；但 observations 的 evidence_message_ids 只能引用传入的当天消息 id。
    优先真实 LLM（仅当环境变量提供），否则本地确定性抽取。必须可离线运行。"""

# v1/engine/__init__.py 另导出
def question_seed() -> list[dict]:
    """返回 11 道首轮题（id/kind/prompt/helper/low_label/high_label/options/min_select/max_select/scorable）。"""
```

- `run_day` 允许：后端为窗口内有消息的日期预先调用 `extract_for_day` 并放入 `conversation['extractions']`；对缺失日期，`run_day` 内部可调用本地抽取补齐。序列化 profile 可携带 `settled_days` 等幂等标记，保证同日重放不二次更新画像；`features` 已成功的不覆盖。
- 题目种子统一由 `v1.engine.question_seed()` 提供；后端 `/api/questions` 不得自行硬编码题目。

- 若 `run_day` 实现中实际采用本地确定性抽取，与真实 LLM 的切换由环境变量控制（见 v1/README）；不得在无密钥时启动失败。
- 后端在 `POST /api/questions/answers` 后调用 `build_and_serialize_profile`；seed 时也用它；推荐调用 `rank_candidates` / `recommend_detail`；结算调用 `run_day`；会话卡片 dynamics 调用 `card_dynamics`。
- 所有引擎公开返回值必须是 JSON 可序列化且**不含**面向用户的分数/答案；API 层仍须做禁出字段扫描。

## 10. 环境变量（v1）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `PI_LOVE_PORT` | `8000` | 服务端口 |
| `PI_LOVE_DB_PATH` | `v1/data/v1.sqlite3` | SQLite 路径 |
| `PI_LOVE_LLM_BASE_URL` / `PI_LOVE_LLM_API_KEY` / `PI_LOVE_LLM_MODEL` | 空 | 可选：OpenAI-compatible 抽取；不配置则本地确定性抽取 |
| `PI_LOVE_ENABLE_DEMO_LOGIN` | `1` | 本地演示后门；设为 0 时关闭 `/api/auth/demo`（种子账号仍可用密码登录） |
| `PI_LOVE_SEED_ON_START` | `1` | 首次启动自动建表并 seed（已有 DB 不重复 seed） |

---

**变更控制**：本文件冻结后，任何端点/字段变化由 owner 通知 Lead；Lead 更新本文件、受影响方与 QA 脚本。Done 标准：`v1/README.md` 的启动与剧本可复现；`scripts/verify_v1.py` 全绿；`docs/v1/verification-report.md` 记录结果与限制；无未解决阻断/重要缺陷。
