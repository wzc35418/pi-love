# pi-love v1 · 独立验收 QA 报告（task-13）

> 验收人：**redline-reviewer**（独立 QA；不参与 v1 实现）
> 日期：2026-12-26
> 依据契约：`docs/v1/CONTRACT.md`（冻结；本报告核对的是 **05:34 修订版**，含 `§4.2` recency 展示层说明、`§4.3` block 口径修正、`DynamicsView.state` 四值枚举）
> 验收范围：独立端到端 API 验收（A–G）、红线断言、前端静态检查、真实进程启动 smoke
> 只写范围：`v1/tests/**`、`scripts/verify_v1.py`、`docs/v1/QA-REPORT.md`（运行日志与临时 DB 在 gitignored 的 `.tmp/`）
> 未修改任何实现文件；未 git commit；`docs/v1/verification-report.md` 由 Lead 编写

---

## 1. 最终结论

## 通过（独立验收）

- **门禁结果**：`python scripts/verify_v1.py` → **`V1 QA RESULT: PASS`（exit 0）**
  - 独立 API + 前端静态 unittest：**26 tests，0 failures，0 errors，0 skipped**（16.6s）
  - 真实进程 `python v1/run.py` 启动 smoke：**12/12 live checks PASS**（临时 DB + 临时端口，自动起停）
  - Owner 自测（仅信息性，不计入门禁）：engine 32 tests OK / backend 25 tests OK / web selftest 252 passed, 0 failed
- **缺陷**：无未关闭的阻断级/重要级缺陷；1 阻断 + 1 重要 + 1 提示 均已由 owner 修复并由我独立复测关闭（§6）。
- **提示级遗留/未验证项**：无未关闭的重要问题；真实浏览器交互、真实 LLM、`failed` outcome、并发等见 §7（环境与范围限制，不阻断 v1 验收）。
- **结论**：v1 在其冻结契约（`docs/v1/CONTRACT.md`）与原型阶段红线范围内，**可进入验收/演示**；人工 390px 浏览器走查与最终 `verification-report.md` 由 Lead 收尾（§8 建议）。

**最终一次执行**：`2026-12-26 05:36:22 → 05:37:18`（依据 `docs/v1/CONTRACT.md` 05:34 修订版；之后未再改实现代码）。摘要 JSON：`.tmp/v1-qa-summary.json`；完整输出：`.tmp/verify_v1_run3.txt`。

---

## 2. 交付物与独立执行方式

### 2.1 我交付的文件

| 文件 | 作用 |
| --- | --- |
| `v1/tests/qa_support.py` | 独立 harness：每个测试类一个临时 SQLite（`PI_LOVE_DB_PATH`）、`create_app()` + Starlette `TestClient`；每测试 `POST /api/admin/reset` 回到 seed；断言助手（错误信封、卡片/Consent/Dynamics 严格形状、结算 canonical/counts、export）；不导入任何实现内部测试助手 |
| `v1/tests/test_e2e_api.py` | **6 tests**：A 启动/种子/演示登录/`/api/me`/admin state、未登录 401、G 静态路由/SPA fallback/`/api/*` 404、B 注册/登录/登出/错误、B 新用户问卷（11 题/跳过/开放/非法原子 422/锁定/只读画像/推荐）、B 种子问卷状态 |
| `v1/tests/test_e2e_redlines.py` | **15 tests**：C 推荐红线和门控/详情分类标签/公开 DTO 禁出扫描/关系预期与 matching-preference；D 同意·effective_since·窗口、撤回冻结·重新同意只算新消息、从未 effective 撤回不冻结、越权、好友（含好友+从未 effective、取消/婉拒/互发自动接受）、隐藏/结束/恢复、屏蔽/举报；E 管理结算 canonical、老板 counts 与 admin UI 契约、同日幂等、时间旅行/淡化、重置回 seed |
| `v1/tests/test_frontend_static.py` | **5 tests**：F 本地资源、`node --check`、无外网/无 WebSocket/同源 fetch、无分数/百分比/答案文案、气泡不淡化且卡片 0.2 地板 |
| `scripts/verify_v1.py` | 门禁脚本：① 独立 unittest（`unittest discover -s v1/tests -t .`）；② 真实 `python v1/run.py` 子进程 + 临时 DB/端口 + 12 项 live HTTP 检查，自动 terminate/kill 并清理临时 DB；③ owner 自测作为信息项（不决定 exit code）；`--json` 可选写摘要；**仅 ①② 全通过时 exit 0** |
| `docs/v1/QA-REPORT.md` | 本报告 |

### 2.2 运行命令（仓库根 `pi-love/`）

```powershell
# 端到端独立验收（门禁；约 30–40 秒）
python scripts/verify_v1.py
python scripts/verify_v1.py --json .tmp/v1-qa-summary.json

# 也可分别运行（需要 Python 3.12；httpx/starlette/uvicorn 本机已装）
python -m unittest discover -s v1/tests -t . -v
python -m unittest v1.tests.test_e2e_api -v      # 6 tests
python -m unittest v1.tests.test_e2e_redlines -v # 15 tests
python -m unittest v1.tests.test_frontend_static -v # 5 tests
```

环境：Python 3.12.10；Node v24.19.0；Starlette 1.10.0；httpx 0.28.1；uvicorn 0.54.0。无 psql / Docker / 浏览器自动化。

### 2.3 最终执行结果（独立执行，非只跑 owner 自测）

