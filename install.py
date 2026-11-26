#!/usr/bin/env python3
"""Install the harness into a git repository: ``python3 install.py <target> [options]``.

It copies ``template/`` into the target and never overwrites a file: a file that already exists
with different content is a conflict, and with any conflict nothing is written unless
``--skip-existing`` keeps the existing files and installs the rest. Re-running over an install is
a no-op. It also:

* appends a marked block to the target's ``.gitignore`` (runtime state and the fleet's drafts for
  the human stay out of git, the signal store stays in), and one to ``.gitattributes`` that merges
  the signal store and the tickets' comments files with ``merge=union``, so two signals PRs that
  both append keep both sides;
* adds a CI workflow that runs ``h config``, ``h render --check`` and ``h selftest`` on every PR
  (``--ci github``, the default when the target uses GitHub), or prints those commands for another
  CI (``--ci none``);
* fills ``[project] name`` and ``default_branch`` in the copied template config from the target
  (not when ``--config`` supplies a config);
* validates the result with the installed ``h config`` and prints the next steps.

Exit codes: 0 installed (or nothing to do) · 1 conflicts, nothing written · 2 usage error.
Stdlib only, Python 3.11+.
"""

from __future__ import annotations

import argparse
import os
import tomllib
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template"
CI_SOURCE = HERE / "ci" / "github-actions.yml"
CI_TARGET = ".github/workflows/harness.yml"
SKIP_DIRS = {"__pycache__"}
RUNTIME = (".harness", "run")                 # runtime state, never installed
SKIP_FILES = {"README.md"}                     # template/README.md describes the template, not the project
SKIP_SUFFIXES = {".pyc"}
GITIGNORE_BEGIN = "# >>> harness (install.py)"
GITIGNORE_END = "# <<< harness"
GITIGNORE_BLOCK = f"""{GITIGNORE_BEGIN}
.harness/run/
__pycache__/
{{drafts}}
# {{store}} is tracked on purpose: it is the input to /harness-retro.
{GITIGNORE_END}
"""
ATTRIBUTES_BEGIN = "# >>> harness (install.py)"
ATTRIBUTES_BLOCK = f"""{ATTRIBUTES_BEGIN}
# Signals PRs only append: a local merge keeps both sides (GitHub's update button does not).
{{store}} merge=union
# A follow-up for another ticket is appended to its comments file, never written into it.
{{tickets}}/comments/*.md merge=union
{GITIGNORE_END}
"""
CI_COMMANDS = ("python3 .harness/bin/h config", "python3 .harness/bin/h render --check",
               "python3 .harness/bin/h selftest -q")


class InstallError(Exception):
    """The target cannot take an install (exit 2)."""


def _git(target: Path, *args: str) -> tuple[int, str]:
    res = subprocess.run(["git", "-C", str(target), *args], capture_output=True, text=True, check=False)
    return res.returncode, res.stdout.strip()


def template_files() -> list[Path]:
    """Template files, relative to ``template/``, in a stable order."""
    files = []
    for path in sorted(TEMPLATE.rglob("*")):
        rel = path.relative_to(TEMPLATE)
        if not path.is_file() or path.suffix in SKIP_SUFFIXES or SKIP_DIRS & set(rel.parts[:-1]):
            continue
        if rel.parts[:2] == RUNTIME:
            continue
        if rel.as_posix() in SKIP_FILES:
            continue
        files.append(rel)
    return files


