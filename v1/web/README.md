# pi-love v1 · 前端（API 驱动的静态 SPA）

`v1/web/` 是 v1 本地可验收版的前端：**纯静态 HTML / CSS / JS，无构建、无外网依赖**，由 `python v1/run.py` 的后端同源托管在 `/`，直接调用 `docs/v1/CONTRACT.md` 的 `/api/*`。它不复用 `prototype/web` 的 mock store 或 mock 题库——登录、题目、推荐、会话、消息、动态、管理端全部来自真实 v1 API。

## 运行

```bash
# 仓库根目录 pi-love/
python v1/run.py
# 打开 http://127.0.0.1:8000/
```

- 端口可用 `PI_LOVE_PORT` 覆盖；数据库默认 `v1/data/v1.sqlite3`（`PI_LOVE_DB_PATH` 可覆盖）。
- 不需要 npm / 打包 / 安装前端依赖；不要用 `file://` 直接打开（资源与 API 都走同源绝对路径）。
- 启动后登录页会列出 10 个种子演示账号（`lin/zhou/su/lu/xu/gu/bai/wen/jiang/chen`），点击即一键登录。

## 文件

| 文件 | 作用 |
| --- | --- |
| `index.html` | 页面壳：`#app`、`#overlay-root`、`#toast-root`；经典 script 依次加载 api → router → views → app |
| `css/app.css` | 沿用原型 `/css/app.css` 的暖色视觉语言（同一组 token / 字体栈 / 圆角 / 阴影），无外链字体图片 |
| `js/api.js` | 同源 fetch 客户端：`credentials: 'same-origin'`、JSON 编解码、`ApiError` 规范化（HTTP 状态 / `error.code` / 中文 message / 网络错误） |
| `js/router.js` | hash 路由解析、`hashFor`、登录/问卷守卫、`addDays`（UTC 安全，供时间旅行 +1 天） |
| `js/views.js` | 纯函数 HTML 模板（页面、卡片、chat chrome、modal、admin outcome 日志）与安全转义；可在 Node 中直接渲染测试 |
| `js/app.js` | 状态、路由加载、事件委托、polling、toast、modal、所有 API 动作 |
| `qa/selftest.js` | Node 18+ 无依赖自测（mock fetch + 纯模板/路由/静态红线检查） |
| `README.md` | 本文件 |

## 页面与路由

| 路由 | 页面 | 要点 |
| --- | --- | --- |
| `#/login` | 登录 / 注册 | 演示账号一键登录（`POST /api/auth/demo`）；邮箱密码登录、注册；错误内联提示；逻辑日期在登录前显示「缓存的上次日期 / 登录后显示」（契约无公开日期端点，Lead 已确认） |
| `#/onboarding` | 首轮问卷 | 从 `GET /api/questions` 读取 11 题；按 `kind` 渲染：`likert` 1–7、`slider` 0–1（只显示两端文字标签，不显示数值）、`multi_select` / `multi_select_selected_only`（按 `options` 渲染，遵守 `min_select`/`max_select`）、`open_text`；每题可留空或点「跳过此题」；客户端校验后 `POST /api/questions/answers`；提交后不可编辑；已完成用户访问会跳推荐 |
| `#/recommendations` | 推荐列表 | `GET /api/recommendations`；只显示头像、名字、摘要、标签；没有名次或数字；未完成问卷显示引导；空态 / 错误重试 |
| `#/rec/:candidate_id` | 推荐详情 | `GET /api/recommendations/{id}`；`reasons` 只渲染 `type` + `label`（「可能的共同点 / 可能的互补点」）+ `text`；「开始聊天」→ `POST /api/conversations` → `#/chat/{id}`；另有屏蔽 / 举报入口（便于验收购步骤 8） |
| `#/chats` | 会话列表 | `GET /api/conversations?scope=active`；**完全按服务端顺序呈现**，不在前端重排；卡片 `opacity` 直接来自 `dynamics.opacity`（钳制在 0.20–1.00），好友卡固定 1.00；不隐藏低存在感卡片；轻量状态标签（好友置顶、等对方同意、未进入匹配、已撤回 · 暂停更新等）；每 2 秒轮询 |
| `#/chat/:conversation_id` | 聊天 | 首屏 `GET /api/conversations/{id}` + `GET /messages?after_seq=0` + `GET /topics`；之后每 1.2 秒轮询 `GET /messages?after_seq=<已见最大 seq>` 与 card；按 `seq` 排序、按 `id` 去重合并；`POST /messages` 发送（Enter 发送 / Shift+Enter 换行，正文 1–2000 字）；同意开关（`PUT`/`DELETE /match-consent`）、好友申请/接受/婉拒/收回、隐藏/结束/恢复、屏蔽/举报（确认弹层）、话题填入、`切换为对方视角（演示）` |
| `#/contacts` | 通讯录 | `GET /api/contacts`；好友列表 + 发消息 |
| `#/history` | 历史恢复 | `GET /api/conversations?scope=history`；显示已隐藏 / 已结束 + 最后消息；`POST /restore` 后可回会话列表；恢复屏不应用卡片淡化，保持可读 |
| `#/me` | 我的 | 只读公开摘要（标签 + 一句话）、已答 / 跳过题数、关系预期（`open / friend_only / romance_only`，`PUT`）、「更想认识」相近↔互补滑块（`PUT /me/matching-preference`，只显示文字标签，不显示数值）、只读屏蔽列表（`GET /me/blocks`）、历史 / 问卷 / 管理员入口（is_admin）、退出登录 |
| `#/admin` | 管理端 | 仅 `is_admin`；非管理员显示无权限页且不请求管理 API。`GET /api/admin/state`：逻辑日期、会话状态 / 同意 / 动态值（仅管理端）；运行本日结算 `POST /admin/settlement`；时间旅行 +1 天 `POST /admin/time-travel`（只改日期，不自动结算）→ 刷新；重置 `POST /admin/reset` → 回登录；最近 jobs 日志按 canonical outcome 五值展示标签、counts 与逐会话明细 |

