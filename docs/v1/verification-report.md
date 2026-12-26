# pi-love v1 · Lead 最终验收报告

- 日期：2026-12-26
- 验收对象：**pi-love v1 本地可验收版**（`v1/`）：Starlette + SQLite + API 驱动 SPA
- 环境：Windows / Python 3.12.10 / Node v24.19.0 / Starlette 1.10.0 / uvicorn 0.54.0 / httpx 0.28.1；无 psql、Docker、Edge headless（沙箱限制）
- 依据：`docs/v1/CONTRACT.md`（v1 冻结契约）、`docs/v1/QA-REPORT.md`（独立 QA）、`v1/README.md`（验收路径）
- 一句话结论：**通过（v1 本地验收）——明天可以直接启动验收。**

> **v1.1 追加（2026-12-26 下午：固定面板 + 算法调试台）：见 §8。** v1.1 门禁为 **39 tests + 21/21 live checks**；Lead 已用**真实 Edge headless + puppeteer-core** 补做浏览器实测并保存截图（`docs/v1/screenshots/`）。§1–§7 为 v1.0 历史记录（26 tests / 12 live / 浏览器未验证），保留原样。

> **2026-12-26 后续追加（产品调整）：** 匹配已改为**账号级开关（默认开启、可随时关闭、重开补算结算窗口内关闭期间的消息）**，不再要求双方同意；新增**删除好友**、**结束后消息设置**（彻底不接收 / 未读提醒，可在已结束会话里修改）、**DeepSeek AI 模拟（鲸鱼）**、角色卡（默认温柔大姐姐 / 知心大哥哥 / 可靠的前辈 + 自定义增删）、多气泡回复、管理端爽文调试模式、memory 导出/导入/清除与 `aiconfig` / `memory.md`；种子数据增加关系预期演示（`bai` friend_only / `wen` romance_only）。旧文中「双方同意 / 撤回冻结」的描述仅作历史记录，当前口径见 `docs/v1/CONTRACT.md` §4.3、§4.4 与 §7。最新门禁：**40 tests + 21/21 live checks PASS**；owner 自测 engine 56 / backend 36 / web 433。

---

## 1. 最终结论

**v1 已从静态原型推进为一个可运行的全栈本地版：一键启动、真实 SQLite 持久化、真实 API、独立 QA 门禁全绿、无阻断/重要遗留缺陷。** 核心红线 7/7 通过独立验证；可点击原型与全链路 API 行为一致。

| 验收层 | 结果 |
| --- | --- |
| **独立 QA 门禁** `python scripts/verify_v1.py` | **PASS（exit 0）** |
| 独立端到端 + 前端静态 unittest | **26 tests PASS**（0 failures / 0 errors / 0 skipped；`test_e2e_api` 6 + `test_e2e_redlines` 15 + `test_frontend_static` 5） |
| 真实 `python v1/run.py` 启动 smoke（临时 DB/端口） | **12/12 live checks PASS** |
| Owner 自测（信息性） | engine **32 tests OK** / backend **25 tests OK** / web selftest **252 passed, 0 failed** |
| 独立 QA 结论 | **通过（独立验收）**；阻断 0、重要 0、提示 0 未关闭 |
| 缺陷关闭 | 1 阻断 + 1 重要 + 1 提示，**全部修复并独立复测关闭**（见 §4） |

> QA 报告：`docs/v1/QA-REPORT.md`；Lead 最终门禁输出：`.tmp/v1-lead-final-verify.txt`、`.tmp/v1-qa-summary.json`（`.tmp/` 为 gitignored 运行产物）。

---

## 2. 明天怎么验收（最短路径）

```powershell
cd D:\AgentProject\Hackson\pi-love
python v1/run.py
# 打开 http://127.0.0.1:8000/  → 点「林夏」一键登录
```

- **10 个演示账号**、无需密码即可一键登录；默认演示密码 `pilove-demo-2026`（普通登录表单用）。
- 首次启动自动建 SQLite（`v1/data/v1.sqlite3`，可用 `PI_LOVE_DB_PATH` 覆盖）、seed 10 个账号 + 4 个会话 + 初始结算；已有 DB 不重复 seed。
- 详细 11 步验收路径见 `v1/README.md` §明天验收；管理页在顶部「管理」。
- 重置演示数据：管理页「重置演示数据」或 `POST /api/admin/reset`（会重建 DB 并让旧会话失效）。

