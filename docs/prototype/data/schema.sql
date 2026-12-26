-- =====================================================================
-- pi-love · 48h Demo-P0 · PostgreSQL 16 schema draft (DDL)
-- =====================================================================
-- 依据：软件设想-整理-v2.md、docs/开发计划书-v1.md（第 2/4/5/6.10/7/8 节）
-- 口径：48h × 2 人 + AI；允许第三方 LLM；撤回匹配同意 = 停止更新，
--       不删除已有派生、不回溯重算，该对话动态冻结；淡化只作用于会话列表卡片。
--
-- 设计约定
--   * PostgreSQL 16，只用内置功能；**不启用 pgvector / Redis / 扩展**。
--   * 主键：业务表用 uuid（内置 gen_random_uuid()，PG13+ 无需扩展）；
--     追加型日志/埋点用 bigint identity。
--   * 时间：全部 timestamptz，统一存 UTC；业务日期（YYYY-MM-DD）按
--     Asia/Shanghai 自然日切分（见 feature_date）。
--   * 枚举：用 text + CHECK 约束（48h 便于演进；不用 CREATE TYPE ENUM）。
--   * 画像/特征/明细：JSONB 存稀疏画像、行为特征、LLM 结构化抽取结果；
--     派生层一律不复制消息原文。
--   * 本文件是 DDL 草稿，不包含 seed 数据（admin/seed 或迁移脚本负责）。
--   * 硬删除、账号注销、保留期清理不在 48h 范围；因此 FK 用 RESTRICT。
--
-- 写入顺序：先建表（按依赖），再建函数/触发器/视图/默认配置。
-- =====================================================================

BEGIN;

-- =====================================================================
-- 0. 通用辅助函数
-- =====================================================================

CREATE FUNCTION tg_set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

-- 追加型/不可变表的保护：UPDATE / DELETE 直接报错。
-- 用于：question_answers（不可编辑）、messages（原始层不可改）、
--       consent_events（同意审计追加）、profile_observations（撤回不删除派生）。
CREATE FUNCTION tg_forbid_row_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION USING
    ERRCODE = '55000',
    MESSAGE = format('%s is append-only: %s is not allowed', TG_TABLE_NAME, TG_OP);
END;
$$;

-- =====================================================================
-- 1. 用户与认证
-- =====================================================================

CREATE TABLE users (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  display_name  text NOT NULL CHECK (char_length(display_name) BETWEEN 1 AND 60),
  avatar_url    text CHECK (avatar_url IS NULL OR char_length(avatar_url) <= 2048),
  status        text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE users IS '账号与展示信息；画像、标签不是用户可编辑字段。';

-- 认证：邮箱 + Argon2id 密码哈希。邮箱一律小写存储，唯一。
CREATE TABLE auth_credentials (
  user_id             uuid PRIMARY KEY REFERENCES users(id) ON DELETE RESTRICT,
  email               text NOT NULL CHECK (
                        email = lower(email)
                        AND char_length(email) BETWEEN 3 AND 254
                        AND position('@' IN email) > 1
                      ),
  password_hash       text NOT NULL CHECK (char_length(password_hash) >= 20),
  password_updated_at timestamptz NOT NULL DEFAULT now(),
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT auth_credentials_email_key UNIQUE (email),
  CONSTRAINT auth_credentials_user_key UNIQUE (user_id)
);

-- 会话：access token 为短期 JWT（无状态），refresh token 只存哈希（本表）。
-- WebSocket 票据也是单次使用的不透明随机串，只存哈希 + 过期 + 使用时间。
CREATE TABLE sessions (
  id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id                uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  refresh_token_hash     text NOT NULL UNIQUE CHECK (char_length(refresh_token_hash) BETWEEN 32 AND 256),
  created_at             timestamptz NOT NULL DEFAULT now(),
  expires_at             timestamptz NOT NULL,
  revoked_at             timestamptz,
  replaced_by_session_id uuid REFERENCES sessions(id) ON DELETE SET NULL,
  user_agent             text,
  ws_ticket_hash         text UNIQUE CHECK (ws_ticket_hash IS NULL OR char_length(ws_ticket_hash) BETWEEN 32 AND 256),
  ws_ticket_expires_at   timestamptz,
  ws_ticket_used_at      timestamptz,
  CONSTRAINT sessions_expiry_after_creation CHECK (expires_at > created_at),
  CONSTRAINT sessions_revoked_after_creation CHECK (revoked_at IS NULL OR revoked_at >= created_at),
  CONSTRAINT sessions_ws_ticket_pair CHECK ((ws_ticket_hash IS NULL) = (ws_ticket_expires_at IS NULL)),
  CONSTRAINT sessions_ws_ticket_used_requires_hash CHECK (ws_ticket_used_at IS NULL OR ws_ticket_hash IS NOT NULL)
);

CREATE INDEX sessions_user_expiry_idx ON sessions (user_id, expires_at DESC);

-- =====================================================================
-- 2. 维度注册表、固定问题树、不可编辑的回答
-- =====================================================================

CREATE TABLE dimension_defs (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  key              text NOT NULL UNIQUE CHECK (key ~ '^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$'),
  family           text NOT NULL CHECK (family IN ('values', 'traits', 'interests', 'style', 'state')),
  layer            text NOT NULL CHECK (layer IN ('long', 'short')),
  display_name     text NOT NULL,
  description      text,
  value_type       text NOT NULL DEFAULT 'scalar' CHECK (value_type IN ('scalar', 'multi_label')),
  value_min        numeric(5, 3),
  value_max        numeric(5, 3),
  allow_complement boolean NOT NULL DEFAULT false,
  explainable      boolean NOT NULL DEFAULT false,
  initial_weight   numeric(5, 4) NOT NULL DEFAULT 1.0 CHECK (initial_weight BETWEEN 0 AND 1),
  version          integer NOT NULL DEFAULT 1 CHECK (version >= 1),
  status           text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'deprecated')),
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT dimension_defs_key_shape CHECK (key ~ '^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$'),
  CONSTRAINT dimension_defs_scalar_bounds CHECK (
    value_type <> 'scalar'
    OR (value_min IS NOT NULL AND value_max IS NOT NULL AND value_min < value_max)
  ),
  -- 短期状态只属于 state 族；state 族只允许 short。
  CONSTRAINT dimension_defs_state_layer CHECK ((family = 'state') = (layer = 'short')),
  -- 价值观 / 底线类维度不允许「互补」（计划书 6.2 / 6.6：价值观冲突不能被互补抵消）。
  CONSTRAINT dimension_defs_values_not_complementable CHECK (family <> 'values' OR allow_complement = false)
);