关于分页 / 状态：`#/` 会按登录与问卷状态落到 `#/login`、`#/onboarding` 或 `#/recommendations`；登录后未完成问卷也能浏览空页面，但推荐页只显示「先完成问卷」引导（不会请求推荐）；不存在的路由落到 `#/recommendations` / `#/login`。`#/admin` 对未登录跳登录，对已登录非管理员展示无权限页。

## 关键实现说明

### 1. 会话卡片淡化只在卡片上

- `v1/web/js/views.js → cardOpacity(card)`：好友（`is_friend` / `friend_state === 'friends'`）恒为 `1`；其余取 `dynamics.opacity`，`NaN` 退回 `1`，并夹在 `[0.20, 1.00]`（与契约地板一致，前端再加一层保护，卡片永不消失）。
- 只在 `#/chats` 的 `.conv-card` 上输出 `style="opacity:0.44;"` 这类内联样式，不渲染成文字，也不用于任何其它元素。
- 聊天消息：`.msg__bubble` / `.bubble` 在 CSS 中固定 `opacity: 1 !important`，`renderMessages()` 不输出任何 `style` / `opacity`；`selftest` 断言消息渲染结果中不含 opacity、聊天页不含卡片透明度值。
- 好友卡片由服务端排序置顶；前端不改变顺序。`dynamics.state === 'friend'` 时服务端已返回 1.0，前端再用 `is_friend` 兜底。

### 2. 聊天轮询与发送

- 聊天页间隔 **1200ms**：`api.getMessages(id, maxSeq, 200)`（`after_seq` 为已见最大 `seq`）与 `api.getConversation(id)` 并行；只把新消息按 `id` 去重、按 `seq` 排序后合并进状态并替换 `#chat-messages`，不重绘输入框（输入草稿保存在 `state.ui.chatDraft`，不清空、不抢焦点）。card 变化时只替换 `#chat-chrome` 并更新输入框的禁用 / 提示。
- 会话列表间隔 **2000ms**：数据 JSON 未变化不重绘；重绘时保留滚动位置。
- 路由切换 / 离开聊天时 `clearInterval`；页面不可见（`document.hidden`）时跳过 tick；401 → 回登录；聊天 403/404 → 提示并回会话列表。
- 气泡渲染总是 `esc()`；发送成功后用返回的 `message` 立即合并（`seq` 由服务端生成），下一次轮询不会重复。

### 3. 同意 / 撤回 / 好友 / 可见性 / 安全

