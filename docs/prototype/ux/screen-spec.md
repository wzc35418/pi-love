# pi-love 页面规格与组件说明（Screen Spec）

> 配套：[ux-flow.md](ux-flow.md)（流程、状态机、演示脚本、文案原则、已知偏差）、[prototype/web/README.md](../../../prototype/web/README.md)（打开方式、mock 字段、DTO 对齐、自测）。
>
> 版本：`prototype/web` `2026.06.08-demo.3`（对齐 `docs/prototype/api` **1.1.1-prototype**：字段名 / 枚举不变，1.1.1 为 task-8 描述与示例对齐；含 Lead task-7 决策、task-9 收尾与独立审查修复）。实现以 `prototype/web/js/views.js`（HTML）、`js/store.js`（状态规则 + DTO）、`js/app.js`（路由 + 事件）、`css/app.css`（样式）为准。

---

## 1. 设计系统

### 1.1 关键词

温和（warm）· 克制（restrained）· 干净（clean）· 不猎奇、不游戏化、不过度浪漫化 · 移动端 390px 优先。

### 1.2 颜色 Token（`css/app.css → :root`）

| Token | 值 | 用途 |
| --- | --- | --- |
| `--bg` / `--surface` / `--surface-2` | `#F7F4EF` / `#FFFDFA` / `#F4EFE8` | 暖纸底 / 卡片、弹层、输入框 / 次级底（话题、提示条） |
| `--ink` / `--ink-2` / `--ink-3` / `--ink-4` | `#2E2A26` / `#5F5850` / `#857C71` / `#A79E92` | 主文字 / 正文次级 / 辅助 / 占位 |
| `--line` / `--line-soft` | `#E8E0D5` / `#F0EAE2` | 描边 / 轻分隔 |
| `--rose` / `--rose-deep` / `--rose-soft` / `--rose-softer` | `#A7685D` / `#8E574D` / `#F2E3DE` / `#F8EFEC` | 主强调（陶土玫瑰）：主按钮、激活 tab、选中、自己气泡 |
| `--sage` / `--sage-deep` / `--sage-soft` | `#6F8B77` / `#587163` / `#E8EFE7` | 鼠尾草绿：好友、生效 / 已同意、共同点 |
| `--amber` / `--amber-deep` / `--amber-soft` | `#A98552` / `#8B6B3E` / `#F5EBDC` | 沙金：等待对方、可能的互补点、宽限 / 提示 |
| `--mist` / `--mist-deep` / `--mist-soft` | `#6D7F8E` / `#566876` / `#E9EEF2` | 雾蓝灰：撤回 / 冻结、中性提示 |
| `--clay` / `--clay-soft` | `#A9695C` / `#F4E5E0` | 低饱和陶土红：屏蔽 / 安全 / 失败状态 |

正文 / 正文次级对比度 ≥ 4.5:1；`--ink-3` 仅辅助说明。淡化卡片由设计降低对比度，hover / 键盘聚焦恢复 `opacity: 1`。头像 tones：`tone-rose / sage / sand / mist / lilac / clay`，柔和渐变 + 衬线单字；无照片 / 外部图片。

### 1.3 字体、间距、圆角、动效

- sans：`-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", sans-serif`；serif：`"Iowan Old Style", "Palatino Linotype", Palatino, Georgia, "Songti SC", "STSong", "Noto Serif CJK SC", "SimSun", serif`。不加载外部字体。
- 字号：正文 15px/1.68；页面标题 25px（管理端 24px）；问题 23px；品牌 42px；详情姓名 23px；提示 11–13px。
- 间距：页面水平 18px（≤360px 为 14px）；主页面底部 112px、子页 48px、聊天 132px；卡片内边距 16–18px。
- 圆角：大卡 / 弹层 24px、卡片 20px、小卡 / 输入 16px、小元素 12px、按钮胶囊 999px。
- 阴影：卡片 `0 1px 2px rgba(46,42,38,.03), 0 10px 26px rgba(46,42,38,.05)`；浮层更重；动效 0.22–0.24s，`prefers-reduced-motion` 近似关闭。
- 外壳：`#app` `max-width: 430px` 居中（管理端 860px）；桌面端暖灰渐变背景 + 轻外阴影。

### 1.4 图标

`views.js → ICONS` 内联 SVG（`viewBox 0 0 24 24`、`stroke-width 1.6`、圆头圆角）：`back / chevron / more / send / sparkle / chat / people / user / lock / leaf / clock / shield / flag / eyeOff / archive / check / plus / arrowRight / info / calendar / refresh / switch / ban`。无图标字体 / 外部资源。

### 1.5 透明度映射（仅会话列表卡片）

```text
opacity = 0.20 + 0.80 × presence              （仅 .conv-wrap 内联 style）
presence 地板 0.15；卡片透明度最低 0.32（地板映射：0.20 + 0.80 × 0.15；静默 1–2 天约 0.33、3 天起 0.32）
未进入匹配（default，无 dynamics 行）：presence 0.50 / opacity 1.00（不淡化）
好友（friend）：presence 1.00 / opacity 1.00（始终置顶）
宽限期（active 且 结算日 − created_day < 3）：presence ≥ 0.60
冻结（frozen）：保留最后一次结算的 presence / opacity（存储值；卡片显示同值）
即时 recency 视图可能低于存储基线（沈知夏初始显示 0.920/0.94 vs 存储 0.956/0.97；日推进衰减大于新消息抬升；结算后对齐）
```

- `.conv-wrap:hover` / `:focus-within` → `opacity: 1`。
- 聊天页 `.bubble { opacity: 1; }`；消息流、横幅、输入栏不因存在感淡化。
- 用户端不显示 presence / opacity 数值；管理端显示内部值（3 位 / 2 位小数）。

### 1.6 更想认识滑块（新增）

- `.pref-slider`：两端标签「更想认识相近的人 / 更想认识互补的人」+ `.pref-range`（`input[type=range]`，`min=0 max=1 step=0.1`，`accent` 由自定义 thumb / track 实现）+ `.pref-slider__now` 当前值文字。
- 值映射 `matching_preference.stated_similarity`：0 更想相近 · 0.5 中性 · 1 更想互补；文案「更想认识相近的人 / 略偏相近 / 都可以，看缘分（中性）/ 略偏互补 / 更想认识互补的人」（不显示数值）。
- 交互：拖动时 `input` 只更新标签文字；松手 `change` → `actions.setMatchingPreference(me, value)` → 重渲染 + toast「已记下，只作参考。」；值越界拒绝（0–1 外）。只作参考，不改变推荐 / 画像 / 理由，不展示给他人。

---

## 2. 全局外壳与通用组件

### 2.1 应用壳

- 主页面：`.topbar`（衬线标题 + 可选副标题 + 账号 chip）；底部 `.tabbar`（推荐 / 会话 / 通讯录 / 我的；当前项玫瑰色 + 小圆点）。
- 子页面：`.topbar--compact`（返回圆形按钮 + 标题 + 可选右项）；无 tabbar。
- 聊天页：吸顶 `.chat-top`（返回 → `#/chats`、头像、姓名、状态副文案、⋯）+ `.chat-tools`（同意 chip + 好友 chip）；`<main class="page page--chat">`；底部固定 `.composer`（textarea 自动增高 ≤96px + 发送圆钮 + Enter 提示）；页面 `padding-bottom: 132px`。
- 管理端：`.admin-top`（标题 + 今天 chip + 返回 / 去登录）+ `.admin-main` 分区（`.admin-section`）。

### 2.2 组件清单

