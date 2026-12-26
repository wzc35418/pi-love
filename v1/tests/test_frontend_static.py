"""Independent QA — v1 frontend static / redline checks (contract §7 F, G part).

These are static checks over `v1/web/**` (no browser automation available in this
environment). Runtime behaviour of the front-end is additionally covered by the
owner's Node selftest (run informationally by scripts/verify_v1.py) and by API
level checks in test_e2e_api.py / test_e2e_redlines.py.

Run (repo root):
    python -m unittest v1.tests.test_frontend_static -v
"""
from __future__ import annotations

import re
import shutil
import subprocess
import unittest
from pathlib import Path

from v1.tests.qa_support import ROOT

WEB = ROOT / "v1" / "web"
RUNTIME_SUFFIXES = (".html", ".css", ".js")
# v1.1: the Lab debug console is an admin-only page that intentionally renders internal
# debug data (raw answers, dimension value/confidence, score/c/k/s, order_key, a7/l7).
# It is NOT user-facing copy; docs/v1/LAB.md §0/§4.1/§6 require those values to be shown
# only there. The "no score/confidence/answer wording" scan below therefore covers the
# user-facing main app only; Lab static checks live in test_lab_static.py and Lab API
# auth/redline regression live in test_lab_e2e.py.
LAB_ONLY_ASSETS = {"lab.html", "css/lab.css", "js/lab.js"}


