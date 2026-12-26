# pi-love · 可点击前端原型（`prototype/web/`）

> 48h Demo-P0 的**移动端优先可点击原型**：纯 HTML / CSS / JS（classic script，无构建、无第三方依赖、无网络请求、无 API key），全部数据来自本地 mock，保存在当前浏览器的 `localStorage`。
>
> 版本：`2026.06.08-demo.3`（对齐 `docs/prototype/api` **1.1.1-prototype**：字段名与 1.1.0 一致，1.1.1 为 task-8 描述 / 示例同步；含 Lead 对齐决策与独立审查修复项）。它演示产品语义与界面状态，**不是生产前端**；真实排序 / 抽取 / 画像数据来自后端与 `docs/prototype/algorithm`、`prototype/algo_ref`。

---

## 1. 打开方式

**方式 A（最简单）**：直接双击 `prototype/web/index.html`。

- 所有脚本都是普通 `<script>`，不使用 ES module、`fetch`、XHR 或 WebSocket，因此 `file://` 也能打开；
- 图标、头像、favicon 全部是内联 SVG / 本地 CSS，没有任何外部资源；
- `file://` 下若浏览器禁用 `localStorage`，原型自动退化为内存状态（可演示，刷新后回到种子）。

**方式 B（推荐，稳定）**：

```bash
cd pi-love/prototype/web
python -m http.server 8000
# 打开 http://127.0.0.1:8000/
```

或用任意静态服务器。Node 18+ 仅用于运行自测脚本（见 §8）。

**重置演示**：登录页底部「重新载入种子数据」、管理端「重新载入种子数据」、或「我的 › 演示与设置 › 重置演示数据」。

---

## 2. 演示账号与种子场景

| 账号 | 说明 |
| --- | --- |
| 林夏 · 演示账号 A | 新用户，首次登录需完成首轮问题树（11 题，可跳过；也可「先跳过这一轮」） |
| 周屿 · 演示账号 B | 已预置画像（种子完成首轮），可直接进入推荐；需要对方配合同意 / 好友 / 撤回时切过来 |

**种子人物**（`js/mock-data.js → users / profiles`）：

| 人物 | 关系与首次出现 | 关系预期 |
| --- | --- | --- |
| 周屿（B） | A 推荐列表第 1 位；可直接打开与 TA 的私聊（初始无会话） | 顺其自然 |
| 陆澈 | A 推荐列表；互补更多、共同点更少（A 的典型答案下只显示「可能的互补点」，不编造） | 顺其自然 |
| 白露 | A 推荐列表；「只交朋友」——A 选「只想恋爱」时被硬条件排除 | 只交朋友（硬） |
| 闻川 | A 推荐列表；「只想恋爱」——A 选「只交朋友」时被硬条件排除 | 只想恋爱（硬） |
| 沈知夏 | 会话：双方同意、互动稳定；种子带 6 条 6月7日 待处理消息 | 顺其自然 |
| 苏小满 | 会话：**好友（种子已双向确认）**，且双方同意；卡片置顶、不淡化；**好友不改变同意**，仍按有效同意参与抽取/结算（种子带 2 条 6月7日 待处理消息） | 顺其自然 |
| 顾青柠 | 会话：**仅林夏同意** → 不抽取、不进入匹配；未进入匹配 → 不淡化（默认 opacity 1.00） | 顺其自然 |
| 温以宁 | 会话：**林夏已撤回**、温以宁仍同意 → 动态冻结；已有 2 个观察日保留；普通聊天照常 | 顺其自然 |
| 许青禾 | 会话：双方同意但安静了一阵；低存在感，适合演示「重新互动可恢复」 | 顺其自然 |
| 江晚 | 被林夏**隐藏** → 只在「历史恢复」出现 | 顺其自然 |
| 陈予安 | 被林夏**结束** → 只在「历史恢复」出现 | 顺其自然 |

> 只有 A / B 可切换视角；其余人没有登录入口（种子候选不会主动回复）。A 一旦与 B 开了对话，双方同时把对方移出推荐池；B 的推荐池为 林夏 / 沈知夏 / 苏小满 / 许青禾。

**初始卡片（林夏视角，按显示顺序）**

| 卡片 | 匹配同意 | 好友 | 显示状态（存在感 / 卡片透明度） | 说明 |
| --- | --- | --- | --- | --- |
| 苏小满 | 双方已同意 | 好友 | 1.00 / 1.00 · 置顶（state=friend） | 好友卡片始终置顶、不淡化；底层 dynamics 仍会按有效同意参与结算（种子 6月7日 的 2 条消息在首次手动结算处理） |
| 沈知夏 | 双方已同意 | — | 0.920 / 0.94 · active（即时 recency 视图） | 存储基线 0.956 / 0.97（6月7日 04:00）。6月8日卡片显示 0.920 / 0.94 **低于**存储基线：过了一天，recency 衰减大于 6月7日 新消息带来的抬升；新消息的作用是相对「没有新消息」时托住显示，不是把显示推到基线之上。结算后存储 0.956 → 0.962 / 0.97 → 0.97，卡片显示同步为 0.962 / 0.97 |
| 顾青柠 | 仅林夏同意 | — | 0.500 / 1.00 · default | 未进入匹配 → **不淡化**；提示「等待对方同意 / 只是普通聊天」 |
| 许青禾 | 双方已同意 | — | 0.325 / 0.46 · active | 安静了一阵；初次手动结算后降至约 0.233 / 0.39（display 0.325 → 0.233，排名后移） |
| 温以宁 | 林夏已撤回 / 对方已同意 | — | 0.249 / 0.40 · frozen | 冻结在最后一次结算；已有 2 个观察日保留；撤回后 1 条消息不抽取 |
| 江晚 / 陈予安 | 未同意 | — | 不在列表 | 历史恢复：已隐藏 / 已结束 |

> 上表数值是**内部展示值**（只在管理端展示），用户端卡片只体现排序与透明度，不显示任何数字。种子基线（6月7日 04:00）的存储值为：小满 1.000 / 1.00、沈知夏 0.956 / 0.97、许青禾 0.325 / 0.46、温以宁 0.249 / 0.40、顾青柠 0.500 / 1.00。
>
> **显示值 ≠ 存储值**：沈知夏的 0.920 / 0.94 是 6月8日 的即时 recency 视图（`displayDynamics` 用最新合格消息日重算 recency / silent，`a7/l7/mutual` 仍取存储值）；它低于存储基线 0.956 / 0.97 属正常，因为日期推进一天使 recency 自然衰减（新消息只是相对无新消息时托住显示）。管理端基线日志会同时列出「存储存在感 / 存储卡片透明度」与「当前卡片显示存在感 / 卡片显示透明度」；手动结算日志分别输出存储值与卡片显示值两行，结算后显示与存储对齐。

### 建议演示答案（让周屿详情同时出现共同点与互补点）

首轮 11 题可照此选，也可跳过任意题 / 整轮：

1. 一起慢慢变好　2. 先缓一缓，等情绪落地再慢慢聊　3. 和在意的人好好聊了聊　4. 一本书或一部电影 + 做饭，或者认真吃一顿（多选）　5. 窝在家里看点什么　6. 先理性地想一想　7. 把它想得更深一点　8. 先听，再慢慢加入　9. 委婉一点，多留些余地　10. 不用秒回，但会认真回　11. 都可以，看缘分

这组答案会让 A 的画像摘要为：「把『一起成长』放在心上，喜欢阅读与电影，也喜欢做饭与食物，相处时习惯委婉一点，多留些余地。」→ 周屿详情显示 **2 条共同点 + 1 条可能的互补点**；陆澈只显示互补点；白露、闻川各有共同点 + 互补点。跳过太多题时详情会诚实降级为泛化文案（不编造）。

