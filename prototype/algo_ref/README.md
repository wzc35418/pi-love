# pi-love 算法参考实现（`prototype/algo_ref/`）

> ⚠️ **这是参考实现（reference implementation），不是生产代码。**
> 它只使用 Python 标准库、**不联网、不调用任何 LLM / embedding API、不接数据库**，
> 用来把 `docs/开发计划书-v1.md` 第 6 节与 `docs/prototype/algorithm/algorithm-spec.md`
> 落成可执行、可单测、可演示的纯函数与小类，供后续迁移到 `server/app/algo/` 时当基线。
>
> 生产实现仍需要：Postgres 持久化 + advisory lock + 事务隔离、真实 LLM 适配层与密钥管理、
> APScheduler 每日任务、真实消息/同意表、审计与监控、多实例部署等（见计划书第 3～7 节）。

依据：`软件设想-整理-v2.md`（下称 v2）、`docs/开发计划书-v1.md`（第 2.4、6、7、8 节）、
`docs/prototype/AUTOMATION.md` 第 3 节红线、以及本机/团队已确认口径：
**48 小时 × 2 人 + AI；允许第三方 LLM；撤回匹配同意只停止更新（不删已有派生、不回溯）；
淡化作用于会话列表卡片**。

对应的完整规格：`../../docs/prototype/algorithm/algorithm-spec.md`。

---

## 1. 环境与运行

- 本机验证环境：**Python 3.12.10**（Windows / PowerShell），**没有安装 pytest**，因此全部测试用标准库 `unittest` 编写。
- 依赖：**仅标准库**（`dataclasses`、`datetime`、`math`、`json`、`unittest` 等），不需要 `pip install`。
- 不需要网络 / API key / 环境变量。

### 推荐命令（任选其一，均已验证通过）

在**仓库根目录**（`pi-love/`）执行：

```powershell
# 方式一：直接用脚本入口（最省事，跨工作目录可用）
python prototype/algo_ref/run_tests.py -v
python prototype/algo_ref/run_tests.py          # 简略输出

# 方式二：从仓库根目录用 unittest（-t 指定顶层目录）
python -m unittest discover -s prototype/algo_ref/tests -t prototype/algo_ref -v

# 方式三：与 Lead 的验证命令等价（PowerShell 写法）
$env:PYTHONPATH = "prototype/algo_ref"
python -m unittest discover -s prototype/algo_ref/tests -p "test*.py" -v
```

或进入 `prototype/algo_ref/` 目录：

```powershell
cd prototype/algo_ref
python -m unittest discover -s tests -t . -v
```

### 本次验证记录（本机 Windows / Python 3.12.10）

```text
$ python prototype/algo_ref/run_tests.py
....................................................................................................................
----------------------------------------------------------------------
Ran 116 tests in 0.086s

OK
```

- 测试文件：`tests/test_questions_profile.py`、`tests/test_extraction.py`、`tests/test_settlement.py`、
  `tests/test_scoring.py`、`tests/test_preferences_ranking.py`、`tests/test_dynamics.py`、
  `tests/test_dto_explanations.py`、`tests/test_redlines.py`（红线集成）。
- 若只跑某一个文件（在 `prototype/algo_ref/` 下）：
  `python -m unittest tests.test_settlement -v`。

> 注意：本机 `python` 与 `py` 均可用（3.12.10），`python3` 命令不可用；`pytest` 未安装，因此测试全部基于标准库 `unittest`。
> 若在 PowerShell 中看到中文输出为乱码，设置 `$env:PYTHONIOENCODING="utf-8"` 即可，不影响测试结果。

---

## 2. 目录结构

