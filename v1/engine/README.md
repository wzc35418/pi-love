# v1 算法桥（`v1/engine/`）

把 `prototype/algo_ref` 封装成后端（`v1/backend`）可直接调用的 JSON 接口。仅使用标准库 + 算法参考实现；可选 OpenAI-compatible 抽取用 `httpx`（未配置环境变量时完全离线、本地确定性抽取）。

## 导入

在仓库根目录运行（`v1/run.py` 已加入 `sys.path`；`v1/engine` 内部也会自行注入 `prototype/algo_ref`，因此 `from v1.engine import ...` 和直接 `python -m unittest` 都可 import）：

```python
from v1.engine import (
    build_and_serialize_profile, serialize_profile, deserialize_profile,
    profile_public_summary, question_seed, rank_candidates, recommend_detail,
    run_day, card_dynamics, suggest_topics, extract_for_day,
    # admin-only Lab helpers (docs/v1/LAB.md §5)
    lab_meta, profile_debug, debug_recommendations, extract_preview,
)
```

模块也可单独 import：`v1.engine.profiles / recommend / settlement / extraction / topics / questions / debug`。

## 公开函数（对齐 `docs/v1/CONTRACT.md` §9）

| 函数 | 说明 |
| --- | --- |
| `build_and_serialize_profile(user_id, answers, *, day)` | 用 `build_initial_profile` 建立初始画像并序列化；未知题号/非法答案抛 `ValueError`（API 层映射 422） |
| `serialize_profile(profile)` / `deserialize_profile(user_id, data)` | `ProfileState` ↔ JSON（含每维 `days`、`updated_day`、`half_life_days`，以及 `settled_days` 元数据） |
| `profile_public_summary(profile_data)` | `{public_tags, public_line}`；无画像/空画像返回 `{[], ""}`；不含数值/维度键 |
| `question_seed()` | Q01–Q11 公开题目（`id, kind, prompt, helper, low_label, high_label, options:[{id,label}], min_select, max_select, scorable`） |
| `rank_candidates(...)` | 候选池 = profiles keys − viewer；`build_recommendation_plan` + gate；返回 `{ranked:[{candidate_id,reasons}], excluded:[{candidate_id,reasons}]}`；reasons 只用分类标签 |
| `recommend_detail(...)` | 通过 gate 返回 `{candidate_id, profile_summary, reasons}`，否则 `None`；display_name/avatar 由后端补 |
| `run_day(...)` | 还原 profiles/features/dynamics → `SettlementEngine.settle_day` → 导出；返回 `{profiles, features, dynamics, settlements, counts}` |
| `card_dynamics(...)` | 返回 `{presence, opacity, state, computed_for_date}`；无行=`default`(0.50/1.0)、未冻结=`active`、撤回=`frozen`、好友=`friend`(1.0/1.0) |
| `suggest_topics(...)` | 2–3 条安全模板话题（复用 algo 模板 + 文案安全过滤） |
| `extract_for_day(...)` | 默认本地确定性抽取；配置 `PI_LOVE_LLM_BASE_URL` + `PI_LOVE_LLM_MODEL` 时尝试 LLM，失败降级本地；输出通过 `validate_extraction` |

## 序列化形状

### Profile（opaque，后端原样持久化并传回）

```json
{"user_id": "lin",
 "entries": {"values.family": {"value": 1.0, "confidence": 0.6, "n_obs": 1,
                              "days": ["2026-01-01"], "updated_day": "2026-01-01",
                              "half_life_days": null}},
 "settled_days": ["2026-01-10"]}
```

`settled_days` 是桥接元数据：`run_day` 发现该用户已有当天结算时，会快照并恢复其画像，避免同日重放把同一窗口证据重复应用到画像（响应里的画像、features、dynamics 仍会被重新计算/返回）。**后端必须完整持久化整个 dict 并传回**。也兼容 `long_term/short_term` legacy 输入。

### Feature（`run_day` 输入/输出的 `features` 列表项）

`conversation_id, feature_date, message_count, behavior{day,total,per_user,balance,reply_rate,question_component,length_component,active,mutual,score}, behavior_score, quality_score, extraction_ok, extraction_present, extraction_errors, status(extracted|partial|failed), observations[], conversation_state{engagement,emotional_tone,conflict_risk,evidence_message_ids}|null, topics[], consent_epoch_started_at, extraction{observations[],conversation_state,topics}|null`

- `observations[]`：`user_id, dimension_key, value, confidence, day, source, conversation_id, evidence_message_ids, kind`
- 成功 feature 永不覆盖；`partial/failed` 可在后续结算且后端提供 extraction 时补齐。
- 后端传回的 features 必须是本引擎返回过的形状（原样或整行 JSON 存储均可）。