```
[1/3] Independent API + frontend-static suite (v1/tests, unittest + TestClient)
      result: PASS — Ran 26 tests in 16.6s; failures=0, errors=0, skipped=0
[2/3] Real-process startup smoke: python v1/run.py (temp DB + temp port)
      port=... db=verify-v1-start-....sqlite3
      [PASS] service ready (GET /api/demo/users -> 200)
      [PASS] GET /api/demo/users -> 200, 10 demo users, no email
      [PASS] GET / -> 200 HTML (index.html)
      [PASS] index.html local assets served (js/css)
      [PASS] SPA fallback for unknown non-/api route -> 200 HTML (index.html)
      [PASS] unknown /api/nope -> JSON 404 (no SPA fallback)
      [PASS] GET /api/me without cookie -> 401 unauthenticated
      [PASS] POST /api/auth/demo (lin) -> cookie HttpOnly; SameSite=Lax
      [PASS] GET /api/me (lin) -> 200, admin, logical_date=YYYY-MM-DD
      [PASS] GET /api/recommendations (lin) -> 200, 5 candidates, no forbidden fields
      [PASS] GET /api/conversations?scope=active (lin) -> 4 seed conversations, pinned friend first
      [PASS] POST /api/admin/settlement -> 200, canonical outcomes only, no internal status leak
      result: PASS — 12/12 live checks
[3/3] Owners' selftests (informational, NOT part of the QA gate)
      [PASS] engine-tests (32 tests OK)
      [PASS] backend-tests (25 tests OK)
      [PASS] web-selftest (252 passed, 0 failed)
GATE: unittest=PASS (26 tests, failures=0, errors=0, skipped=0) | startup=PASS (12/12)
V1 QA RESULT: PASS
```

说明：unittest 子进程日志 `.tmp/verify-v1-unittest-*.log`；owner 日志 `.tmp/verify-v1-owner-*.log`；startup 进程 stdout/stderr `.tmp/verify-v1-start-*.log`。临时 DB（`verify-v1-*.sqlite3` / `pilove-v1-qa-*.sqlite3`）在结束后删除；日志保留在 `.tmp/`（gitignored）。

**环境备注（非产品问题）**：本沙箱中 SQLite 只能对 `.tmp/` 根目录下的文件正常打开（新建子目录或 `%TEMP%` 下会 `unable to open database file`）。所以 harness 与 `verify_v1.py` 都把 DB 文件直接放 `.tmp/` 根目录（唯一文件名），不使用临时子目录。这只影响测试脚手架写法，不影响产品运行（产品默认 `v1/data/v1.sqlite3`）。

---

## 3. A–G 独立验收覆盖与证据

> 下表中的 id 都是 `v1/tests/` 里的真实断言；除特别标注“owner 证据”的项外，数值与结果都是我独立调用 API 得到的。

### A. 启动 / 种子

| 验收点 | 结果与证据 |
| --- | --- |
| `create_app()` / `python v1/run.py` 可启动；临时 DB 首次 seed | ✅ `verify_v1.py` 真实起服务 12/12；`v1/tests` 每个类新建 `create_app()` + 临时 DB 并 seed（经 `POST /api/admin/reset` 反复复现） |
| 10 个演示用户；`/api/demo/users` 无敏感 | ✅ 10 个且 id 集合=lin,zhou,su,lu,xu,gu,bai,wen,jiang,chen；每项键严格 `{id,display_name,avatar_url,tagline}`；响应无 `email`、无 `@`；`GET /api/avatars/lin` 200 `image/svg+xml` 含 `<svg>`+「林」，未知 404 |
| 演示登录 Cookie | ✅ `POST /api/auth/demo` 200；`Set-Cookie` 含 `pilove_session=`、`HttpOnly`、`SameSite=Lax`；注册/密码登录同 |
| `/api/me` 形状 | ✅ 顶层键 user/onboarding/profile_summary/relationship_expectation/matching_preference/logical_date；user 严格 `{id,display_name,avatar_url,is_admin}`；lin `onboarding={completed:true,answered_count:10,total:11}`；`profile_summary.public_tags=['阅读','旅行','户外','音乐','沟通直接']`；`relationship_expectation='open'`；`matching_preference={stated_similarity:0.5,updated_at:null}`；`logical_date`=当日 `YYYY-MM-DD`；顶层键与嵌套均无禁出字段 |
| 初始结算 job | ✅ seed 后 `/api/admin/jobs` 恰 1 条（day=逻辑日，status=succeeded）：`c_lin_lu skipped_not_effective(0)`；`c_lin_su processed(2)`；`c_lin_xu processed(6)`；`c_lin_zhou processed(21)`；`counts={conversations_total:4,processed:3,skipped_no_messages:0,skipped_not_effective:1,frozen:0,failed:0,...}` |
| 种子卡片排序/动态 | ✅ active 顺序：`xu(1.0/1.0, friend, pinned)` → `zhou(0.9541/0.9633, active)` → `lu(0.50/1.00, default)` → `su(0.3525/0.4820, active)`；xu `friend_state=friends,pinned,is_friend`、consent effective；lu `my=granted,peer=none,effective=false,dynamics={0.5,1.0,default,null}`；排序 = 好友置顶 → presence 降序 |
| 未同意不建 dynamics/特征 | ✅ `/api/admin/export`：`conversation_dynamics` 无 `c_lin_lu`；`conversation_daily_features` 无 `c_lin_lu`；有 `c_lin_zhou/c_lin_su/c_lin_xu` 行；outcome + 卡片 default 三方一致（`test_a_seed_...`） |

### B. 登录 / 注册 / 问卷

| 验收点 | 结果与证据 |
| --- | --- |
| 注册/登录/登出/错误 | ✅ 注册 201 并登录（is_admin=false）；短密码 422；邮箱大小写重复 409；错误密码/未知邮箱 401 `invalid_credentials`；非种子用户 demo 登录 403 `demo_login_not_allowed`；种子账号（`pilove-demo-2026`）密码登录 200；登出 200 后 `/api/me` 401 |
| 未完成问卷 → recommendations 409 | ✅ `onboarding_required` |
| 11 题结构 | ✅ `round=1,total=11,completed=false,answered_ids=[]`；Q01–Q11 顺序；kind 精确 `likert×3/slider×5/multi_select/multi_select_selected_only/open_text`；Q06 options 14 项、Q07 options 8 项（可作答） |
| 非法答案 422 原子拒绝 | ✅ 7 组坏输入全 422 `validation_error`（Likert 越界/滑块类型或越界/未知选项/未知题号/超 max_select），每次后 `completed=false`、`answered_ids=[]` 无部分写入 |
| 提交/锁定/只读画像 | ✅ 跳过 Q02、含开放题 Q11 共 10 题 → 200，`completed=true,answered_count=10`，`/api/questions.answered_ids` == 提交集合；重复提交 409 `answers_locked` 且状态不变；`/api/me` onboarding 10/11；不存在/不允许的画像写入请求（`PUT/POST /api/profile`、`PATCH /api/me`、`PUT /api/profile/me`；种子侧另测 `PUT /api/me/profile`）均 404/405（无编辑入口）；画像摘要严格 `{public_tags,public_line}` 且无禁出字段 |
| 完成问卷后推荐可用 | ✅ 200；`date`=逻辑日；返回 **9** 个候选（契约 5–12），无自身，无禁出字段 |
| 种子问卷状态 | ✅ lin `completed=true,total=11`，`answered_ids` 与 `onboarding.answered_count` 一致（10） |

