# pi-love v1 · 前端（API 驱动的静态 SPA）

`v1/web/` 是 v1 本地可验收版的前端：**纯静态 HTML / CSS / JS，无构建、无外网依赖**，由 `python v1/run.py` 的后端同源托管在 `/`，直接调用 `docs/v1/CONTRACT.md` 的 `/api/*`。它不复用 `prototype/web` 的 mock store 或 mock 题库——登录、题目、推荐、会话、消息、动态、管理端全部来自真实 v1 API。

v1.1 起（用户新需求）：主应用是**固定尺寸面板 + 仅 `#main` 内部滚动**（桌面 430×min(880, 视口−48)，移动全屏）；另提供独立的宽屏**算法调试台 `/lab.html`**（仅管理员、只读调试、`docs/v1/LAB.md`）。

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
| `lab.html` | 算法调试台页面壳（固定 header + 左侧固定 nav + 右侧 `.lab-content`；无 inline script/handler） |
| `css/lab.css` | 调试台独立样式（固定视口 `100dvh` + 内部滚动；桌面宽屏、窄屏堆叠；表格/进度条/JSON 区） |
| `js/lab.js` | 调试台逻辑（自包含：`/api/me` 鉴权、admin-only 数据、五区渲染、hash 分区、复制 raw、演示登录/退出；导出纯函数供自测） |
| `qa/selftest.js` | Node 18+ 无依赖自测（mock fetch + 纯模板/路由/静态红线检查 + 固定面板/Lab 断言） |
| `README.md` | 本文件 |

## 页面与路由

| 路由 | 页面 | 要点 |
| --- | --- | --- |
| `#/login` | 登录 / 注册 | 演示账号一键登录（`POST /api/auth/demo`）；邮箱密码登录、注册；错误内联提示；逻辑日期在登录前显示「缓存的上次日期 / 登录后显示」（契约无公开日期端点，Lead 已确认） |
| `#/onboarding` | 首轮问卷 | 从 `GET /api/questions` 读取 11 题；按 `kind` 渲染：`likert` 1–7、`slider` 0–1（只显示两端文字标签，不显示数值）、`multi_select` / `multi_select_selected_only`（按 `options` 渲染，遵守 `min_select`/`max_select`）、`open_text`；每题可留空或点「跳过此题」；客户端校验后 `POST /api/questions/answers`；提交后不可编辑；已完成用户访问会跳推荐 |
| `#/recommendations` | 推荐列表 | `GET /api/recommendations`；只显示头像、名字、摘要、标签；没有名次或数字；未完成问卷显示引导；空态 / 错误重试 |
| `#/rec/:candidate_id` | 推荐详情 | `GET /api/recommendations/{id}`；`reasons` 只渲染 `type` + `label`（「可能的共同点 / 可能的互补点」）+ `text`；「开始聊天」→ `POST /api/conversations` → `#/chat/{id}`；另有屏蔽 / 举报入口（便于验收购步骤 8） |
| `#/chats` | 会话列表 | `GET /api/conversations?scope=active`；**完全按服务端顺序呈现**，不在前端重排；卡片 `opacity` 直接来自 `dynamics.opacity`（钳制在 0.20–1.00），好友卡固定 1.00；不隐藏低存在感卡片；轻量状态标签（好友置顶、匹配中、你开启/对方关闭等）；每 2 秒轮询 |
| `#/chat/:conversation_id` | 聊天 | 首屏 `GET /api/conversations/{id}` + `GET /messages?after_seq=0` + `GET /topics`；之后每 1.2 秒轮询 `GET /messages?after_seq=<已见最大 seq>` 与 card；按 `seq` 排序、按 `id` 去重合并；`POST /messages` 发送（Enter 发送 / Shift+Enter 换行，正文 1–2000 字）；账号级匹配开关（`PUT /api/me/matching-enabled`）、好友申请/接受/婉拒/收回、隐藏/结束/恢复、屏蔽/举报（确认弹层）、话题填入、`切换为对方视角（演示）` |
| `#/contacts` | 通讯录 | `GET /api/contacts`；好友列表 + 发消息 |
| `#/history` | 历史恢复 | `GET /api/conversations?scope=history`；显示已隐藏 / 已结束 + 最后消息；`POST /restore` 后可回会话列表；恢复屏不应用卡片淡化，保持可读 |
| `#/me` | 我的 | 只读公开摘要（标签 + 一句话）、已答 / 跳过题数、关系预期（`open / friend_only / romance_only`，`PUT`）、「更想认识」相近↔互补滑块（`PUT /me/matching-preference`，只显示文字标签，不显示数值）、只读屏蔽列表（`GET /me/blocks`）、历史 / 问卷 / 管理员入口（is_admin）、退出登录 |
| `#/admin` | 管理端 | 仅 `is_admin`；非管理员显示无权限页且不请求管理 API。`GET /api/admin/state`：逻辑日期、会话状态 / 匹配开关 / 动态值（仅管理端）；运行本日结算 `POST /admin/settlement`；时间旅行 +1 天 `POST /admin/time-travel`（只改日期，不自动结算）→ 刷新；重置 `POST /admin/reset` → 回登录；最近 jobs 日志按 canonical outcome 五值展示标签、counts 与逐会话明细；页面顶部提供「打开算法调试台（宽屏）」入口（新标签） |
| `/lab.html`（独立页面，非 hash 路由） | 算法调试台（v1.1） | 仅管理员：`/api/me` 判定 `is_admin` 后才请求 `/api/admin/lab/*`；五区：画像 / 匹配 / 会话 / 抽取 / 参数与维度；固定视口 + 内部滚动；未登录 401 / 非管理员 403 只显示提示 +「以林夏演示登录」+ 返回主应用，不渲染任何调试数据 |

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