```text
prototype/algo_ref/
├── README.md                     # 本文件
├── run_tests.py                  # 标准库测试入口（任意 cwd 可运行）
├── pi_love_algo/                 # 参考实现包（纯函数 / 小类，无网络、无 IO、无时钟依赖）
│   ├── __init__.py
│   ├── config.py                 # 可配置参数（全部为建议默认值）
│   ├── dimensions.py             # 维度注册表 + 自检
│   ├── questions.py              # 首轮 11 题与计分映射、初始画像
│   ├── profile.py                # 画像 / 置信度聚合 / 阈值门控 / 长期·短期更新
│   ├── extraction.py             # LLM 抽取 JSON Schema、严格校验、重试包装（不联网）
│   ├── consent.py                # 按对话同意 / 撤回 / effective_since
│   ├── daily_signals.py          # 日行为分 A_d、对话质量分 L_d、recency
│   ├── settlement.py             # 7 天滑动窗口结算引擎（内存版）
│   ├── scoring.py                # gate + 契合 C + 互补 K + 合成 S
│   ├── preferences.py            # π_u、探索比例、推荐量
│   ├── ranking.py                # 推荐排序 / 探索名额 / 冷却 / 候选池排除
│   ├── dynamics.py               # presence / opacity / 宽限期 / 地板 / 冻结 / 重新互动
│   ├── explanations.py           # 推荐理由模板（共同点 / 可能的互补点）
│   ├── topics.py                 # 开场话题模板（2～3 个）
│   ├── dto.py                    # 对外 DTO 构建与「无分数 / 无答案」自检
│   └── text_safety.py            # 对外文案安全过滤（数字 / 敏感词 / 断言性用语）
├── fixtures/                     # 固定样例（JSON）
│   ├── answers_lin.json
│   ├── answers_zhou.json
│   ├── extraction_2026-01-05.json
│   └── extraction_invalid_evidence.json
└── tests/                        # unittest（无 pytest 依赖）
```

---

## 3. 模块 ↔ 规格 ↔ 测试对照

| 模块 | Spec 章节 | 主要测试 | 说明 |
| --- | --- | --- | --- |
| `dimensions.py` | §3 维度注册表 | `test_questions_profile.TestRegistryAndQuestionnaire` | 41 个维度；自检 values 不入互补、state 不计分 |
| `questions.py` | §4 首轮问题与计分 | `test_questions_profile.TestQuestionScoring`、`TestProfileUpdates` | 11 题，可跳过；开放题不计分 |
| `profile.py` | §5 画像与置信度 | `test_questions_profile.TestConfidenceGating`、`TestProfileUpdates` | 0.6 / 0.8 / 跨 ≥2 日 / ±0.05 / 半衰期 3 天 |
| `extraction.py` | §6 LLM 结构化抽取 | `test_extraction.TestExtractionSchema`、`TestRetry` | 严格校验；整次非法重试 1 次后丢弃 |
| `consent.py` | §7.2 同意门控 | `test_settlement.TestConsentGate`、`TestRevocation` | 双方 granted；`effective_since = max(granted_at)` |
| `daily_signals.py` | §7.3 日行为 / L_d | `test_settlement.TestWindowAndSilence` | 只接收消息元数据（无正文） |
| `settlement.py` | §7 每日结算 / §7.10 API Outcome 映射 | `test_settlement.*`（含 `TestApiOutcomeMapping`）、`test_redlines` | 幂等、窗口边界、沉默日、撤回冻结、重试；`to_api_outcome` / `to_api_result` / `to_api_outcome_totals` |
| `scoring.py` | §8 三层评分 | `test_scoring.*` | gate 一票否决；价值观冲突不可被互补抵消 |
| `preferences.py` | §9 π_u 与配额 | `test_preferences_ranking.TestPiU`、`TestExploreAndBudget` | 明示倾向只作先验；探索 0.5→0.1 |
| `ranking.py` | §9.4 排序与探索 | `test_preferences_ranking.TestRanking` | 冷却、可见性排除、探索穿插 |
| `dynamics.py` | §10 presence/opacity | `test_dynamics.TestPresenceFormula`、`TestDynamicsBuildAndView` | 地板、宽限期、重新互动、冻结、好友 |
| `explanations.py` | §11.1 推荐理由 | `test_dto_explanations.TestReasons` | 1～2 共同点 + 0～1 互补点；`label` 为分类展示标签「可能的共同点」/「可能的互补点」，维度短名只在 `text`；无数字 |
| `topics.py` | §11.2 开场话题 | `test_dto_explanations.TestTopics` | 2～3 个；共享兴趣优先；敏感词过滤 |
| `dto.py` | §12 对外 DTO 无分数 | `test_dto_explanations.*`、`test_dynamics.TestConversationListDTO`、`test_redlines` | key 黑名单自检；对齐 api-architect 冻结契约 |
| `text_safety.py` | §11.3 文案安全 | `test_dto_explanations.TestPublicSummary`、`TestSanitizer` | 禁止数字、分数、敏感词、定性断言 |