### C. 推荐红线与门控

| 验收点 | 结果与证据 |
| --- | --- |
| lin 候选集 | ✅ 恰 5 个：`{gu,bai,wen,jiang,chen}`；列表项键严格 `{candidate_id,display_name,avatar_url,profile_summary}`，摘要严格 `{public_tags,public_line}` |
| 详情理由（分类标签） | ✅ gu 详情：`candidate_id/display_name/avatar_url/profile_summary/reasons` 键；2 条 common + 1 条 complement；label 分别为「可能的共同点 / 可能的互补点」（由 type 决定），维度名只出现在 text（如「你们都喜欢阅读，可以从这里聊起。」「你对旅行更感兴趣一些，TA 还不太了解，也许可以带 TA 认识一下。」）；text/label 无数字、无「算法/系统/分数/%/一定互补/算法认定/你们不合适/匹配度/置信度」；无 `dimension_key/dimension_label/score/confidence/a7/l7/order_key/rank_key/likert_value/answers` 键 |
| 不可推荐/不存在 | ✅ zhou/su（已有会话）、xu（好友）、lin（自己）、未知 id 均 404 `recommendation_not_found` |
| 已有会话双向排除 | ✅ lin 与 gu 开聊后：lin 的候选剩 `{bai,wen,jiang,chen}`；gu 的候选不再含 lin；双方 detail 对方 → 404 |
| 屏蔽/举报门控 | ✅ 见 D；block 后互不推荐（双方向），开聊 403 `blocked_relationship`；report 后从我的推荐移除，但不阻止开聊 |
| 关系预期硬冲突 | ✅ lin `friend_only` × wen `romance_only` → 互相不推荐；都恢复 `open` 后 wen 重新出现；冲突时仍可开聊并收发消息（200） |
| matching-preference | ✅ 默认 `{0.5,null}`；PUT 0.8 → 200（`updated_at` 非空，`/api/me` 同步）；越界 1.5 / -0.1 / 非数值 / null 均 422 `validation_error`；0 与 1 边界接受 |
| `stated_similarity` 对排序的影响 | ✅ 可复现：`0.0 → [wen, chen, jiang, bai, gu]`；`1.0 → [bai, chen, gu, wen, jiang]`（排序发生变化；记录为观察，不作硬断言） |
| 公开 DTO 禁出扫描 | ✅ 对 16 个响应逐一做 key 递归扫描 + 原始 JSON key 扫描：`/api/me`、`/api/questions`、`/api/recommendations`、`/api/recommendations/gu`、conversations（active/history/all）、conv 卡片、messages、topics、contacts、me/blocks、me/matching-preference、demo/users、admin/state、admin/jobs —— 零命中；messages 键严格 `{id,seq,sender_id,body,created_at}`（无 opacity/presence）；topics `{topics:[{text}]}` 2–3 条且无数字/禁用语 |

### D. 聊天 / 同意 / 撤回 / 越权 / 好友 / 隐藏 / 屏蔽（最关键）

