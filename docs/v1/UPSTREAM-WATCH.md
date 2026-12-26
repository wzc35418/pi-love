# 上游更新监听（Upstream Watcher）

> 目标：监听上游 `origin/master`；当上游有新提交时自动拉取；涉及功能路径的更新自动跑独立 QA 门禁；**无法测试**或**测试发现问题**时写成 Markdown 文档。
> 实现：`scripts/watch_upstream.py` + 根目录 `watch-upstream.bat`（Windows 双击）。

## 1. 怎么启动

```powershell
cd D:\AgentProject\Hackson\pi-love
watch-upstream.bat                 # 持续监听：默认每 60 秒检查一次
# 或者：
python scripts/watch_upstream.py --interval 60
```

- 双击 `watch-upstream.bat` 会打开一个控制台窗口（标题 `pi-love upstream watcher`）；保持窗口打开，Ctrl+C 或关闭窗口即停止。
- 它会在仓库根目录运行 `git fetch origin master`；不会要求输入密码（使用你现有的 git/SSH 配置；如果 SSH 不可用，会写入一条 fetch 失败的问题文档并且继续循环）。
- 想先快速验证/只跑一轮：`watch-upstream.bat --once`
- 想立即对当前 HEAD 手动跑一次门禁并记录结果：`watch-upstream.bat --test-now`
- 查看当前状态：`docs/v1/upstream-watch/LATEST.md`
- 查看所有事件：`docs/v1/upstream-watch/WATCH-LOG.md`

> 同时只建议运行一个 watcher。运行中的 8001/8000 手动测试服务不会自动重启；如果上游更新了后端代码，手动测试前请重启对应服务窗口以加载新代码（watcher 只负责拉取和验证，不会杀/重启你的服务）。

## 2. 行为逻辑

每轮：

1. `git fetch origin master`，取回上游最新提交 `FETCH_HEAD`。
2. 本地 HEAD 与上游关系：
   - **相同**：不做事（不重复测试，不刷文档）。
   - **本地落后 + 工作区干净**：`git merge --ff-only` 拉取上游全部新提交。
   - **本地落后 + 工作区有改动**：不拉取、不测试；写「无法测试：工作区有未提交改动」文档；等本地干净后下一轮重试。
   - **本地与上游分叉**：不拉取、不重置、不测试；写「无法测试：本地与上游分叉」文档；需人工 `git pull --rebase` 或协调。
   - **本地领先上游**：没有新上游更新，不做事。
3. 拉取后查看变更路径：
   - **功能路径** → 自动执行 `python scripts/verify_v1.py --json .tmp/upstream-watch-verify.json`（当前为 39 tests + 21/21 live checks；参考 `docs/v1/QA-REPORT.md`）。
   - **纯文档/非功能路径** → 只拉取，跳过测试，日志记录 `docs-only`。
4. 测试：
   - **通过**：记入 `WATCH-LOG.md`，`LATEST.md` 更新；不产生问题文档。
   - **失败**：生成 `issues/<时间>-<短sha>-test-failure.md`（含命令、退出码、失败行摘录、完整日志链接、变更文件）；**不会自动回滚/自动修复**。
   - **无法执行/超时**：生成 `test-error` / `test-timeout` 问题文档。
5. 状态记录在 `.tmp/upstream-watch-state.json`（gitignored）；同一提交不会每 60 秒重复测试/重复写同一问题；上游再推新提交才会再次触发。

### 什么算“功能路径”

- `v1/`、`scripts/`、`prototype/` 下任意文件
- 根目录下 `*.bat`
- `docs/v1/CONTRACT.md`、`docs/v1/LAB.md`

> 说明：上游**所有**新提交都会被拉取（保持本地最新）；只有变更包含上述功能路径时才跑自动测试。纯 README/QA 报告等文档更新只记录 `docs-only; tests skipped`。

## 3. 文档在哪里

自动生成的报告全部在 **`docs/v1/upstream-watch/`**，该目录已加入 `.gitignore`，**故意不提交**：这样 watcher 写报告不会弄脏工作区，后续自动 pull 才能持续工作。