> **题库说明（重要）**：原型 mock 里的 11 题与维度 key（`questionTree`、`dimensionMeta`、`phraseByKey` 等）是 **UI 示意数据**，**不是**算法注册表或 API seed；真实 seed 以 `docs/prototype/algorithm/algorithm-spec.md` 与 API `admin/seed` 为准。API 契约已支持 `question_type='slider'`（`slider_value` 0–1），`algorithm-spec` 的 Q03/Q04/Q05/Q09/Q10 使用滑块；本原型这 11 题仍用单选 / 多选选项来演示交互，**没有实现滑块题 UI**（见 §11 已知差异）。

---

## 3. 推荐演示路径（约 6–8 分钟）

> 与计划书 7.4 对齐。所有步骤只在本地点按，无网络。**卡住时先看管理端日志**，它会解释每一步为什么这样。

### 0. 登录与首轮问题树（2 分钟）

1. 打开 `index.html` → 点 **林夏（演示账号 A）** → 进入问题树「先认识一下你」。
2. 按建议答案作答；可点「跳过这题」（如第 7 题）或右上「先跳过这一轮」。
3. 完成后进入 **画像摘要**（只读）：摘要 + 标签分组 + 「不能手动修改」；无原始答案、无分数、无「类型」、无编辑入口。
4. 点「去看看为你留的人」→ 推荐列表。

### 1. 推荐列表与详情（1 分钟）

1. 推荐列表只展示：头像、简介、个标签、**私聊**入口；页面写明「没有答案，也没有分数」。没有百分比、排名号或匹配分。
2. 点 **周屿** → 详情：2 条「可能的共同点」+ 1 条「可能的互补点」；互补注明「只是可能，要看聊起来的感觉」；底部「只给理由，不给分数」「没有数字，也没有排名」。
3. 也可看 **陆澈**（互补更多、共同点更少——不编造）。

### 2. 直接开聊 + 话题 + 同意（1.5 分钟）

1. 周屿详情点「和周屿聊聊」→ 直接进入私聊（**无需对方先同意**）。
2. 聊天页：3 条模板话题（点一条放进输入框，可改写）；「匹配同意 · 未同意」+「加好友」小条；提示「目前只是普通聊天，不进入匹配」。
3. 发 2 条消息（如 `嗨，周屿。看到你也喜欢往山里走。` / `你周末一般去哪里走走？`）。
4. 点「匹配同意 · 未同意」→ 同意面板（说明双方同意、第三方模型结构化抽取、撤回只停止后续更新等）→ **同意用于匹配** → 顶部变「匹配同意 · 等对方同意」。
5. 面板底部有「切换为周屿的视角（演示）」。

> 此刻 A 的 2 条消息已发出但 `eligible=false`（同意前 / 单方同意期间的消息不进入抽取，也不补算）。

### 3. 管理端：未同意不抽取 + 首次手动结算（1 分钟）

从「我的 › 进入管理端（演示）」或直接 `#/admin`。

1. 先看 **种子基线 · 6月7日 结算**（stored 值）：
   - 处理：小满（好友仍按有效同意参与）、沈知夏、许青禾、温以宁（随后 09:12 林夏撤回 → 冻结在此值）；
   - `skipped_not_effective`：顾青柠（仅一方同意）、江晚 / 陈予安（隐藏 / 结束且未有效同意）。
2. 点 **手动结算 · 6月8日** → 新日志（最新在前；outcome 用 API 枚举，中文标签辅助）：
   - **林夏 ↔ 周屿**：`skipped_not_effective`（未双方同意 · 不抽取）；两人都未同意。排序 / 透明度保持 1.00。
   - **林夏 ↔ 沈知夏**：`processed`：处理 6月7日 的 6 条合格消息；派生观察日 7 → 8；**存储存在感 0.956 → 0.962、存储卡片透明度 0.97 → 0.97**；**卡片显示存在感 0.920 → 0.962、卡片显示透明度 0.94 → 0.97**（结算后显示与存储对齐）；列表第 2 位不变。
   - **林夏 ↔ 苏小满（好友）**：`processed`：好友关系不改变同意 → 仍按双方有效同意处理 2 条 6月7日 消息；派生观察日 2 → 3；存储存在感 1.000 → 0.704、存储卡片透明度 1.00 → 0.76（**仅内部；卡片显示一直是好友置顶 1.00**）。
   - **林夏 ↔ 许青禾**：`skipped_no_messages`（无新消息 · 仍重算动态）：不抽取；按窗口已有观察重算 → 存储存在感 0.325 → 0.233、存储卡片透明度 0.46 → 0.39（卡片显示同值）；排名第 5 → 第 6。
   - **林夏 ↔ 温以宁**：`frozen`：停止更新；已有派生保留（2 个观察日，不删除、不回溯）；存储冻结值 0.249 / 0.40；撤回后新增 1 条消息不抽取；卡片显示停在 0.249 / 0.40，排序 / 透明度不更新。
   - **林夏 ↔ 顾青柠**：`skipped_not_effective`（林夏已同意 / 顾青柠未同意）；`未双方同意：不抽取、不进入匹配；普通聊天照常`。
   - **林夏 ↔ 江晚 / 陈予安**：`skipped_not_effective` + 已隐藏 / 已结束（不参与排序）。
   - 摘要：`处理 2 / 无新消息 1 / 未生效跳过 4 / 撤回冻结 1`。
3. 再点一次 6月8日 手动结算：toast「已结算过…幂等」，不新增日志。

### 4. 双方同意 → 次日结算进入（1 分钟）

1. 切换为周屿（顶部账号头像 → 账号弹层 → 周屿；或同意面板底部按钮）。进入与 **林夏** 的对话 → 顶部「匹配同意 · 等你说好」→ 点开 → **同意用于匹配** → 顶部「匹配同意 · 已生效」。
2. 周屿回 2 条（如 `你好呀，最近常去城郊的一条小路。` / `你也喜欢户外吗？`）。
3. 回管理端点 **推进一天并结算**（到 6月9日）→ **林夏 ↔ 周屿** `processed`：
   - 处理同意后新增的消息 2 条（6月8日）；
   - 窗口内另有 2 条消息未处于双方有效同意：不计入、不抽取；
   - 新会话宽限期（3 天内）：存储存在感不低于 0.60（当前 0.600）；
   - 派生观察日 0 → 1；存储存在感 0.500 → 0.600、存储卡片透明度 1.00 → 0.68；卡片显示同值（0.500 → 0.600 / 1.00 → 0.68）；列表第 3 位不变。
4. 说明：新会话宽限期只保证「不低于 0.60」，所以进入匹配后卡片会从 1.00 略降到 0.68；这不是惩罚，后续互动够多会回升。

> 同一天已结算过时，请**先推进一天再结算**；这是窗口（T-7～T-1）的正确行为。

### 5. 撤回 → 冻结；普通聊天照常；已有派生保留（1.5 分钟）

1. 切回林夏 → 与周屿对话 → 顶部「匹配同意 · 已生效」→ **撤回同意** → 确认面板（再次说明只停止更新、已有保留、聊天照常）→ 撤回。
2. 顶部「匹配同意 · 你已撤回」+ 横幅冻结说明；林夏和周屿各再发 1 条消息：**消息正常显示、气泡不淡化**。
3. 管理端点 **推进一天并结算** → **林夏 ↔ 周屿** `frozen`：
   - 已有派生保留，不删除、不回溯重算：现有 1 个观察日；
   - 动态冻结在最后一次结算结果：存储存在感 0.600；存储卡片透明度 0.68；
   - 林夏撤回后新增消息 2 条：普通聊天照常，但不参与抽取与匹配更新；撤回期间的消息不补算；
   - 会话列表：保持第 3 位、卡片显示存在感 0.600、卡片显示透明度 0.68；排序与透明度不更新。
4. 「会话」页：周屿卡片「已撤回 · 不再更新」+「动态停在撤回前，聊天照常」，透明度停在 0.68，没有消失。

### 6. 重新同意 → 下一次结算解除冻结（只处理新消息）（1 分钟）