| 验收点 | 结果与证据 |
| --- | --- |
| 开聊幂等与默认卡片 | ✅ lin→gu `created=true`，再开 `created=false` 同 id；自己 422；未知 404；新卡片 consent 全 none、`dynamics={0.5,1.0,default,null}`、last_message null；对方卡片镜像 |
| 消息校验与基础 | ✅ 3 条同意前消息（含首尾空白裁剪）均存；空白/2001 字 → 400/422 error 信封；消息键严格 6 字段；seq 升序、last_seq；双方可读 |
| 单方同意不 effective | ✅ lin 单方 grant：`my=granted,peer=none,effective=false,effective_since=null,frozen=false`；gu 侧镜像；同日结算 outcome=`skipped_not_effective`，`message_count=0,observations_written=0,dynamics_updated=false,dynamics_frozen=false`；卡片仍 `0.5/1.0/default`，无 dynamics 行 |
| 双方同意 + effective_since=max(granted_at) | ✅ gu 也 grant → `effective=true`；`effective_since == max(admin_state consent.statuses[lin].granted_at, …[gu].granted_at)`（严格相等）；双方卡片一致；3 条同意前消息 `created_at < effective_since` |
| 只算 effective_since 之后 + 窗口 T-7..T-1 | ✅ 同意后发 1 条新消息；**同日 T 结算** → `skipped_no_messages`（当天消息不进 T 窗口），`message_count=0`；时间旅行 T+1 再结算 → `processed`，`message_count=1`（3 条同意前消息不计；仅 4 条中的同意后 1 条计入）；之后 `dynamics={presence≈0.7523,opacity≈0.8018,state=active,computed_for_date=2026-12-27}`；4 条消息全部保留 |
| 撤回：冻结保留 / 不删除 / 聊天照常 | ✅ 基线 T+1 `processed(message_count=1)` 后 lin 撤回：`effective=false,effective_since=null,frozen=true`；双方卡片 `dynamics.state=frozen` 且 presence/opacity 等于撤回前；消息 1 条保留；撤回期间双方互发 2 条 200；T+2 结算该会话 outcome=`frozen`（`dynamics_updated=false,dynamics_frozen=true`），冻结数值不变；历史 processed job 仍在；`/api/admin/export` 的 `conversation_daily_features` 全量行签名在撤回前后完全一致（已有派生未删除/未改写）；3 条消息都在 |
| 重新同意只处理新消息 | ✅ lin 再 grant：`effective=true`，新 `effective_since` 晚于旧值（eff0）；`frozen` 仍为 true（"下一次结算才解冻"）；发 1 条新消息；T+3 结算 → `processed`，`message_count=1`（旧 epoch 的基线消息 + 撤回期间 2 条均不计，只计新 epoch 1 条）；`dynamics_frozen=false`，`consent.frozen=false`，`state=active`；4 条消息全部保留；`dynamics≈{0.7545,0.8036,active}` |
| 从未 effective 撤回不冻结 | ✅ lin 单方 grant 后撤回（bai 从未 grant）：`frozen=false,effective=false`；卡片 `0.5/1.0/default`；T+1 结算 → `skipped_not_effective`；export 无 dynamics/feature 行；admin state 为 default 展示 |
| 未登录 / 越权 / 非 admin | ✅ 无 cookie：20 个受保护请求（含 `/api/admin/export`）全部 401 `unauthenticated`；公开 `/api/demo/users`、`/api/avatars/lin` 仍 200；非参与者 zhou 对 lin-gu 会话的 11 种读写（卡片/消息/同意/话题/好友/隐藏/恢复/结束）全部 404 `conversation_not_found`，没有产生任何消息；未知会话 id 404；新注册非 admin 对 6 个 `/api/admin/*`（state/jobs/export/settlement/time-travel/reset）全部 403 `admin_required`，失败 reset 未破坏 lin 会话 |
| 好友：双向确认 | ✅ lin 申请 → `pending_out`，gu 侧 `pending_in`，共享 `friend_request_id`；lin（发起人）与 zhou（无关者）accept → 403 `forbidden`；gu accept → friends（双方卡片 `friends/无 request_id/is_friend/pinned`）；联系人（顶层数组）含 `{user_id,display_name,avatar_url,profile_summary,conversation_id}`；好友从双方推荐消失 |
| 好友卡片与 409/restore | ✅ 双方卡片 `dynamics.state=friend,presence=1.0,opacity=1.0`、`pinned=true`；双方 hide/end 均 409 `invalid_state_transition` 且 state 保持 active；restore 200 且幂等；active 列表含、history 不含；admin state `friend_state=friends` |
| 好友仍参与结算 | ✅ 好友+effective：T+1 结算该会话 `processed(message_count=1,dynamics_updated=true)`，卡片仍 friend 1.0/1.0；好友+从未 consent：结算 `skipped_not_effective`，export 无 dynamics/feature 行（admin state 以 friend 展示，Lead 已确认允许） |
| 好友申请取消/婉拒/互发自动接受 | ✅ cancel → `none`，旧 id accept 404 `friend_request_not_found`；再次申请→婉拒→`none`，该 id accept 404 `friend_request_not_found`；互发申请（bai 在 lin pending 时再申请）自动接受为 `friends`；已是好友再申请幂等返回 friends/`is_friend=true`/无 request_id |
| 隐藏 / 结束 / 恢复 | ✅ lin hide → 我的 active 列表消失、history 出现、卡片 state=hidden；zhous 仍 active 且在 zhou active 列表；隐藏时仍可发消息（对方可读）；zhous 的 restore 不影响我的 hidden；我个人 restore 回 active；end → ended、history、我发消息 409 `invalid_state_transition`、对方仍可发、我 restore 后恢复可发；hide/end 不改 consent/dynamics（以动作紧前快照对比）；只有本人能恢复 |
| 屏蔽 | ✅ 屏蔽已有会话 zhou：consent 完全不变、dynamics 完全不变、frozen=false、state 仍 active、仍在双方 active 列表；双方仍互发消息；`me/blocks` 为顶层数组、项键 `{user_id,display_name,avatar_url,blocked_at}`、仅我可见；无 unblock：`DELETE /api/blocks/zhou`、`DELETE /api/me/blocks/zhou`、`POST /api/unblock` 全 404/405 |
| 屏蔽不影响结算（Lead 裁决） | ✅ 屏蔽期间运行结算：lin-zhou（blocked+effective）仍出现为 `processed`、`consent_effective=true`、`dynamics_frozen=false`，`counts.frozen=0`；结算后 consent 仍等于屏蔽前、卡片 active 且 consent.frozen=false |
| 屏蔽后互不推荐 + 不能开聊 | ✅ lin block gu（无会话）：双方推荐互不出现；双向开聊 403 `blocked_relationship`；无关候选 bai 仍在 |
| 举报 | ✅ 举报 bai → `{reported:true}`；bai 从我的推荐消失；仍可开聊（`created=true`，举报≠屏蔽）并发消息；`reason_code` 非法/缺失 → 422 `validation_error`；举报已有会话 zhou 不改 consent/dynamics/frozen |

### E. 管理 / 结算 / 时间旅行 / 幂等 / 重置

| 验收点 | 结果与证据 |
| --- | --- |
| admin state 形状 | ✅ `{logical_date,seeded_at,users,conversations,jobs,...}`；10 个用户（含 email/is_admin/is_seed/avatar_url，均 admin/seed）；4 个种子会话含 `{id,users,states,consent,dynamics,friend_state}`；consent `{conversation_id,effective,effective_since,frozen,statuses:{uid:{status,granted_at,revoked_at}}}`；xu friend_state=friends，zhou friend_state=none；zhou/su dynamics state=active，lu 无行（default 展示由 export 证实）；jobs 与 `/api/admin/jobs` 一致 |
| canonical outcome 五种 | ✅ 全流程实测到 4 种：`processed`（seed/同意后新消息/好友/屏蔽）；`skipped_no_messages`（effective 但 T 窗口无消息）；`skipped_not_effective`（单方/从未 effective/未同意）；`frozen`（撤回后有行）——`outcomes` 严格五值枚举、字段 8 项对齐 `to_api_result`；`failed` 未在独立 E2E 中触发（见 §7） |
| counts 与 admin UI 契约 | ✅ `job.counts` 顶层 `conversations_total, processed, skipped_no_messages, skipped_not_effective, frozen, failed` 恒等于 outcomes 统计；`outcome_totals` 同值；`diagnostics` 仅非状态诊断（`skipped` 聚合/features/updates 等）；顶层与 diagnostics 无 `settled/skipped_no_consent/skipped_revoked/skipped_friend`；前端 `countsFor` 优先 `outcome_totals`、回退顶层（ux 修复后）；`/api/admin/jobs` 与 `state.jobs` 同 job 同 counts |
| 同日重复运行幂等 | ✅ 同一逻辑日连续结算 2 次：新 job 各自唯一 id；每个会话 `outcome/consent_effective/message_count/observations_written/dynamics_updated/dynamics_frozen` 完全一致；/api/me/cards 的 su/zhou dynamics 与运行前相同、lu 仍 default；`/api/admin/export` 的 `conversation_daily_features` 全量行签名前后一致（未重复/未覆盖）；jobs 数量 +2、id 唯一 |
| 时间旅行 | ✅ 非法日期 `2026-13-40`/`not-a-date`/空 → 400/422 且 logical_date 不变；TT T+1 → `/api/me`、admin state、`/api/recommendations.date` 全为 T+1；T+2 同理 |
| 低活跃更淡 | ✅ su：T `presence 0.3525/opacity 0.4820` → T+1 `0.2795/0.4236` → T+2 `0.2307/0.3846`（presence 与 opacity 严格递减；state=active）；T+1/T+2 后 su 仍在 active 列表，opacity≥0.2；lu 始终保持 `0.5/1.0/default` 且每次 `skipped_not_effective`；排序始终 pinned → presence 降序 |
| 重置演示数据 | ✅ 重置前先开 lin-gu 会话、TT 到 T+2、注册新用户；`POST /api/admin/reset` → `{ok:true}`；旧 lin/注册用户 cookie 均 401 `unauthenticated`；重新登录 lin：logical_date 回到 T、推荐恢复 5 个、active 仅 4 个种子会话、su dynamics 与重置前基线完全相等、lu default、测试会话 404；注册用户登录 401 `invalid_credentials`；jobs 恰 1 条 seed job；users=10、会话配对恰 `{lin-zhou,lin-su,lin-lu,lin-xu}` |

