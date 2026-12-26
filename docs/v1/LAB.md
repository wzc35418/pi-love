# pi-love v1 · 算法调试台（Lab）契约

> 用户反馈：需要一个后台调试算法；同时主应用面板改为固定尺寸 + 内容内滚动。
> 本文件是 v1 迭代（Lab）的接口/页面约定；公共 API 与红线不变。Lab 内部允许返回**管理员可见**的内部数值（分数/置信度/原始答案），但**绝不能**出现在非管理员响应、`/api` 公共 DTO、用户端前端文案或日志明文里。
> 状态：**v1.1 已实现并通过独立验收**（QA：`docs/v1/QA-REPORT.md` §11；Lead 真实浏览器实测：`docs/v1/verification-report.md` §8 与 `docs/v1/screenshots/`）。所有 `/api/admin/lab/*` 沿用 `/api/admin/*` 的权限：未登录 401、非管理员 403（`admin_required`）。

## 0. 页面与入口

- 新增独立桌面控制台：`GET /lab.html`（静态 `v1/web/lab.html` + `lab.css` + `lab.js`）。同源 Cookie；页面固定视口高度，内部滚动。
- 入口：主应用「管理」页顶部新增「打开算法调试台（宽屏）」链接（新标签打开 `/lab.html`）；普通用户仍看不到管理入口。
- 未登录/非管理员：Lab 页面显示登录提示 + 返回主应用链接 + （演示环境）一键以演示账号登录。**不渲染调试数据**。
- Lab 布局：顶部固定 header（品牌、逻辑日期、返回主应用、当前账号、退出）；左侧固定导航（画像 / 匹配 / 会话 / 抽取 / 参数与维度）；右侧内容区 `overflow-y:auto`；页面 `html,body { overflow:hidden; height:100% }`，面板高度固定为视口。
- 顶部始终显示「内部调试数据 · 仅管理员可见 · 不用于用户展示」。

## 1. 元数据与用户

### 1.1 `GET /api/admin/lab/meta`

```json
{
  "logical_date": "2026-12-26",
  "engine": "algo-ref.v1",
  "question_count": 11,
  "outcome_values": ["processed", "skipped_no_messages", "skipped_not_effective", "frozen", "failed"],
  "config": {
    "min_conf_short": 0.6, "min_conf_long": 0.8, "min_long_days": 2,
    "alpha_long": 0.03, "alpha_mid": 0.06, "half_life_short": 3.0,
    "lambda_c": 0.5, "lambda_v": 0.35, "tau_compat": 0.55, "lambda_k": 0.4,
    "pi_min": 0.25, "pi_max": 0.9, "floor_presence": 0.15, "opacity_floor": 0.2,
    "w_a7": 1.8, "w_l7": 1.2, "w_recency": 1.0, "w_mutual": 1.0, "w_silent": 0.5,
    "grace_days": 3, "grace_presence": 0.6, "recency_tau_days": 3.0,
    "unconsented_presence": 0.5, "default_opacity": 1.0
  },
  "dimensions": [
    {"key": "values.family", "label": "家庭与亲情", "family": "values", "layer": "long", "explainable": true, "complement": false}
  ],
  "gate_reason_labels": {"blocked": "已屏蔽", "reported": "已举报", "value_redline": "价值观红线", "expectation_conflict": "关系预期冲突", "friend": "已是好友", "existing_chat": "已有会话", "hidden": "已隐藏/结束", "cooldown": "曝光冷却"}
}
```

- `config` 至少包含上面列出的关键参数（可多不可少；数值为当前 `algo_ref` 默认/引擎实际值）；`dimensions` 来自维度注册表（41 个）；`gate_reason_labels` 尽量覆盖 `algo_ref` gate reason 前缀；未列出的 gate reason 前端显示原始 code。

### 1.2 `GET /api/admin/lab/users`

```json
{"users": [
  {"id":"lin","display_name":"林夏","email":"lin@demo.pilove.local","is_admin":true,"is_seed":true,
   "onboarding_completed":true,"answered_count":10,"total":11,
   "profile_entries":26,"profile_coverage":1.0,"profile_confidence":0.781,
   "relationship_expectation":"open","matching_preference":{"stated_similarity":0.5,"updated_at":null}}
]}
```