---

## 4. 最小使用示例

```python
from datetime import date, datetime
from pi_love_algo.questions import build_initial_profile
from pi_love_algo.settlement import SettlementEngine, ConversationSnapshot
from pi_love_algo.ranking import build_recommendation_plan
from pi_love_algo.dto import recommendation_list_dto, PublicUser
from pi_love_algo.scoring import GateContext

day = date(2026, 1, 1)
lin, _ = build_initial_profile("lin", {...}, day=day)
zhou, _ = build_initial_profile("zhou", {...}, day=day)
profiles = {"lin": lin, "zhou": zhou}

# 1) 推荐（lin -> zhou）
plan = build_recommendation_plan("lin", ["zhou"], profiles, GateContext(), today=date(2026, 1, 10))
dto = recommendation_list_dto(plan, profiles, {"zhou": PublicUser("小周", "avatar://zhou")})
# dto 只有 candidate_id / display_name / avatar_url / profile_summary{public_tags, public_line}

# 2) 会话结算（需要双方有效同意；conversation_snapshot 的构造 / 消息 / 抽取样例见 tests/helpers.py）
engine = SettlementEngine(profiles=profiles)
result = engine.settle_day(date(2026, 1, 10), [conversation_snapshot], now=datetime(2026, 1, 10, 4, 0))
print(result.conversations[0].status, engine.dynamics["c1"].presence, engine.dynamics["c1"].opacity)
```

> 上面是示意片段（`lin_zhou_profiles()` / `extraction()` / `make_messages()` 等辅助函数见 `tests/helpers.py`）；
> 可直接运行的完整版本是 `tests/test_redlines.py::TestFullFlowRedlines`。

完整端到端样例见 `tests/test_redlines.py::TestFullFlowRedlines`。

---

## 5. 关键假设

1. **时间是 naive datetime**（参考实现不做时区转换）。结算日 `T` 的窗口是 `T-7 ～ T-1`（7 个完整自然日，不含当天）；`now` 为结算执行时刻（默认 `T 04:00`）。
2. **画像维度值统一归一化到 `[0,1]`**；注册表原始范围可为 `[-1,1]`（如 `state.valence`），校验时按维度范围检查原始值，再归一化存储。兴趣/爱好用「每个标签一个维度」表达多选：选中 `1.0`（置信 0.70）、未选 `0.0`（0.45），未答=缺失。**问卷口径对齐 API/DB**：Likert 题（Q01/Q02/Q08）为 1–7（`likert_value`，计分 `(x-1)/6`）；滑杆题（Q03/Q04/Q05/Q09/Q10）为 0–1（`slider_value`）。
3. **问卷答案直接进入初始长期画像**（自述不受 LLM 阈值门控）；LLM 抽取才走 `0.6 / 0.8 / 跨 ≥2 日` 门控。
4. **抽取校验是严格整次校验**：任一字段/语义错误都使该次输出整体无效；`extract_with_retry` 只重试一次；仍失败则不写入任何派生，行为信号照常计算。失败/缺失的日特征在下一次结算若拿到合法抽取可补齐（不覆盖已成功特征）。
5. **每次结算都以当前 7 天窗口为准更新一次画像**：短期用窗口内高置信度 state 观测做半衰期加权；长期用窗口内符合条件（c≥0.8 且跨 ≥2 个独立日期）的 long 层观测做一次 EWMA（从 `0.5` 中性与 0 置信开始，若无旧值）。证据滑出窗口后不再计入。同一天重复触发幂等，不会二次更新。
6. **未进入匹配（没有有效同意 / 从未结算）的会话**：不做抽取、不做画像更新、不参与动态匹配；会话列表卡片用中性存在感 `0.5`、透明度 `1.0`（`dynamics.state=default`），仍有普通聊天，不会被淡化。
7. **好友不改变匹配同意与结算**：好友关系（`friend_links`）只影响会话卡片展示（置顶、`presence=1.0`、`opacity=1.0`、`dynamics.state=friend`，不参与 presence 公式）与推荐池排除（`GateContext.friends`）。只要双方 `effective` 同意，**好友会话仍参与抽取/结算**（画像、短期状态、动态计算）；好友但未有效同意则 `skipped_no_consent`，撤回则 `skipped_revoked` 冻结，**不新增 `skipped_friend`**。`ConversationSnapshot.is_friend` 只作说明字段，不参与任何 consent / skip 判断。
8. **撤回**：`dynamics` 只做 `is_frozen=True`、`frozen_at=now` 标记，`presence/opacity/order_key/a7/l7` 全部保持最后一次结果；已有 `features` / `profile` 不删不改；重新同意后 `effective_since = max(新 granted_at)` 前移，撤回期间消息永不补算。`consent.frozen` 只由撤回触发（`dyn.is_frozen` 或撤回）；未同意、block、好友关系都不置 frozen。
9. **`Message` 只含元数据**（id、会话、发送者、时间、`char_len`、`is_question`），不含正文；`DailyFeature` / `DimensionObservation` 不保存原文。chat 模块负责把「是否提问」等轻量标记算出后传入。
10. **`display_name` / `avatar_url` / `last_message` / `friend_state` / `friend_request_id`** 由 API 层填充；`dto.py` 只负责算法相关的 `profile_summary`、`reasons`、`consent`、`dynamics`、`pinned`、`is_friend`。会话列表 DTO 结构对齐 `docs/prototype/api/openapi.yaml` 冻结版。
11. **默认基线（API v1.1 口径，锁定）**：无 `dynamics` 行（未同意 / 未结算）显示 `presence=0.50`、`opacity=1.0`、`state="default"`（`config.unconsented_presence=0.50`），不淡化；宽限期（行存在时）`presence ≥ 0.60`（`config.grace_presence=0.60`）；不把默认基线改为 1.0。
12. **关系预期与明示倾向**：关系预期枚举使用 API/DB 命名 `open / friend_only / romance_only`（`open`=顺其自然、只作参考、永不硬冲突；`friend_only` vs `romance_only` 为硬冲突；未知模式按 `open` 处理）。`matching_preference.stated_similarity`（0=更想认识相近的人，0.5=中性，1=更想认识互补的人）映射为内部 `stated_preference = 1 - 2 * stated_similarity`（+1=相近、-1=互补），只作 `π_u` 先验 / 探索参考；不进入画像维度、不作为硬门控、不向他人展示、不进理由 / 会话卡片。

