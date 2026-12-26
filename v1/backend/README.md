# pi-love v1 backend

Starlette + stdlib `sqlite3` implementation of `docs/v1/CONTRACT.md` §1–§5, plus
SPA static hosting for `v1/web/`. No pip installs / FastAPI / SQLAlchemy /
Postgres / Docker required.

## Run

From the repository root (`pi-love/`):

```powershell
python v1/run.py            # http://127.0.0.1:8000/ ; first start creates+seeds the DB
```

Environment (read by `v1/run.py` / `create_app()`):

| variable | default | meaning |
| --- | --- | --- |
| `PI_LOVE_PORT` | `8000` | listen port |
| `PI_LOVE_DB_PATH` | `v1/data/v1.sqlite3` | SQLite file (use a path inside the workspace) |
| `PI_LOVE_SEED_ON_START` | `1` | first start (empty DB) creates schema + 10 demo accounts + seed conversations + initial settlement; existing DB is never re-seeded |
| `PI_LOVE_ENABLE_DEMO_LOGIN` | `1` | set `0` to disable `POST /api/auth/demo` (seed accounts can still use password login) |
| `PI_LOVE_LLM_*` | empty | passed through to `v1.engine`'s optional extraction provider (unset = local deterministic extraction) |

Demo accounts: `lin, zhou, su, lu, xu, gu, bai, wen, jiang, chen` (all
`is_admin=1`, password `pilove-demo-2026`, emails `<id>@demo.pilove.local`).

## Self-test

```powershell
python -m unittest discover -s v1/backend/tests -t . -v
```

`tests/test_backend.py` uses `starlette.testclient.TestClient` + `unittest`
against a private SQLite file under `.tmp/` and resets the demo state before
each test. It currently has 28 test methods / ~500 assertions covering auth
(register/login/demo/logout), questionnaire shape + validation + lock,
recommendations red-line scan, conversations/messages polling/idempotency,
account-level matching toggle (default on) + opt-out, one-sided profile update,
both-on dynamics, re-enable backfill, legacy alias,
friendship (request/accept/cancel/decline/auto-accept) incl. friend hide/end
409, hide/restore/end, blocks/reports, relationship expectation + matching
preference, topics, settlement idempotency, time travel (+1 day makes the
low-activity card fade, high-activity stays high), reset session invalidation,
admin permissions, non-participant 404s and static/API 404 behaviour.

## Modules

| file | responsibility |
| --- | --- |
| `app.py` | `create_app()`; all `/api/*` routes, auth cookie (`pilove_session`), error envelope `{error:{code,message}}`, static hosting (`/` → `v1/web/index.html`, SPA fallback, `/api/*` never falls back), admin endpoints |
| `db.py` | SQLite schema (WAL, foreign keys), settings (`logical_date`, `seeded_at`), logical clock (`logical_date + local HH:MM:SS`, naive ISO strings), id/json helpers |
| `security.py` | PBKDF2 password hashing, session tokens (only SHA-256 hash stored), SVG avatar rendering |
| `services.py` | domain rules: cards/matching switch/friendship/visibility, recommendation gate, engine call orchestration, settlement persistence (profiles/features/dynamics/jobs), admin state/export |
| `seed.py` | CONTRACT §7.1 seed: 10 accounts + 11-question answers + profiles via `v1.engine`, 4 conversations (`c_lin_zhou` high activity, `c_lin_su` low activity, `c_lin_lu` normal active, `c_lin_xu` friend), messages relative to the seed day, matching default on, initial settlement |
| `engine_bridge.py` | **only** place that imports `v1.engine` (CONTRACT §9): `question_seed`, `build_and_serialize_profile`, `profile_public_summary`, `rank_candidates`, `recommend_detail`, `run_day`, `card_dynamics`, `suggest_topics`, `extract_for_day`. No algorithm logic is duplicated here. |
| `sanitize.py` | public-response forbidden-key scanner (`scan_public`); every public JSON response is scanned and a leak is turned into a 500 instead of being emitted (admin endpoints excluded) |

## Runtime notes / known deviations