### 3. 匹配开关 / 好友 / 可见性 / 安全

- 匹配：账号级开关 `PUT /api/me/matching-enabled`（默认开启，可随时关闭/开启），聊天页与「我的」均可切换；文案说明只更新开启者自己的画像、会话动态需要双方都开启、重新开启会补算结算窗口内关闭期间的消息、普通聊天照常。旧 `PUT/DELETE /conversations/{id}/match-consent` 仅作兼容别名。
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

- canonical 五值：`processed`（已处理）/ `skipped_no_messages`（无新消息 · 跳过）/ `skipped_not_effective`（未开启匹配 · 不抽取）/ `frozen`（冻结 · 不更新）/ `failed`（处理失败）；样式类 `outcome-chip--<code>` 与 `views.js → OUTCOME_LABELS` 一致。
- 每个 job 显示：id / job_type（如 `daily_settlement`）/ day / status / 完成时间；五个 count chip —— 后端最终形状（QA #2 修复后）在 `counts` **顶层**直接给 canonical 五值（0 值补齐）并保留 `counts.outcome_totals` 同值别名，另有 `counts.conversations_total`，内部引擎诊断移入 `counts.diagnostics`（`settled` / `skipped_no_consent` 等不再出现在顶层）。前端 `countsFor()` 优先读取 `outcome_totals`，缺失键回退顶层；因此最终形状与早期形状都能正确显示（双兼容，无需再改前端）；逐会话 outcome 行：`conversation_id` + 参与者名（由 admin state 的 `users` / `conversations` 映射）、consent_effective、message_count、observations_written、dynamics_updated、dynamics_frozen。算法返回的自由文本 `note`（英文内部说明，可能含内部术语）**不在前端渲染**，避免把内部措辞带进验收页面。
- 页面顶部固定 callout：「**未开启匹配不抽取；关闭后停止更新，重新开启会补算窗口内关闭期间的消息，已有派生保留。**」；会话表显示 states、匹配开关（effective / statuses）、friend_state 与 dynamics（presence / opacity / state / computed_for_date）——这些数字只在 `#/admin` 出现。
- 时间旅行只 +1 天（UTC 日期计算，避免本地时区问题），不自动结算；结算与时间旅行后都重新拉取 `/api/me` 与 `/api/admin/state`。重置成功后清空本地状态回登录页。

## v1.1 · 固定面板与内部滚动（Lead 改动的复核结果）

**目标**：桌面 430px 宽 × min(880px, 100dvh−48px) 固定面板居中；移动端占满视口；header / 底部 tabbar / 聊天 composer 固定；只有 `#main`（各 view 的 `.page`）滚动；页面本身不产生 body 级滚动；弹层 sheet 可滚动；toast 不被面板裁剪。

