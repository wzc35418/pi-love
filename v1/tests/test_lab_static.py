"""Independent QA — v1.1 Lab page + fixed-panel layout static checks.

Covers docs/v1/LAB.md §0/§6/§7 and the Lead's fixed-size app panel change:
  * lab.html/lab.css/lab.js exist; local-only refs; no external network; no inline
    handlers; no unescaped innerHTML injection patterns; notice copy + 5 sections +
    admin login prompt present.
  * lab CSS: fixed viewport height (100dvh), header/nav fixed in flex/grid shell,
    `.lab-content` is the only scrolling area, body/html overflow hidden, min-height:0.
  * main app CSS: 430px × min(880px, 100dvh-48px) fixed panel, `.app` flex column,
    `.app-frame` flex, `.page`/`#main` overflow-y, chat composer pinned in the panel,
    chat bubbles opacity 1.
  * admin page contains the `/lab.html` link (new tab, noopener, top of admin view),
    only in the admin view.

Run (repo root):
    python -m unittest v1.tests.test_lab_static -v
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

from v1.tests.qa_support import ROOT

WEB = ROOT / "v1" / "web"
LAB_HTML = WEB / "lab.html"
LAB_CSS = WEB / "css" / "lab.css"
LAB_JS = WEB / "js" / "lab.js"
APP_CSS = WEB / "css" / "app.css"
VIEWS_JS = WEB / "js" / "views.js"
APP_JS = WEB / "js" / "app.js"
APP_HTML = WEB / "index.html"


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def _parse_decls(inner: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for m in re.finditer(r'([\w-]+)\s*:\s*([^;]+)', inner):
        name = m.group(1).lower()
        val = re.sub(r'\s+', ' ', m.group(2)).strip().lower()
        out.setdefault(name, []).append(val)
    return out


def parse_css_rules(css_text: str) -> list[tuple[str, dict[str, list[str]]]]:
    """Flatten CSS (recursing into @media/@supports/@layer) into [(selector, declarations)]."""
    text = re.sub(r'/\*.*?\*/', '', css_text, flags=re.S)
    rules: list[tuple[str, dict[str, list[str]]]] = []

    def parse_block(body: str) -> None:
        i, n = 0, len(body)
        while i < n:
            j = body.find('{', i)
            if j < 0:
                break
            prelude = body[i:j].strip()
            depth, k = 1, j + 1
            while k < n and depth:
                if body[k] == '{':
                    depth += 1
                elif body[k] == '}':
                    depth -= 1
                k += 1
            inner = body[j + 1:k - 1]
            if prelude.startswith('@'):
                head = prelude.split(None, 1)[0]
                if head in ('@media', '@supports', '@layer'):
                    parse_block(inner)
            elif prelude:
                rules.append((prelude, _parse_decls(inner)))
            i = k

    parse_block(text)
    return rules


def rules_matching(rules, selector_re: str):
    """Return [(single_selector, decls)] for selectors matching the regex."""
    out = []
    for sel_group, decls in rules:
        for sel in sel_group.split(','):
            sel_norm = ' '.join(sel.split())
            if re.search(selector_re, sel_norm):
                out.append((sel_norm, decls))
    return out


def any_decl(candidates, prop: str, pred) -> bool:
    for _sel, decls in candidates:
        for val in decls.get(prop, []):
            if pred(val):
                return True
    return False


class TestLabStatic(unittest.TestCase):
    # ---------------------------------------------------------------- files / content / escaping
    def test_lab_files_local_refs_notice_and_sections(self):
        for p in (LAB_HTML, LAB_CSS, LAB_JS):
            self.assertTrue(p.is_file(), f"missing Lab asset: {p.relative_to(ROOT)}")
            self.assertGreater(p.stat().st_size, 200, f"Lab asset suspiciously small: {p.name}")
        html = _read(LAB_HTML)
        css = _read(LAB_CSS)
        js = _read(LAB_JS)
        self.assertIn("<html", html.lower())
        refs = re.findall(r'(?:src|href)\s*=\s*["\']([^"\']+)["\']', html)
        self.assertIn("/css/lab.css", refs, f"lab.html must load /css/lab.css: {refs}")
        self.assertIn("/js/lab.js", refs, f"lab.html must load /js/lab.js: {refs}")
        # no external network references in any Lab asset (inline SVG namespaces excluded)
        allowed = ("www.w3.org",)
        for name, text in (("lab.html", html), ("lab.css", css), ("lab.js", js)):
            for m in re.finditer(r'https?://[^\s"\'<>)]+', text):
                host = m.group(0).split("//", 1)[1].split("/", 1)[0].lower()
                self.assertTrue(any(host == h or host.endswith("." + h) for h in allowed),
                                f"{name}: external URL not allowed in Lab: {m.group(0)}")
            self.assertNotRegex(text, r'@import\s+(?:url\()?\s*["\']?(?:https?:)?//', f"{name}: remote @import")
            self.assertNotRegex(text, r'url\(\s*["\']?//', f"{name}: protocol-relative url()")
        # always-visible internal-data notice copy
        for phrase in ("内部调试数据", "仅管理员可见", "不用于用户展示"):
            self.assertIn(phrase, html, f"lab.html must show the admin-only notice ({phrase})")
        # five sections in nav
        for label in ("画像", "匹配", "会话", "抽取", "参数与维度"):
            self.assertIn(label, html, f"lab.html nav missing section label {label}")
        self.assertIn('id="lab-content"', html)
        self.assertIn('id="lab-nav"', html)
        # unauthenticated / non-admin login hint + one-click demo login + back link
        self.assertIn("请使用演示管理员账号登录", js)
        self.assertIn("以林夏演示登录", js)
        self.assertIn("/api/auth/demo", js)
        self.assertIn("返回主应用", html)
        self.assertIn("返回用户端", js)
        # boot gating: GET /api/me first; only is_admin === true proceeds to /api/admin/lab/*;
        # 401 -> login view, 403 -> forbidden view, both clear any debug data and render no data.
        boot_i = js.find("async function boot()")
        self.assertGreater(boot_i, -1, "lab.js boot() not found")
        boot_seg = js[boot_i:boot_i + 2600]
        self.assertIn("await api.me()", boot_seg)
        self.assertIn("u.is_admin !== true", boot_seg)
        self.assertIn("api.labMeta()", boot_seg)
        self.assertLess(boot_seg.find("await api.me()"), boot_seg.find("u.is_admin !== true"),
                        "boot must check /api/me before requesting lab data")
        self.assertLess(boot_seg.find("u.is_admin !== true"), boot_seg.find("api.labMeta()"),
                        "boot must gate on is_admin before the first /api/admin/lab/* call")
        self.assertIn("state.auth = 'forbidden'", boot_seg)
        self.assertIn("clearLabData()", boot_seg)
        self.assertIn("if (state.auth !== 'ok') return;", js, "section loaders must refuse to fetch unless auth is ok")
        # lab JS must not talk to any external origin
        self.assertNotRegex(js, r'fetch\s*\(\s*["\']\s*(?:https?:)?//')

    def test_lab_no_inline_handlers_and_html_injection_guards(self):
        html = _read(LAB_HTML)
        js = _read(LAB_JS)
        # HTML: no inline event handler attributes
        inline_attr = re.findall(r'\son(?:click|change|input|submit|keydown|keyup|keypress|focus|blur|load|error|mousedown|mouseup)\s*=', html, flags=re.I)
        self.assertEqual(inline_attr, [], f"inline event handlers in lab.html: {inline_attr}")
        # JS: no inline handler strings / setAttribute('on...'), uses addEventListener
        bad_js = re.findall(r'on(?:click|change|input|submit|keydown|keyup|focus|blur)\s*=\s*["\']', js, flags=re.I)
        self.assertEqual(bad_js, [], f"inline handler strings generated by lab.js: {bad_js}")
        self.assertNotIn("setAttribute('on", js)
        self.assertNotIn('setAttribute("on', js)
        self.assertGreaterEqual(js.count("addEventListener("), 2, "lab.js should bind events via addEventListener")
        # no dynamic code execution / document.write / unchecked HTML sinks
        for bad in ("document.write(", "insertAdjacentHTML(", "eval(", "new Function("):
            self.assertNotIn(bad, js, f"lab.js must not use {bad}")
        self.assertNotIn("outerHTML", js, "lab.js should not use outerHTML")
        # innerHTML sinks: only renderContent(state)/renderHeader(state) (all data escaped via esc())
        sinks = re.findall(r'\.innerHTML\s*=\s*([^;]+);', js)
        self.assertTrue(sinks, "expected the two whitelisted render sinks in lab.js")
        for rhs in sinks:
            rhs = rhs.strip()
            self.assertRegex(rhs, r'^(?:renderContent|renderHeader)\(state\)$',
                             f"lab.js innerHTML must only receive whitelisted fully-escaped render output, got: {rhs!r}")
        self.assertTrue(any(rhs.strip() == "renderContent(state)" for rhs in sinks))
        # esc() helper escapes the five HTML-significant characters
        for frag in (r"replace(/&/g, '&amp;')", r"replace(/</g, '&lt;')", r"replace(/>/g, '&gt;')",
                     """replace(/"/g, '&quot;')""", r"replace(/'/g, '&#39;')"):
            self.assertIn(frag, js, f"esc() helper should escape {frag}")
        self.assertGreaterEqual(js.count("esc("), 80, "render code should consistently wrap data with esc()")
        # raw JSON is rendered via esc(pretty(...)); pretty() must never be inserted raw into HTML
        for i, line in enumerate(js.splitlines(), 1):
            if "pretty(" in line:
                allowed = ("esc(", "chip(", "function pretty", "return pretty(v)", "rawText = pretty(", "var text = pretty(")
                self.assertTrue(any(a in line for a in allowed),
                                f"lab.js:{i}: pretty() used outside escaped/chip/helper context: {line.strip()[:180]}")
        self.assertIn("esc(rawText)", js, "raw JSON <pre> must be escaped with esc(rawText)")
        # chip() escapes its text (pretty() inside chip is safe)
        m = re.search(r'function\s+chip\s*\(([^)]*)\)\s*\{([^}]*)\}', js, flags=re.S)
        self.assertIsNotNone(m, "chip() helper not found")
        self.assertIn("esc(", m.group(2), "chip() must escape its text")

    # ---------------------------------------------------------------- Lab CSS fixed viewport + inner scroll
    def test_lab_css_fixed_viewport_internal_scrolling(self):
        css = _read(LAB_CSS)
        self.assertIn("100dvh", css, "Lab must size the shell with 100dvh (with 100vh fallback)")
        rules = parse_css_rules(css)
        # html, body: height 100% + overflow hidden (no body-level scroll)
        body_rules = rules_matching(rules, r'(^|[ ,])body([ ,]|$)|^html([ ,]|$)')
        self.assertTrue(any_decl(body_rules, "overflow", lambda v: v == "hidden"),
                        "html/body must set overflow: hidden")
        self.assertTrue(any_decl(body_rules, "height", lambda v: v in ("100%", "100dvh", "100vh")),
                        "html/body must set height: 100%")
        # .lab-root: fixed viewport height, flex column shell, hidden overflow, min-height 0
        root_rules = rules_matching(rules, r'\.lab-root\b')
        self.assertTrue(any_decl(root_rules, "height", lambda v: "100dvh" in v), ".lab-root must have height: 100dvh")
        self.assertTrue(any_decl(root_rules, "display", lambda v: v == "flex"), ".lab-root should be a flex column")
        self.assertTrue(any_decl(root_rules, "flex-direction", lambda v: v == "column"), ".lab-root flex-direction: column")
        self.assertTrue(any_decl(root_rules, "overflow", lambda v: v == "hidden"), ".lab-root overflow: hidden")
        self.assertTrue(any_decl(root_rules, "min-height", lambda v: v == "0"), ".lab-root min-height: 0")
        # header stays put (flex: 0 0 auto) - not part of the scrolling content
        header_rules = rules_matching(rules, r'\.lab-header\b')
        self.assertTrue(any_decl(header_rules, "flex", lambda v: v.startswith("0 0 auto")),
                        ".lab-header should be flex: 0 0 auto (fixed in the viewport shell)")
        # workspace + nav: fills remaining height; nav has its own scroll; no page scroll
        ws_rules = rules_matching(rules, r'\.lab-workspace\b')
        self.assertTrue(any_decl(ws_rules, "min-height", lambda v: v == "0"))
        self.assertTrue(any_decl(ws_rules, "overflow", lambda v: v == "hidden"))
        self.assertTrue(any_decl(ws_rules, "display", lambda v: v == "flex"))
        nav_rules = rules_matching(rules, r'\.lab-nav\b')
        self.assertTrue(any_decl(nav_rules, "overflow-y", lambda v: v in ("auto", "scroll")),
                        ".lab-nav should scroll internally when needed")
        self.assertTrue(any_decl(nav_rules, "flex", lambda v: v.startswith("0 0")),
                        ".lab-nav should be a fixed-width flex item")
        # .lab-content: the main scroll container, min-height 0
        content_rules = rules_matching(rules, r'\.lab-content\b')
        self.assertTrue(content_rules, ".lab-content rule not found")
        self.assertTrue(any_decl(content_rules, "overflow-y", lambda v: v in ("auto", "scroll")),
                        ".lab-content must be the scrolling content area (overflow-y:auto)")
        self.assertTrue(any_decl(content_rules, "min-height", lambda v: v == "0"),
                        ".lab-content must set min-height: 0")
        self.assertTrue(any_decl(content_rules, "flex", lambda v: v.startswith("1 1 auto")),
                        ".lab-content should flex-fill the workspace")
        # no rule lets the body scroll
        body_overflow = [v for _sel, decls in body_rules for v in decls.get("overflow", [])]
        self.assertTrue(body_overflow and all(v == "hidden" for v in body_overflow),
                        f"html/body overflow must stay hidden: {body_overflow}")

    # ---------------------------------------------------------------- main app fixed panel + admin link
    def test_main_app_fixed_panel_css_and_admin_lab_link(self):
        css = _read(APP_CSS)
        rules = parse_css_rules(css)
        self.assertRegex(css, r'--max-w\s*:\s*430px', "main app panel width variable should be 430px")
        # no body-level scroll; panel height = viewport (desktop min(880px, 100dvh - 48px))
        body_rules = rules_matching(rules, r'(^|[ ,])body([ ,]|$)|^html([ ,]|$)')
        self.assertTrue(any_decl(body_rules, "overflow", lambda v: v == "hidden"),
                        "main app body must have overflow: hidden (fixed panel, inner scroll)")
        self.assertIn("100dvh", css)
        app_rules = rules_matching(rules, r'(^|[ .])\.app([ ,:]|$)')
        self.assertTrue(any_decl(app_rules, "display", lambda v: v == "flex"), ".app should be a flex column panel")
        self.assertTrue(any_decl(app_rules, "flex-direction", lambda v: v == "column"))
        self.assertTrue(any_decl(app_rules, "overflow", lambda v: v == "hidden"))
        self.assertTrue(any_decl(app_rules, "min-height", lambda v: v == "0"))
        self.assertTrue(any_decl(app_rules, "height", lambda v: "100dvh" in v), ".app must size to viewport height")
        self.assertTrue(any_decl(app_rules, "height",
                                 lambda v: re.fullmatch(r'min\(\s*880px\s*,\s*calc\(\s*100dvh\s*-\s*48px\s*\)\s*\)', v) is not None),
                        "desktop .app height must be min(880px, calc(100dvh - 48px))")
        self.assertTrue(any_decl(app_rules, "width", lambda v: "var(--max-w)" in v), ".app width: var(--max-w)")
        self.assertTrue(any_decl(app_rules, "max-width", lambda v: "var(--max-w)" in v))
        # short-viewport fix (Lead/UX after baseline): no 560px min-height; cap at viewport - 48px
        self.assertTrue(any_decl(app_rules, "max-height",
                                 lambda v: re.fullmatch(r'calc\(\s*100dvh\s*-\s*48px\s*\)', v) is not None),
                        "desktop .app should cap max-height at calc(100dvh - 48px) for short viewports")
        self.assertTrue(any_decl(app_rules, "border-radius", lambda v: "30px" in v))
        # frame + header/tabbar stay fixed; .page (#main) is the scroll container
        frame_rules = rules_matching(rules, r'\.app-frame\b')
        self.assertTrue(any_decl(frame_rules, "display", lambda v: v == "flex"))
        self.assertTrue(any_decl(frame_rules, "flex-direction", lambda v: v == "column"))
        self.assertTrue(any_decl(frame_rules, "overflow", lambda v: v == "hidden"))
        self.assertTrue(any_decl(frame_rules, "min-height", lambda v: v == "0"))
        top_rules = rules_matching(rules, r'\.topbar\b')
        self.assertTrue(any_decl(top_rules, "flex", lambda v: v.startswith("0 0 auto")), ".topbar stays fixed in panel")
        tab_rules = rules_matching(rules, r'\.tabbar\b')
        self.assertTrue(any_decl(tab_rules, "flex", lambda v: v.startswith("0 0 auto")), ".tabbar stays fixed in panel")
        page_rules = rules_matching(rules, r'\.page\b')
        self.assertTrue(any_decl(page_rules, "overflow-y", lambda v: v in ("auto", "scroll")),
                        ".page must be the scrolling container (overflow-y:auto)")
        self.assertTrue(any_decl(page_rules, "min-height", lambda v: v == "0"))
        self.assertTrue(any_decl(page_rules, "flex", lambda v: v.startswith("1 1 auto")))
        # UX small-viewport follow-up: login & onboarding views scroll inside the fixed panel too
        for cls in ("login-wrap", "onb-wrap"):
            sub = rules_matching(rules, r'\.' + cls + r'\b')
            self.assertTrue(sub, f".{cls} rule not found")
            self.assertTrue(any_decl(sub, "overflow-y", lambda v: v in ("auto", "scroll")),
                            f".{cls} should scroll internally when content is tall")
            self.assertTrue(any_decl(sub, "min-height", lambda v: v == "0"), f".{cls} min-height: 0")
            self.assertTrue(any_decl(sub, "flex", lambda v: v.startswith("1 1 auto")), f".{cls} flex: 1 1 auto")
        # view code: #main is the scroll container
        views = _read(VIEWS_JS)
        app_js = _read(APP_JS)
        self.assertIn('id="main"', views, "main app renders a #main element")
        self.assertIn('class="login-wrap" id="main"', views,
                      "login view (outside app-frame) must still expose #main so the shared scroll logic works")
        self.assertIn("getElementById('main')", app_js, "app.js should target #main as the scroll container")
        # chat composer stays fixed at the bottom of the panel (flex item, not scrolling away)
        comp_rules = rules_matching(rules, r'chat-composer\b')
        self.assertTrue(comp_rules, "chat composer CSS rule missing")
        self.assertTrue(
            any_decl(comp_rules, "flex", lambda v: v.startswith("0 0 auto"))
            or any_decl(comp_rules, "position", lambda v: v in ("fixed", "sticky")),
            "chat composer must be pinned in the fixed panel (flex:0 0 auto or position sticky/fixed)")
        self.assertTrue(any_decl(comp_rules, "position", lambda v: v in ("relative", "sticky", "fixed")))
        # chat bubbles are never faded
        bubble_rules = rules_matching(rules, r'bubble\b')
        self.assertTrue(bubble_rules, "bubble opacity guard rule missing")
        self.assertTrue(any_decl(bubble_rules, "opacity", lambda v: v.replace(" ", "") == "1!important"),
                        "chat bubbles must keep opacity: 1 !important")
        # main app admin page contains the lab link at the top, opening in a new tab; only in admin view
        self.assertEqual(views.count("/lab.html"), 1, "the /lab.html link must appear exactly once (admin view only)")
        self.assertEqual(_read(APP_HTML).count("lab.html"), 0, "lab link must not be embedded in index.html")
        admin_start = views.find("function admin(state)")
        denied_start = views.find("function adminDenied(state)")
        self.assertGreater(admin_start, -1, "admin view function not found")
        self.assertGreater(denied_start, admin_start, "adminDenied function not found after admin")
        admin_seg = views[admin_start:denied_start]
        self.assertIn('href="/lab.html"', admin_seg)
        self.assertIn('target="_blank"', admin_seg)
        self.assertIn('rel="noopener"', admin_seg)
        self.assertIn("打开算法调试台（宽屏）", admin_seg)
        # "top of admin page": the entry appears before the stats/jobs sections
        self.assertLess(admin_seg.find("/lab.html"), admin_seg.find("admin-stats"),
                        "lab entry link should be at the top of the admin view (before stats/jobs)")
        self.assertLess(admin_seg.find("/lab.html"), admin_seg.find("data-action=\"admin-settle\""),
                        "lab entry link should precede settlement controls")
        # lab link is not part of the ordinary user tabbar
        tabbar_start = views.find("function tabbar(")
        self.assertGreater(tabbar_start, -1)
        tabbar_seg = views[tabbar_start:tabbar_start + 1500]
        self.assertNotIn("lab.html", tabbar_seg, "普通用户 tabbar 不应出现 lab 入口")


if __name__ == "__main__":
    unittest.main(verbosity=2)