- **Auth**: HttpOnly `pilove_session` cookie (SameSite=Lax), not Bearer JWT.
- **Settlement persistence**: `POST /api/admin/settlement` calls
  `v1.engine.run_day`; the returned `profiles` (incl. `settled_days`),
  `features` and `dynamics` are persisted verbatim into
  `user_profiles` / `conversation_daily_features` / `conversation_dynamics`
  (upserts; existing derivation rows are never deleted). Matching is an
  account-level opt-out switch (`users.match_enabled`, default 1); any enabled
  participant makes the conversation eligible, but profile updates are only
  persisted for enabled users and dynamics only when both are enabled. Turning
  matching back on backfills the settlement window (`T-7..T-1`). Old features/
  observations/dynamics are never deleted. Backend pre-calls
  `extract_for_day` for new / same-epoch partial-failed dates in the window and
  passes `extractions` to `run_day`; `run_day` may still auto-extract for new dates.
- **Job outcomes/counts**: outcomes use canonical `SettlementConversationOutcome`
  only (`processed | skipped_no_messages | skipped_not_effective | frozen | failed`).
  `job.counts` exposes the five canonical counts at the TOP level plus
  `conversations_total` and `outcome_totals`; internal engine counters (without
  internal status names) live under `counts.diagnostics`.
- **`skipped_no_messages`** appears when a conversation with at least one enabled
  participant has no
  eligible messages and no features in the `T-7..T-1` window (e.g., a brand-new
  conversation with default-on matching and no messages, settled before any
  messages; or after travelling far enough that the window has moved past all
  seeded data).
- **`dynamics.state`** (Lead-confirmed): no row = `default`; row not frozen =
  `active`; legacy frozen data = `frozen`; friend display override = `friend`
  (presence/opacity 1.0, pinned; no write-back to the table). `card_dynamics`
  is called for every card; its optional display-layer recency boost when the
  latest message is newer than the settled day is engine behaviour (stored
  dynamics/job data are unchanged).
- **Hidden/ended**: `ended` cannot send (409 `invalid_state_transition`);
  `hidden` can send and remains readable via direct link; friend conversations
  can be neither hidden nor ended (409); `restore` is idempotent (200).
- **Blocks/reports**: block pairs are excluded from recommendations both ways;
  reports only exclude the reporter's target from the reporter's own
  recommendations. Blocking never changes matching/dynamics, never forbids
  sending and never hides the conversation. Direct `POST /blocks` for a self or
  unknown user → 422 / 404.
- **Question answers**: validated against `engine.question_seed()` (types/ranges,
  options, min/max selects); stored atomically with the profile; one submission
  only (`409 answers_locked`); open-text is stored but never passed to the
  algorithm layer.
- **Static**: `GET /` → `v1/web/index.html`, any non-`/api/*` GET serves the file
  under `v1/web/` when present else falls back to `index.html`; unknown
  `/api/*` → JSON 404 (`not_found`) without SPA fallback.
- No production hardening (CSRF/rate limiting/email reset) by design for v1.

## Algorithm debugging console (Lab, v1.1 — `docs/v1/LAB.md`)

Admin-only debug API + static console.  Everything here is **strictly admin-only**
(no session → `401 unauthenticated`, non-admin → `403 admin_required`, checked
before body validation) and lives in `lab.py`; public DTO builders and
`sanitize.py` are untouched.  Internal values (raw answers, dimension
values/confidence, scores, gate reasons) are only returned by these endpoints.