1. 林夏打开同意面板 → **重新同意**（周屿仍同意）。
2. 顶部显示「匹配同意 · 待下次结算恢复」，横幅说明「下一次结算后恢复更新，只处理此后的新消息；撤回期间的消息不补算；在那之前动态仍停在撤回前」——**`frozen` 保持到下一次成功结算**（对齐 `ConsentView.frozen`）。
3. 林夏、周屿各发 1 条新消息。
4. 管理端点 **推进一天并结算** → **林夏 ↔ 周屿** `processed`：
   - 只处理新的 2 条（6月10日）；窗口内另有 4 条消息未处于双方有效同意（2 条早期未生效 + 2 条撤回期间）不补算；
   - 派生观察日 1 → 2；冻结解除（frozen = false）；
   - 存储存在感 0.600 → 0.613、存储卡片透明度 0.68 → 0.69；卡片显示同值；列表第 3 位不变。
5. 低存在感会话：此时「许青禾」已经因连续沉默降到约 0.156 / 0.32（透明度约 0.32，仍在列表、不会消失）。

### 7. 低存在感与重新互动恢复（0.5 分钟）

1. 林夏打开 **许青禾** 对话，发一条消息（如 `最近还好吗？之前说的书单，我想起来了。`）。
2. 回「会话」：许青禾卡片**立刻变亮**（显示存在感约 0.638 / 透明度约 0.71；即时 recency 抬高，存储值不变）；toast「这段对话会先亮一点，下一次结算后正式重算」。
3. 说明：没有自动消失、不会变成 0；正式重算在结算后；如果一直只有单方热络，下一次结算会按沉默 / 单方规则回落（体现双方回应的含义）。聊天内气泡不受影响。

### 8. 好友双向确认（1 分钟）

1. 林夏与周屿对话 → 顶部「加好友」→ 说明「加好友需要双方确认；和『用于匹配』是两件事」→ **发出好友邀请**。
2. 林夏看到待回应横幅（含「切换为周屿」）；周屿视角看到「林夏想和你成为好友」+「好呀，成为好友 / 先不了」。
3. 周屿点 **好呀，成为好友** → 聊天出现「你们成为了好友。这段对话会一直保留，不再被淡化。」；顶部「好友」徽标。
4. 切回林夏：「会话」里周屿与苏小满两个好友卡片置顶、透明度 1.00、徽标「好友 · 置顶」；「通讯录」出现周屿与苏小满；周屿从推荐消失。
5. 再点周屿会话「⋯」：只提供屏蔽 / 举报，不再提供隐藏 / 结束。
6. 关键口径（已对齐契约）：**好友确认不改变匹配同意、可见性、屏蔽**。只要双方仍是有效同意，好友会话在后续结算中照常按有效同意处理（`processed` / `skipped_no_messages`；若之后撤回则 `frozen`），只是卡片始终置顶、透明度 1.00、不参与淡化与排序更新；若未达有效同意则 `skipped_not_effective` 或 `frozen`。管理端日志会写「好友关系不改变匹配同意…」并保持好友置顶行。
7. 此时若周屿撤回匹配同意：下次结算为 `frozen`，但周屿卡片仍置顶、透明度 1.00，不因同意状态或被淡化（两套独立）。

### 9. 隐藏 / 结束 / 历史恢复（0.5 分钟）

1. 林夏打开与 **顾青柠**（或任意非好友）对话 → 右上「⋯」→ **结束这段对话** → 确认。
2. 会话列表不再出现它；打开「我的 › 历史恢复」：种子里的 **江晚（已隐藏）**、**陈予安（已结束）**，以及刚结束的 **顾青柠（已结束）**。
3. 点「恢复到会话列表」→ 回到会话；**不会因此回到推荐列表**（系统不会主动再推荐）；只有本人可恢复。
4. 历史恢复只包含本人主动隐藏 / 结束的会话；**屏蔽不再自动隐藏入口，也不出现在历史恢复里**（见 §10）。
5. 管理端结算日志会对隐藏 / 结束标注「林夏 的列表：已隐藏 / 已结束（不参与排序）」。

### 10. 关系预期、屏蔽、举报、更想认识（1 分钟）

1. 「我的 › 关系预期」默认 **顺其自然（仅作参考）**；切到 **只想恋爱（明确条件）** → 推荐页 **白露**（只交朋友）消失，并提示「你现在把『只想恋爱』作为明确条件：期待不同的朋友，暂时不会出现在这里」。
2. 切到 **只交朋友** → **闻川** 消失、白露回来；切回顺其自然 → 剩余候选回来。
3. 「更想认识」是 **相近 ↔ 互补 滑块**（默认中性，内部值 0.5；映射 API `matching_preference.stated_similarity`，0 = 更想相近、1 = 更想互补）。拖动后松手即保存（`PUT /me/matching-preference`；`updated_at` 写入），页面只显示「略偏相近 / 都可以，看缘分（中性）/ 略偏互补」等文字（不显示数值）。它**只作参考**：不改变本原型的推荐结果，不进入画像 / 硬条件，不展示给他人。
4. 屏蔽（与契约对齐的 48h 默认）：
   - 推荐详情点「屏蔽 陆澈」→ 确认（「不会再出现在彼此的推荐里，匹配底线也会排除这段关系；对方不会收到通知；会话和消息都会保留，普通聊天照常；48 小时演示内不提供解除屏蔽。」）→ **陆澈立即从推荐消失**。
   - 「我的 › 屏蔽列表」只读显示已屏蔽的人（没有「解除屏蔽」按钮）；**48h 不提供解除屏蔽**，只能通过「重置演示数据」清空。
   - 在聊天里「⋯ › 屏蔽对方」：**会话仍留在列表**、聊天照常可发送、输入框不再禁用；顶部出现「已屏蔽 · 匹配已排除」与说明横幅；不把会话移入历史、不改变同意 / 好友 / 动态，也不把 `frozen` 置为 true（`consent.frozen` 只由撤回触发）。对方不收到通知。
   - 屏蔽只影响**推荐池与匹配底线 gate**：被屏蔽（任一方向）的 pair 从双方推荐池移除；但不影响正常结算（好友 + 有效同意的会话仍按有效同意处理）。
   - 若之前已撤回，冻结来自撤回（`consent.frozen=true`），与屏蔽无关；若只有屏蔽，`consent.frozen=false`。
5. 举报：推荐详情或聊天「⋯」→ 选原因（可多选，未选时提交禁用）→ 可补充文字 → 可勾选「同时屏蔽对方」→ 提交 → toast「已收到你的反馈。对方不会收到通知。」→ 闻川从推荐移除（底线规则）；举报与屏蔽记录只保存在本地演示数据；管理端审计区可看到；举报不会自动隐藏会话。
6. 管理端底部 **最近同意 / 好友 / 安全事件** 会记录操作（屏蔽、举报等），便于演示核对。

### 11. 其他可演示分支

- **跳过路径**：登录 A → 「先跳过这一轮」→ 画像「还有很多地方，等以后慢慢了解。」→ 推荐仍出现（探索），但周屿详情不编造理由，显示「现在了解得还不多。先聊一聊，也许会发现一些共同点。」；聊天 / 话题 / 同意正常。
- **只答一题后跳过整轮**：画像只包含已答内容；理由只来自有依据的维度（如只显示 1 条共同点，不出现互补）。
- **T7：单方同意后撤回、从未双方生效**：先只让 A 同意再撤回（B 从未同意）→ `ConsentView.frozen=false`、`dynamics.state=default`（没有 dynamics 行），结算 outcome 为 `skipped_not_effective`，并说明「撤回发生在首次双方有效同意 / 结算之前：没有形成 dynamics，不置冻结」。
- **同一天幂等 / 时间旅行**：规则不变。时间旅行只影响演示日期与窗口，不加速真实时间。

---

## 4. 路由与页面

