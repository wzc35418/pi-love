"""Import bootstrap for v1 engine.

The v1 engine bridges to the pure-stdlib reference implementation in
``prototype/algo_ref``. It must work both when imported from the repository
root (``python -m unittest discover ...``) and when imported through
``v1.run``/TestClient, without requiring the caller to set PYTHONPATH.
"""
from __future__ import annotations

import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
V1_DIR = ENGINE_DIR.parent
REPO_ROOT = V1_DIR.parent
ALGO_REF = REPO_ROOT / "prototype" / "algo_ref"

for _path in (str(ALGO_REF), str(REPO_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

__all__ = ["ALGO_REF", "ENGINE_DIR", "REPO_ROOT", "V1_DIR"]