- 同意：`PUT /conversations/{id}/match-consent`（同意 / 重新同意）、`DELETE ...`（撤回，先弹确认）；撤回文案明确「只停止后续更新，已有画像证据保留，普通聊天照常」。`ConsentView.frozen` 只随撤回，`block` 不动它。
- 好友：`friend_state` 为 `none / pending_out / pending_in / friends` 时分别显示「加好友 / 收回邀请 / 接受 · 婉拒 / 好友 · 置顶不淡化」。
- 隐藏 / 结束：非好友可点，先确认；成功后跳 `#/history`（可在那里恢复）；好友时按钮 `disabled` 并显示原因，服务端若返回 409（`invalid_state_transition`）仍会刷新 card 并 toast 服务端中文提示；`restore` 幂等。
- 屏蔽 / 举报：确认弹层；`POST /api/blocks {target_user_id}` 后推荐与匹配入口排除，会话与消息保留、仍可聊天；`POST /api/reports {target_user_id, conversation_id?, reason_code, reason_text?}`，不影响聊天。屏蔽只影响推荐 / gate；`GET /me/blocks` 只读，无解除入口。
- 从聊天或推荐详情都可以屏蔽 / 举报（推荐详情入口用于验收「屏蔽某候选 → 从推荐消失」）。

### 4. 问卷

- 题目、选项、类型、`min_select`/`max_select` 全部来自 `GET /api/questions`，**没有内置题库**；Q07 `multi_select_selected_only` 也按服务端返回的 `options` 渲染（若后端异常返回空数组，页面显示「暂时没有可选项」并允许跳过）。
- 留空 = 跳过；也可点「跳过此题」，被跳过的题不会进入 payload。客户端在 `buildOnboardingPayload` 中做类型 / 范围 / 选项 / 选数校验，任何错误整批不提交并显示提示；`open_text` 文本域 `maxlength=1000`（服务端 ≤2000）。
- `POST /api/questions/answers` 成功 → `GET /api/me` → 跳推荐；409 `answers_locked` 时刷新状态并跳推荐；提交后页面不再提供编辑入口（`#/onboarding` 由守卫改道推荐）。

### 5. 守卫与状态

- `router.guard`：未登录 → 仅 `#/login`；已登录访问 `#/login` → 已完成进推荐、未完成进问卷；`root / unknown` → 同上默认；未完成问卷用户可浏览各页（推荐页显示引导）；已完成后访问 `#/onboarding` → 推荐。`#/admin` 允许已登录用户进入页面，由页面按 `is_admin` 显示无权限，不请求管理 API。
- 每个需要登录的路由进入前刷新 `GET /api/me`（更新 `logical_date`、问卷状态、`is_admin`），401 统一回登录；顶部日期 chip 来自 `me.logical_date`。
- 客户端只把最后一次 `logical_date` 缓存在 `localStorage['pilove_v1_logical_date']`，供登录页显示；不缓存会话内容或用户资料。

### 6. 管理端的 outcome 日志

- canonical 五值：`processed`（已处理）/ `skipped_no_messages`（无新消息 · 跳过）/ `skipped_not_effective`（未双方同意 · 不抽取）/ `frozen`（已撤回 · 冻结）/ `failed`（处理失败）；样式类 `outcome-chip--<code>` 与 `views.js → OUTCOME_LABELS` 一致。
- 每个 job 显示：id / job_type（如 `daily_settlement`）/ day / status / 完成时间；五个 count chip —— 后端最终形状（QA #2 修复后）在 `counts` **顶层**直接给 canonical 五值（0 值补齐）并保留 `counts.outcome_totals` 同值别名，另有 `counts.conversations_total`，内部引擎诊断移入 `counts.diagnostics`（`settled` / `skipped_no_consent` 等不再出现在顶层）。前端 `countsFor()` 优先读取 `outcome_totals`，缺失键回退顶层；因此最终形状与早期形状都能正确显示（双兼容，无需再改前端）；逐会话 outcome 行：`conversation_id` + 参与者名（由 admin state 的 `users` / `conversations` 映射）、consent_effective、message_count、observations_written、dynamics_updated、dynamics_frozen。算法返回的自由文本 `note`（英文内部说明，可能含内部术语）**不在前端渲染**，避免把内部措辞带进验收页面。
- 页面顶部固定 callout：「**未同意不抽取；撤回后停止更新，但已有派生保留。**」；会话表显示 states、consent（effective / frozen / statuses / effective_since）、friend_state 与 dynamics（presence / opacity / state / computed_for_date）——这些数字只在 `#/admin` 出现。
- 时间旅行只 +1 天（UTC 日期计算，避免本地时区问题），不自动结算；结算与时间旅行后都重新拉取 `/api/me` 与 `/api/admin/state`。重置成功后清空本地状态回登录页。

## 自测

```bash
node v1/web/qa/selftest.js
```

当前结果：**252 passed, 0 failed**（`ALL CHECKS PASSED`）。所有 JS 也用 `node --check` 通过。