| 组件 | 类 / 结构 | 说明 |
| --- | --- | --- |
| 按钮 | `.btn` + `--block / --sm / --ghost / --soft / --sage / --sage-soft / --quiet / --danger / --text-danger` | 主操作玫瑰深底；次级 ghost；安静 quiet；安全 / 危险低饱和 clay |
| 图标按钮 / 账号 chip | `.iconbtn`、`--plain`；`.account-chip` | 40px 圆形；小头像 + 姓名 + 演示账号标记 |
| 头像 | `.avatar` + `--sm(36) / --md(46) / --lg(60) / --xl(82)` + `tone-*`；`.presence-avatar` | 首字；右下状态点：好友=沙金、低存在感=灰、其余=鼠尾草 |
| 卡片 | `.card` / `--soft` / `--tight` | 白底、轻描边、20px 圆角、柔阴影 |
| 胶囊 / 徽标 | `.chip` + 色变；`.tag`；`.badge` + `--friend / --wait / --frozen / --quiet` | 状态提示（`badge--blocked` 仅用于安全相关展示） |
| 通知条 | `.banner` + `--frozen / --friend / --low / --blocked` | 聊天页：屏蔽说明（无按钮）、好友邀请（接收 / 发出）、撤回 / 重同意冻结说明、未生效说明、低存在感提醒 |
| 空状态 | `.empty` | 图标圆 + 标题 + 说明 + 可选按钮 |
| 话题卡 | `.topics` / `.topic` | 3 条；点选填入输入框；可收起 / 展开 |
| 消息气泡 | `.msg--me / .msg--peer / .msg--system`；`.bubble`；`.msg__meta`；`.chat-date` | 自己右对齐玫瑰浅底；对方左对齐白底 + 小头像；系统居中胶囊小字；始终 `opacity:1` |
| 底部弹层 | `.scrim` + `.sheet`（`role="dialog" aria-modal="true"`） | 顶部圆角 24px、拖拽手柄、标题 19px、正文 13px、备注、按钮；点遮罩关闭 |
| Toast | `#toast-root` → `.toast` | 底部 104px 居中，3s 自动消失，`role="status"` |
| 问题选项 | `.opt`、`.opt--multi`、`.opt__mark`、`.opt--selected` | 单选 / 多选卡片，自定义勾选 mark，`role="radio|checkbox"` + `aria-checked` |
| 关系预期 | `.seg` / `.seg__opt` / `.seg__radio` / `.seg__label` / `.seg__hint` / `.seg__flag` | radiogroup；明确条件 / 仅作参考 |
| 更想认识 | `.pref-slider` / `.pref-range` / `.pref-slider__ends` / `.pref-slider__now` | 滑块 0–1（step 0.1），见 §1.6 |
| 举报原因 / 复选 | `.choice` / `.choice--on` / `.choice__mark` | 复选，`role="checkbox"` + `aria-checked` |
| 字段 | `.field`、`.field-label` | 举报补充、备注 |

---

## 3. 路由、渲染与交互约定

### 3.1 路由表

| Hash | 名称 | 守卫 / 备注 |
| --- | --- | --- |
| `#/login` | login | 已登录 → 推荐（未 onboard → 问题树）；不要求登录 |
| `#/onboarding` | onboarding | 需登录；已完成 → `#/profile`；未完成时其他页面重定向到此 |
| `#/profile` | profile | 需登录 + 已完成首轮（B 种子已完成） |
| `#/recommendations` | recommendations | 需登录 + 已完成 |
| `#/rec/:peerId` | rec | 同上；不存在 / 自己 / 被 block / 被 report → 推荐（toast） |
| `#/chats` | chats | 需登录 + 已完成 |
| `#/chat/:convId` | chat | 需登录 + 已完成；不存在 / 非参与者 → 会话（toast） |
| `#/contacts` | contacts | 需登录 + 已完成 |
| `#/me` | me | 需登录 + 已完成 |
| `#/history` | history | 需登录 + 已完成 |
| `#/admin` | admin | 不要求登录；始终可访问；可返回用户端 / 去登录 |
| 其他 | — | 回登录 |

### 3.2 渲染与事件

- `views.js` 是纯函数 `(route, state, ui) → HTML 字符串`；每次状态变化后 `app.js` 重渲染 `#app`、`#overlay-root`、`#toast-root` 并更新 title。
- 事件：`[data-action]` 点击委托；`input` 监听聊天草稿 / 举报补充 / **更想认识滑块（只更新标签）**；`change` 监听滑块（持久化 + 重渲染 + toast）；`keydown` 监听聊天 Enter 发送（IME 组合中不触发）、Shift+Enter 换行；`hashchange` 关闭弹层并重渲染。
- 滚动：路由切换回顶部（进聊天到底部）；发消息 / 点话题滚到底并聚焦；管理端结算 / 推进并结算滚到 `#admin-runs`；问题树下一题 / 上一题回顶部。
- 持久化：每次 action 写 `localStorage['pi-love-proto-v1']`（整棵 state）；version 不匹配（`2026.06.08-demo.3`）重置种子；`localStorage` 不可用则内存状态。
- 兜底：action 抛错 → console.error + toast「这一步没有成功，可以再试一次。」；所有输入经 `esc()` 转义。
- 弹层白名单：`account / reset / consent / confirm-revoke / friend / more / confirm-hide / confirm-end / confirm-block / report`。`data-action` 全部在 `app.js` 有 handler（自测检查）。

---

## 4. 页面规格

### 4.1 登录页 `#/login`

- **结构**：hero（orb + `pi·love` + 「从彼此在意的事开始，慢慢认识。」+ 「不按条件筛选，也不给人打分」）；演示账号卡（林夏 A / 周屿 B，带头像、说明、箭头）；提示框；底部「管理端（演示）」+「重新载入种子数据」+ 本地原型说明。
- **交互**：点账号 → `login` → 未完成首轮去 `#/onboarding`，否则 `#/recommendations`；重置打开 reset 弹层。
- **数据**：`MOCK.users.u_a/u_b`。

### 4.2 问题树 `#/onboarding`

- **结构**：顶部品牌 + 「先跳过这一轮」；进度「第 N 题 / 共 11 题」+ family + 2px 进度条；题目（衬线 23px，首题含「这一轮 · 固定问题」与 intro）；选项卡；底部「上一题 / 跳过这题」+ 主按钮「下一题」/「完成这一轮」（未选禁用）。
- **状态 / 交互**：选择 → `onboardingSelect`（多选最多 4，单选替换）；「下一题」→ 前进，最后一题完成并 `buildProfileFromAnswers` → `#/profile`；「跳过这题」→ 标记 skipped、删除答案、前进；「先跳过这一轮」→ 用已答完成；「上一题」可回看 / 改选；已完成者进入会被重定向画像，无重答入口。
- **数据**：`state.onboarding[me] = {index, answers, skipped, completed}`；`state.profiles.u_a`。
- **A11y**：进度条 `role="progressbar"` + aria-value*；选项组 `role="radiogroup"` / `"group"`；真 `<button>`。
- **注意**：11 题与选项为 **UI 示意**（非 API / 算法 seed）；未实现 API 的滑块题型（见 §9）。

### 4.3 画像摘要 `#/profile`

- **结构**：子页顶栏（返回 `#/me`）；hero（头像 + 姓名 + 只读说明）；摘要卡（模板句 + 锁图标只读说明）；三组标签卡「你看重的 / 让你眼睛一亮的事 / 你相处的方式」（values / interests / style；空组显示「还没聊到。之后的日子还长。」）；两个说明框；主按钮「去看看为你留的人」→ 推荐 +「回到我的」。
- **状态**：完整 / 部分 / 全跳过（全空「还有很多地方，等以后慢慢了解。」）；无 input / textarea / contenteditable / 编辑按钮；不渲染 raw answers / traits key / 数字。
- **数据**：`profileOf(state, me)` → `{line, tags, traits, groups:{values, interests, style}}`；B 为种子 `MOCK.profiles.u_b`。