### 建议的人工 390px 走查（自动化无法替代的部分）

按 `v1/README.md` 的 11 步，在浏览器 390px 宽度下至少完成：

- [ ] 林夏登录 → 推荐页看到 5 位候选，页面/详情**没有任何分数、百分比、原始答案**。
- [ ] 打开一位候选详情 → 显示「可能的共同点 / 可能的互补点」理由 → 开始聊天（无需先同意）。
- [ ] 两个浏览器/无痕窗口分别以林夏和对方账号登录：单方同意不生效 → 双方同意生效 → 互发消息（约 1.2s 轮询）。
- [ ] 撤回同意：普通聊天继续；已有动态冻结且保留；再次同意后只有新消息进入后续结算。
- [ ] 会话列表：好友置顶、不淡化；高活跃在上、低活跃变淡但不消失；**聊天页消息气泡始终不淡化**。
- [ ] 好友申请/接受、隐藏/结束/恢复、屏蔽/举报、关系预期设置。
- [ ] 管理页：运行结算、时间旅行 +1 天再结算（低活跃卡片更淡）、重置；outcome chips 正常显示。
- [ ] 注册新用户 → 11 题问卷（可跳过）→ 只读画像 → 推荐 → 开聊；没有修改画像入口。

> 截至本报告生成，**真实浏览器的视觉/触屏/实际 CSS 渲染没有经过人工目视验收**（沙箱里 Edge headless 无法启动：`mojo/platform_channel` 拒绝访问）。已用真实 HTTP + Node/jsdom DOM 驱动（登录→推荐→详情→开聊→发消息→同意→会话列表→管理页）与前端 252 项 Node 自测覆盖逻辑；**仍建议按上面清单人工过一遍**。

---

## 3. 通过的关键证据

### 3.1 主要红线（独立 QA + owner 测试）

| # | 红线 | 结果 | 证据摘要 |
| --- | --- | --- | --- |
| 1 | 无分数 / 无答案 | ✅ | 16 个公开/管理响应 key+raw 扫描零禁出；推荐列表/详情严格键与分类标签；前端静态无分数/百分比/答案文案；公开 DTO `sanitize` 命中即 500 |
| 2 | 同意门控 | ✅ | 单方不 effective；`effective_since = max(granted_at)`；只有 effective_since 之后消息进结算；未同意不抽取/不建 dynamics |
| 3 | 撤回语义 | ✅ | 撤回冻结并保留 dynamics/消息/features；聊天照常；重新同意仅新 epoch 消息计入（`message_count=1`）；从未 effective 的撤回不冻结 |
| 4 | 淡化范围与地板 | ✅ | 卡片读取 `dynamics.opacity`，0.20 地板；T→T+2 苏小满 presence 0.3525→0.2795→0.2307、opacity 0.4820→0.4236→0.3846（仍存在）；聊天气泡 `opacity:1 !important`；好友 1.0/1.0 `friend` 置顶不淡化 |
| 5 | 底线优先 | ✅（API gate + engine 32 tests） | 好友/已有会话/屏蔽/举报/关系预期硬冲突全部排除；block 后新开聊 403；互补不能抵消硬冲突 |
| 6 | 第三方 LLM 口径 | ✅（v1 范围） | 默认本地确定性抽取，无外网；配 `PI_LOVE_LLM_*` 才走 OpenAI-compatible；真实 provider 未验证 |
| 7 | 产品话术 | ✅ | 推荐理由/话题/前端文案温和克制，无「算法/系统/匹配度/置信度/%/一定互补」等 |

### 3.2 流程与行为