| 路由（hash） | 页面 | 说明 |
| --- | --- | --- |
| `#/login` | 登录 / 演示账号 | A / B 入口、管理端入口、重置种子 |
| `#/onboarding` | 首轮问题树 | 11 题固定题；单选 / 多选（最多 4）；可跳过本题 / 整轮；答完不可回改 |
| `#/profile` | 只读画像摘要 | 模板摘要 + 三组标签；无编辑入口；无原始答案 / 数字 |
| `#/recommendations` | 推荐列表 | 头像、简介、标签、直达私聊；无分数 / 无答案 / 无名次 |
| `#/rec/:peerId` | 推荐详情 | 0–2 条可能的共同点 + 0–1 条可能的互补点；无分数；屏蔽 / 举报入口 |
| `#/chats` | 会话列表 | 好友置顶 + 按存在感（卡片显示值）降序；平局按最新消息时间降序（仅 messages、不含系统事件；无消息视为最旧）→ `conversation_id` 升序；卡片透明度随存在感；不自动消失；隐藏 / 结束入口只在聊天「⋯」 |
| `#/chat/:convId` | 一对一聊天 | 消息流、3 个话题、匹配同意、加好友、隐藏 / 结束 / 屏蔽 / 举报；气泡永不淡化 |
| `#/contacts` | 通讯录 | 好友列表；好友会话置顶、一直保留、不淡化、彼此退出推荐（屏蔽不改变通讯录） |
| `#/me` | 我的 | 画像摘要入口、关系预期、更想认识滑块（stated_similarity）、隐私与同意记录、历史恢复入口、只读屏蔽列表、演示设置（切换账号 / 管理端 / 重置 / 退出） |
| `#/history` | 历史恢复 | 被本人隐藏 / 结束的会话；仅本人可恢复 |
| `#/admin` | 管理端 · 演示 | 种子、时间旅行、手动结算、幂等、结算日志（outcome 用 API 枚举）、门控状态板、审计事件、口径与红线 |

底部导航：推荐 / 会话 / 通讯录 / 我的。弹层：账号、重置、同意、撤回确认、好友、更多、隐藏 / 结束确认、屏蔽确认、举报。

---

## 5. Mock 数据、状态与 DTO

静态数据集中在 `js/mock-data.js`（`window.PILOVE_MOCK`）；规则 / 结算 / DTO 在 `js/store.js`（`window.PILove.store / actions / api`）；HTML 在 `js/views.js`；路由与事件在 `js/app.js`。

### 5.1 状态字段（`localStorage['pi-love-proto-v1']`，version = `2026.06.08-demo.3`）

```js
{
  currentUser, currentDay, profiles, expectations,
  matching_preference: { u_a: { stated_similarity: 0.5, updated_at: null }, u_b: {...} },  // 0 相近..1 互补
  onboarding: { u_a: {...}, u_b: {...} },
  conversations: {
    [convId]: {
      id, users, created_day,
      consent: { [userId]: { status:'none'|'granted'|'revoked', day, time, seq? } },
      friend: { status:'none'|'pending'|'friends', requester, day, time },
      visibility: { [userId]: 'active'|'hidden'|'ended' }, visibility_meta,
      daily: { [day]: { a, b, l } },
      messages: [{ id, seq, sender, text, day, time, eligible, processed }],
      system_events: [{ seq, day, time, text }],
      dynamics: { presence, opacity, state, settled_once, settled_day,
                  frozen, frozen_revoked, a7, l7, mutual_score, last_message_day }
    }
  },
  blocks: [{ by, target, day, time }], reports: [], runs: [], settled: {}, audit: [], seq
}
```

- **eligible 只在发送时判定 = `双方 consent 都是 granted`**；好友关系与屏蔽不改变同意、也不改变发送资格。同意前 / 单方同意期间 / 撤回期间的消息 `eligible=false`；撤回时把在途未处理消息作废；重新同意只处理此后的新消息。
- **`frozen_revoked`**：仅当会话曾经形成结算动态（`settled_once=true`）时，撤回才置位；重新同意后保持到下一次成功结算（清除），与 `ConsentView.frozen` 一致。**T7**：从未 effective 的撤回不冻结（`frozen=false`、state default）。
- **block**：只写 `blocks`（并让推荐池 / 匹配底线 gate 排除该 pair）；不修改会话 / 消息 / 可见性 / 好友 / 同意 / dynamics，也不自动隐藏、不禁发、不提供解除。
- **`dynamics`**：`default`（无 dynamics 行：未同意 / 未结算 / 未进入匹配）→ `presence=0.50, opacity=1.00, state='default'`；`active` 按结算更新；`frozen` 保留最后数值；`friend` 时卡片 `presence=opacity=1`（底层存储值仍随有效同意的结算更新）。
- **记录**：`runs`（基线 + 每次手动结算，最新在前）；`settled[day]` 幂等；`audit` 最多 300 条。

### 5.2 与 `docs/prototype/api`（1.1.1-prototype）对齐的 DTO

`window.PILove.api` 提供与契约「字段名对齐」的 mock DTO（供联调参考，无网络调用）：

| builder | 形状 / 说明 |
| --- | --- |
| `api.recommendationList(state, me)` | `{ items: [{ candidate_id, display_name, avatar_url, profile_summary:{ public_tags, public_line } }] }`（无 score / 无答案 / 无名次） |
| `api.recommendationDetail(state, me, peerId)` | 同上 + `reasons[]: { type:'common'|'complement', label, text }` + `note`（**`note` 为原型内部附加字段**） |
| `api.conversationCard(state, conv, viewerId)` | `{ conversation_id, peer:{id,display_name,avatar_url}, state, friend_state, friend_request_id, consent, dynamics:{presence,opacity,state,computed_for_date}, pinned, is_friend, last_message }`；`last_message.created_at` 为 mock ISO |
| `consent`（`ConsentView`） | `{ conversation_id, my_status, peer_status, effective, effective_since, frozen }`；`effective=false → effective_since=null`；重同意后、下一次成功结算前 `effective=true` 且 `frozen=true` |
| `api.conversationList(state, me, 'active'\|'hidden'\|'ended'\|'all')` | `{ cards: [...] }`（**`{cards}` 为原型内部 envelope**；服务端真实分页 / envelope 以 openapi 为准） |
| `api.contacts(state, me)` | `{ contacts:[{ user, conversation_id, profile_summary }] }`（**内部 envelope**） |
| `api.matchingPreference(state, me)` | `{ stated_similarity, updated_at }`（GET `/me/matching-preference` 形状） |
| `api.profileMe(state, me)` | **原型组合 helper（不是 wire 响应）**：`{ user, relationship_expectation:{mode,hard}, matching_preference:{stated_similarity,updated_at}, profile_summary:{public_tags,public_line,groups}, onboarding:{round,total_questions,answered_count,skipped_count,completed}, readonly:true }`。来源：`GET /profile/me`（`ProfileMeResponse` = profile_summary / onboarding / relationship_expectation，**不含** `matching_preference`）+ `GET /me`（`MeResponse` = user / relationship_expectation / matching_preference / profile_summary / onboarding）+ 原型附加 `groups` / `readonly`。`onboarding.total_questions=11` 为示意题库长度 |
| `api.topicsForPeer(peerId)` | `{ topics:[{ id, position, text }] }` |
| `api.toUserDto(user)` / `avatarUrl(user)` | `avatar_url` 为本地占位 `mock://avatar/<tone>/<initial>` |

> 以上 `api.*` 帮助函数的响应 envelope / 额外字段（如 `note`、`groups`、`cards`、`readonly`）是**原型内部形态**，不直接等同 openapi 响应 envelope；核心 item / reason / consent / dynamics / matching_preference 字段名按契约。机器可读的完整定义以 `docs/prototype/api/openapi.yaml` 为准。**注意**：`api.profileMe()` 是组合 helper（`GET /profile/me` + `GET /me`），不是 `GET /profile/me` 的 wire 响应——`ProfileMeResponse` 仍为 `{profile_summary, onboarding, relationship_expectation}` 且不含 `matching_preference`；`matching_preference` 只出现在 `GET /me`（`MeResponse`）与 `GET/PUT /me/matching-preference`。

**Action → 契约路由映射**（本地函数直接改 state，不发请求）：