---

## 6. 简化项（与生产 / 计划书 6 节的差异）

| 计划书 / 生产要求 | 参考实现的简化 | 影响 / 说明 |
| --- | --- | --- |
| Postgres advisory lock + 事务隔离 + 任务表 | 内存 `SettlementEngine`，按 `day` 幂等（重复触发返回既有 `DayResult`） | 语义已用测试覆盖；落库由 API/数据层实现 |
| LLM 真实调用、按新增消息批量抽取 | 不联网；`extract_with_retry(call_fn, ...)` 由调用方注入固定 fixture / stub | schema 校验、重试、降级与真实调用解耦 |
| 增量抽取：已处理消息不重复送模型 | 以 `(conversation_id, feature_date)` 唯一键表示「一天只处理一次」；同一天内不追踪消息级增量 | 日粒度足够覆盖 7 天滑窗与幂等；消息级水位线留给生产 |
| 分族 embedding / pgvector 召回 | 不做；MVP 用户量小，全量两两计算 | 与计划书 48h 取舍一致 |
| 问题树分支 / 聚类 / 自动生长 / 版本迁移 | 首轮 11 题静态；Q11 开放题不计分 | 与 48h Demo-P0 一致；`version` 字段已留 |
| `π_u` 行为学习、`g_d` 学习、排序学习、A/B | 只提供 `compute_pi_u` 与 `PreferenceEvidence` 纯函数；48h 不启用在线学习（`effective_sessions` 由调用方传入） | 与计划书 6.11 阶段计划一致 |
| 曝光记录、特征快照、MMR 多样性、疲劳模型 | 只做 ε 名额探索 + 曝光冷却 + 候选池排除；`exposure_counts` / `last_exposed_day` 由调用方传入 | 与 48h 范围一致 |
| 已有会话排序带静态 S 小权重先验 | **未启用**：`dynamics.order_key = presence`；静态 S 只用于推荐列表 | 计划书 6.6.4 的「先验」列为 P1；避免 S 不对称与数值外泄 |
| 关系预期 / 底线 / 屏蔽 / 举报 / 严重冲突信号推导 | 由调用方构造 `GateContext` 传入；参考实现不解析举报文本或自动产生安全事件 | 安全流程独立于抽取（计划书 6.10） |
| 真实回复率 / 回复延迟中位数 / 连续天数 | `A_d` 用相邻消息交替率近似回复率；连续天数不进日分；`is_question` 由调用方提供 | 全部是普通统计，可替换为更细的行为模块 |
| 时区 / 04:00 定时任务 / 时间旅行 | 纯日期参数；`now` 由调用方传入 | 便于测试与管理员时间旅行回放 |
| 生产审计 / 监控 / 限频 / 异常检测 | 只返回 `DayResult.counts`、`features`、`settled` 等内存结构 | P1/P2 |
| profile_observations 逐条 append-only 落库 | 画像只在内存 `ProfileState` 中聚合；`DimensionObservation` 作为临时证据对象存在 | 数据表由 `data-model`/`schema.sql` 定义；生产写入由结算任务完成 |
| 灰度 / 配置表 / 版本回放 | `AlgoConfig` 不可变 dataclass，可 `with_overrides` | 生产应落配置表 + `feature_version` / `model_version` |

