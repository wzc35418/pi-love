# AGENTS.md

本文件定义 AI 编码代理（Agent）在本仓库中的工作方式与项目约定。所有 Agent 在修改代码、提交变更或创建 PR 前必须先阅读本文件。

## 项目简介

- 项目名称：pi-love
- 一句话描述：以价值观与精神契合为基础、同时允许互补的 1:1 私聊连接产品（主题「我爱你」，不按社会身份分类）。
- 当前状态：**v1.1 本地可验收版已交付（48 小时 × 2 人 + AI）**：`v1/` 是 Starlette + SQLite + API 驱动 SPA 的可运行本地全栈版；v1.1 增加**固定尺寸面板 + 内容内滚动**与**管理员算法调试台 `/lab.html`**；基线 v1.0 已推送 origin/master（`74e2783`）。原型阶段资产（`prototype/`、`docs/prototype/`）保留。尚未进入生产实现/部署。

## 技术栈与目录

- 目标技术栈（详见 `docs/开发计划书-v1.md` 第 3 节）：Next.js + TypeScript（前端），FastAPI + Python 3.12（API / WebSocket / 算法 / 每日任务），PostgreSQL 16，OpenAI 兼容 LLM；48h 原型不启用 pgvector / Redis / embedding。
- v1 本地验收版（当前可运行）：
  - `v1/run.py`：启动入口 `python v1/run.py` → `http://127.0.0.1:8000/`
  - `v1/backend/`：Starlette + SQLite + API + seed + 静态托管（`v1/backend/README.md`）
  - `v1/engine/`：算法桥，封装 `prototype/algo_ref`（`v1/engine/README.md`）
  - `v1/web/`：纯静态 API 驱动 SPA（`v1/web/README.md`）+ 管理员宽屏调试台 `v1/web/lab.html`（`css/lab.css`、`js/lab.js`）
  - `v1/tests/` + `scripts/verify_v1.py`：独立 QA 端到端 + Lab + 前端静态验收（v1.1：39 tests + 21/21 live checks）
  - `docs/v1/CONTRACT.md`、`docs/v1/LAB.md`、`docs/v1/QA-REPORT.md`、`docs/v1/verification-report.md`：契约、Lab 契约、独立 QA 报告、Lead 验收报告；`docs/v1/screenshots/` 为真实浏览器截图
- 原型阶段（历史保留）：
  - `prototype/web/`：纯静态 HTML/CSS/JS 可点击原型（本地 mock，无构建、无网络）。
  - `prototype/algo_ref/`：仅标准库的 Python 算法参考实现与 unittest（非生产代码）。
  - `docs/prototype/`：UX、数据/API 契约、算法规格、自动化验收、独立审查。
  - `scripts/`：自动化验证脚本（`verify_prototype.py`、`verify_v1.py`）。
- v1 与生产偏差（Cookie、SQLite、轮询、本地抽取等）见 `docs/v1/CONTRACT.md` §6 与 `docs/v1/verification-report.md` §5。

## 常用命令

```powershell
# 仓库根目录 pi-love/

# v1 本地可验收版：一键启动（默认 http://127.0.0.1:8000/；管理员调试台 /lab.html）
python v1/run.py

# v1.1 独立 QA 门禁（39 tests + 真实启动 21 项 smoke；含 Lab admin-only/只读/不落库）
python scripts/verify_v1.py

# v1 后端/引擎/前端自测
python -m unittest discover -s v1/backend/tests -t .
python -m unittest discover -s v1/engine/tests -t .
node v1/web/qa/selftest.js

# 原型阶段（历史）：可点击原型（纯静态）
python -m http.server 5173 --directory prototype/web
# 原型 Node 自测
cd prototype/web; node qa/selftest.js; cd ../..
# 算法参考实现测试
python prototype/algo_ref/run_tests.py
# 原型自动化验收检查
python scripts/verify_prototype.py
```

> 本机未安装 pytest；测试使用标准库 `unittest`。v1 不依赖 pip install / Docker / PostgreSQL / 真实 LLM 密钥；网页运行需要本机已有 Starlette、uvicorn、Pydantic、httpx。README 与验收报告均不依赖网络。

## Agent 协作规则

1. 先读后写：改动前先阅读相关目录、文档和本文件；不确定需求时先确认，不要臆测。
2. 小步提交：一次提交只做一件事，保持 diff 聚焦，不顺手改无关文件。
3. 拉取远端一律使用 `git pull --rebase`，保持线性历史。
4. 不提交敏感信息：密钥、token、密码、个人隐私数据一律不得入库；本地配置放 `.env` 等被忽略的文件。
5. 不擅自改历史：禁止 `git push --force`、重写已推送的历史，除非用户明确要求。
6. 完成后说明改了什么、为什么、如何验证。

## 提交规范（Conventional Commits）

提交信息格式：

```
<type>(<scope>): <description>

[optional body]

[optional footer]
```

常用 type：

| type | 用途 |
| --- | --- |
| feat | 新功能 |
| fix | 修复 bug |
| docs | 文档变更 |
| style | 格式调整，不影响逻辑 |
| refactor | 重构，不改变行为 |
| perf | 性能优化 |
| test | 测试相关 |
| chore | 构建、依赖、配置等杂项 |
| ci | CI 配置 |
| revert | 回滚 |

- description 用祈使句，简短明确，不以句号结尾。
- 破坏性变更在 footer 注明 `BREAKING CHANGE: ...`。
- 可附带 `Closes #123` 之类的 issue 关联。

示例：

```
docs: add empty README
feat(auth): support phone login
fix(api): handle empty response body
```

## 分支与 PR 流程

- 主分支：`master`（如需改为 `main` 请团队统一）
- 功能分支：`feat/<short-name>`、`fix/<short-name>`
- 合并前至少自测通过；PR 描述说明动机、改动点、验证方式。

## 代码风格

- （待补充：语言、格式化工具、lint 规则）
- 小函数、清晰命名、必要注释；不引入未讨论的新依赖。

## 安全与隐私

- 不在代码、日志、提交信息中暴露密钥或用户数据。
- 涉及鉴权、支付等敏感逻辑的改动，需要在 PR 中明确说明影响。
