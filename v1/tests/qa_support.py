"""Shared harness for the independent v1 QA suite.

Design notes
------------
* The suite drives the real ASGI app through Starlette's TestClient against a
  private temporary SQLite DB (``PI_LOVE_DB_PATH``), with seed on start.
* Every test starts from a freshly reset demo state (``POST /api/admin/reset``).
* Nothing here modifies implementation files; all state lives in a temp dir.
"""
from __future__ import annotations

import datetime as dt
import importlib
import json
import os
import re
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALGO_REF = ROOT / "prototype" / "algo_ref"
for _p in (str(ROOT), str(ALGO_REF)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DEMO_IDS = ("lin", "zhou", "su", "lu", "xu", "gu", "bai", "wen", "jiang", "chen")
DEMO_PASSWORD = "pilove-demo-2026"
VALID_EXPECTATIONS = ("open", "friend_only", "romance_only")
VALID_OUTCOMES = ("processed", "skipped_no_messages", "skipped_not_effective", "frozen", "failed")
VALID_DYNAMICS_STATES = ("default", "active", "frozen", "friend")
REASON_LABELS = {"common": "可能的共同点", "complement": "可能的互补点"}

# Keys that must never appear in public DTOs (contract §3/§4.2 & redline #1).
FORBIDDEN_KEYS = {
    "score", "match_score", "total_score", "confidence", "order_key", "rank_key",
    "a7", "l7", "likert_value", "dimension_key", "dimension_label", "answers", "answer",
}
FORBIDDEN_RAW_TOKENS = (
    "score", "confidence", "order_key", "rank_key", "a7", "l7",
    "likert_value", "dimension_key", "dimension_label",
)
CARD_KEYS = {
    "conversation_id", "peer", "state", "end_mode", "peer_end_mode", "can_send", "unread",
    "pinned", "is_friend", "friend_state",
    "friend_request_id", "consent", "dynamics", "last_message",
}
CONSENT_KEYS = {"conversation_id", "my_status", "peer_status", "effective", "effective_since", "frozen"}
DYNAMICS_KEYS = {"presence", "opacity", "state", "computed_for_date"}
MESSAGE_KEYS = {"id", "seq", "sender_id", "body", "created_at"}
OUTCOME_KEYS = {
    "conversation_id", "consent_effective", "outcome", "message_count",
    "observations_written", "dynamics_updated", "dynamics_frozen", "note",
}
FRIEND_STATES = ("none", "pending_out", "pending_in", "friends")


def set_env(db_path: str | Path, **extra: str) -> None:
    os.environ["PI_LOVE_DB_PATH"] = str(db_path)
    os.environ["PI_LOVE_SEED_ON_START"] = "1"
    os.environ["PI_LOVE_ENABLE_DEMO_LOGIN"] = "1"
    for k in ("PI_LOVE_LLM_BASE_URL", "PI_LOVE_LLM_API_KEY", "PI_LOVE_LLM_MODEL"):
        os.environ.pop(k, None)
    for k, v in extra.items():
        os.environ[k] = str(v)


def walk_keys(obj, prefix: str = ""):
    """Yield (path, key) for every dict key in a JSON-like object."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefix}.{k}" if prefix else str(k)
            yield p, k
            yield from walk_keys(v, p)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_keys(v, f"{prefix}[]")


def forbidden_key_hits(payload) -> list[str]:
    hits = []
    for path, key in walk_keys(payload):
        if str(key).lower() in FORBIDDEN_KEYS:
            hits.append(path)
    return hits


def raw_token_hits(text: str) -> list[str]:
    """Find JSON keys that look like forbidden fields in raw response text."""
    hits = []
    for tok in FORBIDDEN_RAW_TOKENS:
        if re.search(r'"' + re.escape(tok) + r'"\s*:', text):
            hits.append(tok)
    for tok in ("answers", "answer"):
        if re.search(r'"' + re.escape(tok) + r'"\s*:', text):
            hits.append(tok)
    return hits


def day_add(day: str, n: int) -> str:
    return (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()


def has_digit(s: str) -> bool:
    return any(ch.isdigit() for ch in str(s))


def pair_key(a: str, b: str) -> frozenset:
    return frozenset((a, b))


class Harness:
    """Owns one temp DB, one ASGI app, and its TestClient lifespan."""

    def __init__(self) -> None:
        # Keep test data inside the workspace (the file sandbox may deny SQLite writes under %TEMP%).
        # Use a DB file directly under `.tmp/` (SQLite could not open files in freshly created
        # subdirectories in this sandbox), with a unique name per Harness instance.
        base_tmp = Path(os.environ.get("PI_LOVE_QA_TMPDIR") or (ROOT / ".tmp"))
        base_tmp.mkdir(parents=True, exist_ok=True)
        token = f"{os.getpid()}-{uuid.uuid4().hex[:10]}"
        self.db_path = base_tmp / f"pilove-v1-qa-{token}.sqlite3"
        self._db_files = [self.db_path, self.db_path.with_name(self.db_path.name + "-wal"),
                          self.db_path.with_name(self.db_path.name + "-shm")]
        set_env(self.db_path)
        backend = importlib.import_module("v1.backend.app")
        if not hasattr(backend, "create_app"):
            raise AssertionError("v1.backend.app.create_app() is missing")
        self.app = backend.create_app()
        from starlette.testclient import TestClient  # local import so static tests do not need it
        self.TestClient = TestClient
        self._ctx = TestClient(self.app)
        self.base = self._ctx.__enter__()
        self._clients = []
        self.notes: list[str] = []

    # -- clients ---------------------------------------------------------
    def new_client(self):
        c = self.TestClient(self.app)
        self._clients.append(c)
        return c

    def demo_client(self, user_id: str):
        c = self.new_client()
        r = c.post("/api/auth/demo", json={"user_id": user_id})
        if r.status_code not in (200, 201):
            raise AssertionError(f"demo login failed for {user_id}: {r.status_code} {r.text[:300]}")
        return c

    # -- state -----------------------------------------------------------
    def reset(self) -> None:
        """Reset to pristine seeded state (sessions become invalid; use fresh clients after)."""
        admin = self.demo_client("lin")
        r = admin.post("/api/admin/reset")
        if r.status_code != 200:
            raise AssertionError(f"admin reset failed: {r.status_code} {r.text[:400]}")

    def close(self) -> None:
        for c in self._clients:
            try:
                c.close()
            except Exception:
                pass
        try:
            self._ctx.__exit__(None, None, None)
        except Exception:
            pass
        for p in self._db_files:
            try:
                p.unlink()
            except Exception:
                pass


class V1Case(unittest.TestCase):
    """Base test case: fresh app/DB per class, seed reset per test."""

    h: Harness = None  # type: ignore[assignment]

    @classmethod
    def setUpClass(cls):
        cls.h = Harness()

    @classmethod
    def tearDownClass(cls):
        cls.h.close()

    def setUp(self):
        self.h.reset()

    # -- response assertions --------------------------------------------
    def assertStatus(self, resp, expected, ctx: str = "") -> None:
        expected_t = (expected,) if isinstance(expected, int) else tuple(expected)
        self.assertIn(resp.status_code, expected_t,
                      f"{ctx}: expected HTTP {expected_t}, got {resp.status_code}: {resp.text[:400]}")

    def assertError(self, resp, statuses, code=None, ctx: str = "") -> dict:
        self.assertStatus(resp, statuses, ctx)
        try:
            body = resp.json()
        except Exception:
            self.fail(f"{ctx}: error body is not JSON: {resp.text[:300]}")
        self.assertIsInstance(body, dict, f"{ctx}: error body must be an object: {body!r}")
        err = body.get("error")
        self.assertIsInstance(err, dict, f"{ctx}: missing error envelope: {body!r}")
        self.assertIsInstance(err.get("code"), str, f"{ctx}: error.code missing: {err!r}")
        self.assertTrue(err.get("code"), f"{ctx}: empty error.code")
        self.assertIsInstance(err.get("message"), str, f"{ctx}: error.message missing: {err!r}")
        self.assertTrue(err.get("message"), f"{ctx}: empty error.message")
        if code is not None:
            self.assertEqual(err["code"], code, f"{ctx}: expected error.code={code}, got {err['code']} ({err.get('message')})")
        return err

    def assertNoForbidden(self, payload, ctx: str = "") -> None:
        hits = forbidden_key_hits(payload)
        self.assertEqual(hits, [], f"{ctx}: forbidden keys leaked: {hits}")

    def assertNoForbiddenRaw(self, resp, ctx: str = "") -> None:
        hits = raw_token_hits(resp.text)
        self.assertEqual(hits, [], f"{ctx}: forbidden JSON keys leaked (raw): {hits}")

    # -- common API helpers ---------------------------------------------
    def json_get(self, client, path: str, expect: int = 200):
        r = client.get(path)
        self.assertStatus(r, expect, f"GET {path}")
        return r

    def json_post(self, client, path: str, body=None, expect=(200, 201), ctx: str = ""):
        r = client.post(path, json=body)
        self.assertStatus(r, expect, f"POST {path} {ctx}")
        return r

    def card(self, client, conv_id: str, expect: int = 200) -> dict:
        r = client.get(f"/api/conversations/{conv_id}")
        self.assertStatus(r, expect, f"GET /api/conversations/{conv_id}")
        return r.json()

    def assert_no_row_dynamics(self, dyn, ctx: str = "") -> None:
        """Admin state may omit a missing dynamics row or normalise it to the default display."""
        if dyn is None:
            return
        self.assertEqual({k: dyn.get(k) for k in ("presence", "opacity", "state", "computed_for_date")},
                         {"presence": 0.5, "opacity": 1.0, "state": "default", "computed_for_date": None},
                         f"{ctx}: expected no-row default display (or null), got {dyn!r}")

    def check_card_shape(self, card: dict, ctx: str = "") -> None:
        self.assertEqual(set(card.keys()), CARD_KEYS, f"{ctx}: card keys mismatch: {sorted(card.keys())}")
        self.assertEqual(set(card["peer"].keys()), {"id", "display_name", "avatar_url"}, f"{ctx}: peer keys")
        self.assertEqual(set(card["consent"].keys()), CONSENT_KEYS, f"{ctx}: consent keys")
        self.assertEqual(set(card["dynamics"].keys()), DYNAMICS_KEYS, f"{ctx}: dynamics keys")
        self.assertIn(card["dynamics"]["state"], VALID_DYNAMICS_STATES, f"{ctx}: dynamics.state={card['dynamics']['state']!r}")
        self.assertIn(card["friend_state"], FRIEND_STATES, f"{ctx}: friend_state={card['friend_state']!r}")
        self.assertIn(card["state"], ("active", "hidden", "ended"), f"{ctx}: state={card['state']!r}")
        self.assertEqual(card["pinned"], card["is_friend"], f"{ctx}: pinned must equal is_friend")
        self.assertEqual(card["is_friend"], card["friend_state"] == "friends", f"{ctx}: is_friend vs friend_state")
        self.assertNoForbidden(card, f"{ctx} card")

    def find_conv(self, client, peer_id: str, scope: str = "all"):
        r = self.json_get(client, f"/api/conversations?scope={scope}")
        items = r.json().get("items", [])
        for it in items:
            if it.get("peer", {}).get("id") == peer_id:
                return it
        return None

    def conv_with(self, client, peer_id: str) -> dict:
        c = self.find_conv(client, peer_id)
        self.assertIsNotNone(c, f"no conversation with {peer_id} visible to client")
        return c

    def create_conv(self, client, peer_id: str) -> tuple[str, bool]:
        r = client.post("/api/conversations", json={"target_user_id": peer_id})
        self.assertIn(r.status_code, (200, 201), f"create conversation with {peer_id}: {r.status_code} {r.text[:300]}")
        data = r.json()
        self.assertIn("conversation_id", data)
        self.assertIn("created", data)
        return data["conversation_id"], bool(data["created"])

    def grant(self, client, conv_id: str):
        r = client.put(f"/api/conversations/{conv_id}/match-consent")
        self.assertIn(r.status_code, (200, 201), f"grant consent: {r.status_code} {r.text[:300]}")
        return r.json()

    def revoke(self, client, conv_id: str):
        r = client.delete(f"/api/conversations/{conv_id}/match-consent")
        self.assertIn(r.status_code, (200, 201), f"revoke consent: {r.status_code} {r.text[:300]}")
        return r.json()

    def send(self, client, conv_id: str, body: str, client_message_id=None):
        payload = {"body": body}
        if client_message_id is not None:
            payload["client_message_id"] = client_message_id
        r = client.post(f"/api/conversations/{conv_id}/messages", json=payload)
        self.assertIn(r.status_code, (200, 201), f"send message: {r.status_code} {r.text[:300]}")
        data = r.json()
        self.assertIn("message", data)
        return data["message"]

    def messages(self, client, conv_id: str, after_seq: int = 0):
        r = self.json_get(client, f"/api/conversations/{conv_id}/messages?after_seq={after_seq}&limit=200")
        data = r.json()
        self.assertIn("messages", data)
        self.assertIn("last_seq", data)
        return data["messages"], data["last_seq"]

    def logical_date(self, client) -> str:
        return self.json_get(client, "/api/me").json()["logical_date"]

    def time_travel(self, admin, day: str):
        r = admin.post("/api/admin/time-travel", json={"date": day})
        self.assertStatus(r, 200, f"time travel to {day}")
        data = r.json()
        self.assertEqual(data.get("logical_date"), day, f"time travel response: {data!r}")
        return data

    def settle(self, admin, day: str | None = None) -> dict:
        body = {} if day is None else {"day": day}
        r = admin.post("/api/admin/settlement", json=body)
        self.assertStatus(r, 200, f"settlement {day or ''}")
        data = r.json()
        self.assertIn("job", data, f"settlement response missing job: {data!r}")
        job = data["job"]
        self.assertIsInstance(job.get("outcomes"), list, f"job.outcomes missing: {job!r}")
        return job

    def outcomes_map(self, job: dict) -> dict:
        return {o["conversation_id"]: o for o in job.get("outcomes", [])}

    def admin_state(self, admin) -> dict:
        r = self.json_get(admin, "/api/admin/state")
        data = r.json()
        for key in ("logical_date", "users", "conversations", "jobs"):
            self.assertIn(key, data, f"/api/admin/state missing {key}")
        return data

    def export_data(self, admin):
        """Optional /api/admin/export payload (None when the endpoint is not implemented)."""
        r = admin.get("/api/admin/export")
        if r.status_code == 404:
            return None
        self.assertStatus(r, 200, "GET /api/admin/export")
        return r.json()

    def dynamics_row_ids(self, admin):
        exp = self.export_data(admin)
        if exp is None:
            return None
        rows = exp.get("conversation_dynamics") or []
        return {row.get("conversation_id") for row in rows if isinstance(row, dict)}

    def feature_row_ids(self, admin):
        exp = self.export_data(admin)
        if exp is None:
            return None
        rows = exp.get("conversation_daily_features") or []
        return {row.get("conversation_id") for row in rows if isinstance(row, dict)}

    def admin_jobs(self, admin) -> list:
        r = self.json_get(admin, "/api/admin/jobs")
        data = r.json()
        jobs = data.get("jobs") if isinstance(data, dict) else data
        self.assertIsInstance(jobs, list, f"/api/admin/jobs should return a list (got {type(data).__name__})")
        return jobs

    def assert_outcomes_canonical(self, job: dict, ctx: str = "") -> None:
        self.assertEqual(job.get("status"), "succeeded", f"{ctx}: job.status={job.get('status')!r}")
        self.assertIn("day", job, f"{ctx}: job.day missing")
        self.assertIn("outcomes", job, f"{ctx}: job.outcomes missing")
        self.assertIsInstance(job.get("counts"), dict, f"{ctx}: job.counts missing/not dict")
        for o in job["outcomes"]:
            self.assertIn("outcome", o, f"{ctx}: outcome missing in {o!r}")
            self.assertIn(o["outcome"], VALID_OUTCOMES, f"{ctx}: non-canonical outcome {o['outcome']!r}")
            missing = OUTCOME_KEYS - set(o.keys())
            self.assertFalse(missing, f"{ctx}: outcome fields missing {sorted(missing)} in {o!r}")
        # Outcome values (the contract's canonical enum) must never use internal algorithm names.
        # (The optional diagnostic counters in job.counts are checked separately by
        # test_e_settlement_counts_match_admin_ui because the admin UI reads canonical keys.)
        for o in job["outcomes"]:
            for internal in ("skipped_no_consent", "skipped_revoked", "skipped_friend"):
                self.assertNotEqual(o.get("outcome"), internal, f"{ctx}: internal algorithm status in outcome: {o}")
        for internal in ("status", "internal_status"):
            if internal in job:
                self.assertNotIn(job[internal], ("skipped_no_consent", "skipped_revoked", "skipped_friend"),
                                 f"{ctx}: internal algorithm status in job.{internal}")
        # counts (when present) must agree with outcomes
        counts = job.get("counts", {})
        vals = [o["outcome"] for o in job["outcomes"]]
        for name in ("processed", "frozen", "failed"):
            if name in counts:
                self.assertEqual(int(counts[name]), vals.count(name), f"{ctx}: counts[{name}] mismatch: {counts!r}")
        if "skipped" in counts:
            self.assertEqual(int(counts["skipped"]), vals.count("skipped_no_messages") + vals.count("skipped_not_effective"),
                             f"{ctx}: counts.skipped mismatch: {counts!r}")
        if "conversations_total" in counts:
            self.assertEqual(int(counts["conversations_total"]), len(vals), f"{ctx}: counts.conversations_total mismatch")


def seeded_questions() -> list[dict]:
    """Not used for API calls; kept for static documentation purposes."""
    return []