### 4.4 推荐列表 `#/recommendations`

- **结构**：顶栏（标题 + 账号 chip）；引导句；硬条件提示（仅明确关系预期时：沙金提示框）；`.rec-card`（头像 60px、姓名、简介 ≤2 行、前 3 个公开标签；脚：左「先看看为什么」+ 右「私聊」按钮）；底部说明；空状态。
- **状态**：候选来自 `seedRecs[me]`，过滤：已有会话、好友、block 任一方向、report 任一方向、关系预期硬冲突；点「私聊」→ `ensureConversation`（blocked pair 不新建）→ `#/chat/:id`；该候选从双方推荐池消失。不显示人数 / 名次 / 百分比 / 分数。
- **数据**：`listRecommendations`；`api.recommendationList`。

### 4.5 推荐详情 `#/rec/:peerId`

- **结构**：子页顶栏「看看 TA」；hero（头像 82px + 姓名 23px + 简介）；全部标签 chip；分区「为什么会把 TA 留给你」+「只给理由，不给分数」；理由列表（`.reason--common` 绿条 + 叶；`.reason--complement` 沙金条 + sparkle；label + text）；有互补时说明「互补是不是真的成立，还要看聊起来的感觉。」；无理由时 `.reasons-empty` 显示 `note`；说明框（不敏感线索、没有数字也没有排名）；「不想再看到 TA？」[屏蔽][举报]（`from=detail`）；说明框（可直接开聊、无需对方先同意、双方同意才进入匹配）；sticky 主按钮「和 TA 聊聊」/「继续和 TA 聊」→ `ensureConversation` → 聊天 +「先回到推荐」。
- **理由生成**（`buildReasons`）：
  1. `myTraits` 为空 → `reasons=[]`、`note=noTraits`；
  2. 共同点：按 `values → interests → 其余(style/pace/cognition)`，从 `peerTraits` 顺序找「我也有且模板存在」的 key，每家族 ≤1、共 ≤2，`{type:'common', label:'可能的共同点', text}`；
  3. 互补：4 组对称模式（兴趣：户外/探索 ↔ 窝在家/独处/休息/手作；表达：直接 ↔ 委婉/先听/观察；节奏：即兴/看心情 ↔ 慢性/固定；人群：热络/社交 ↔ 独处/一对一/宅），两侧分别落在两端 → 取第一条 `{type:'complement', label:'可能的互补点', text}`（仅 1 条、不使用价值观 / 认知）；
  4. 无理由且已有答案 → `note=noCommonOrComplement`；文案无数字、无原始答案、无敏感维度。
- **状态**：被 block / report 的候选由路由守卫挡回推荐；已有会话时 CTA 变「继续和 X 聊」；未知 peer 回推荐。

### 4.6 会话列表 `#/chats`

- **结构**：顶栏；引导句「会话按好友关系与存在感排序。卡片可能会变淡，但不会消失；最低也会留在这里。」；`.conv-list`：每项 `.conv-wrap`（`style="opacity:X"`）包住 `<a class="conv-card">`：
  - `.presence-avatar`（头像 46px + 状态点：好友沙金 / `presence<0.42` 灰 / 其他鼠尾草）；
  - 顶行姓名 + 徽标 + 时间（今天 HH:MM / 昨天 / 日期）；
  - 预览（最后消息 1 行；无消息「还没有消息，和 TA 打个招呼吧。」）；
  - 副文案优先级：好友 → 锁「一直保留，不会被淡化」；`effective && frozen` → 时钟「下一次结算后恢复更新；聊天照常」；任一方撤回 → 时钟「动态停在撤回前，聊天照常」；`effective && presence<0.42` → 叶子「安静了一阵，仍在这里；主动说句话，会让它亮一点」；非 effective → 信息「只是普通聊天，不进入匹配」；
  - 徽标（非好友）：`effective && frozen` →「已重新同意 · 待结算恢复」；任一方 revoked →「已撤回 · 不再更新」；`effective && dynamicsState !== 'active'` →「未进入结算」；单方同意 →「等待对方同意 / 对方已同意，等你」；好友邀请 pending →「对方想加你好友 / 好友邀请 · 等回应」；好友 →「好友 · 置顶」。
  - 列表脚说明「顺序和透明度会随每天的结算轻轻变化。再安静，也只会很低存在感，不会自动消失。」+ 历史恢复提示。
- **排序**（R1 / API 1.1.1-prototype T10）：好友置顶（`pinned`）→ 卡片显示 `presence` 降序 → **最新消息时间降序（`lastMessageTime`：仅 `messages` 的时间，不含系统事件 / `created_day`；无消息视为最旧）** → `convId` 升序。`lastActivity`（`lastActivityKey`：消息 + 系统事件，回退 `created_day`）仅用于通讯录 / 历史恢复 / 我的页同意记录排序。**隐藏 / 结束不在此列表**；**被 block 的会话仍在此列表**（block 不隐藏）；被对方 block 也不提示。刚打开、尚未发首条消息的新会话排在所有有消息的会话之后（如刚打开周屿时排在顾青柠之后；发首条消息后按消息时间参与平局）。
- **透明度**：`style="opacity: it.opacity"`（好友 / default 1.00；active 按存在感；frozen 保留）；hover / focus → 1。
- **数据**：`listChats(state, me)` → `{conv, peerId, peer, pinned, isFriend, friendState, consent, blockedByMe, blockedByOther, presence, opacity, dynamicsState, lastMessage, lastSystemEvent, lastActivity, lastMessageTime, topics}`；`lastMessageTime` 为会话列表平局排序键（无消息为 `null`），`lastActivity` 保留供其他展示 / 排序。

### 4.7 聊天页 `#/chat/:convId`

- **头部**：返回 → `#/chats`（block 不再改变返回目标）；小头像 + 姓名 + 好友 badge；副文案：好友「好友 · 一直保留」→ 已屏蔽「已屏蔽 · 匹配已排除」→ 任一方撤回「聊天照常 · 动态已冻结」→ `effective && frozen`「已重新同意 · 待下次结算恢复」→ `effective`「双方已同意 · 进入匹配」→ 否则「普通聊天」；右侧 ⋯；`.chat-tools`：同意 chip（§5.1）+ 好友 chip（加好友 / 等回应 / 对方想加你 / 好友）。
- **横幅**（可多条）：
  - 已屏蔽（仅屏蔽方可见）：`banner--blocked`「你已屏蔽对方」+「对方不会收到通知。你们不会再出现在彼此的推荐里，匹配底线也会排除这段关系。会话和消息都会保留，普通聊天照常；48 小时演示内不提供解除屏蔽。」**无按钮**；
  - 好友邀请 pending_in：`banner--friend`「X 想和你成为好友」+ 说明 + [好呀，成为好友] [先不了]；
  - pending_out：中性时钟 banner「好友邀请已发出，等对方回应」+ [切换为 X]（演示账号）/ [收回邀请]；
  - 任一方撤回（非好友）：`banner--frozen`「你已撤回匹配同意 / 对方已撤回匹配同意」+ 冻结说明 + [重新同意 / 查看同意设置]；
  - `effective && frozen`（非好友）：`banner--frozen`「双方已重新同意」+「下一次结算后恢复更新，只处理此后的新消息；撤回期间的消息不补算。在那之前，动态仍停在撤回前。普通聊天照常。」+ [看看说明]；
  - 非好友、未生效：中性信息 banner（单方 / 对方同意等你 / 无人同意）+ [看看说明]；
  - 非好友、有效、未冻结、`dyn.presence<0.42`：`banner--low` 叶子说明。