- `profile_*` 无画像时为 0/null；`email` 仅 Lab 可见。

### 1.3 `GET /api/admin/lab/profile/{user_id}`

```json
{
  "user": {"id":"lin","display_name":"林夏","email":"lin@demo.pilove.local","is_admin":true,"is_seed":true},
  "onboarding": {"completed":true,"answered_count":10,"total":11},
  "answers": [{"question_id":"Q01","answer":7,"created_at":"..."}, {"question_id":"Q11","answer":"…","created_at":"..."}],
  "profile": {
    "entries": [
      {"key":"interests.music","label":"音乐","family":"interests","layer":"mid","explainable":true,"complement":true,
       "value":0.482,"confidence":0.575,"n_obs":3,"updated_day":"2026-12-21","days":["2026-12-18","2026-12-20","2026-12-21"]}
    ],
    "coverage": 0.73, "mean_confidence": 0.64, "profile_confidence": 0.685
  },
  "public_summary": {"public_tags":["音乐","旅行"],"public_line":"…"},
  "relationship_expectation": "open",
  "matching_preference": {"stated_similarity":0.5,"updated_at":null},
  "settled_days": ["2026-12-26"]
}
```

- `entries` 包含 `ProfileState.entries` 的**全部**维度（含低置信/未观测条目如果存在）；`value/confidence/n_obs/days/updated_day` 原样调试；`answers` 为原始答案，按 `question_id` 排序；`profile` 缺失时 entries=[]、coverage=0、mean_confidence=0、profile_confidence=0。
- 原始答案、维度数值、confidence 仅在此 admin 端点出现。

## 2. 匹配调试

### 2.1 `GET /api/admin/lab/recommendations?viewer={user_id}`

```json
{
  "viewer": {"id":"lin","display_name":"林夏"},
  "date": "2026-12-26",
  "stated_similarity": 0.5,
  "stated_preference": 0.0,
  "plan": {
    "requested_n": 8, "user_confidence": 0.685, "explore_ratio": 0.5,
    "exploit_slots": 4, "explore_slots": 4,
    "items": [{"candidate_id":"gu","mode":"exploit","score":0.63,"c":0.61,"k":0.45,"pi":0.5,"gate_reasons":[]}]
  },
  "candidates": [
    {
      "candidate_id":"gu","display_name":"顾青柠","has_profile":true,
      "gate": {"passed":true,"reasons":[]},
      "score": {"c":0.61,"k":0.45,"s":0.63,"pi":0.5,"c_raw":0.62,"c_values":0.6,"c_traits":0.55,
                "k_raw":0.5,"complement_terms":["interests.cooking"],"gate_reasons":[]},
      "in_plan": true, "mode": "exploit",
      "reasons": [{"type":"common","label":"可能的共同点","text":"你们都喜欢音乐，可以从这里聊起。"}],
      "excluded_reason": null
    },
    {
      "candidate_id":"xu","display_name":"许青禾","has_profile":true,
      "gate": {"passed":false,"reasons":[{"code":"friend","label":"已是好友"},{"code":"existing_chat","label":"已有会话"}]},
      "score": null, "in_plan": false, "mode": null, "reasons": [], "excluded_reason": "friend"
    }
  ]
}
```

- `candidates` 包含所有有画像的用户（除 viewer）；`gate` 使用与公开推荐完全相同的 GateContext（friends/blocks/reports/existing_chats/hidden/expectations 等）；`score` 用 `score_pair` 的内部字段（仅 admin）；`in_plan`/`mode` 来自 `build_recommendation_plan`；`excluded_reason` 为 gate 第一条 reason 的 code 或 `not_in_plan`/`no_profile`；通过 gate 但未被纳入 plan 的候选也要列出（`in_plan=false`）。
- **`gate.reasons` 形状**：对象数组 `[{code,label}]`（`label` 中文；短码 `friend/hidden/cooldown` 已规范；`gate_reason_labels` 同时保留原始码别名）；**`plan.items[].gate_reasons` 与 `score.gate_reasons` 是 code 字符串数组**（与原算法一致）。前端/QA 按此区分。
- `plan.items` 与原 `build_recommendation_plan` 的顺序一致；`gate_reasons` 为该 item 的 reasons（可空）。
- 如果 viewer 不存在/无画像 → 404 `user_not_found` / 409 `profile_required`。
- 不写入任何状态、不产生曝光记录、不影响公开推荐（纯读）。

