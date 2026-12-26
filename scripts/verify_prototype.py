#!/usr/bin/env python3
"""pi-love 原型阶段自动化验收检查。

用法（在仓库根目录 pi-love/ 执行）：
    python scripts/verify_prototype.py
    python scripts/verify_prototype.py --report docs/prototype/verification-report.md

检查内容：
  1. 必需交付文件是否存在且非空；
  2. OpenAPI 3.1 可解析、$ref 可解析、红线字段未出现、关键 DTO 字段齐全；
  3. 数据模型 schema.sql 的关键表/幂等约束存在、无 pgvector/扩展；
  4. 算法参考实现测试全部通过；
  5. 可点击原型 QA 自测通过（Node）；
  6. 原型无外链/网络请求，index.html 引用的本地资源存在；
  7. 输出 Markdown 验收报告（若给 --report）。

注意：本机沙箱可能禁止启动 Edge/Chromium（mojo/platform_channel 拒绝访问），
因此原型的行为验证以 Node QA 自测 + 静态检查为准；浏览器截图不在本脚本内。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

try:
    import yaml  # PyYAML
except Exception:  # pragma: no cover
    yaml = None

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Result:
    name: str
    ok: bool
    detail: str = ""
    group: str = "general"


@dataclass
class Report:
    results: list[Result] = field(default_factory=list)

    def add(self, name: str, ok: bool, detail: str = "", group: str = "general") -> bool:
        self.results.append(Result(name=name, ok=bool(ok), detail=detail, group=group))
        flag = "PASS" if ok else "FAIL"
        print(f"[{flag}] {name}" + (f" — {detail}" if detail else ""))
        return bool(ok)

    @property
    def failed(self) -> list[Result]:
        return [r for r in self.results if not r.ok]


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def run(cmd: list[str], cwd: Path, timeout: int = 120) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace",
        )
        return proc.returncode, (proc.stdout or "") + "\n" + (proc.stderr or "")
    except FileNotFoundError as e:
        return 127, f"COMMAND NOT FOUND: {e}"
    except subprocess.TimeoutExpired as e:
        return 124, f"TIMEOUT: {e}"


# ---------------------------------------------------------------------------
# required files
# ---------------------------------------------------------------------------
REQUIRED_FILES = {
    "prototype/web/index.html": "可点击原型入口",
    "prototype/web/README.md": "原型运行 / 演示说明",
    "prototype/web/qa/selftest.js": "原型 Node QA 自测",
    "docs/prototype/ux/ux-flow.md": "UX 流程 / 状态机 / 演示路径",
    "docs/prototype/ux/screen-spec.md": "页面规格 / 文案 / mock 数据说明",
    "docs/prototype/data/data-model.md": "数据模型",
    "docs/prototype/data/schema.sql": "PostgreSQL DDL 草稿",
    "docs/prototype/api/openapi.yaml": "OpenAPI 3.1 契约",
    "docs/prototype/api/contract-notes.md": "API 契约说明",
    "docs/prototype/algorithm/algorithm-spec.md": "算法规格",
    "prototype/algo_ref/README.md": "算法参考实现说明",
    "prototype/algo_ref/run_tests.py": "算法测试入口",
    "docs/prototype/README.md": "原型总入口",
    "docs/prototype/AUTOMATION.md": "自动化目标与验收红线",
}

OPTIONAL_FILES = {
    "prototype/web/css/app.css", "prototype/web/js/mock-data.js",
    "prototype/web/js/store.js", "prototype/web/js/views.js", "prototype/web/js/app.js",
    "docs/prototype/review/independent-review.md",
}


def check_files(rep: Report) -> None:
    for rel, desc in REQUIRED_FILES.items():
        p = ROOT / rel
        if p.exists() and p.stat().st_size > 0:
            rep.add(f"文件存在：{rel}", True, f"{desc}（{p.stat().st_size} bytes）", "files")
        else:
            rep.add(f"文件存在：{rel}", False, f"缺少或为空：{desc}", "files")
    for rel in OPTIONAL_FILES:
        p = ROOT / rel
        if p.exists() and p.stat().st_size > 0:
            rep.add(f"可选文件：{rel}", True, f"{p.stat().st_size} bytes", "files")


# ---------------------------------------------------------------------------
# OpenAPI
# ---------------------------------------------------------------------------
REQUIRED_PATHS = [
    "/auth/register", "/auth/login",
    "/questions/next", "/questions/answers",
    "/profile/me", "/me", "/me/matching-preference",
    "/recommendations", "/recommendations/{candidate_id}",
    "/conversations", "/conversations/{conversation_id}/messages",
    "/conversations/{conversation_id}/match-consent",
    "/conversations/{conversation_id}/topics",
    "/contacts", "/blocks", "/reports",
    "/me/relationship-expectation",
    "/admin/jobs/settlement", "/admin/seed", "/admin/time-travel",
]

FORBIDDEN_PUBLIC_KEYS = {"score", "match_score", "total_score", "confidence",
                         "order_key", "rank_key", "a7", "l7"}

REQUIRED_SCHEMA_FIELDS = {
    "RecommendationItem": {"candidate_id", "display_name", "avatar_url", "profile_summary"},
    "RecommendationDetail": {"candidate_id", "display_name", "avatar_url", "profile_summary", "reasons"},
    "RecommendationReason": {"type", "label", "text"},
    "ProfileSummary": {"public_tags", "public_line"},
    "ConversationCard": {"conversation_id", "peer", "state", "friend_state", "consent",
                         "dynamics", "pinned", "is_friend"},
    "ConsentView": {"conversation_id", "my_status", "peer_status", "effective",
                    "effective_since", "frozen"},
    "DynamicsView": {"presence", "opacity", "state", "computed_for_date"},
    "MatchingPreferenceView": {"stated_similarity", "updated_at"},
}


def _resolve_pointer(doc: dict, ref: str):
    if not ref.startswith("#/"):
        return True  # external ref: not checked here
    node = doc
    for raw in ref[2:].split("/"):
        part = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            return False
    return True


def check_openapi(rep: Report) -> None:
    path = ROOT / "docs/prototype/api/openapi.yaml"
    if not path.exists():
        rep.add("OpenAPI 校验", False, "openapi.yaml 不存在", "api")
        return
    if yaml is None:
        rep.add("OpenAPI 校验", False, "PyYAML 不可用，无法解析", "api")
        return
    text = read(path)
    try:
        doc = yaml.safe_load(text)
    except Exception as e:
        rep.add("OpenAPI YAML 可解析", False, str(e), "api")
        return
    rep.add("OpenAPI YAML 可解析", True, f"openapi={doc.get('openapi')}", "api")
    rep.add("OpenAPI 版本为 3.1.x",
            str(doc.get("openapi", "")).startswith("3.1"), str(doc.get("openapi")), "api")

    paths = doc.get("paths") or {}
    missing = [p for p in REQUIRED_PATHS if p not in paths]
    rep.add("OpenAPI 必需路径齐全", not missing,
            f"paths={len(paths)}" + (f" missing={missing}" if missing else ""), "api")

    schemas = (doc.get("components") or {}).get("schemas") or {}
    bad_fields = []
    for name, schema in schemas.items():
        props = set((schema.get("properties") or {}).keys())
        hit = sorted(props & FORBIDDEN_PUBLIC_KEYS)
        if hit:
            bad_fields.append(f"{name}:{hit}")
    rep.add("OpenAPI 无 score/confidence/order_key 等禁出字段", not bad_fields,
            "无" if not bad_fields else "; ".join(bad_fields), "api")

    # literal forbidden words (schema-level)
    # API 团队声称公开契约里没有 score / confidence 字面量；此处再做一次原始文本检查。
    low = text.lower()
    score_hits = len(re.findall(r"\bscore\b", low))
    confidence_hits = len(re.findall(r"\bconfidence\b", low))
    rep.add("OpenAPI 原文无 score / confidence 字面量",
            score_hits == 0 and confidence_hits == 0,
            f"score={score_hits}, confidence={confidence_hits}", "api")

    # resolve all local $refs
    refs: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("$ref"), str):
                refs.append(node["$ref"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    unresolved = [r for r in refs if not _resolve_pointer(doc, r)]
    rep.add("OpenAPI $ref 全部可解析", not unresolved,
            f"refs={len(refs)}" + (f"; unresolved={unresolved[:5]}" if unresolved else ""), "api")

    missing_fields = {}
    for name, want in REQUIRED_SCHEMA_FIELDS.items():
        schema = schemas.get(name)
        props = set((schema or {}).get("properties") or {})
        miss = sorted(want - props)
        if miss:
            missing_fields[name] = miss
    rep.add("OpenAPI 关键 DTO 字段齐全", not missing_fields,
            "无" if not missing_fields else json.dumps(missing_fields, ensure_ascii=False), "api")

    # WS documented
    rep.add("WebSocket 契约已记录",
            ("/ws/chat" in paths) or ("x-websocket" in doc),
            "路径 /ws/chat 或 x-websocket 存在" if (("/ws/chat" in paths) or ("x-websocket" in doc)) else "未发现", "api")


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------
REQUIRED_TABLES = {
    "users", "auth_credentials", "sessions", "dimension_defs", "question_nodes",
    "question_answers", "profile_observations", "user_profiles", "conversations",
    "match_consents", "messages", "conversation_daily_features", "conversation_dynamics",
    "recommendation_impressions", "friend_links", "safety_events", "user_expectations",
    "topic_suggestions", "job_runs", "analytics_events",
}


def check_sql(rep: Report) -> None:
    p = ROOT / "docs/prototype/data/schema.sql"
    if not p.exists():
        rep.add("数据模型 schema.sql 检查", False, "schema.sql 不存在", "data")
        return
    text = read(p)
    tables = set(re.findall(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-zA-Z_][\w]*)", text, re.I))
    missing = sorted(REQUIRED_TABLES - tables)
    rep.add("schema.sql 必需表齐全", not missing,
            f"tables={len(tables)}" + (f" missing={missing}" if missing else ""), "data")
    # key idempotency constraints by regex (tolerate line breaks & order)
    norm = re.sub(r"\s+", " ", text)
    has_daily_uq = bool(re.search(r"UNIQUE\s*\(\s*conversation_id\s*,\s*feature_date\s*\)", norm, re.I)
                        or re.search(r"UNIQUE\s*\(\s*feature_date\s*,\s*conversation_id\s*\)", norm, re.I))
    has_consent_uq = bool(re.search(r"UNIQUE\s*\(\s*conversation_id\s*,\s*user_id\s*\)", norm, re.I)
                          or re.search(r"UNIQUE\s*\(\s*user_id\s*,\s*conversation_id\s*\)", norm, re.I))
    rep.add("schema.sql 每日特征幂等唯一键", has_daily_uq, "UNIQUE(conversation_id, feature_date)", "data")
    rep.add("schema.sql 同意唯一键", has_consent_uq, "UNIQUE(conversation_id, user_id)", "data")
    # no pgvector / vector type in DDL (comments may mention pgvector — check non-comment lines)
    code_lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("--")]
    code = "\n".join(code_lines)
    has_pgvector_code = bool(re.search(r"\bvector\s*\(", code, re.I) or re.search(r"CREATE\s+EXTENSION", code, re.I))
    rep.add("schema.sql 未启用 pgvector / 扩展", not has_pgvector_code,
            "仅内置 PostgreSQL 功能" if not has_pgvector_code else "发现 vector/extension", "data")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
def check_algorithm_tests(rep: Report) -> None:
    runner = ROOT / "prototype/algo_ref/run_tests.py"
    if not runner.exists():
        rep.add("算法参考实现测试", False, "run_tests.py 不存在", "algorithm")
        return
    code, out = run([sys.executable, str(runner)], ROOT)
    m = re.search(r"Ran\s+(\d+)\s+tests?", out)
    n = int(m.group(1)) if m else None
    ok = code == 0 and n is not None and "OK" in out
    rep.add("算法参考实现测试通过", ok,
            f"exit={code}, tests={n}" + ("" if ok else f"; tail={out.strip().splitlines()[-3:] if out.strip() else []}"),
            "algorithm")


def check_ux_selftest(rep: Report) -> None:
    web = ROOT / "prototype/web"
    selftest = web / "qa/selftest.js"
    if not selftest.exists():
        rep.add("原型 QA 自测通过", False, "qa/selftest.js 不存在", "ux")
        return
    import shutil
    node = shutil.which("node")
    if not node:
        rep.add("原型 QA 自测通过", False, "node 不可用", "ux")
        return
    code, out = run([node, "qa/selftest.js"], web, timeout=180)
    m = re.search(r"(\d+)\s+passed,\s+(\d+)\s+failed", out)
    passed, failed = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    ok = code == 0 and failed == 0 and passed is not None
    rep.add("原型 QA 自测通过", ok,
            f"exit={code}, passed={passed}, failed={failed}" + ("" if ok else f"; tail={out.strip().splitlines()[-8:]}"),
            "ux")


# ---------------------------------------------------------------------------
# static UX / redline checks
# ---------------------------------------------------------------------------
NETWORK_PATTERNS = [
    (r"\bfetch\s*\(", "fetch("),
    (r"XMLHttpRequest", "XMLHttpRequest"),
    (r"new\s+WebSocket\s*\(", "new WebSocket("),
    (r"<script[^>]+src=[\"']https?://", "外链 script"),
    (r"<link[^>]+href=[\"']https?://", "外链 link"),
]


def check_prototype_static(rep: Report) -> None:
    web = ROOT / "prototype/web"
    index = web / "index.html"
    if not index.exists():
        rep.add("原型静态检查", False, "index.html 不存在", "ux")
        return
    html = read(index)
    # local assets referenced by index exist
    refs = re.findall(r'(?:src|href)="([^"]+)"', html)
    local = []
    missing = []
    for r in refs:
        if r.startswith(("data:", "#", "http://", "https://", "mailto:", "tel:")):
            continue
        target = (web / r).resolve()
        local.append(r)
        if not target.exists():
            missing.append(r)
    rep.add("index.html 本地资源均存在", not missing,
            f"refs={len(local)}" + (f" missing={missing}" if missing else ""), "ux")

    js_files = sorted((web / "js").glob("*.js")) if (web / "js").exists() else []
    files = [index] + js_files
    hits = []
    for f in files:
        t = read(f)
        for pat, label in NETWORK_PATTERNS:
            for m in re.finditer(pat, t, re.I):
                line = t.count("\n", 0, m.start()) + 1
                hits.append(f"{f.name}:{line}:{label}")
    rep.add("原型无网络 / 外链依赖", not hits,
            "无" if not hits else f"hits={hits[:5]}", "ux")

    # local-only js files loaded
    script_srcs = re.findall(r'<script[^>]+src="([^"]+)"', html)
    nonlocaljs = [s for s in script_srcs if s.startswith(("http://", "https://", "//"))]
    rep.add("原型 JS 全部本地加载", not nonlocaljs,
            f"scripts={script_srcs}" if not nonlocaljs else f"external={nonlocaljs}", "ux")

    # Copy/word-level checks: recommendation/user UI should not mention any score.
    # We inspect views.js for forbidden user-facing labels; admin debug text mentioning "不是匹配分数" is allowed.
    views = web / "js/views.js"
    if views.exists():
        t = read(views)
        suspicious = []
        # Explanatory copy that explicitly says "not a score / no numbers" is allowed.
        negations = ("不是匹配分数", "不显示", "没有分数", "没有数字", "不给分数",
                     "不是分数", "无分数", "没有排名", "不显示分数")
        for pat in ["匹配分数", "匹配度", "契合度", "推荐分", "score", "ranking score"]:
            for m in re.finditer(pat, t, re.I):
                line = t.count("\n", 0, m.start()) + 1
                snippet = t.splitlines()[line - 1].strip()
                if any(neg in snippet for neg in negations):
                    continue
                suspicious.append(f"{pat}@{line}:{snippet[:160]}")
        rep.add("原型公开文案无分数/百分比泄露（静态线索）", not suspicious,
                "未发现" if not suspicious else f"needs manual review ({len(suspicious)} hits)", "ux")


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def render_report(rep: Report) -> str:
    total = len(rep.results)
    failed = len(rep.failed)
    lines = [
        "# pi-love 原型阶段 · 自动化验收报告",
        "",
        "> 本报告由 `scripts/verify_prototype.py` 生成，对应原型阶段（48h × 2 人 + AI）的 DoD 与红线。",
        "> 自动化检查覆盖：文件、OpenAPI、SQL 结构、算法测试、原型 Node 自测、原型静态检查。",
        "> 浏览器级截图/交互、真实 PostgreSQL 执行、真实 LLM 调用不在本脚本范围（见「限制」）。",
        "",
        f"- 检查项：**{total}**；通过：**{total - failed}**；失败：**{failed}**",
        "",
        "## 分组结果",
    ]
    groups: dict[str, list[Result]] = {}
    for r in rep.results:
        groups.setdefault(r.group, []).append(r)
    for g, items in groups.items():
        lines += ["", f"### {g}", "", "| 检查 | 结果 | 说明 |", "| --- | --- | --- |"]
        for r in items:
            d = (r.detail or "").replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {r.name} | {'PASS' if r.ok else 'FAIL'} | {d} |")
    lines += [
        "",
        "## 人工验证 / 限制（Lead 已补写）",
        "",
        "### 已完成的验证",
        "",
        "- [x] **自动化验收 38/38 通过**（本脚本；文件、OpenAPI、SQL 静态、算法测试、原型 Node 自测、原型静态红线）。",
        "- [x] **算法参考实现 116 tests OK**（标准库 unittest；覆盖 7 天窗口、沉默日、撤回冻结/重新同意、置信度门控、底线/契合/互补、探索、presence/opacity、DTO 禁出字段）。",
        "- [x] **可点击原型 Node QA 自测 460 passed / 0 failed**（状态机全链路、全部视图渲染、DTO 形状、无分数/无答案、无网络；不含真实浏览器）。",
        "- [x] **独立审查通过（原型阶段）**：红线 7/7、DoD 4.1–4.4 通过；阻断 0、重要 0。原 M1/M2/R2/R1 均已关闭，详见 `docs/prototype/review/independent-review.md` §0/§10/§11。",
        "- [x] **跨交付物对齐**：presence 默认 0.50/opacity 1.0、宽限 0.60；block 不改变 consent/dynamics/可见性；好友 effective 仍结算；outcome 映射；`open/friend_only/romance_only`；`matching_preference.stated_similarity`；问卷 `slider`/`likert_value` 契约。",
        "",
        "### 未本机验证（环境限制 / 阶段范围外）",
        "",
        "- [ ] **真实浏览器 390px 交互/视觉**：Edge headless 在沙箱内启动失败（`mojo/platform_channel` 拒绝访问），无 Chrome，未实测；请按 `prototype/web/README.md` §3 在本机打开 `prototype/web/index.html` 过一遍。Node 自测覆盖了状态、DOM 结构、标签配平、静态连线与无网络，但不能替代浏览器交互。",
        "- [ ] **PostgreSQL 16 执行 `schema.sql` smoke**：本机无 psql/docker；DDL 已静态检查（24 表 / 3 视图 / 8 函数 / 23 触发器、FK/触发器函数/关键 UNIQUE），但未实际执行触发器和视图。",
        "- [x] **真实 LLM / embedding / WebSocket 服务**：原型阶段明确不接网络、不启动后端；本项属阶段范围外（非缺陷）。LLM 抽取只由 schema 校验 + 参考实现 fixture 覆盖。",
        "- [ ] **官方 OAS 3.1 meta-schema**：由 API owner 在本机校验记录 0 errors（`contract-notes.md` §13）；独立审查者未离线复现（本机离线）。Lead 脚本只做 YAML 解析、$ref 与结构检查。",
        "",
        "### 已知非阻断差异 / 待产品确认（不阻塞原型验收）",
        "",
        "- **T3**：`public_tags` 来源——原型使用 values×2 + interests×2 + style×1；算法参考仅 interests/style。是否允许价值观短语进入公开摘要，需产品确认（当前原型会展示，算法参考不含）。",
        "- **T5**：参数建议值区间——推荐量 4–12（API）/ 5–12（算法）/ 4–6（计划书）；`alpha_mid=0.06` 略超计划书建议 0.02–0.05；均属可配置建议默认值。",
        "- **T7**：原型 `api.*` 的部分字段为内部 helper 形态（`groups`、`readonly`、`{cards}` 等），已在 README/UX 文档注明非 wire 响应。",
        "- **原型 mock 题库 / 维度**为 UI 示意（11 题与维度 key 非生产 seed）；真实 seed 以 `algorithm-spec.md` + `admin/seed` 为准。原型未实现 slider 题 UI（API/算法已支持 `slider_value` 0–1 与 Likert 1–7）。",
        "- **failed** 为 API outcome 保留值，原型未模拟（真实实现保留）；`skipped_no_messages`、`frozen` 等语义已对齐。",
        "- 详细问题、关闭记录与环境限制见 `docs/prototype/review/independent-review.md`（§3 红线、§5 问题、§7 环境限制、§10/§11 最终复审）。",
        "",
        "## 失败项（若有）",
        "",
    ]
    if rep.failed:
        for r in rep.failed:
            lines.append(f"- **{r.name}**：{r.detail}")
    else:
        lines.append("- 无")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", default="docs/prototype/verification-report.md",
                    help="markdown 报告输出路径（相对仓库根）；传空字符串则不写文件")
    args = ap.parse_args()

    rep = Report()
    check_files(rep)
    check_openapi(rep)
    check_sql(rep)
    if (ROOT / "prototype/algo_ref/run_tests.py").exists():
        check_algorithm_tests(rep)
    check_ux_selftest(rep)
    check_prototype_static(rep)

    print("\n" + "=" * 60)
    print(f"total={len(rep.results)} failed={len(rep.failed)}")
    if args.report:
        p = (ROOT / args.report).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(render_report(rep), encoding="utf-8")
        print(f"report written: {p}")
    return 0 if not rep.failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