```text
docs/v1/upstream-watch/
  LATEST.md          # 当前状态（最后检查/最后测试/最后一个问题文档）
  WATCH-LOG.md       # 所有事件的按时间列表（拉取、测试通过/失败、无法测试）
  issues/
    20261226-171500-abc1234-test-failure.md
    20261226-172000-def5678-untestable-dirty.md
    ...
  logs/
    20261226-171500-abc1234-verify.log   # 完整测试输出
```

问题文档里的链接是相对 issue 文件的 `../logs/...`；从 `WATCH-LOG.md` 中可以点进对应 issue。想把这些文档入库/分享，可手动复制或 `git add -f` 选定的 issue（注意别把敏感日志提交）。

### 问题类型

| `kind` | 含义 |
| --- | --- |
| `test-failure` | 自动测试（verify_v1.py）退出码非 0 |
| `test-timeout` | 测试超过 600 秒 |
| `test-error` | 测试命令无法启动/执行（如 Python 环境问题） |
| `untestable-dirty` | 上游有新提交，但本地有未提交改动，无法安全拉取/测试 |
| `untestable-diverged` | 本地与上游分叉，无法 fast-forward |
| `fetch-error` | `git fetch` 失败（网络/SSH/权限） |
| `pull-error` | fast-forward 意外失败 |
| `watcher-exception` | watcher 自身异常（带 traceback） |

## 4. 常用参数

```powershell
watch-upstream.bat                      # 每 60 秒轮询
watch-upstream.bat --once               # 只检查一轮
watch-upstream.bat --test-now           # 对当前 HEAD 立刻跑一次门禁
watch-upstream.bat --interval 120       # 2 分钟一次
python scripts/watch_upstream.py --branch main --remote origin
python scripts/watch_upstream.py --repo D:\path\to\pi-love
```

- `--test-now` 对当前 HEAD 跑测试并写日志/问题文档；不会拉取新提交。
- 清除 `.tmp/upstream-watch-state.json` 后重启会重新建立 baseline（不会自动重测旧 HEAD；需要立即测试用 `--test-now`）。
- 适合定时任务的单轮命令：`python scripts/watch_upstream.py --once`（Windows 任务计划程序可设为每 5 分钟；需要确保任务账户能访问 git remote 的 SSH 凭据）。

## 5. 边界与限制

- **不自动修复、不回滚、不提交、不 push**：测试失败会保留新代码 + 写问题文档，修复由人/Agent 另行处理。
- **不覆盖本地改动**：有未提交改动时只写 `untestable-dirty` 文档，不 stash/reset。
- **不自动重启服务**：如果 8001/8000 正在运行旧进程，拉取后需手动重启服务才加载新后端；前端静态文件刷新通常即可生效。
- **不保证发现所有 UI 问题**：自动门禁覆盖 API/红线/Lab/静态/启动检查；真实浏览器交互、触屏等需要按 `TEAM-TEST-CHECKLIST.md` 人工走查（Lead 另外用 Edge headless 做过补充）。
- **报告目录本地可见但不入库**：这是为了保持工作区干净、让自动 pull 可以持续；要长期保留/分享请手动导出。
- **网络/SSH 失败**：首轮写一次 `fetch-error` 文档，之后同一错误不重复写；网络恢复后下一轮自动继续。
- **多个 watcher 同时跑**：可能同时 fetch/pull；建议只开一个窗口。
- 上游更新如果改了 `verify_v1.py` 的调用方式（如移除 `--json`），watcher 会把它当作 `test-failure` 并写文档；需要人工更新 watcher 的测试命令。

## 6. 与现有启动脚本的关系

- `watch-upstream.bat` 只监听/拉取/测试/写报告；**不启动 Web 服务**。
- Web 启动仍用 `start-v1.bat` / `start-team-test.bat` / `start-lab.bat`。
- 如果 watcher 拉取到了功能性更新且测试通过，重启对应服务即可看到新版本；如果测试失败，先看 `docs/v1/upstream-watch/LATEST.md` 和最新 issue 文档。

---

*实现：`scripts/watch_upstream.py` · 启动：`watch-upstream.bat` · 本说明为跟踪文档；自动报告在 gitignored 的 `docs/v1/upstream-watch/`。*