COMMENT ON COLUMN dimension_defs.allow_complement IS '该维度是否允许进入互补计算；values 族恒为 false。';
COMMENT ON COLUMN dimension_defs.value_type IS
  '48h 算法只使用 scalar（每个标签/维度统一归一化为 [0,1] 数值；多选兴趣按 tag 拆成多个维度）；multi_label 仅预留。';
COMMENT ON COLUMN dimension_defs.explainable IS '是否允许出现在推荐理由 / 公开画像摘要中；敏感维度默认 false。';
COMMENT ON COLUMN dimension_defs.version IS '定义版本快照；48h 仅保留字段，不做自动迁移（P2）。';

-- 固定问题树（48h 为单轮静态题；parent_id / branch_condition / depth 为 P1-P2 预留）。
CREATE TABLE question_nodes (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  parent_id        uuid REFERENCES question_nodes(id) ON DELETE RESTRICT,
  question_text    text NOT NULL CHECK (char_length(question_text) BETWEEN 1 AND 1000),
  question_type    text NOT NULL CHECK (
                     question_type IN ('single_choice', 'multi_choice', 'likert', 'slider', 'ranking', 'open_text')
                   ),
  options          jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(options) = 'array'),
  scoring          jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(scoring) = 'object'),
  branch_condition jsonb CHECK (branch_condition IS NULL OR jsonb_typeof(branch_condition) = 'object'),
  round            integer NOT NULL DEFAULT 1 CHECK (round >= 1),
  depth            integer NOT NULL DEFAULT 0 CHECK (depth >= 0),
  sort_order       integer NOT NULL CHECK (sort_order >= 0),
  is_skippable     boolean NOT NULL DEFAULT true,
  version          integer NOT NULL DEFAULT 1 CHECK (version >= 1),
  status           text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'retired')),
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT question_nodes_no_self_parent CHECK (parent_id IS NULL OR parent_id <> id)
);

COMMENT ON COLUMN question_nodes.question_type IS
  'likert = 离散量表（likert_value 1..7）；slider = 连续滑块（slider_value 0..1，连续题）；其余为选择/排序/开放文本。';
COMMENT ON COLUMN question_nodes.options IS
  'public 选项数组（只含 key/label 等展示字段），不直接暴露计分规则。';
COMMENT ON COLUMN question_nodes.scoring IS
  '选项/数值 → 维度贡献的配置（由算法与 seed 定义）；不对用户公开。';

CREATE INDEX question_nodes_round_order_idx ON question_nodes (round, sort_order);
-- 同一轮里 active 题目的位置唯一，保证 /questions/next 顺序确定。
CREATE UNIQUE INDEX question_nodes_active_round_order_uq
  ON question_nodes (round, sort_order)
  WHERE status = 'active';

-- 用户回答：不可编辑、不可删除；每个用户每题最多一条（后续轮次只能出「新题」）。
CREATE TABLE question_answers (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id          uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  question_node_id uuid NOT NULL REFERENCES question_nodes(id) ON DELETE RESTRICT,
  question_version integer NOT NULL CHECK (question_version >= 1),
  raw_response     jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(raw_response) = 'object'),
  is_skipped       boolean NOT NULL DEFAULT false,
  created_at       timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT question_answers_user_question_key UNIQUE (user_id, question_node_id),
  CONSTRAINT question_answers_skip_shape CHECK (NOT is_skipped OR raw_response = '{}'::jsonb)
);

CREATE INDEX question_answers_user_time_idx ON question_answers (user_id, created_at DESC);
CREATE INDEX question_answers_question_idx ON question_answers (question_node_id);

COMMENT ON TABLE question_answers IS
  '用户回答永久保留、不可编辑（防伪装）；问题版本快照随回答保存。';

-- =====================================================================
-- 3. 关系预期与运行期配置（含演示时间旅行）
-- =====================================================================

-- 关系预期：每个用户一行；无行等价于 open（顺其自然）。
-- 只有 friend_only / romance_only 是硬约束（hard_constraint 生成列）。
CREATE TABLE user_expectations (
  user_id         uuid PRIMARY KEY REFERENCES users(id) ON DELETE RESTRICT,
  mode            text NOT NULL DEFAULT 'open'
                  CHECK (mode IN ('open', 'friend_only', 'romance_only')),
  hard_constraint boolean GENERATED ALWAYS AS (mode <> 'open') STORED,
  updated_at      timestamptz NOT NULL DEFAULT now()
);

COMMENT ON COLUMN user_expectations.mode IS
  'open=顺其自然（只作参考）；friend_only=只交朋友（硬条件）；romance_only=只想恋爱（硬条件）。';