### F. 前端静态 / 红线

| 验收点 | 结果与证据 |
| --- | --- |
| 本地资源 / 无外网 | ✅ `index.html` 引用 `/css/app.css`、`/js/api.js`、`/js/router.js`、`/js/views.js`、`/js/app.js` 全为本地且服务 200；运行时源码（不含 `qa/` selftest）无任何 `http(s)://`（仅允许 `www.w3.org` 命名空间，实际也未出现）、无协议相对、无远程 `@import`/`url()`；无 `new WebSocket/EventSource/sendBeacon/XMLHttpRequest`；`api.js` 用 `fetchFn` + `credentials:'same-origin'` 调 `/api/*`，无外网字面量 fetch |
| `node --check` | ✅ `v1/web` 下 5 个 JS（api.js、router.js、views.js、app.js、qa/selftest.js）全部 `node --check` 通过 |
| 无分数/百分比/答案文案 | ✅ 运行时 HTML/CSS/JS 无 `score|match_score|total_score|confidence|order_key|rank_key|likert_value|dimension_key|dimension_label|percent|percentage`、`a7|l7`，无「匹配分数/匹配度/百分比/置信度/原始答案」等中文泄露文案（带「不展示/不显示/不含」等免责声明的行除外）；E2E 推荐的 reasons/topics 另行验证无数字 |
| 气泡不淡化 | ✅ CSS 中消息/气泡相关选择器仅 `.msg__bubble, .bubble { opacity: 1 !important; … }`（无其它非 1 opacity；`.composer-input[disabled]` 不禁用输入框不计入）；JS 中 opacity 只作用于 `conv-card`（`style="opacity:…"` + `cardOpacity()` 读 `dynamics.opacity` 且 `Math.max(0.2, …)` 地板）；气泡模板无 opacity；全 JS 无「带 opacity 且含 bubble/msg」的行；`.conv-card:hover{opacity:1!important}` 交互可恢复为不透明 |
| owner 自测（信息性） | ✅ `node v1/web/qa/selftest.js` → 252 passed, 0 failed（含视图渲染与 DOM 逻辑断言；非我门禁，我上表为独立静态复核） |

### G. 启动 / 静态路由

| 验收点 | 结果与证据 |
| --- | --- |
| `GET /` | ✅ 200 `text/html`，`index.html` |
| 本地资源 | ✅ index 引用的本地 css/js 均 200（TestClient 与真实进程 live 双通道） |
| 未知非 `/api` fallback | ✅ `/chats`、`/recommendations`、`/some/unknown/spa/path` → 200 HTML 且与 `/` 完全一致 |
| `/api/nope` | ✅ GET/POST 均 404 JSON `{error:{code,message}}`，不回落 HTML；`/api/avatars/nope` 404 |
| 真实启动 | ✅ `python v1/run.py` 子进程（临时 DB/端口）就绪 ≤ 约 5s；12/12 live 检查通过后自动终止并清理 DB |

---

## 4. 七条红线核对（v1）

| # | 红线 | 结论 | 主要独立证据 |
| --- | --- | --- | --- |
| 1 | 无分数 / 无答案 | ✅ | 16 个公开/管理响应 key+raw 扫描零禁出；推荐列表/详情严格键与分类标签；reasons/topics 无数字/禁用语；前端静态零命中；引擎/后端/前端 owner 自测 |
| 2 | 同意门控 | ✅ | 单方不 effective、`skipped_not_effective`、无 dynamics/特征行；双方后 `effective_since=max(granted_at)`；T 窗口只算 effective_since 之后消息；未同意不抽取 |
| 3 | 撤回语义 | ✅ | 撤回冻结保留值；消息/特征不删（export 行签名一致）；聊天照常双方可发；重新同意仅新 epoch 消息计入（message_count=1）；未生效撤回不冻结 |
| 4 | 淡化范围与下限 | ✅ | CSS/JS 静态：气泡 opacity 恒 1、卡片 `dynamics.opacity` 且地板 0.2；E2E：su T→T+2 严格变淡且不消失、依然 active；好友 1.0/1.0 friend 置顶不淡化；默认 0.5/1.0；hide/end 仅本人恢复；sorted by presence |
| 5 | 底线优先 | ✅（API 门控部分 + engine 32 tests） | 好友/已有会话/屏蔽/举报/关系预期硬冲突全部从推荐排除；block 后开聊 403；互补不会让硬冲突重新出现。更细的价值观 gate/C/K 单测由 algo owner 的 32 tests 覆盖（我复核其通过，未重复实现），独立 E2E 不足以重算底层打分 |
| 6 | 第三方 LLM | ✅（v1 范围内） | v1 默认本地确定性抽取；测试清空 `PI_LOVE_LLM_*`、全程无外网；前端静态无外网；真实 provider / 失败注入未验证（§7） |
| 7 | 产品话术 | ✅ | 推荐理由标签/文案、话题模板、前端文案无「算法/系统/分数/%/一定互补/算法认定/你们不合适/匹配度/置信度」；文案温和克制（静态+API 抽样） |