| endpoint | notes |
| --- | --- |
| `GET /api/admin/lab/meta` | `logical_date` (backend) + engine `engine`, `question_count` 11, `outcome_values`, `config` (all LAB §1.1 keys + `default_opacity`), `dimensions` (41 × `{key,label,family,layer,explainable,complement}`), `gate_reason_labels` (short codes + raw aliases) |
| `GET /api/admin/lab/users` | `{users:[…]}` with email + onboarding + `profile_entries/coverage/confidence` (0 when no profile) + expectation/preference |
| `GET /api/admin/lab/profile/{user_id}` | raw answers ordered by question id (Q01..; open-text included), full `profile.entries` (all dimensions, sorted by key), coverage/mean_confidence/profile_confidence, public summary, expectation, preference, `settled_days`; missing profile → empty/zero structures; unknown user → 404 `user_not_found` |
| `GET /api/admin/lab/recommendations?viewer=` | `{viewer,date,stated_similarity,stated_preference,plan,candidates}`. Same `profiles` + `GateContext` + `stated_similarity` + `today` as the public recommendation path; `plan.items` order equals public `/api/recommendations` order (asserted in tests); candidates cover every other user with a profile, sorted by `candidate_id`. Per candidate: `gate:{passed,reasons}` (`reasons` are `[{code,label}]` objects passed through from the engine, per Lead ruling), `score` (full `score_pair` internals) or `null`, `in_plan`, `mode`, public `reasons`, `excluded_reason` (first code string / `not_in_plan` / `no_profile`). `score.gate_reasons` and `plan.items[].gate_reasons` are code-string arrays. Unknown viewer → 404; no profile → 409 `profile_required`; missing viewer → 422 |
| `GET /api/admin/lab/conversations` | all conversations: users names, `is_friend`, `friend_state` (none/pending/friends), `consent_effective`, `states`, `has_dynamics`, card-view `presence/opacity/dynamics_state/computed_for_date` |
| `GET /api/admin/lab/conversation/{id}` | merged conversation/consent/dynamics/features/messages; `dynamics.stored` = parsed `data_json` or `null`, `dynamics.card` = card view (friend/default/active/frozen); `features` all persisted rows ascending by `feature_date` (parsed `data_json`); `messages` up to 500 by seq with `sender_name`, `day`, `eligible` (at least one participant matching on && day in `T-7..T-1`), plus `messages_truncated` / `message_total`; `window` = `{day: logical_date, start: T-7, end: T-1}`; unknown → 404 `conversation_not_found`; admin can read any conversation |
| `POST /api/admin/lab/extract` | body `{conversation_id, day?}`; `day` defaults to `logical_date` (normally outside the `T-7..T-1` window → `day_outside_window`); invalid date/missing id → 422, unknown conversation → 404. Ineligible responses are `200 {eligible:false, reason, provider:null, message_count:0, message_ids:[], raw:null, validation:null, persisted:false, note}` with `reason` in `conversation_not_effective` / `day_outside_window` / `no_eligible_messages` (the engine is **not** called). Eligible: messages of that day from participants with `created_at >= effective_since` → `provider` (`local`/`llm`), `raw` (no top-level `input_message_ids`), `validation:{ok,errors}`, `message_ids`, `message_count`, `persisted:false`. **Never writes to the DB** (tests compare the `/api/admin/export` snapshot before/after) |

Notes:
- `candidates[].gate.reasons` is passed through from `v1.engine.debug` as
  `[{code,label}]` objects (Lead ruling); `excluded_reason` is the first code
  string; `score.gate_reasons` / `plan.items[].gate_reasons` are code-string
  arrays; `meta.gate_reason_labels` maps codes/raw aliases to Chinese labels.
- All lab views are pure reads: no impressions/analytics rows, no job rows, no
  changes to profiles/dynamics/features. The engine side is
  `v1.engine.lab_meta()` / `profile_debug()` / `debug_recommendations()` /
  `extract_preview()` (v1/engine/debug.py), called through `engine_bridge` —
  no algorithm code in the backend.
- Static: `/lab.html`, `/css/lab.css`, `/js/lab.js` are served from `v1/web/`
  by the existing static handler; unknown non-`/api` paths still fall back to
  `index.html`, unknown `/api/*` stays JSON 404.

Lab self-tests live in `v1/backend/tests/test_lab.py` (admin 401/403 on all 7
endpoints, meta config+41 dimensions, users/profile incl. empty profile,
recommendations plan↔public↔engine consistency + gate failures + no side
effects, conversation stored/card/features/eligible, extract raw/validation +
ineligible reasons + DB snapshot unchanged, static `/lab.html` + public
cleanliness).