-- 明示的「相近 / 互补」倾向（只作参考与探索先验；不进入画像维度、不作为硬门控、不对对方暴露）。
-- 无行等价于 stated_similarity = 0.500（中性）。
-- 与算法参考实现 preferences.py 对齐：内部 stated_preference = 1 - 2 * stated_similarity（+1=更想相近，-1=更想互补）。
CREATE TABLE user_matching_preferences (
  user_id           uuid PRIMARY KEY REFERENCES users(id) ON DELETE RESTRICT,
  stated_similarity numeric(4, 3) NOT NULL DEFAULT 0.500
                    CHECK (stated_similarity BETWEEN 0 AND 1),
  updated_at        timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE user_matching_preferences IS
  '明示的相近/互补倾向：stated_similarity（0=更想认识相近的人，0.5=中性，1=更想认识互补的人）；只作参考与探索先验，不参与底线 gate、不进入画像/推荐理由/会话卡片。';
COMMENT ON COLUMN user_matching_preferences.stated_similarity IS
  '0=更想相近，0.5=中性（默认），1=更想互补；与算法 stated_preference（+1=相近、-1=互补）的换算是 1 - 2*stated_similarity。';

-- 运行期配置（演示时间旅行等）。业务配置优先走 env；仅需要在库内持久化的演示态放这里。
CREATE TABLE app_settings (
  key        text PRIMARY KEY CHECK (key ~ '^[a-z][a-z0-9_]*$'),
  value      jsonb NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO app_settings (key, value)
VALUES ('demo_time_travel', '{"enabled": false, "target_date": null}'::jsonb)
ON CONFLICT (key) DO NOTHING;

-- =====================================================================
-- 4. 批处理 / 任务记录
-- =====================================================================

CREATE TABLE job_runs (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_type        text NOT NULL CHECK (job_type IN ('daily_settlement', 'seed')),
  target_date     date,
  attempt         integer NOT NULL DEFAULT 1 CHECK (attempt >= 1),
  idempotency_key text NOT NULL UNIQUE,
  status          text NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running', 'succeeded', 'partial', 'failed')),
  trigger_source  text NOT NULL DEFAULT 'scheduler'
                  CHECK (trigger_source IN ('scheduler', 'admin', 'seed', 'time_travel')),
  triggered_by    uuid REFERENCES users(id) ON DELETE SET NULL,
  is_demo_batch   boolean NOT NULL DEFAULT false,
  stats           jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(stats) = 'object'),
  error_summary   text,
  started_at      timestamptz NOT NULL DEFAULT now(),
  finished_at     timestamptz,
  CONSTRAINT job_runs_finished_after_start CHECK (finished_at IS NULL OR finished_at >= started_at),
  CONSTRAINT job_runs_settlement_requires_date CHECK ((job_type = 'daily_settlement') = (target_date IS NOT NULL))
);

COMMENT ON COLUMN job_runs.stats IS
  '汇总与每会话结果（outcome/failed 明细），不含聊天原文与匹配分值；见 data-model.md §结算。';
COMMENT ON COLUMN job_runs.idempotency_key IS
  'daily_settlement:{YYYY-MM-DD}:a{attempt} 或 seed:{scenario}:a{attempt}；唯一。';

-- 同一结算日最多只能有一个成功的 daily_settlement（并发由 advisory lock + 本索引双重保证）。
CREATE UNIQUE INDEX job_runs_one_success_per_day_uq
  ON job_runs (job_type, target_date)
  WHERE status = 'succeeded' AND target_date IS NOT NULL;

CREATE INDEX job_runs_target_idx ON job_runs (job_type, target_date, attempt DESC);
CREATE INDEX job_runs_started_idx ON job_runs (started_at DESC);

-- =====================================================================
-- 5. 会话、参与者、匹配同意（核心门控）
-- =====================================================================

-- 私聊会话：一对用户最多一条。user_low/high 为规范序（uuid 字典序），保证唯一对。
CREATE TABLE conversations (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  opener_user_id   uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  user_low_id      uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  user_high_id     uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  opened_from      text NOT NULL DEFAULT 'recommendation'
                   CHECK (opened_from IN ('recommendation', 'direct')),
  next_message_seq bigint NOT NULL DEFAULT 0 CHECK (next_message_seq >= 0),
  created_at       timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT conversations_user_order CHECK (user_low_id < user_high_id),
  CONSTRAINT conversations_opener_is_participant CHECK (opener_user_id IN (user_low_id, user_high_id)),
  CONSTRAINT conversations_pair_unique UNIQUE (user_low_id, user_high_id)
);

CREATE INDEX conversations_user_high_idx ON conversations (user_high_id);

COMMENT ON COLUMN conversations.next_message_seq IS
  '每条会话的消息序号分配器（同事务 UPDATE ... RETURNING 后写入 messages.seq）；也是游标分页与增量抽取的序号基准。';

-- 每个用户各自的会话状态：active / hidden / ended。
-- 好友不是存储状态：由 friend_links 派生（朋友卡片置顶、opacity=1、不参与淡化）。
CREATE TABLE conversation_participants (
  conversation_id  uuid NOT NULL REFERENCES conversations(id) ON DELETE RESTRICT,
  user_id          uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  state            text NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'hidden', 'ended')),
  state_changed_at timestamptz NOT NULL DEFAULT now(),
  created_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (conversation_id, user_id)
);

CREATE INDEX conversation_participants_user_state_idx ON conversation_participants (user_id, state);

-- 匹配同意（核心门控）：按对话、按用户记录「当前」授权/撤回；无行 = none。
-- 历史授权/撤回记录在 consent_events（追加型）。
-- 有效同意 effective = 双方 status 都为 granted；effective_since = 双方最近 granted_at 的最大值。
CREATE TABLE match_consents (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id uuid NOT NULL,
  user_id         uuid NOT NULL,
  status          text NOT NULL CHECK (status IN ('granted', 'revoked')),
  granted_at      timestamptz,
  revoked_at      timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT match_consents_participant_fk
    FOREIGN KEY (conversation_id, user_id)
    REFERENCES conversation_participants (conversation_id, user_id) ON DELETE RESTRICT,
  -- 每个用户每个会话的同意唯一。
  CONSTRAINT match_consents_conversation_user_key UNIQUE (conversation_id, user_id),
  CONSTRAINT match_consents_state_consistent CHECK (
    (status = 'granted' AND granted_at IS NOT NULL AND revoked_at IS NULL)
    OR (status = 'revoked' AND granted_at IS NOT NULL AND revoked_at IS NOT NULL AND revoked_at >= granted_at)
  )
);

CREATE INDEX match_consents_user_status_idx ON match_consents (user_id, status);

COMMENT ON TABLE match_consents IS
  '当前同意状态（唯一行/用户/会话）。撤回后 granted_at 保留（=最近一次授权时间），revoked_at 记录撤回时间；再次同意写入新的 granted_at。';
COMMENT ON COLUMN match_consents.status IS
  'absent=none；granted=同意；revoked=已撤回（停止更新、已有派生保留、该对话动态冻结）。';

-- 同意审计：只在状态实际变化（granted<->revoked）时追加，不随重复 PUT/DELETE 追加。
CREATE TABLE consent_events (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  conversation_id uuid NOT NULL,
  user_id         uuid NOT NULL,
  action          text NOT NULL CHECK (action IN ('granted', 'revoked')),
  occurred_at     timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT consent_events_participant_fk
    FOREIGN KEY (conversation_id, user_id)
    REFERENCES conversation_participants (conversation_id, user_id) ON DELETE RESTRICT
);

CREATE INDEX consent_events_conversation_time_idx ON consent_events (conversation_id, occurred_at);
CREATE INDEX consent_events_user_time_idx ON consent_events (user_id, occurred_at);

-- =====================================================================
-- 6. 原始消息层（只有聊天模块读写）
-- =====================================================================