**Lead 基线改动**（已保留并复核）：`css/app.css` 中 `html,body` 高度 100%、`body` 100dvh + `overflow:hidden`；`.app` 为固定 flex column；`.app-frame` flex 容器；`.topbar` / `.tabbar` 改为 `flex: 0 0 auto` 非滚动项；`.page` 成为唯一滚动容器（`flex:1 1 auto; min-height:0; overflow-y:auto`）；聊天页 composer 作为 `.app-frame` 底部 flex 项固定在消息滚动区下方；`js/app.js` 改为 `mainEl()/scrollY()/setScrollY()`、`render()` 用 `lastRouteKey` 保留同路由滚动/切路由回顶、进入聊天滚到底部、`updateChatMessages` 按 `#main` 的 `nearBottom` 判断。这些行为本次未回退。

**复核发现并已修复的 2 个 bug（`v1/web` 内）**：
1. **登录页 / 问卷页不是滚动容器**：`.login-wrap` 与 `.onb-wrap` 原来只是普通块，长内容（演示账号 + 表单、11 题问卷）会被 `.app { overflow:hidden }` 直接裁掉且无法滚动。修复：两者加上 `flex:1 1 auto; min-height:0; overflow-y:auto; overflow-x:hidden; overscroll-behavior:contain; -webkit-overflow-scrolling:touch`，并将登录页外层改为 `<main class="login-wrap" id="main">`，使滚动保持/跳转 `#main` 也覆盖登录页。
2. **小视口被 `min-height:560px` 裁剪**：桌面 `.app` 原有 `min-height:560px` 会让高度不足 608px 的视口溢出并被 `body{overflow:hidden}` 裁掉底部。复核后改为 `min-height:0; max-height:calc(100dvh - 48px)`，高度严格为 `min(880px, 100dvh - 48px)`；这同时与 QA 修订后的静态断言一致（QA 原 `.app min-height:560px` 断言已按 Lead/UX 小视口修复更新为 `max-height: calc(100dvh - 48px)`）。

**其它已确认**：`.sheet` 仍是 `max-height:88vh; overflow-y:auto`（弹层在面板外 fixed 定位，独立滚动）；`#toast-root` 仍 `position:fixed` 于视口底部，不被固定面板裁剪；聊天气泡 `.msg__bubble,.bubble{opacity:1!important}` 未变；`.page--with-nav` 的底部 padding 已由 Lead 调为 24px 配合固定 tabbar。

## v1.1 · 算法调试台 `/lab.html`（仅管理员）

独立桌面控制台，按 `docs/v1/LAB.md` 实现；与主应用同源 Cookie，只调用以下端点：`GET /api/me`、`POST /api/auth/demo`、`POST /api/auth/logout`、`GET /api/admin/lab/meta|users|profile/{id}|recommendations?viewer=|conversations|conversation/{id}`、`POST /api/admin/lab/extract`。**不调用公开推荐 / 会话 / 题库 API 来替代 lab 数据。**

**鉴权与不泄露**：
- 启动先 `GET /api/me`：未登录 → 提示 +「以林夏演示登录」（`POST /api/auth/demo {user_id:'lin'}` 后 reload）+ 主应用登录链接 `/#/login`；已登录但非管理员 → 无权限提示，**不调用** `/api/admin/lab/*`；管理员才并行拉 `/api/admin/lab/meta` + `/users`。
- 运行中任何 lab 接口返回 401 → 清空 meta/users/各区数据回登录提示；403 → 清空数据回无权限提示；两种状态都只渲染提示页，不渲染已缓存数据。顶部始终显示「内部调试数据 · 仅管理员可见 · 不用于用户展示」，成功时右上显示逻辑日期、当前账号、返回用户端 `/`、退出。
- 仅用 `esc()` 转义全部动态文本（含属性），raw JSON 用 `esc(pretty(raw))` 进 `<pre>`；无 inline script / inline handler / 外网资源 / `eval` / `new Function` / `document.write`；`innerHTML` 仅接收经过转义的 `renderContent(state)` / `renderHeader(state)` 输出（selftest 覆盖 XSS fixtures）。