覆盖（12 组）：`api.js` 全部 40+ 端点的路径 / 方法 / JSON body / `credentials: 'same-origin'` / 无 Bearer / 错误规范化（409/403/500/网络失败/空响应）；`router.js` 解析、守卫、`addDays`（跨月跨年闰年）；`views.js` 转义、头像安全 URL、时间/透明度/标签/文案 helpers；登录、问卷五类题型与 payload 校验、推荐/详情、会话列表（**保持服务端顺序、opacity 逐卡、好友 1.00、地板 0.20、低存在感仍在**）、聊天（消息按 seq 排序、去重、转义、气泡无 opacity、好友禁用隐藏/结束及原因、同意/撤回/好友 pending/隐藏/结束/已结束 composer 禁用、话题）、通讯录/历史/我的（只读、滑块无数值、管理员入口）、管理端（逻辑日期、五类 outcome + counts、callout、管理员专属动态值、非管理员无权限页）、弹层、静态红线（无外网 URL / 无 inline script / 无外部字体图片 / 无 inline event handler / CSS 气泡 opacity 固定 / 仅 api.js 发起 fetch / 全部 `data-action` 有 handler / 表单与 input 接线 / 轮询间隔与 after_seq / 禁出字段与敏感词扫描 / 无旧 outcome 码残留）。

自测里的静态检查会在**渲染出的用户页面**以及 UI 源码中扫描 `score / confidence / order_key / rank_key / a7 / l7 / percent / 分数 / 百分比 / 置信度 / 原始答案 / 答案` 等禁出词；`/api/questions/answers` 作为接口路径仅存在于 `api.js`。

## 演示路径（对应 CONTRACT §7.2 验收剧本）

1. `http://127.0.0.1:8000/` → 点 **林夏** 一键登录 → 推荐列表看到候选（顾青柠、白露、温以宁、江晚、陈予安），页面没有分数 / 百分比 / 原始回答。
2. 打开 **顾青柠** → 详情显示「可能的共同点 / 可能的互补点」理由 → 开始聊天 → 进入 `#/chat/c_lin_gu`（不要求先同意）。
3. 林夏打开「同意用于匹配」（单方，未生效）→ 发消息；在另一个无痕窗口 / 浏览器用 **顾青柠** 一键登录并同意 → 回到林夏窗口，1.2 秒内看到对方同意状态与消息。也可在聊天页点「切换为对方视角（演示）」走同一路径（仅种子账号可用）。
4. 顾青柠（或林夏）撤回同意 → 聊天照常；若该会话已有 dynamics，卡片冻结并保留；再次同意后只处理新消息。
5. 林夏 `#/chats`：周屿高存在感在前、苏小满更淡但仍在、许青禾好友置顶且不淡化、陆澈单方同意为默认不淡化；进入任一会话，聊天气泡不淡化。
6. 好友：与任意推荐对象开始聊天 → 发起好友申请 → 对方账号接受 → 通讯录出现；会话置顶不淡化、从推荐移除；好友会话隐藏 / 结束按钮禁用并说明原因（服务端 409 同样优雅提示）。
7. 任一会话：隐藏 → 主列表消失 → 历史恢复出现 → 恢复回主列表；结束同理。
8. 推荐详情或聊天里屏蔽某候选 → 推荐列表刷新后该人消失；会话仍可打开、可发消息；「我的 › 已屏蔽」只读。
9. 我的：关系预期改 `friend_only`；用另一候选账号（或管理端 / 直接注册）设 `romance_only` 验证互不推荐；聊天仍可正常。
10. 用林夏进 `#/admin`：查看逻辑日期与 jobs；点「运行本日结算」可重复运行（幂等，看新 job 的 counts / outcomes）；点「时间旅行 +1 天」后再点「运行本日结算」，回会话列表看低存在感卡片更淡；「重置演示数据」→ 回登录页。
11. 登录页「注册新账号」→ 问卷 11 题（可跳过）→ 我的只读画像 → 推荐 → 开聊；没有修改画像入口。
12. 全局：页面与静态文案不出现分数 / 百分比 / 原始回答；字号与布局 390px 优先，桌面为居中 430px 纸感卡片。

## 已知限制 / 说明

