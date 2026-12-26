#!/usr/bin/env python3
"""pi-love v1 independent QA verification (task-13).

What it does (repeatable, repo root: pi-love/):

  1. Runs the independent QA unittest suite in ``v1/tests`` (API end-to-end via
     Starlette TestClient + frontend static checks) in a child process, against
     a private temporary SQLite DB.
  2. Starts the real service with ``python v1/run.py`` on a temporary DB and a
     free local port, then checks the live HTTP surface (public demo users,
     static index/assets, SPA fallback, JSON 404, cookie login, /api/me,
     recommendations, admin settlement) and shuts it down cleanly.
  3. Runs the owners' selftests (engine / backend / web) informationally — they
     are reported but never decide the QA exit code.

Exit code is 0 only if section 1 and section 2 pass.

Usage:
    python scripts/verify_v1.py
    python scripts/verify_v1.py --json .tmp/v1-qa-summary.json
    python scripts/verify_v1.py --skip-owner-tests

Notes:
* No network outside 127.0.0.1 is used.
* No PostgreSQL / Docker / browser is required.
* Temp DB/log files are kept under the workspace ``.tmp/`` directory because
  this sandbox may deny SQLite writes under %TEMP% subdirectories.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / ".tmp"
CANONICAL_OUTCOMES = {"processed", "skipped_no_messages", "skipped_not_effective", "frozen", "failed"}
INTERNAL_OUTCOMES = ("skipped_no_consent", "skipped_revoked", "skipped_friend")


def _clean_env(extra: dict | None = None) -> dict:
    env = os.environ.copy()
    for k in ("PI_LOVE_LLM_BASE_URL", "PI_LOVE_LLM_API_KEY", "PI_LOVE_LLM_MODEL"):
        env.pop(k, None)
    env.update({
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
        "PI_LOVE_SEED_ON_START": "1",
        "PI_LOVE_ENABLE_DEMO_LOGIN": "1",
        "PI_LOVE_QA_TMPDIR": str(TMP),
    })
    if extra:
        env.update({k: str(v) for k, v in extra.items()})
    return env


def _tail(text: str, n: int = 40) -> str:
    lines = text.splitlines()
    return "\n".join(lines[-n:])


def _write_log(name: str, content: str) -> Path:
    TMP.mkdir(parents=True, exist_ok=True)
    p = TMP / name
    p.write_text(content, encoding="utf-8", errors="replace")
    return p


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _rm(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


# ---------------------------------------------------------------------------
# 1) independent unittest suite
# ---------------------------------------------------------------------------

def run_unittest() -> dict:
    TMP.mkdir(parents=True, exist_ok=True)
    log_path = TMP / f"verify-v1-unittest-{os.getpid()}.log"
    env = _clean_env({"PI_LOVE_DB_PATH": str((TMP / f"verify-v1-unittest-{os.getpid()}.sqlite3").resolve())})
    cmd = [sys.executable, "-m", "unittest", "discover", "-s", "v1/tests", "-t", ".", "-v"]
    print("[1/3] Independent API + frontend-static suite (v1/tests, unittest + TestClient)")
    print("      " + " ".join(cmd))
    started = time.time()
    timed_out = False
    try:
        with open(log_path, "w", encoding="utf-8", errors="replace") as f:
            proc = subprocess.run(cmd, cwd=str(ROOT), env=env, stdout=f, stderr=subprocess.STDOUT, timeout=900)
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        rc = -1
        timed_out = True
    out = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    m = re.search(r"Ran (\d+) tests? in ([\d.]+)s", out)
    ran = int(m.group(1)) if m else 0
    dur = float(m.group(2)) if m else (time.time() - started)
    ok = (rc == 0) and (not timed_out)
    skipped = 0
    ms = re.search(r"skipped=(\d+)", out)
    if ms:
        skipped = int(ms.group(1))
    failures = errors = 0
    fm = re.search(r"FAILED \(([^)]*)\)", out)
    if fm:
        for part in fm.group(1).split(","):
            part = part.strip()
            if part.startswith("failures="):
                failures = int(part.split("=", 1)[1])
            elif part.startswith("errors="):
                errors = int(part.split("=", 1)[1])
    status = "PASS" if ok else ("TIMEOUT" if timed_out else "FAIL")
    print(f"      result: {status} — Ran {ran} tests in {dur:.1f}s; failures={failures}, errors={errors}, skipped={skipped}")
    if not ok:
        print("      --- output tail ---")
        print(_tail(out, 80))
        print(f"      full log: {log_path}")
    return {
        "status": status, "ran": ran, "duration_s": round(dur, 2),
        "failures": failures, "errors": errors, "skipped": skipped,
        "returncode": rc, "timed_out": timed_out, "log": str(log_path),
    }


# ---------------------------------------------------------------------------
# 2) real-process startup smoke (`python v1/run.py`, temp DB + temp port)
# ---------------------------------------------------------------------------

def run_startup_smoke() -> dict:
    import httpx

    token = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"
    db = TMP / f"verify-v1-start-{token}.sqlite3"
    out_log = TMP / f"verify-v1-start-{token}.out.log"
    err_log = TMP / f"verify-v1-start-{token}.err.log"
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    env = _clean_env({
        "PI_LOVE_PORT": port, "PI_LOVE_HOST": "127.0.0.1",
        "PI_LOVE_DB_PATH": str(db.resolve()),
    })
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> bool:
        checks.append({"name": name, "ok": bool(ok), "detail": detail[:400]})
        print(f"      [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail[:200]}" if (detail and not ok) else ""))
        return bool(ok)

    print("[2/3] Real-process startup smoke: python v1/run.py (temp DB + temp port)")
    print(f"      port={port} db={db.name}")
    proc = None
    ready = False
    stdout_f = open(out_log, "w", encoding="utf-8", errors="replace")
    stderr_f = open(err_log, "w", encoding="utf-8", errors="replace")
    started = time.time()
    try:
        proc = subprocess.Popen([sys.executable, "v1/run.py"], cwd=str(ROOT), env=env,
                                stdout=stdout_f, stderr=stderr_f)
        deadline = time.time() + 90
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            try:
                r = httpx.get(base + "/api/demo/users", timeout=1.0, trust_env=False)
                if r.status_code == 200:
                    ready = True
                    break
            except Exception:
                pass
            time.sleep(0.35)
        check("service ready (GET /api/demo/users -> 200)", ready,
              f"waited {time.time() - started:.1f}s; exited={proc.poll()}")
        if not ready:
            stderr_f.flush(); stdout_f.flush()
            err_txt = err_log.read_text(encoding="utf-8", errors="replace") if err_log.exists() else ""
            print("      --- process stderr tail ---")
            print(_tail(err_txt, 40))
            raise RuntimeError("startup smoke: service did not become ready")

        # --- public + static surface
        r = httpx.get(base + "/api/demo/users", timeout=10.0, trust_env=False)
        users = r.json() if r.status_code == 200 else []
        check("GET /api/demo/users -> 200, 10 demo users, no email",
              r.status_code == 200 and isinstance(users, list) and len(users) == 10
              and "email" not in r.text.lower() and "@" not in r.text,
              f"status={r.status_code} n={len(users) if isinstance(users, list) else 'n/a'}")
        r = httpx.get(base + "/", timeout=10.0, trust_env=False)
        index_html = r.text
        check("GET / -> 200 HTML (index.html)", r.status_code == 200 and "text/html" in r.headers.get("content-type", "") and "<html" in index_html.lower(),
              f"status={r.status_code} ct={r.headers.get('content-type')}")
        refs = re.findall(r'(?:src|href)\s*=\s*["\']([^"\']+)["\']', index_html)
        local_refs = [x for x in refs if x.startswith("/") and not x.startswith("/api/")]
        asset_fail = []
        for ref in local_refs:
            ar = httpx.get(base + ref, timeout=10.0, trust_env=False)
            if ar.status_code != 200:
                asset_fail.append(f"{ref} -> {ar.status_code}")
        check("index.html local assets served (js/css)", bool(local_refs) and not asset_fail,
              ", ".join(asset_fail) or f"{len(local_refs)} assets")
        r = httpx.get(base + "/some/unknown/spa/route", timeout=10.0, trust_env=False)
        check("SPA fallback for unknown non-/api route -> 200 HTML (index.html)",
              r.status_code == 200 and "text/html" in r.headers.get("content-type", "") and r.text == index_html,
              f"status={r.status_code} same={r.text == index_html}")
        r = httpx.get(base + "/api/nope", timeout=10.0, trust_env=False)
        not_found_ok = r.status_code == 404 and "application/json" in r.headers.get("content-type", "")
        try:
            body = r.json()
            not_found_ok = not_found_ok and isinstance(body.get("error"), dict) and bool(body["error"].get("code")) and bool(body["error"].get("message"))
        except Exception:
            not_found_ok = False
        check("unknown /api/nope -> JSON 404 (no SPA fallback)", not_found_ok, f"status={r.status_code} body={r.text[:120]}")
        r = httpx.get(base + "/api/me", timeout=10.0, trust_env=False)
        try:
            unauth_code = r.json().get("error", {}).get("code")
        except Exception:
            unauth_code = None
        check("GET /api/me without cookie -> 401 unauthenticated", r.status_code == 401 and unauth_code == "unauthenticated",
              f"status={r.status_code} code={unauth_code}")

        # --- real login + core API path over HTTP
        client = httpx.Client(base_url=base, timeout=15.0, trust_env=False)
        try:
            r = client.post("/api/auth/demo", json={"user_id": "lin"})
            set_cookie = r.headers.get("set-cookie", "").lower().replace(" ", "")
            check("POST /api/auth/demo (lin) -> cookie HttpOnly; SameSite=Lax",
                  r.status_code in (200, 201) and "pilove_session=" in set_cookie and "httponly" in set_cookie and "samesite=lax" in set_cookie,
                  f"status={r.status_code} set-cookie-present={'pilove_session=' in set_cookie}")
            me = client.get("/api/me")
            me_data = me.json() if me.status_code == 200 else {}
            logical = me_data.get("logical_date", "")
            check("GET /api/me (lin) -> 200, admin, logical_date=YYYY-MM-DD",
                  me.status_code == 200 and me_data.get("user", {}).get("id") == "lin"
                  and me_data.get("user", {}).get("is_admin") is True and bool(re.match(r"^\d{4}-\d{2}-\d{2}$", str(logical))),
                  f"status={me.status_code} logical_date={logical!r}")
            recs = client.get("/api/recommendations")
            rec_data = recs.json() if recs.status_code == 200 else {}
            ids = [it.get("candidate_id") for it in rec_data.get("items", [])] if isinstance(rec_data.get("items"), list) else []
            raw_forbidden = [t for t in ("score", "confidence", "order_key", "rank_key", "likert_value", "a7", "l7")
                             if re.search(r'"' + re.escape(t) + r'"\s*:', recs.text)]
            check("GET /api/recommendations (lin) -> 200, 5 candidates, no forbidden fields",
                  recs.status_code == 200 and len(ids) == 5 and not raw_forbidden,
                  f"status={recs.status_code} ids={ids} forbidden={raw_forbidden}")
            convs = client.get("/api/conversations?scope=active")
            conv_items = convs.json().get("items", []) if convs.status_code == 200 else []
            check("GET /api/conversations?scope=active (lin) -> 4 seed conversations, pinned friend first",
                  convs.status_code == 200 and len(conv_items) == 4 and conv_items[0].get("pinned") is True,
                  f"status={convs.status_code} n={len(conv_items)} first={conv_items[0].get('peer', {}).get('id') if conv_items else None}")
            settle = client.post("/api/admin/settlement", json={"day": logical})
            job = settle.json().get("job", {}) if settle.status_code == 200 else {}
            outs = [o.get("outcome") for o in job.get("outcomes", [])]
            raw_job = json.dumps(job, ensure_ascii=False)
            check("POST /api/admin/settlement -> 200, canonical outcomes only, no internal status leak",
                  settle.status_code == 200 and bool(outs) and all(o in CANONICAL_OUTCOMES for o in outs)
                  and not any(x in raw_job for x in INTERNAL_OUTCOMES),
                  f"status={settle.status_code} outcomes={outs}")
        finally:
            client.close()
    except Exception as exc:  # noqa: BLE001
        check("startup smoke completed", False, f"{type(exc).__name__}: {exc}")
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        try:
            stdout_f.close(); stderr_f.close()
        except Exception:
            pass
        for p in (db, db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")):
            _rm(p)

    passed = sum(1 for c in checks if c["ok"])
    all_ok = len(checks) > 0 and passed == len(checks)
    print(f"      result: {'PASS' if all_ok else 'FAIL'} — {passed}/{len(checks)} live checks")
    if not all_ok:
        print(f"      logs: {out_log.name} / {err_log.name} under .tmp/")
    return {"status": "PASS" if all_ok else "FAIL", "checks": checks, "passed": passed, "total": len(checks),
            "out_log": str(out_log), "err_log": str(err_log)}


# ---------------------------------------------------------------------------
# 3) owners' selftests (informational only)
# ---------------------------------------------------------------------------

def run_owner_selftests() -> list[dict]:
    print("[3/3] Owners' selftests (informational, NOT part of the QA gate)")
    results: list[dict] = []
    token = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"

    def run_one(name: str, cmd: list[str], cwd: Path, env: dict, timeout: int) -> None:
        log_path = TMP / f"verify-v1-owner-{token}-{name.replace(' ', '-')}.log"
        started = time.time()
        status = "NOT PRESENT"
        rc = None
        timed_out = False
        out = ""
        try:
            with open(log_path, "w", encoding="utf-8", errors="replace") as f:
                proc = subprocess.run(cmd, cwd=str(cwd), env=env, stdout=f, stderr=subprocess.STDOUT, timeout=timeout)
            rc = proc.returncode
            status = "PASS" if rc == 0 else "FAIL"
        except subprocess.TimeoutExpired:
            status = "TIMEOUT"
            timed_out = True
        except FileNotFoundError as exc:
            status = "NOT PRESENT"
            out = str(exc)
        out = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else out
        dur = time.time() - started
        print(f"      [{status}] {name} ({dur:.1f}s) -> {log_path.name}")
        if status != "PASS":
            print("        " + _tail(out, 12).replace("\n", "\n        "))
        results.append({"name": name, "status": status, "returncode": rc, "timed_out": timed_out,
                        "duration_s": round(dur, 1), "log": str(log_path)})

    env = _clean_env({"PI_LOVE_DB_PATH": str((TMP / f"verify-v1-owner-{token}.sqlite3").resolve())})
    node = shutil.which("node")
    if (ROOT / "v1" / "engine" / "tests").is_dir():
        run_one("engine-tests", [sys.executable, "-m", "unittest", "discover", "-s", "v1/engine/tests", "-t", "."],
                ROOT, env, 300)
    else:
        print("      [SKIP] engine-tests — v1/engine/tests not present")
    if (ROOT / "v1" / "backend" / "tests").is_dir():
        run_one("backend-tests", [sys.executable, "-m", "unittest", "discover", "-s", "v1/backend/tests", "-t", "."],
                ROOT, env, 300)
    else:
        print("      [SKIP] backend-tests — v1/backend/tests not present")
    web_selftest = ROOT / "v1" / "web" / "qa" / "selftest.js"
    if node and web_selftest.is_file():
        run_one("web-selftest", [node, str(web_selftest)], ROOT, env, 240)
    else:
        print("      [SKIP] web-selftest — node or v1/web/qa/selftest.js not present")
    for suffix in ("", "-wal", "-shm"):
        _rm(TMP / f"verify-v1-owner-{token}.sqlite3{suffix}")
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="pi-love v1 independent QA verification")
    ap.add_argument("--json", dest="json_path", default=None, help="optional path to write a JSON summary")
    ap.add_argument("--skip-owner-tests", action="store_true", help="skip informational owner selftests")
    args = ap.parse_args(argv)
    TMP.mkdir(parents=True, exist_ok=True)
    started_at = dt.datetime.now().isoformat(timespec="seconds")
    print("=" * 78)
    print("pi-love v1 · independent QA verification (task-13)")
    print(f"repo root: {ROOT}")
    print(f"started:   {started_at}")
    print("=" * 78)

    unit = run_unittest()
    live = run_startup_smoke()
    owners = [] if args.skip_owner_tests else run_owner_selftests()

    gate_ok = unit["status"] == "PASS" and live["status"] == "PASS"
    summary = {
        "started_at": started_at,
        "finished_at": dt.datetime.now().isoformat(timespec="seconds"),
        "result": "PASS" if gate_ok else "FAIL",
        "unittest": unit,
        "startup_smoke": live,
        "owner_selftests": owners,
    }
    print("-" * 78)
    print(f"GATE: unittest={unit['status']} ({unit['ran']} tests, failures={unit['failures']}, errors={unit['errors']}, skipped={unit['skipped']}) | "
          f"startup={live['status']} ({live['passed']}/{live['total']})")
    if owners:
        print("INFO: " + " | ".join(f"{o['name']}={o['status']}" for o in owners))
    print(f"V1 QA RESULT: {'PASS' if gate_ok else 'FAIL'}")
    print("=" * 78)
    if args.json_path:
        jp = Path(args.json_path)
        if not jp.is_absolute():
            jp = ROOT / jp
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"summary JSON: {jp}")
    return 0 if gate_ok else 1


if __name__ == "__main__":
    sys.exit(main())
