#!/usr/bin/env python3
"""pi-love v1 launcher.

Run from the repository root:

    python v1/run.py

Environment:
    PI_LOVE_PORT      listen port (default 8000)
    PI_LOVE_HOST      listen host (default 127.0.0.1)
    PI_LOVE_DB_PATH   SQLite file path (default v1/data/v1.sqlite3)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALGO_REF = ROOT / "prototype" / "algo_ref"
for p in (str(ROOT), str(ALGO_REF)):
    if p not in sys.path:
        sys.path.insert(0, p)


def main() -> None:
    import uvicorn

    from v1.backend.app import create_app

    app = create_app()
    host = os.environ.get("PI_LOVE_HOST", "127.0.0.1")
    port = int(os.environ.get("PI_LOVE_PORT", "8000"))
    print(f"pi-love v1 -> http://{host}:{port}/")
    print("demo users: POST /api/auth/demo or use the login page's demo buttons")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