- **同源依赖**：必须通过 `python v1/run.py` 同源访问；没有 mock 回退，后端未启动时登录页会显示加载失败并可重试。静态前端自测不依赖后端（mock fetch），但完整体验依赖 v1 后端 / engine。
- **登录页逻辑日期**：按 Lead 确认，后端没有公开日期端点；登录页只显示上一次缓存日期或「登录后显示」，登录后顶部显示 `/api/me` 的真实 `logical_date`。
- **演示视角切换**：`切换为对方视角（演示）` 会调用 `POST /api/auth/demo`，仅 `is_seed=1` 的账号可一键切换；非种子账号会收到 403 并提示改用退出登录。这是本地验收便利，不是生产功能。
- **推荐详情的屏蔽 / 举报**：超出任务列表的最小页面范围，用于验收剧本第 8 步（不先开聊也能屏蔽候选）。
- **历史页不淡化**：`scope=history` 是恢复操作界面，卡片不应用 `dynamics.opacity`；淡化只出现在 `#/chats` 的会话卡片上。
- **时间旅行**：仅提供 +1 天；不提供任意日期选择，也不会自动触发结算；重置后需要重新登录。
- **管理员状态形状**：按 api-architect 的 `GET /api/admin/state` 形状（`users`、`conversations[].states/consent/dynamics/friend_state`、`jobs[].outcomes/counts`）渲染；字段缺失时会降级为空值 / 占位而不是崩溃。若后端最终形状变化，只需同步 `views.js` 的 admin 模板。
- **重复提交保护**：登录 / 注册 / 问卷提交 / 管理员结算、时间旅行、刷新在请求期间禁用对应按钮；发送消息有 `sending` 并发保护；同意、好友等小操作未逐个加忙态，失败时以服务端 message toast 提示并保持当前状态。没有前端缓存队列或离线重放。
- **可访问性**：按钮均有文字或 `aria-label`；弹层 `role="dialog" aria-modal="true"`，Esc 关闭与焦点陷阱未做；次要动效在 `prefers-reduced-motion` 下降级。
- **不包含**：WebSocket（用轮询）、解除屏蔽、删除会话 / 消息、修改已提交问卷、修改公开画像、密码找回 / 邮箱验证、上传头像、审核后台。
- **联调记录（真实后端）**：后端修好启动后（`python v1/run.py`，临时 DB / 8139 端口），已用真实 HTTP + 带 Cookie 的 Node 脚本跑过主路径与分支，并用真实响应驱动 `views.js` 渲染：`/` 返回本页、静态资源 200；`/api/demo/users`（10 个）→ 林夏一键登录 → `/api/me`（`completed=true`、`answered_count=10/11`、`logical_date=2026-12-26`）→ `/api/questions`（11 题，Q07 有 7+ 选项）→ `/api/recommendations`（5 位）→ 详情（共同点/互补点 label+text）→ `POST /api/conversations` → 会话列表（好友许青禾置顶 1.00；周屿 active 0.954/0.963；苏小满 0.352/0.482；陆澈 default 1.00；新开白露 default 0.50）→ 消息（空 → 发送 → `after_seq` 轮询）→ topics → 同意（单方不生效）→ 好友申请 / 对方接受（friend 卡 presence/opacity = 1、state friend）→ 好友隐藏/结束返回 409（前端优雅提示路径）→ 非好友隐藏/结束/恢复（隐藏仍可发、结束发送 409、恢复 200）→ 屏蔽 gu / 举报 chen 后推荐排除 → `/api/admin/state`（用户对象数组、`consent.statuses`、`dynamics` 四字段、`jobs[].outcomes/counts.outcome_totals`）→ 本日结算（200，真实 outcomes/counts.outcome_totals）→ 时间旅行 +1 天 → `/api/me` 日期更新 → 再结算（200，jobs 3 条，含 seed + 两日结算）→ 注册新用户 A + 全跳过提交（`{answers:{}}` 200，completed=true、0 推荐、无管理员）→ 注册新用户 B + 用 `buildOnboardingPayload` 构造的有效回答（Likert、slider、Q06/Q07 选项、开放题）提交 200 → `completed=true`、answered=6、公开摘要生成、推荐 9 人 → 重复提交 409 `answers_locked`（前端跳推荐提示路径）→ 重置后旧 Cookie 401。管理端 `counts` 双兼容已适配（优先 `outcome_totals`、回退顶层；api-architect 最终已把 canonical 五值同时放到顶层并保留 `outcome_totals` 别名，内部诊断移入 `diagnostics`）；`outcome.note` 不渲染。后端把已 declined 好友申请的 accept 改为 404 `friend_request_not_found`，前端沿用通用错误 toast（服务端 message）+ 刷新 card，无需改动。仍待人工浏览器目视验收（本会话没起真实图形浏览器）：布局、触屏与实时双窗口观感请按「演示路径」过一遍。