def runtime_files() -> list[Path]:
    out = []
    if not WEB.exists():
        return out
    for p in sorted(WEB.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in RUNTIME_SUFFIXES:
            continue
        rel_parts = p.relative_to(WEB).parts
        if "qa" in rel_parts:  # owner's selftests contain regexes that describe the redlines themselves
            continue
        out.append(p)
    return out


def read_runtime() -> dict[str, str]:
    return {str(p.relative_to(WEB)).replace("\\", "/"): p.read_text(encoding="utf-8", errors="replace")
            for p in runtime_files()}


class TestFrontendStatic(unittest.TestCase):
    def test_web_files_exist_and_index_refs_are_local(self):
        self.assertTrue(WEB.is_dir(), f"v1/web missing: {WEB}")
        index = WEB / "index.html"
        self.assertTrue(index.is_file(), "v1/web/index.html missing")
        html = index.read_text(encoding="utf-8")
        refs = re.findall(r'(?:src|href)\s*=\s*["\']([^"\']+)["\']', html)
        local = []
        for ref in refs:
            if ref.startswith(("data:", "#", "mailto:", "javascript:")):
                continue
            self.assertFalse(ref.startswith(("http://", "https://", "//")), f"external ref in index.html: {ref}")
            if ref.startswith("/api/"):
                continue
            self.assertTrue(ref.startswith("/"), f"index.html ref should be root-relative local path: {ref}")
            local.append(ref)
        local_paths = [r.split("?", 1)[0] for r in local]
        self.assertTrue(any(r.endswith(".js") for r in local_paths), f"index.html should load local JS: {refs}")
        self.assertTrue(any(r.endswith(".css") for r in local_paths), f"index.html should load local CSS: {refs}")
        for ref in local:
            self.assertTrue((WEB / ref.split("?", 1)[0].lstrip("/")).is_file(), f"index.html references missing asset: {ref}")
        # runtime files are present and non-trivial
        files = runtime_files()
        self.assertTrue(any(p.suffix == ".js" for p in files), "no runtime JS files in v1/web")
        self.assertTrue(any(p.suffix == ".css" for p in files), "no CSS files in v1/web")

    def test_js_syntax_node_check(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available in this environment")
        js_files = sorted(WEB.rglob("*.js")) if WEB.exists() else []
        self.assertTrue(js_files, "no JS files under v1/web")
        failures = []
        for f in js_files:
            r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True, timeout=60)
            if r.returncode != 0:
                failures.append(f"{f.relative_to(ROOT)}: {r.stderr.strip()[:400] or r.stdout.strip()[:400]}")
        self.assertEqual(failures, [], "node --check failures:\n" + "\n".join(failures))

    def test_no_external_network_references(self):
        sources = read_runtime()
        self.assertTrue(sources, "no runtime frontend sources found")
        allowed_hosts = ("www.w3.org",)  # SVG/XML namespaces only
        hits = []
        for name, text in sources.items():
            for m in re.finditer(r'https?://[^\s"\'<>)]+', text):
                url = m.group(0)
                host = url.split("//", 1)[1].split("/", 1)[0].lower()
                if not any(host == h or host.endswith("." + h) for h in allowed_hosts):
                    line = text[:m.start()].count("\n") + 1
                    hits.append(f"{name}:{line}: {url}")
            for m in re.finditer(r'url\(\s*["\']?//[^\s"\'<>)]+', text):
                line = text[:m.start()].count("\n") + 1
                hits.append(f"{name}:{line}: protocol-relative url(): {m.group(0)}")
            for m in re.finditer(r'@import\s+(?:url\()?\s*["\']?//', text):
                line = text[:m.start()].count("\n") + 1
                hits.append(f"{name}:{line}: remote @import")
            for m in re.finditer(r'(?:src|href)\s*=\s*["\']//[^"\']+', text):
                line = text[:m.start()].count("\n") + 1
                hits.append(f"{name}:{line}: protocol-relative attribute: {m.group(0)}")
        self.assertEqual(hits, [], "external network references in frontend runtime assets:\n" + "\n".join(hits))
        # same-origin API usage via fetch; no WebSocket / EventSource / XHR / sendBeacon
        js_all = "\n".join(v for k, v in sources.items() if k.endswith(".js"))
        self.assertTrue(bool(re.search(r'(?:\bfetch\b|\bfetchFn\b)\s*\(', js_all)),
                        "frontend should call the network layer via fetch/fetchFn")
        for pat in (r'new\s+WebSocket\b', r'\bEventSource\s*\(', r'\bsendBeacon\s*\(', r'\bXMLHttpRequest\b'):
            m = re.search(pat, js_all)
            self.assertIsNone(m, f"unexpected network primitive in frontend (deviation says polling only): {pat} -> {m.group(0) if m else ''}")
        self.assertTrue("'/api/" in js_all or '"/api/' in js_all,
                        "frontend should call the same-origin /api/* endpoints")
        self.assertTrue("credentials: 'same-origin'" in js_all or 'credentials: "same-origin"' in js_all,
                        "API fetch should declare credentials: 'same-origin'")
        # no fetch call with an absolute external URL literal
        self.assertIsNone(re.search(r'(?:fetchFn|fetch)\s*\(\s*["\']\s*(?:https?:)?//', js_all),
                          "fetch() to an external URL found")

    def test_no_scores_percentages_or_answer_leaks_in_ui_sources(self):
        sources = {k: v for k, v in read_runtime().items() if k not in LAB_ONLY_ASSETS}
        self.assertTrue(sources, "no user-facing runtime sources to scan")
        eng = re.compile(
            r'(?i)\b(?:score|match_score|total_score|confidence|order_key|rank_key|likert_value|'
            r'dimension_key|dimension_label|percent|percentage)\b')
        a7l7 = re.compile(r'(?i)\b(?:a7|l7)\b')
        zh = re.compile(r'匹配分数|匹配度|百分比|置信度|原始答案')
        disclaim = ("不展示", "不显示", "不含", "没有", "不出现", "never", "no score", "not shown")
        hits = []
        for name, text in sources.items():
            lines = text.splitlines()
            for pattern in (eng, a7l7, zh):
                for m in pattern.finditer(text):
                    line_no = text.count("\n", 0, m.start()) + 1
                    line = lines[line_no - 1] if 0 < line_no <= len(lines) else ""
                    if any(d in line for d in disclaim):
                        continue
                    hits.append(f"{name}:{line_no}: token {m.group(0)!r} in: {line.strip()[:160]}")
        self.assertEqual(hits, [], "score/percentage/raw-answer wording in frontend sources:\n" + "\n".join(hits))

    def test_opacity_scope_chat_bubbles_never_faded_and_cards_only(self):
        sources = read_runtime()
        # --- CSS: any opacity on chat-bubble / message selectors must be a full-opacity reset
        css = "\n".join(v for k, v in sources.items() if k.endswith(".css"))
        blocks = re.findall(r'([^{}]+)\{([^{}]*)\}', css, flags=re.S)
        bubble_rules = []
        bad = []
        for sel, decls in blocks:
            sel_clean = re.sub(r'/\*.*?\*/', '', sel, flags=re.S).strip()
            if not re.search(r'(bubble|msg__|\.msg\b|\.messages\b|\.message\b)', sel_clean):
                continue
            for dm in re.finditer(r'opacity\s*:\s*([^;]+)', decls):
                val = dm.group(1).strip().lower()
                norm = re.sub(r'\s*!important\s*', '', val).strip()
                bubble_rules.append((sel_clean.replace("\n", " ")[:120], norm))
                if norm not in ("1", "1.0", "initial", "unset", "inherit"):
                    bad.append(f"{sel_clean.strip()[:100]} -> opacity: {val}")
        self.assertEqual(bad, [], "message/bubble elements must never be faded:\n" + "\n".join(bad))
        self.assertTrue(
            any(re.search(r'(bubble|msg__)', sel) and val in ("1", "1.0") for sel, val in bubble_rules),
            f"expected an explicit opacity:1 guard on chat bubbles; found bubble opacity rules: {bubble_rules}")

        # --- JS: the only list fade must be applied to conversation cards via dynamics.opacity
        views = sources.get("js/views.js", "")
        self.assertTrue(views, "js/views.js missing")
        self.assertIn("conv-card", views)
        # find cardOpacity() and verify it clamps to the 0.2 floor and reads dynamics.opacity
        m = re.search(r'function\s+cardOpacity\s*\([^)]*\)\s*\{', views)
        self.assertIsNotNone(m, "cardOpacity() helper not found")
        body = views[m.end():m.end() + 700]
        self.assertIn("dynamics.opacity", body, "cardOpacity must use dynamics.opacity")
        self.assertRegex(body, r'Math\.max\(\s*0?\.2\b', "cardOpacity must clamp opacity to the 0.2 floor")
        # inline opacity on cards only; no bubble/message line carries opacity
        card_fade = [ln for ln in views.splitlines() if "conv-card" in ln and "opacity" in ln]
        self.assertTrue(card_fade, "conversation cards should apply dynamics opacity")
        offenders = []
        for name, text in sources.items():
            if not name.endswith(".js"):
                continue
            for i, ln in enumerate(text.splitlines(), 1):
                stripped = ln.strip()
                if stripped.startswith("//") or stripped.startswith("*"):
                    continue
                if "opacity" not in ln:
                    continue
                if re.search(r'(msg__bubble|bubble|\.msg\b|msg__meta|msg__row|消息气泡)', ln):
                    offenders.append(f"{name}:{i}: {stripped[:160]}")
        self.assertEqual(offenders, [], "opacity must not be applied to chat message bubble elements:\n" + "\n".join(offenders))
        # message template must not carry any inline opacity style
        for i, ln in enumerate(views.splitlines(), 1):
            if "msg__bubble" in ln:
                self.assertNotIn("opacity", ln, f"views.js:{i}: bubble template carries opacity: {ln.strip()[:160]}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