### Dynamics（`run_day` 输入/输出 & `card_dynamics` 的输入）

`conversation_id, computed_for_date, window_start, window_end, a7, l7, presence, opacity, order_key, mutual_score, last_message_day|null, silent_days, recency_score, grace_active, created_day, inputs{}, is_frozen, frozen_at|null, dynamics_version`

日期时间均为 naive ISO 字符串（`YYYY-MM-DD` / `YYYY-MM-DDTHH:MM:SS`）。`card_dynamics` 只输出 `{presence, opacity, state, computed_for_date}`。

### `run_day` 的 conversations 输入

`{"id","user_ids":[a,b],"created_at":iso,"is_friend":bool,"consents":{uid:{"status":"granted|revoked|none","granted_at":iso|null,"revoked_at":iso|null}},"messages":[{"id","sender_id","created_at":iso,"body":str,"is_question":bool?}],"extractions":{"YYYY-MM-DD": raw_extraction_json}}`

- `extract_for_day` **由后端预调用或由 `run_day` 自动补齐**：若某天没有既有 feature、且后端没提供该日 extraction，`run_day` 会对满足同意/effective_since/窗口的消息自动调用 `extract_for_day`（本地确定性；配置 LLM 时用 LLM，失败降级）。已有 feature 的日期不会被自动补抽取——`partial/failed` 重试请后端先调 `extract_for_day` 并传进 `extractions`。未有效同意的会话不会自动抽取；撤回会话只冻结、不更新。
- `run_day` 返回的 `settlements` 是 `to_api_result` 的 canonical `SettlementConversationOutcome`（`processed/skipped_no_messages/skipped_not_effective/frozen/failed`）与 API 字段：`conversation_id, consent_effective, outcome, message_count, observations_written, dynamics_updated, dynamics_frozen, note`。内部状态 `settled/skipped_no_consent/skipped_revoked` 不对外。
- `now` 为 naive datetime（省略时用 `day 04:00`）。
- `profiles/features/dynamics` 返回全量（旧行 + 新/更新行）；后端以返回结果覆盖持久化。
- `counts` 只含安全字段：canonical 计数 `processed / skipped / frozen / failed / conversations_total`（与 `settlements` 逐项一致），以及中性诊断计数 `features_created / extraction_retried / extraction_failed_days / long_updates / short_updates / observations_in_window / partial_features`。**不含**算法内部状态名（`settled / skipped_no_consent / skipped_revoked / skipped_friend`），因为后端会把 counts 放进 job DTO；后端另加的 `outcome_totals` 也安全。

## 候选/门控与理由

- `rank_candidates` 的 `gate`：`friends/blocks/reports/existing_chats` 为无序 pair 列表，`hidden` 为有向 `(viewer,target)`（仅本人 hidden/ended 的），`expectations` 为 `uid -> open|friend_only|romance_only`；兼容可选 `severe_conflict/boundary_conflicts/safety_restricted`。
- 候选池只来自 `profiles` 的 keys（去掉 viewer）；没有画像（entries 为空）或损坏的候选进 `excluded`（原因 `no_profile` / `invalid_profile`）。
- `excluded` 是候选池的补集划分：gate/冷却失败（粗粒度 code，不含维度 key / 数值）、无画像、被预算或 `limit` 截断（原因 `limit`）。
- `reasons` 每项恰 `{type, label, text}`：`label` 为分类展示标签「可能的共同点」/「可能的互补点」，维度名只在 `text`。
- 返回中绝不包含 score / confidence / order_key / a7 / l7 / rank_key / 维度 key。

## 抽取（`extract_for_day`）

- 输入 `messages` 为当天消息（含 `body`）；函数用参与者的消息生成 `observations`（`state.engagement`、`state.valence`、关键词命中的兴趣信号）、`conversation_state`（`engagement/emotional_tone/conflict_risk`）与安全 `topics`。
- **只生成兴趣/风格/状态族**（实际为 `state.engagement`、`state.valence`、`interests.*`），不生成 values/traits 或敏感内容；LLM 返回的 values/traits 观测也会被过滤掉。`state.valence` 原始范围 `[-1,1]`，其余 `[0,1]`。
- **返回的 raw JSON 顶层不含 `input_message_ids`**（`validate_extraction` 不允许该顶层字段）；证据 `evidence_message_ids` 只引用传入消息的 id。Lead 已同步更新 CONTRACT §9。
- 可选环境变量：`PI_LOVE_LLM_BASE_URL`（如 `http://127.0.0.1:11434/v1`）、`PI_LOVE_LLM_API_KEY`（可空）、`PI_LOVE_LLM_MODEL`、`PI_LOVE_LLM_TIMEOUT`（秒，默认 10）。任何网络/解析/校验失败都会降级本地结果，不阻塞 run_day。