| UI 动作（`actions.*`） | 对应契约 |
| --- | --- |
| `login / logout / switchAccount` | `POST /auth/login`（演示账号切换为原型便利，不是产品功能） |
| `onboardingSelect / Next / SkipCurrent / SkipRound / Prev` | `GET /questions/next`、`POST /questions/answers`（原型选项式 UI 与 API slider 字段的差异见 §11） |
| `setExpectation` | `PUT /me/relationship-expectation`（`open / friend_only / romance_only`） |
| `setMatchingPreference(me, 0..1)` | `PUT /me/matching-preference`（body `{stated_similarity}`；越界拒绝） |
| `ensureConversation(me, peerId)` | `POST /conversations {target_user_id}`（任一方向 block → 不新建） |
| `sendMessage` | `POST /conversations/{id}/messages`（无 WS，本地写入并渲染） |
| `grantConsent / revokeConsent` | `PUT / DELETE /conversations/{id}/match-consent` |
| `requestFriend / acceptFriend / declineFriend / cancelFriendRequest` | `POST /conversations/{id}/friend-request`、`POST /friend-requests/{id}/accept`（拒绝 / 收回为本原型演示补充） |
| `hideConversation / endConversation / restoreConversation` | `POST /conversations/{id}/hide\|end\|restore` |
| `blockUser / reportUser` | `POST /blocks`、`POST /reports`（48h 不解除屏蔽、不禁止发送、不自动隐藏） |
| `adminAdvanceDay / adminSettle / adminReset` | `POST /admin/time-travel`、`POST /admin/jobs/settlement`（幂等）、`GET /admin/jobs`、`POST /admin/seed` |

> `conversation_id` / `candidate_id` 在原型里是可读字符串（真实为 UUID）；`effective_since` / `updated_at` / `created_at` 由逻辑日 `day + HH:MM` 转 mock ISO；有 `effective_since` 时只处理 ≥ 该时间的消息。WS 事件、分页、鉴权等未实现。

### 5.3 管理端 outcome 码（对齐 `SettlementConversationOutcome`）

内部 `item.code` 只用契约枚举，中文标签只做展示（`views.js → CODE_CHIP`）：

| outcome（API 枚举） | 管理端中文标签 | 原型里的判定 / 行为 |
| --- | --- | --- |
| `processed` | 已处理 | 双方有效同意，且本次窗口处理到 ≥1 条新增合格消息（`message_count > 0`）；抽取 + 重算动态 |
| `skipped_no_messages` | 无新消息 · 跳过（仍重算动态） | 双方有效同意但窗口内没有新增合格消息；**不抽取**；原型仍按窗口已有观察 / 新会话宽限期重算动态（含宽限期 3 天 ≥ 0.60 的下限说明） |
| `skipped_not_effective` | 未双方同意 · 不抽取 | 不同意向未达双方有效同意，且没有可冻结的已形成 dynamics（一方同意 / 无人同意 / 撤回发生在首次生效前 / 隐藏或结束且未生效） |
| `frozen` | 已撤回 · 停止更新 / 冻结 | 未达双方有效同意且曾形成结算动态、因撤回冻结；不抽取、不更新动态；已有派生保留；记录冻结值、撤回后新增消息数 |
| `failed` | 处理失败 | 契约保留位；原型无 LLM / 后端失败路径，**当前不会产生** |

> 说明：已与 api-architect 确认并写入契约（openapi `SettlementConversationOutcome` description、`contract-notes.md` §10.3 / §14.1 第 7 条、`data-model.md` §4.16）：`skipped_no_messages` = effective、`message_count=0`、不调用 LLM，但仍可依据已有观测 / 宽限期重算或保留 dynamics（`dynamics_updated` 可为 true）；`failed` = 单会话异常（原型不模拟）。结算摘要 chips 只显示计数 > 0 的类别。

### 5.4 与算法参考实现的关系

- **权威实现**：`docs/prototype/algorithm/algorithm-spec.md` 与 `prototype/algo_ref/`；原型的 presence / opacity 是**简化演示公式**，用于让后台日志与卡片变化可解释，不是逐项复刻。
- 已对齐的常量：`unconsented_presence=0.50`、`opacity=1.00`（default 不淡化）、`grace_presence=0.60`、`grace_days=3`、`presence_floor=0.15`、`opacity_floor=0.20`（宽限期由算法保证；原型只用于演示与日志）。**卡片透明度最低 0.32**（地板映射 `0.20 + 0.80 × 0.15 = 0.32`；静默 1–2 天约 0.33、3 天起 0.32），永不自动消失。
- 演示公式（`js/mock-data.js → constants`，可调）：
  - `opacity = 0.20 + 0.80 × presence`；
  - `presence = 0.15 + 0.85 × sigmoid(1.8·A7 + 1.5·L7 + 2.8·recency + 0.5·mutual − 0.25·silent_days − 2.5)`；宽限期 `settle_day − created_day < 3` 时 `presence ≥ 0.60`；
  - `recency = clamp(1 − 距上次有效互动天数 / 7, 0, 1)`；`A7` 为窗口内 7 天行为分均值（沉默日计 0；日行为分 = `(0.35 + 0.65·balance) × (1 − e^(−消息数/3))`，`balance = 2·min(a,b)/(a+b)`）；`L7` 只在有观察日上平均；`mutual` = 双方都有消息的活跃日占比；`silent_days` = 窗口内无消息天数；
  - **即时 recency 视图**：若存在晚于 `last_message_day` 的 `eligible` 消息，`displayDynamics` 用最新合格消息日重算 recency / silent（`a7/l7/mutual` 仍取存储值），即时显示新的 presence/opacity（不写回存储）；下一次成功结算写入正式值并更新 `last_message_day`。它**不保证高于存储值**：日期推进带来的 recency 衰减可能更大——沈知夏初始卡片显示 0.920 / 0.94，低于基线存储 0.956 / 0.97（新消息只是相对无新消息时托住显示），结算后显示与存储对齐为 0.962 / 0.97。**管理端日志分别标签化**：`存储存在感 / 存储卡片透明度`（结算写入的存储值）与 `卡片显示存在感 / 卡片显示透明度`（会话列表当前显示值）；基线日志同时列出两者，手动结算分两行。
  - 对话质量 `L7` 的日值由**演示占位函数**给出（双方有消息 `0.55 + 0.05·min(a,b)` 封顶 0.80；仅单方 0.35）。真实实现是每日结算对「双方有效同意 + created_at ≥ effective_since 的新消息」做带置信度的 LLM 结构化抽取；原型不接模型。
  - 7 天窗口 `T-7 ～ T-1`；`daily` 以逻辑日索引；种子消息 / 观察日的 `eligible` / `processed` 标记保证手动结算与历史一致。
- **仍存差异**（原型取舍）：权重不同（参考实现 `w_l7=1.2, w_recency=1.0, w_mutual=1.0, w_silent=0.5, tau=3.0` 等）；无置信度门控 / 长期短期画像 / 契合分 / 互补分 / 探索配额 / 推荐排序；推荐顺序与过滤来自 `seedRecs` + 规则；L7 / 抽取为占位。**演示口径以计划书 + 算法参考实现为准，原型只负责呈现语义与界面。**

---

## 6. 红线与验收对照