- **话题卡**：默认消息数 ≤4 展开；提示不透露回答 / 画像；3 条 `.topic` 点选 → 写入输入框并聚焦、滚到底（不改消息、不自动发送）。
- **时间线**：消息 + 系统事件按 `seq` 合并；日期分隔；自己 / 对方气泡 + 时间；系统事件居中胶囊。无消息提示。
- **输入栏**：始终可用（block 不禁止发送）；textarea `maxlength=600`、自动增高 ≤96px、Enter 发送 / Shift+Enter 换行 / IME 不触发；placeholder「说点什么…」；hint「Enter 发送 · Shift+Enter 换行」。**没有 disabled 状态**。
- **交互**：发送 → `sendMessage`（`eligible = 双方 granted`）；低存在感 active（有效、未冻结、非好友、发送前 presence<0.42）发送后 toast「已发送。这段对话会先亮一点，下一次结算后正式重算。」；同意 chip → 同意弹层；好友 chip → 好友弹层；⋯ → 更多弹层；被屏蔽时仍可正常查看 / 发送，横幅解释；气泡永不淡化。
- **系统事件**：同意 / 重新同意 / 撤回 / 好友邀请 / 婉拒 / 收回 / 成为好友；隐藏 / 结束 / block / report 不写共享系统事件。

### 4.8 通讯录 `#/contacts`

- **结构**：顶栏 + 引导（成为好友需双方确认；好友会话置顶、一直保留、不再被淡化，彼此不再出现在推荐里）；`.contact` 行（头像 46 + 姓名 + 好友 badge + 简介 1 行 + 「发消息」）；列表脚；空状态。
- **规则**：`friend.status === 'friends'` 的会话（**不因 block 而移除**）；按 `lastActivityKey`（消息 + 系统事件，回退 `created_day`）降序——通讯录排序不属 T10 会话契约；不展示同意状态。

### 4.9 我的 `#/me`

- **结构**：顶栏 + 账号 chip；`.me-head`；入口「画像摘要」；分区「关系预期」（三个 `.seg__opt`，默认顺其自然（仅作参考）；明确项提示会成硬条件；点选 → `setExpectation` + toast + 审计）；分区「更想认识」（**滑块**：§1.6；说明「只是一个轻轻的倾向（更想相近 ↔ 更想互补，默认中性）：最终会由你的互动慢慢决定，不改变这里的推荐结果。」，不显示数值）；分区「隐私与同意记录」（按 `lastActivityKey`（消息 + 系统事件）列出参与的全部会话：头像 + 姓名（好友 badge）+ 同意状态文本（§5.2）+ 箭头进聊天；说明「同意按对话、按人记录……撤回后只停止后续更新，不删除、不回溯……普通聊天照常」）；分区「安全与历史」：入口「历史恢复」（仅隐藏 / 结束；描述「被你隐藏或结束的对话，只有你能找回」）+ 只读**屏蔽列表**（`.blocked-row` 头像 + 姓名 +「已屏蔽」；下方说明「屏蔽只影响推荐与匹配 gate，不会隐藏会话，也不禁止发送消息；48 小时演示内不提供解除屏蔽。」，**无解除按钮**）；分区「演示与设置」（切换演示账号 / 进入管理端 / 重置演示数据 / 退出登录）；页脚「本地原型 · 所有数据保存在此浏览器，不会上传。」。
- **数据**：`expectations[me]`、`matching_preference[me]`（`S.matchingPreferenceOf` / `S.statedSimilarityOf`）、`blocks`（by=me）、全部参与会话。

### 4.10 历史恢复 `#/history`

- **结构**：子页顶栏（返回 `#/me`）；引导「这里是你主动隐藏或结束的对话。系统不会把它们自动放回列表，也不会主动把对方再推荐给你——只有你可以恢复。」；`.history-card`：头像 + 姓名 + 徽标（已隐藏 / 已结束）+ 元信息（「你隐藏 / 结束了这段对话 · 日期 时间」）+ 最后消息摘要（≤40 字）+ [恢复到会话列表] [打开聊天]；空状态；底部说明（隐藏 / 结束只是本人选择，不影响对方列表，不通知，不等于举报或屏蔽；恢复后对方不会回到推荐）。
- **规则**：只含本人 `hidden` / `ended`；**不含被 block 的会话**（block 不再隐藏、不改可见性）；`restoreConversation` 仅参与者本人可调用；恢复后不会回到推荐池。
- **数据**：`listHistory(state, me)` → `{conv, convId, peerId, peer, kind:'hidden'|'ended', meta, lastMessage, lastActivity}`。

### 4.11 管理端 `#/admin`

- **结构**：`.admin-top`（标题 + 小字 + 今天 chip + 返回用户端 / 去登录）。
  1. **演示控制** `#admin-controls`：说明；4 个统计（演示日期；本次结算窗口 + 是否已结算；已手动结算次数 + 1 条种子基线；当前会话数）；按钮 [手动结算 · 今天] [推进一天] [推进一天并结算] [重新载入种子数据]；提示框（已结算 → 幂等提示 + 先推进一天；未结算 → 推荐顺序）；种子说明。
  2. **结算日志** `#admin-runs`：说明（outcome 使用契约枚举：processed / skipped_no_messages / skipped_not_effective / frozen / failed；未达有效同意不抽取，撤回且已有动态冻结保留；好友不改变同意、有效同意仍抽取结算、卡片置顶不淡化；屏蔽只影响推荐池与匹配 gate，不改同意 / 动态）。`.run`（最新在前：基线 + 每次手动）：标题（种子基线 / 日期 + 时间，种子 / 手动触发）+ 窗口 + 共 N 段会话 + note + 摘要 chips（仅 >0：处理 / 无新消息 / 未生效跳过 / 撤回冻结 / 失败）；`.log-item`：pair + `.log-chip--<code>` + 行（同意摘要、处理 / 跳过原因、消息计数、未处于有效同意的消息数、窗口外 / 今天新发、宽限说明、派生观察日 a→b；**基线行**：`基线值（内部，仅管理端）：会话列表（林夏）第 N 位；存储存在感 …；存储卡片透明度 …；当前卡片显示存在感 …、卡片显示透明度 …（即时 recency 视图，可能与存储值不同）`；**手动结算分两行**：`存储存在感 … → …；存储卡片透明度 … → …（结算写入的存储值，仅管理端可见）` 与 `会话列表（林夏）：第 N 位不变 / N → M；卡片显示存在感 … → …、卡片显示透明度 … → …（当前显示值，含即时 recency 视图；结算后与存储值对齐，仅管理端可见）`；冻结 / 未生效：`存储存在感 …；存储卡片透明度 …` 与保持第 N 位、卡片显示存在感 / 显示透明度；好友固定行；隐藏 / 结束 / 屏蔽说明）。
  3. **会话门控状态** `#admin-board`：按林夏列表顺序优先；每行 pair + 状态徽标（好友 · 置顶不淡化（匹配同意已撤回冻结）/ 已冻结（停止更新）/ 已进入结算 / 未进入结算（初始 / 宽限期））+ 同意 chips + 有效同意 / 未生效 chip + 好友 status + 存在屏蔽 chip（仅标记；**不再显示 blocked 可见性**）+ 好友邀请 pending + 数值行（各用户列表可见性 active/hidden/ended、派生观察日数、待处理可抽取消息数、**卡片显示值** presence 3 位 / opacity 2 位（存储值见结算日志）、最近结算日）。
  4. **最近同意 / 好友 / 安全事件** `#admin-audit`：最近 12 条倒序。
  5. **口径与红线** `#admin-rules`：9 条编号 + 底部说明：①未双方同意不抽取（`skipped_not_effective`）；②撤回只停止更新；③已有派生保留；④重新同意只处理新消息；⑤好友置顶不淡化 + 好友不改变同意、有效仍抽取 / 结算；⑥淡化只作用卡片 + 未进入匹配不淡化（opacity 1）+ 地板 0.15 / **卡片透明度最低 0.32**（地板映射 0.20 + 0.80 × 0.15；静默 1–2 天约 0.33、3 天起 0.32）+ 即时 recency 视图（可能低于存储基线：沈知夏初始 0.920/0.94 vs 基线存储 0.956/0.97；结算后对齐）；⑦用户端不显示分数 / 答案；⑧演示说明（简化公式 / 占位抽取）；⑨屏蔽只影响推荐池与匹配 gate（不隐藏 / 不禁发 / 48h 不解除 / 不改 consent / 好友 / 可见性 / dynamics；consent.frozen 仅由撤回触发）；底部：本地数据 / 无网络 / 不展示聊天原文 + **日志口径（存储值 vs 卡片显示值 + 沈知夏说明）** + 演示取舍（公式 / 示意题库 / outcome 语义）。
