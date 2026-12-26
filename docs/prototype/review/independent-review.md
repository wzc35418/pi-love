# pi-love 原型阶段 · 独立审查与验收报告

> 审查者：`redline-reviewer`（独立审查，不参与实现）
> 审查对象：pi-love 原型阶段（48h × 2 人 + AI）交付物
> 依据：`软件设想-整理-v2.md`、`docs/开发计划书-v1.md`、`docs/prototype/AUTOMATION.md` 第 3 节红线 / 第 4 节 DoD、Lead 决策（2026-12-26）
> 审查版本（最终态）：API/数据 `1.1.1-prototype`（task-5 + task-8 收尾）、算法 `v1.1`（task-6；R2 修复后 116 测试）、原型 `2026.06.08-demo.3` + task-9 / R1 收尾（460 项自测）、Lead 自动化验收（38/38，5:00:12 生成）
> 最终复审：task-8 / task-9 落盘后复核（§10：M1、M2 已关闭）；R2 / R1 修复后复核（§11：已关闭）→ **最终结论：通过（无阻断 / 重要级遗留，仅提示级 T3/T5/T7 + 环境限制）**
> 写入范围：仅 `docs/prototype/review/`（本报告 + `checks/` 只读检查脚本）；未改任何实现/契约/UX 文件；未 git commit。

---

## 0. 结论（TL;DR）

1. **红线：7 条全部通过复核；未发现阻断级红线破防。** 无分数 / 无答案、同意门控、撤回冻结且不删派生、淡化仅卡片且有地板、底线不可被互补抵消、第三方 LLM 口径、温和话术，均有代码 + 测试 + 契约三方证据（见 §3）。
2. **首轮审查发现的 8 项跨交付物问题全部修复并复核通过**（见 §5.4 对照表）；其中两项在修复前属高优先级契约冲突，现已消除：
   - block 不再污染 `consent.frozen` / `dynamics`（`consent.frozen` 仅由撤回触发）；
   - 好友会话不再被排除抽取 / 结算（effective 时仍 `processed` / `skipped_no_messages`）。
3. **M1 / M2 已按建议裁决并关闭（最终复审见 §10）**：
   - **M1**：API/数据 1.1.1 已改为「好友会话 hide/end → 409 `invalid_state_transition`、state 恒为 `active`、不写事件、`restore` 幂等 200」，与原型 / UX「好友不可隐藏 / 结束」一致（方案 A）；
   - **M2**：全部向算法参考实现对齐——重新同意**不重写**旧 `partial/failed/pending` 日特征行；`partial/failed` 不写观测、重试**无需清理**（与 append-only 触发器一致）；沉默日 / 无消息日**可不落 feature 行**（缺失即沉默，`skipped` 仅可选且等价）。
4. **提示项最终状态**：T1 / T2 / T4 / T6（API / UX 侧）/ T8 / T9 / T10（API / 数据侧）已修复；T3（`public_tags` 来源）已作为待产品 / 算法确认的差异登记；T5（参数建议区间）与 T7（原型 helper 内部形态，已注明）为不影响验收的小项。**R1 已关闭（§11.3）**：原型会话列表平局次级键已改为「最新消息时间（仅 messages）降序 → conversation_id 升序」，`lastActivityKey` 仅保留给通讯录 / 历史 / 我的同意记录。
5. **修复轮引入的 R2 已关闭（§11.2）**：算法参考 `explanations.public_reasons` 现按**分类展示标签**输出（`可能的共同点` / `可能的互补点`），维度短名只保留在 `text`；`algorithm-spec` / README / 测试已同步（116 tests）。我独立运行探针确认 3 条理由 label 为 `[可能的共同点, 可能的共同点, 可能的互补点]`、无维度名进入 label、无 `dimension_key`/`dimension_label` 字段。
6. **自动化全绿**（algo 116 tests OK；web 460 passed / 0 failed；OpenAPI 34 paths / 39 ops / 89 schemas / 237 refs 全部可解析；schema 24 表 / 3 视图 / 8 函数 / 23 触发器静态检查通过；Lead 验证 38/38）。**浏览器级交互、真实 PostgreSQL、真实 LLM/WS 不能本机验证**（Edge headless 于 04:56 复测仍被沙箱拒绝，见 §7 / §10.1）。
7. **验收意见：通过（原型阶段）**。无阻断、**无重要级遗留**；仅提示级 T3（待产品确认）、T5、T7 与既有环境限制（§7）。R1 / R2 已关闭（§11）。

---

## 1. 审查范围与方法

### 1.1 输入材料

| 类别 | 文件 |
| --- | --- |
| 产品依据 | `软件设想-整理-v2.md`、`docs/开发计划书-v1.md`、`docs/prototype/AUTOMATION.md` |
| UX | `docs/prototype/ux/ux-flow.md`、`screen-spec.md`、`prototype/web/README.md` |
| 可点击原型 | `prototype/web/index.html`、`js/{mock-data,store,views,app}.js`、`css/app.css`、`qa/selftest.js` |
| 数据 / API | `docs/prototype/data/{data-model.md,schema.sql}`、`docs/prototype/api/{openapi.yaml,contract-notes.md}` |
| 算法 | `docs/prototype/algorithm/algorithm-spec.md`、`prototype/algo_ref/`（实现 + 8 个测试文件 + fixtures + README） |
| 集成 | `scripts/verify_prototype.py`、`docs/prototype/verification-report.md`、`docs/prototype/README.md`、根 `README.md`、`AGENTS.md` |

### 1.2 方法

- **两轮审查**：第一轮在 UX 文档落地前基于 mock/契约/算法做静态 + 运行时探针，向 Lead 与 `ux-prototyper` 提交 8 项跨交付物问题；Lead 决策后分派 task-5/6/7 修订。第二轮对修订后的最终态重新逐项复核（本报告正文以最终态为准，变更历史见 §5.4）。
- **证据优先级**：可运行断言（测试 / Node 探针 / 解析脚本）> 契约与代码逐行对照 > 文档叙述。仅文档声称而本机无法复现的（如官方 OAS meta-schema、PG 执行）明确标注为「未本机验证」。
- **只读约束**：所有检查脚本放在 `docs/prototype/review/checks/`，不写仓库其他位置；Lead 的 `scripts/verify_prototype.py` 以 `--report ""` 调用以避免写报告文件。
- **审查点**：7 条红线、API DTO ↔ `pi_love_algo.dto` ↔ web mock/视图字段、参数一致性（0.6/0.8、T-7~T-1、A7/L7、地板 0.15/透明度 0.32、π、冷却等）、data-model ↔ schema ↔ API notes、算法 spec ↔ 实现、UX 文档 ↔ 原型行为、主演示路径断点与敏感泄露、未决点是否被写成已确认。

### 1.3 审查附件

- `docs/prototype/review/checks/check_openapi.py`：OpenAPI YAML 解析、`$ref` 解析、operationId 唯一、path 参数（含 `$ref` 参数）、响应码、公开 DTO 禁出键、字面量统计。
- `docs/prototype/review/checks/check_schema.py`：schema 表 / 视图 / 函数 / 触发器计数、FK 目标、触发器函数、关键唯一约束 / 触发器、派生表正文列、括号平衡。
- `docs/prototype/review/checks/dump_endpoints.py`：关键端点参数 / 响应 / 描述。
- `docs/prototype/review/checks/check_web_mock.js`：把 `prototype/web` 脚本载入 Node VM，探针核对默认 dynamics、block、好友结算、outcome 枚举、T7、地板与 `matching_preference`。
- `docs/prototype/review/checks/dump_seed_dynamics.js`：打印种子卡片显示值与首次手动结算日志（用于核对文档数值）。

---

## 2. 执行的命令与结果

> 环境：Windows / PowerShell 7、Python 3.12.10、PyYAML + jsonschema、Node v24.19.0；无 psql / docker；`openapi-spec-validator` 未安装。以下为本机实际运行（最终态，2026-12-26）。

| # | 命令 | 结果 |
| --- | --- | --- |
| 1 | `python prototype/algo_ref/run_tests.py` | `Ran 115 tests in 0.085s` / `OK`（第 1 轮 102、task-6 后 115；task-8 后仍 115） |
| 2 | `cd prototype/web; node qa/selftest.js` | `pi-love prototype self-test: 457 passed, 0 failed` / `ALL CHECKS PASSED`（第 1 轮 403；task-7 后 454；task-9 收尾 457） |
| 3 | `python docs/prototype/review/checks/check_openapi.py` | `openapi=3.1.0 \| paths=34 \| schemas=89`；`refs=237 unresolved=0`；`operations=39 duplicate operationIds=[]`；无缺失 path param；公开 DTO 禁出键 0 命中；`score` 字面量 0、`confidence` 0、`answer` 30（均在问卷提交 / 错误示例）——task-8 后计数不变 |
| 4 | `python docs/prototype/review/checks/check_schema.py` | `tables=24 views=3 functions=8 triggers=23`；FK 目标缺失 `[]`；触发器函数缺失 `[]`；关键唯一键 / 触发器全部存在；派生表无 `body/text` 列；括号平衡（task-8 未改 schema） |
| 5 | `node docs/prototype/review/checks/check_web_mock.js` | 默认 dynamics 0.50/1.0/default；block 不改 visible/consent.frozen/dynamics 且仍可发送；好友 effective→processed、eligible=true；outcome 全在 API 枚举（`processed, skipped_no_messages, frozen, skipped_not_effective`）；T7 `frozen=false` + `skipped_not_effective`；`grace=0.60`；`opacityFor(0.15)=0.32`；`matching_preference` 默认/写入/越界；expectation keys `open,friend_only,romance_only` → **ALL PROBES PASSED** |
| 6 | `node docs/prototype/review/checks/dump_seed_dynamics.js` | 种子显示值：小满 1/1 friend、沈知夏 0.920/0.94 active（存储 0.956/0.97）、顾青柠 0.5/1 default、许青禾 0.325/0.46 active、温以宁 0.249/0.40 frozen；task-9 后日志分列「存储存在感 / 存储卡片透明度」与「卡片显示存在感 / 卡片显示透明度」（§10.3 T2） |
| 7 | `python scripts/verify_prototype.py --report ""` | `total=38 failed=0`（task-8/9 后复跑；不写报告文件。磁盘 `verification-report.md` 已由 Lead 于 4:52:30 重新生成：`38/38`、algo 115、web 457；本报告追加 §10 后其审查文件字节数需 Lead 再生成一次） |
| 8 | 尝试 `msedge.exe --headless=new --screenshot=... file:///.../prototype/web/index.html` | **失败（环境限制）**：`crashpad ... OpenProcess: 拒绝访问 (0x5)`；`FATAL:mojo\public\cpp\platform\platform_channel.cc:187 Check failed: . : 拒绝访问 (0x5)`；无截图产出 |
| 9 | 长静默模拟（Node VM；推进 1–12 天并结算，观察许青禾） | presence 0.159→0.151；opacity 第 1–2 天 0.33，第 3 天起 0.32（用于核对「实际最低约 0.33」文案，见 T1） |

> 第 1 轮（task-5/6/7 落盘前）也执行过同一组检查：algo 102/108/115、web 403/452/454（task-9 后 457）、OpenAPI 33→34 路径 / 37→39 操作 / 87→89 schema / 230→237 refs、schema 23→24 表 / 22→23 触发器。第 1 轮缺陷与修复复核见 §5.4；M1 / M2 与提示项的最终闭环见 §10。

---

## 3. 验收红线检查表（AUTOMATION.md 第 3 节）