---

## 7. 与 data-model / API 契约的对齐与差异

已对齐（与 `api-architect` 确认并以其冻结版为准，含 v1.1.0-prototype / task-5、task-6 与 v1.1.1-prototype / task-8 的 R2）：

- 维度：`family` ∈ values / traits / interests / style / state；`layer` ∈ long / short（兴趣、风格属 long 层但 EWMA alpha 更快）。
- `user_profiles.long_term / short_term` 每条：`{value, confidence, n_obs, updated_at}`；`short_term` 额外 `half_life_days`；`summary` 含 `coverage / mean_confidence / public_tags / public_line`（`profile_confidence` 为内部量，不对外）。
- 抽取：`subject_user_id` 必填；`kind` 枚举；证据 ID 必须属于本次输入；`feature_date` + `conversation_id` 唯一；`extraction` 不存原文。
- 同意：`effective = 双方 granted`；`effective_since = max(granted_at)`；撤回即冻结；重新同意只处理新消息。
- 动态：`presence`、`opacity`、`order_key = presence`、`a7`、`l7`、`is_frozen`、`frozen_at`、`window T-7..T-1`、`computed_for_date`。
- **默认基线**：无 `dynamics` 行（未同意 / 未结算 / 未进入匹配）→ `presence=0.50, opacity=1.0, state=default`；宽限期由算法保证 `presence ≥ 0.60`；`consent.frozen` 仅由撤回触发（block / 好友 / 未同意不置 frozen）。
- **关系预期**：`open / friend_only / romance_only`（对齐 `user_expectations.mode` / `relationship_expectation.mode`）；`open` 只作参考、永不硬冲突；`friend_only` vs `romance_only` 进入底线 gate 硬冲突；参考实现 `scoring.EXPECTATION_OPEN / EXPECTATION_FRIEND_ONLY / EXPECTATION_ROMANCE_ONLY`，`GateContext.expectations` 使用相同枚举；未知模式按 `open` 处理。
- **好友**：不改变匹配同意；effective 好友仍参与抽取/结算（画像、短期状态），未同意 skip、撤回冻结，不新增 `skipped_friend`；卡片置顶、`presence=opacity=1.0`、`state=friend`，退出推荐池。
- **明示相近/互补倾向**：`matching_preference.stated_similarity` ∈ [0,1]（0=更想相近、0.5=中性默认、1=更想互补）；`preferences.stated_preference_from_similarity` 映射为内部 `stated_preference = 1 - 2 * stated_similarity`（+1=相近、-1=互补）；`compute_pi_u_from_similarity` 与 `ranking.build_recommendation_plan(stated_similarity=...)` 已提供（`stated_similarity` 优先于 `stated_preference`）；只作 π_u 先验，不入画像维度 / 不作硬门控 / 不暴露给他人 / 不进理由与会话卡片。
- **问卷题型**：`likert` 为 1–7（`likert_value`，计分 `(x-1)/6`；Q01/Q02/Q08），`slider` 为 0–1（`slider_value`；Q03/Q04/Q05/Q09/Q10），多选 `selected_option_keys`（Q06/Q07），`open_text`（Q11）。
- 对外 DTO（`openapi.yaml`）：
  - 推荐 item `{candidate_id, display_name, avatar_url, profile_summary:{public_tags, public_line}}`；
  - 详情 item 加 `reasons:[{type,label,text}]`（对齐 API 1.1.1 / UX R2：`label` 为**分类展示标签**，`common → 可能的共同点`、`complement → 可能的互补点`，不是维度名；维度短名只保留在 `text` 模板句中；48h 不返回 `dimension_key` / `dimension_label` 等字段）；
  - 会话 item `{conversation_id, peer:{id,display_name,avatar_url}, state, friend_state, friend_request_id, consent:{conversation_id,my_status,peer_status,effective,effective_since,frozen}, dynamics:{presence,opacity,state,computed_for_date}, pinned, is_friend, last_message}`；
  - 对外不出现 `score`、`answer`、`confidence`、`order_key`、`rank_key`、`a7`、`l7`、维度取值、问卷答案。

