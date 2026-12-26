# pi-love v1 · 本地可验收版

> 从静态原型推进到"真的能跑"的第一版：登录、问卷、推荐、私聊、按对话同意/撤回、每日结算（时间旅行）、会话卡片淡化、好友、隐藏/结束/恢复、屏蔽/举报、管理员日志。
> 后端 **Starlette + SQLite**，前端 **纯静态 SPA**（无构建、无外网）；不要求 pip install / Docker / PostgreSQL / 真实 LLM 密钥。

## 一键启动

在仓库根目录 `pi-love/` 下：

```powershell
python v1/run.py
# 打开 http://127.0.0.1:8000/
```

可选环境变量：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `PI_LOVE_PORT` | `8000` | 监听端口 |
| `PI_LOVE_HOST` | `127.0.0.1` | 监听地址 |
| `PI_LOVE_DB_PATH` | `v1/data/v1.sqlite3` | SQLite 文件；首次启动自动建表并 seed |
| `PI_LOVE_SEED_ON_START` | `1` | 首次启动是否自动 seed |
| `PI_LOVE_ENABLE_DEMO_LOGIN` | `1` | 本地一键演示登录后门；生产必须关闭 |
| `PI_LOVE_LLM_BASE_URL` / `PI_LOVE_LLM_API_KEY` / `PI_LOVE_LLM_MODEL` | 空 | 可选：OpenAI-compatible 抽取；不配置时使用本地确定性抽取 |

- 首次启动会自动创建 10 个演示账号、会话历史，并跑一次初始结算（让聊天列表立即出现动态差异）。
- 重置演示数据：登录任一演示账号 → 管理页 →「重置演示数据」（或 `POST /api/admin/reset`）；会重建 DB 并回登录页。
- 默认演示账号密码（用于普通登录表单）：`pilove-demo-2026`；登录页也可一键以演示账号登录。

## 明天验收：5 分钟主路径

1. 打开首页 → 点「林夏」演示登录（`is_admin=1`，可进管理页）。推荐页有 5 位候选（顾青柠、白露、温以宁、江晚、陈予安）；**没有任何分数/百分比/原始答案**。
2. 点「顾青柠」→ 详情显示「可能的共同点 / 可能的互补点」；「开始聊天」进入会话。此时双方都未同意 → 可以正常聊天。
3. 在聊天页打开「林夏同意」→ 对方尚未同意时仍不生效；用无痕窗口/另一浏览器以「顾青柠」演示登录，也打开同意 → 双方 effective；发消息，1.2s 轮询可见。
4. 顾青柠侧撤回同意 → 普通聊天继续；若该会话已有 dynamics 则冻结、保留原值；再次同意后只有新消息进入后续结算（旧消息/撤回期间消息不补算）。
5. 回会话列表：林夏↔周屿（高活跃）排前；林夏↔苏小满（低活跃）更淡但仍显示；林夏↔许青禾（好友）置顶且不淡化；林夏↔陆澈（单方同意）使用默认 0.5/1.0 且未进入匹配。**聊天气泡始终不淡化**。
6. 好友：在任意聊天页发起「好友申请」，对方演示账号登录后接受 → 联系人出现、会话置顶不淡化、从推荐消失；好友会话「隐藏/结束」会返回 409（按钮禁用）；恢复幂等。
7. 隐藏/结束/恢复：非好友会话点「隐藏」→ 主列表消失 → 历史页出现 → 恢复；结束同理；对方列表不受影响。
8. 屏蔽/举报：在聊天页屏蔽某候选 → 双方推荐池互相排除；会话仍可打开、仍可发消息；不改变 consent/dynamics、不冻结；屏蔽列表在「我的」只读；没有解除屏蔽按钮（v1 口径）。
9. 关系预期：我的 → 设为 `friend_only`；让一个 `romance_only` 的候选（或另一演示账号）不再出现在推荐；聊天仍正常。
10. 管理页（登录演示账号后底部/入口）：显示逻辑日期；「运行本日结算」→ 看 jobs 里 outcomes（processed / skipped_no_messages / skipped_not_effective / frozen）；「时间旅行 +1 天」→ 再结算 → 苏小满卡片更淡；「重置演示数据」→ 恢复 seed。日志里能直接看到「未同意不抽取」「撤回后冻结保留」。
11. 注册新用户 → 11 题问卷（可跳过；Likert 1–7、滑块 0–1、多选、开放题）→ 画像摘要只读 → 推荐 → 聊天；没有修改画像入口。