| # | 红线 | 结论 | 证据 | 备注 |
| --- | --- | --- | --- | --- |
| 1 | 无分数 / 无答案（对外 DTO 与前端） | **通过** | openapi `score` / `confidence` 字面量 0；公开 DTO 禁出键扫描 0 命中（`check_openapi.py`）；`RecommendationItem` / `RecommendationDetail` / `ProfileSummary` / `ConversationCard` 字段白名单（openapi 的 `Recommendation*` / `ProfileSummary` / `ConversationCard` schema 段）；web selftest（最终 457 项；task-7 后为 454）含推荐卡无数字、用户视图无 presence/opacity 数值、无原始选项文本；我的 VM 探针核对了卡片 / DTO | 管理端展示内部 presence/opacity 属契约允许的内部值（`contract-notes.md:334`）；用户端仅以排序 + 卡片透明度体现（`css/app.css:915-922` `.bubble { opacity: 1 }`）。 |
| 2 | 同意门控：单方不进、双方才进；未同意不抽取/结算 | **通过** | `contract-notes.md:312`（T1）、`:318`（T7）、`:540`、`:617`；算法 `tests/test_redlines.py::test_redline_one_sided_consent_does_not_enter_settlement`、`test_settlement.TestConsentGate`；web selftest §5–§8；我的探针 T7 | 修复后好友 / 屏蔽不再充当额外结算门控（`store.js:886-889`、`:1174-1205`）。 |
| 3 | 撤回=只停止更新：不新增/更新派生、不删已有、不回溯、动态冻结、普通聊天照常、重新同意只处理新消息 | **通过（核心语义）** | 算法 `test_redlines.py::test_redline_revocation_freezes_card_and_keeps_derivation`、`test_settlement.TestRevocation.*`（含 re-consent only new messages）；web selftest §7–§8、T7；`store.js:927-949`；`openapi.yaml:2434`；`data-model.md:438-452` | 边界条款仍有 M2（旧 partial/failed 行在重新同意后是否重写为 `skipped`；契约与算法不一致），不影响「不删、不回溯、冻结、聊天照常」。 |
| 4 | 淡化范围与下限：仅会话列表卡片、气泡不变、有地板、不自动消失、重新互动恢复、隐藏/结束仅本人恢复、好友置顶不淡化 | **通过** | `css/app.css:915-922`（气泡 opacity 1）、`:744-747`（`.conv-wrap:hover/:focus-within { opacity: 1 !important }`）；`store.js:289-339`（sync/display）、`:301-339`；web selftest §6/§7/§9/§10；探针显示地板 opacity 0.32；`data-model.md:264-272`；算法 `test_dynamics.py` / `test_redlines.py::test_redline_presence_floor_and_card_never_disappears` | 地板参数：presence 0.15 / 映射 opacity 0.32（`opacity_floor=0.20`）；实际静默最低见 T1。好友隐藏 / 结束的口径见 M1。 |
| 5 | 底线优先：价值观冲突、屏蔽/举报、关系预期硬冲突一票否决；互补只在通过底线且基本契合的候选上计算 | **通过（算法）** | 算法 `test_scoring.py::TestValueConflictNotOffset`、`test_gate_veto`、`test_complement_is_zero_below_basic_compatibility`、`test_preferences_ranking` 冷却 / 探索；`scoring.py` gate / C_V / K 逻辑；`test_redlines.py::test_redline_values_conflict_not_offset_by_complement` | web mock 的推荐池为人工 curated（不含价值观冲突样本），因此 UI 只演示屏蔽 / 举报 / 关系预期硬冲突；价值观红线由算法测试覆盖。`ux-flow.md:40-49` 已如实列明。 |
| 6 | 第三方 LLM：双方有效同意才发送；数据最小化；日志不落正文；provider 可切换；原型不接网络 | **通过（原型阶段）** | `data-model.md:559`（仅 effective 会话 / 新消息；请求日志不落正文；provider/env 可切换；密钥不入库/前端）、`openapi.yaml:10`、`algorithm-spec.md:27,391`；`views.js:921` 同意弹层向用户披露第三方模型抽取；web 无 fetch/XHR/WS/外链（selftest §13 + my checks；Lead verify 38/38）；`data-model.md:12` 派生层不复制原文 | 真实 provider 切换、密钥管理、网络重试为生产阶段工作，不在原型范围。 |
| 7 | 产品话术：温和、不惩罚、不猎奇；无「你们不合适」「算法认定互补」等断言 | **通过** | 文案扫描（web selftest + 人工读 `views.js` / `ux-flow.md` / 理由模板）；理由模板统一「可能」；低存在感文案「安静了一阵，仍在这里」；`text_safety.py` 过滤数字 / 敏感词 / 断言性用语 | `views.js` 仅管理端口径出现内部量；用户端不显示。 |

---

## 4. 一致性与契约检查表

### 4.1 DTO / 字段对齐

| 契约点 | openapi | algo `dto.py` | web mock / `api.*` | 结论 |
| --- | --- | --- | --- | --- |
| 推荐 item | `{candidate_id, display_name, avatar_url, profile_summary{public_tags, public_line}}`，`additionalProperties:false` | `recommendation_list_dto` 同集合；`assert_public_dto_clean` | `api.recommendationList` → `{items:[...]}`，item 字段一致；selftest 断言 item keys 恰为该 4 键 | ✅ 一致 |
| 推荐详情 reason | `{type: common\|complement, label, text}`，`maxItems 3`；API 1.1.1 起 `label`=**分类展示标签**（「可能的共同点」/「可能的互补点」类，不是维度展示名）（`openapi.yaml:465,2361,2372`） | `{type,label,text}`；`explanations.public_reasons` 现把 `label` 由 `type` 映射为分类展示标签（`REASON_LABEL_COMMON/COMPLEMENT`），维度短名 `dimension_label` 只保留在内部并出现在 `text`（`explanations.py:33-69,103,121,137,152-160`）；`dto.py:27,232` 直接复用 | `{type,label,text}`，`label` 固定为 `可能的共同点 / 可能的互补点`（`mock-data.js:409`、`store.js:190,197`）；`store.js:200` 只白名单投影 | ✅ **三方一致（T6 / R2 关闭，§11.2）**：算法输出 `[可能的共同点, 可能的共同点, 可能的互补点]`（独立探针），无 `dimension_key`/`dimension_label`；`api.recommendationDetail` 额外 `note` 已注明为内部形态（README:440） |
| 会话卡片 | `{conversation_id, peer, state, friend_state, friend_request_id, consent{conversation_id,my_status,peer_status,effective,effective_since,frozen}, dynamics{presence,opacity,state,computed_for_date}, pinned, is_friend, last_message}` | `conversation_list_dto` 同嵌套；`state ∈ default\|active\|frozen\|friend` | `api.conversationCard` 同字段；状态机 `default/active/frozen/friend`；`api.conversationList` 返回 `{cards}`（内部形态，已注明） | ✅ 核心字段一致（envelope 差异已注明） |
| 默认 dynamics | 无行（未同意 / 未结算 / 未进入匹配）→ `presence=0.50, opacity=1.0, state=default, computed_for_date=null`（`openapi.yaml:2439-2458, 2536`、`contract-notes.md:139`、`data-model.md:262`） | `unconsented_presence=0.50`、`opacity 1.0`、`state="default"`（`config.py:75`、`dto.py`、`test_dynamics.py:291-295`） | `mock-data.js:24-25`、`store.js:636,312-314`；探针确认 0.5/1.0/default/null | ✅ 已统一（修复前 API=1.0 vs algo/web=0.5） |
| 宽限期 | 行存在时 `presence ≥ 0.60`，由算法保证（`contract-notes.md:139`、`data-model.md:263`） | `grace_presence=0.60, grace_days=3`（`config.py:72-73`） | `grace_presence: 0.60, grace_days: 3`（`mock-data.js:27-29`）；探针确认 | ✅ 已统一（修复前 web=0.80） |
| 问卷题型 / 回答 | `question_type ∈ {single_choice, multi_choice, likert, slider, ranking, open_text}`；`AnswerResponse{selected_option_keys, likert_value 1–7, slider_value 0–1, ranking, text}`（`openapi.yaml:2202-2207, 2250`） | `Question.kind ∈ {likert, slider, multi_select, multi_select_selected_only, open_text}`；Likert 1–7、slider 0–1（`questions.py`、`algorithm-spec.md:254`、`test_questions_profile`；115 tests OK） | mock 11 题为选项式单选/多选，**无 slider UI**（`mock-data.js` 题库；`README.md:77`、`ux-flow.md:94,449` 已注明为 UI 示意、非 seed） | ✅ 契约与算法一致；web 明确为示意且已披露 |
| 相近 / 互补倾向 | `GET /me` → `matching_preference{stated_similarity, updated_at}`；`GET/PUT /me/matching-preference`（`openapi.yaml:1307-1360, 2117-2150`）；0=相近、0.5=中性、1=互补 | `preferences.py:31-46`：`stated_preference = 1 - 2*stated_similarity`；`compute_pi_u_from_similarity`；`ranking.build_recommendation_plan(stated_similarity=...)`；映射测试 `test_preferences_ranking.py:75-89, 234-251` | `store.js:226-236, 842-850`；默认 `{0.5, null}`；滑块 `views.js`「更想认识」；`api.matchingPreference` 同形状；探针确认 | ✅ 一致（方向换算同一公式） |
| 关系预期枚举 | `open / friend_only / romance_only`（`openapi.yaml:2091`） | `scoring.py:77-80, 92-96`（`EXPECTATION_OPEN/FRIEND_ONLY/ROMANCE_ONLY`） | `mock-data.js:39-41`、`store.js:242`；`api.profileMe` 里字段名 `hard`（helper 内部形态，见 T7） | ✅ 枚举一致（修复前 algo 用 casual/friends_only/romantic_only） |
| 结算 outcome | `processed / skipped_no_messages / skipped_not_effective / frozen / failed`（`openapi.yaml:2967-2977`） | 内部 `processed / skipped_no_consent / skipped_revoked / ...` 经 `algorithm-spec.md:684-700` / `README.md:219-238` 映射到 API 枚举（无 `skipped_friend`）；提供 `to_api_outcome` helper，`TestApiOutcomeMapping` 锁定 | `store.js:1101-1112` 使用 API 枚举；selftest + 探针确认旧码清除；`skipped_no_messages` 可更新 dynamics（与 openapi 描述一致） | ✅ web / API 一致；API 1.1.1 已要求服务层使用 `to_api_outcome`（T9 关闭） |
| 话题 | `{conversation_id, topics[{id, position, text}]}`，2–5（openapi） | `topics.py` 3 条，DTO 只返回 id/position/text | `api.topicsForPeer` 返回 `{topics:[...]}` **缺 `conversation_id`**（内部 helper；`screen-spec.md:335-336` 示例同样省略），文档已注明 envelope 为内部形态 | ⚠️ 提示（helper / 文档示例缺 `conversation_id`，不影响 UI） |
| 最终兜底检查 | `additionalProperties:false` 覆盖公开 DTO；契约测试 §12 | `assert_public_dto_clean` + `find_forbidden_fields`；`test_redlines` 校验 JSON 文本 | selftest 字段白名单；无 score/answer | ✅ |

### 4.2 参数一致性（计划书 / 算法 spec / API / 数据 / 原型）

