# pi-love 原型阶段 · 自动化目标与验收

> 本文件是原型阶段的「自动化工作目标」：说明我们要自动推进什么、由谁做、做到什么算完、每一步怎么验、哪些红线不能被自动化任务越过。
>
> 依据：`软件设想-整理-v2.md` 与 `docs/开发计划书-v1.md`；已确认边界：48 小时 × 2 人 + AI、允许第三方 LLM、撤回匹配同意只停止更新（不删除已有派生、不回溯重算）、淡化作用在会话列表卡片。

## 1. 本阶段自动化目标（Stage 1 · 原型设计）

完成 **pi-love 原型第一阶段**：不是生产实现，而是能讲清楚、能点、能验证的一套原型资产：

1. **可点击前端原型**：移动端优先，本地 mock，覆盖主流程与管理员时间旅行；
2. **数据与 API 契约**：PostgreSQL DDL 草稿 + OpenAPI 3.1 + 契约说明；
3. **算法规格 + 可执行参考实现**：维度/问题种子、画像置信度、LLM 抽取 schema、7 天结算、底线/契合/互补评分、presence/透明度、理由/话题模板，附可运行测试；
4. **自动化验证 + 演示/运行说明**：Lead 集成，脚本检查文件、结构、测试、红线与演示路径。

**不在本阶段**：真实 LLM 调用、生产认证、真实 WebSocket 服务、pgvector/Redis、问题树自动生长、在线学习、完整后台、正式 UI 框架接入。

## 2. 工作流与写入边界

| 任务 | Owner | 写入范围 | 交付 |
| --- | --- | --- | --- |
| `task-1` UX：可点击原型与界面规格 | `ux-prototyper` | `prototype/web/`、`docs/prototype/ux/` | `prototype/web/index.html` + 资源、`docs/prototype/ux/ux-flow.md`、`screen-spec.md` |
| `task-2` 数据模型与 API 契约 | `api-architect` | `docs/prototype/data/`、`docs/prototype/api/` | `data-model.md`、`schema.sql`、`openapi.yaml`、`contract-notes.md` |
| `task-3` 算法规格 + 参考实现 | `algo-designer` | `docs/prototype/algorithm/`、`prototype/algo_ref/` | `algorithm-spec.md`、可运行 Python 参考实现、测试、README |
| Lead 集成 | Lead | `docs/prototype/README.md`、`docs/prototype/AUTOMATION.md`、`scripts/`、`README.md` | 总入口、自动化检查脚本、集成验证、演示说明 |

> 写入边界是建议性的分工约定：队友只在各自范围内写；Lead 最后统一审阅并集成。发现跨范围问题时先发消息，不直接改对方文件。

## 3. 已冻结的验收红线（所有自动化任务必须通过）

1. **无分数 / 无答案**：推荐列表、详情、会话列表、对外 DTO 与前端中都不得出现匹配分数或问题答案；详情只给「共同点 / 互补点」理由。
2. **同意门控**：单方同意不进匹配；双方同意才进；未同意对话不进入抽取 / 结算（管理员日志需可证明）。
3. **撤回语义**：撤回后只停止更新——不新增 / 不更新该对话的派生特征，已有派生保留、不删除、不回溯重算；该对话的动态匹配（会话卡片排序 / 透明度）冻结；普通聊天照常；双方重新同意后只处理新消息。
4. **淡化范围与下限**：淡化只作用于**会话列表卡片**（排序 + 透明度），聊天内消息气泡不变；有存在感 / 透明度地板，不自动消失；重新互动可恢复；隐藏 / 结束只能本人恢复；好友置顶、不被淡化。
5. **底线优先**：价值观冲突、屏蔽 / 举报、明确的关系预期硬冲突在底线 gate 一票否决，不能被互补分抵消；互补只在通过底线且基本契合的候选上计算。
6. **第三方 LLM**：同意后允许把聊天发给第三方 LLM / embedding API；但需数据最小化、日志不落正文、provider 可切换；原型阶段不接网络，只做契约与参考实现。
7. **产品话术**：温和、不惩罚、不猎奇；不出现「你们不合适」「算法认定互补」等断言。

## 4. 每个交付物的 Definition of Done

### 4.1 前端原型（task-1）
- [ ] `prototype/web/index.html` 双击或简单静态服务器可打开；无构建、无外网依赖；
- [ ] 覆盖：登录 → 问题树（可跳过）→ 只读画像 → 推荐列表 → 详情理由 → 直接开聊 → 话题 → 同意 / 撤回 → 会话列表卡片排序与透明度 → 好友 → 隐藏 / 结束 / 恢复 → 屏蔽 / 举报 → 关系预期 → 管理端结算与时间旅行；
- [ ] 管理员日志能展示：单方同意不抽取、双方同意才处理、撤回后停止更新但已有派生保留；
- [ ] 无分数 / 无答案 / 无敏感维度泄露；
- [ ] 移动端 390px 可读、无阻断级交互问题；有 `README` / 已知限制。

### 4.2 数据 / API 契约（task-2）
- [ ] 数据模型覆盖计划书第 4 节的所有核心表，包含同意 / 撤回、派生来源、冻结动态的字段与不变量；
- [ ] `schema.sql` 结构一致、主外键与唯一键合理（特别是 `(conversation_id, day)` 幂等与同意唯一）；
- [ ] `openapi.yaml` 为 OpenAPI 3.1，路径 / 组件 / 引用完整，覆盖第 5.2 节 API 与 WS 契约；
- [ ] 公开推荐 / 会话 DTO 明确禁出 score / 答案；契约中写明撤回后行为；
- [ ] 记录校验方法与结果。

