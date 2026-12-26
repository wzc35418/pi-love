"""Question seed for the v1 API (Q01–Q11) derived from algo_ref.

The backend's ``GET /api/questions`` needs a stable public shape.  This module
is the single source of truth for those rows so the backend never re-implements
or copies the algorithm's question definitions.
"""
from __future__ import annotations

from typing import Any, Dict, List

from ._bootstrap import ALGO_REF, REPO_ROOT  # noqa: F401  (sys.path bootstrap)

from pi_love_algo.questions import QUESTIONNAIRE

# Short helper copy shown under each question (not part of the algo reference's
# question model, which has low/high labels only). No numbers in sensitive copy.
QUESTION_HELPERS: Dict[str, str] = {
    "Q01": "凭第一感觉选择，没有标准答案。",
    "Q02": "想到你平时真正在意的事情。",
    "Q03": "越靠左越看重安全与稳定，越靠右越看重自由与独立。",
    "Q04": "只是参考你的思考偏好，不代表任何类型标签。",
    "Q05": "选更接近你平时做决定的方式。",
    "Q06": "至少选 1 项，最多 6 项；也可以跳过。",
    "Q07": "只选最近三个月真正投入过的，最多 3 项。",
    "Q08": "越靠左越不像你，越靠右越像你。",
    "Q09": "越靠左越随性即兴，越靠右越提前计划。",
    "Q10": "越靠左越享受独处，越靠右越享受与人相处。",
    "Q11": "可选，不计分；原文不会进入算法画像，也不会展示给他人。",
}


def _optional(value: str) -> Any:
    return value if value else None


def question_seed() -> List[Dict[str, Any]]:
    """Return the 11 public question rows in fixed order Q01–Q11."""
    rows: List[Dict[str, Any]] = []
    for q in QUESTIONNAIRE:
        scoring = q.scoring or {}
        kind = q.kind
        is_multi = kind in ("multi_select", "multi_select_selected_only")
        rows.append(
            {
                "id": q.id,
                "kind": kind,
                "prompt": q.prompt,
                "helper": QUESTION_HELPERS.get(q.id, ""),
                "low_label": _optional(q.low_label or ""),
                "high_label": _optional(q.high_label or ""),
                "options": [{"id": opt.id, "label": opt.label} for opt in q.options],
                "min_select": scoring.get("min_select") if is_multi else None,
                "max_select": scoring.get("max_select") if is_multi else None,
                "scorable": bool(q.scorable),
            }
        )
    return rows


QUESTION_SEED = question_seed()

__all__ = ["QUESTION_HELPERS", "QUESTION_SEED", "question_seed"]
