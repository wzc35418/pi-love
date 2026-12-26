# pi-love v1 · 本地可验收版

> 从静态原型推进到"真的能跑"的第一版：登录、问卷、推荐、私聊、账号级匹配开关（默认开启）、每日结算（时间旅行）、会话卡片淡化、好友、隐藏/结束/恢复、屏蔽/举报、管理员日志；v1.1 新增**固定尺寸面板 + 内部滚动**与**算法调试台 `/lab.html`**。
> 后端 **Starlette + SQLite**，前端 **纯静态 SPA**（无构建、无外网）；不要求 pip install / Docker / PostgreSQL / 真实 LLM 密钥。

## 一键启动

在仓库根目录 `pi-love/` 下：

```powershell
python v1/run.py
# 打开 http://127.0.0.1:8000/
```

### Windows 双击 .bat（推荐给非开发队友）

仓库根目录：

| bat | 说明 |
| --- | --- |
| `start-team-test.bat` | **测试专用**：临时库 `.tmp\team-test.sqlite3` + 端口 `8001`，自动打开主应用 `http://127.0.0.1:8001/` 和 Lab `http://127.0.0.1:8001/lab.html`；**不碰默认库**。加参数 `fresh` 可重建临时库（先关闭旧的 team test 服务窗口） |
| `start-v1.bat` | 默认库、端口 `8000`，打开主应用；服务已在运行则只打开浏览器 |
| `start-lab.bat` | 打开 Lab `/lab.html`（服务未启动会先启动） |
| `verify-v1.bat` | 跑独立 QA 门禁（40 tests + 21 live checks；使用临时库/端口，不碰默认库） |

> bat 会打开一个服务控制台窗口（`pi-love v1 server` / `pi-love team test server`）；保持它打开，Ctrl+C 或关窗口即停止。手动命令方式（不使用 bat）仍见下文。
>
> **上游更新监听**：使用 **DSH 原生自动化任务**（`schedule` 工具 / 侧栏「自动化任务」）把检查 prompt 定时投递回本会话，由 agent 拉取、跑门禁、写报告；不再使用自定义后台 watcher。流程与报告格式见 [`docs/v1/UPSTREAM-WATCH.md`](../docs/v1/UPSTREAM-WATCH.md)。

可选环境变量：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `PI_LOVE_PORT` | `8000` | 监听端口 |
| `PI_LOVE_HOST` | `127.0.0.1` | 监听地址 |
| `PI_LOVE_DB_PATH` | `v1/data/v1.sqlite3` | SQLite 文件；首次启动自动建表并 seed |
| `PI_LOVE_SEED_ON_START` | `1` | 首次启动是否自动 seed |
| `PI_LOVE_ENABLE_DEMO_LOGIN` | `1` | 本地一键演示登录后门；生产必须关闭 |
| `PI_LOVE_LLM_BASE_URL` / `PI_LOVE_LLM_API_KEY` / `PI_LOVE_LLM_MODEL` | 空 | 可选：OpenAI-compatible 抽取；不配置时使用本地确定性抽取 |
| `PI_LOVE_AI_BASE_URL` / `PI_LOVE_AI_MODEL` | `https://api.deepseek.com` / `deepseek-chat` | 可选：AI 模拟「鲸鱼」使用的 DeepSeek 兼容接口与模型 |
| `PI_LOVE_AI_DATA_DIR` | 与当前 SQLite 同目录 | 可选：`aiconfig` 与 `memory.md` 的存放目录（默认 `v1/data/`） |

- 首次启动会自动创建 10 个演示账号、会话历史，并跑一次初始结算（让聊天列表立即出现动态差异）。
- 重置演示数据：登录任一演示账号 → 管理页 →「重置演示数据」（或 `POST /api/admin/reset`）；会重建 DB 并回登录页。
- 默认演示账号密码（用于普通登录表单）：`pilove-demo-2026`；登录页也可一键以演示账号登录。
- **固定面板**：桌面主应用是 430px × `min(880px, 视口−48px)` 的固定面板，header / 底部导航 / 聊天输入固定，只有内容区滚动；移动端为全屏面板同样内滚。页面不再整体滚动。
- **算法调试台**：管理员在主应用「管理」页顶部点「打开算法调试台（宽屏）」，或直接打开 `http://127.0.0.1:8000/lab.html`。调试台只对管理员显示数据，包含：画像（原始答案/维度 value+confidence）、匹配门控/打分 C/K/S/π/plan、会话 consent/dynamics 存储 vs 卡片/A7L7/日特征/消息 eligible、抽取只读预览（不落库）、参数与 41 维注册表。契约见 [`docs/v1/LAB.md`](../docs/v1/LAB.md)。

## 明天验收：5 分钟主路径