**固定布局**：`html,body{height:100%;overflow:hidden}`；`.lab-root{height:100dvh;display:flex;flex-direction:column;overflow:hidden}`；`.lab-header{flex:0 0 auto}`；`.lab-workspace{flex:1;min-height:0;display:flex;overflow:hidden}`；`.lab-nav{flex:0 0 198px;overflow-y:auto}` 固定左侧；`.lab-content{flex:1;min-height:0;overflow-y:auto}` 唯一内容滚动区；≤860px 时 nav 收为顶部横向滚动条、内容仍独立滚动。长内容不改变控制台尺寸。

**五区内容**（hash 分区：`#profile` / `#match` / `#conversations` / `#extract` / `#params`；切换分区回顶）：
1. **画像**：用户下拉（`/lab/users`）；展示 `public_summary`（标签+一句）、关系预期、matching preference 原始值、coverage / mean_confidence / profile_confidence（数值+进度条）、问卷完成情况、`settled_days`；原始答案表按 `question_id` 升序（题号/答案/记录时间）；维度表 `key / 中文 label / family / layer / value / confidence / n_obs / updated_day`（value/confidence 进度条 + 原始数值），支持按 **family 过滤**；空画像/空答案/空标签均有空态；加载/错误可重试。
2. **匹配**：viewer 下拉 +「刷新调试」；`plan` 参数（`requested_n / user_confidence / explore_ratio / exploit_slots / explore_slots`）与 `plan.items` 顺序（`#1..#n`、mode、score/c/k/pi、gate_reasons code 标签）；候选表：**候选 / gate / rank·mode / in_plan / C / K / S / π / 原因数**，包含全部候选（gate 失败、通过未入 plan、`not_in_plan`、`no_profile` 都可见；`in_plan` 列下方直接显示排除原因中文）；点击行展开：基本信息和 gate、**score 全字段**（`c_raw / c_values / c_traits / k_raw / complement_terms` 等全部键）与 `reasons`（分类 + 文本）。按 Lead 裁决的最终形状：`gate.reasons` 为 `[{code,label}]` 对象数组（并兼容旧字符串）、`score.gate_reasons` / `plan.items[].gate_reasons` 为 code 字符串数组，配合 `meta.gate_reason_labels` 显示中文；未覆盖的 code 原样显示；`excluded_reason` 为 code 字符串并翻译显示。顶部固定提示「内部数值仅管理员调试，不出现在用户端」。
3. **会话**：会话下拉（全部会话，含双方关闭匹配）；`conversation / consent（effective、effective_since、statuses 逐用户开关状态）/ friend_state / states`；**dynamics.stored 与 card 对照表**（presence、opacity、order_key、computed_for_date、is_frozen/frozen_at、a7、l7、mutual_score、last_message_day、silent_days、recency_score、grace_active、created_day；stored=null 时显示明确提示，card 仍展示默认规则），并附 stored/card 原始 JSON 折叠；`features` 表（日期 / status / message_count / behavior_score / quality_score / extraction_ok / observations 数；可展开 `observations` / `behavior` / `conversation_state`，另有 `topics` / `extraction_errors` / extraction_present 等）；消息表（seq / 发件人 / 时间 / eligible / 正文）放在 `.lab-msg-scroll` 固定最大高度内滚动，显示 `message_total` 与 `messages_truncated`。
4. **抽取**：会话下拉 + 日期输入（默认 **T−1**，因为结算窗口是 T−7..T−1；`meta.logical_date` 为 T）；点击「运行抽取预览」→ `POST /api/admin/lab/extract {conversation_id, day}`；展示 `eligible`、`reason`（`conversation_not_effective` / `day_outside_window` / `no_eligible_messages` 中文+code）、`provider`、`message_count`、`message_ids` 数、`validation`（ok + errors）、`persisted:false` 与「**不落库**」说明；raw JSON 放在可滚动 `<pre id="lab-extract-raw">` 中并带「复制 raw JSON」（Clipboard API + textarea 兜底；raw=null 时按钮禁用）。ineligible 时显示 `raw = null` / `validation = null`，不显示误导性成功文案；错误（如 422 day 非法）可重试。
5. **参数与维度**：`meta.engine / logical_date / question_count`；`meta.config` 全量键值表（含常用参数中文说明）；`outcome_values`（canonical 五值 + 中文标签）；`gate_reason_labels` 表；`dimensions` 注册表（key / 中文 label / family / layer / explainable / complement，支持 family 过滤，显示计数）。

