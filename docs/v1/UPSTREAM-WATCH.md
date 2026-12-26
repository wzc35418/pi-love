# 上游更新监听（手动检查流程）

> 原 **DSH 定时自动拉取任务已按用户要求删除**（2026-12-26 21:26，任务 ID `schedule-1e7fbcab-c8e5-41b3-a2fd-f7f79eef2a34`）。
> 本文件保留为**手动/按需检查上游**的流程约定与报告格式；不再有后台定时任务自动触发。
> 之前自定义的 `watch-upstream.bat`、`scripts/watch_upstream.py` 也已移除：它们只能在后台拉取/测试/写文件，不会唤醒本会话。

## 1. 当前配置

- 本机 Web profile 仍启用 DSH 可选实验 bundle `@deepseek-ai/dsh-experimental-schedule-bundle`（用于需要时再创建任务）；本会话拥有 `schedule_create` / `schedule_list` / `schedule_update` / `schedule_delete` 工具，侧栏有「自动化任务」页面。
- **当前没有活动中的上游监听定时任务**：原每 10 分钟任务已删除；如需要重新自动监听，对 agent 说「重新创建上游监听（每 N 分钟）」或使用 `schedule_create`。
- 日常手动检查：对 agent 说「检查并拉取一下上游」，agent 按本文件 §2 流程执行；不需要定时任务。
- 报告目录 `docs/v1/upstream-watch/` 已 gitignore，保留用于记录检查事件与问题。

## 2. 手动检查流程（按需执行）

仓库：`D:\AgentProject\Hackson\pi-love`（如目录变化，以实际 workspace 为准）。

1. **取上游**
   ```powershell
   git fetch origin master
   git rev-parse HEAD
   git rev-parse FETCH_HEAD
   ```
   - `HEAD == FETCH_HEAD`：没有新提交 → 只回复一行，例如 `上游无更新（HEAD 0af9b48，2026-12-26 21:30）`；**不运行测试、不写任何文件**。
   - fetch 失败：按 §3 写 `fetch-error` 文档并简短汇报。
2. **工作区状态**
   - `git status --porcelain` 有未提交/未跟踪改动，且上游有新提交 → **不拉取、不覆盖、不 stash/reset**；写 `untestable-dirty` 文档（含 git status 输出），按 §3 更新日志并汇报。
3. **本地与上游关系**
   - 本地 HEAD 是上游的祖先 → 可以 fast-forward。
   - 本地与上游分叉（既不是祖先也不是后代）→ 不合并、不重置；写 `untestable-diverged` 文档（含 local/remote SHA 与最近提交）并汇报。
4. **拉取与分类**
   ```powershell
   git merge --ff-only FETCH_HEAD
   git diff --name-only <old-HEAD>..<new-HEAD>
   ```
   - **功能路径**：`v1/**`、`scripts/**`、`prototype/**`、根目录 `*.bat`、`docs/v1/CONTRACT.md`、`docs/v1/LAB.md` → 运行
     ```powershell
     python scripts/verify_v1.py --json .tmp/upstream-watch-verify.json
     ```
     捕获退出码与输出（失败时保存到 `logs/<时间>-<短sha>-verify.log`，并摘录失败行）。
   - **只有文档/README 等非功能路径** → 只拉取，跳过测试，记录 `docs-only; tests skipped`。
5. **记录**
   - 通过：更新 `docs/v1/upstream-watch/WATCH-LOG.md`（事件、commit 范围、变更文件、命令、退出码 0）；更新 `LATEST.md`；简短汇报。
   - 失败/超时/无法执行：按 §3 写 `test-failure` / `test-timeout` / `test-error` 文档；**不修改产品代码、不回滚、不重新提交**。
6. **汇报**：用 2–4 行中文总结：提交范围（旧→新短 SHA）、是否触及功能路径、测试结果、问题文档路径（如有）。只回复，不要主动提交/推送。

## 3. 报告与问题文档（写到 gitignored 的本地目录）

`docs/v1/upstream-watch/` 已加入 `.gitignore`：**故意不提交**，这样检查时写报告/日志不会弄脏工作区，也不会阻塞下一次 `git fetch` / `merge --ff-only`。

```text
docs/v1/upstream-watch/
  LATEST.md          # 当前状态：最后检查/最后测试/最后问题文档
  WATCH-LOG.md       # 所有事件（拉取、测试通过/失败、无法测试）按时间追加
  issues/
    <YYYYMMDD-HHMMSS>-<短sha>-<kind>.md
  logs/
    <YYYYMMDD-HHMMSS>-<短sha>-verify.log     # 可选：失败时保存完整 verify 输出
```

### 问题类型（`kind`）

| kind | 触发 |
| --- | --- |
| `test-failure` | `python scripts/verify_v1.py` 退出码非 0 |
| `test-timeout` | 测试超时（建议 600s） |
| `test-error` | 测试命令无法启动/执行 |
| `untestable-dirty` | 上游有新提交但本地有未提交改动 |
| `untestable-diverged` | 本地与上游分叉，不能 fast-forward |
| `fetch-error` | git fetch 失败（网络/SSH/权限） |

### 每份问题文档至少包含

```markdown
# <问题标题>
- 时间：YYYY-MM-DD HH:MM:SS +08:00
- 类型：`<kind>`
- 仓库：D:\AgentProject\Hackson\pi-love
- 本地 HEAD：`<sha>`；上游 origin/master：`<sha>`
- 变更文件：...（若有）
- 命令：`python scripts/verify_v1.py --json .tmp/upstream-watch-verify.json`
- 退出码：N；是否超时：是/否
## 原因
...
## 关键输出摘录
（失败行 + 最后 50–100 行）
## 完整日志
`logs/<...>.log`（若已保存）
## 建议
...
```

- `WATCH-LOG.md`：在文件末尾追加本次事件（无新提交时不写）。
- `LATEST.md`：覆盖为当前状态摘要（最后时间、结果、最后一个问题文档路径）。
- 如报告目录不存在，先创建。
- **纯文档/README 更新**与**无更新**都只记一行/不写，不要生成问题文档。
- **不要**对报告目录执行 `git add` / `git commit`；如确需分享某份问题文档，由用户手动复制 / `git add -f`。

## 4. 边界

- **不自动修复代码**：测试失败/无法测试只写文档，由人/另一个任务决定修复。
- **不自动提交或推送**，不执行 `git reset --hard`、`git push --force`，不覆盖本地未提交改动。
- **功能路径判定**以本文件 §2.4 为准；合同/算法契约变化（`CONTRACT.md`/`LAB.md`）也算功能路径。
- **与启动脚本无关**：`start-v1.bat` / `start-team-test.bat` / `start-lab.bat` / `verify-v1.bat` 仍在；上游更新后手动测试前请重启运行中的服务窗口（检查流程不会杀/重启你的服务）。
- 本流程现在不再自动触发；需要时由用户对 agent 发起（如「拉取一次上游并测试」）。
- 如以后重新创建定时任务：每次触发都会占用一个 agent 轮次并消耗 token；不需要时在「自动化任务」里停用/删除。
- 本文件是检查上游时 agent 和人类共同遵循的约定；调整流程请先更新本文件。

---

*原 DSH 定时任务（`schedule-1e7fbcab-c8e5-41b3-a2fd-f7f79eef2a34`）已于 2026-12-26 21:26 删除 · 报告目录：`docs/v1/upstream-watch/`（gitignored）· 自定义后台 watcher 已移除。*
