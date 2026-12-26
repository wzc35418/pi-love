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
each test. It currently has 25 test methods / ~500 assertions covering auth
(register/login/demo/logout), questionnaire shape + validation + lock,
recommendations red-line scan, conversations/messages polling/idempotency,
single-sided/effective consent, withdrawal freeze + no deletion + re-consent,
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
| `services.py` | domain rules: cards/consent/friendship/visibility, recommendation gate, engine call orchestration, settlement persistence (profiles/features/dynamics/jobs), admin state/export |
| `seed.py` | CONTRACT §7.1 seed: 10 accounts + 11-question answers + profiles via `v1.engine`, 4 conversations (`c_lin_zhou` high activity, `c_lin_su` low activity, `c_lin_lu` single consent, `c_lin_xu` friend+effective), messages/consent timestamps relative to the seed day, initial settlement |
| `engine_bridge.py` | **only** place that imports `v1.engine` (CONTRACT §9): `question_seed`, `build_and_serialize_profile`, `profile_public_summary`, `rank_candidates`, `recommend_detail`, `run_day`, `card_dynamics`, `suggest_topics`, `extract_for_day`. No algorithm logic is duplicated here. |
| `sanitize.py` | public-response forbidden-key scanner (`scan_public`); every public JSON response is scanned and a leak is turned into a 500 instead of being emitted (admin endpoints excluded) |

## Runtime notes / known deviations

- **Auth**: HttpOnly `pilove_session` cookie (SameSite=Lax), not Bearer JWT.
- **Settlement persistence**: `POST /api/admin/settlement` calls
  `v1.engine.run_day`; the returned `profiles` (incl. `settled_days`),
  `features` and `dynamics` are persisted verbatim into
  `user_profiles` / `conversation_daily_features` / `conversation_dynamics`
  (upserts; existing derivation rows are never deleted). Old features/observations/
  dynamics are preserved on consent withdrawal (freeze only). Backend pre-calls
  `extract_for_day` for new / same-epoch partial-failed dates in the window and
  passes `extractions` to `run_day`; `run_day` may still auto-extract for new dates.
- **Job outcomes/counts**: outcomes use canonical `SettlementConversationOutcome`
  only (`processed | skipped_no_messages | skipped_not_effective | frozen | failed`).
  `job.counts` exposes the five canonical counts at the TOP level plus
  `conversations_total` and `outcome_totals`; internal engine counters (without
  internal status names) live under `counts.diagnostics`.
- **`skipped_no_messages`** appears when an effective conversation has no
  eligible messages and no features in the `T-7..T-1` window (e.g., a brand-new
  conversation with both consents granted and no messages, settled before any
  messages; or after travelling far enough that the window has moved past all
  seeded data).
- **`dynamics.state`** (Lead-confirmed): no row = `default`; row not frozen =
  `active`; withdrawn/frozen = `frozen`; friend display override = `friend`
  (presence/opacity 1.0, pinned; no write-back to the table). `card_dynamics`
  is called for every card; its optional display-layer recency boost when the
  latest message is newer than the settled day is engine behaviour (stored
  dynamics/job data are unchanged).
- **Hidden/ended**: `ended` cannot send (409 `invalid_state_transition`);
  `hidden` can send and remains readable via direct link; friend conversations
  can be neither hidden nor ended (409); `restore` is idempotent (200).
- **Blocks/reports**: block pairs are excluded from recommendations both ways;
  reports only exclude the reporter's target from the reporter's own
  recommendations. Blocking never changes consent/dynamics, never forbids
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
