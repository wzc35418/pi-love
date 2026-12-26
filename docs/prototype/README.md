# pi-love 原型（Stage 1 · 48 小时 × 2 人 + AI）

> 本目录是 pi-love **原型第一阶段**的总入口：可点击前端原型、数据/API 契约、算法可执行参考实现、自动化验收与独立审查。
> 本阶段不是生产实现：原型不接真实后端 / LLM / 数据库，所有演示数据在本地 mock；算法参考实现仅用 Python 标准库、可单测、可演示。

## 当前验收状态（Round 1 完成）

- 可点击原型 Node QA 自测：**460 passed / 0 failed**
- 算法参考实现：**116 tests OK**
- 自动化验收：**38/38**（`scripts/verify_prototype.py`，报告见 `verification-report.md`）
- 独立审查：**通过（原型阶段）**——红线 7/7；阻断 0、重要 0；环境限制与提示项见 `review/independent-review.md`
- 未在本机自动验证：真实浏览器交互（Edge headless 被沙箱拒绝）、真实 PostgreSQL 执行、真实 LLM / WebSocket 服务（阶段范围外）

## 先看什么

1. **可点击原型**：`prototype/web/index.html`（打开说明见 `prototype/web/README.md`）
2. **UX 规格**：`docs/prototype/ux/ux-flow.md`、`screen-spec.md`
3. **数据模型与 API 契约**：`docs/prototype/data/`、`docs/prototype/api/`
4. **算法规格与参考实现**：`docs/prototype/algorithm/algorithm-spec.md`、`prototype/algo_ref/`
5. **自动化目标与红线**：`docs/prototype/AUTOMATION.md`
6. **验收报告**：`docs/prototype/verification-report.md`
7. **独立审查**：`docs/prototype/review/independent-review.md`

## 当前已确认的关键口径

- 48 小时 × 2 人 + AI；原型范围按 48h Demo-P0 收敛。
- **无分数 / 无答案**：推荐与会话列表不出现匹配分数、问题答案；详情只给共同点 / 互补点理由。
- **同意门控**：单方同意不进入匹配；双方同意才进入；未同意对话不进入抽取 / 结算。
- **撤回只停止更新**：不新增 / 不更新该对话的派生特征；已有派生保留、不删除、不回溯；该对话动态匹配冻结；普通聊天照常；双方重新同意后只处理新消息。
- **淡化只在会话列表卡片**：排序 + 透明度；聊天内消息气泡不变；有地板、不自动消失；重新互动可恢复；好友置顶不淡化。
- **底线不可被互补抵消**：价值观冲突、屏蔽 / 举报、明确的关系预期硬冲突一票否决。
- 允许第三方 LLM / embedding 处理**双方有效同意**的对话；原型阶段不接网络，只做契约与参考实现。

## 48h Demo-P0 交付物

| 交付物 | 位置 | 负责人 / 任务 |
| --- | --- | --- |
| 可点击前端原型 + UX 文档 | `prototype/web/`、`docs/prototype/ux/` | `ux-prototyper` / task-1 |
| 数据模型（DDL）+ API 契约（OpenAPI 3.1） | `docs/prototype/data/`、`docs/prototype/api/` | `api-architect` / task-2 |
| 算法规格 + 可执行参考实现与测试 | `docs/prototype/algorithm/`、`prototype/algo_ref/` | `algo-designer` / task-3 |
| 自动化验证脚本 + 验收报告 | `scripts/verify_prototype.py`、`docs/prototype/verification-report.md`、本文件 | Lead |
| 独立红线 / 一致性审查 | `docs/prototype/review/independent-review.md` | `redline-reviewer` / task-4 |

## 可点击原型怎么跑

原型是**纯静态 HTML/CSS/JS**，没有构建步骤、没有外网依赖：

```powershell
# 在仓库根目录 pi-love/
python -m http.server 5173 --directory prototype/web
# 浏览器打开 http://127.0.0.1:5173/

# 或者直接双击打开 prototype/web/index.html
```

无浏览器的 Node QA 自测：

```powershell
cd prototype/web
node qa/selftest.js
```

> 本机环境的 Edge headless 在沙箱内因 `mojo/platform_channel` 拒绝访问而无法启动（不是原型的代码问题）。因此自动化验证使用 Node QA 自测 + 静态检查；浏览器实际交互需要你在本机打开验证。

## 算法参考实现怎么跑

在仓库根目录 `pi-love/`：

```powershell
python prototype/algo_ref/run_tests.py
# 或：python -m unittest discover -s prototype/algo_ref/tests -t prototype/algo_ref
```

只使用 Python 3.12 标准库；不需要 `pip install`、不需要联网 / API key。详见 `prototype/algo_ref/README.md`。

## 自动化验收

```powershell
cd pi-love
python scripts/verify_prototype.py
# 输出结果并写入 docs/prototype/verification-report.md
```

脚本检查：必需文件、OpenAPI YAML/$ref/DTO 禁出字段、schema 关键表与幂等约束、算法测试、原型 Node 自测、原型无网络依赖与本地资源、公开文案红线线索。

## 本阶段明确不做 / 已知限制

- 不接真实 LLM、不接真实后端、不做真实 WebSocket 服务；没有真实用户数据。
- 不启用 pgvector / embedding / Redis（列为 P1）；48h 全量两两计算足够。
- 不做问题树自动生长 / 聚类分支 / 版本迁移（P1 / P2）。
- 不做在线学习 / Beta 后验 / 排序学习 / A/B（P2）；只保留特征快照与参数。
- `schema.sql` 是可用作 DDL 草稿的静态产物，**未在真实 PostgreSQL 上执行**（本机无 psql/docker）。
- 独立审查与人工浏览器验证的结论见 `docs/prototype/review/independent-review.md` 与 `verification-report.md`；未完成项会被明确标注。
- 本阶段已确认 / 待确认决策见 `docs/开发计划书-v1.md` 第 8 节与本目录 `AUTOMATION.md`。