| 参数 | 计划书 | 算法 spec / 实现 | API / 数据 | web mock | 判定 |
| --- | --- | --- | --- | --- | --- |
| 置信度门控 | 短期 0.6 / 长期 0.8；跨 ≥2 独立日（6.13） | `min_conf_short=0.6`、`min_conf_long=0.8`、`min_long_days=2`（`config.py:23-25`） | `data-model.md` / `contract-notes.md` 引用同值；不强制（DB 侧仅形状） | mock 无 LLM 置信度（占位） | ✅ 一致 |
| 单日封顶 | ±0.05（6.13） | `max_daily_delta=0.05` | 文档同 | 无（未模拟） | ✅ 一致 |
| 长期更新 α | 0.02–0.05（6.13） | `alpha_long=0.03`、`alpha_mid=0.06`（`config.py:27-28`） | spec §13 同 | 无 | ⚠️ `alpha_mid=0.06` 超出计划书建议区间（T5，提示级仍开放） |
| 窗口 | T-7~T-1（04:00） | `window_days(T)` T-7..T-1；日特征按 Asia/Shanghai | API / data-model 同 | `store.js` 结算用 `day-7..day-1`；`settle_time: '04:00'` | ✅ 一致 |
| A7 / L7 | A7 沉默日=0；L7 有观测日平均 | `settlement.py` 按 7 除 / 有观测日平均 | data-model §7 / contract-notes §10.3 同 | 占位 L7（0.55+…封顶 0.80；单方 0.35），A7 用消息量占位；文档声明为演示公式（README:318-322, ux-flow:305） | ✅ 语义一致；数值为已声明的演示占位 |
| presence 地板 / opacity | 0.15 / 约 0.2（6.8 / 6.13，【建议】） | 公式 `0.15 + 0.85*sigmoid(...)`；`opacity = 0.20 + 0.80*presence` → 地板映射 **0.32** | 默认 0.50/1.0/default；宽限 ≥0.60；`presence > 0`、`opacity > 0` CHECK | 常量 0.15 / 0.20；`opacityFor(0.15)=0.32` | ✅ 参数一致；文档已统一「最低 0.32（静默 1–2 天约 0.33、3 天起 0.32）」（T1 已修） |
| π_u 范围 / 明示先验 | π 0.25–0.90；明示倾向只作参考（6.7） | `pi_min=0.25, pi_max=0.90`；`beta_stated=0.25`；`stated_similarity` 换算 | 0=相近、0.5 中性、1=互补；仅先验 | 滑块只记录、不改推荐（已说明 `ux-flow:452`） | ✅ 一致 |
| 探索比例 / 推荐量 | 0.5→0.1；约 12→4–6（6.13） | `explore_ratio_min/max=0.10/0.50`；`rec_n_min/max=5/12`（`config.py:54-58`） | `contract-notes.md:146` 写 4–12 | mock 推荐池人工固定（4 个）；不实现配额 | ⚠️ 推荐量下限 4（API）vs 5（algo）vs 4–6（计划书）不一致（T5，提示级仍开放） |
| 曝光冷却 | N 天（建议，6.13） | `exposure_cooldown_days=7` | 未在 API 契约强制；算法默认 | 未模拟 | ✅ 可接受（建议默认，文档已注） |
| 撤回冻结 | 已确认 | `consent.effective_consent` + 引擎冻结；`dto` 读最后值 | `is_frozen` 触发器 + guard；`consent.frozen` 只由撤回触发 | `frozen_revoked`；T7 不冻结；探针确认 | ✅ 一致 |
| 好友 / 匹配同意 | 互不影响（计划书:149） | 好友不参与 consent/skip 判断；不新增 `skipped_friend`（`settlement.py`、README:210） | 好友 effective 仍结算（`data-model.md:300,410`、`contract-notes.md:469,540,617`）；**好友不可 hide/end → 409**（`openapi.yaml:951-952,977-978`、`data-model.md:171-175`、`contract-notes.md:456-457`） | 好友消息 `eligible=true`；`processed`；`hide/end` 拒绝并提示「不会被隐藏或淡化」；探针确认 | ✅ 一致（修复后；M1 已由 API 1.1.1 收口） |
| block 语义 | 48h 默认待确认；契约默认：不隐藏 / 不禁发 / 不解除 | gate 输入（`GateContext.blocks`），不影响结算 | `contract-notes.md:459`、`data-model.md:312`、openapi:523, 770, 1144 | 只加入 `blocks`；不改 consent/dynamics/可见性；无 unblock；仍可发送 | ✅ 一致（修复后） |
| 关系预期硬冲突 | friend_only vs romance_only（v2 8.2） | `_expectation_conflict`（`scoring.py:92-96`）；open 永不冲突 | `user_expectations.mode`；`hard_constraint` 生成列 | `expectationConflict`（`store.js:239-243`）；selftest | ✅ 一致（修复后枚举统一） |
| 首轮题量 | 8–12（计划书 1.1） | 11 题（`QUESTIONNAIRE`，spec 0） | 示例 11 题（`openapi.yaml:247,278,338,393`）；`ProfileSummary.maxItems: 5`（`:2059`） | 11 题（示意题库） | ✅ 已统一（T4 已修） |

### 4.3 data-model ↔ schema ↔ API notes 一致性（抽查结论）

- 表覆盖：计划书第 4 节核心表均覆盖；共 24 表、3 视图、8 函数、23 触发器（`check_schema.py`）。
- 关键唯一约束全部存在：`(conversation_id, user_id)`、`(conversation_id, feature_date)`、`(user_low_id, user_high_id)`、`(user_id, question_node_id)`、`(conversation_id, sender_user_id, client_message_id)`；结算日 `job_runs_one_success_per_day_uq`、active block 唯一、`dimension_defs_values_not_complementable`、冻结 / 守卫 / 证据校验触发器均存在。
- 派生层（`conversation_daily_features`、`profile_observations`、`conversation_dynamics`）DDL 无正文/答案列；`messages` / `question_answers` / `consent_events` / `profile_observations` 有不可变触发器（`schema.sql:780-787`）。
- API 与 data-model 字段/行为逐项对照：`ConsentView`（`my_status/peer_status/effective/effective_since/frozen`）、`DynamicsView`、`ConversationState`、`FriendState`、`matching_preference`、`user_expectations`、`outcome` 枚举、`job_runs.stats` 形状一致。
- **原仍不一致处（最终复审均已关闭，见 §10）**：M1（好友 hide/end）→ API 1.1.1 已改为 409；M2（旧日特征重写 / 沉默日行 / 观测清理）→ 已全部向算法对齐。另 `data-model.md:680` 原先的 `RecommendationReason {kind, text}` 笔误已修正为 `{type, label, text}`（已复核）。**新观察**：API 1.1.1 将 `reason.label` 定为「分类展示标签」后，算法参考实现的 `label` 仍是维度短标签（见 §10.5 R2）。

### 4.4 算法 spec ↔ 实现一致性（抽查结论）

- 维度注册表 / family / layer：spec 与 `dimensions.py`、`data-model.md` 一致（`values/traits/interests/style/state`；long/short；`values` 无 `weight_k/g`；`state` 不计分）。
- 问卷 11 题与计分：spec §4 与 `questions.py` 一致；Likert 统一为 1–7（`(x-1)/6`）、slider 0–1（修复后）；固定样例数值已重算并写入 spec（`C_V=0.637985, C=0.612397, K_raw=0.254653, S(π=0.5)=0.433525`），`test_scoring.py:111-122` 断言同值；108→115 测试全绿。
- 抽取 schema / 置信度门控 / 长期·短期 / 结算窗口 / A7 L7 / C K S / gate / π / 探索 / 冷却 / presence 公式：spec 与模块函数逐项对照一致（`test_extraction`、`test_settlement`、`test_scoring`、`test_preferences_ranking`、`test_dynamics`、`test_dto_explanations`、`test_redlines`）。
- 理由与话题：模板 + `ensure_safe_public_text`；`public_reasons` 仅取 explainable 维度，互补理由需要 `K>0`（经 gate 与 `C_V ≥ 0.55`）；话题固定 3 条；`test_dto_explanations`。**R2 已关闭（§11.2）**：`Reason.label` 由 `type` 映射为分类展示标签（`可能的共同点` / `可能的互补点`），维度短名只在内部 `dimension_label` 与 `text` 中，`to_public()` 只输出 `{type,label,text}`（`explanations.py:33-69`；spec:967-988,1037-1043；`test_dto_explanations.py:127-149`；116 tests）。
- 与 API 的映射：`dto.py` 默认 0.5/1.0/default；outcome 映射表见 `algorithm-spec.md:684-700` / `README.md:219-238`（内部 `skipped_revoked`/`skipped_no_consent` → API `frozen`/`skipped_not_effective`）；`settlement.py` 提供 `to_api_outcome` / `to_api_result` / `to_api_outcome_totals` 并由 `TestApiOutcomeMapping` 锁定；API 1.1.1 已要求服务层按表映射（T9 关闭）。
- **原待统一项已关闭**：沉默日 / 旧 `partial` 行的写入约定 → task-8 已向算法对齐（§10.3）；`public_tags` 来源 → 已登记为待确认差异（T3，§10.4）。

### 4.5 未决点标注检查

- 已确认口径（48h、第三方 LLM、撤回只停止更新、淡化在卡片）在所有交付物中表述一致；未被扩写为额外结论。
- 仍为【建议默认】的参数（0.6/0.8、T-7~T-1、α、λ、π、探索、冷却、地板、宽限期、结算时刻、block 入口、推荐量、`public_tags` 形态等）在 `data-model.md` §13、`contract-notes.md` §14.1–§15、`algorithm-spec.md` §13–§14 均保留标注，未伪装成已确认。
- **原一处越界已关闭**：`ux-flow.md:47` 把「好友不能隐藏 / 结束」列为红线第 6 条 → task-8 已将该规则正式写入 API 1.1.1 / 数据模型 / 契约（好友 hide/end 409、state 恒 active、不写事件；§10.2），不再属于未决被写成已确认。
- **`public_tags` 待确认差异已登记**：`public_tags` 是否包含价值观短语（web 取 values 2 + interests 2 + style 1；algorithm 只取 interests/style）在 `algorithm-spec.md:1206` 仍列为未决；task-9 已在 README §11、`ux-flow.md:458`、`screen-spec.md:414` 明确登记为待产品/算法确认（T3，§10.4）。

---

## 5. 问题清单

### 5.1 阻断

**无。** 7 条红线全部通过；首轮发现的两项高优先级契约冲突（block 置 frozen、好友被排除结算）已修复并经独立探针复核（详见 §5.4）。

### 5.2 重要（首轮 2 项；**最终复审：均已关闭 → §10.2 / §10.3**）

> **状态说明**：以下为审查中期的原问题记录，保留作审计轨迹。M1 已由 Lead 裁决方案 A、task-8 落盘并经 §10.2 复核关闭；M2 已按算法参考实现对齐、task-8 落盘并经 §10.3 复核关闭。**最终结论以 §10 为准。**

#### M1 · 好友会话 hide / end：web + UX 禁止，API + 数据模型允许【已关闭 → §10.2】

- 位置：
  - `prototype/web/js/store.js:1005-1008`（`hideConversation` 对好友返回错误）、`:1017-1020`（`endConversation` 同理）；`prototype/web/js/views.js:991`（弹层说明「好友会话会一直保留在列表里，不会被隐藏或淡化」）；
  - `docs/prototype/ux/ux-flow.md:47`（红线第 6 条「好友…不能隐藏 / 结束」）、`:240`、`:251`、`:412`；`docs/prototype/ux/screen-spec.md:259`；
  - 反方：`docs/prototype/api/openapi.yaml:944-949`（hide：`active→hidden` 对任何参与者会话，无好友豁免）、`:969-973`（end）；`docs/prototype/data/data-model.md:167-173, 364-373`（状态转换表，无好友豁免）；`docs/prototype/api/contract-notes.md:319`（T8：hide/end 只影响本人 state）；计划书 `docs/开发计划书-v1.md:149` 只说「好友与匹配同意互不影响」，并没说好友不可 hide/end。
- 影响：同一段「好友 + 双方 effective」的会话，API 会接受 hide/end 并把 `conversation_participants.state` 置为 `hidden/ended`（默认列表不再返回），而原型拒绝并提示「不会被隐藏」。UX 把原型这一自定规则写成红线级别，属「未决/自定规则被写成已确认」；联调时行为不一致。
- 最小修复（二选一，需 Lead 裁决）：
  - **方案 A（推荐，贴合「好友永久保留」产品意图）**：在 `contract-notes.md` §9.1 / §9.3 与 `openapi.yaml` hide/end 描述、`data-model.md` §5.1 明确「`friend_links.status='friends'` 时 hide/end 返回 409（或 422），不可隐藏 / 结束；仅保留 active」（schema 无需改）；UX 红线保留。
  - **方案 B（最小改动）**：API / data-model 保持当前允许语义；web 放开好友 hide/end，并从 `ux-flow.md:47` 红线列表移除该条，改为「好友可隐藏 / 结束（本人视图），但永久保留、不淡化、退出推荐池」。
- Owner：Lead 裁决；A → `api-architect`（+ UX 文档同步）；B → `ux-prototyper`。

#### M2 · 撤回 / 重同意 / 沉默日的「派生行写入与清理」约定三处不一致【已关闭 → §10.3】