| 红线 / 要求 | 原型落点 |
| --- | --- |
| 不显示分数 / 百分比 / 排名 / 问题答案 | 推荐 DTO 无 score 字段；卡片与详情只渲染摘要 / 标签 / `reasons[]`；画像只渲染派生短语；`qa/selftest.js` 有字段白名单与无数字断言；用户端不显示存在感 / 透明度数值 |
| 单方同意不进匹配 | `effective = my_status==='granted' && peer_status==='granted'`；消息 `eligible` 在发送时按双方有效同意判定；日志 `skipped_not_effective` 明确写「未双方同意：不抽取、不进入匹配」 |
| 双方同意才进结算；好友不改变同意 | 有效同意的会话进入结算（包括好友、被屏蔽但仍有有效同意的会话）；好友额外只影响卡片显示；单方 / 未同意 → skip |
| 撤回只停止更新、不删除已有派生、不回溯 | 撤回置 `frozen_revoked`（仅当已形成动态）；`frozen` outcome 不抽取、不更新动态；日志写明冻结值、已有观察日保留、不删除、不回溯；撤回期间消息不补算；普通聊天照常 |
| 重新同意只处理新消息 | `frozen_revoked` 保持到下一次成功结算；`eligible` 只对恢复后的新消息为 true；结算日志统计并排除撤回期间 / 同意前消息 |
| 未生效即撤回不冻结（T7） | 从未 effective 的撤回不置 `frozen`、无 dynamics 行（default），结算 `skipped_not_effective` 并解释原因 |
| 淡化只作用于会话列表卡片 | 仅会话列表卡片渲染 `opacity`；聊天页 `.bubble { opacity: 1 }`；`selftest` 断言聊天页无内联透明度 |
| 好友置顶、不淡化、退出推荐池 | 好友卡片 `pinned=true`、`presence=opacity=1`、`dynamics.state='friend'`；排序最前；不参与淡化 / 排序更新；双方退出推荐池；隐藏 / 结束好友被拒绝；仍可屏蔽（不改变好友 / 可见性） |
| 最低存在感、不自动消失 | 公式始终 `presence ≥ 0.15`（长静默约 0.151 起）；卡片不因低存在感被移除；卡片透明度最低 0.32（地板映射 `0.20 + 0.80 × 0.15`；静默 1–2 天约 0.33、3 天起 0.32）；只有本人隐藏 / 结束才离开列表 |
| 重新互动可恢复 | 新的 eligible 消息即时抬高卡片 recency（不写回），下一次成功结算写入正式值；聊天内低存在感横幅 + toast 说明 |
| 隐藏 / 结束不自动消失、只能本人恢复 | 按用户分别存 `visibility`；隐藏 / 结束不通知对方、不写共享系统事件；历史页只列当前用户的；恢复仅本人有效；恢复后不回推荐池 |
| 推荐理由无敏感维度 / 无数字 | `reasonTemplates` 只覆盖可解释 key；敏感维度（如 `values.faith` 注册表示意）永不进入理由 / 摘要；证据不足时降级为诚实文案 |
| 关系预期：默认顺其自然、仅明确选择为硬条件 | `friend_only` / `romance_only` 互斥才排除；`open` 不设限；`me` 与推荐页说明当前是「仅作参考」还是「明确条件」 |
| 屏蔽（block）：只影响推荐池 + 匹配底线 gate | 任意方向 block → 双方推荐池移除；不通知、不删会话 / 消息、不自动隐藏入口、不禁止发送、48h 不解除；不改 consent / 好友 / 可见性 / dynamics；`consent.frozen` 只由撤回触发；聊天输入仍可用；会话仍在列表 |
| 举报：独立记录、底线排除 | 举报让该 pair 退出推荐与匹配 gate（底线规则）；不自动等于 block（可选同时屏蔽）；不通知；不删消息；管理端审计可见 |
| 管理端可演示 | 种子数据、时间旅行、手动结算（幂等）、outcome 枚举日志、门控状态板、审计、口径与红线 |

---

## 7. 已知限制与原型取舍

1. **纯前端 mock**：无真实后端、认证、WebSocket、多端同步；数据只在本浏览器 `localStorage`（版本不匹配自动重置为种子）。两个标签页不会实时同步；用「切换演示账号」模拟双方。
2. **只有 A / B 可切换视角**；种子候选不会主动发消息（B 可配合回复，其余人只有种子消息）。演示「双方回应 → 恢复」请用周屿（B）；许青禾处可演示即时变亮。
3. **时间模型是逻辑日**：`day 0 = 6月8日`，日期随「时间旅行」变化；消息时间取真实本地时钟 `HH:MM`。不按真实时间自动结算。种子基线（6月7日 04:00）是静态构造的演示日志，不是真实 job run。
4. **演示公式是简化版**（见 §5.4），不是 `algo_ref` 的逐项实现；L7 与抽取是占位；无契合分 / 互补分 / 探索配额 / 实时排序；推荐顺序与筛选来自 `seedRecs` + 排除规则（已聊 / 好友 / 屏蔽 / 举报 / 硬预期冲突）。原型中 `stated_similarity` 也只记录、不改变推荐结果。
5. **题库 / 维度是 UI 示意**：11 题、选项原文、维度 key、family/layer 命名不承诺与算法注册表 / API seed 一致；API 已支持 `slider` 题型（0–1）而原型未实现滑块题 UI；`api.profileMe().onboarding.total_questions=11` 为示意题库长度。完整约定以 `algorithm-spec` + API 为准。
6. **屏蔽的 48h 默认**：不提供解除屏蔽（只能重置演示数据）；被屏蔽方不会收到任何通知；被屏蔽方仍可发消息（消息照常记录 / 显示，不拦截）。不提供解除好友（也不支持好友拒绝 / 收回——这两项为原型交互补充，API 48h 默认无拒绝 / 取消）。
7. **`skipped_no_messages` 的语义**：与契约确认一致——effective 且 `message_count=0`、不调用 LLM，但仍可依据已有观测 / 宽限期重算或保留 dynamics（`dynamics_updated` 可为 true）；原型在此 outcome 下会重算 / 更新显示（如许青禾 0.325→0.233）。`failed` 为单会话异常保留位，原型不模拟。
8. **数据安全 / 账号**：无真实登录；演示账号直接切换；`localStorage` 中明文本地保存虚构演示数据。
9. **可访问性与浏览器**：语义标签、`aria-*`、焦点样式、`prefers-reduced-motion` 已做基础；未做完整屏幕阅读器 / 多浏览器 / 像素级回归；目标为现代 Chromium / Safari / Firefox。`file://` 下个别浏览器限制 `localStorage`（自动退化内存）。
10. **没有实现**（按 48h 范围明确后置）：问题树自动生长、embedding / pgvector、学习排序、看板、图片 / 语音 / 群聊、消息已读、账号注销与导出、解除好友、解除屏蔽、举报审核后台、WS 实时推送等。

---

## 8. 自测

无需浏览器即可跑的逻辑 + 视图 + 契约字段 + 静态检查（Node 18+，无依赖）：

```bash
cd pi-love/prototype/web
node qa/selftest.js
```

当前版本：**460 项断言全部通过**（`460 passed, 0 failed`）。覆盖：

- 种子状态、登录、11 题问题树（含多选上限、跳过本题 / 整轮、只答部分题）；
- 画像只读与派生摘要；不出现原始答案文本 / 分数 / 数字；
- 推荐列表 / 详情：字段白名单、无 score、理由无数字、互补只说「可能」、证据不足时不编造；
- 直开私聊、3 个话题、发送消息；**单方同意 → 不生效 / 不抽取**；双方同意 → 次日结算只处理有效同意后的新消息；同意前 / 撤回期间不补算；
- 撤回 → `frozen`、普通聊天照常、已有派生保留、排序 / 透明度不更新；重新同意后冻结保持到下一次成功结算；T7 撤回从未生效不冻结；
- **好友 + 有效同意仍参与结算**（`processed` / `skipped_no_messages`），好友卡片置顶 1.00；好友撤回 → `frozen` 但卡片仍置顶不淡化；好友消息在双方同意时 `eligible=true`；
- **block 只影响推荐池 / gate**：不隐藏会话、不禁发、不改 consent / 好友 / 可见性 / dynamics、不置 frozen、无解除屏蔽；好友 + 屏蔽 + 有效同意仍被结算处理；被屏蔽的会话仍可发送；
- 隐藏 / 结束 / 恢复仅本人有效、恢复不回推荐池；举报 / 关系预期硬条件；
- **R1 会话列表平局**：等存在感时按最新消息时间（仅 messages，不含系统事件 / created_day）降序；无消息视为最旧并按 `conversation_id` 升序；无消息会话上的当天系统事件不会把它抬到有消息会话之前；`lastActivityKey` 仍供通讯录 / 历史 / 我的记录排序；
- **matching_preference**：默认 `{0.5, null}`、滑块值映射、写入 `updated_at`、越界拒绝、Me DTO 字段；
- 管理端：基线、手动结算、幂等、时间旅行、**全部 outcome 属于 API 枚举且无旧码**、摘要计数、outcome 日志文案、**基线同时列出存储值与当前卡片显示值（沈知夏 0.956/0.97 vs 0.920/0.94）**、**手动结算日志分列存储值与卡片显示值（沈知夏 存储 0.956→0.962 / 0.97→0.97，显示 0.920→0.962 / 0.94→0.97）**、门控状态板、审计与红线；
- 所有页面与全部 bottom sheet 的 Node 渲染 + HTML 标签配平 + `undefined / NaN / [object Object]` 检查；
- 静态连线：每个 `data-action` 有 handler；每个 `data-sheet` 有渲染分支；无 `fetch / XHR / WebSocket / module / import()`；无外部 `http(s)` 资源；CSS `.bubble` 固定 `opacity: 1`；无 `unblock` 残留；滑块 data-field + change 监听 + action 完整。