-- 原始聊天：不可编辑、不可删除（append-only）。只给聊天模块读；
-- 派生表只存消息 ID，不复制 body。client_message_id 用于发送幂等。
CREATE TABLE messages (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id   uuid NOT NULL REFERENCES conversations(id) ON DELETE RESTRICT,
  sender_user_id    uuid NOT NULL,
  seq               bigint NOT NULL CHECK (seq >= 1),
  body              text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 4000),
  client_message_id uuid,
  is_flagged        boolean NOT NULL DEFAULT false,
  flagged_reason    text,
  created_at        timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT messages_sender_participant_fk
    FOREIGN KEY (conversation_id, sender_user_id)
    REFERENCES conversation_participants (conversation_id, user_id) ON DELETE RESTRICT,
  CONSTRAINT messages_conversation_seq_key UNIQUE (conversation_id, seq),
  -- NULL 在 UNIQUE 约束中彼此不同：未带 client_message_id 的历史/种子消息不冲突。
  CONSTRAINT messages_client_idempotency_key UNIQUE (conversation_id, sender_user_id, client_message_id),
  CONSTRAINT messages_flagged_consistency CHECK (is_flagged = (flagged_reason IS NOT NULL))
);

CREATE INDEX messages_conversation_created_idx ON messages (conversation_id, created_at);

COMMENT ON TABLE messages IS
  '原始层。禁止 UPDATE/DELETE（触发器）；派生层不复制原文。';

-- =====================================================================
-- 7. 好友关系（双向确认；与匹配同意是两套独立同意）
-- =====================================================================

CREATE TABLE friend_links (
  id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id      uuid NOT NULL REFERENCES conversations(id) ON DELETE RESTRICT,
  requested_by_user_id uuid NOT NULL,
  requested_at         timestamptz NOT NULL DEFAULT now(),
  accepted_by_user_id  uuid,
  accepted_at          timestamptz,
  status               text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'friends')),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT friend_links_conversation_key UNIQUE (conversation_id),
  CONSTRAINT friend_links_requester_participant_fk
    FOREIGN KEY (conversation_id, requested_by_user_id)
    REFERENCES conversation_participants (conversation_id, user_id) ON DELETE RESTRICT,
  CONSTRAINT friend_links_acceptor_participant_fk
    FOREIGN KEY (conversation_id, accepted_by_user_id)
    REFERENCES conversation_participants (conversation_id, user_id) ON DELETE RESTRICT,
  CONSTRAINT friend_links_state_consistent CHECK (
    (status = 'friends') = (accepted_by_user_id IS NOT NULL AND accepted_at IS NOT NULL)
    AND (accepted_by_user_id IS NULL OR accepted_by_user_id <> requested_by_user_id)
  )
);

CREATE INDEX friend_links_requester_idx ON friend_links (requested_by_user_id, status);
CREATE INDEX friend_links_acceptor_idx ON friend_links (accepted_by_user_id, status);

COMMENT ON TABLE friend_links IS
  '每对会话最多一条：pending（一方发起）→ friends（另一方确认，accepted_by 记录确认人）。成为好友后会话置顶、不淡化、双方退出推荐池。';

-- =====================================================================
-- 8. 派生层：每日特征、画像证据、画像快照、会话动态
-- =====================================================================

-- 每日会话特征：(conversation_id, feature_date) 唯一，保证重跑幂等。
-- 只存行为统计与 LLM 结构化抽取（含证据消息 ID），不复制原文。
-- 只有「读取时 effective consent == true」才会创建/更新行；
-- 抽取只覆盖 created_at >= consent_epoch_started_at（= 当时的 effective_since）。
CREATE TABLE conversation_daily_features (
  id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id          uuid NOT NULL REFERENCES conversations(id) ON DELETE RESTRICT,
  feature_date             date NOT NULL,
  status                   text NOT NULL DEFAULT 'pending'
                           CHECK (status IN ('pending', 'extracted', 'partial', 'skipped', 'failed')),
  consent_epoch_started_at timestamptz,
  message_seq_from         bigint,
  message_seq_to           bigint,
  message_count            integer NOT NULL DEFAULT 0 CHECK (message_count >= 0),
  behavior                 jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(behavior) = 'object'),
  behavior_score           numeric(6, 5) CHECK (behavior_score BETWEEN 0 AND 1),
  extraction               jsonb CHECK (extraction IS NULL OR jsonb_typeof(extraction) = 'object'),
  quality_score            numeric(6, 5) CHECK (quality_score BETWEEN 0 AND 1),
  model_version            text,
  prompt_version           text,
  error                    text,
  job_run_id               uuid REFERENCES job_runs(id) ON DELETE SET NULL,
  processed_at             timestamptz,
  created_at               timestamptz NOT NULL DEFAULT now(),
  updated_at               timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT conversation_daily_features_conversation_date_key UNIQUE (conversation_id, feature_date),
  CONSTRAINT conversation_daily_features_seq_range CHECK (
    message_seq_from IS NULL OR message_seq_to IS NULL OR message_seq_from <= message_seq_to
  ),
  CONSTRAINT conversation_daily_features_epoch_required CHECK (
    status NOT IN ('extracted', 'partial') OR consent_epoch_started_at IS NOT NULL
  ),
  CONSTRAINT conversation_daily_features_extracted_shape CHECK (
    status <> 'extracted' OR extraction IS NOT NULL
  )
);

COMMENT ON TABLE conversation_daily_features IS
  '每日特征（计划书 4 的「唯一键（会话, 日期）」）。feature_date 为 Asia/Shanghai 自然日；status=skipped 表示当日无合格消息（含被 epoch 过滤）。';
COMMENT ON COLUMN conversation_daily_features.consent_epoch_started_at IS
  '计算时使用的 effective_since（= max(双方 granted_at)）；早于它的消息不进入行为统计与抽取。';
COMMENT ON COLUMN conversation_daily_features.behavior_score IS
  'A_d：当日行为互动分（0..1）；沉默日可记 0 或该行缺失。';
COMMENT ON COLUMN conversation_daily_features.quality_score IS
  'L_d：当日 LLM 对话质量分（0..1，置信度加权）；仅在成功抽取时存在。';
COMMENT ON COLUMN conversation_daily_features.extraction IS
  'LLM 校验后的结构化输出：observations / conversation_state / topics；不含消息原文。';

CREATE INDEX conversation_daily_features_date_idx ON conversation_daily_features (feature_date);
CREATE INDEX conversation_daily_features_job_idx ON conversation_daily_features (job_run_id);