- **M2-a 重新同意后的旧 `partial/failed/pending` 日特征**
  - 契约：`docs/prototype/data/data-model.md:452`、`docs/prototype/api/contract-notes.md:247`：重新同意后，若旧 `partial/failed/pending` 行所在日无 `created_at >= 新 effective_since` 的消息，**重算为 `skipped`**。
  - 算法参考实现：`prototype/algo_ref/pi_love_algo/settlement.py:447-469` 对已存在的非成功日特征，在该日无合格新消息时直接 `continue`（保持原 `partial/failed`，不改为 `skipped`）；`algorithm-spec.md:626` 也声明「不为沉默日 / 同意前 / 撤回期间的无消息日创建 feature 行（缺失即沉默）」。
  - 影响：重同意路径的日特征行状态不同（`skipped` vs 保持原态 / 无行）；A7 / L7 计算口径不受影响，但 DB 行、重试标记、审计对不上；且「把旧行改为 skipped」在语义上接近「回溯修改已有派生」，与「已有派生保留、不回溯重算」的冻结口径存在解释空间。
  - 最小修复（推荐）：以算法参考实现为准——**不重写旧行**：旧 `partial/failed` 行保留原状态且不再重试（因为新 epoch 下无合格消息）；在 `data-model.md:452` / `contract-notes.md:247` 改成「旧行保留；不按新 epoch 改写；`skipped` 仅用于新 epoch 下重新计算时确实无合格消息的新日期行」。若坚持契约行为，则需在 `settlement.py` 实现「旧 `partial/failed/pending` → `skipped`」并补测试，同时在 spec 说明这不属于「回溯重算」。
- **M2-b `profile_observations` 清理 vs 追加型触发器**
  - 契约：`data-model.md:231` 与 `:500` 写「重算 `partial` 日时先按 `feature_id` 清理该行旧观测再重写」。
  - schema：`data-model.md:26` 声明 `profile_observations` 为不可变表；`schema.sql:786-787` 的 `profile_observations_immutable BEFORE UPDATE OR DELETE ... tg_forbid_row_mutation()` 会拒绝任何 DELETE / UPDATE。
  - 影响：若 `partial` 行确实可能已有观测，清理语句会在 DB 被触发器拒绝；若 `partial` 行按定义（LLM 失败→不写观测）永无观测，则该条款是多余且误导实现。
  - 最小修复：按后者明确写「观测只由成功抽取（`extracted`）写入；`partial/failed` 行没有观测，因此重试时无需清理、也不得修改旧证据」；删除或改写「按 feature_id 清理」表述。
- **M2-c 沉默日是否落 `skipped` 行**
  - 契约：`data-model.md:490`、`contract-notes.md:274`：「0 条 → upsert `conversation_daily_features(status='skipped', message_count=0, ...)`」；`data-model.md:217` 的 `status` 枚举含 `skipped`。
  - 算法：`algorithm-spec.md:626` 明确参考实现**不为沉默日 / 同意前 / 撤回期间的无消息日创建 feature 行**（缺失即沉默；A7 对缺失按 0）。
  - 影响：表示层差异（有无 `skipped` 行）；A7 / L7 结果相同，但 DB 行数、`/admin` 统计、日特征重试与「已 `skipped` 的日期不重算」逻辑会不同。
  - 最小修复：契约补一句「实现二选一：无合格消息的日期可**不落行**（缺失即沉默）或落 `status='skipped'` 行；两者语义等价，A7 均按 0；算法参考实现采用不落行」；或让算法引擎落 `skipped` 行。二者择一并在 spec / contract-notes 互相引用。
- Owner：Lead 裁决；默认建议方向为 API/data-model 向算法对齐（M2-a、M2-c），另外修正观测清理表述（M2-b）；Owner：`api-architect` + `algo-designer`。

### 5.3 提示（首轮 10 项；**最终状态：T1/T2/T4/T6/T8/T9/T10 已修；T3 已登记待确认；T5/T7 保留；R1/R2 已关闭 → §11**）

> **状态说明**：以下为审查中期的原记录，保留作审计轨迹；最终闭环与剩余项以 §10.4 / §11 为准。

| # | 问题 | 位置 | 建议 / Owner |
| --- | --- | --- | --- |
| T1 | 「静默多日实际最低约 0.33」与实测不符：长静默第 3 天起 opacity 为 **0.32**（presence 0.156→0.151）；`ux-flow.md:326,343` 也写 0.32，与 `:307` 自相矛盾；管理端文案同 | `prototype/web/README.md:340`、`docs/prototype/ux/screen-spec.md:47,219`、`docs/prototype/ux/ux-flow.md:45,307`、`prototype/web/js/views.js:833` | 统一写「地板映射 0.32；静默 1–2 天约 0.33，3 天起 0.32」或直接「最低 0.32」。Owner：UX |
| T2 | 沈知夏种子叙述「新消息触发即时 recency 抬高，先亮一点」与实际相反：显示值 0.920 / 0.94 低于存储值 0.956 / 0.97（因为日推进 1 天 recency 衰减大于新消息抬升）；管理端同一日志既写「存在感 0.956 → 0.962；卡片透明度 0.97 → 0.97」又写「卡片透明度 0.94 → 0.97」（存储值 / 显示值混用） | `prototype/web/README.md:61,117`、`docs/prototype/ux/ux-flow.md:68,317`；日志生成 `prototype/web/js/store.js:1141-1151,1226,1245` | 文案改为「基线存储 0.956；当天显示 0.920（recency 按 6月8日重算）」；日志把「存储存在感 / 透明度」与「卡片显示透明度」分两行并明确标签，或统一用显示值做 before。Owner：UX |
| T3 | `public_tags` 来源不一致：mock 取 values×2 + interests×2 + style×1（`store.js:156`）；算法只取 interests/style（`algorithm-spec.md:1007`）；数据模型 / openapi 允许 explainable 非敏感维度 | `prototype/web/js/store.js:156`、`docs/prototype/algorithm/algorithm-spec.md:1007,1206`、`docs/prototype/data/data-model.md:528`、`docs/prototype/api/contract-notes.md:486` | 明确是否允许价值观短语进摘要；如不允许，mock 改为兴趣/风格；并把这列入 UX 已知偏差。Owner：算法 + UX |
| T4 | OpenAPI 问卷示例 `total_questions: 10`，与算法 / mock 的 11 题不一致；`ProfileSummary.public_tags maxItems: 6`，与契约 / 算法「3–5 个」不一致 | `docs/prototype/api/openapi.yaml:247,278,338,393`、`:2050` | 示例改为 11，`maxItems` 改 5（或注明容错上限 6）。Owner：API |
| T5 | 参数建议值区间漂移：推荐量下限 API「4–12」（contract-notes:146）vs 算法 5–12（config:54-55）vs 计划书 4–6（:163,:878）；`alpha_mid=0.06`（spec:1101 / config:28）超出计划书「0.02–0.05」（:526,:872） | 见左 | 属于【建议默认】范围，建议在 spec §14.3 差异表注明「中期 α 取 0.06、推荐量 5–12，超出计划书建议区间，可配置」；或统一数值。Owner：算法 + API |
| T6 | `RecommendationReason.label` 语义不一致：openapi/contract 写「来自可解释维度的展示名」（如「阅读与户外」），mock 固定为「可能的共同点 / 可能的互补点」（`mock-data.js:409`、`store.js:190,197`；`screen-spec.md:161,320`） | `docs/prototype/api/openapi.yaml:2351-2362`、`docs/prototype/api/contract-notes.md:341`、`prototype/web/js/mock-data.js:409` | 选择一种：API 允许分类标签，或 mock 用 `dimensionMeta.label` 并相应调整展示；在 UX 文档登记。Owner：UX + API |
| T7 | 原型内部 helper 与 wire DTO 形状差异：`api.profileMe` 的 `relationship_expectation.hard`（契约名 `hard_constraint`）、`profile_summary.groups`、`user`、`readonly`；`api.conversationList {cards}`；`api.contacts {contacts}`；`api.recommendationDetail` 多 `note`；`api.topicsForPeer` 缺 `conversation_id`；`ProfileMeResponse` 不含 `matching_preference`（仅在 `GET /me`） | `prototype/web/js/store.js:1294-1388`、`docs/prototype/ux/screen-spec.md:311-347,407`、`prototype/web/README.md:438-441` | 已在 README/UX 标为「原型内部形态」，不再阻塞；建议在 helper 注释中逐一标注「非 wire」，并将 `hard` 改名 `hard_constraint` 以减少误用。Owner：UX |
| T8 | 残留过期注释与自测文案：`store.js:261-262` 仍写「block also pauses dynamics in this prototype」，与现行为/契约相反；`selftest.js:608,613,838,840` 的断言描述仍用旧枚举名 `friends_only` / `romantic_only` | `prototype/web/js/store.js:261-262`、`prototype/web/qa/selftest.js:608,613,838,840` | 删改注释与断言描述。Owner：UX |
| T9 | 算法参考实现内部 outcome 名（`skipped_no_consent` / `skipped_revoked`）与 API 枚举不同名（`skipped_not_effective` / `frozen`）；参考实现已提供 `to_api_outcome` helper 并由 `TestApiOutcomeMapping` 锁定（`settlement.py:87-94,145-164,405`、`README.md:116,219-227`），服务层实现时必须调用该映射，不能把内部 `status` 直接写进 API `outcome` | `prototype/algo_ref/pi_love_algo/settlement.py:87-164`、`prototype/algo_ref/README.md:219-227`、`docs/prototype/algorithm/algorithm-spec.md:689,700` | 保持现状；在 `contract-notes.md` 映射说明旁加一句「服务层映射在 API 适配层完成，复用 `to_api_outcome`」。Owner：Lead 集成时注意 |
| T10 | `GET /conversations` 平局排序：契约「presence 降序 + conversation_id」（data-model:267 / contract-notes:139）vs 算法「presence 降序 → 最新消息时间降序 → 会话 id」（`dto.py:324-327`）vs 原型「pinned → presence → 最近活动 → convId」（`store.js:415-420`） | `docs/prototype/data/data-model.md:267`、`prototype/algo_ref/pi_love_algo/dto.py:324-327`、`prototype/web/js/store.js:415-420`、`docs/prototype/ux/screen-spec.md:175` | 契约写「次级键 = 最新消息时间（写入 inputs.last_message_day）→ conversation_id」，与算法 / 原型一致；属提示。Owner：API |

> 另外：`api.recommendationDetail` 的 `note` 字段已在 README / screen-spec 注明属内部 helper 形态；`GET /profile/me` 与 `GET /me` 的分工也已注明（`ProfileMeResponse` 不含 `matching_preference`，`MeResponse` 含）。无需修复。

### 5.4 首轮发现 → 修复复核（已关闭；M1/M2 及 T 项的最终闭环见 §10）