> 说明：演示使用**逻辑日期**（seed 当天 = 实际当天）。结算窗口为 `T-7..T-1`；所以当天新发的消息要在管理页「时间旅行 +1 天」后再运行结算才会进入窗口。这是刻意保留的「日结」语义，不是 bug。

## 页面

| 路由 | 内容 |
| --- | --- |
| `#/login` | 演示账号一键登录 / 邮箱登录 / 注册 |
| `#/onboarding` | 11 题首轮问卷（可跳过；提交后锁定） |
| `#/recommendations` | 推荐列表与详情（共同/互补理由） |
| `#/chats` | 会话列表（好友置顶、卡片透明度）；轮询刷新 |
| `#/chat/{conversation_id}` | 1:1 聊天、同意开关、话题、好友、隐藏/结束/恢复、屏蔽/举报 |
| `#/contacts` | 好友/通讯录 |
| `#/history` | 隐藏/结束历史与恢复 |
| `#/me` | 只读画像摘要、关系预期、亲近/互补倾向、已屏蔽列表、退出 |
| `#/admin` | 管理员：逻辑日期、会话状态、结算、时间旅行、重置、jobs 日志 |

## 目录

```text
v1/
  run.py               启动入口（python v1/run.py）
  backend/             Starlette app、SQLite、auth、API、seed、静态托管
  engine/              算法桥（封装 prototype/algo_ref）：画像/推荐/结算/抽取/话题
  web/                 纯静态 SPA（index.html + app.js + styles.css + qa/selftest.js）
  tests/               独立端到端 API 验收（QA）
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

最终结果见 [`docs/v1/verification-report.md`](../docs/v1/verification-report.md)；独立 QA 报告见 [`docs/v1/QA-REPORT.md`](../docs/v1/QA-REPORT.md)；接口契约见 [`docs/v1/CONTRACT.md`](../docs/v1/CONTRACT.md)。

## v1 与生产目标的已知偏差（诚实说明）

- v1 用 **HttpOnly Cookie 会话**，不是生产 OpenAPI 的 Bearer JWT；API 路径统一加 `/api` 前缀，字段为 v1 精简版（但公开 DTO 的红线相同：无分数 / 无答案 / 无 confidence / 无 A7/L7/order_key）。
- v1 聊天用 **1.2s 轮询**，不是 WebSocket；单进程本地演示够用。
- v1 持久化用 **SQLite**，不是 PostgreSQL；`docs/prototype/data/schema.sql` 仍是生产蓝图。
- v1 的每日结算是**管理端触发的同步重算**（调用同一套 `algo_ref` 引擎），不是 APScheduler 定时任务；LLM 抽取默认本地确定性兜底，配环境变量才调用真实 OpenAI-compatible provider。
- 种子账号全部 `is_admin=1` 仅为了本地验收；演示登录 `/api/auth/demo` 是后门，进入生产前必须移除/限制。
- 原型阶段遗留非阻断项（如 `public_tags` 是否允许价值观短语）在 v1 保持算法参考口径（仅 interests/style 公共标签）；如需修改，后续单独评审。

## 自测与限制

- 当前环境没有浏览器自动化（Edge headless 在沙箱内被拒绝）与 PostgreSQL/Docker；v1 由 **API 端到端测试 + Node 前端自测 + 启动 smoke** 验收，真实 390px 浏览器交互请按上面主路径人工过一遍。
- 任何异常请先看终端输出与 `GET /api/admin/state` / jobs；删掉 `v1/data/v1.sqlite3` 或管理页重置可恢复初始 seed。
