# pi-love

以「我爱你」为主题的连接产品：不以社会身份或金钱实力给人分类，而以**价值观与精神契合**为基础，同时允许**兴趣、节奏、表达方式上的互补**，让志同道合但距离很远的人可以一对一私聊，慢慢成为朋友或恋人。

> 当前阶段：**v1 本地可验收版（48 小时 × 2 人 + AI）**。已从静态原型推进到可运行的全栈本地版：Starlette + SQLite + API 驱动的 SPA，覆盖登录、问卷、推荐、私聊、账号级匹配开关（默认开启）、每日结算/时间旅行、会话卡片淡化、好友、隐藏/结束/恢复、屏蔽/举报、管理员日志。尚未做生产部署、PostgreSQL、真实第三方 LLM 必选接入与安全加固。

## 🚀 明天验收：一键启动 v1

```powershell
cd D:\AgentProject\Hackson\pi-love
python v1/run.py
# 打开 http://127.0.0.1:8000/  → 点「林夏」演示账号一键登录
# 管理员调试算法：http://127.0.0.1:8000/lab.html（也可从「管理」页顶部进入）
```

**Windows 双击启动（.bat，仓库根目录）**：

| 文件 | 作用 |
| --- | --- |
| `start-v1.bat` | 启动 v1（默认库、8000），就绪后打开主应用；服务已运行则直接打开 |
| `start-lab.bat` | 打开算法调试台 `/lab.html`；服务未启动会先启动 |
| `start-team-test.bat` | **队友测试专用**：临时库 `.tmp\team-test.sqlite3` + 端口 **8001**，不碰默认库；同时打开主应用与 Lab |
| `start-team-test.bat fresh` | 先清空临时库再启动（需先关闭旧的 team test 服务窗口） |
| `verify-v1.bat` | 运行独立 QA 门禁（39 tests + 21 live checks，约 40 秒） |
| `watch-upstream.bat` | **监听上游** `origin/master`：有新提交自动拉取（fast-forward）；触及功能路径时自动跑门禁；测试失败/无法测试时写问题文档到 `docs/v1/upstream-watch/`（gitignored，避免弄脏工作区）。说明见 [docs/v1/UPSTREAM-WATCH.md](<docs/v1/UPSTREAM-WATCH.md>) |

> bat 会弹出一个服务控制台窗口（`pi-love v1 server` / `pi-love team test server`）；保持该窗口打开，按 Ctrl+C 或关闭窗口即停止服务。bat 只负责启动，不修改代码或默认数据库。

- v1.1 已更新：**主应用为固定尺寸面板 + 内部滚动**（桌面 430×min(880, 视口−48)，移动端全屏）；**新增管理员算法调试台 `/lab.html`**：画像原始答案/维度 value+confidence、匹配 gate/C/K/S/π/plan、会话 dynamics 存储 vs 卡片/日特征/消息 eligible、抽取只读预览（不落库）、68 项参数与 41 维注册表。契约：[docs/v1/LAB.md](<docs/v1/LAB.md>)。
- v1 使用说明与 5 分钟验收路径：[v1/README.md](<v1/README.md>)
- 队友测试清单：[docs/v1/TEAM-TEST-CHECKLIST.md](<docs/v1/TEAM-TEST-CHECKLIST.md>)
- 上游更新监听：[docs/v1/UPSTREAM-WATCH.md](<docs/v1/UPSTREAM-WATCH.md>)（`watch-upstream.bat`；报告在 gitignored 的 `docs/v1/upstream-watch/`）
- 接口契约：[docs/v1/CONTRACT.md](<docs/v1/CONTRACT.md>)
- 独立 QA 报告：[docs/v1/QA-REPORT.md](<docs/v1/QA-REPORT.md>)（§11 为 Lab + 固定面板）
- Lead 最终验收报告：[docs/v1/verification-report.md](<docs/v1/verification-report.md>)（§8 为 v1.1；含真实 Edge headless 浏览器实测与截图）
- 真实浏览器截图：[docs/v1/screenshots/](<docs/v1/screenshots/>)（固定面板、管理入口、Lab 画像/匹配/会话/抽取、移动端）

> v1 不依赖 Docker / PostgreSQL / pip 安装（使用本机已有的 Starlette、uvicorn、Pydantic、httpx）；首次启动自动建 SQLite、seed 10 个演示账号并跑一次初始结算。不调用真实 LLM，默认本地确定性抽取；配 `PI_LOVE_LLM_*` 才启用 OpenAI-compatible provider。

## 先读什么