| 首轮发现 | 最终态复核 | 证据 |
| --- | --- | --- |
| A. 默认 dynamics 三处不一致（API 1.0 vs algo 0.5 vs web 0.5）；grace 0.60 vs 0.80 | **已解决**：统一 `0.50 / 1.0 / default`；`grace 0.60 / 3d` | openapi:2429-2447,2499；contract-notes:139；data-model:260；config:72-75；mock-data:24-29；`check_web_mock.js` [1][6] |
| B. block 隐藏会话 / 禁发 / 可解除 / 置 frozen / 污染 `consent.frozen` | **已解决**：block 仅推荐池 + gate；不隐藏、不禁发、不解除、不改 consent/dynamics；`consent.frozen` 仅撤回；被屏蔽会话仍可发送 | contract-notes:233,459,541,723；data-model:312；openapi:523,770,1144,2424；store.js:1040-1055,886-889；`check_web_mock.js` [2]；selftest 454 |
| C. 好友被排除匹配结算（`skipped_friend`、eligible=false） | **已解决**：好友消息 eligible=true；effective → `processed` / `skipped_no_messages`；派生观察日增长；无 `skipped_friend` | data-model:300,410；contract-notes:469,540,617；store.js:886-889,1174-1205；`check_web_mock.js` [3]；algo `TestFriendSettlement`（115 tests） |
| D. 撤回但从未生效（T7）仍 `frozen=true` | **已解决**：`hadDynamics = settled_once` 才冻结；`frozen=false`、state default；结算 `skipped_not_effective` | store.js:937-944；`check_web_mock.js` [5]；contract-notes:318 |
| E. 管理端 outcome 自造码（`skipped_not_consented` 等） | **已解决**：改用 API 五值枚举，旧码清除；`skipped_no_messages` 语义已写入 openapi（`dynamics_updated` 可为 true） | store.js:1101-1112；openapi:2955-2965；selftest §13；`check_web_mock.js` [4] |
| F. 「实际最低 0.33」与 0.32 不一致 | **部分修正**：已改为「地板映射约 0.32；静默多日实际约 0.33」，但实测第 3 天起为 0.32 → 仍见 T1 | README:340；screen-spec:47,219；ux-flow:307,326 |
| G. 题库 / 维度 / slider 不一致 | **已缓解并披露**：API/schema/算法新增 `slider` + `slider_value`；算法 Likert 1–7；web 声明 11 题 / 维度 key 为 UI 示意、不实现 slider UI（列入已知差距） | openapi:2193-2197,2228-2245；schema:146；algo spec:254；README:77,439；ux-flow:94,449；screen-spec:406 |
| H. `api.*` envelope / `note` / `groups` / `readonly` / `matching_preference` | **已澄清**：文档注明为原型内部形态；`matching_preference` 已落 API/数据/算法/原型四侧；`ProfileMeResponse` 与 `MeResponse` 分工已注明 | README:440；screen-spec:346；openapi:1300-1360；schema:214-224；preferences.py:31-46；store.js:842-850 |
| I. 期望枚举 `casual/friends_only/romantic_only` | **已解决**：API / DB / 算法 / 原型统一 `open/friend_only/romance_only` | openapi:2082；schema:201；scoring.py:77-80；mock-data:39-41；`check_web_mock.js` [7] |
| J. 明示倾向 `stated_preference` 无 API/数据字段 | **已解决**：`user_matching_preferences.stated_similarity` + `GET/PUT /me/matching-preference` + `GET /me`；映射 `1 - 2*s` 文档 / 测试一致 | schema:214-224；data-model:349；openapi:1300-1360；preferences.py:31-46；tests `test_api_stated_similarity_mapping` |
| K. 问卷滑杆无 API 表示 / 算法 Likert 1–5 | **已解决（契约 + 算法）**：`question_type=slider`、`AnswerResponse.slider_value`；算法 Likert 1–7 / slider 0–1；固定样例数值重算（C_V 0.637985、C 0.612397）；web 未实现 slider UI（已披露） | openapi:2193-2197,2228-2245；schema:146；spec:254,724；test_scoring:111-122；115 tests OK |
| L. 算法参考实现「好友是否继续抽取」列为未决 | **已收口**：好友不改变同意；effective 仍结算；未同意 skip；无 `skipped_friend`；spec/README 已更新并加测试 | algorithm-spec:569,1191；README:169,210,240；settlement.py；115 tests |
| M. `RecommendationReason {kind, text}` 笔误 | **已修正**：`{type, label, text}` | data-model.md:680 |
| N. `skipped_no_messages` 语义未定（UX 修复中提出待确认） | **已确认**：openapi outcome 描述 + contract-notes §10.3 / §14.1 第 7 条 + data-model §4.16 写入「可更新 dynamics」；原型行为一致 | openapi:2960-2961；contract-notes:725；ux-flow:451 |

---

## 6. 主演示路径覆盖（AUTOMATION DoD 4.1 / 计划书 7.4）

| 步骤 | 覆盖 | 证据 / 说明 |
| --- | --- | --- |
| 登录 → 问题树（可跳过）→ 只读画像 | ✅ | `loginView` / `onboardingView` / `profileView`；selftest §1–§2、§12；跳过本题 / 跳过整轮；画像无编辑入口 |
| 推荐列表 / 详情（共同点 / 互补点，无分数 / 答案） | ✅ | `recommendationsView` / `recommendationDetailView`；selftest §3；DTO 字段白名单；无数字断言 |
| 直接开聊 + 话题（2–3 条） | ✅ | `chatView`、`api.topicsForPeer`（3 条）；selftest §4；无需对方先同意 |
| 单方 / 双方同意 | ✅ | 同意弹层 / `grantConsent` / `revokeConsent`；selftest §5–§6；管理员日志 `skipped_not_effective` ↔ `processed`；「切换演示账号」可完成 B 侧同意 |
| 撤回冻结日志 + 已有派生保留 + 普通聊天照常 + 重新同意只处理新消息 | ✅ | `revokeConsent` / `settleDay` / 系统事件；selftest §7–§8；`check_web_mock.js` T7；管理端显示 `frozen` + 派生观察日数 |
| 会话卡片排序 / 透明度 + 气泡不变 | ✅ | `listChats`（好友置顶 → presence 降序 → 最新消息时间（仅 `messages`，无消息最旧）→ convId；R1 已对齐，§11.3）；`displayDynamics`；CSS `.bubble{opacity:1}`；selftest §6–§7；重互动即时抬高（许青禾 0.325 → 0.638） |
| 好友（双向确认、置顶、不淡化、退出推荐池、进通讯录、effective 仍结算；不可 hide/end） | ✅ | `requestFriend` / `acceptFriend`；selftest §9；探针 [3]；好友 hide/end 现由 API 1.1.1 返回 409、与原型一致（§10.2） |
| 隐藏 / 结束 / 历史恢复（仅本人） | ✅ | `hideConversation` / `endConversation` / `restoreConversation`；selftest §10；恢复不回推荐池 |
| 屏蔽 / 举报（推荐与 gate 排除、不通知、不隐藏、不禁发、48h 不解除） | ✅ | `blockUser` / `reportUser`；推荐过滤 `listRecommendations`；`check_web_mock.js` [2]；selftest §11；屏蔽列表只读 |
| 关系预期（默认 open；friend_only / romance_only 硬冲突） | ✅ | `setExpectation`、`expectationConflict`；selftest §11；`check_web_mock.js` [7] |
| 「更想认识」明示倾向（stated_similarity） | ✅（记录） | 滑块 + `setMatchingPreference`；默认 0.5 / 更新 `updated_at` / 越界拒绝；prototype 不接入推荐，文档已说明（`ux-flow:452`） |
| 管理端：种子 / 手动结算 / 时间旅行 / 幂等 / 门控板 / 审计 / outcome 日志 | ✅ | `adminView` / `settleDay` / `adminAdvanceDay`；selftest §5、§9、§13；多次手动结算幂等；时间旅行=「推进一天 / 推进一天并结算」并在文档注明（ux-flow:293） |
| 管理员日志：单方不抽取、双方才处理、撤回后停止更新但已有派生保留 | ✅ | `settleDay` 日志行；selftest 断言；`dump_seed_dynamics.js` 实测输出 |
| 无外链 / 无构建依赖 / 本地 mock | ✅ | selftest §13；`check_openapi` 之外另测 web 源无 fetch/XHR/WS/外部 URL；Lead verify 38/38 |
| 移动端 390px 可读 / 视觉 / 触屏 | ⚠️ 未本机验证 | 有 390px 设计基准与媒体查询（`app.css` `--max-w`、`@media`）；无浏览器可用（见 §7） |

**未发现演示断点**（Node 状态机 + 视图渲染 + 静态连线全通过）；**未做真实浏览器点击回归**。

---

## 7. 本机不能验证的项目 / 环境限制

1. **真实浏览器交互与视觉**：Edge headless 在沙箱内启动失败（`mojo\public\cpp\platform\platform_channel.cc:187 Check failed ... 拒绝访问 (0x5)`；`crashpad OpenProcess: 拒绝访问 (0x5)`），无 Chrome 可用 → 390px 渲染、触摸 / 键盘、`file://` 打开与 `localStorage` 行为、字体回退、滚动 / 焦点、逐点击演示路径**未实测**。已用 Node VM 渲染 + 457 项断言（最终态；task-7 后为 454）覆盖状态、DOM 结构、标签配平、连线与静态资源。
2. **PostgreSQL 执行**：本机无 `psql` / `docker`；`schema.sql` 仅做静态检查（表 / 视图 / 函数 / 触发器 / FK / 括号 / 关键约束），**未在 PostgreSQL 16 上执行** `psql -f` 触发 / 视图 / 唯一索引 smoke。`schema.sql` 自述为 DDL 草稿。
3. **真实 LLM / embedding / 第三方 API**：原型阶段明确不接网络；抽取、验证、降级仅由 fixture + 参考实现覆盖；**未调用任何 provider**，未验证密钥管理 / 超时重试 / provider 切换。
4. **真实 WebSocket / FastAPI 服务**：未启动后端；`/ws/chat` 帧契约只在 OpenAPI 与 `protocol` 文档层审查。
5. **OpenAPI 官方 meta-schema**：本机离线，未重新下载 `https://spec.openapis.org/oas/3.1/schema/...` 执行；我做了 YAML 解析、$ref 解析（237）、operationId 唯一、path 参数、响应码、公开 DTO 禁出键、字面量检查。`contract-notes.md:632,666-669` 记录 API owner 曾用官方 meta-schema 校验 0 错误（**我未独立复现**）。
6. **移动端真机 / 无障碍**：`@media`、`prefers-reduced-motion`、`aria-*` 静态检查与 selftest 有覆盖；真实屏幕阅读器 / 触屏手势未测。
7. **未决 / 未来工作**：见 §4.5、§5.2–§5.3、§10；另 `block` 是否隐藏入口 / 是否禁发属 48h 之后的产品决策（Lead 已选默认），我方复核的是「已选默认」的一致性，不是该产品选择本身的最优性。

---

## 8. 最小修复集合（按 owner；含最终复审状态）

> **最终状态（§10 / §11）**：M1 / M2 已由 task-8 / task-9 关闭；T1 / T2 / T4 / T6 / T8 / T9 / T10 已修；T3 已登记待确认；T5、T7 保留提示级；**R2 与 R1 已关闭（§11）**。**无阻断、无重要级遗留**。以下逐项列出最终状态。