1. 打开首页 → 点「林夏」演示登录（`is_admin=1`，可进管理页）。推荐页有 5 位候选（顾青柠、白露、温以宁、江晚、陈予安）；**没有任何分数/百分比/原始答案**。
2. 点「顾青柠」→ 详情显示「可能的共同点 / 可能的互补点」；「开始聊天」进入会话。匹配开关默认开启，可直接聊天。
3. 在聊天页或「我的」可以关闭/开启自己的匹配（账号级，影响所有会话）。关闭方自己的画像不更新；会话卡片动态只在双方都开启时计算；普通聊天始终照常，1.2s 轮询可见。
4. 重新开启匹配后，下一次结算会补算结算窗口 `T-7..T-1` 内关闭期间的消息；已有画像证据、日特征和动态保留、不删除。
5. 回会话列表：林夏↔周屿（高活跃）排前；林夏↔苏小满（低活跃）更淡但仍显示；林夏↔许青禾（好友）置顶且不淡化；林夏↔陆澈为普通 active 动态。**聊天气泡始终不淡化**。
6. 好友：在任意聊天页发起「好友申请」，对方演示账号登录后接受 → 联系人出现、会话置顶不淡化、从推荐消失；好友会话「隐藏/结束」会返回 409（按钮禁用）；恢复幂等。在聊天页或通讯录点「删除好友」→ 双方从通讯录移除、会话不再置顶，聊天记录与匹配状态保留，可重新加好友。
7. 隐藏/结束/恢复：非好友会话点「隐藏」→ 主列表消失 → 历史页出现 → 恢复。点「结束」时弹窗选择「结束后彻底不接收消息」或「对方发消息时给未读提醒」；之后在历史里打开该会话仍可修改这个设置；未读提醒会显示在「历史恢复」入口与历史卡片上，打开会话后清零。
8. 屏蔽/举报：在聊天页屏蔽某候选 → 双方推荐池互相排除；会话仍可打开、仍可发消息；不改变匹配开关/dynamics；屏蔽列表在「我的」只读；没有解除屏蔽按钮（v1 口径）。
9. 关系预期：我的 → 设为 `friend_only`；让一个 `romance_only` 的候选（或另一演示账号）不再出现在推荐；聊天仍正常。
10. 管理页（登录演示账号后底部/入口）：显示逻辑日期；「运行本日结算」→ 看 jobs 里 outcomes（processed / skipped_no_messages / skipped_not_effective / frozen / failed）；「时间旅行 +1 天」→ 再结算 → 苏小满卡片更淡；「重置演示数据」→ 恢复 seed。日志里有「未开启匹配不抽取；关闭后停止更新，重新开启会补算窗口内关闭期间的消息，已有派生保留」的说明。
11. 注册新用户 → 11 题问卷（可跳过；Likert 1–7、滑块 0–1、多选、开放题）→ 画像摘要只读 → 推荐 → 聊天；没有修改画像入口。
12. AI 模拟：我的 → 填入 DeepSeek API Key（缺失/错误提示「请输入正确api」，成功提示「接入成功」）→ 推荐顶部出现「鲸鱼」→ 开始聊天后鲸鱼由 API 回复；`aiconfig` 记录画像/关系预期/聊天偏好与角色卡，`memory.md` 每轮追加聊天记忆。角色卡默认「温柔大姐姐」，可切换「知心大哥哥 / 可靠的前辈」，也可添加/删除自定义角色卡（删除后 aiconfig 同步移除）。三张角色卡有各自的知识边界，禁止 OOC：温柔大姐姐懂生活、会安慰人但不懂写代码和计算机项目；知心大哥哥更懂运动和给人鼓励但也不懂项目；可靠的前辈会写代码、能检查项目，直接解决项目问题。切换角色卡立即生效，历史中其他角色的能力不会被新角色沿用。角色卡上方可「导出 memory」「读取外部 memory」「清除 memory」；清除会先弹红色确认按钮的弹窗，确认后同时清除当前用户 memory 与和「鲸鱼」的本地聊天记录（其他用户不受影响）。鲸鱼回复中可用 `|` 分隔多条消息，前端会按气泡长度逐条显示：20 字以内间隔 0.5–1 秒，21–50 字间隔 1–3 秒，超过 50 字间隔 3–5 秒；不会同时刷出。管理页还有仅管理员可见的「AI 调试 · 爽文模式」：开启后好感度默认 100/100，用户说交朋友/处对象会自动同意并进入朋友/对象关系模式；关闭后重置关系状态。

> 说明：演示使用**逻辑日期**（seed 当天 = 实际当天）。结算窗口为 `T-7..T-1`；所以当天新发的消息要在管理页「时间旅行 +1 天」后再运行结算才会进入窗口。这是刻意保留的「日结」语义，不是 bug。

## 页面