**自测**：`node v1/web/qa/selftest.js` 覆盖 lab API（每个端点的方法/路径/body/同源凭据、无公开端点调用、401/403/422/网络错误规范化）、lab hash 路由、`prevDay(T−1)`、`orderCandidates`、gate reasons 对象/字符串兼容、五区模板真实形状 fixtures、XSS 转义、空/错/加载态、raw JSON 转义与复制禁用、固定视口 CSS 断言、无外网/无 inline handler/无 inline script。

## 自测

```bash
node v1/web/qa/selftest.js
```

当前结果：**414 passed, 0 failed**（`ALL CHECKS PASSED`）。所有 JS（`api.js`、`router.js`、`views.js`、`app.js`、`lab.js`）也用 `node --check` 通过。

覆盖（14 组）：`api.js` 全部 40+ 端点的路径 / 方法 / JSON body / `credentials: 'same-origin'` / 无 Bearer / 错误规范化（409/403/500/网络失败/空响应）；`router.js` 解析、守卫、`addDays`（跨月跨年闰年）；`views.js` 转义、头像安全 URL、时间/透明度/标签/文案 helpers；登录、问卷五类题型与 payload 校验、推荐/详情、会话列表（**保持服务端顺序、opacity 逐卡、好友 1.00、地板 0.20、低存在感仍在**）、聊天（消息按 seq 排序、去重、转义、气泡无 opacity、好友禁用隐藏/结束及原因、同意/撤回/好友 pending/隐藏/结束/已结束 composer 禁用、话题）、通讯录/历史/我的（只读、滑块无数值、管理员入口）、管理端（逻辑日期、五类 outcome + counts、callout、管理员专属动态值、非管理员无权限页）、弹层、静态红线（无外网 URL / 无 inline script / 无外部字体图片 / 无 inline event handler / CSS 气泡 opacity 固定 / 仅 api.js 发起 fetch / 全部 `data-action` 有 handler / 表单与 input 接线 / 轮询间隔与 after_seq / 禁出字段与敏感词扫描 / 无旧 outcome 码残留）；**第 13 组主应用固定面板**：`html/body`、`.app`、`.app-frame`、`.page`、`.topbar`、`.tabbar`、`.chat-composer`、`.sheet`、`.toast-root` 的固定/滚动断言，桌面 430×min(880,100dvh−48)、无 560px 小视口裁剪、登录/问卷内滚修复、`mainEl/scrollY/setScrollY` 与路由回顶/聊天滚底/气泡 opacity 1；**第 14 组算法调试台**：lab API 13 个调用路径/方法/body/凭据断言与 10 类禁止公开端点断言、401/403/422/网络错误、hash 路由与 `prevDay`、`orderCandidates`、gate reasons 对象/字符串兼容与未覆盖 code 回退、auth/header/登录/无权限/错误提示（不渲染数据）、画像/匹配/会话/抽取/参数与维度五区模板（含真实最终形状 fixtures）、XSS 转义、raw JSON `<pre>` 与复制按钮、固定视口 CSS 断言、无外网/无 inline script/无 inline handler。

自测里的静态禁出词扫描只针对**用户端主应用**（`index.html` / `app.css` / 主应用 JS 与渲染出的用户页面），扫描 `score / confidence / order_key / rank_key / a7 / l7 / percent / 分数 / 百分比 / 置信度 / 原始答案 / 答案` 等词；`/api/questions/answers` 作为接口路径仅存在于 `api.js`。`lab.*` 按 `docs/v1/LAB.md` 故意展示管理员调试字段（原始答案、置信度、内部 C/K/S/π、A7/L7 等），不属于用户端禁出词范围——QA 侧静态断言同样排除 `lab.html/lab.css/lab.js`（redline 已更新）。

## 演示路径（对应 CONTRACT §7.2 验收剧本）