- **seed 初始状态**（林夏视角，active 顺序）：许青禾 `1.0/1.0/friend`（置顶）→ 周屿 `0.9541/0.9633/active` → 陆澈 `0.5/1.0/default` → 苏小满 `0.3525/0.4820/active`；初始 job：许青禾 processed(6)、周屿 processed(21)、苏小满 processed(2)、陆澈 skipped_not_effective(0)。
- **推荐**：林夏 5 候选（白露、陈予安、江晚、温以宁、顾青柠）；顾青柠理由 = 2 common + 1 complement，label 为「可能的共同点 / 可能的互补点」；`stated_similarity` 0.0 与 1.0 的排序确有变化（QA 记录）。
- **同意 → 结算**：单方 → skipped_not_effective；同日双方同意且无新消息 → skipped_no_messages；T+1 → processed，`message_count=1`（同意前 3 条不计）；撤回 → frozen；重新同意仅新消息（T+3 processed，message_count=1，旧消息全保留）。
- **好友 / 隐藏 / 屏蔽 / 越权**：好友申请需双方确认；好友隐藏/结束 409、恢复幂等；隐藏/结束只影响本人；ended 发送 409、hidden 可发；block/report 语义正确；未登录 401、非参与者 404、非管理员 403。
- **管理**：`POST /api/admin/settlement` 返回 canonical outcomes；`counts` 顶层五值 + `outcome_totals` + `diagnostics`（无内部状态名）；重复运行不覆盖成功日特征；时间旅行 +2 后苏小满继续变淡；重置后回到 seed（旧 cookie 401、jobs=1）。
- **启动/静态**：`/` 200 HTML；本地 JS/CSS 可访问；未知非 `/api` 路由 SPA fallback；未知 `/api/*` JSON 404。

### 3.3 Lead 额外验证

- 在真实 `python v1/run.py` 进程（8765 端口、独立 DB）上手工执行了登录→推荐→详情→开聊→发消息→同意→撤回冻结→隐藏/恢复→结算流程，结果符合契约。
- 用 Node + jsdom 在真实 HTTP 后端上驱动完整前端主路径（登录→推荐→详情→开聊→发消息→同意→会话列表→管理页）：渲染正常、无 `undefined/NaN/[object Object]`，管理端 chips 显示「已处理 3 / 未双方同意 2」等，outcome 行不显示内部状态名。
- 默认参数启动（`python v1/run.py`，无任何环境变量）验证通过，`/api/demo/users` 10 个、`/` 200。
- 以上 jsdom/手工脚本是临时验证，不随仓库交付；可重复的门禁为 `scripts/verify_v1.py`。

---

## 4. 缺陷关闭表

| 级别 | 缺陷 | 修复 | 状态 |
| --- | --- | --- | --- |
| 阻断 #1 | `engine_bridge._LOCK` 不可重入，`question_seed()` 再取锁 → 全新 DB 首次 seed 时 `create_app()`/`run.py` 死锁 | 改 `RLock` + 锁外解析 `_fn` | ✅ 独立复测关闭 |
| 重要 #2 | `job.counts` 无顶层 canonical 计数，管理页 5 个 chip 为 0；内部状态名 `skipped_no_consent/settled` 随 job 落库 | engine 输出安全 counts；后端顶层 canonical 五值 + `outcome_totals` + `diagnostics`；前端 `countsFor` 兼容两种形状 | ✅ 独立复测关闭 |
| 提示 #3 | declined 后 accept 返回 409，与契约 403/404 字面不符 | 改为 404 `friend_request_not_found` | ✅ 独立复测关闭 |

已确认的非缺陷观察（写入契约/测试）：

- `DynamicsView.state` 严格 `default`（无行）/`active`（有行未冻结）/`frozen`（撤回）/`friend`（好友展示）。
- `card_dynamics` 对「最新消息晚于已结算日」的展示层 recency 抬升是**有意设计**（重新互动可恢复；不写回存储，下一次结算才落库）。
- block 只排除推荐池 + 底线 gate；不改变 consent/friendship/visibility/dynamics，也不影响结算 outcome；block 不得置 frozen。
- 好友无 dynamics 行时，`admin_state.dynamics` 可用 `friend` 展示（卡片 DTO 必须为 friend）。

---

## 5. 已知限制 / 未验证项（不阻断 v1 验收）