-- 画像证据：每条可追溯来源；append-only，不存原文；不因撤回而删除/停用。
CREATE TABLE profile_observations (
  id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id              uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  dimension_key        text NOT NULL REFERENCES dimension_defs(key) ON DELETE RESTRICT,
  value                jsonb NOT NULL CHECK (jsonb_typeof(value) IN ('number', 'array', 'string', 'boolean')),
  kind                 text NOT NULL CHECK (
                         kind IN (
                           'questionnaire_answer', 'seed', 'behavior_signal',
                           'stated_value', 'trait_hint', 'interest_signal', 'style_signal', 'state_signal',
                           'inferred_signal'
                         )
                       ),
  confidence           numeric(4, 3) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  observed_on          date NOT NULL,
  source_kind          text NOT NULL CHECK (source_kind IN ('questionnaire', 'chat', 'behavior', 'seed')),
  source_answer_id     uuid REFERENCES question_answers(id) ON DELETE RESTRICT,
  conversation_id      uuid REFERENCES conversations(id) ON DELETE RESTRICT,
  evidence_message_ids uuid[] NOT NULL DEFAULT '{}'::uuid[],
  feature_id           uuid REFERENCES conversation_daily_features(id) ON DELETE RESTRICT,
  job_run_id           uuid REFERENCES job_runs(id) ON DELETE SET NULL,
  model_version        text,
  active               boolean NOT NULL DEFAULT true,
  created_at           timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT profile_observations_source_shape CHECK (
    (source_kind = 'questionnaire' AND source_answer_id IS NOT NULL AND conversation_id IS NULL AND feature_id IS NULL)
    OR (source_kind = 'chat' AND conversation_id IS NOT NULL AND source_answer_id IS NULL)
    OR (source_kind = 'behavior' AND conversation_id IS NOT NULL AND source_answer_id IS NULL)
    OR (source_kind = 'seed' AND source_answer_id IS NULL AND conversation_id IS NULL AND feature_id IS NULL)
  ),
  CONSTRAINT profile_observations_chat_requires_evidence CHECK (
    source_kind <> 'chat' OR cardinality(evidence_message_ids) > 0
  ),
  CONSTRAINT profile_observations_questionnaire_no_messages CHECK (
    source_kind <> 'questionnaire' OR cardinality(evidence_message_ids) = 0
  ),
  CONSTRAINT profile_observations_seed_no_source CHECK (
    source_kind <> 'seed' OR (cardinality(evidence_message_ids) = 0 AND source_answer_id IS NULL AND conversation_id IS NULL)
  )
);

COMMENT ON TABLE profile_observations IS
  '画像证据（派生层，append-only）。撤回同意不会删除或停用已生成证据；低置信度影子证据以 active=false 写入（不参与聚合/匹配），之后不再变更。';
COMMENT ON COLUMN profile_observations.active IS
  'true=参与画像聚合/匹配；false=影子/不参与（写入时决定，不可修改）。撤回同意不改变该字段。';
COMMENT ON COLUMN profile_observations.kind IS
  '问卷/seed/行为：questionnaire_answer / seed / behavior_signal；LLM 抽取（算法侧约定）：stated_value / trait_hint / interest_signal / style_signal / state_signal（与维度 family 对应）；inferred_signal 预留。';
COMMENT ON COLUMN profile_observations.value IS
  '48h 算法只写入 scalar 数值（归一化到维度 [value_min,value_max]，通常 [0,1]）；array/string 预留，不入画像聚合。';
COMMENT ON COLUMN profile_observations.evidence_message_ids IS
  '证据消息 ID 列表（只存 ID，不存原文）；触发器校验这些消息属于 conversation_id。';

CREATE INDEX profile_observations_user_dim_active_idx
  ON profile_observations (user_id, dimension_key)
  WHERE active;
CREATE INDEX profile_observations_user_observed_idx ON profile_observations (user_id, observed_on DESC);
CREATE INDEX profile_observations_conversation_idx
  ON profile_observations (conversation_id)
  WHERE conversation_id IS NOT NULL;
CREATE INDEX profile_observations_feature_idx
  ON profile_observations (feature_id)
  WHERE feature_id IS NOT NULL;
-- 问卷重算幂等：同一回答 + 同一维度只写一条。
CREATE UNIQUE INDEX profile_observations_questionnaire_uq
  ON profile_observations (user_id, source_answer_id, dimension_key)
  WHERE source_kind = 'questionnaire';

-- 画像快照（物化）：每个用户一行。稀疏画像用 JSONB（long_term / short_term），
-- summary 只含覆盖率/置信度与公开摘要（public_tags / public_line）。
CREATE TABLE user_profiles (
  user_id         uuid PRIMARY KEY REFERENCES users(id) ON DELETE RESTRICT,
  long_term       jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(long_term) = 'object'),
  short_term      jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(short_term) = 'object'),
  summary         jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(summary) = 'object'),
  version         integer NOT NULL DEFAULT 1 CHECK (version >= 1),
  computed_at     timestamptz,
  last_job_run_id uuid REFERENCES job_runs(id) ON DELETE SET NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

COMMENT ON COLUMN user_profiles.long_term IS
  '稀疏画像：{ "<dimension_key>": {"value": ..., "confidence": 0..1, "n_obs": int, "updated_at": "YYYY-MM-DD"} }';
COMMENT ON COLUMN user_profiles.short_term IS
  '短期状态：{"value": ..., "confidence": 0..1, "half_life_days": int, "updated_at": "YYYY-MM-DD"}；缺失维度不当作 0。';
COMMENT ON COLUMN user_profiles.summary IS
  '{"coverage": 0..1, "mean_confidence": 0..1, "public_tags": string[], "public_line": string}；对外只暴露 public_tags / public_line。';

-- 会话动态强度：每个会话一行；只用于会话列表卡片的排序与透明度。
-- 撤回同意后冻结：is_frozen=true，presence/opacity/order_key 保持在最后一次结算结果。
-- 对外 API 只暴露 presence / opacity；order_key、a7、l7、inputs 均为内部字段。
CREATE TABLE conversation_dynamics (
  conversation_id   uuid PRIMARY KEY REFERENCES conversations(id) ON DELETE RESTRICT,
  computed_for_date date NOT NULL,
  window_start_date date NOT NULL,
  window_end_date   date NOT NULL,
  presence          numeric(6, 5) NOT NULL CHECK (presence > 0 AND presence <= 1),
  opacity           numeric(6, 5) NOT NULL CHECK (opacity > 0 AND opacity <= 1),
  order_key         numeric(10, 6) NOT NULL,
  a7                numeric(6, 5) CHECK (a7 BETWEEN 0 AND 1),
  l7                numeric(6, 5) CHECK (l7 BETWEEN 0 AND 1),
  inputs            jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(inputs) = 'object'),
  is_frozen         boolean NOT NULL DEFAULT false,
  frozen_at         timestamptz,
  algo_version      text NOT NULL,
  job_run_id        uuid REFERENCES job_runs(id) ON DELETE SET NULL,
  computed_at       timestamptz NOT NULL DEFAULT now(),
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT conversation_dynamics_window CHECK (
    window_start_date <= window_end_date AND window_end_date < computed_for_date
  ),
  CONSTRAINT conversation_dynamics_frozen_consistency CHECK (is_frozen = (frozen_at IS NOT NULL))
);