### 7.1 与 API `SettlementConversationOutcome` 的映射

**内部模型不重命名**：`ConversationSettlement.status` 仍为 `settled / skipped_no_consent / skipped_revoked`；**API 持久化 / 响应只写 canonical enum** `processed / skipped_no_messages / skipped_not_effective / frozen / failed`（`openapi.yaml` 的 `SettlementConversationOutcome`）。参考实现提供 helper（`settlement.py`），映射由 `tests/test_settlement.py::TestApiOutcomeMapping` 锁定：

| 内部 `ConversationSettlement` | API `outcome` | 条件 / 说明 |
| --- | --- | --- |
| `status="skipped_no_consent"` | `skipped_not_effective` | 无 / 单方 / 未到生效时间；不抽取、不建 feature、不改画像 |
| `status="skipped_revoked"` 且有 `dynamics` 行 | `frozen` | 已冻结在最后一次结果；`dynamics_frozen=true`、`dynamics_updated=false` |
| `status="skipped_revoked"` 且无 `dynamics` 行 | `skipped_not_effective` | 从未结算、没有可冻结结果；内部状态不回写（对齐 contract-notes「有行→frozen；无行→skipped_not_effective」） |
| `failed=True` / `status="failed"` | `failed` | 生产 adapter 捕获单会话处理异常 / 写库失败时置位；不影响其他会话（run 级 `partial`） |
| `status="settled"`：窗口内尝试抽取但全部失败（`extraction_attempted_days>0`、`extraction_succeeded_days==0`、`observations_in_window==0`） | `failed` | 行为信号仍已计算；日特征 `failed/partial`；下次可重试补齐；run 级可 `partial` |
| `status="settled"`：`eligible_message_count==0` 且 `features_in_window==0` | `skipped_no_messages` | 窗口内无合格消息、无可用行为 / 抽取；参考实现仍按静默 / 宽限期重算动态，`to_api_result.dynamics_updated=true` |
| `status="settled"` 其余（有合格消息 / 有可用行为或旧派生参与；含部分抽取失败、未尝试抽取的 `partial`） | `processed` | 部分失败细节在 `extraction_failed_days` 与日特征状态；run 级 `partial` 由任务层决定 |
| 未知内部 `status` | 抛 `ValueError` | 不静默映射 |

- **`partial` 不是会话 outcome**：`SettlementConversationOutcome` 没有 `partial`；`partial` 属于 `job_runs.status` 与日特征 `conversation_daily_features.status`（`extracted / partial / failed`，API 另有 `pending / skipped`）。
- **`to_api_outcome(settlement)`**：返回上表 canonical enum 字符串。
- **`to_api_result(settlement)`**：字段对齐 openapi `SettlementConversationResult`：`conversation_id`、`consent_effective`（=`status=="settled"`）、`outcome`、`message_count`（=`eligible_message_count`）、`observations_written`（=`observations_in_window`）、`dynamics_updated`（=`status=="settled" and not failed`）、`dynamics_frozen`（=`dynamics is not None and dynamics.is_frozen`）、`note`（空串 → `null`）。
- **`to_api_outcome_totals(settlements)`**：`conversations_total / processed / skipped / frozen / failed`；`skipped = skipped_no_messages + skipped_not_effective`。
- **好友**：好友且 effective → 正常 `processed / skipped_no_messages`；未同意 → `skipped_not_effective`；撤回 → `frozen`（有 dynamics 行）或 `skipped_not_effective`（无行）；**无 `skipped_friend`**。
- 新增内部字段（不重命名旧字段）：`eligible_message_count`、`extraction_attempted_days`、`extraction_succeeded_days`、`failed`；仅在 `settled` 时由 `eligible` 与窗口 features 计算。