## Lab 调试接口（admin-only，`docs/v1/LAB.md` §5）

仅由后端 `/api/admin/lab/*` 调用，可返回内部 C/K/S/π/confidence/维度值；**绝不**用于公开端点或公开 DTO。所有函数纯读、无 DB/文件副作用、返回 JSON 可序列化。

| 函数 | 说明 |
| --- | --- |
| `lab_meta()` | `{engine, question_count, outcome_values, config, dimensions(41), gate_reason_labels}`；**不含 logical_date**（由后端补）。`config` 含 LAB §1.1 全部键（含 `default_opacity: 1.0`）及 algo 默认配置其他键。dimensions 每项 `{key,label,family,layer,explainable,complement}`。 |
| `profile_debug(profile_data \| None)` | `{entries:[{key,label,family,layer,explainable,complement,value,confidence,n_obs,updated_day,days}], coverage, mean_confidence, profile_confidence}`；`None`/空/损坏 → `entries=[]` 且三项为 0；不修改入参；coverage 用 onboarding 维度（与 ranker 的 `profile_summary` 同口径，故完整问卷用户 lin 为 1.0）。 |
| `debug_recommendations(viewer_id, *, profiles, gate, stated_similarity, today, limit=None)` | 返回 `{plan, candidates}`；与公开 `rank_candidates` 使用同一 `_load_profiles`/GateContext/`build_recommendation_plan`（opened 为空），**`limit=None` 时 `plan.items` 顺序与公开 ranked 完全一致**。candidates 按 id 排序、覆盖 profiles keys−viewer（含无画像/损坏项）；每项 `{candidate_id, has_profile, gate:{passed,reasons:[{code,label}]}, score:{c,k,s,pi,c_raw,c_values,c_traits,k_raw,complement_terms:[dimension_key],gate_reasons:[code]}\|null, in_plan, mode, reasons, excluded_reason}`；gate 失败→score=null/reasons=[]；通过未入 plan→`excluded_reason="not_in_plan"`；无画像→`no_profile`。不写曝光/不修改入参；viewer 无有效画像时返回空 plan + 空 candidates（由后端先做 404/409）。 |
| `extract_preview(conversation_id, day, messages, user_ids)` | 只基于传入消息调用本地/LLM 抽取并 `validate_extraction`，返回 `{provider, raw, validation:{ok,errors}}`；`provider` 反映实际（仅 LLM 成功且被采用才是 `"llm"`，失败/降级为 `"local"`）；不落库、不修改消息。空 messages 不调用 LLM，返回 `raw=null, validation={ok:false,errors:["no_messages"]}`。调用方必须只传 effective 会话中当日且 `>= effective_since` 的 eligible 消息。 |

- **gate 规范化**：algo_ref 原始原因 `blocked/reported/safety_restricted/severe_conflict/expectation_conflict/boundary_conflict/value_redline:<dim>/friend_exit_pool/existing_chat/hidden_or_ended/exposure_cooldown`；debug 输出规范化为短码 `blocked/reported/safety_restricted/severe_conflict/expectation_conflict/boundary_conflict/value_redline/friend/existing_chat/hidden/cooldown`（去重保序）。`gate_reason_labels` 同时含短码和原始别名；`plan.items[].gate_reasons` / `score.gate_reasons` 为 code 字符串列表，`candidates[].gate.reasons` 为 `{code,label}` 对象列表，`excluded_reason` 为短码字符串或 `not_in_plan`/`no_profile`。
- `extract_for_day_with_provider` 是 `extraction.py` 的内部辅助（`extract_for_day` 公开行为不变），供 preview 返回实际 provider；`__all__` 也导出它。

## 约定 / 限制

- v1 使用 naive 本地时间；引擎原样保存秒级时间字符串。
- 调用 `extract_for_day` 前请确保会话有效同意；`run_day` 自动抽取已强制。本地确定性抽取不含网络请求；LLM 路径只在上述环境变量齐全时启用。
- 同日重放：成功 features 不覆盖；`settled_days` 防止画像重复更新；partial/failed 的补齐依赖后端传入 extraction（见上）。
- 形态与 `docs/v1/CONTRACT.md` §9 一致；唯一文字偏差是 `extract_for_day` 不返回顶层 `input_message_ids`（契约已更新）。
- 测试：`python -m unittest discover -s v1/engine/tests -t .`（仓库根目录，覆盖 `test_engine.py` + `test_debug.py`）或 `python -m unittest v1.engine.tests.test_engine v1.engine.tests.test_debug -v`。