COMMENT ON TABLE conversation_dynamics IS
  '会话动态（仅作用于会话列表卡片）。presence>0、opacity>0 为硬约束（淡化有地板、绝不自动消失）。撤回同意 → is_frozen=true；结算不再更新；重新同意后的下一次结算可恢复更新并清除冻结。';
COMMENT ON COLUMN conversation_dynamics.order_key IS
  '服务端排序键（通常由 presence 与少量 tie-breaker 派生，或等于 presence）。不对外暴露；每用户的实际展示顺序还受好友置顶、hidden/ended 过滤影响，读取时计算。';
COMMENT ON COLUMN conversation_dynamics.inputs IS
  '组成明细：A7/L7/recency/mutual/silent_days/grace/参数与特征快照等；不对外暴露。';

CREATE INDEX conversation_dynamics_computed_idx ON conversation_dynamics (computed_for_date);

-- =====================================================================
-- 9. 推荐曝光、话题、安全事件、埋点
-- =====================================================================

-- 推荐曝光：每次生成推荐列表写入一批（同一 batch_id）；记录名次、理由与内部特征快照。
-- reasons 为对外可见的模板理由快照；feature_snapshot 仅供内部评估，绝不进入公开 DTO。
CREATE TABLE recommendation_impressions (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  batch_id          uuid NOT NULL,
  user_id           uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  candidate_user_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  impression_date   date NOT NULL,
  rank              integer NOT NULL CHECK (rank >= 1),
  reasons           jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(reasons) = 'array'),
  feature_snapshot  jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(feature_snapshot) = 'object'),
  algorithm_version text NOT NULL,
  created_at        timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT recommendation_impressions_not_self CHECK (user_id <> candidate_user_id),
  CONSTRAINT recommendation_impressions_batch_candidate_key UNIQUE (batch_id, user_id, candidate_user_id),
  CONSTRAINT recommendation_impressions_batch_rank_key UNIQUE (batch_id, user_id, rank)
);

CREATE INDEX recommendation_impressions_user_date_idx
  ON recommendation_impressions (user_id, impression_date DESC, rank);
CREATE INDEX recommendation_impressions_batch_idx ON recommendation_impressions (batch_id);

COMMENT ON COLUMN recommendation_impressions.reasons IS
  '公开理由快照：[{"type": "common"|"complement", "label": "短标签", "text": "模板句"}]；不含数值、答案、敏感维度。';
COMMENT ON COLUMN recommendation_impressions.feature_snapshot IS
  '内部特征/分值快照（仅离线评估与调试用）；任何公开接口都不得返回。';

-- 开场话题：首次打开会话时生成一次（2~3 条）；batch_no/position 稳定有序。
CREATE TABLE topic_suggestions (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id       uuid NOT NULL REFERENCES conversations(id) ON DELETE RESTRICT,
  batch_no              integer NOT NULL DEFAULT 1 CHECK (batch_no >= 1),
  position              smallint NOT NULL CHECK (position BETWEEN 1 AND 5),
  text                  text NOT NULL CHECK (char_length(text) BETWEEN 1 AND 200),
  kind                  text NOT NULL DEFAULT 'shared' CHECK (kind IN ('shared', 'complement', 'template')),
  source_dimension_keys text[] NOT NULL DEFAULT '{}'::text[],
  generated_by          text NOT NULL DEFAULT 'template' CHECK (generated_by IN ('template', 'llm')),
  model_version         text,
  active                boolean NOT NULL DEFAULT true,
  first_shown_at        timestamptz,
  created_at            timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT topic_suggestions_conversation_batch_position_key UNIQUE (conversation_id, batch_no, position)
);

CREATE INDEX topic_suggestions_active_idx ON topic_suggestions (conversation_id) WHERE active;

-- 安全事件：屏蔽 / 举报 / 隐藏 / 结束 / 恢复。屏蔽与举报可单独查询（active block 视图）。
CREATE TABLE safety_events (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  event_type      text NOT NULL CHECK (event_type IN ('block', 'report', 'hide', 'end', 'restore')),
  actor_user_id   uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  target_user_id  uuid REFERENCES users(id) ON DELETE RESTRICT,
  conversation_id uuid REFERENCES conversations(id) ON DELETE RESTRICT,
  reason_code     text CHECK (reason_code IS NULL OR char_length(reason_code) BETWEEN 1 AND 40),
  reason_text     text CHECK (reason_text IS NULL OR char_length(reason_text) <= 1000),
  status          text NOT NULL DEFAULT 'recorded'
                  CHECK (status IN ('recorded', 'active', 'reviewing', 'resolved', 'dismissed')),
  client_event_id uuid,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT safety_events_not_self CHECK (target_user_id IS NULL OR actor_user_id <> target_user_id),
  CONSTRAINT safety_events_has_subject CHECK (target_user_id IS NOT NULL OR conversation_id IS NOT NULL),
  CONSTRAINT safety_events_block_requires_target CHECK (event_type <> 'block' OR target_user_id IS NOT NULL),
  CONSTRAINT safety_events_report_requires_target CHECK (event_type <> 'report' OR target_user_id IS NOT NULL),
  CONSTRAINT safety_events_visibility_requires_conversation CHECK (
    event_type NOT IN ('hide', 'end', 'restore') OR conversation_id IS NOT NULL
  )
);

CREATE INDEX safety_events_actor_idx ON safety_events (actor_user_id, event_type, created_at DESC);
CREATE INDEX safety_events_target_idx ON safety_events (target_user_id, event_type, created_at DESC);
CREATE INDEX safety_events_conversation_idx ON safety_events (conversation_id, created_at DESC);
-- 同一对用户的 active block 只保留一条；重复屏蔽按幂等处理。
CREATE UNIQUE INDEX safety_events_active_block_uq
  ON safety_events (actor_user_id, target_user_id)
  WHERE event_type = 'block' AND status IN ('active', 'reviewing');