---

## 5. 缺陷清单与关闭记录

> 所有缺陷均由我在独立执行中发现并**直接消息对应 owner + Lead**（带请求/响应/位置），不修改实现；修复后独立复测关闭。当前未关闭：**阻断 0 / 重要 0 / 提示 0**。

### 5.1 阻断（已关闭）`#1 首次 seed 死锁：create_app()/python v1/run.py 挂起`

- **发现**：后端首版落盘后的第一次独立执行（05:23 左右）。
- **请求**：`PI_LOVE_DB_PATH=.tmp/new.sqlite3 python v1/run.py`（或 `create_app()`）；**响应**：永远不返回、端口未监听（无 HTTP 响应）。
- **定位**（`faulthandler.dump_traceback_later(25)` 栈）：
  `v1/backend/engine_bridge.py:64 _engine` → `:77 _fn` → `:120 question_seed` → `v1/backend/seed.py:246 seed_database` → `:344 ensure_seeded` → `v1/backend/app.py:1244 create_app`
- **根因**：`engine_bridge.py:50 _LOCK = threading.Lock()`（不可重入）；`question_seed()` 在 `with _LOCK:` 内调用 `_fn("question_seed")`，`_fn → _engine()` 再次 `with _LOCK:` 自锁；全新 DB 首次 seed 时 `_ENGINE` 为空所以必现。
- **通知**：api-architect + Lead（含完整栈与修复选项：改 RLock / 把 `_fn` 移到锁外 / `_engine()` 无锁检查）。
- **修复**：api-architect 将 `_LOCK` 改为 `threading.RLock()`，并把 `question_seed()` 改为先在锁外取 `_fn("question_seed")`。
- **复测**：`create_app()` 正常；`python v1/run.py` 真实启动 12/12 live 检查通过；26 tests 全绿。**关闭**。

### 5.2 重要（已关闭）`#2 job.counts 形状与 admin UI 不一致 + 内部状态名落库`

- **发现**：首轮 redline 执行；当时 `POST /api/admin/settlement` 的 `job.counts` 为：
  `{"skipped_no_consent":2,"settled":3,"features_created":0,"extraction_retried":0,"extraction_failed_days":0,"long_updates":1,"short_updates":12,"observations_in_window":49,"outcome_totals":{"processed":3,"skipped_no_messages":0,"skipped_not_effective":2,"frozen":0,"failed":0}}`
- **问题 A（集成）**：`v1/web/js/views.js` 的 `countsFor(job)` 只读**顶层** `counts[processed|skipped_no_messages|skipped_not_effective|frozen|failed]` → 管理页 5 个计数 chip 全部显示 `0`（即便 outcomes 非空）；前端 owner selftest 用假 job（顶层 canonical keys）未暴露。
- **问题 B（契约）**：`skipped_no_consent` / `settled`（撤回时还有 `skipped_revoked`）是算法内部状态名，随 job 持久化/暴露，与 `CONTRACT.md:197`「不要 `skipped_no_consent`/`skipped_revoked`/`skipped_friend` 直接落库」及 owner「不落内部 status」承诺不符。
- **通知**：api-architect + ux-prototyper + Lead（带完整 JSON、前端位置 `views.js:793-798`、契约行号）。
- **修复**：
  - engine：`run_day.counts` 只保留安全字段；不再产出内部状态名。
  - backend：`job.counts` 顶层输出 `conversations_total + processed/skipped_no_messages/skipped_not_effective/frozen/failed`（恒等于 outcomes 统计），`outcome_totals` 同值保留；内部诊断移入 `diagnostics`（`skipped` 聚合 + features/updates 等，无内部状态名）。
  - ux：`countsFor` 优先读 `counts.outcome_totals`，缺失键回退顶层；selftest 覆盖两种形状。真实 admin 联调（ux 证据）：chips 实际显示「已处理 3 / 无新消息 · 跳过 0 / 未双方同意 · 不抽取 1 / 已撤回 · 冻结 0 / 处理失败 0」；outcome 行不显示内部名，英文 note 不渲染。
- **复测**：我的 `test_e_admin_job_counts_match_outcomes_for_ui` PASS；实测 `counts` keys=`['conversations_total','diagnostics','failed','frozen','outcome_totals','processed','skipped_no_messages','skipped_not_effective']`；`internal_status_counter_keys=[]`；canonical 顶层=outcomes 统计=outcome_totals；seed counts 见 §3.A。**关闭**。（注：admin chip 的最终视觉渲染为 ux 真实联调证据 + 我的 API 数据/静态核对；我未能用浏览器独立截图，见 §7。）

### 5.3 提示（已关闭）`#3 declined 好友申请再 accept 返回 409，与 CONTRACT 403/404 字面不符`

- **发现**：好友全流程测试。
- **请求**：`POST /api/friend-requests/{f2}/accept`（f2 已被被请求方 decline）；**响应**：`409 {"error":{"code":"invalid_state_transition","message":"该好友申请已失效"}}`（`v1/backend/app.py:923-924`）；同时已 cancel 的申请返回 404，accepted 幂等 200，非被请求方 403 `forbidden`。
- **判定**：`CONTRACT.md:136` 写「仅被请求方可接受；成功 → friends；**否则 403/404**」；同一语义两种码不一致，属低风险契约偏差。
- **通知**：api-architect + Lead（给出二选一：后端改 403/404 或 Lead 改契约）。
- **修复**：api-architect 采纳方案 (a)：已 declined 的 accept 改为 **404 `friend_request_not_found`**；accepted 幂等 200、非被请求方 403、cancel 后 404 保持不变。
- **复测**：我把断言收紧为——非被请求方 accept → 403 `forbidden`；cancel 后 accept → 404 `friend_request_not_found`；declined 后 accept → 404 `friend_request_not_found`；互发自动接受 → friends；全绿。**关闭**。
- 备注：`POST /api/friend-requests/{id}/decline` 对已 accepted 返回 409；CONTRACT 未定义该路径，记录为行为观察，不判缺陷。

