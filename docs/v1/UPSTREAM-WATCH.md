# 上游更新监听（DSH 原生自动化任务）

> 采用 **DSH 自带的 `schedule`（任务调度 / 自动化任务）**，不再使用外部 bat / 后台守护脚本。
> 之前自定义的 `watch-upstream.bat`、`scripts/watch_upstream.py` 已移除：它们只能在后台拉取/测试/写文件，**不会唤醒或触发本会话回复**；DSH 原生调度会把到期提醒投递回**原会话**（会话空闲或冷启动时也会恢复），从而触发 agent 继续回复。

## 1. 当前配置

- 已在本机 Web profile 启用可选实验 bundle：`@deepseek-ai/dsh-experimental-schedule-bundle`（原本默认未启用；已加入 `C:\Users\35828\.dsh\profiles\web\package.json` 的 `dsh.profile.bundles`，原文件备份为 `package.json.bak-schedule-<时间>`）。
- 启用后本会话拥有 `schedule_create` / `schedule_list` / `schedule_update` / `schedule_delete` 工具；侧栏也会出现「自动化任务」页面（可搜索/编辑/删除/查看运行记录）。
- 本会话已创建周期任务（绑定**本会话**）：
  - 标题：`pi-love 上游更新监听（每 10 分钟）`
  - ID：`schedule-1e7fbcab-c8e5-41b3-a2fd-f7f79eef2a34`
  - 规则：`every_seconds = 600`（每 10 分钟，固定间隔，首次对齐创建时间）
  - 到期时把调度 prompt 作为后续消息投递到本会话 → 触发 agent 执行本文件的「DSH 定时检查流程」并回复。
- 查看/修改/停止：
  - 对话里直接说「列出/暂停/改频率/删除上游监听」，agent 用 `schedule_list` / `schedule_update` / `schedule_delete` 操作；
  - 或 Web 侧栏 →「自动化任务」→ 找到 `pi-love 上游更新监听（每 10 分钟）` → 编辑规则 / 查看运行记录 / 删除。
  - 修改间隔用 `schedule_update` 传 `every_seconds`（最小 60 秒；间隔越短，触发 agent 轮次越频繁、token 开销越大）。
- 说明：DSH Schedule 的「投递成功」只表示提醒已进入原会话收件箱、不代表模型已执行完成；本会话需要 DSH Web 宿主在运行。宿主重启后任务仍持久化；重复任务停机期间只补发最近一次错过的时点。若 profile 以后被重新初始化，需要在插件管理页「官方」分组重新启用「自动化任务」。

## 2. DSH 定时检查流程（agent 收到调度 prompt 后执行）

仓库：`D:\AgentProject\Hackson\pi-love`（如目录变化，以实际 workspace 为准）。

1. **取上游**
   ```powershell
   git fetch origin master
   git rev-parse HEAD
   git rev-parse FETCH_HEAD
   ```
   - `HEAD == FETCH_HEAD`：没有新提交 → 只回复一行，例如 `上游无更新（HEAD 0f967b4，2026-12-26 17:50）`；**不运行测试、不写任何文件**。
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

`docs/v1/upstream-watch/` 已加入 `.gitignore`：**故意不提交**，这样定时任务写报告/日志不会弄脏工作区，也不会阻塞下一次 `git fetch` / `merge --ff-only`。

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
- **与启动脚本无关**：`start-v1.bat` / `start-team-test.bat` / `start-lab.bat` / `verify-v1.bat` 仍在；上游更新后手动测试前请重启运行中的服务窗口（定时任务不会杀/重启你的服务）。
- 定时任务每次都会触发一个 agent 轮次并消耗 token；如果当前不需要监听，在「自动化任务」里停用/删除，或告诉 agent 删除。
- 失败后不会在同一定时周期内重复拉取/重测；下一次调度按正常流程重新 `git fetch` 判断（若本地已更新到失败提交，可能再次触发测试；如需避免，先修复或暂时删除任务）。
- 本文件是「被定时触发后的 agent」和人类共同遵循的约定；调整流程请先更新本文件。

---

*DSH 原生任务：`schedule-1e7fbcab-c8e5-41b3-a2fd-f7f79eef2a34` · 报告目录：`docs/v1/upstream-watch/`（gitignored）· 上一次自定义后台 watcher 已移除。*