| 优先级 | 项 | Owner | 最终状态 / 动作 |
| --- | --- | --- | --- |
| 重要 | M1 好友 hide / end | Lead → API | ✅ **已关闭（方案 A）**：`openapi.yaml:948-952,975-978` 好友 hide/end → 409 `invalid_state_transition`、state 恒 active、不写事件；`contract-notes.md:456-457,472-473`；`data-model.md:171-175`；`restore` 幂等 200（`openapi.yaml:1002-1003`）。UX 保持拒绝（`store.js:1006-1009,1018-1021`）。§10.2 |
| 重要 | M2-a 重同意旧 `partial/failed` 行 | API + 算法 | ✅ **已关闭**：改为不重写旧行、不重试；`skipped` 仅新 epoch 新日期可选表示（`data-model.md:233-235`、`contract-notes.md` §6.4/§6.5）。§10.3 |
| 重要 | M2-b 观测清理 vs append-only | API | ✅ **已关闭**：`partial/failed` 无观测、无需清理（`data-model.md:232,509,516`；`contract-notes.md:554`；trigger 不变）。§10.3 |
| 重要 | M2-c 沉默日 `skipped` 行 | API + 算法 | ✅ **已关闭**：沉默日可不落行（缺失即沉默、A7=0）；`skipped` 可选且等价（`data-model.md:218,236`、`contract-notes.md:275`）。§10.3 |
| 重要（已关闭） | **R2 `RecommendationReason.label` 语义** | 算法 + API | ✅ **已关闭（§11.2）**：算法 `explanations.public_reasons` 现按 `type` 输出分类展示标签（`可能的共同点` / `可能的互补点`），维度短名 `dimension_label` 仅保留在内部并出现在 `text`；`algorithm-spec.md:967-988,1037-1043,1093`、README、116 tests 同步；独立探针确认 3 条理由 label 正确且无内部字段。 |
| 提示 | T1 0.33→0.32 文案 | UX | ✅ **已修**：`README.md:318,342`、`ux-flow.md:45,308`、`screen-spec.md:47,220,354`、`views.js:833` 统一「最低 0.32；静默 1–2 天约 0.33、3 天起 0.32」。 |
| 提示 | T2 沈知夏「先亮一点」/ 日志混用值 | UX | ✅ **已修**：`README.md:61,69,119`、`ux-flow.md:68,318,328`；日志分列「存储存在感 / 存储卡片透明度」与「卡片显示存在感 / 卡片显示透明度」（`dump_seed_dynamics.js` 实测输出）。 |
| 提示 | T3 `public_tags` 来源 | 算法 + UX | ✅ **已登记待确认**：README §11、`ux-flow.md:458`、`screen-spec.md:414` 明确差异；待产品 / 算法统一（不阻塞）。 |
| 提示 | T4 示例题量 10 / maxItems 6 | API | ✅ **已修**：`openapi.yaml:247,278,338,393` 均为 11；`maxItems: 5`（`:2059`）。 |
| 提示 | T5 参数区间 | 算法 + API | ⏳ **保留**：`contract-notes.md:146` 4–12 vs 算法 5–12 vs 计划书 4–6；`alpha_mid=0.06` vs 计划书 0.02–0.05（提示级，建议在 spec §14 差异表注明）。 |
| 提示 | T6 `label` 语义 | UX + API | ✅ **已关闭**（分类展示标签，`openapi.yaml:465,2361-2372`；算法侧由 R2 修复，§11.2）。 |
| 提示 | T7 helper 形态 | UX | ✅ **已注明**（内部 helper、非 wire）；建议保留现状或后续改名 `hard_constraint`。 |
| 提示 | T8 过期注释 / 自测旧枚举描述 | UX | ✅ **已修**：`store.js:261-262` 过期注释已删，`qa/selftest.js` 不再出现 `friends_only` / `romantic_only`（grep 0 命中）；selftest 460/0。 |
| 提示 | T9 内部 outcome 映射 | Lead 集成 | ✅ **已修**：`openapi.yaml:1461`、`contract-notes.md:553,747`、`data-model.md:342` 明确服务层必须用算法 `to_api_outcome`，不得直接写内部 `status`。 |
| 提示 | T10 会话排序次级键 | API | ✅ **已关闭**：API / 数据为「最新消息时间降序 → conversation_id」（`openapi.yaml:515`、`contract-notes.md:621`、`data-model.md:270`）；原型已由 R1 修复对齐（§11.3）。 |
| 提示（已关闭） | **R1 原型平局次级键含系统事件** | UX | ✅ **已关闭（§11.3）**：`store.js:363-373` 新增 `lastMessageTimeKey`（仅 messages，无消息 null），`listChats` 次级键改为最新消息时间 → convId（`:428-440`）；`lastActivityKey` 保留给通讯录 / 历史 / 我的记录；`README.md:219,387,426,442,458`、`ux-flow.md:281,461`、`screen-spec.md:176,401,415`、selftest（460）同步；独立探针确认。 |
| 待 Lead | `verification-report.md` | Lead | ✅ 已由 Lead 于 5:00:12 重新生成 **38/38**（algo 116、web 460、审查文件 74687 bytes——为追加 §11 前的值）；**追加 §11 后建议再生成一次**并勾选「人工验证 / 限制」4 项。 |

---

## 9. 最终验收意见（最终版，依据 §10 / §11）

- **红线与冻结口径：通过**（7/7）。
- **DoD 4.1（原型）**：通过（内容 / 路径 / 无网络 / 管理员日志 / 模板理由 / 气泡不变；**460 项自测全绿**）；仅「移动端 390px 可读、真实浏览器交互」的实测未能本机完成，已用 Node 自测替代，属**环境限制**。
- **DoD 4.2（数据 / API）**：通过（API `1.1.1-prototype`；34 paths / 39 ops / 89 schemas / 237 refs、公开 DTO 禁出字段 0；DDL 静态结构完整；撤回 / 门控 / 幂等 / 禁出字段 / 好友 hide-end 409 / M2 边界约定均写入契约）；`schema.sql` 未在真实 PG 执行。
- **DoD 4.3（算法）**：通过（spec ↔ 实现一致，**116 测试全绿**，覆盖红线 1–5、红线 7、7 天窗口、沉默日、置信度门控、幂等、好友 / 枚举 / slider / stated_similarity 映射 / API outcome 映射 / 理由分类展示标签）；M2 与 R2 均已与契约对齐。
- **DoD 4.4（自动化验证）**：通过（Lead 脚本 38/38；`verification-report.md` 38/38、algo 116、web 460；根 README / `docs/prototype/README.md` 入口齐全）。
- **一致性**：核心 DTO、枚举、默认值、block / 好友 / 撤回 / outcome / reason.label / 会话排序次级键已对齐并复核；M1、M2、R2、R1 全部关闭（§10 / §11）；**无阻断、无重要级遗留**；仅余提示级 T3（`public_tags` 待产品 / 算法确认）、T5（参数建议区间）、T7（原型内部 helper 形态，已注明）与既有环境限制（§7）。
- **结论：通过（原型阶段）**。全部红线通过、全部 DoD 通过；无阻断 / 重要未关闭项；提示级小项可按后续节奏处理，不影响原型验收。

---

## 附录 A · 审查可复现命令（最终态）

```powershell
cd pi-love

# 算法参考实现（115 tests）
python prototype/algo_ref/run_tests.py

# 原型 Node 自测（最终 457 passed / 0 failed）
cd prototype/web; node qa/selftest.js; cd ../..

# 独立检查脚本（只读）
python docs/prototype/review/checks/check_openapi.py
python docs/prototype/review/checks/check_schema.py
python docs/prototype/review/checks/dump_endpoints.py
node  docs/prototype/review/checks/check_web_mock.js
node  docs/prototype/review/checks/dump_seed_dynamics.js

# Lead 自动化验收（不写文件，避免越过审查写入范围）
python scripts/verify_prototype.py --report ""
```

## 附录 B · 关键参数最终口径（已复核）

| 项 | 最终值 | 依据 |
| --- | --- | --- |
| 置信度门控 | 短期 0.6 / 长期 0.8；长期跨 ≥2 日；单日封顶 0.05 | 计划书 6.13；`config.py:23-26` |
| 窗口 / 结算 | T-7～T-1；04:00 Asia/Shanghai；日幂等 | 计划书 6.5；`contract-notes.md:23,173`；`settlement.py` |
| 无 dynamics 默认 | presence 0.50 / opacity 1.0 / state default / computed_for_date null | openapi:2439-2458,2536；contract-notes:139；data-model:262；`check_web_mock.js` |
| 宽限期 | presence ≥ 0.60；3 天 | contract-notes:139；data-model:263；config:72-73；mock-data:27-29 |
| presence 地板 / opacity | 0.15；`opacity = 0.20 + 0.80 × presence`；地板映射 0.32（实测 1–2 天 0.33，3 天起 0.32） | 计划书 6.8；spec §10；`config.py:64-65`；长静默模拟 |
| 好友 | 置顶、presence/opacity=1、不淡化、退出推荐池；不改变匹配同意；effective 仍结算；**不可 hide/end（409 `invalid_state_transition`、state 恒 active、restore 幂等 200）** | data-model:171-175,303,425；contract-notes:456-457,472-474；openapi:951-952,977-978,1002-1003；`store.js:886-889,1005-1008` |
| block | 仅推荐池 + gate；不通知、不隐藏、不禁发、不解除、不改 consent/dynamics；`consent.frozen` 仅撤回 | contract-notes:233,463,737；data-model:315；`store.js:1040-1055` |
| outcome | `processed / skipped_no_messages / skipped_not_effective / frozen / failed` | openapi:2967-2977；data-model:335；`store.js:1101-1112` |
| 关系预期 | `open / friend_only / romance_only`；仅后两者硬；friend_only vs romance_only 冲突 | openapi:2091；schema:201；`scoring.py:92-96`；mock-data:39-41 |
| 明示倾向 | `stated_similarity ∈ [0,1]`；0 相近 / 0.5 中性 / 1 互补；`stated_preference = 1 - 2*s` | openapi:1307-1360,2117-2150；schema:214-224；`preferences.py:31-46` |
| 推荐量 / 探索 | 建议 5–12 / 0.10–0.50（API 文档写 4–12，见 T5）；冷却 7 天 | `config.py:54-58`；contract-notes:146 |
| π_u | 0.25–0.90；明示只作先验 | `config.py:45-47`；`preferences.py` |

---

*本报告仅代表独立审查者基于本机可运行证据的结论；不修改实现、不替代 Lead 的产品裁决。*

---

## 10. 最终复审（M1 / M2 已关闭）

> **触发**：Lead 2026-12-26 通知 M1 / M2 已按建议裁决并由 task-8（API/数据，`1.1.1-prototype`）、task-9（UX）落盘；要求复核最终改法并更新结论。
> **范围**：仅复核上述修订及可能引入的新问题；不改实现文件、不新建任务。**行号约定**：§10 中的行号均为**最终态**文件；§1–§9 中描述历史缺陷的行号保留审查当时的值（供审计轨迹）。
> **结论先行**：M1、M2 关闭确认；原「提示」项 T1/T2/T4/T6/T8/T9/T10 已修，T3 已登记待确认；T5/T7 保留为提示；**修复轮新引入 1 项重要级 R2（算法参考 `reason.label` 仍输出维度标签，而 API 1.1.1 已改为分类展示标签）** 与 1 项提示级 R1（原型平局次级键含系统事件）→ 详见 §10.5。**验收结论更新为：通过（原型阶段）**，R2 建议在下一阶段前对齐（不阻断红线与当前原型界面）。
> **后续更新（§11）**：R2（重要）与 R1（提示）均已由算法 / UX 修复，并经 §11 独立复核关闭；**最终结论：通过（原型阶段），无阻断、无重要级遗留，仅提示级 T3 / T5 / T7 + 环境限制**（§11.5）。

### 10.1 复核命令与结果（最终态）

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 算法 | `python prototype/algo_ref/run_tests.py` | `Ran 115 tests in 0.087s` / **OK**（task-8 未改算法，115 保持） |
| 原型 | `cd prototype/web; node qa/selftest.js` | **457 passed, 0 failed** / `ALL CHECKS PASSED`（task-7 后 454；task-9 收尾 +3） |
| OpenAPI（我的脚本） | `python docs/prototype/review/checks/check_openapi.py` | YAML OK；`paths=34`、`schemas=89`、`refs=237 unresolved=0`、`operations=39 duplicate=[]`；公开 DTO 禁出键 0；`score`/`confidence` 0；`answer` 30（问卷相关）；`info.version=1.1.1-prototype`（单独核对） |
| schema（我的脚本） | `python docs/prototype/review/checks/check_schema.py` | `tables=24 views=3 functions=8 triggers=23`；FK/触发器函数齐全；括号平衡（schema 未改） |
| Web 契约探针 | `node docs/prototype/review/checks/check_web_mock.js` | **ALL PROBES PASSED**（默认 0.50/1.0/default、block 语义、好友结算、outcome 枚举、T7、grace 0.60、opacity(0.15)=0.32、matching_preference、期望枚举） |
| 种子与管理日志 | `node docs/prototype/review/checks/dump_seed_dynamics.js` | 日志已分列「存储存在感 / 存储卡片透明度」与「卡片显示存在感 / 卡片显示透明度」；沈知夏存储 0.956→0.962 / 0.97→0.97、显示 0.920→0.962 / 0.94→0.97（与 README/ux-flow 一致） |
| Lead 验收 | `python scripts/verify_prototype.py --report ""` | **38/38**（磁盘 `verification-report.md` 于 4:52:30 重新生成为 38/38、algo 115、web 457） |
| 浏览器 | 2026-12-26 04:56 复测 Edge headless 截图 | **未验证**（环境限制）：仍报 `crashpad ... OpenProcess: 拒绝访问 (0x5)` 与 `FATAL:mojo\public\cpp\platform\platform_channel.cc:187 Check failed ... 拒绝访问 (0x5)`；无截图产出（`edge-shot.png` 未生成；见 §7） |

补充：task-9 后 `store.js` / `selftest.js` 中已无 `block also pauses`、`friends_only`、`romantic_only` 命中（`Select-String` 0 命中），selftest 457/0。