1. **真实浏览器视觉/触屏**：Edge headless 在沙箱内无法启动（`crashpad/mojo 0x5`），无 Chrome；没有截图/录像证据。已完成真实 HTTP + jsdom 主路径与静态检查，**人工 390px 走查仍需用户完成**（§2 清单）。
2. **真实第三方 LLM 未调用**：默认本地确定性抽取；`PI_LOVE_LLM_BASE_URL/API_KEY/MODEL` 的真实网络、超时、失败/`partial/failed` 日特征未验证；无密钥时离线可用且不阻塞。
3. **`failed` outcome** 未在独立 E2E 触发（需故障注入）；其余四种（processed / skipped_no_messages / skipped_not_effective / frozen）已实测。
4. **并发/双浏览器同时写**未压测（顺序 TestClient + 单 live 客户端）；演示为 2 人低频交互，风险低但需人工带两个窗口走查。
5. **PostgreSQL / Docker 未运行**（v1 按设计用 SQLite；生产 schema 仍是 `docs/prototype/data/schema.sql`）。
6. `/api/admin/export` 仅管理员且已验证 401/403，但含原始答案/邮箱，**仅验收用，生产应移除或最小化**；`/api/auth/demo` 后门与种子账号 `is_admin=1` 仅本地演示，生产必须关闭/移除。
7. 时间旅行只验证向前 +1/+2；未验证回退到过去/非连续日期；边界输入未穷举。
8. v1 与生产蓝图的偏差（已披露）：Cookie 会话非 Bearer JWT；API 加 `/api` 前缀且为精简 DTO（但公开禁出字段规则相同）；聊天 1.2s / 会话列表 2s 轮询非 WebSocket；SQLite 非 PostgreSQL；管理端触发同步结算非 APScheduler；演示用题目/种子与 prototype mock 不同（使用算法 Q01–Q11）。

---

## 6. 交付物清单

| 交付 | 路径 |
| --- | --- |
| v1 启动入口 | `v1/run.py`（`python v1/run.py`） |
| v1 运行/验收说明 | `v1/README.md` |
| 后端（Starlette + SQLite + API + seed） | `v1/backend/`（含 `tests/test_backend.py` 25 tests） |
| 算法桥（封装 `prototype/algo_ref`） | `v1/engine/`（含 `tests/test_engine.py` 32 tests；`README.md`） |
| 前端 SPA | `v1/web/`（`index.html`、`js/`、`css/app.css`、`qa/selftest.js` 252 tests、`README.md`） |
| 独立 QA 测试 | `v1/tests/`（26 tests） |
| 独立 QA 门禁脚本 | `scripts/verify_v1.py` |
| 冻结契约 | `docs/v1/CONTRACT.md` |
| 独立 QA 报告 | `docs/v1/QA-REPORT.md` |
| 本报告 | `docs/v1/verification-report.md` |
| 历史原型（保留） | `prototype/`、`docs/prototype/` |

> v1.0 已作为 commit `74e2783` 提交并推送到 `origin/master`；v1.1 收尾提交见 `git log`。`v1/data/`、`.tmp/` 为 gitignored 运行产物。

---

## 7. 下一步建议

1. **先由用户按 §2 清单过一遍浏览器主路径与 390px 视觉**；记录任何 UI 文案/间距/交互问题。
2. 如果验收通过，下一步可以按 48h 计划把 v1 收敛到生产骨架：换 PostgreSQL（执行 `docs/prototype/data/schema.sql`）、接真实 LLM provider、替换轮询为 WebSocket、Cookie→JWT、加 CSRF/限流/审计、移除演示后门与 `/api/admin/export`。
3. 产品待确认项：`public_tags` 是否允许价值观短语（v1 保持算法参考口径：仅 interests/style 公共标签）；其余如推荐量/`alpha_mid` 参数按需调整。
4. 可优先补的易用性：在 `v1/README.md` 之外接入一个「自动重置 + 一键跑完整演示」的管理按钮（当前已能手动点）；以及真实浏览器自动化（本机环境允许后）。

---

**最终判定：通过（v1 本地验收版）。** 一键启动：`python v1/run.py` → `http://127.0.0.1:8000/` → 林夏一键登录。

---

# 8. v1.1 追加：固定面板 + 算法调试台（2026-12-26 下午）