### 5.4 非缺陷的观察 / Lead 裁决确认（均已写入断言或契约）

| # | 观察 | 处理 |
| --- | --- | --- |
| O1 | `card_dynamics` 对「最新消息晚于已结算日」做**展示层 live recency 抬升**（不写回存储；实测 hide 后发消息 zhou 显示 `0.9541/0.9633 → 0.9784/0.9827`，无结算） | **Lead 确认有意设计**（重新互动可恢复）；已于 `CONTRACT.md §4.2` 补充说明；我的测试只断言 hide/end/block 本身不改 consent/dynamics，不再断言发消息前后卡片值不变 |
| O2 | `/api/admin/state.conversations[].dynamics` 对无行会话展示 default（0.5/1.0/default/null），对好友+无 consent 展示 friend（1.0/1.0, computed_for_date null） | **Lead 确认允许**（admin state 走展示视图；卡片 DTO 必须 friend）。无行事实以 `/api/admin/export` 为准：`conversation_dynamics` 无该行；我的测试两侧都断言 |
| O3 | `job.counts.diagnostics` 保留 `skipped` 聚合与 `features_created/...` 等非状态诊断计数 | 非状态名、不参与 outcomes/canonical；可接受（api-architect 询问是否移出，我判断无需） |
| O4 | `POST /api/conversations/{id}/messages` 返回 200（非 201） | 契约未要求 201；测试接受 200/201，记录 |
| O5 | Q06/Q07 选项实际返回 14/8 项（契约示例 `options: []` 为省略写法） | 前端可正常渲染选项；测试断言 Q06≥6、Q07≥3 选项；有效作答通过 |
| O6 | 秒级 naive 时间戳（`YYYY-MM-DDTHH:MM:SS`） | 契约如此；自动化测试在关键边界 sleep 1.05s 以免同秒歧义；非产品缺陷，人工演示无碍 |
| O7 | 新用户（跳过 Q02、含开放题 Q11 共 10 题）推荐 9 个候选（5–12 范围内） | 通过；记录实际值 |
| O8 | `dynamics.state` 四值 `default/active/frozen/friend` | Lead 已明确并在 §4.2/§9 修订；我的断言严格按此（无行=default；有行未冻结=active；撤回=frozen；好友=friend） |

---

## 6. 与 CONTRACT 的偏差 / v1 已知偏差

### 6.1 CONTRACT 对照结果

按 05:34 修订版逐项核对 **A–G 全部符合**；过程中出现的两处契约文字歧义已由 Lead 裁决并更新契约：
1. `DynamicsView.state` 有行未冻结值：由「default」澄清为 `active`（`default=无行 / active=有行未冻结 / frozen / friend`）；我的断言严格按新口径。
2. block 与结算：`CONTRACT §4.3` 已修正为——block 不改变 consent/friendship/visibility/dynamics，也不影响结算 outcome（仅推荐池排除 + 底线 gate）；我的 block 测试新增「屏蔽期间 blocked+effective 仍 `processed`，`dynamics_frozen=false`，consent 不变」。
3. `card_dynamics` 展示层 recency 已在 §4.2 说明（O1）。

**CONTRACT 未规定、我按观察记录的行为**：消息 POST 200；`diagnostics.skipped` 聚合；decline 已 accepted → 409；好友 accept 已 accepted → 幂等 200；`GET /api/contacts` 顶层数组；`GET /api/admin/export` 为管理员可选导出（本实现已提供，我用于无行/幂等/派生保留的 DB 级证据）。

### 6.2 v1 相对生产蓝图的已知偏差（README / CONTRACT §6 已披露，非缺陷）

| 项 | v1 现状 | 影响/说明 |
| --- | --- | --- |
| 认证 | 同源 `HttpOnly` Cookie 会话（`pilove_session`，SameSite=Lax） | 不是 Bearer JWT；本地演示够用；生产需替换（及 CSRF/限流） |
| API | `/api` 前缀 + v1 精简 DTO；无 v1 OpenAPI 文件（以 CONTRACT 为规格） | 公开 DTO 红线与原型一致；生产契约另见 `docs/prototype/api/` |
| 实时 | 轮询：聊天约 1.2s、会话列表约 2s（`app.js:344,378`）；无 WebSocket | 契约允许；静态断言无 WS/EventSource/XHR |
| 持久化 | SQLite（`v1/data/v1.sqlite3`，可 `PI_LOVE_DB_PATH`） | 非 PostgreSQL；生产 schema 见 `docs/prototype/data/schema.sql`，本机无 psql/Docker 未执行 |
| 结算 | 管理端触发的同步重算（`POST /api/admin/settlement`），同一套 algo_ref 引擎 | 非 APScheduler 定时任务；同为幂等重算 |
| 抽取 | 默认本地确定性抽取；配置 `PI_LOVE_LLM_*` 才会调用真实 OpenAI-compatible provider | 测试清空这些变量并验证无外网；真实 LLM 未验证 |
| 管理员/后门 | 10 个种子账号全部 `is_admin=1`；`POST /api/auth/demo` 本地后门（`PI_LOVE_ENABLE_DEMO_LOGIN=1`） | 仅本地演示；生产必须关闭/移除 |
| 管理导出 | `/api/admin/export` 仅管理员（非 admin 403、未登录 401 均已验证），但包含原始答案/邮箱/画像等 DB 级数据 | 验收用；生产需移除或最小化；不属公开 DTO（公开扫描不含该端点，报告中明示） |
| 话题/理由生成 | 本地模板（topics/reasons），无 LLM | 与原型算法口径一致 |
| `public_tags` | 保持算法参考口径（interests/style 公共标签，如「沟通直接」） | v1 README 已说明；原型阶段 T3 的延续（非阻断） |

---

## 7. 未验证项与环境限制（不阻断 v1 验收；供 Lead 报告与人工走查）