- [软件设想（第二版）](<软件设想-整理-v2.md>)：产品依据，含已确认事项。
- [开发计划书（48 小时 × 2 人版）](<docs/开发计划书-v1.md>)：范围、技术栈、数据模型、算法实现方向、48h 排期与待确认项。
- [v1 接口契约](<docs/v1/CONTRACT.md>)：v1 端点、seed 剧本、红线与生产偏差。
- [v1 总览（运行/验收）](<v1/README.md>)：可运行版的启动、演示与自动化命令。
- [原型自动化目标](<docs/prototype/AUTOMATION.md>)：第一阶段原型目标与红线（历史阶段可参考）。
- [原型总入口](<docs/prototype/README.md>)：UX、数据 / API、算法参考实现与验证报告的聚合页。

## 原型入口

- 可点击原型：[prototype/web/index.html](<prototype/web/index.html>)（本地 mock，无需后端 / 网络；打开说明见 [prototype/web/README.md](<prototype/web/README.md>)）
- 算法规格与参考实现：[docs/prototype/algorithm/algorithm-spec.md](<docs/prototype/algorithm/algorithm-spec.md>)、[prototype/algo_ref/](<prototype/algo_ref/>)
- 数据模型与 API 契约：[docs/prototype/data/](<docs/prototype/data/>)、[docs/prototype/api/](<docs/prototype/api/>)
- 验证报告：[docs/prototype/verification-report.md](<docs/prototype/verification-report.md>)

## 已确认的关键口径

- **48 小时、2 人、有 AI 辅助开发**；原型按 48h Demo-P0 收敛。
- 匹配为**账号级开关、默认开启、可随时关闭**，不要求双方同意；开启者自己的消息用于更新自己的画像，会话动态仅在双方都开启时更新。
- **关闭后停止更新**：不新增 / 不更新关闭者的画像；已有派生保留、不删除；重新开启后，下一次结算会补算结算窗口内关闭期间的消息；普通聊天照常。
- 淡化只作用于**会话列表卡片**的排序和透明度，聊天内消息气泡不变。
- 不显示匹配分数或问题答案；底线（价值观冲突、屏蔽 / 举报、明确关系预期冲突）不可被互补抵消。
- 核心红线见 [docs/prototype/AUTOMATION.md](<docs/prototype/AUTOMATION.md>) 第 3 节。

## 目录

```text
pi-love/
  v1/                        # ★ v1 本地可验收版
    run.py                   # 启动入口：python v1/run.py
    backend/                 # Starlette + SQLite + API + seed
    engine/                  # 算法桥：画像/推荐/结算/本地抽取（封装 algo_ref）
    web/                     # API 驱动的静态 SPA
    tests/                   # 独立端到端 API 验收
    README.md                # v1 运行/验收说明
  docs/
    v1/                      # v1 契约 / QA 报告 / 验收报告
    开发计划书-v1.md
    prototype/               # 第一阶段原型文档与独立审查
  prototype/
    web/                     # 第一阶段可点击原型（静态 mock）
    algo_ref/                # 算法参考实现与测试（非生产代码）
  scripts/                   # 自动化验证脚本（verify_v1.py / verify_prototype.py）
```

## v1 自动化验收

```powershell
# 独立 QA（真实服务 + 临时 DB/端口；含 API e2e、红线、Lab 权限/只读、启动 smoke）
# v1.1 门禁：39 tests + 21/21 live checks PASS
python scripts/verify_v1.py

# 前端 Node 自测
node v1/web/qa/selftest.js

# 后端自测 / 算法桥自测
python -m unittest discover -s v1/backend/tests -t .
python -m unittest discover -s v1/engine/tests -t .
```

## 原型（第一阶段，历史保留）本地运行

```powershell
# 1) 可点击原型（纯静态；无需构建 / 无外网依赖）
python -m http.server 5173 --directory prototype/web
# 浏览器打开 http://127.0.0.1:5173/

# 2) 原型 Node QA 自测
cd prototype/web
node qa/selftest.js

# 3) 算法参考实现测试（Python 3.12 标准库；无需 pip install / 网络）
cd ../..
python prototype/algo_ref/run_tests.py

# 4) 自动化验收检查（会写入 docs/prototype/verification-report.md）
python scripts/verify_prototype.py
```

演示账号、种子场景、约 6–8 分钟的演示点击路径见 [prototype/web/README.md](<prototype/web/README.md>) 第 2–3 节。

## 协作

- 提交规范、分支与 PR 流程见 [AGENTS.md](<AGENTS.md>)。
- 本仓库中的原型代码用于验证产品流程与算法口径，不等同于最终生产实现。