> 用户反馈：① 主应用面板要固定尺寸、内容在面板内滚动；② 需要一个后台来调试算法；并继续自动化、修 bug、完善应用、上传 git。
> 基线 v1.0 已提交/推送为 **`74e2783`**；v1.1 的契约见 `docs/v1/LAB.md`，独立 QA 见 `docs/v1/QA-REPORT.md` §11。

## 8.1 结论

**通过（v1.1 独立验收 + Lead 真实浏览器走查）**：固定面板/内滚动与管理员算法调试台均落地；无未关闭阻断/重要/提示缺陷；公共红线在 Lab 前后保持零泄露。v1.1 新增功能只走 `/api/admin/lab/*`（admin-only）与 `/lab.html`（静态页面本身无数据，需管理员会话）；用户端保持原样。

| 验收层 | v1.1 结果 |
| --- | --- |
| `python scripts/verify_v1.py` | **PASS（exit 0）** |
| 独立 unittest（`v1/tests`） | **39 tests PASS**（v1.0 26 回归 + Lab E2E 9 + Lab 静态 4） |
| 真实 `python v1/run.py` smoke | **21/21 live checks PASS**（v1.0 12 + Lab 9） |
| Owner 自测（信息性） | engine **56** tests OK（+debug 24）/ backend **33** tests OK（+lab 8）/ web selftest **403 passed, 0 failed** |
| 缺陷 | L1 提示级（Lab extract `day` 输入校验）已修复关闭；另有 2 个固定面板相关真 bug（登录/问卷不可滚、小视口 min-height）已修；无未关闭阻断/重要 |
| 浏览器实测（Lead） | 真实 Edge headless + puppeteer-core：登录/推荐/管理/聊天/移动端/Lab 五区/抽取预览均通过，截图 7 张（`docs/v1/screenshots/`） |

## 8.2 用户反馈的修复

### 8.2.1 固定尺寸面板 + 内容内滚动（主应用）

- 桌面：`.app` = **430px 宽 × `min(880px, 100dvh − 48px)` 高**，居中；`html, body { overflow:hidden; height:100% }`，只有 `#main` 内部滚动。
- 移动（<560px）：`.app` 为全屏 `390×844`（实际视口大小），仍只有 `#main` 内滚。
- 固定区：`.topbar`、`.tabbar`、聊天 `.chat-composer`；页面切换回到顶部、同页重渲染保留 `#main` 滚动位置、聊天新消息按「是否接近底部」自动滚底。
- UX 复核又修了 2 个真 bug：登录/问卷页容器（`.login-wrap`/`.onb-wrap`）补 `flex + min-height:0 + overflow-y:auto`，长内容不再被裁掉；小视口取消 `min-height:560px`，改为 `min-height:0; max-height:calc(100dvh − 48px)`。

### 8.2.2 算法调试台（后台）

入口：主应用「管理」页顶部 **打开算法调试台（宽屏）**（新标签 `/lab.html`，仅管理员）；或直接打开 `/lab.html`，用演示管理员账号登录（登录提示里有「以林夏演示登录」）。顶部始终显示「内部调试数据 · 仅管理员可见 · 不用于用户展示」。

Lab 五区（`/lab.html#profile|#match|#conversations|#extract|#params`）：

1. **画像**：用户下拉；原始答案、26 个画像条目的 value/confidence/n_obs/updated_day/days；public_summary；关系预期/倾向；coverage/mean_confidence/profile_confidence；family 过滤。
2. **匹配**：viewer 下拉；plan 参数（requested_n/slots/explore_ratio/user_confidence）与顺序；全部候选（9 个）的 gate 通过/失败原因（如 `friend`/`existing_chat`）、in_plan/mode、C/K/S/π、reason 数；点开行看 c_raw/c_values/c_traits/k_raw/complement_terms、gate reasons（中文 label）与 reasons；excluded/not_in_plan 直接可见；纯读不写曝光。
3. **会话**：会话下拉；consent/effective_since/好友/可见性；`dynamics.stored` 与 `card` 对照及 A7/L7/mutual/recency/silent/grace；features 表（可展开 observations/behavior/conversation_state）；消息表 `eligible` 标记（同意前/窗口外 false）；未生效会话 stored=null/card=default。
4. **抽取**：会话 + 日期（默认 T−1）；`POST /api/admin/lab/extract` 只读预览（`persisted:false`）；显示 eligible/reason/provider/message_count/validation 和转义后的 raw JSON；不落库；未生效会话返回 `conversation_not_effective`；无效日期 422。
5. **参数与维度**：`meta.config` 68 键、41 维度注册表、gate 中文标签（14）、canonical outcome 值。