1. `http://127.0.0.1:8000/` → 点 **林夏** 一键登录 → 推荐列表看到候选（顾青柠、白露、温以宁、江晚、陈予安），页面没有分数 / 百分比 / 原始回答。
2. 打开 **顾青柠** → 详情显示「可能的共同点 / 可能的互补点」理由 → 开始聊天 → 进入 `#/chat/c_lin_gu`（匹配默认双方开启，可直接聊）。
3. 林夏在聊天页或「我的」关闭/开启匹配（账号级）→ 状态即时反映到所有会话；关闭时自己的画像不更新，会话动态仅在双方都开启时更新。另一个无痕窗口 / 浏览器用 **顾青柠** 一键登录可看到对方开关状态；1.2 秒内看到新消息。也可在聊天页点「切换为对方视角（演示）」走同一路径（仅种子账号可用）。
4. 重新开启匹配后到管理页运行结算：结算窗口内关闭期间的消息会被补算；已有画像证据/日特征保留。
5. 林夏 `#/chats`：周屿高存在感在前、苏小满更淡但仍在、许青禾好友置顶且不淡化、陆澈为普通 active 动态；进入任一会话，聊天气泡不淡化。
6. 好友：与任意推荐对象开始聊天 → 发起好友申请 → 对方账号接受 → 通讯录出现；会话置顶不淡化、从推荐移除；好友会话隐藏 / 结束按钮禁用并说明原因（服务端 409 同样优雅提示）。
7. 任一会话：隐藏 → 主列表消失 → 历史恢复出现 → 恢复回主列表；结束同理。
8. 推荐详情或聊天里屏蔽某候选 → 推荐列表刷新后该人消失；会话仍可打开、可发消息；「我的 › 已屏蔽」只读。
9. 我的：关系预期改 `friend_only`；用另一候选账号（或管理端 / 直接注册）设 `romance_only` 验证互不推荐；聊天仍可正常。
10. 用林夏进 `#/admin`：查看逻辑日期与 jobs；点「运行本日结算」可重复运行（幂等，看新 job 的 counts / outcomes）；点「时间旅行 +1 天」后再点「运行本日结算」，回会话列表看低存在感卡片更淡；「重置演示数据」→ 回登录页。
11. 登录页「注册新账号」→ 问卷 11 题（可跳过）→ 我的只读画像 → 推荐 → 开聊；没有修改画像入口。
12. 全局：页面与静态文案不出现分数 / 百分比 / 原始回答；字号与布局 390px 优先，桌面为居中 430px 固定面板（高度 min(880, 视口−48)，仅 `#main` 内滚，body 不滚动）；长登录页/问卷可内滚，header/tabbar/聊天 composer 固定，弹层可滚。
13. **算法调试台**：林夏登录后在 `#/admin` 顶部点「打开算法调试台（宽屏）」（新标签 `/lab.html`）；首次未登录点「以林夏演示登录」后自动 reload。依次看五区：画像（林夏 10 条原始答案/26 条维度/进度条 + family 过滤）→ 匹配（plan 顺序、候选表点击 `顾青柠` 展开 score 全字段与 reasons；`许青禾` 显示已是好友/已有会话；`白露` 等显示未进入 plan 原因）→ 会话（`c_lin_zhou`：consent / stored vs card / A7·L7·mutual·recency·silent·grace / 展开 features / 消息 eligible；`c_lin_lu` 也有 stored dynamics）→ 抽取（选 `c_lin_zhou`，日期保持默认 T−1 → 运行，eligible=true/local/raw JSON/复制；改成 T → `day_outside_window`，raw=null 且复制禁用）→ 参数与维度（config 参数表、41 维度、gate 标签、canonical outcomes）。非管理员/未登录只显示提示与演示登录，不显示任何调试数据。

## 已知限制 / 说明

