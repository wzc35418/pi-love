#!/usr/bin/env python3
"""pi-love upstream watcher.

Polls a git remote branch. When the local branch is behind and the working tree is
clean, fast-forwards it. If the new commits touch functional paths, runs the v1
independent QA gate (34+ tests + live checks) and records the result.

- Passing updates: appended to docs/v1/upstream-watch/WATCH-LOG.md
- Failed tests / untestable situations: a Markdown issue doc under
  docs/v1/upstream-watch/issues/
- Generated reports live under docs/v1/upstream-watch/ which is .gitignored, so
  the working tree stays clean and auto-pull keeps working.
- It never discards or overwrites local uncommitted changes, never force-pushes,
  never auto-fixes code and never retries the same commit silently in a loop.

Run once:      python scripts/watch_upstream.py --once
Watch forever: python scripts/watch_upstream.py --interval 60
Test now:      python scripts/watch_upstream.py --test-now
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

DEFAULT_REPO = Path(__file__).resolve().parent.parent
REPORT_REL = Path("docs") / "v1" / "upstream-watch"
STATE_REL = Path(".tmp") / "upstream-watch-state.json"

FUNCTIONAL_PREFIXES = ("v1/", "scripts/", "prototype/")
FUNCTIONAL_EXACT = ("docs/v1/CONTRACT.md", "docs/v1/LAB.md")
FUNCTIONAL_SUFFIXES = (".bat",)

FAIL_RE = re.compile(r"(FAILED|FAIL:|ERROR:|AssertionError|Traceback|GATE:|V1 QA RESULT:|Ran \d+ tests)", re.I)


def now_str() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def short(sha: str | None) -> str:
    return (sha or "")[:7] or "?"


def is_functional(path: str) -> bool:
    p = path.replace("\\", "/")
    return p.startswith(FUNCTIONAL_PREFIXES) or p in FUNCTIONAL_EXACT or p.endswith(FUNCTIONAL_SUFFIXES)


def git(repo: Path, args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def git_text(repo: Path, args: list[str]) -> str:
    p = git(repo, args)
    return (p.stdout or "").strip()


class Watcher:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.repo = Path(args.repo).resolve()
        self.remote = args.remote
        self.branch = args.branch
        self.interval = max(5, args.interval)
        self.report_dir = self.repo / REPORT_REL
        self.issue_dir = self.report_dir / "issues"
        self.log_dir = self.report_dir / "logs"
        self.watch_log = self.report_dir / "WATCH-LOG.md"
        self.latest = self.report_dir / "LATEST.md"
        self.state_path = self.repo / STATE_REL
        self.state: dict = {}
        self.started_at = now_str()
        self.last_summary = "starting"
        for d in (self.report_dir, self.issue_dir, self.log_dir):
            d.mkdir(parents=True, exist_ok=True)

    # ---------- state ----------
    def load_state(self) -> None:
        try:
            self.state = json.loads(self.state_path.read_text(encoding="utf-8"))
            if not isinstance(self.state, dict):
                self.state = {}
        except Exception:
            self.state = {}

    def save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.state_path)

    # ---------- markdown helpers ----------
    def _ensure_watch_log(self) -> None:
        if not self.watch_log.exists():
            self.watch_log.write_text(
                "# pi-love upstream watcher log\n\n"
                "> 自动生成；只记录 watcher 事件（拉取、测试结果、无法测试的阻断、生成的问题文档）。\n"
                "> 报告目录 `docs/v1/upstream-watch/` 已 gitignore，不会弄脏工作区；说明见 `docs/v1/UPSTREAM-WATCH.md`。\n\n",
                encoding="utf-8",
            )

    def log_event(self, icon: str, title: str, lines: list[str]) -> None:
        self._ensure_watch_log()
        with self.watch_log.open("a", encoding="utf-8") as f:
            f.write(f"## {icon} {now_str()} · {title}\n\n")
            for ln in lines:
                f.write(ln.rstrip() + "\n")
            f.write("\n")

    def write_latest(self, extra_lines: list[str] | None = None) -> None:
        s = self.state
        lines = [
            "# pi-love upstream watcher · latest status",
            "",
            f"- updated: {now_str()}",
            f"- repo: `{self.repo}`",
            f"- watching: `{self.remote}/{self.branch}`",
            f"- local HEAD: `{short(s.get('local_head'))}`",
            f"- last seen remote: `{short(s.get('last_remote_sha'))}`",
            f"- last result: `{s.get('last_result', 'n/a')}`",
            f"- last attempt: `{s.get('last_attempt_at', 'n/a')}` @ `{short(s.get('last_attempt_sha'))}`",
            f"- last test: `{s.get('last_test_result', 'n/a')}` @ `{short(s.get('last_tested_sha'))}`",
            f"- last issue doc: `{s.get('last_issue_path') or 'none'}`",
            f"- last summary: {self.last_summary}",
            "",
            "## Where to look",
            "",
            "- `WATCH-LOG.md` — every pull/test/issue event",
            "- `issues/` — one Markdown doc per failure or untestable blocker",
            "- `logs/` — full test command output (tail is also quoted in issue docs)",
            "",
        ]
        if extra_lines:
            lines.extend(extra_lines)
            lines.append("")
        self.latest.write_text("\n".join(lines), encoding="utf-8")

    def write_issue(self, kind: str, title: str, lines: list[str], state_key: str | None = None) -> Path:
        ts = stamp()
        sha = short(self.state.get("last_remote_sha") or git_text(self.repo, ["rev-parse", "HEAD"]))
        safe = re.sub(r"[^a-zA-Z0-9._-]+", "-", kind).strip("-") or "issue"
        path = self.issue_dir / f"{ts}-{sha}-{safe}.md"
        body = [
            f"# {title}",
            "",
            f"- 时间：{now_str()}",
            f"- 类型：`{kind}`",
            f"- 仓库：`{self.repo}`",
            f"- 本地 HEAD：`{self.state.get('local_head') or 'unknown'}`",
            f"- 上游：`{self.remote}/{self.branch}` @ `{self.state.get('last_remote_sha') or 'unknown'}`",
            "",
            *lines,
            "",
            "---",
            "",
            "> 该文档由 `scripts/watch_upstream.py` 自动生成；watcher 不会自动修复代码。",
            "> 若这是临时性失败（网络、dirty working tree），问题解决后 watcher 会在下一轮自动重试拉取/测试。",
            "",
        ]
        path.write_text("\n".join(body), encoding="utf-8")
        self.state["last_issue_path"] = str(path.relative_to(self.repo)).replace("\\", "/")
        self.state["last_issue_key"] = state_key or f"{kind}:{sha}:{ts}"
        self.save_state()
        return path

    def issue_once(self, key: str, kind: str, title: str, lines: list[str]) -> Path | None:
        if self.state.get("last_issue_key") == key:
            return None
        return self.write_issue(kind, title, lines, key)

    # ---------- test execution ----------
    def _test_command(self) -> tuple[list[str] | str, bool, str]:
        if self.args.test_command:
            cmd = self.args.test_command
            return cmd, True, cmd
        json_path = self.repo / ".tmp" / "upstream-watch-verify.json"
        cmd_list = [sys.executable, "scripts/verify_v1.py", "--json", str(json_path)]
        return cmd_list, False, " ".join(cmd_list)

    def run_tests(self, label: str, remote_sha: str | None = None, before_sha: str | None = None) -> str:
        """Run the gate on current HEAD. Returns 'passed' | 'failed' | 'error'."""
        local_sha = git_text(self.repo, ["rev-parse", "HEAD"])
        ts = stamp()
        log_path = self.log_dir / f"{ts}-{short(local_sha)}-verify.log"
        cmd, use_shell, display_cmd = self._test_command()
        env = dict(os.environ)
        env.setdefault("PYTHONUTF8", "1")
        env.setdefault("PYTHONIOENCODING", "utf-8")
        started = now_str()
        timed_out = False
        stdout = stderr = ""
        returncode: int | None = None
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(self.repo),
                shell=use_shell,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.args.test_timeout,
                env=env,
            )
            stdout, stderr, returncode = proc.stdout or "", proc.stderr or "", proc.returncode
        except subprocess.TimeoutExpired as e:
            timed_out = True
            stdout = (e.stdout or "") if isinstance(e.stdout, str) else ""
            stderr = (e.stderr or "") if isinstance(e.stderr, str) else ""
        except Exception as e:  # command missing / OS error
            stderr = f"{type(e).__name__}: {e}"
            returncode = -1
        finished = now_str()
        combined = (stdout or "") + ("\n--- STDERR ---\n" + stderr if stderr else "")
        log_path.write_text(
            f"# watcher test log\n- label: {label}\n- started: {started}\n- finished: {finished}\n"
            f"- local sha: {local_sha}\n- remote sha: {remote_sha or 'n/a'}\n- before sha: {before_sha or 'n/a'}\n"
            f"- command: {display_cmd}\n- exit code: {returncode}\n- timeout: {timed_out}\n\n"
            f"~~~~text\n{combined}\n~~~~\n",
            encoding="utf-8",
        )
        rel_log = str(log_path.relative_to(self.repo)).replace("\\", "/")
        self.state.update(
            {
                "local_head": local_sha,
                "last_remote_sha": remote_sha or self.state.get("last_remote_sha"),
                "last_attempt_sha": local_sha,
                "last_attempt_at": finished,
                "last_test_result": "timeout" if timed_out else ("passed" if returncode == 0 else "failed"),
                "last_result": "tests-passed" if returncode == 0 else "tests-failed",
                "last_test_log": rel_log,
            }
        )
        if returncode == 0 and not timed_out:
            self.state["last_tested_sha"] = local_sha
            self.log_event("✅", f"自动测试通过 · {short(local_sha)}", [
                f"- 触发：{label}",
                f"- 命令：`{display_cmd}`",
                f"- 退出码：0",
                f"- 完整日志：`{rel_log}`",
            ])
            self.save_state()
            self.last_summary = f"tests passed @ {short(local_sha)}"
            self.write_latest()
            return "passed"

        # failure / timeout / could not start
        kind = "test-timeout" if timed_out else ("test-error" if returncode == -1 else "test-failure")
        title = {
            "test-timeout": "上游更新自动测试超时",
            "test-error": "上游更新自动测试无法启动/执行",
            "test-failure": "上游更新自动测试未通过",
        }[kind]
        excerpt = select_excerpt(combined)
        lines = [
            "## 触发信息",
            "",
            f"- 触发：{label}",
            f"- 命令：`{display_cmd}`",
            f"- 退出码：{returncode if returncode is not None else 'n/a'}",
            f"- 超时：{timed_out}",
            f"- 变更文件：",
            *(["  - `" + p + "`" for p in self._changed_files(before_sha, local_sha)] or ["  - （未知）"]),
            "",
            "## 关键输出（摘录）",
            "",
            "~~~~text",
            excerpt,
            "~~~~",
            "",
            f"完整输出：[{log_path.name}](../logs/{log_path.name})",
        ]
        issue = self.write_issue(kind, title, lines, state_key=f"{kind}:{local_sha}")
        self.log_event("❌" if kind == "test-failure" else "⚠️", f"{title} · {short(local_sha)}", [
            f"- 触发：{label}",
            f"- 命令：`{display_cmd}`",
            f"- 退出码：{returncode}",
            f"- 问题文档：[{issue.name}](issues/{issue.name})",
            f"- 完整日志：`{rel_log}`",
        ])
        self.save_state()
        self.last_summary = f"tests failed @ {short(local_sha)}; issue {issue.name}"
        self.write_latest()
        return "error" if kind == "test-error" else "failed"

    def _changed_files(self, before: str | None, after: str | None) -> list[str]:
        if not before or not after or before == after:
            return []
        p = git(self.repo, ["diff", "--name-only", f"{before}..{after}"])
        return [x.strip() for x in (p.stdout or "").splitlines() if x.strip()]

    # ---------- cycle ----------
    def init_baseline_if_needed(self) -> None:
        head = git_text(self.repo, ["rev-parse", "HEAD"])
        if not self.state:
            self.state.update(
                {
                    "started_at": self.started_at,
                    "local_head": head,
                    "last_remote_sha": None,
                    "last_result": "baseline",
                    "last_test_result": "n/a",
                    "last_issue_key": None,
                }
            )
            self.save_state()
            self.last_summary = f"watcher started; baseline {short(head)} (upstream updates will be tested automatically)"
            self.log_event("👀", f"watcher 启动 · baseline {short(head)}", [
                f"- repo: `{self.repo}`",
                f"- watching: `{self.remote}/{self.branch}`",
                f"- 启动时本地 HEAD：`{head}`",
                "- 未发现新上游更新时不会重复跑测试；有新提交时自动 pull + 测试。",
            ])
            self.write_latest()

    def cycle(self) -> None:
        self.load_state()
        self.init_baseline_if_needed()
        fetched = git(self.repo, ["fetch", "--quiet", self.remote, self.branch], timeout=90)
        if fetched.returncode != 0:
            err = (fetched.stderr or fetched.stdout or "git fetch failed").strip()
            key = "fetch:" + hashlib.sha1(err.encode("utf-8", "replace")).hexdigest()[:12]
            issue = self.issue_once(key, "fetch-error", "无法监听上游：git fetch 失败", [
                "## 原因", "", "当前无法访问上游或拉取失败，watcher 本轮无法判断是否有新更新。", "",
                "## git 输出", "", "~~~~text", err[-3000:], "~~~~", "",
            ])
            self.state["last_result"] = "fetch-error"
            self.save_state()
            self.last_summary = "git fetch failed" + (f"; issue {issue.name}" if issue else " (same error already documented)")
            self.write_latest()
            print(f"[{now_str()}] fetch failed: {err.splitlines()[0] if err else 'unknown'}", flush=True)
            return

        remote_sha = git_text(self.repo, ["rev-parse", "FETCH_HEAD"])
        local_sha = git_text(self.repo, ["rev-parse", "HEAD"])
        self.state["last_checked_at"] = now_str()
        self.state["local_head"] = local_sha

        if not remote_sha or remote_sha == local_sha:
            self.state["last_remote_sha"] = remote_sha or self.state.get("last_remote_sha")
            if self.state.get("last_result") in (None, "", "baseline"):
                self.state["last_result"] = "up-to-date"
            self.save_state()
            self.last_summary = f"up to date @ {short(local_sha)}"
            self.write_latest()
            return

        # Local ahead of upstream? (own unpushed commits; not an upstream update)
        if git(self.repo, ["merge-base", "--is-ancestor", remote_sha, local_sha]).returncode == 0 and remote_sha != local_sha:
            self.state["last_remote_sha"] = remote_sha
            self.state["last_result"] = "local-ahead"
            self.save_state()
            self.last_summary = f"local ahead of upstream; nothing new upstream @ {short(remote_sha)}"
            self.write_latest()
            return

        # Behind upstream? If not ancestor -> diverged.
        behind = git(self.repo, ["merge-base", "--is-ancestor", local_sha, remote_sha]).returncode == 0
        if not behind:
            key = f"diverged:{local_sha}:{remote_sha}"
            issue = self.issue_once(key, "untestable-diverged", "无法测试上游更新：本地与上游分叉", [
                "## 原因", "", "本地分支与上游不是 fast-forward 关系；watcher 不会强推/重置，因此未拉取、未测试。", "",
                "## 证据", "", f"- local: `{local_sha}`", f"- remote: `{remote_sha}`", "",
                "## 建议", "", "在本地确认提交后 `git pull --rebase origin master`（或与上游协调），再让 watcher 继续。", "",
                "## 上游最近提交", "", "~~~~text", git_text(self.repo, ["log", "--oneline", "-5", remote_sha]), "~~~~", "",
            ])
            self.state["last_remote_sha"] = remote_sha
            self.state["last_result"] = "untestable-diverged"
            self.save_state()
            self.last_summary = "local/upstream diverged; not pulled"
            self.write_latest()
            print(f"[{now_str()}] diverged: local {short(local_sha)} remote {short(remote_sha)}", flush=True)
            return

        # Behind. Dirty working tree blocks a safe pull.
        status = git(self.repo, ["status", "--porcelain", "--untracked-files=normal"]).stdout.strip()
        if status:
            key = f"dirty:{remote_sha}"
            issue = self.issue_once(key, "untestable-dirty", "无法测试上游更新：工作区有未提交改动", [
                "## 原因", "", "上游有新提交，但本地工作区有未提交（或未跟踪）的改动；watcher 不会覆盖/暂存这些改动，因此未拉取、未测试。", "",
                "## 本地与上游", "", f"- local: `{local_sha}`", f"- remote: `{remote_sha}`", "",
                "## git status --short", "", "~~~~text", status[:6000], "~~~~", "",
                "## 建议", "", "先提交、暂存或清理本地改动；清理后 watcher 下一轮会重新拉取并测试。", "",
            ])
            self.state["last_remote_sha"] = remote_sha
            self.state["last_result"] = "untestable-dirty"
            self.save_state()
            self.last_summary = "upstream update waiting; working tree has uncommitted changes"
            self.write_latest()
            print(f"[{now_str()}] upstream {short(remote_sha)} is new, but working tree is dirty; skipped pull/test", flush=True)
            return

        # Fast-forward pull.
        before = local_sha
        merged = git(self.repo, ["merge", "--ff-only", remote_sha])
        if merged.returncode != 0:
            key = f"pull-error:{remote_sha}"
            issue = self.issue_once(key, "pull-error", "无法拉取上游更新（fast-forward 失败）", [
                "## 原因", "", "工作区干净且理论上可 fast-forward，但 `git merge --ff-only` 失败。", "",
                "## git 输出", "", "~~~~text", (merged.stderr or merged.stdout or "").strip()[-3000:], "~~~~", "",
            ])
            self.state["last_result"] = "pull-error"
            self.save_state()
            self.last_summary = "fast-forward failed"
            self.write_latest()
            print(f"[{now_str()}] pull failed: {(merged.stderr or '').strip()[:160]}", flush=True)
            return
        after = git_text(self.repo, ["rev-parse", "HEAD"])
        changed = self._changed_files(before, after)
        functional = [p for p in changed if is_functional(p)]
        self.state.update({
            "local_head": after,
            "last_remote_sha": after,
            "last_pulled_at": now_str(),
            "last_pulled_from": before,
            "last_pulled_to": after,
        })
        self.save_state()
        print(f"[{now_str()}] pulled {short(before)} -> {short(after)} ({len(changed)} files)", flush=True)
        self.log_event("⬇️", f"已拉取上游更新 · {short(before)} → {short(after)}", [
            f"- 变更文件数：{len(changed)}",
            f"- 触及功能路径：{'是' if functional else '否'}",
            *(["  - `" + p + "`" for p in (functional or changed)[:30]]),
            *(["  - ...（其余省略）"] if len(functional or changed) > 30 else []),
        ])

        if not functional:
            self.state["last_result"] = "docs-only"
            self.save_state()
            self.last_summary = f"pulled docs-only update @ {short(after)}; tests skipped"
            self.log_event("📝", f"纯文档更新，跳过测试 · {short(after)}", [
                "- 本次变更没有触及功能路径（v1/、scripts/、prototype/、*.bat、CONTRACT/LAB）。",
                "- 已自动更新到本地；未运行测试。",
            ])
            self.write_latest()
            return

        self.last_summary = f"pulled functional update @ {short(after)}; running tests..."
        self.write_latest()
        self.run_tests(
            label=f"upstream push {short(before)}..{short(after)}",
            remote_sha=after,
            before_sha=before,
        )

    def test_now(self) -> None:
        self.load_state()
        self.init_baseline_if_needed()
        self.run_tests(label="--test-now (current HEAD)", remote_sha=git_text(self.repo, ["rev-parse", "HEAD"]))

    def run(self) -> None:
        self.load_state()
        if self.args.test_now:
            self.test_now()
            if self.args.once:
                return
        while True:
            try:
                self.load_state()
                self.cycle()
            except KeyboardInterrupt:
                print("\nwatcher stopped", flush=True)
                return
            except Exception as e:  # never let a bad cycle kill the watcher
                key = "watcher-exception:" + hashlib.sha1(f"{type(e).__name__}:{e}".encode()).hexdigest()[:12]
                try:
                    issue = self.issue_once(key, "watcher-exception", "watcher 自身异常", [
                        "## 异常", "", f"`{type(e).__name__}: {e}`", "",
                        "## traceback", "", "~~~~text", traceback_tail(), "~~~~", "",
                    ])
                    self.load_state()
                    self.state["last_result"] = "watcher-exception"
                    self.save_state()
                    self.last_summary = "watcher exception" + (f"; issue {issue.name}" if issue else "")
                    self.write_latest()
                except Exception:
                    pass
                print(f"[{now_str()}] watcher error: {type(e).__name__}: {e}", flush=True)
            if self.args.once:
                return
            try:
                time.sleep(self.interval)
            except KeyboardInterrupt:
                print("\nwatcher stopped", flush=True)
                return


def select_excerpt(text: str, max_lines: int = 100) -> str:
    lines = (text or "").splitlines()
    hits = [f"{i + 1}: {ln}" for i, ln in enumerate(lines) if FAIL_RE.search(ln)]
    tail = lines[-max_lines:]
    parts: list[str] = []
    if hits:
        parts.append("关键失败行：")
        parts.extend(hits[:40])
        if len(hits) > 40:
            parts.append(f"... 其余 {len(hits) - 40} 条失败行见完整日志")
        parts.append("")
    parts.append("最后输出（最多 %d 行）：" % max_lines)
    parts.extend(tail)
    return "\n".join(parts)


def traceback_tail() -> str:
    import traceback
    return "".join(traceback.format_exc().splitlines(keepends=True)[-12:]).rstrip() or "(no traceback)"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Watch upstream git branch, pull, and auto-test functional updates.")
    p.add_argument("--repo", default=str(DEFAULT_REPO), help="repository root (default: parent of scripts/)")
    p.add_argument("--remote", default="origin", help="git remote name (default: origin)")
    p.add_argument("--branch", default="master", help="branch to watch (default: master)")
    p.add_argument("--interval", type=int, default=60, help="poll interval seconds (default: 60; min 5)")
    p.add_argument("--once", action="store_true", help="do one cycle and exit (useful for tests / Task Scheduler)")
    p.add_argument("--test-now", action="store_true", help="run the gate on current HEAD before/without an upstream change")
    p.add_argument("--test-command", default=None, help=argparse.SUPPRESS)
    p.add_argument("--test-timeout", type=int, default=600, help="test gate timeout seconds (default: 600)")
    return p


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass
    args = build_parser().parse_args()
    w = Watcher(args)
    w.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