### 4.3 算法参考实现（task-3）
- [ ] `algorithm-spec.md` 与计划书第 6 节一致，并标注已确认 / 建议默认参数；
- [ ] 参考实现仅本地运行，无网络 / API key；可运行测试全部通过；
- [ ] 测试覆盖第 3 节红线 1～5 与 7 天窗口、沉默日、置信度门控、幂等边界；
- [ ] 有 README（命令 / 假设 / 简化 / 与 spec 的对应）。

### 4.4 自动化验证（Lead）
- [ ] 一个可重复运行的检查脚本，检查必需文件、OpenAPI 可解析、算法测试通过、关键禁出字段不出现、前端演示路径的关键标识存在；
- [ ] 生成一份简洁的验证报告（通过 / 失败 / 待确认）；
- [ ] 根级 `README.md` 有原型入口与运行命令；`docs/prototype/README.md` 聚合所有交付物。

## 5. 自动化检查与命令（Lead 集成后补全）

```powershell
# 仓库根目录 pi-love/
# 1) 算法参考实现测试（unittest，标准库）
python prototype/algo_ref/run_tests.py

# 2) 可点击原型 Node QA 自测
cd prototype/web; node qa/selftest.js; cd ../..

# 3) Lead 自动化验收（文件、OpenAPI、SQL 静态、算法测试、原型自测、静态红线）
python scripts/verify_prototype.py
# 输出 docs/prototype/verification-report.md
```

- OpenAPI 额外校验（独立审查脚本）：`python docs/prototype/review/checks/check_openapi.py`；官方 OAS 3.1 meta-schema 校验由 API owner 记录（0 errors）。
- 独立审查脚本目录：`docs/prototype/review/checks/`（只读检查；同时含原型 mock 探针 `check_web_mock.js`）。
- 验证报告：`docs/prototype/verification-report.md`；独立审查：`docs/prototype/review/independent-review.md`。
- 本机浏览器级交互 / 真实 PostgreSQL / 真实 LLM 未自动化：Edge headless 在沙箱内无法启动（`mojo/platform_channel` 拒绝访问），无 psql/docker，原型阶段明确不调用网络。这些是环境限制，已写入验证报告与独立审查 §7。

## 6. 自动化循环（每轮 Lead 怎么推进）

1. **分派**：Lead 把目标拆为可独立验收的任务，写入共享任务板并明确写入范围 / 验收条件；
2. **并行**：队友在各自范围内产出，先读文件再动手，过程中遇到跨范围决策发消息给 Lead；
3. **集成**：Lead 收齐结果，检查接口之间字段命名与语义的一致性，补齐总入口、脚本、演示说明；
4. **验证**：运行自动化检查；未通过项写成缺陷清单并回派给对应 owner（或 Lead 直接修小问题）；
5. **收敛**：全部红线与 DoD 通过后，更新本文件与报告；需要进入下一阶段（可运行实现 / 接入真实后端）时，由用户确认再开新目标。

## 7. 当前轮次（Round 1）结果

**状态：已完成（Round 1 原型阶段）**。执行路径：3 个并行任务 → 独立审查 → 一轮接口/字段/语义对齐（task-5/6/7）→ 独立审查收尾对齐（task-8/9）。

| 交付 | 结果 |
| --- | --- |
| `prototype/web/` 可点击原型 | ✅ `node qa/selftest.js`：**457 passed / 0 failed**；6–8 分钟演示路径见其 README §3 |
| UX 文档 | ✅ `docs/prototype/ux/ux-flow.md`、`screen-spec.md` |
| 数据/API 契约 | ✅ OpenAPI 3.1：34 paths / 39 ops / 89 schemas / 237 refs 可解析；官方 OAS 3.1 meta-schema 0 errors；公开 DTO 禁出键 0；`schema.sql`：24 表 / 3 视图 / 8 函数 / 23 触发器（静态，未在真实 PG 执行） |
| 算法参考实现 | ✅ **115 tests OK**；含红线集成测试、API outcome 映射、好友/枚举/滑块/stated_similarity 对齐 |
| 自动化验收 | ✅ `python scripts/verify_prototype.py`：**38/38**；报告 `docs/prototype/verification-report.md` |
| 独立审查 | ✅ 已完成：`docs/prototype/review/independent-review.md`；红线 7/7 通过；M1/M2 已按 Lead 裁决完成对齐（待最终复审附记） |
| 已知限制 | 浏览器级交互、真实 PostgreSQL、真实 LLM/WS 无法在本机自动化（环境限制）；详见验证报告与独立审查 §7 |

**未决 / 留给用户的决策**：`public_tags` 是否允许价值观短语（原型含 values，算法参考仅 interests/style；已登记为已知偏差）；是否进入下一阶段实现（真实 Next.js / FastAPI / PostgreSQL / LLM 接入）需用户确认。

## 8. 下一轮候选（需用户确认后再开）

1. 将 `prototype/web` 迁移为 Next.js 前端，接入 FastAPI mock API，联调 DTO；
2. 把 `algo_ref` 迁移为 `server/app/algo`，接入 PostgreSQL（执行 schema.sql 与触发器 smoke）、APScheduler 与真实 LLM 适配层；
3. 先打通 48h Demo-P0 主链路，再按 `docs/开发计划书-v1.md` 第 7 节排期推进剩余范围。