## 3. 会话动态/结算调试

### 3.1 `GET /api/admin/lab/conversations`

```json
{"conversations": [
  {"id":"c_lin_zhou","users":[{"id":"lin","display_name":"林夏"},{"id":"zhou","display_name":"周屿"}],
   "is_friend":false,"friend_state":"none","consent_effective":true,"states":{"lin":"active","zhou":"active"},
   "has_dynamics":true,"presence":0.9541,"opacity":0.9633,"dynamics_state":"active","computed_for_date":"2026-12-26"}
]}
```

- 供 Lab 会话页下拉；所有会话（含未生效）都要列出。

### 3.2 `GET /api/admin/lab/conversation/{conversation_id}`

```json
{
  "conversation": {"id":"c_lin_zhou","users":[{"id":"lin","display_name":"林夏"},{"id":"zhou","display_name":"周屿"}],
                   "created_at":"...","created_day":"2026-12-18","is_friend":false,"friend_state":"none",
                   "states":{"lin":"active","zhou":"active"}},
  "consent": {"effective":true,"effective_since":"2026-12-18T10:00:00","frozen":false,
              "statuses":{"lin":{"status":"granted","granted_at":"...","revoked_at":null},"zhou":{"status":"granted","granted_at":"...","revoked_at":null}}},
  "dynamics": {
    "stored": {"presence":0.9541,"opacity":0.9633,"order_key":0.9541,"computed_for_date":"2026-12-26","is_frozen":false,"frozen_at":null,
               "a7":0.6,"l7":0.7,"mutual_score":0.4,"last_message_day":"2026-12-25","silent_days":1,"recency_score":0.8,"grace_active":false,"created_day":"2026-12-18"},
    "card": {"presence":0.9541,"opacity":0.9633,"state":"active","computed_for_date":"2026-12-26"}
  },
  "window": {"day":"2026-12-26","start":"2026-12-19","end":"2026-12-25"},
  "features": [
    {"feature_date":"2026-12-25","status":"extracted","message_count":4,"behavior_score":0.71,"quality_score":0.66,
     "extraction_ok":true,"extraction_present":true,"extraction_errors":[],
     "consent_epoch_started_at":"2026-12-18T10:00:00",
     "observations":[...],"behavior":{...},"conversation_state":{...},"topics":[...]}
  ],
  "messages": [
    {"id":"m_...","seq":1,"sender_id":"lin","sender_name":"林夏","created_at":"2026-12-25T20:00:00","day":"2026-12-25",
     "eligible":true,"body":"..."}
  ]
}
```

- `dynamics.stored` 无行时 `null`；`card` 按当前卡片规则返回（始终有）；`features` 返回该会话**全部已持久化日特征**（按 feature_date 升序），字段来自 `conversation_daily_features.data_json`；`messages` 返回全部消息（按 seq 升序，最多 500 条，超过时 `messages_truncated:true`）；`eligible` 依据当前 `consent.effective_since` 与窗口 `T-7..T-1`（同结算规则；未 effective 全 false）；不含未存储的推导。
- `window.day` 为当前 `logical_date`；窗口 start/end 同结算窗口。
- 不存在/非法 id → 404 `conversation_not_found`。

## 4. 抽取调试（不落库）

### 4.1 `POST /api/admin/lab/extract`

请求 `{"conversation_id":"c_lin_zhou","day":"2026-12-25"}`（`day` 可省略，默认当前逻辑日期的窗口内任意日期；省略时用 `logical_date`）。

响应：