def default_branch(target: Path) -> str:
    rc, out = _git(target, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if rc == 0 and out.startswith("origin/"):
        return out.removeprefix("origin/")
    rc, out = _git(target, "symbolic-ref", "--quiet", "--short", "HEAD")
    return out if rc == 0 and out else "main"


def uses_github(target: Path) -> bool:
    if (target / ".github").is_dir():
        return True
    rc, out = _git(target, "remote", "-v")
    return rc == 0 and "github.com" in out


def fill_config(text: str, name: str, branch: str) -> str:
    """Set ``[project] name`` and ``default_branch`` in the template config, keeping its comments."""
    safe = re.sub(r'["\\]', "", name) or "project"
    text = re.sub(r'^(name\s*=\s*)"[^"]*"', lambda m: f'{m.group(1)}"{safe}"', text, count=1, flags=re.M)
    return re.sub(r'^(default_branch\s*=\s*)"[^"]*"', lambda m: f'{m.group(1)}"{branch}"', text, count=1,
                  flags=re.M)


def plan(target: Path, config: Path | None, ci: str) -> list[tuple[str, bytes, bool]]:
    """``(relative path, content, executable)`` for every file the install would put in place."""
    branch = default_branch(target)
    items = []
    for rel in template_files():
        source = TEMPLATE / rel
        content = source.read_bytes()
        if rel.as_posix() == ".harness/config.toml":
            if config is not None:
                content = config.read_bytes()
            else:
                content = fill_config(content.decode(), target.name, branch).encode()
        items.append((rel.as_posix(), content, bool(source.stat().st_mode & 0o111)))
    if ci == "github":
        items.append((CI_TARGET, CI_SOURCE.read_text().replace("{default_branch}", branch).encode(), False))
    return items


def check_target(target: Path) -> None:
    if not target.is_dir():
        raise InstallError(f"{target} is not a directory")
    if target == HERE or HERE in target.parents:
        raise InstallError("the target is inside the harness source repository; install into another repo")
    rc, top = _git(target, "rev-parse", "--show-toplevel")
    if rc != 0:
        raise InstallError(f"{target} is not a git repository: run `git init` there first")
    if Path(top).resolve() != target:
        raise InstallError(f"install at the repository root ({top}), not in a subdirectory")


def config_facts(config: Path | None) -> dict:
    """The installed config's signal store and fleet drafts folder, for the two marked blocks."""
    source = config if config is not None else TEMPLATE / ".harness/config.toml"
    try:
        raw = tomllib.loads(source.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        raw = {}
    store = (raw.get("signals") or {}).get("store") or "work/signals/signals.jsonl"
    drafts = ((raw.get("fleet") or {}).get("drafts") or "work/drafts/").rstrip("/") + "/"
    tickets = ((raw.get("tracker") or {}).get("dir") or "work/tickets").rstrip("/")
    return {"store": store, "drafts": drafts, "tickets": tickets}


def _marked(path: Path, begin: str, block: str) -> str | None:
    """``path``'s new content with ``block`` appended, or ``None`` when the block is already there."""
    current = path.read_text() if path.is_file() else ""
    if begin in current:
        return None
    sep = "" if not current or current.endswith("\n") else "\n"
    return current + sep + ("\n" if current else "") + block


def gitignore_text(target: Path, facts: dict | None = None) -> str | None:
    """The new ``.gitignore`` content, or ``None`` when the block is already there."""
    facts = facts or config_facts(None)
    return _marked(target / ".gitignore", GITIGNORE_BEGIN, GITIGNORE_BLOCK.format(**facts))


def gitattributes_text(target: Path, facts: dict | None = None) -> str | None:
    """The new ``.gitattributes`` content, or ``None`` when the block is already there."""
    facts = facts or config_facts(None)
    return _marked(target / ".gitattributes", ATTRIBUTES_BEGIN, ATTRIBUTES_BLOCK.format(**facts))


def install(target: Path, *, config: Path | None = None, ci: str = "auto", skip_existing: bool = False,
            dry_run: bool = False, out=print) -> int:
    target = target.resolve()
    check_target(target)
    if config is not None and not config.is_file():
        raise InstallError(f"--config {config}: no such file")
    if ci == "auto":
        ci = "github" if uses_github(target) else "none"
    new, same, conflicts = [], [], []
    for rel, content, executable in plan(target, config, ci):
        dest = target / rel
        if not dest.exists():
            new.append((rel, content, executable))
        elif dest.is_file() and dest.read_bytes() == content:
            same.append(rel)
        else:
            conflicts.append(rel)
    facts = config_facts(config)
    ignore = gitignore_text(target, facts)
    attributes = gitattributes_text(target, facts)

    if conflicts and not skip_existing:
        out(f"{len(conflicts)} file(s) already exist with other content; nothing was written:")
        for rel in conflicts:
            out(f"  conflict {rel}")
        out("Merge them by hand, or re-run with --skip-existing to keep yours and install the rest.")
        if ".claude/settings.json" in conflicts:
            out("For .claude/settings.json: move your entries to .claude/settings.local.json, delete the "
                "file, re-run, then `python3 .harness/bin/h render`.")
        return 1

    verb = "would add" if dry_run else "add"
    for rel, content, executable in new:
        out(f"  {verb} {rel}")
        if not dry_run:
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
            if executable:
                dest.chmod(dest.stat().st_mode | 0o111)
    for rel in conflicts:
        out(f"  keep {rel} (exists; not overwritten)")
    if ignore is not None:
        out(f"  {'would update' if dry_run else 'update'} .gitignore (harness block)")
        if not dry_run:
            (target / ".gitignore").write_text(ignore)
    if attributes is not None:
        out(f"  {'would update' if dry_run else 'update'} .gitattributes (signal store, comments: merge=union)")
        if not dry_run:
            (target / ".gitattributes").write_text(attributes)
    if not new and ignore is None and attributes is None and not conflicts:
        out("Nothing to do: the harness is already installed and unchanged.")
    if dry_run:
        out(f"Dry run: {len(new)} to add, {len(same)} already in place, {len(conflicts)} kept.")
        return 0

    for warning in _validate(target):
        out(warning)
    for warning in _tracked_but_ignored(target):
        out(warning)
    out(_next_steps(ci, conflicts, config is not None))
    return 0


def _validate(target: Path) -> list[str]:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}  # leave no __pycache__ behind in the target
    res = subprocess.run([sys.executable, str(target / ".harness/bin/h"), "config"], cwd=target, env=env,
                         capture_output=True, text=True, check=False)
    lines = [line for line in (res.stdout + res.stderr).splitlines() if line.strip()]
    head = "h config: ok" if res.returncode == 0 else f"h config: FAILED (exit {res.returncode})"
    return [head, *[f"  {line}" for line in lines]]


def _tracked_but_ignored(target: Path, shown: int = 10) -> list[str]:
    """Files git still tracks although ``.gitignore`` now ignores them. Reported, never changed.

    A tracked ``__pycache__`` keeps every test run's tree dirty, and a careless commit carries it.
    """
    res = subprocess.run(["git", "ls-files", "-ci", "--exclude-standard"], cwd=target, capture_output=True,
                         text=True, check=False)
    files = [line for line in res.stdout.splitlines() if line.strip()] if res.returncode == 0 else []
    if not files:
        return []
    lines = [f"warning: {len(files)} tracked file(s) are ignored by .gitignore; untrack them in their own commit "
             "(`git rm --cached <file>`, the files stay on disk):"]
    lines += [f"  {name}" for name in files[:shown]]
    if len(files) > shown:
        lines.append(f"  … and {len(files) - shown} more (`git ls-files -ci --exclude-standard`)")
    return lines


def _next_steps(ci: str, kept: list[str], own_config: bool) -> str:
    steps = []
    if not own_config:
        steps.append("Fill .harness/config.toml: ticket_pattern, [areas], [gates] (full is required), "
                     "[review], [runtime] (G1 is N/A without it). A filled example: examples/stacks/ in the "
                     "harness repo.")
    steps += [
        "Fill .harness/checklists/ (scope-sweep.md, review-focus.md, elicitation.md) and AGENTS.md with the "
        "project's facts.",
        "python3 .harness/bin/h config && python3 .harness/bin/h render   # settings.json from config",
        "python3 .harness/bin/h selftest && python3 .harness/bin/h preflight",
        "Commit the install on a branch and open a PR. Signals, handoffs and retros are tracked from here on.",
    ]
    if ci == "none":
        steps.append("Add to your CI, on every PR: " + " && ".join(CI_COMMANDS))
    if kept:
        steps.append("Reconcile the kept files with the template: " + ", ".join(kept))
    return "\nNext steps:\n" + "\n".join(f"  {i}. {s}" for i, s in enumerate(steps, 1))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="install.py", description=__doc__.split("\n", 1)[0])
    parser.add_argument("target", type=Path, help="root of the git repository to install into")
    parser.add_argument("--config", type=Path, default=None,
                        help="a filled config.toml to install instead of the template skeleton")
    parser.add_argument("--ci", choices=("auto", "github", "none"), default="auto",
                        help="add a GitHub Actions workflow (auto: when the target uses GitHub)")
    parser.add_argument("--skip-existing", action="store_true",
                        help="keep files that already exist and install the rest")
    parser.add_argument("--dry-run", action="store_true", help="show what would change; write nothing")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    if sys.version_info < (3, 11):
        print("install.py: the harness needs Python 3.11+ (tomllib)", file=sys.stderr)
        return 2
    if shutil.which("git") is None:
        print("install.py: git is not installed", file=sys.stderr)
        return 2
    try:
        return install(args.target, config=args.config, ci=args.ci, skip_existing=args.skip_existing,
                       dry_run=args.dry_run)
    except InstallError as exc:
        print(f"install.py: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