-- 客户端重试幂等（举报/屏蔽带 client_event_id 时）。
CREATE UNIQUE INDEX safety_events_client_event_uq
  ON safety_events (actor_user_id, client_event_id)
  WHERE client_event_id IS NOT NULL;

-- 最小埋点：只记录事件名与少量非敏感属性；禁止写消息正文/问卷答案/匹配分值。
CREATE TABLE analytics_events (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  event_name      text NOT NULL CHECK (event_name ~ '^[a-z][a-z0-9_]*$'),
  user_id         uuid REFERENCES users(id) ON DELETE SET NULL,
  conversation_id uuid REFERENCES conversations(id) ON DELETE SET NULL,
  peer_user_id    uuid REFERENCES users(id) ON DELETE SET NULL,
  logical_date    date,
  properties      jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(properties) = 'object'),
  created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX analytics_events_name_time_idx ON analytics_events (event_name, created_at DESC);
CREATE INDEX analytics_events_user_time_idx ON analytics_events (user_id, created_at DESC);

COMMENT ON COLUMN analytics_events.properties IS
  '仅允许非敏感属性（如 consent 状态、卡片排序变化标记、来源页面）；禁止聊天正文、问卷答案、匹配分值、敏感画像维度。';

-- =====================================================================
-- 10. 视图（读取逻辑辅助）
-- =====================================================================

-- 同意状态：effective = 双方均 granted；effective_since = 双方最近 granted_at 的较大者。
-- absent/none 等价于 false；任一 revoked → effective=false。
CREATE VIEW conversation_consent_status AS
SELECT
  c.id AS conversation_id,
  c.user_low_id,
  c.user_high_id,
  COALESCE(cl.status, 'none') AS low_status,
  COALESCE(ch.status, 'none') AS high_status,
  COALESCE(cl.status = 'granted' AND ch.status = 'granted', false) AS effective,
  CASE
    WHEN cl.status = 'granted' AND ch.status = 'granted'
    THEN GREATEST(cl.granted_at, ch.granted_at)
  END AS effective_since,
  COALESCE(cl.status = 'revoked' OR ch.status = 'revoked', false) AS any_revoked
FROM conversations c
LEFT JOIN match_consents cl
  ON cl.conversation_id = c.id AND cl.user_id = c.user_low_id
LEFT JOIN match_consents ch
  ON ch.conversation_id = c.id AND ch.user_id = c.user_high_id;

COMMENT ON VIEW conversation_consent_status IS
  '读取侧门控快照：任何抽取/结算/匹配读对话前必须检查 effective = true；抽取/e eligibility 由 effective_since 决定。';

-- 当前生效的屏蔽对（任一方向）。
CREATE VIEW active_blocks AS
SELECT actor_user_id, target_user_id, created_at AS blocked_at
FROM safety_events
WHERE event_type = 'block' AND status IN ('active', 'reviewing');

-- 好友状态：none（无记录）/ pending / friends。
CREATE VIEW conversation_friend_status AS
SELECT
  c.id AS conversation_id,
  COALESCE(fl.status, 'none') AS status,
  fl.requested_by_user_id,
  fl.accepted_by_user_id,
  fl.requested_at,
  fl.accepted_at,
  fl.id AS friend_link_id
FROM conversations c
LEFT JOIN friend_links fl ON fl.conversation_id = c.id;

-- =====================================================================
-- 11. 触发器（不变量保护）
-- =====================================================================

-- 11.1 updated_at 自动维护
CREATE TRIGGER users_set_updated_at BEFORE UPDATE ON users
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER auth_credentials_set_updated_at BEFORE UPDATE ON auth_credentials
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER dimension_defs_set_updated_at BEFORE UPDATE ON dimension_defs
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER question_nodes_set_updated_at BEFORE UPDATE ON question_nodes
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER user_expectations_set_updated_at BEFORE UPDATE ON user_expectations
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER user_matching_preferences_set_updated_at BEFORE UPDATE ON user_matching_preferences
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER app_settings_set_updated_at BEFORE UPDATE ON app_settings
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER match_consents_set_updated_at BEFORE UPDATE ON match_consents
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER friend_links_set_updated_at BEFORE UPDATE ON friend_links
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER conversation_daily_features_set_updated_at BEFORE UPDATE ON conversation_daily_features
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER user_profiles_set_updated_at BEFORE UPDATE ON user_profiles
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER conversation_dynamics_set_updated_at BEFORE UPDATE ON conversation_dynamics
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();
CREATE TRIGGER safety_events_set_updated_at BEFORE UPDATE ON safety_events
  FOR EACH ROW EXECUTE FUNCTION tg_set_updated_at();

-- 11.2 追加型 / 不可变表
CREATE TRIGGER question_answers_immutable BEFORE UPDATE OR DELETE ON question_answers
  FOR EACH ROW EXECUTE FUNCTION tg_forbid_row_mutation();
CREATE TRIGGER messages_immutable BEFORE UPDATE OR DELETE ON messages
  FOR EACH ROW EXECUTE FUNCTION tg_forbid_row_mutation();
CREATE TRIGGER consent_events_immutable BEFORE UPDATE OR DELETE ON consent_events
  FOR EACH ROW EXECUTE FUNCTION tg_forbid_row_mutation();
CREATE TRIGGER profile_observations_immutable BEFORE UPDATE OR DELETE ON profile_observations
  FOR EACH ROW EXECUTE FUNCTION tg_forbid_row_mutation();

-- 11.3 会话创建自动建立两个参与者；参与者必须是会话的两名用户之一
CREATE FUNCTION tg_conversation_create_participants() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO conversation_participants (conversation_id, user_id)
  VALUES (NEW.id, NEW.user_low_id), (NEW.id, NEW.user_high_id);
  RETURN NEW;
END;
$$;

CREATE TRIGGER conversations_create_participants AFTER INSERT ON conversations
  FOR EACH ROW EXECUTE FUNCTION tg_conversation_create_participants();

CREATE FUNCTION tg_validate_participant_membership() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM conversations c
    WHERE c.id = NEW.conversation_id
      AND NEW.user_id IN (c.user_low_id, c.user_high_id)
  ) THEN
    RAISE EXCEPTION USING
      ERRCODE = '23514',
      MESSAGE = 'conversation participant must be one of the two users of the conversation';
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER conversation_participants_membership
  BEFORE INSERT OR UPDATE OF user_id ON conversation_participants
  FOR EACH ROW EXECUTE FUNCTION tg_validate_participant_membership();