### 10.2 M1 关闭确认（好友 hide/end，方案 A）

| 交付物 | 最终态证据 |
| --- | --- |
| OpenAPI | `openapi.yaml:948-952`：hide 对好友返回 **409 `invalid_state_transition`**、`conversation_participants.state` 保持 active、不写事件；`:975-978`：end 同规则；`:1002-1003`：restore 对好友自然幂等 200；`:2486`（`ConversationState` 描述）好友恒 active；版本 `1.1.1-prototype`。 |
| 契约说明 | `contract-notes.md:456-457`（§9.1 好友不可隐藏 / 结束）、`:165-167`（§5 幂等矩阵 hide/end/restore 行）、`:322`（T9）、`:472-473`（§9.3）、`:634`（测试 19）。 |
| 数据模型 | `data-model.md:171`（friends 派生行：状态恒 active、不可 hide/end）、`:173`（状态转换：好友恒 active、409、restore 幂等）、`:175`、`:268-272`（排序 / 历史过滤：好友不进 hidden/ended）。 |
| 原型 / UX | 保持不变：`store.js:1006-1009,1018-1021`（好友 hide/end 返回错误「好友会话会一直保留，不会被隐藏或淡化」）、`views.js:992`；`ux-flow.md:47,240,251,412`、`screen-spec.md:259`。与 API 已一致。 |

结论：**M1 关闭**。方案 A 与「好友永久保留」产品意图一致；schema 无需改（服务层规则，DB 不强制）。

### 10.3 M2 关闭确认（派生行写入 / 清理 → 全部向算法对齐）

| 子项 | 最终态证据 | 结论 |
| --- | --- | --- |
| **M2-a** 重新同意不重写旧 `partial/failed/pending` 行 | `data-model.md:232-235`（规则 3–4：同 epoch 内可重试；跨 epoch 旧行保留、不重试、不重写为 `skipped`）、`:233`（`skipped` 仅新 epoch 新日期）、`:516`；`contract-notes.md:246-247`（§6.4）、`:317`（T4）、`:545`（单会话步骤）；仍与算法 `settlement.py:447-469` 行为一致（不重写）；`algorithm-spec.md:626` 未改。 | ✅ 关闭（推荐方向被采纳，少改、符合「不回溯」） |
| **M2-b** `partial/failed` 无观测、无需清理 | `data-model.md:232`（`partial/failed` 不写观测）、`:509`（观测仅来自 `extracted`）、`:516`（重试无需按 `feature_id` 清理）；`contract-notes.md:554`（§10.3）、`:743`（§15 变更）；`data-model.md:26` / `schema.sql:786-787` 的 append-only 触发器保持不变且不再冲突。 | ✅ 关闭（契约与触发器一致） |
| **M2-c** 沉默日可不落 feature 行 | `data-model.md:218`（`skipped` 为可选表示）、`:236`（规则 7：两种表示语义等价、参考实现不落行）、`:8`（修订头）；`contract-notes.md:275`（0 条 → 可不落行或可选 `skipped`）、`:475`（§9.3 好友同规则）、`:545`；`contract-notes.md:554`；`algorithm-spec.md:626` 未改。 | ✅ 关闭（A7 均按 0，表示层等价） |

结论：**M2 关闭**；A7 / L7 口径未变，`profile_observations` 仍 append-only；无 schema 变更。

### 10.4 原「提示」项闭环（T1–T10）

| # | 最终状态 | 最终态证据 |
| --- | --- | --- |
| T1 | ✅ 已修 | `prototype/web/README.md:318,342`、`docs/prototype/ux/ux-flow.md:45,308`、`screen-spec.md:47,220,354`、`views.js:833` 统一为「最低 0.32（静默 1–2 天约 0.33、3 天起 0.32）」；与长静默实测（1–2 天 0.33、3 天起 0.32）一致。 |
| T2 | ✅ 已修 | `README.md:61,69,119,323`、`ux-flow.md:68,277,318,326,327` 如实说明「沈知夏显示 0.920/0.94 低于存储基线 0.956/0.97」；`dump_seed_dynamics.js` 实测日志分列「存储存在感 / 存储卡片透明度」与「卡片显示存在感 / 卡片显示透明度」。 |
| T3 | ☑ 已登记待确认 | `README.md:449`、`ux-flow.md:458`、`screen-spec.md:414` 记录 `public_tags` 来源差异（mock values×2+interests×2+style×1 vs 算法 interests/style）；`algorithm-spec.md:1206` 仍列为未决 → 待产品 / 算法统一（非阻塞）。 |
| T4 | ✅ 已修 | `openapi.yaml:247,278,338,393` 均为 `total_questions: 11`；`public_tags.maxItems: 5`（`:2059`）。 |
| T5 | ⏳ 保留（提示） | `contract-notes.md:146` 仍写 4–12（算法 5–12；计划书 4–6）；`alpha_mid=0.06`（`config.py:28` / spec:124）仍超出计划书「0.02–0.05」；属【建议默认】范围，不影响红线 / 原型。 |
| T6 | ✅ API/UX 已统一；算法遗留 → R2 | `openapi.yaml:465,2361-2372` 与 `data-model.md:280` 改为分类展示标签（`可能的共同点` / `可能的互补点`）；`contract-notes.md:746`；`ux-flow.md:459`、`screen-spec.md:415`；mock 无需改（`mock-data.js:409`）。**算法参考未改** → R2。 |
| T7 | ☑ 保持（已注明） | `README.md:277,281,444`、`screen-spec.md:312-347,408` 已注明 `api.profileMe` 等内部 helper 形态（含 `relationship_expectation.hard`、`groups`、`readonly`、`{cards}`、`{contacts}`、`note`、`topics` 缺 `conversation_id`）；非 wire，不阻塞。 |
| T8 | ✅ 已修 | `store.js` 旧注释已删、`qa/selftest.js` 旧枚举描述已清（grep 0 命中）；selftest 457/0。 |
| T9 | ✅ 已修 | `openapi.yaml:1461`、`contract-notes.md:553,747`、`data-model.md:342` 明确服务层**必须**使用算法 `to_api_outcome`；`algorithm-spec.md:689-700` / `README.md:219-238` 映射表保留。 |
| T10 | ✅ API/数据已统一；原型 R1 残留 | `openapi.yaml:515`、`contract-notes.md:621`、`data-model.md:270` 明确「最新消息时间降序 → conversation_id」；算法 `dto.py:324-327` 已一致。**原型** `store.js:415-420` 的次级键 `lastActivityKey`（`:354-361`）仍合并 `messages + system_events`，`screen-spec.md:176` 也写「最近活动」→ R1；`ux-flow.md:459` / `screen-spec.md:415` 称「与原型 store.js 排序一致」略乐观。 |

### 10.5 修复轮引入的新问题（**均已关闭 → §11**）

> **状态**：R2（重要）与 R1（提示）均已修复，并由 §11 独立复核关闭；以下保留原问题记录供审计。最终遗留清单见 §11.4。

#### R2 ·【重要 · 已关闭 → §11.2】算法参考实现的 `reason.label` 仍是维度短标签，与 API 1.1.1 的「分类展示标签」冲突

- **API / UX（已改）**：`openapi.yaml:465,2361-2372` 定义 `label` 为**分类展示标签**（例如「可能的共同点」/「可能的互补点」，**不是**单个维度展示名）；示例 `:492,495`；`data-model.md:280`（理由快照 `label` 分类标签）；`contract-notes.md:746`；UX `mock-data.js:409`、`store.js:190,197` 本就是分类标签。
- **算法参考（未改）**：`algorithm-spec.md:965` 仍写「`label` 是单个 explainable 维度的短公开标签（不合并维度…）」；示例 `:980-982`（`label: 音乐`、`label: 成长与自我实现`、`label: 烹饪`）；`explanations.py:34,40`（`label` 来自 `dim.reason_label`）、`:61-108`；`dto.py:27,232` 的 `recommendation_detail_dto` 直接 `public_reasons(...)` 输出。即若服务层直接透传参考实现 DTO，`label` 会是「音乐」而非「可能的共同点」，与 API 1.1.1 描述不符。
- **影响**：仅公共 DTO 字段语义 / 展示文案（`label` 仍是安全短文本，无数字 / 敏感内容），不破红线、不破 JSON schema（`label: string` 均通过）；但**接口契约与参考实现相互矛盾**，且契约测试 / 前端快照若按 API 示例写会与参考实现不一致。
- **最小修复（二选一）**：
  - **A（推荐，与 API / UX 一致）**：算法 `explanations.public_reasons` 输出 `label = "可能的共同点" | "可能的互补点"`（维度短标签只保留在 `text` 模板里），更新 `algorithm-spec.md:965,971-982,1031,1079` 与 `explanations.py` 注释 / 测试；`test_dto_explanations` 断言 label 为分类标签。无需改 API / UX / 数据。
  - **B（放宽契约）**：API `openapi.yaml:465,2361-2372` 与 `data-model.md:280` 改为「`label` = 分类展示标签或维度短标签的短公开文本，由服务层统一选择」并在 contract-notes 说明映射；但 UX 固定显示分类标签时仍需映射，推荐 A。
- **Owner**：`algo-designer`（A）或 `api-architect`（B）；Lead 裁决。**严重级：重要（修复轮引入；文档 / 映射级，不阻断演示）**。

#### R1 ·【提示 · 已关闭 → §11.3】原型平局次级键是「最近活动（含系统事件）」，契约 / 算法是「最新消息时间」

- 契约 / 算法：`openapi.yaml:515`、`contract-notes.md:621`、`data-model.md:270` 写「最新消息时间降序 → `conversation_id`」；算法 `dto.py:324-327` 用 `-last_ts`（最新消息时间）。
- 原型：`store.js:415-420` 用 `lastActivity: lastActivityKey(conv)`；`lastActivityKey`（`store.js:354-361`）取 `messages` 与 `system_events` 的最大时间（含同意 / 好友 / 可见性等系统事件）；`screen-spec.md:176` 也写「最近活动降序」。
- 影响：仅当两个会话 presence 完全相等时，若其中一段有晚于最后消息的系统事件，顺序可能与契约不同；在种子基线里各会话 presence 不同，**演示名次无实际影响**。`ux-flow.md:459` / `screen-spec.md:415` 的「与原型 store.js 排序一致」措辞不精确。
- 最小修复：改 `lastActivityKey` 为「最新 eligible（或任意）消息时间，无消息视为最旧」；或把契约 / 算法文档改为「最近活动（消息或系统事件）降序」并同步 `data-model.md:270` / `contract-notes.md:621`。**Owner：UX 或 API**。

### 10.6 最终验收意见（§10 时点；后续 R2 / R1 已于 §11 关闭）

> **注**：本节为 task-8 / task-9 落盘后、R2 / R1 修复前的结论快照；**最终结论以 §9 / §11.5 为准**（R2 / R1 关闭后：无阻断、无重要级遗留）。

- **阻断：无。**
- **重要（§10 时点）：仅 R2（本次修复轮引入；算法参考 `label` vs API 1.1.1；文档 / 映射级）；已于 §11.2 关闭。** M1 / M2 均已关闭（§10.2 / §10.3）。
- **提示（§10 时点）**：R1（原型次级键含系统事件；已于 §11.3 关闭）、T3（`public_tags` 来源，已登记待产品 / 算法确认）、T5（参数建议区间 / `alpha_mid`）、T7（原型内部 helper 形态，已注明）。
- **红线：7/7 通过**（未受 M1/M2/T 项修订影响：无分数 / 无答案、同意门控、撤回冻结、淡化仅卡片 / 地板、底线优先、第三方 LLM 口径、温和话术；复核证据见 §3 与 §10.1 的 115 / 457 / 38 项，§11.1 更新为 116 / 460 / 38）。
- **DoD**：4.1–4.4 通过（§9 已按最终态更新）。环境限制同 §7（真实浏览器、PostgreSQL、真实 LLM/WS 未本机验证；OpenAPI 官方 meta-schema 未独立复现）。
- **§10 时点结论：通过（原型阶段）**。无阻断；原 2 项重要项已关闭；唯一重要级遗留 R2 已于 §11.2 按方案 A 关闭；`verification-report.md` 已于 5:00:12 更新为 38/38（§11.1 记录）；本报告追加 §11 后字节数变化，**建议 Lead 再运行一次 `scripts/verify_prototype.py`** 以更新报告中的审查文件大小并勾选「人工验证 / 限制」4 项。