- **交互**：手动结算 → `adminSettle`（幂等：toast + 不新增；否则新增 + toast「已结算 X：处理 N 段，跳过 / 冻结 M 段。日志已更新。」；滚到 `#admin-runs`）；推进一天 → toast；推进一天并结算 → 两步 + toast；重置 → reset 弹层。
- **数据**：`state.runs`、`settled`、`currentDay`、`audit`、全部会话、`rankMap`、`derivedDays`。

---

## 5. 状态 × 文案矩阵

### 5.1 匹配同意（聊天 chip / 卡片徽标 / 聊天横幅 / 弹层备注）

| 我的 / 对方 / effective / frozen | 聊天 chip | 会话卡片徽标 | 聊天横幅 | 同意弹层 stateNote | 我的页隐私记录 |
| --- | --- | --- | --- | --- | --- |
| none / none / false / false | `匹配同意 · 未同意` | （无） | 中性：「这段对话目前只是普通聊天，不进入匹配……」（+ 看看说明） | 「还没有人同意。这段对话目前只是普通聊天，不进入匹配。」 | 「未同意，只是普通聊天」 |
| granted / none | `匹配同意 · 等对方同意`（wait） | `等待对方同意`（amber） | 「你已同意把它用于匹配。等对方也同意后才会生效；在那之前，它只是普通聊天。」 | 「你已同意。等对方也同意后……它只是普通聊天。」 | 「你已同意，等对方同意后才会生效」 |
| none / granted | `匹配同意 · 等你说好` | `对方已同意，等你` | 「对方愿意把这段对话用于匹配。只有你也同意后才会生效；在那之前，它只是普通聊天。」 | 「对方已同意。只有你也同意后……它只是普通聊天。」 | 「对方已同意，等你决定」 |
| granted / granted / true / false | `匹配同意 · 已生效`（ok） | 好友则 `好友 · 置顶`；否则无 | 无（低存在感时可能有低存在感横幅） | 「双方都已同意。新增的消息会进入每日结算；你随时可以撤回。」+ 好友时「好友会话始终置顶、不淡化，但仍按有效同意参与抽取与结算。」 | 「双方已同意，会进入每日结算」（好友：…好友会话始终置顶、不淡化） |
| my revoked / 对方 granted | `匹配同意 · 你已撤回`（frozen） | `已撤回 · 不再更新`（mist）+「动态停在撤回前，聊天照常」 | 冻结 + [重新同意] | 「你已撤回：只停止后续更新……普通聊天照常。」 | 「你已撤回同意：动态停在撤回前，已有画像证据保留；聊天照常」 |
| my granted / 对方 revoked | `匹配同意 · 对方已撤回` | 同上 | 冻结「对方已撤回…」+ [查看同意设置] | 「对方已撤回：…普通聊天照常。」 | 「对方已撤回同意：…」 |
| granted / granted / true / **frozen=true**（重同意未结算） | `匹配同意 · 待下次结算恢复`（frozen） | `已重新同意 · 待结算恢复` +「下一次结算后恢复更新；聊天照常」 | 冻结「双方已重新同意」+「下一次结算后恢复更新，只处理此后的新消息；撤回期间的消息不补算…」+ [看看说明] | 「你们已重新同意。下一次结算后恢复更新；只处理恢复之后的新消息…」 | 「双方已重新同意：下一次结算后恢复更新，只处理此后的新消息」 |
| 好友任意状态 | 同左列（同意状态独立） | `好友 · 置顶`（始终 1.00） | 好友邀请 / 撤回等按状态显示；好友副文案「好友 · 一直保留」 | 好友备注并入 effective / 撤回说明 | 好友 badge + 同意状态文本 |

> **block 不改变以上任何同意状态与 frozen**；被屏蔽方 / 屏蔽方看到的同意 chip 仍按真实 consent 状态显示；屏蔽方额外看到「已屏蔽 · 匹配已排除」副文案与说明横幅。

### 5.2 同意弹层按钮与条件

| 我的状态 | 主要按钮 | 其他 |
| --- | --- | --- |
| none | **同意用于匹配**（shield） | 若对方是演示账号且非自己：「切换为 X 的视角（演示）」；「同意只针对这段对话，和加好友是两件事。只有双方都同意才会生效。」 |
| granted | **撤回同意**（danger）→ `confirm-revoke` | 同上；被 block 与否不影响按钮 |
| revoked | **重新同意**（shield）+ 小字「重新同意后，只处理恢复之后的新消息；撤回期间的消息不补算。」 | 同上 |

- 始终显示「收起」；正文说明：只对这段对话、双方同意才生效、第三方模型结构化抽取（只存结构化特征与置信度，不保存聊天原文）、撤回只停止后续更新且已有部分保留、好友与同意独立。
- **不再**因被屏蔽而禁用同意按钮或显示「解除屏蔽后才能修改」。

### 5.3 好友弹层

| 状态（对当前用户） | 标题 | 按钮 / 备注 |
| --- | --- | --- |
| none | 「加好友需要双方确认」 | 说明成为好友后的效果 + 「加好友和『这段对话用于匹配』是两件事：同意用于匹配不会自动加好友，加了好友也不影响你对匹配同意的选择。」；[发出好友邀请] / [再想想] |
| pending_out | 「好友邀请已发出」 | 等对方确认；对方演示账号时提示切换；[切换为 X 的视角（演示）] / [收回邀请] / 收起 |
| pending_in | 「X 想和你成为好友」 | 成为好友后的效果 + 说明；「你确认后……本原型不支持解除好友，也不支持隐藏或结束好友会话。」；[好呀，成为好友] / [先不了] / 收起 |
| friends | 「你们已经是好友」 | 一直保留、置顶、不淡化、退出推荐；「好友确认和『用于匹配』的同意是两件事，互不影响。」；[去通讯录看看] / 收起 |

### 5.4 管理端 outcome 码 / 文案（API 枚举）