-- 11.4 撤回同意 → 立即冻结该会话动态
CREATE FUNCTION tg_freeze_dynamics_on_revocation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status = 'revoked' AND OLD.status = 'granted' THEN
    UPDATE conversation_dynamics
       SET is_frozen = true, frozen_at = now(), updated_at = now()
     WHERE conversation_id = NEW.conversation_id
       AND is_frozen = false;
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER match_consents_freeze_dynamics
  AFTER UPDATE OF status ON match_consents
  FOR EACH ROW EXECUTE FUNCTION tg_freeze_dynamics_on_revocation();

-- 11.5 会话动态的同意门控：
--   * 没有 effective consent 时不能 INSERT；
--   * effective consent 缺失时只允许冻结/簿记，禁止改 presence/opacity/order_key/窗口/输入；
--   * 冻结状态下不允许「解冻」除非 effective consent 已恢复（解冻发生在下一次结算）。
CREATE FUNCTION tg_guard_dynamics_consent() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  eff boolean;
BEGIN
  SELECT v.effective INTO eff
    FROM conversation_consent_status v
   WHERE v.conversation_id = NEW.conversation_id;

  IF eff IS TRUE THEN
    RETURN NEW;
  END IF;

  IF TG_OP = 'INSERT' THEN
    RAISE EXCEPTION USING
      ERRCODE = '23514',
      MESSAGE = 'conversation_dynamics cannot be created without effective consent';
  END IF;

  IF OLD.is_frozen AND NOT NEW.is_frozen THEN
    RAISE EXCEPTION USING
      ERRCODE = '23514',
      MESSAGE = 'conversation_dynamics cannot be unfrozen while effective consent is absent';
  END IF;

  IF NEW.presence IS DISTINCT FROM OLD.presence
     OR NEW.opacity IS DISTINCT FROM OLD.opacity
     OR NEW.order_key IS DISTINCT FROM OLD.order_key
     OR NEW.a7 IS DISTINCT FROM OLD.a7
     OR NEW.l7 IS DISTINCT FROM OLD.l7
     OR NEW.computed_for_date IS DISTINCT FROM OLD.computed_for_date
     OR NEW.window_start_date IS DISTINCT FROM OLD.window_start_date
     OR NEW.window_end_date IS DISTINCT FROM OLD.window_end_date
     OR NEW.inputs IS DISTINCT FROM OLD.inputs
     OR NEW.algo_version IS DISTINCT FROM OLD.algo_version
  THEN
    RAISE EXCEPTION USING
      ERRCODE = '23514',
      MESSAGE = 'conversation_dynamics is frozen while effective consent is absent';
  END IF;

  RETURN NEW;
END;
$$;

CREATE TRIGGER conversation_dynamics_guard
  BEFORE INSERT OR UPDATE ON conversation_dynamics
  FOR EACH ROW EXECUTE FUNCTION tg_guard_dynamics_consent();

-- 11.6 画像证据的 evidence_message_ids 必须存在且属于同一个 conversation_id
CREATE FUNCTION tg_validate_observation_messages() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  bad integer;
BEGIN
  IF cardinality(NEW.evidence_message_ids) = 0 THEN
    RETURN NEW;
  END IF;
  IF NEW.conversation_id IS NULL THEN
    RAISE EXCEPTION USING
      ERRCODE = '23514',
      MESSAGE = 'evidence_message_ids requires conversation_id';
  END IF;
  SELECT count(*) INTO bad
    FROM unnest(NEW.evidence_message_ids) AS mid
   WHERE NOT EXISTS (
     SELECT 1 FROM messages m
      WHERE m.id = mid AND m.conversation_id = NEW.conversation_id
   );
  IF bad > 0 THEN
    RAISE EXCEPTION USING
      ERRCODE = '23503',
      MESSAGE = format('%s evidence_message_ids do not belong to conversation %s',
                       bad, NEW.conversation_id);
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER profile_observations_validate_messages
  BEFORE INSERT ON profile_observations
  FOR EACH ROW EXECUTE FUNCTION tg_validate_observation_messages();

-- 11.7 会话参与者状态变化时更新 state_changed_at
CREATE FUNCTION tg_participant_state_changed() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.state IS DISTINCT FROM OLD.state THEN
    NEW.state_changed_at := now();
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER conversation_participants_state_changed
  BEFORE UPDATE OF state ON conversation_participants
  FOR EACH ROW EXECUTE FUNCTION tg_participant_state_changed();

COMMIT;

-- =====================================================================
-- 附：关键读取逻辑（非 DDL，供实现与测试对齐；详见 data-model.md §5）
-- =====================================================================
-- A. 有效同意：
--    SELECT effective, effective_since
--      FROM conversation_consent_status WHERE conversation_id = $1;
--
-- B. 某日可抽取消息（结算时）：
--    SELECT m.*
--      FROM messages m
--      JOIN conversation_consent_status ccs ON ccs.conversation_id = m.conversation_id
--     WHERE m.conversation_id = $1
--       AND ccs.effective
--       AND m.created_at >= ccs.effective_since
--       AND m.created_at >= ($2::date AT TIME ZONE 'Asia/Shanghai')
--       AND m.created_at <  (($2::date + 1) AT TIME ZONE 'Asia/Shanghai')
--     ORDER BY m.seq;
--    （$2 = feature_date；时区按 Asia/Shanghai 自然日切分）
--
-- C. 会话列表（某用户，state=active）：
--    SELECT c.id, p.state, d.presence, d.opacity, d.order_key,
--           (fl.status = 'friends') AS is_friend
--      FROM conversations c
--      JOIN conversation_participants p ON p.conversation_id = c.id AND p.user_id = $1
--      LEFT JOIN conversation_dynamics d ON d.conversation_id = c.id
--      LEFT JOIN friend_links fl ON fl.conversation_id = c.id
--     WHERE p.state = 'active'
--     ORDER BY (fl.status = 'friends') DESC,
--              COALESCE(d.is_frozen, false) DESC NULLS LAST,
--              COALESCE(d.order_key, 1.0) DESC,
--              c.id;  -- 实际排序键与 grace/frozen 展示规则以 API 契约与算法参数为准
-- =====================================================================