```json
{
  "conversation_id":"c_lin_zhou","day":"2026-12-25","eligible":true,"reason":null,
  "provider":"local",
  "message_count":4,"message_ids":["m_..."],
  "raw": {"schema_version":"...","observations":[...],"conversation_state":{...},"topics":[...]},
  "validation": {"ok":true,"errors":[]},
  "persisted": false,
  "note": "仅调试预览；不写库、不影响日特征/画像/动态。"
}
```

- `eligible=false` 时 `reason` 为 `conversation_not_effective` / `day_outside_window` / `no_eligible_messages`；`raw` 为 null，`message_count=0`（不抽取、不调用 LLM）。只看 `created_at.date()==day` 且 `created_at >= effective_since` 的参与者消息；不落库；**绝不**对未 effective 会话抽取（遵守同意门控）。
- `validation` 用 `algo_ref.extraction.validate_extraction`；`provider` 为 `local` 或 `llm`（环境变量未配置时 local）。同一请求可重试/幂等（无副作用）。
- 不存在会话 404；非管理员 403；`day` 非法 422。

## 5. 引擎桥接补充（`v1/engine/`）

> 由 algo-designer 提供；后端只调用。名称可协商微调，但必须保持返回为 JSON 可序列化、无公开泄露、纯读/无落库。

```python
# v1/engine/debug.py
def lab_meta() -> dict: ...
def profile_debug(profile_data: dict | None) -> dict: ...
    # {'entries':[{key,label,family,layer,explainable,complement,value,confidence,n_obs,updated_day,days}],
    #  'coverage':..., 'mean_confidence':..., 'profile_confidence':...}
def debug_recommendations(viewer_id: str, *, profiles: Mapping[str, dict], gate: dict,
                          stated_similarity: float, today: date, limit: int | None = None) -> dict:
    # 返回 {'plan': {...}, 'candidates': [...]}；见 §2.1；不修改 profiles/无副作用。
def extract_preview(conversation_id: str, day: date, messages: Sequence[dict], user_ids: Sequence[str]) -> dict:
    # {'provider':'local'|'llm','raw':..., 'validation':{'ok':..., 'errors':[...]}}
```

- 后端仍按 `CONTRACT §9` 的 `rank_candidates`/`run_day` 等处理正常请求；lab 只是调试辅助，不改变正式推荐/结算结果（QA 用同一 viewer 对比 plan ids 应与公开推荐一致）。

## 6. 前端 Lab 页面

- `v1/web/lab.html` + `v1/web/css/lab.css` + `v1/web/js/lab.js`（无构建、无外网、无外部字体/图片；可使用内联 SVG 图标）。
- `lab.html` 结构固定：header 固定、左侧 nav 固定、右侧内容独立滚动；**页面不产生 body 级滚动**（`html,body{height:100%;overflow:hidden}`，布局用 `height:100dvh` + `min-height:0` + `overflow-y:auto`）。即使内容很长，面板尺寸不变，只有内容区滚动。
- 五个区：
  1. **画像**：用户下拉（来自 `/lab/users`）；显示 public_summary、关系预期、matching preference、coverage/confidence、原始答案表（题号/答案）、维度表（key/中文标签/family/layer/value/confidence/n_obs/updated_day；可按 family 筛选或用进度条展示 value/confidence）。
  2. **匹配**：viewer 下拉；"刷新调试"（GET recommendations）；展示 plan 参数（requested_n、user_confidence、explore_ratio、exploit/explore 槽位）与候选表；表列：候选、gate、rank/mode、in_plan、C、K、S、π、原因数；点击行展开详情：c_raw/c_values/c_traits/k_raw/complement_terms、gate reasons（中文标签）、reasons（分类+文本）。gate 失败必显示原因；excluded/not_in_plan 可见。顶部注明"内部数值仅管理员调试，不出现在用户端"。
  3. **会话**：会话下拉（`/lab/conversations`）；显示 consent/effective_since/friend/状态；dynamics.stored vs card；A7/L7/mutual/recency/silent/grace 等 inputs；features 表格（日期、status、message_count、behavior_score、quality_score、extraction_ok、observations 数）与可展开 observations/behavior/conversation_state；消息表（seq、发件人、时间、eligible、正文），超长列表内部滚动（固定最大高度）。
  4. **抽取**：会话下拉 + 日期输入（默认逻辑日期）；"运行抽取预览"→ 调用 POST extract；显示 eligible/reason/provider/message_count、validation、raw JSON（`<pre>` 可滚动并带复制按钮）；不显示会落库的误导文案，注明"不落库"。
  5. **参数与维度**：meta.config 参数表 + dimensions 注册表（按 family 分组或过滤），gate reason 中文映射。