后端新增（全部 admin-only，未登录 401、非管理员 403 `admin_required`）：
`GET /api/admin/lab/meta`、`/users`、`/profile/{user_id}`、`/recommendations?viewer=`、`/conversations`、`/conversation/{id}`；`POST /api/admin/lab/extract`。引擎补充 `v1/engine/debug.py`（`lab_meta/profile_debug/debug_recommendations/extract_preview`，纯读、无副作用）。公开推荐/会话/我的等 13 个端点 + `/api/demo/users` 在 Lab 前后零禁出字段（score/confidence/order_key/a7/l7/原始答案）且响应不变。

## 8.3 Lead 真实浏览器验证（补充 QA 的「无浏览器」限制）

本会话后段本机 Edge headless 在 full-access 下可用（此前因沙箱 `mojo` 拒绝访问无法启动）；Lead 用 **puppeteer-core 24.10 + Edge headless** 对临时 DB/端口做了真实浏览器验证（不改用户默认 DB）：

| 检查 | 实测结果 |
| --- | --- |
| 桌面 1440×900 主应用 | `body/doc scrollHeight = 900`（无页面滚动）；`.app` = **430×852 @ (505,24)**；推荐页 `#main client=732, scroll=966`；管理页 `#main client=793, scroll=2060` → 只有面板内内容滚动 |
| 聊天页固定输入 | `#main` client 687/scroll 2446；`scrollTop` 从 1759 改到 0 时 composer 始终 `top=793.5, bottom=876`（贴面板底），无 `.tabbar`；无 JS 错误 |
| 移动端 390×844 | `.app` = **390×844 @ (0,0)**；`doc/body = 844`；`#main client=724, scroll=1188`（全屏面板、内滚） |
| Lab 1440×900（截图运行） | `body/doc scrollHeight = 900`；`.lab-content client=841, scroll=1073`；五区（画像/匹配/会话/抽取/参数）加载、切换无 pageerror/console error（另一轮 1600×1000 为 941/2048） |
| Lab 抽取预览 | `c_lin_zhou` + T−1（浏览器内点击）：eligible=true、provider=local、message_count=4、validation ok、persisted=false；`c_lin_lu` → `conversation_not_effective` 由独立 API E2E 验证 |
| 主应用入口 | 管理页顶部存在 `/lab.html` 链接；直达 `/lab.html` 带 Cookie 显示「当前账号：林夏（lin）· 管理员」；未登录 401/非管理员 403 与 lab.js 管理员门控由独立 QA E2E/静态验证 |

截图（已入库，供直接查看）：

- [01-main-recommendations.png](<screenshots/01-main-recommendations.png>)：桌面固定面板 + 推荐页
- [02-admin-with-lab-entry.png](<screenshots/02-admin-with-lab-entry.png>)：管理页顶部 Lab 入口
- [03-lab-profile.png](<screenshots/03-lab-profile.png>)：Lab 画像调试
- [04-lab-match.png](<screenshots/04-lab-match.png>)：Lab 匹配调试（C/K/S/π、gate、plan）
- [05-lab-conversation.png](<screenshots/05-lab-conversation.png>)：Lab 会话/动态/特征/消息
- [06-lab-extract-preview.png](<screenshots/06-lab-extract-preview.png>)：Lab 抽取预览（不落库）
- [07-mobile-panel.png](<screenshots/07-mobile-panel.png>)：390×844 移动端固定面板