| 路由 | 内容 |
| --- | --- |
| `#/login` | 演示账号一键登录 / 邮箱登录 / 注册 |
| `#/onboarding` | 11 题首轮问卷（可跳过；提交后锁定） |
| `#/recommendations` | 推荐列表与详情（共同/互补理由） |
| `#/chats` | 会话列表（好友置顶、卡片透明度）；轮询刷新 |
| `#/chat/{conversation_id}` | 1:1 聊天、账号级匹配开关、话题、好友、隐藏/结束/恢复、屏蔽/举报 |
| `#/contacts` | 好友/通讯录 |
| `#/history` | 隐藏/结束历史与恢复 |
| `#/me` | 只读画像摘要、匹配开关、AI 模拟（DeepSeek）、关系预期、亲近/互补倾向、已屏蔽列表、退出 |
| `#/admin` | 管理员：逻辑日期、会话状态、结算、时间旅行、重置、jobs 日志；顶部有「打开算法调试台（宽屏）」入口 |
| `/lab.html` | 管理员独立桌面控制台：画像 / 匹配 / 会话 / 抽取 / 参数与维度（`docs/v1/LAB.md`；内部数值仅管理员可见） |

## 目录

```text
v1/
  run.py               启动入口（python v1/run.py）
  backend/             Starlette app、SQLite、auth、API、seed、静态托管
  engine/              算法桥（封装 prototype/algo_ref）：画像/推荐/结算/抽取/话题
  web/                 纯静态 SPA（index.html + app.js + styles.css + qa/selftest.js）
                       + 管理员调试台（lab.html + css/lab.css + js/lab.js）
  tests/               独立端到端 API + Lab + 前端静态验收（QA）
  data/                本地 SQLite（运行时生成，已 gitignore）
```

## 自动化验收

```powershell
# 独立验收（QA 维护；启动真实服务 + 临时 DB/端口，或 TestClient）
python scripts/verify_v1.py

# 前端 Node 自测
node v1/web/qa/selftest.js

# 算法桥自测
python -m unittest discover -s v1/engine/tests -t .

# 后端自测
python -m unittest discover -s v1/backend/tests -t .
```

**队友测试清单**：[`docs/v1/TEAM-TEST-CHECKLIST.md`](../docs/v1/TEAM-TEST-CHECKLIST.md)（含启动、账号、分工、逐项勾选、缺陷模板、回填表；建议用临时 DB 测试）。

最终结果见 [`docs/v1/verification-report.md`](../docs/v1/verification-report.md)（v1.1 追加见 §8）；独立 QA 报告见 [`docs/v1/QA-REPORT.md`](../docs/v1/QA-REPORT.md)（§11 为 Lab + 固定面板）；接口契约见 [`docs/v1/CONTRACT.md`](../docs/v1/CONTRACT.md)；Lab 契约见 [`docs/v1/LAB.md`](../docs/v1/LAB.md)。v1.1 门禁：**40 tests + 21/21 live checks PASS**；真实浏览器截图在 [`docs/v1/screenshots/`](../docs/v1/screenshots/)。

## v1 与生产目标的已知偏差（诚实说明）

- v1 用 **HttpOnly Cookie 会话**，不是生产 OpenAPI 的 Bearer JWT；API 路径统一加 `/api` 前缀，字段为 v1 精简版（但公开 DTO 的红线相同：无分数 / 无答案 / 无 confidence / 无 A7/L7/order_key）。
- v1 聊天用 **1.2s 轮询**，不是 WebSocket；单进程本地演示够用。
- v1 持久化用 **SQLite**，不是 PostgreSQL；`docs/prototype/data/schema.sql` 仍是生产蓝图。
- v1 的每日结算是**管理端触发的同步重算**（调用同一套 `algo_ref` 引擎），不是 APScheduler 定时任务；LLM 抽取默认本地确定性兜底，配环境变量才调用真实 OpenAI-compatible provider。
- 种子账号全部 `is_admin=1` 仅为了本地验收；演示登录 `/api/auth/demo` 是后门，进入生产前必须移除/限制。
- 原型阶段遗留非阻断项（如 `public_tags` 是否允许价值观短语）在 v1 保持算法参考口径（仅 interests/style 公共标签）；如需修改，后续单独评审。

## 自测与限制

- 当前环境无 PostgreSQL/Docker；v1 由 **独立 QA 的 API 端到端 + Lab 权限/只读测试（40 tests）+ Node 前端自测（433）+ 真实启动 smoke（21 live checks）** 验收；owner 自测为 engine 56 / backend 36。
- Lead 已在本机用 **Edge headless + puppeteer-core** 实测主应用固定面板、聊天输入固定、390×844 移动端、Lab 五区与抽取预览，截图归档在 `docs/v1/screenshots/`（`docs/v1/verification-report.md` §8.3）。**人工触屏/滚动惯性与视觉偏好仍需你在本机过一遍**；真实的 `PI_LOVE_LLM_*` provider、`failed` outcome 与并发仍未验证（见最终报告 §8.5）。
- 任何异常请先看终端输出与 `GET /api/admin/state` / jobs；删掉 `v1/data/v1.sqlite3` 或管理页重置可恢复初始 seed（会清空当前本地演示数据，包含你已创建的会话；请先确认）。
