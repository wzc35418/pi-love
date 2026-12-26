# pi-love 原型阶段 · 自动化验收报告

> 本报告由 `scripts/verify_prototype.py` 生成，对应原型阶段（48h × 2 人 + AI）的 DoD 与红线。
> 自动化检查覆盖：文件、OpenAPI、SQL 结构、算法测试、原型 Node 自测、原型静态检查。
> 浏览器级截图/交互、真实 PostgreSQL 执行、真实 LLM 调用不在本脚本范围（见「限制」）。

- 检查项：**38**；通过：**38**；失败：**0**

## 分组结果

### files

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| 文件存在：prototype/web/index.html | PASS | 可点击原型入口（1412 bytes） |
| 文件存在：prototype/web/README.md | PASS | 原型运行 / 演示说明（59509 bytes） |
| 文件存在：prototype/web/qa/selftest.js | PASS | 原型 Node QA 自测（73260 bytes） |
| 文件存在：docs/prototype/ux/ux-flow.md | PASS | UX 流程 / 状态机 / 演示路径（55839 bytes） |
| 文件存在：docs/prototype/ux/screen-spec.md | PASS | 页面规格 / 文案 / mock 数据说明（55541 bytes） |
| 文件存在：docs/prototype/data/data-model.md | PASS | 数据模型（72958 bytes） |
| 文件存在：docs/prototype/data/schema.sql | PASS | PostgreSQL DDL 草稿（53035 bytes） |
| 文件存在：docs/prototype/api/openapi.yaml | PASS | OpenAPI 3.1 契约（129008 bytes） |
| 文件存在：docs/prototype/api/contract-notes.md | PASS | API 契约说明（83875 bytes） |
| 文件存在：docs/prototype/algorithm/algorithm-spec.md | PASS | 算法规格（122384 bytes） |
| 文件存在：prototype/algo_ref/README.md | PASS | 算法参考实现说明（27430 bytes） |
| 文件存在：prototype/algo_ref/run_tests.py | PASS | 算法测试入口（726 bytes） |
| 文件存在：docs/prototype/README.md | PASS | 原型总入口（5379 bytes） |
| 文件存在：docs/prototype/AUTOMATION.md | PASS | 自动化目标与验收红线（9969 bytes） |
| 可选文件：prototype/web/js/views.js | PASS | 85345 bytes |
| 可选文件：prototype/web/js/mock-data.js | PASS | 44742 bytes |
| 可选文件：prototype/web/js/store.js | PASS | 67286 bytes |
| 可选文件：docs/prototype/review/independent-review.md | PASS | 85894 bytes |
| 可选文件：prototype/web/css/app.css | PASS | 51353 bytes |
| 可选文件：prototype/web/js/app.js | PASS | 20164 bytes |

### api

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| OpenAPI YAML 可解析 | PASS | openapi=3.1.0 |
| OpenAPI 版本为 3.1.x | PASS | 3.1.0 |
| OpenAPI 必需路径齐全 | PASS | paths=34 |
| OpenAPI 无 score/confidence/order_key 等禁出字段 | PASS | 无 |
| OpenAPI 原文无 score / confidence 字面量 | PASS | score=0, confidence=0 |
| OpenAPI $ref 全部可解析 | PASS | refs=237 |
| OpenAPI 关键 DTO 字段齐全 | PASS | 无 |
| WebSocket 契约已记录 | PASS | 路径 /ws/chat 或 x-websocket 存在 |

### data

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| schema.sql 必需表齐全 | PASS | tables=24 |
| schema.sql 每日特征幂等唯一键 | PASS | UNIQUE(conversation_id, feature_date) |
| schema.sql 同意唯一键 | PASS | UNIQUE(conversation_id, user_id) |
| schema.sql 未启用 pgvector / 扩展 | PASS | 仅内置 PostgreSQL 功能 |

### algorithm

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| 算法参考实现测试通过 | PASS | exit=0, tests=116 |