> 说明：这是**真实浏览器渲染 + 自动交互/度量 + Lead 目视截图**，但不是人工触屏/滚动惯性测试；仍建议用户在本机按 5 分钟路径过一遍，尤其 390px 触屏与视觉偏好。QA 的独立验收方法仍是 API + 静态 + 真实 HTTP 启动；QA-REPORT §11.8 中「浏览器未验证」是 QA 自身范围说明，已由本节的 Lead 补充验证覆盖到「真实渲染/交互/度量」层面。

## 8.4 v1.1 缺陷与关闭

| 级别 | 问题 | 处理 | 状态 |
| --- | --- | --- | --- |
| 提示 L1 | `POST /api/admin/lab/extract` 对显式 `day:""`/非字符串日期曾按省略处理（返回默认日） | 仅缺失/null 默认 logical_date；`""`/非字符串/非法日期→422；`conversation_id` 缺失/空/null/非字符串→422；角色校验先于 body | ✅ 独立复测关闭 |
| 真 bug（固定面板） | UX 复核发现：登录/问卷页不是滚动容器，长内容被 `overflow:hidden` 裁掉 | `.login-wrap/.onb-wrap` 加内滚；登录页改用 `<main id="main">` | ✅ 修复 + selftest/CSS 断言 |
| 真 bug（固定面板） | `.app min-height:560px` 在高度 <608 的视口会溢出被 body hidden 裁掉 | 改 `min-height:0; max-height:calc(100dvh - 48px)` | ✅ 修复 + QA 断言更新 |
| 流程 | QA 旧静态断言（esc 字符串写法、旧 min-height）误报 | QA 修正测试；lab.js esc 与 app.css 未回退 | ✅ 非产品缺陷 |

**v1.1 未发现未关闭的阻断/重要缺陷。** 详细独立证据（权限/不泄露、无副作用、eligible 矩阵、公开 DTO 回归）见 `docs/v1/QA-REPORT.md` §11。

## 8.5 仍未验证 / 限制

1. **人工触屏与滚动惯性**：真实 Edge headless 已验证固定面板/内滚/截图；人工手势、移动端软键盘弹起、真实双窗口联调仍需用户本机走查（自动化 API 已覆盖双账号逻辑）。
2. **真实 LLM 抽取**：Lab 预览默认 local；`PI_LOVE_LLM_*` 的真实 provider 仍未调用（无密钥/无外网验证），`extract_preview.provider` 只有 LLM 成功被采用才是 `llm`。
3. **`failed` outcome** 仍未在 E2E 触发；**并发/多客户端同时写**未压测；PostgreSQL/Docker 未跑（v1 按设计 SQLite）。
4. **管理员调试数据的敏感性**：`/api/admin/lab/*` 与 `/api/admin/export` 含原始答案/邮箱/内部数值，均仅管理员（401/403 已验证）；生产必须移除或最小化，并关闭 `/api/auth/demo` 后门与种子账号 admin。
5. v1 与生产蓝图的偏差不变（Cookie 非 JWT、轮询非 WebSocket、SQLite 非 PostgreSQL、同步结算非调度器、本地抽取默认）。

## 8.6 复现与提交

```powershell
# 用户端 + Lab（先启动）
python v1/run.py
# 主应用：http://127.0.0.1:8000/  → 林夏一键登录
# 调试台：http://127.0.0.1:8000/lab.html  （管理员；由管理页入口进入）

# 门禁（39 tests + 21 live checks）
python scripts/verify_v1.py

# 可选：真实浏览器截图/走查（Lead 本次使用；puppeteer-core + Edge headless）
# 脚本为临时验证脚本，不随仓库发货；截图已归档到 docs/v1/screenshots/
```

- 基线 `74e2783`、v1.1 收尾 `084f7e3` 均已推送到 `origin/master`（2026-12-26）。
- 默认数据库仍是 `v1/data/v1.sqlite3`（gitignored）；**未重置/覆盖用户当前 DB**，Lead 的浏览器验证使用临时 DB（`.tmp/browser*.sqlite3`）。
- 契约：`docs/v1/LAB.md`；独立 QA：`docs/v1/QA-REPORT.md` §11；截图：`docs/v1/screenshots/`。

**v1.1 最终判定：通过。** 固定面板已修；`/lab.html` 可直接用于调试画像、匹配/门控/打分、动态/日特征、抽取预览与参数。