1. **真实浏览器 E2E 未独立执行**：本机沙箱无法启动 Edge headless（`crashpad/mojo: 拒绝访问 (0x5)`，原型阶段两次复现；v1 无浏览器自动化）。因此：真实 390px 布局/视觉、点击/滚动/移动端可用性、消息气泡在真实 CSS 计算下的 opacity（我做了 CSS/JS 静态解析 + owner 252 项 Node selftest）、1.2s/2s 轮询在页面上的实际刷新、管理页 chip 的真实渲染，均未由我独立在浏览器里截图/录像。→ **建议**：Lead 的 `verification-report.md` 保留人工走查项（按 `v1/README.md` 的 11 步主路径，390px 宽，至少两个演示账号切换/无痕窗口验证「双方同意→effective→发消息→撤回→冻结→重新同意」与「管理端结算→时间旅行→卡片更淡」）。
2. **真实第三方 LLM 未验证**：无 `PI_LOVE_LLM_*` 密钥/网络；只验证默认本地抽取路径与「无外网」。真实 provider 的超时/失败/部分日特征（`partial/failed`）未跑。
3. **`failed` outcome 未在独立 E2E 触发**：canonical 五值中的 `failed` 需要故障注入（抽取失败/写库失败）；我的独立流程覆盖 processed / skipped_no_messages / skipped_not_effective / frozen 四种；`failed` 仅由枚举校验与 owner 单测覆盖（如覆盖）。契约只要求 canonical 五值；可接受。
4. **并发/多客户端**：未做同时写（两人同时发消息/同时同意/结算与聊天并发、WAL 锁竞争）压测；测试为顺序 TestClient + 单 live 客户端。演示为 2 人低频交互，风险低；真实双浏览器体验需人工走查。
5. **PostgreSQL / Docker / 生产 schema**：未安装/未运行（v1 按设计用 SQLite）。
6. **`/api/admin/export` 逐表全量审计**：我用于 4 类证据（无行、撤回后 features 不变、同日幂等 features 签名、block/好友无行）；未逐表逐行比对所有列（如 `question_answers` 内容/时间戳字段），也未将其纳入公开 DTO 扫描（管理员专用）。
7. **边界输入覆盖有限**：未穷举所有非法 JSON/超大 payload/格式错误（如畸形 JSON body、超长 reason_text、非法 query scope）；已覆盖任务书列出的关键校验（问卷 7 组、消息空/超长、匹配偏好 4 组、预期枚举 2 组、时间旅行 3 组、举报 2 组等）。
8. **时间旅行向后/任意日**：只验证 +1/+2 与非法值；未验证回退到过去/非连续日期（契约未禁止；演示只向前）。
9. **无障碍/视觉设计质量**：未做 axe/对比度/读屏审计；超出本次 A–G 范围（原型阶段 UX 有单独规格与人工检查）。
10. **后端 owner 自测与本机差异**：`test_backend.py` 等由 api-architect 维护，我只把它们作为信息性证据；我的独立断言可能和 owner 测试重叠但不互相依赖。

---

## 8. 遗留提示（非阻断）

1. **继承自原型的提示项**（v1 无新增；详见 `docs/prototype/review/independent-review.md`）：
   - T3 `public_tags` 来源：v1 保持算法参考口径（interests/style，不含价值观短语）；如未来要把价值观短语公开展示需产品/算法再评。v1 实际 lin 标签 `['阅读','旅行','户外','音乐','沟通直接']`。
   - T5 参数建议区间：v1 引擎沿用 algo_ref 默认参数（`alpha_mid=0.06` 等）；未在 v1 中重新调参/压测。
   - T7 内部 helper 形态：v1 未暴露内部 helper；公开 DTO 已扫描。
2. **`diagnostics.skipped`**：job.counts.diagnostics 中保留了聚合名 `skipped`（非状态名）；如需绝对纯净可再移除，但不影响 canonical/前端。
3. **`/api/admin/export` 含原始答案/邮箱**：仅管理员可读（已验证 401/403），演示可用；若 v1 会被分享到不可信环境，应加开关或移除。
4. **`decline` 已 accepted → 409**：契约未定义；若产品要严格统一可再约定。
5. **QA 报告与 Lead 最终报告**：`docs/v1/verification-report.md` 由 Lead 编写；请纳入本次最终门禁数字（26 tests PASS / startup 12/12 / 3 个缺陷关闭 / 手工走查与未验证项），以及人工走查勾选。

---

## 9. 复现与产物

```powershell
# 仓库根 pi-love/
python scripts/verify_v1.py --json .tmp/v1-qa-summary.json
# 期望末尾：GATE: unittest=PASS (...) | startup=PASS (12/12) ; V1 QA RESULT: PASS ; exit 0
```

- 门禁输出：`.tmp/verify_v1_run3.txt`（本次最终）；摘要：`.tmp/v1-qa-summary.json`
- unittest 明细：`.tmp/verify-v1-unittest-*.log`（26 tests，含 `[OBS]` 观察行）
- startup 日志：`.tmp/verify-v1-start-*.log`（out/err）
- owner 自测日志：`.tmp/verify-v1-owner-*.log`
- 临时 DB（`pilove-v1-qa-*.sqlite3`、`verify-v1-*.sqlite3`）已清理；日志在 `.tmp/`（gitignored，可删）

**范围合规**：本次只新增/修改 `v1/tests/__init__.py`、`v1/tests/qa_support.py`、`v1/tests/test_e2e_api.py`、`v1/tests/test_e2e_redlines.py`、`v1/tests/test_frontend_static.py`、`scripts/verify_v1.py`、`docs/v1/QA-REPORT.md`；未改 `v1/backend/**`、`v1/engine/**`、`v1/web/**`、`v1/run.py`、`docs/v1/CONTRACT.md`、`docs/v1/verification-report.md`；未 git commit。`.tmp/` 为运行期日志/临时 DB（gitignored）。

---

## 10. 验收结论

- **最终判定：通过（独立验收）**。
- **门禁**：`V1 QA RESULT: PASS` — 26 独立测试全绿 + 12/12 真实启动 live 检查全绿；owner 自测（engine 32 / backend 25 / web 252）亦全部通过（信息性）。
- **红线**：7/7 通过（含 v1 范围内验证；真实 LLM 未验证项已披露）。
- **缺陷**：阻断 0、重要 0、提示 0 未关闭；#1 阻断 / #2 重要 / #3 提示 均已修复并独立复测关闭。
- **交接**：请 Lead 在 `docs/v1/verification-report.md` 中记录最终数字、缺陷关闭表、人工走查（390px 浏览器主路径）与已知限制/未验证项；task-13 完成。

— redline-reviewer（独立 QA），2026-12-26