---

*§10 为最终复审记录（2026-12-26）；若 R2 / R1 后续修复，可再追加一节，不需改动 §1–§9 的历史记录。*

---

## 11. R2 / R1 关闭复核（最终结论）

> **触发**：Lead 2026-12-26 通知 R2 已按方案 A 修复（algo 116 tests OK；`label` 改为分类展示标签、维度名仅在 `text`；spec / README / tests 同步），R1 已对齐（UX 会话排序次级键改为最新消息时间 → conversation_id；系统事件仅用于通讯录 / 历史 / 同意记录；selftest 460/0；文档已说明瞬时状态）。
> **范围**：复核 R2、R1 两项并更新最终结论 / 遗留清单；不改实现文件、不新建任务。**行号均为最终态**。
> **结论先行**：**R2 关闭、R1 关闭**；M1 / M2 / R2 / R1 均已闭环；**无阻断、无重要级遗留**；仅余提示级 T3 / T5 / T7 与既有环境限制（§7）；**最终验收结论：通过（原型阶段）**。

### 11.1 复核命令与结果（最终态）

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 算法 | `python prototype/algo_ref/run_tests.py` | `Ran 116 tests in 0.087s` / **OK**（R2 新增 1 个标签测试；§10 时点 115） |
| 原型 | `cd prototype/web; node qa/selftest.js` | **460 passed, 0 failed** / `ALL CHECKS PASSED`（R1 新增 3 条断言；§10 时点 457） |
| OpenAPI（我的脚本） | `python docs/prototype/review/checks/check_openapi.py` | YAML OK；34 paths / 39 ops / 89 schemas / 237 refs；公开 DTO 禁出键 0；score/confidence 0（OpenAPI 未改） |
| schema（我的脚本） | `python docs/prototype/review/checks/check_schema.py` | 24 表 / 3 视图 / 8 函数 / 23 触发器；FK / 触发器函数齐全（schema 未改） |
| Web 契约探针（已加 R1 段） | `node docs/prototype/review/checks/check_web_mock.js` | **ALL PROBES PASSED**；新增 `[9]` R1 六项断言全过（见 §11.3） |
| R2 独立运行探针 | `python` 直接调用 `tests.helpers.lin_zhou_profiles` + `explanations.public_reasons` | 3 条理由输出见 §11.2；`extra_keys: []`、`labels: [可能的共同点, 可能的共同点, 可能的互补点]`、`dimension_name_in_label: False` |
| Lead 验收 | `python scripts/verify_prototype.py --report ""` | **38/38**；磁盘 `verification-report.md` 于 **5:00:12** 重新生成：38/38、algo **116**、web **460**、审查文件 74687 bytes（为追加 §11 前的值） |
| 浏览器 | 环境同 §7（04:56 复测失败，R2/R1 修复不涉及运行环境，未重试） | 未验证（环境限制） |

### 11.2 R2 关闭确认（`RecommendationReason.label` 分类展示标签）

| 交付物 | 最终态证据 |
| --- | --- |
| 算法实现 | `explanations.py:12-13`（注释：对外 label 为分类展示标签）、`:33-38`（`REASON_LABEL_COMMON = "可能的共同点"` / `REASON_LABEL_COMPLEMENT = "可能的互补点"` / `REASON_LABELS` 映射）、`:47-49`（`dimension_key` / `dimension_label` 仅内部、不进公开 DTO）、`:54-61`（`Reason.label` 属性由 `type` 映射）、`:66-69`（`to_public()` 只输出 `{type,label,text}`）、`:103,121,137,152-160`（维度短名只出现在 `text` 模板）、`:254`（标注 label 由 type 映射）。 |
| 算法 DTO | `dto.py:27,232` 直接复用 `public_reasons`，无需额外映射；`114 tests → 116`。 |
| 算法 spec / README | `algorithm-spec.md:9`（v1.1 修订 ⑧）、`:967`（label 分类展示标签、**非维度名**）、`:971`（内部保留 `dimension_key`/`dimension_label`，`to_public()` 输出三字段）、`:984`（校验说明）、`:986-988`（示例：label 为分类标签 + text 含维度短名）、`:1037-1043`（详情 DTO 口径与固定样例）、`:1093`（测试断言口径）、`:1216`（R2 收口说明）、`:1268`（116 tests）、`:1274`（测试映射）；`prototype/algo_ref/README.md:56,121,201,215,262` 同步。 |
| 测试 | `tests/test_dto_explanations.py:101-106`（label 与 type 对应、无数字、安全）、`:114-118`（样例 label 期望 + 维度名只在 text）、`:127-149`（`test_public_reason_label_is_classification_not_dimension`：内部 `dimension_key`/`dimension_label` 存在且不进公开 dict；label ≠ 维度名；三标签序列）；`TestRecommendationDTO`（`:215-225`）与 `test_redlines` 全绿；**116 OK**。 |
| 独立运行结果 | `public_reasons("lin","zhou", ...)` → `[{"type":"common","label":"可能的共同点","text":"你们都喜欢音乐，可以从这里聊起。"}, {"type":"common","label":"可能的共同点","text":"你们都很看重成长与自我实现，这一点上应该很容易聊到一起。"}, {"type":"complement","label":"可能的互补点","text":"TA 对烹饪更感兴趣一些，而你还不太了解，也许能带来一点新鲜感。"}]`；`extra_keys: []`；`labels: [可能的共同点, 可能的共同点, 可能的互补点]`；`dimension_name_in_label: False`。 |
| 与 API / UX 对齐 | `openapi.yaml:465,2361-2372,492,495`；`data-model.md:280`；`contract-notes.md:746`；`mock-data.js:409`、`store.js:190,197`——四方一致（分类展示标签）；不再有维度名进入 `label`。 |

**结论：R2 关闭。** 公共字段只输出 `{type,label,text}`，无内部字段泄露；`label` 无数字、无敏感内容；不破坏任何红线 / schema / 原型。

### 11.3 R1 关闭确认（会话列表平局 = 最新消息时间，仅 messages）

| 交付物 | 最终态证据 |
| --- | --- |
| 原型实现 | `store.js:363-373` 新增 `lastMessageTimeKey(conv)`：只取 `messages` 的最大 `dayOfTime`，无消息返回 `null`；注释说明 `lastActivityKey` 仍用于通讯录 / 历史恢复 / 我的页同意记录。`:415-426` 的 `listChats` 项带 `lastMessageTime`；`:428-440` 排序：pinned → presence 降序 → **lastMessageTime 降序（null 视为最旧）→ convId 升序**；`:354-361` 的 `lastActivityKey` 保留（消息 + 系统事件 + created_day）；`:475,488` 仍用于通讯录 / 历史排序；`:1466` 导出 `lastMessageTimeKey`。 |
| 自测 | `qa/selftest.js:846-863` 新增 R1 断言：等 presence 时有消息的顾青柠排在无消息陆澈 / 白露前；无消息按 convId（u_d < u_k）；白露发 day-0 消息后排前；陆澈 day-0 系统事件**不抬升**；`lastMessageTimeKey` 对空会话为 `null`、排除系统事件，`lastActivityKey` 仍非空；**460 passed / 0 failed**。 |
| 文档 | `README.md:219`（会话列表排序口径）、`:387`（R1 说明）、`:426`（R1 复审处理记录）、`:442`（R1 已对齐）、`:458`（完成记录）；`ux-flow.md:281`（排序规则 + `lastActivityKey` 用途）、`:461`（R1 已对齐）；`screen-spec.md:176`（会话列表排序）、`:200`（通讯录用 `lastActivityKey`，非 T10 契约）、`:204`（「我的」同意记录用 `lastActivityKey`）、`:401`（自测 460 项含 R1 断言）、`:415`（T6 / M1 / T10 / R1 已对齐）；均说明「刚打开、尚未发首条消息的新会话排在所有有消息会话之后，发出首条消息后按消息时间参与平局」的瞬时状态。 |
| 与 API / 算法对齐 | `openapi.yaml:515`、`contract-notes.md:621`、`data-model.md:270` 均为「平局 = 最新消息时间降序 → conversation_id」；算法 `dto.py:324-327` 用 `-last_ts`（最新消息时间）。四方一致。 |
| 独立运行探针（`check_web_mock.js` 新增 `[9]`） | 6/6 通过：① 等 presence 下，有消息的顾青柠 < 无消息陆澈 < 无消息白露；② 白露发 day-0 消息、陆澈产生 day-0 系统事件后，顺序为 白露 < 顾青柠 < 陆澈（系统事件未抬升空会话）；③ `lastMessageTimeKey(空会话) === null`；④ `lastMessageTimeKey !== lastActivityKey`（系统事件被排除）；⑤ 白露消息时间 > 顾青柠种子消息时间；⑥ `api.conversationList` 与 `listChats` 顺序一致。 |
| API 重跑 | 34/39/89/237 不变；公开 DTO 禁出键 0（未受 R1 影响）。 |

**结论：R1 关闭。** 会话列表平局与契约 / 算法一致；`lastActivityKey` 仅用于通讯录 / 历史 / 我的同意记录，且 `screen-spec.md:200,204` 已注明不属 T10 会话契约；文档已说明新会话无消息时的瞬时排序；自测 460/0。

### 11.4 最终遗留清单（R1 / R2 关闭后）

| 级别 | 数量 | 内容 |
| --- | --- | --- |
| 阻断 | 0 | — |
| 重要 | 0 | M1、M2、R2 全部关闭（§10.2 / §10.3 / §11.2） |
| 提示 | 3 | **T3** `public_tags` 来源（mock values×2+interests×2+style×1 vs 算法 interests/style；已登记待产品 / 算法确认，`README.md:449`、`ux-flow.md:458`、`screen-spec.md:414`）；**T5** 参数建议区间（`contract-notes.md:146` 4–12 vs 算法 5–12 vs 计划书 4–6；`alpha_mid=0.06` vs 计划书 0.02–0.05，属【建议默认】）；**T7** 原型内部 helper 形态（已注明、非 wire，可选改名 `hard_constraint`）。 |
| 环境限制 | — | 真实浏览器视觉 / 触屏、真实 PostgreSQL 执行、真实 LLM / WS、官方 OAS meta-schema 独立复现均未在本机完成（§7）；Edge headless 04:56 复测仍失败（mojo/platform_channel 拒绝访问）。 |

> 说明：R1 / R2 关闭后，原「修复轮引入的重要 / 提示」已清零；以上 3 项提示均不涉及红线、默认值、DTO 字段契约或演示路径，**不阻塞验收**。

### 11.5 最终验收意见（更新）

- **阻断：无；重要：无。** M1 / M2 / R2 / R1 全部关闭。
- **红线：7/7 通过**（无分数 / 无答案、同意门控、撤回冻结且不删派生、淡化仅卡片且有地板、底线优先、第三方 LLM 口径、温和话术）——复核证据：algo **116**、web **460**、OpenAPI 34/39/89/237、Lead 38/38；本轮 R2 / R1 修订未触及红线逻辑。
- **DoD**：4.1–4.4 全部通过（`verification-report.md` 5:00:12：38/38、algo 116、web 460）。
- **剩余**：仅提示级 T3 / T5 / T7 与既有环境限制（§7）。
- **最终结论：通过（原型阶段）**。无阻断、无重要级遗留；R2 按方案 A、R1 按「最新消息时间」对齐均已独立复核关闭；R2 / R1 未改变红线、默认值、原型界面与既有演示路径。`verification-report.md` 当前记录的审查文件大小（74687 bytes）为追加 §11 前的值，**建议 Lead 最后再运行一次 `scripts/verify_prototype.py`** 刷新并勾选「人工验证 / 限制」4 项。

---

*§11 为 R2 / R1 的最终复核记录（2026-12-26）；本报告自 §11.5 起为最终验收结论。*