| outcome（API） | 中文标签（`CODE_CHIP`） | 摘要 chip | 判定 / 行要点 |
| --- | --- | --- | --- |
| `processed` | 已处理 | 处理 | 有效同意且本次处理 ≥1 条新增合格消息：同意摘要；新增消息 N 条（日期）；未处于有效同意的消息数 / 窗口外 / 今天新发；宽限说明；派生观察日 a→b；**存储存在感 / 存储卡片透明度 a→b**；好友 / 屏蔽说明；**卡片显示存在感 / 卡片显示透明度 a→b**（含即时 recency 视图，结算后与存储对齐） |
| `skipped_no_messages` | 无新消息 · 跳过（仍重算动态） | 无新消息 | 有效同意但无新增合格消息：不抽取；按窗口已有观察 / 宽限期重算动态；派生 / 存储存在感 / 存储透明度 / 卡片显示值 / 排序行（可能更新）；好友 / 屏蔽说明 |
| `skipped_not_effective` | 未双方同意 · 不抽取 | 未生效跳过 | 未达双方有效同意且无冻结动态：同意摘要；不抽取、不进入匹配、普通聊天照常；已有派生保留（不新增 / 不删除）；T7 从未生效的撤回注明无 dynamics / 不冻结；好友 / 屏蔽说明；排序不更新（保持第 N 位、卡片显示存在感 / 透明度） |
| `frozen` | 已撤回 · 停止更新 / 冻结 | 撤回冻结 | 未达有效同意且曾形成动态、因撤回冻结：同意摘要；只停止更新；已有派生保留（观察日数，不删除 / 不回溯）；**存储冻结值**（存储存在感 / 存储卡片透明度）；撤回后新增消息数（不补算）；好友 / 屏蔽说明；排序 / 显示值不更新 |
| `failed` | 处理失败 | 失败 | 契约保留位；原型不产生 |

- 已删除旧码：`grace` / `skipped_not_consented` / `skipped_revoked` / `skipped_friend` / `skipped_blocked`（源码、日志、CSS 类、自测均无残留）。
- 摘要 chips 仅显示计数 > 0 的类别。

### 5.5 空状态 / 提示

| 位置 | 文案 |
| --- | --- |
| 推荐空 | 暂时没有新的人可以看 / 可能你们已经在聊，或者已经是好友了。去会话列表看看吧。 |
| 会话空 | 这里还空着 / 从推荐里挑一个想认识的人，直接打个招呼吧。不需要对方先同意。 |
| 通讯录空 | 还没有好友 / 在聊天里发出好友邀请，对方确认后，就会出现在这里。加好友需要双方都同意。 |
| 历史空 | 这里还空着 / 被你隐藏或结束的对话，会在这里等你。系统不会主动把对方再推荐回来。 |
| 画像分组空 | 还没聊到。之后的日子还长。 |
| 聊天无消息 | 还没有消息。可以从上面的话题里挑一个，或者就简单说声嗨。 |
| 详情无理由 | `noTraits`（「现在了解得还不多。先聊一聊，也许会发现一些共同点。」）/ `noCommonOrComplement` |
| 举报未选原因 | 提交禁用；toast「选一个最接近的原因就可以。」 |
| 发送空白 / 过长 | 「写点什么再发送吧」/「这段话有点长，分几次发吧」 |
| 重置确认 | 「重新载入种子数据？」/ 说明会清空本地演示改动；[重新载入] / [先不重置] |
| 屏蔽成功提示 | toast「已屏蔽。对方不会收到通知；会话与消息保留。」（推荐详情来源会回到推荐列表；聊天内来源留在聊天） |
| 滑块保存 | toast「已记下，只作参考。」 |

---

## 6. Mock 数据、DTO 与字段映射

### 6.1 页面 ↔ 数据

| 页面 / 模块 | 读取 | 写入（action） |
| --- | --- | --- |
| 登录 | `MOCK.users`、`state.currentUser` | `login`、`logout`、`switchAccount` |
| 问题树 | `MOCK.questionTree.questions`、`state.onboarding[me]` | `onboardingSelect / Next / SkipCurrent / SkipRound / Prev` |
| 画像摘要 | `profileOf`（A：`state.profiles.u_a`；B / 候选：`MOCK.profiles`） | 无（只读）；`onboarding*` 完成时生成 |
| 推荐列表 / 详情 | `MOCK.seedRecs`、排除规则、`buildReasons` | 无；`ensureConversation` 开聊；屏蔽 / 举报弹层 |
| 会话列表 | `listChats`（`displayDynamics` 计算卡片值） | 无（进入聊天） |
| 聊天 | `state.conversations[convId]`、`MOCK.topics` | `sendMessage`、`grantConsent`、`revokeConsent`、`requestFriend / acceptFriend / declineFriend / cancelFriendRequest`、`hideConversation`、`endConversation`、`blockUser`、`reportUser` |
| 通讯录 | `listContacts` | 无 |
| 我的 | `expectations`、`matching_preference`、`blocks`（by=me）、全部参与会话 | `setExpectation`、`setMatchingPreference`、`logout`、入口（reset / 账号 / 管理端） |
| 历史恢复 | `listHistory`（hidden / ended） | `restoreConversation` |
| 管理端 | `runs`、`settled`、`currentDay`、`audit`、全部会话、`rankMap`、`derivedDays` | `adminAdvanceDay`、`adminSettle`、`adminReset` |

### 6.2 与 OpenAPI（1.1.1-prototype）对齐的 DTO

```jsonc
// GET /recommendations → items[]
{ "candidate_id": "u_b", "display_name": "周屿", "avatar_url": "mock://avatar/...",
  "profile_summary": { "public_tags": ["一起成长", "..."], "public_line": "周末喜欢往山里走，..." } }

// GET /recommendations/{id} → reasons[]（note 为原型附加字段）
{ "candidate_id": "u_b", "display_name": "周屿", "avatar_url": "mock://...", "profile_summary": {...},
  "reasons": [ { "type": "common", "label": "可能的共同点", "text": "..." },
               { "type": "complement", "label": "可能的互补点", "text": "..." } ], "note": null }

// GET /conversations/{id} 会话卡片
{ "conversation_id": "conv_u_a_u_b",
  "peer": { "id": "u_b", "display_name": "周屿", "avatar_url": "mock://..." },
  "state": "active",                       // 当前用户可见性：active | hidden | ended（block 不影响）
  "friend_state": "none",                  // none | pending_out | pending_in | friends
  "friend_request_id": null,               // pending 时为 "fr_<convId>"
  "consent": { "conversation_id": "conv_u_a_u_b", "my_status": "none", "peer_status": "none",
               "effective": false, "effective_since": null, "frozen": false },
  "dynamics": { "presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": null },
  "pinned": false, "is_friend": false,
  "last_message": { "sender_user_id": "u_a", "body_preview": "...", "seq": 1, "created_at": "2026-06-09T..." } }

// GET /conversations/{id}/topics → topics[]
{ "topics": [ { "id": "topic_u_b_1", "position": 1, "text": "..." } ] }

// GET /me/matching-preference → MatchingPreferenceView；PUT body {stated_similarity}
{ "stated_similarity": 0.5, "updated_at": null }      // 0 = 更想相近 · 0.5 中性 · 1 = 更想互补
```