### ux

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| 原型 QA 自测通过 | PASS | exit=0, passed=460, failed=0 |
| index.html 本地资源均存在 | PASS | refs=5 |
| 原型无网络 / 外链依赖 | PASS | 无 |
| 原型 JS 全部本地加载 | PASS | scripts=['js/mock-data.js', 'js/store.js', 'js/views.js', 'js/app.js'] |
| 原型公开文案无分数/百分比泄露（静态线索） | PASS | 未发现 |

## 人工验证 / 限制（Lead 已补写）

### 已完成的验证

- [x] **自动化验收 38/38 通过**（本脚本；文件、OpenAPI、SQL 静态、算法测试、原型 Node 自测、原型静态红线）。
- [x] **算法参考实现 116 tests OK**（标准库 unittest；覆盖 7 天窗口、沉默日、撤回冻结/重新同意、置信度门控、底线/契合/互补、探索、presence/opacity、DTO 禁出字段）。
- [x] **可点击原型 Node QA 自测 460 passed / 0 failed**（状态机全链路、全部视图渲染、DTO 形状、无分数/无答案、无网络；不含真实浏览器）。
- [x] **独立审查通过（原型阶段）**：红线 7/7、DoD 4.1–4.4 通过；阻断 0、重要 0。原 M1/M2/R2/R1 均已关闭，详见 `docs/prototype/review/independent-review.md` §0/§10/§11。
- [x] **跨交付物对齐**：presence 默认 0.50/opacity 1.0、宽限 0.60；block 不改变 consent/dynamics/可见性；好友 effective 仍结算；outcome 映射；`open/friend_only/romance_only`；`matching_preference.stated_similarity`；问卷 `slider`/`likert_value` 契约。

### 未本机验证（环境限制 / 阶段范围外）

- [ ] **真实浏览器 390px 交互/视觉**：Edge headless 在沙箱内启动失败（`mojo/platform_channel` 拒绝访问），无 Chrome，未实测；请按 `prototype/web/README.md` §3 在本机打开 `prototype/web/index.html` 过一遍。Node 自测覆盖了状态、DOM 结构、标签配平、静态连线与无网络，但不能替代浏览器交互。
- [ ] **PostgreSQL 16 执行 `schema.sql` smoke**：本机无 psql/docker；DDL 已静态检查（24 表 / 3 视图 / 8 函数 / 23 触发器、FK/触发器函数/关键 UNIQUE），但未实际执行触发器和视图。
- [x] **真实 LLM / embedding / WebSocket 服务**：原型阶段明确不接网络、不启动后端；本项属阶段范围外（非缺陷）。LLM 抽取只由 schema 校验 + 参考实现 fixture 覆盖。
- [ ] **官方 OAS 3.1 meta-schema**：由 API owner 在本机校验记录 0 errors（`contract-notes.md` §13）；独立审查者未离线复现（本机离线）。Lead 脚本只做 YAML 解析、$ref 与结构检查。

### 已知非阻断差异 / 待产品确认（不阻塞原型验收）

- **T3**：`public_tags` 来源——原型使用 values×2 + interests×2 + style×1；算法参考仅 interests/style。是否允许价值观短语进入公开摘要，需产品确认（当前原型会展示，算法参考不含）。
- **T5**：参数建议值区间——推荐量 4–12（API）/ 5–12（算法）/ 4–6（计划书）；`alpha_mid=0.06` 略超计划书建议 0.02–0.05；均属可配置建议默认值。
- **T7**：原型 `api.*` 的部分字段为内部 helper 形态（`groups`、`readonly`、`{cards}` 等），已在 README/UX 文档注明非 wire 响应。
- **原型 mock 题库 / 维度**为 UI 示意（11 题与维度 key 非生产 seed）；真实 seed 以 `algorithm-spec.md` + `admin/seed` 为准。原型未实现 slider 题 UI（API/算法已支持 `slider_value` 0–1 与 Likert 1–7）。
- **failed** 为 API outcome 保留值，原型未模拟（真实实现保留）；`skipped_no_messages`、`frozen` 等语义已对齐。
- 详细问题、关闭记录与环境限制见 `docs/prototype/review/independent-review.md`（§3 红线、§5 问题、§7 环境限制、§10/§11 最终复审）。

## 失败项（若有）

- 无