**不覆盖**：真实浏览器的像素级视觉回归、触屏手势、实际 `file://` 打开、屏幕阅读器、不同字体环境排版、真实网络 / WS / 后端。本会话沙箱内的 Edge headless 被环境限制（mojo IPC 被拒绝）无法启动，因此视觉与真实点击需由有浏览器权限者按 §3 路径过一遍；状态、交互路径与 DOM 结构已由 Node 自测覆盖。

---

## 9. 目录结构

```text
prototype/web/
  index.html          页面壳（无外部资源；内联 SVG favicon；classic scripts）
  css/app.css         设计 token、移动端 390px 优先组件与页面样式（含 .pref-range 滑块）
  js/mock-data.js     全部 mock：用户 / 画像 / 11 题 / 维度注册表 / 理由模板 / 话题 / 种子会话 / 常量
  js/store.js         状态、规则（同意 / 撤回冻结 / 结算 / 好友 / 安全 / 预期 / 倾向）、种子、DTO
  js/views.js         所有页面与 bottom sheet 的 HTML 构建（纯函数）
  js/app.js           hash 路由、守卫、事件委托、change / input 监听、滚动 / 焦点 / toast
  qa/selftest.js      Node 18+ 无依赖自测（状态机 + 视图 + DTO + 静态检查）
  README.md           本文件
```

相关文档：`docs/prototype/ux/ux-flow.md`（流程、状态机、演示脚本、文案原则、已知差异）、`docs/prototype/ux/screen-spec.md`（页面 / 组件 / 状态 / 字段 / 交互规格）。契约：`docs/prototype/api/`（openapi.yaml 1.1.1-prototype；`contract-notes.md` §14.1 本版修订；task-8 同步了 `RecommendationReason.label` 描述与示例）。算法：`docs/prototype/algorithm/`、`prototype/algo_ref/`。数据：`docs/prototype/data/`。

---

## 10. 版本记录

- `2026.06.08-demo.3`（本版，对齐修订）：
  - 默认 / 宽限统一：无 dynamics 行 → `presence=0.50, opacity=1.00, state=default`；`grace_presence=0.60`（3 天）；与 `algo_ref` / API 1.1.0/1.1.1-prototype 一致；不再写「默认 presence=1 排最前」。
  - **block 对齐契约**：只影响推荐池 + 匹配底线 gate；移除自动隐藏、禁用发送、解除屏蔽、`blocked→frozen`（`ConsentView.frozen` 只由撤回触发）；被屏蔽会话仍在列表、仍可发送、不移动历史。
  - **好友结算对齐**：好友不改变匹配同意；好友且有效同意仍参与抽取 / 结算；移除 `skipped_friend` 与好友不抽取逻辑；卡片仍置顶 1.00。
  - **outcome 改用 API 枚举**：`processed / skipped_no_messages / skipped_not_effective / frozen / failed`（中文标签保留，旧码全部移除）。
  - **T7**：从未 effective 的撤回不再冻结（不置 `frozen_revoked`；`frozen=false`），结算 `skipped_not_effective` 并注明无 dynamics 可冻结。
  - **matching preference**：新增 `matching_preference{stated_similarity 0–1, updated_at}`（默认 0.5 / null）；「我的 › 更想认识」改为相近↔互补滑块（`PUT /me/matching-preference` 形状）；`api.profileMe` 返回 `matching_preference` + onboarding 摘要。
  - 种子一致性：苏小满（好友）历史消息补 `eligible/processed` 标记，6月7日 的 2 条在首次手动结算按有效同意处理；管理端日志 / 摘要 / 自测 / 文档同步；自测扩展到 460 项全过。
  - 收尾（task-9，文档 / 注释 / 日志标签，不改行为）：T1 最低透明度口径统一为「最低 0.32（静默 1–2 天约 0.33、3 天起 0.32），地板映射 0.20 + 0.80 × 0.15」；T2 日志区分「存储存在感 / 存储卡片透明度」与「卡片显示存在感 / 卡片显示透明度」，基线同时列出两者，沈知夏初始显示 0.920/0.94 低于存储 0.956/0.97 已如实说明；T8 清理 `store.js` 旧注释与 `selftest` 旧枚举描述；T6 `RecommendationReason.label` 已对齐（API 1.1.1 采用分类展示标签）；记录 T3 `public_tags` 来源差异与 M1 方案 A（API 1.1.1 已落盘：好友 hide/end 返回 409、UX 保持拒绝）。
  - **R1（复审提示）**：会话列表平局次级键改为「最新消息时间」（新增 `lastMessageTimeKey`：仅 `messages` 的时间，不含系统事件 / `created_day`；无消息返回 `null` 视为最旧），平局顺序 = 最新消息时间降序 → `conversation_id` 升序；`lastActivityKey` 保留给通讯录 / 历史恢复 / 我的页同意记录排序。实测 seeded 初始顺序与全部演示检查点顺序不变；仅「刚打开、尚未发首条消息」的新会话排在所有有消息会话之后（如刚打开周屿时排在顾青柠之后；发首条消息后按消息时间参与平局）。自测新增 3 条 R1 断言，总计 460 项全过。
- `2026.06.08-demo.2`：对齐冻结 DTO（`ConsentView` 补 `conversation_id / effective_since`、`dynamics.computed_for_date`、topics `{id, position, text}`）；未进入匹配不淡化（opacity=1）；冻结粘性；即时 recency 抬高；时间旅行 / 幂等 / 重连页面渲染 + 403 项自测；移入 `pi-love/prototype/web/`。
- `2026.06.08-demo.1`：首个可点击版本。

---

## 11. 与 API / 算法 / 独立审查的一致性说明（供审阅）

**已对齐（本版修复）**：
1. 默认 dynamics：无 dynamics 行（未同意 / 未结算 / 未进入匹配）→ `presence=0.50, opacity=1.00, state=default`；重算排序仍按好友置顶 → 其余 presence 降序、default 用 0.50 参与（与 `api-architect` task-5 对齐）。`grace_presence=0.60`、`grace_days=3`；宽限期由算法保证，前端只透传 / 展示。
2. block：只影响推荐池 + 匹配 gate；不通知、保留会话 / 消息、不自动隐藏入口、不禁止发送、48h 不解除屏蔽、不改 consent / 好友 / 可见性 / dynamics；`consent.frozen` 仅由撤回触发。已移除自动隐藏 / 禁发 / 解除屏蔽 / blocked→frozen 的实现、文案与自测；屏蔽记录在「我的」只读展示。
3. 好友：不改变匹配同意；双方 effective 仍参与抽取 / 结算；卡片置顶不淡化；outcome 不含 `skipped_friend`。
4. 管理端 outcome 使用 API 枚举（`processed / skipped_no_messages / skipped_not_effective / frozen / failed`）；中文标签保留。
5. 明示倾向：`matching_preference.stated_similarity`（0 更想相近 · 0.5 中性 · 1 更想互补；默认 `{0.5, updated_at:null}`；值可 0–1）；「我的」为相近↔互补滑块；`api.matchingPreference` 形状 `{stated_similarity, updated_at}`；`api.profileMe`（组合 helper，非 wire 响应）含 `matching_preference` 与 `onboarding` 摘要；`GET /profile/me` 的 `ProfileMeResponse` 本身不含 `matching_preference`（以 openapi 为准）。
6. T7：撤回但从未双方生效 → 无 dynamics / 不冻结（`frozen=false`、state default），outcome `skipped_not_effective`。
7. 种子消息 / 观察日与手动结算一致（苏小满、沈知夏等）；「我的」隐私记录、「会话」卡片与日志同步。
8. T6 / M1：`RecommendationReason.label` 采用分类展示标签（「可能的共同点 / 可能的互补点」）；**openapi 1.1.1-prototype（task-8）已把 `RecommendationReason.label` 描述与示例同步为同义分类展示标签**（不再是「来自可解释维度的展示名」），与原型一致。M1 按 Lead 裁决方案 A **已落盘 API 1.1.1-prototype**：好友会话（`friend_links.status='friends'`）`hide` / `end` 返回 **409 `invalid_state_transition`**、`state` 保持 `active`、不写事件；`restore` 对好友幂等 200；UX 保持「好友不可隐藏 / 结束」（原型已拒绝并说明「好友会话会一直保留」），与契约一致。T10 / R1 会话列表平局排序：好友置顶 → presence 降序 → 最新消息时间降序（仅 messages，不含系统事件；无消息视为最旧）→ `conversation_id` 升序；原型 `listChats` 已由 R1 改用 `lastMessageTimeKey`（仅消息，无消息 `null`）并与 API 1.1.1 / 算法一致；`lastActivityKey`（消息 + 系统事件，回退 created_day）保留给通讯录 / 历史恢复 / 我的页同意记录排序。