- **禁止字段**：DTO 无 `score / match_score / percent / answers / raw_answer / rank`；理由 `{type,label,text}` 无数字；用户端不渲染 presence / opacity 数值。
- **`effective_since`**：双方最近一次 granted 的较晚者 → mock ISO；重新同意前移；`effective=false` → `null`。
- **`frozen`**：只由撤回触发；重新同意后、下一次成功结算前可为 `true`（`consent.effective=true && frozen=true`）；block 不置位；从未生效的撤回为 `false`。
- **`dynamics`**：无行 / default → `{0.50, 1.0, 'default', null}`；`computed_for_date` 为最后结算日 mock 日期（`YYYY-MM-DD`）；`active` 为卡片显示值（含即时 recency 视图；**可能低于存储值**，如沈知夏初始 0.920/0.94 vs 存储 0.956/0.97；结算后对齐）；冻结保留最后值；好友卡片 `presence=opacity=1, state='friend'`。
- **`matching_preference`**：`api.matchingPreference(state, me)` → `{stated_similarity, updated_at}`（对应 `GET /me/matching-preference`）；`api.profileMe` 是**组合 helper（非 wire 响应）**，返回 `{user, relationship_expectation, matching_preference, profile_summary, onboarding, readonly}`：`profile_summary / onboarding / relationship_expectation` 来自 `GET /profile/me`（`ProfileMeResponse`，**不含** `matching_preference`），`user / matching_preference` 来自 `GET /me`（`MeResponse`），`groups` / `readonly` 为原型附加；`onboarding.total_questions=11` 为示意题库。
- **`api.conversationList` → `{cards}`、`api.contacts` → `{contacts}` 是原型内部 envelope**；真实分页 / envelope 以 openapi 为准（见 README §11）。

### 6.3 字段约定摘要

- 题目 `resolves`：选项 → 可解释 key（`values.growth`、`interests.cooking`、`style.gentle`、`pace.steady`、`pref.open` 等）；`traits` 仅包含 `explainable=true` 且非 preference 的 key；`pref.*` 不参与理由。
- `dimensionMeta` / `phraseByKey` / `reasonTemplates` / `topics` 均为演示内容（**不是** API / 算法 seed；`values.faith` 仅为 `explainable:false` 注册表示意）；真实维度注册表与题库见 `algorithm-spec`、`admin/seed`。
- 常量：`presence_floor=0.15, opacity_floor=0.20, unconsented_presence=0.50, grace_presence=0.60, grace_days=3, window_days=7, settle_time='04:00'`；**卡片透明度最低 0.32**（地板映射；静默 1–2 天约 0.33、3 天起 0.32）；演示权重见 README §5.4。
- 种子：`seed.baseline`（6月7日 04:00 的静态演示日志）；`seed.conversations`（含小满好友 + 2 条待处理、沈知夏 6 条待处理、顾青柠单方、温以宁撤回冻结 2 观察日、许青禾低存在感、江晚隐藏、陈予安结束）。
- 状态：`{ currentUser, currentDay, profiles, expectations, matching_preference, onboarding, conversations, blocks, reports, runs, settled, audit, seq }`；`localStorage['pi-love-proto-v1']`，version `2026.06.08-demo.3`。

---

## 7. 交互与持久化

- 每个 `[data-action]` 对应 `app.js` handlers 中的函数；动态构建的 action（`do-hide` / `do-end`）也覆盖；`data-sheet` 类型白名单渲染。
- **滑块**：`input` 更新标签（不重渲染）；`change` → `setMatchingPreference`（0–1 校验）→ 重渲染 + toast；不持久化中间拖动值。
- **聊天草稿**：`ui.chatDraft[convId]`（不持久化）；话题点击写入草稿；发送后清空并聚焦；`sendMessage` 失败返回原因 toast。
- **错误**：action 返回 `{ok:false, reason}` → toast；未知 action 忽略；异常兜底 toast。
- **重置**：清空本地 state → 管理端重置留在管理端；其他位置回 `#/login`；清空弹层 / 草稿 / `topicsOpen`；也清空 block 列表（48h 唯一解除 block 方式）。
- **账号切换**：账号弹层 / 「切换为 X 的视角」→ 目标未完成首轮进问题树，否则留在当前聊天或推荐；toast。
- **管理端 / 用户端边界**：管理端可不登录访问（演示便利），但不修改用户端文案 / DTO；用户端无入口读取 `runs` / 内部数值。
- **持久化**：每次 action 保存；刷新恢复；不同标签页不同步。

---

## 8. 可访问性、响应式与性能

### 8.1 可访问性

- 语义标签：`header / main / nav / section / article / h1 / h2 / button / a / label`；装饰 SVG `aria-hidden`；头像 `aria-hidden`。
- 交互元素为 `<button>` / `<a href>`；关键按钮 `aria-label`（返回 / 发送 / 更多 / 切换演示账号 / 打开会话 / 打开推荐详情等）。
- 选择项 `role="radio|checkbox"` + `aria-checked`；`role="radiogroup"` / `progressbar` + aria-value*。
- **滑块**：真实 `input[type=range]`，`aria-label="更想认识相近或互补的人"`，`aria-valuetext` 为当前文字；`:focus-visible` 2px 玫瑰 outline + offset；键盘可操作（← → / Home / End）。
- 弹层 `role="dialog" aria-modal="true"`；遮罩可点击关闭；ESC 关闭未实现（已知）；toast `aria-live="polite"`；聊天记录 `role="log"`。
- 淡化卡片 `:focus-within` 恢复 1；按钮有 hover / active / disabled；颜色非唯一通道（图标 + 文字）；正文对比度 ≥ 4.5:1。
- 动效 `prefers-reduced-motion` 关闭。
- 未做：完整 focus trap、ESC、屏幕阅读器实测、WCAG AA 全量审计。

### 8.2 响应式

- 基准 390×844；`.app` 430px 居中；≤360px 页面边距 14px、问题标题 21px、管理端统计块单列。
- 固定元素（tabbar / composer / toast / sheet）宽 `min(100%, 430px)` 居中；管理端 860px 居中；长文本 `word-break`、推荐简介 2 行 / 会话预览 1 行；触摸目标约 36–48px；安全区 `env(safe-area-inset-bottom)`；滑块 30px 高、22px thumb、`touch-action: manipulation`。
- 无 hover-only 关键操作。

### 8.3 性能

- 无框架 / 外部资源；脚本合计约 235 KB（未压缩）；整页 HTML 替换式重渲染（原型规模足够）；`localStorage` 整树 JSON；滑块拖动不触发整页重渲染。
- **布局注意**：`.chat-top` 吸顶依赖其父级为整页 `.app`（不再包 `.app-inner`）；`.conv-wrap` 透明度仅用于卡片。

---

## 9. 自测覆盖与已知差距

**自测**（`node qa/selftest.js`，Node 18+，无依赖）：当前 **460 passed / 0 failed**。覆盖：种子 / 登录 / 问题树（多选上限、跳过本题 / 整轮、部分作答）；画像只读 / 无原始答案 / 无数字；推荐与理由（字段白名单、无 score、无数字、不编造）；直开私聊 / 话题 / 气泡不淡化；单方 → 双方同意与次日结算；撤回 → `frozen`、派生保留、聊天照常；重新同意只处理新消息；T7 不冻结；好友 + 有效同意仍 `processed` / `skipped_no_messages`、好友卡片置顶 1.00、好友撤回 `frozen`；block 不改同意 / 动态 / 可见性 / 好友 / 通讯录、不禁发、无解除、不置 frozen、好友 + 屏蔽 + 有效仍结算；隐藏 / 结束 / 恢复；举报 / 关系预期；matching_preference 默认 / 滑块写入 / 越界 / DTO；管理端幂等 / 时间旅行 / 全部 outcome 属 API 枚举且无旧码 / 摘要计数；**基线同时列出存储值与当前卡片显示值（沈知夏 0.956/0.97 vs 0.920/0.94）**；**手动结算日志分列存储值与卡片显示值（沈知夏 存储 0.956→0.962 / 0.97→0.97，显示 0.920→0.962 / 0.94→0.97）**；**R1 会话列表平局排序**（等存在感：有消息的顾青柠先于无消息陆澈/白露；无消息按 convId；白露发消息后按最新消息时间排前；陆澈当天系统事件不抬升；`lastMessageTimeKey` 无消息为 null、排除系统事件）；全部页面与弹层的渲染、标签配平与异常值检查；静态连线（data-action / data-sheet）、无网络、无 `unblock` 残留、旧 outcome 码缺失、滑块 data-field + change + action 完整。