- **同源依赖**：必须通过 `python v1/run.py` 同源访问；没有 mock 回退，后端未启动时登录页会显示加载失败并可重试。静态前端自测不依赖后端（mock fetch），但完整体验依赖 v1 后端 / engine。
- **算法调试台（Lab）**：`/lab.html` 是独立管理员控制台，**故意展示**原始答案、coverage/confidence、C/K/S/π、A7/L7 等内部调试字段；它只调用 `/api/admin/lab/*`（外加 `/api/me`、`/api/auth/demo`、`/api/auth/logout`），未登录 401 / 非管理员 403 时只显示登录/无权限提示，不渲染数据。用户端主应用/公共 API 的禁出词红线和聊天气泡不淡化保持不变。调试台登录仅用于本地演示（林夏一键登录后 reload）；正式验收请走主应用登录管理员账号。
- **Lab 固定面板**：`html,body{overflow:hidden}` + `.lab-root{height:100dvh}` + 固定 header / 左侧 nav / 右侧 `.lab-content` 独立滚动；≤860px 时 nav 横向滚动、内容仍独立滚动；消息表 `.lab-msg-scroll` 固定 `max-height:340px` 内滚；raw JSON `<pre>` 自己的滚动区；长内容不会改变面板高度。
- **Lab 与主应用关系**：入口只在管理员 `#/admin` 页面顶部（新标签打开）；`#/me` 的非管理员不显示 `/lab.html`；Lab 内不请求公开推荐/会话/题库接口来替代 lab 数据；Lab 的抽取预览不落库（`persisted:false`）。
- **Lab 形状口径**：按 Lead 裁决与 api-architect 最终形状实现——`candidates[].gate.reasons` 为 `[{code,label}]` 对象数组（同时兼容旧字符串），`excluded_reason` 为 code 字符串，`plan.items[].gate_reasons`/`score.gate_reasons` 为 code 字符串数组并用 `meta.gate_reason_labels` 映射；`extract` 默认日期取 T−1（结算窗口 T−7..T−1），选 T 会显示 `day_outside_window`；`extract` 的 `day:""` 后端按 422 处理，前端不会发送空日期。若后端字段再变，只需同步 `lab.js` 的对应渲染块与 selftest fixtures。
- **浏览器目视验收**：本会话 headless Edge 未产出画面（环境限制）；固定面板在真实桌面/移动浏览器的触屏、滚动惯性、弹层层级与双窗口实时观感仍建议按「演示路径」人工过一遍。静态断言已覆盖面板/滚动 CSS、`#main` 滚动逻辑、登录/问卷内滚修复与 Lab 结构。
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
- **v1.1 Lab 联调记录（真实后端，临时 DB / 8140 端口）**：`/lab.html`、`/css/lab.css`、`/js/lab.js` 静态 200（text/html、text/css、text/javascript）；未登录 `GET /api/admin/lab/meta` → 401；林夏登录后 7 个 lab 端点全 200：`meta`（engine `algo-ref.v1`、41 维度、14 个 gate 标签、68 个 config 键）、`users`（10 位；lin：answers 10、entries 26、coverage 1.0、confidence 0.781）、`profile/lin`、`recommendations?viewer=lin`（plan.items=`bai,chen,jiang,wen,gu` 与公开顺序一致、candidates 9、`gate.reasons` 为 `[{code,label}]` 对象、`excluded_reason` code 字符串、gu 有完整 score 字段与 3 条 reasons、xu 通过 `friend`/`existing_chat` gate 且 score=null）、`conversations`（4 个，含好友/未生效状态）、`conversation/c_lin_zhou`（stored 含 a7=0.6/l7=0.7/mutual=0.4/recency=0.8/silent=1/grace=false、card 0.9541/0.9633/active、features 6 条、messages 21 条且 eligible 全 true）、`conversation/c_lin_lu`（stored=null、card default 0.5/1.0、messages 2 且 eligible 全 false）；`extract` 对 zhou 的 T−1（2026-12-25）→ eligible true/local/4 条消息/raw schema_version+observations+conversation_state+topics/validation ok/persisted false；对 T（2026-12-26）→ eligible false/`day_outside_window`/raw null/validation null；对 lu → `conversation_not_effective`。注册普通用户后 `lab/meta`、`lab/users` → 403 `admin_required`。用真实响应驱动空运行的 `lab.js` 五区模板（含展开 score/features、ineligible extract、参数页）均无 `undefined/NaN/[object Object]`，profile/match/conversation/extract/params 关键内容与字段均出现；QA 后端 33 tests 与 lab e2e 9 项、frontend_static 5 项已通过（api-architect/redline 反馈），redline 修正两条陈旧静态断言后全量复跑。