- 登录态：Lab 启动先 GET `/api/me`/lab meta；401/403 显示"请使用演示管理员账号登录" + 链接 `/#/login` + 演示账号一键登录按钮（如 `/api/demo/users` 中 is_admin? demo/users 不返回 is_admin；可简单提供「以林夏登录」POST `/api/auth/demo {user_id:'lin'}` 后 reload；仅本地演示）。成功登录后顶部显示账号、逻辑日期、返回用户端 `/`、退出。
- 空态/加载/错误/重试；所有文本用 `textContent` 或转义；raw JSON 用 `esc` 后放入 `<pre>`；不使用 innerHTML 注入未转义数据。
- Lab 不得请求外网；不得在 DOM 中泄漏给非管理员（未通过 admin 接口不渲染数据）。
- 主应用 `#/admin` 顶部加链接：`<a href="/lab.html" target="_blank" rel="noopener">打开算法调试台（宽屏）</a>`；主应用布局固定面板 + 内部滚动（Lead 已改 CSS/滚动逻辑，UX 需复核并更新 selftest/README）。

## 7. 测试/验收要点

- 非管理员/未登录访问 `/api/admin/lab/*` → 403/401；不泄露数据；`/lab.html` 可公开获取 HTML（静态页面）但无数据；非管理员看到登录提示。
- admin 200：meta（config/dimensions 41/gate labels）；users；profile（lin：原始答案 10 条、entries、coverage；无画像用户 entries=[]）；recommendations（viewer=lin：candidates 覆盖全部有画像用户、gate 失败原因、plan items 与公开 `/api/recommendations` ids 顺序一致、score 字段只在 lab）；conversation（consent/stored/card/features/messages eligible 标记）；extract（effective 会话合法返回 raw+validation、不写库；未 effective/day 越界/无消息返回 eligible=false；不改 DB 签名）。
- 公共 `/api/recommendations*`、`/api/conversations*`、`/api/me` 等仍无 score/confidence/order_key/a7/l7/原始答案；Lab 的 admin 数据不得被公开路径引用。
- 全量回归：`python scripts/verify_v1.py` 仍 PASS（现有 26 tests + 新增 lab tests）。
- 前端 Lab 静态：`node --check`；无外网/无 inline handler；固定高度+内部滚动 CSS 断言（`overflow-y:auto`、`height:100dvh`/`100vh`、`min-height:0`、body `overflow:hidden`）；主应用固定面板 CSS 回归断言。
- 人工（可选）：浏览器打开 `/lab.html` 以林夏登录，逐一点击五区；主应用在桌面 1440×900 下应显示 430×880 固定面板，页面不滚动，仅 `#main` 内滚动。

## 8. 写入范围

| 范围 | Owner |
| --- | --- |
| `v1/engine/debug.py`（或等价）、`v1/engine/__init__.py`、`v1/engine/tests/` | algo-designer |
| `v1/backend/`（lab 路由、调用 engine、测试） | api-architect |
| `v1/web/lab.html`、`v1/web/css/lab.css`、`v1/web/js/lab.js`、主应用 admin 链接与主应用滚动/固定面板复核、`v1/web/qa/selftest.js`、`v1/web/README.md` | ux-prototyper |
| `v1/tests/`、`scripts/verify_v1.py`、`docs/v1/QA-REPORT.md` | redline-reviewer |
| `docs/v1/LAB.md`、`docs/v1/verification-report.md`、`v1/README.md`、commit/push | Lead |

- 仍不 git commit 由 Lead 统一提交/推送；不要改 `prototype/`、`docs/prototype/`。
- 接口任何变更请通知 Lead + 受影响方；Lead 更新本文件。