**不覆盖**：真实浏览器像素渲染、触摸、`file://` 实测、字体差异、屏幕阅读器、多标签同步（本会话环境 Edge headless 无法启动；需有浏览器权限者按 README §3 路径人工过一遍）。

**已知差距 / 需注意（与 README §11、ux-flow §11 同步）**：

1. **题库 / 维度为 UI 示意**：11 题、选项、`dimensionMeta` / `phraseByKey` 与 `pace` / `preference` / `mid/static` 等命名不是算法注册表或 API seed；API 的 `question_type='slider'`（`slider_value` 0–1）与算法 spec 的 Q03/Q04/Q05/Q09/Q10 滑块，原型未实现滑块题 UI（仍选项式单选 / 多选），作答字段不逐字段对齐；后续按最终题库与题型改 UI。
2. **`api.*` 为原型内部形态**：`conversationList` `{cards}`、`contacts` `{contacts}`、`recommendationDetail` 的 `note`、`profileMe` 的 `readonly` / `groups` 等与 openapi envelope 不完全一致；核心 item / reason / consent / dynamics / matching_preference 字段名对齐。`api.profileMe()` 为组合 helper（`GET /profile/me` + `GET /me`）；`ProfileMeResponse` 本身不含 `matching_preference`，它只在 `GET /me` 与 `GET/PUT /me/matching-preference`。
3. **outcome 语义（已确认）**：`skipped_no_messages` = effective、`message_count=0`、不调用 LLM，但仍可依据已有观测 / 宽限期重算或保留 dynamics（`dynamics_updated` 可为 true）；已写入 openapi description、contract-notes §10.3 / §14.1 第 7 条、data-model §4.16。`failed` 为单会话异常保留位，原型不模拟。
4. **演示公式**：presence / opacity 权重、L7 / 抽取为占位（非 `algo_ref` 精确实现）；无契合分 / 互补分 / 探索配额 / 推荐排序；`stated_similarity` 只记录不改推荐；推荐来自 `seedRecs`。
5. **演示便利**：切换演示账号、好友婉拒 / 收回（48h API 无拒绝 / 取消）、时间旅行 / 本地审计 / 重置为原型补充；block 不解除、好友不解除、不隐藏 / 不禁发已对齐。
6. **可访问性 / 浏览器**：基础已做、完整审计未做；无 ESC 关闭弹层；不同浏览器 / 字体下需目视复核；Edge headless 环境限制。
7. 用户端不显示数字的例外：管理端（内部演示值）与题号 / 日期 / 时间 / 字数等非分数数字；滑块只显示文字标签（相近 / 中性 / 互补），不显示 0–1 数值；数值仅存在于 DOM `value`、状态与文档 / 管理端说明中。
8. **T3 · `public_tags` 来源差异（待后续统一）**：原型 `profileOf` 为 **values×2 + interests×2 + style×1**（最多 5 个；价值观短语如「一起成长」会进入摘要 / 推荐卡片 / 详情 / 画像）；算法参考 spec 只从 **interests / style 等非敏感维度** 取（兴趣标签 + 风格极性标签，按置信度 / 强度排序、去重、最多 5 个）；openapi / data-model 允许 explainable 非敏感维度、未明确是否含价值观短语。待算法 / 产品确认；若不允许价值观短语进摘要，需调整 `store.js` 并补自测（同步 README §11）。
9. **T6 / M1 / T10 / R1（已对齐）**：T6 `RecommendationReason.label` = 分类展示标签（「可能的共同点」/「可能的互补点」），API 1.1.1-prototype 已同步描述与示例（同义）且 48h 不返回维度展示名，与原型一致；M1 方案 A 已落入 API 1.1.1（好友 hide/end 返回 409 `invalid_state_transition`、state 保持 active、不写事件；restore 幂等 200），UX 保持「好友不可隐藏 / 结束」；T10 / R1 会话列表平局排序为「最新消息时间（仅 `messages`，不含系统事件 / `created_day`；无消息视为最旧）降序 → conversation_id 升序」——原型 `listChats` 已改用 `lastMessageTimeKey`，与 API 1.1.1 / 算法一致；`lastActivityKey` 仅保留给通讯录 / 历史恢复 / 我的页同意记录。seeded 初始顺序与演示路径检查点顺序实测不变（仅新建空会话发出首条消息前排在所有有消息会话之后）。

---

## 10. 变更记录

| 版本 | 变更 |
| --- | --- |
| `2026.06.08-demo.3` | **对齐修订**：默认 / 宽限统一（无 dynamics 行 0.50 / 1.0 / default；grace 0.60 / 3 天）；block 只影响推荐池 + 匹配 gate（移除自动隐藏 / 禁用发送 / 解除屏蔽 / blocked→frozen；`consent.frozen` 只由撤回触发）；好友不改变同意、有效同意仍参与抽取 / 结算（移除 `skipped_friend`）；管理端 outcome 改用 API 枚举并移除旧码；T7 从未生效的撤回不冻结；`matching_preference.stated_similarity` + 更想认识滑块 + `updated_at`；种子小满历史消息 eligible / processed 标记对齐；`MeResponse` 补 `matching_preference` / onboarding 摘要；自测扩展到 460。**task-9 收尾**：T1 最低透明度统一「最低 0.32（静默 1–2 天约 0.33、3 天起 0.32）」；T2 日志区分「存储存在感 / 存储卡片透明度」与「卡片显示存在感 / 卡片显示透明度」，基线同时列出两者并更正沈知夏叙述；T3 `public_tags` 来源差异登记；T6 `RecommendationReason.label` 与 API 1.1.1 对齐（分类展示标签）；T8 清理旧注释 / 旧枚举描述；M1 方案 A API 1.1.1 已落盘（好友 hide/end 409、UX 保持拒绝）。**R1（复审提示）**：会话列表平局次级键改为 `lastMessageTimeKey`（仅最新消息时间，不含系统事件；无消息最旧）→ `conversation_id` 升序，与 API / 算法 T10 一致；`lastActivityKey` 仅保留给通讯录 / 历史 / 我的记录；seeded 初始与演示顺序实测不变（仅新建空会话发出首条消息前排在顾青柠之后）；自测新增 R1 断言。 |
| `2026.06.08-demo.2` | 对齐冻结 DTO：`ConsentView` 补 `conversation_id / effective_since`、`dynamics.computed_for_date`、topics `{id,position,text}`；未进入匹配不淡化；冻结粘性；即时 recency 抬高；时间旅行 / 幂等 / 重连渲染 + 403 项自测；移入 `pi-love/prototype/web/`。 |
| `2026.06.08-demo.1` | 首个可点击版本：登录、11 题问题树、只读画像、推荐 / 详情、私聊 / 话题、同意 / 撤回、会话卡片、好友、通讯录、隐藏 / 结束 / 历史、屏蔽 / 举报、关系预期、管理端（种子 / 手动结算 / 时间旅行 / 日志）。 |

**相关文档**：[ux-flow.md](ux-flow.md) · [README.md](../../../prototype/web/README.md) · `docs/prototype/api/openapi.yaml` · `contract-notes.md` · `docs/prototype/data/` · `docs/prototype/algorithm/` · `docs/prototype/AUTOMATION.md`