**仍存差异 / 需注意**：
1. **题库与维度是 UI 示意**：11 题、选项文案、`dimensionMeta` 的 family/layer 命名（`pace` / `preference`、`mid/static`、`values.connection` 等）不是算法注册表或 API seed；真实 seed 以 `algorithm-spec` 与 `admin/seed` 为准。API `QuestionNode.question_type` 已含 `slider`，`AnswerResponse.response.slider_value` 为 0–1；`algorithm-spec` 的 Q03/Q04/Q05/Q09/Q10 用滑块，**原型未实现滑块题 UI**（仍为选项式单选 / 多选），后续需按最终题库与题型改 UI；作答映射也因此不逐字段对齐。
2. **`api.*` 是原型内部形态**：`conversationList` 的 `{cards}`、`contacts` 的 `{contacts}`、`recommendationDetail` 的附加 `note`、`profileMe` 的附加 `readonly` / `profile_summary.groups` 与 openapi envelope 不完全一致；核心 item / reason / consent / dynamics / matching_preference 字段名对齐。`api.profileMe()` 是**组合 helper（`GET /profile/me` + `GET /me`）**：`GET /profile/me` 的 `ProfileMeResponse` 仍是 `{profile_summary, onboarding, relationship_expectation}`、**不含** `matching_preference`；后者只在 `GET /me`（MeResponse）与 `GET/PUT /me/matching-preference`。
3. **`skipped_no_messages` 语义**：已确认并写入契约（openapi description、`contract-notes.md` §10.3 / §14.1 第 7 条、`data-model.md` §4.16）：effective、`message_count=0`、不调用 LLM，但仍可依据已有观测 / 宽限期重算或保留 dynamics（`dynamics_updated` 可为 true）；原型因此在该 outcome 下更新显示（例如许青禾 0.325→0.233）。`failed` 未模拟（真实实现的单会话异常保留位）。
4. **演示公式**：presence / opacity 采用简化权重与占位 L7（见 §5.4），不是 `algo_ref` 的精确实现；推荐顺序来自 `seedRecs`，`stated_similarity` 只记录不改推荐；L7 / 抽取不接 LLM。
5. **演示便利**：切换演示账号、好友婉拒 / 收回、时间旅行 / 手动结算 / 本地审计 / 重置等为原型演示所需；其中 `declineFriend` / `cancelFriendRequest` 不在 48h API 默认范围内（API 48h 无拒绝 / 取消）；其余如 48h 不解除屏蔽 / 不解除好友已与契约一致。
6. **验证限制**：本会话环境 Edge headless 无法启动（`mojo/platform_channel` 拒绝访问）；已用 Node 自测（460 项）覆盖状态 / 视图 / 静态连线 / 无网络检查，真实浏览器视觉与触屏需由有权限者按 §3 路径复核。
7. **T3 · `public_tags` 来源差异（待后续统一）**：原型 `profileOf`（`store.js` 约 L130–L156）生成 `public_tags` 的规则是 **values×2 + interests×2 + style×1**（最多 5 个，所以价值观短语如「一起成长」会进入摘要 / 推荐卡片 / 详情 / 画像）；算法参考 `algorithm-spec` §public_tags 只从 **interests / style 等非敏感维度** 取（兴趣标签 + 风格极性标签，按置信度 / 强度排序、去重、最多 5 个）；`openapi` / `data-model` 允许 explainable 非敏感维度，未明确是否含价值观短语。**这是待算法 / 产品确认的已知差异**；若最终不允许价值观短语进入摘要，需把 `store.js` 的 `tags` 生成去掉 `groups.values` 并补自测 / 文档。
8. **M1（已对齐，无差异）**：方案 A 已落入 API 1.1.1-prototype（好友会话 `hide` / `end` 返回 409 `invalid_state_transition`、`state` 保持 `active`、不写事件；`restore` 对好友幂等 200）；原型 `hideConversation` / `endConversation` 对好友已拒绝且说明「好友会话会一直保留」；两处一致，无需 UX 改动。

**独立审查项处理记录**（`redline-reviewer`）：
- 阻断 / 主要项：M1 好友 hide/end → **Lead 裁决方案 A，API 1.1.1-prototype 已落盘**（409 `invalid_state_transition`、state active、不写事件）；UX 保持拒绝（原型已拒绝）；M2（旧日特征 / 沉默日行 / 观测清理）Owner 为算法 / 数据，不属 UX 范围（api-architect 已确认与原型「无新消息重算 dynamics、outcome skipped_no_messages」不冲突）。
- task-7 已对齐：默认 / 宽限统一（0.50 / 1.00 / default；grace 0.60）；block 改为契约语义；好友结算并移除 `skipped_friend`；T7 不冻结；outcome 换 API 枚举；题库示意 / slider 已注明；`api.*` envelope / 组合 helper 已注明。
- task-9 收尾（提示项）：T1 最低透明度统一为「最低 0.32（静默 1–2 天约 0.33、3 天起 0.32）」；T2 沈知夏叙述改为「基线存储 0.956/0.97；当天显示 0.920/0.94（recency 衰减大于新消息抬升）」，日志区分存储值与卡片显示值；T3 `public_tags` 来源差异已记录（见上）；T6 `RecommendationReason.label` 已由 API 1.1.1 同步为分类展示标签（与原型一致）；T8 旧注释 / 旧枚举断言描述已清理；T7 内部 helper 形状与 T10 平局排序已分别见 §5.2 / 上文（T7 不阻塞、T10 Owner 为 API）。
- R1（复审提示，已完成）：原型会话列表平局次级键由 `lastActivityKey`（messages + system_events / created_day）改为 `lastMessageTimeKey`（仅最新消息时间；无消息视为最旧），平局 = 最新消息时间降序 → conversation_id 升序，与 API / 算法 T10 口径一致；seeded 初始顺序与全部演示步骤顺序实测不变（仅新建空会话在发出首条消息前排在所有有消息会话之后，如刚打开周屿时排在顾青柠之后）；`lastActivityKey` 仅保留给通讯录 / 历史恢复 / 我的页同意记录；自测新增 3 条 R1 断言，共 460 项全过。
- 未决 / 非 UX：T3 是否允许价值观短语进摘要（算法 / 产品）；T4 / T5 / T9 等 API / 算法提示项由对应 Owner 处理（T4 已在 API 1.1.1 修正示例 11 题与 `maxItems 5`；T10 已在 API 1.1.1 统一平局排序，与原型一致；T9 由服务层使用 `to_api_outcome` 映射，api-architect 已确认）。