与 `data-model` 的差异（已知 / 有意）：

1. 参考实现不建 `profile_observations` 表，只在内存 `ProfileState` 与 `DailyFeature.observations` 中持有证据；`observations` 的 append-only、`active=false` 影子缓存、`feature_id` 外键由生产落库实现。
2. `DailyFeature` 是 `conversation_daily_features` 的算法侧投影：`behavior` / `behavior_score` / `quality_score` / `extraction`（结构化） / `status`（extracted / partial / failed；参考实现不会持久化 `pending` / `skipped`）。
3. `Dynamics` 是 `conversation_dynamics` 的算法侧投影；参考实现不写 `order_key` 之外的排序先验（且 `order_key = presence`）。
4. `consent.effective_since` 在未生效 / 已撤回时为 `null`；`dynamics.computed_for_date` 在 `state=default` 时为 `null`（与 openapi 示例一致）。
5. 参考实现不为 `friend_state` / `friend_request_id` / `last_message` 生成业务值，默认 `none` / `null` / `null`，由 API 层覆盖。
6. 参考实现把关系预期、底线、屏蔽/举报、严重冲突作为 `GateContext` 输入，不放入 `dimension_defs` 评分维度；`family` 枚举保持五类。

---

## 8. 未决点（不阻塞，均用建议默认）

- 结算时刻 04:00 与窗口口径（是否含当天）最终确认；上线前按计划书 8.2 第 4 项定稿。
- 推荐列表「基本画像摘要」最终形态（3～5 个公开标签 + 一句自述）与标签文案；`public_tags` 目前只从兴趣与风格维度取，标签取自维度注册表的 `tag_high/tag_low`。
- 价值观维度是否允许进入推荐理由：参考实现把低敏感价值观（家庭、成长、自由、安全、利他、成就、审美、秩序）设为 `explainable=true` 并使用中性标签，`values.meaning`（人生意义/信仰）保持 `false`；若产品要求「所有价值观都不出现在理由里」，把 `values.*` 的 `explainable` 改为 `false` 即可，评分与门控不变。
- `π_u` / `g_d` 行为学习（P2 才启）；`effective_sessions` 的统计口径需与数据层对齐。
- 曝光冷却天数（默认 7）、探索插位公式、推荐量公式是建议默认，可调。
- 撤回后是否另行「删除 / 隔离」派生、原始消息保留期属 v2 第 9 节保留提案，不在本轮实现。
- 迟到消息：已结算日期的日特征与结果不再改写（幂等），迟到消息不会补进已结算日期；是否需要重算策略另行确认。

> 已收口（不再列为未决）：关系预期枚举（`open / friend_only / romance_only`）、好友会话结算口径（不改变匹配同意；effective 好友仍参与抽取/结算，未同意 skip，不新增 `skipped_friend`）、`matching_preference.stated_similarity` 字段名与映射、Likert 1–7 / slider 0–1 题型口径、无 dynamics 默认 `presence=0.50, opacity=1.0, state=default` 与宽限期 `presence ≥ 0.60`、`consent.frozen` 仅撤回触发、内部结算状态 → API `SettlementConversationOutcome` 映射（`to_api_outcome` / `to_api_result` / `to_api_outcome_totals`，见 README §7.1 / spec §7.10）、task-8 R2 推荐理由 `label` 取分类展示标签「可能的共同点」/「可能的互补点」（维度短名只在 `text`，测试锁定）。

---

## 9. 不做的事

- 不修改 UX / API / data 目录；不写生产服务、前端、数据库迁移或网络代码。
- 不引入任何第三方依赖或 API key。
- 不生成真实的 LLM 输出（fixtures 里是固定样例）。
- 不把参考实现当成可直接上线的算法服务；迁移到 `server/app/algo/` 时需按第 6 节补齐生产要求。
