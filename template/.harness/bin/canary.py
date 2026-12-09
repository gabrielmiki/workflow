"""The canary: do the lenses report a defect that is there?

``h review canary <case>`` plants known defects (a ``tree/`` case, or ``base``/``head`` commits),
runs the same six-lens review a ticket gets (``lenses.run_lenses``) on a clean checkout, and
scores what the lenses found against the case's ``expected`` list. It records nothing: no
state, no signal, no comment.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

import lenses
import review
import signals
import state as state_mod

#: A canary checkout holding this directory could show the lenses the answers.
CANARY_REL = Path(".harness") / "review" / "canary"


class CanaryError(ValueError):
    """The canary case cannot be run as written. Exit 2."""


def _git_ok(cwd: Path, *args, env: dict | None = None) -> str:
    full_env = {**os.environ, **env} if env else None
    res = subprocess.run(["git", *[str(a) for a in args]], cwd=cwd, capture_output=True, text=True,  # noqa: S603,S607
                         timeout=300, check=False, env=full_env)
    if res.returncode != 0:
        raise CanaryError(f"git {args[0]} failed: {(res.stderr or res.stdout or '').strip()[:300]}")
    return res.stdout if args[0] == "diff" else res.stdout.strip()


_CANARY_IDENTITY = ("-c", "user.name=harness-canary", "-c", "user.email=canary@localhost.invalid")


def _tree_commit(cfg, tree: Path) -> str:
    """A commit of ``tree`` in this repository's object store, with no ref: the case's base."""
    git_dir = _git_ok(cfg.root, "rev-parse", "--absolute-git-dir")
    with tempfile.TemporaryDirectory(prefix="harness-canary-index-") as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index"), "GIT_DIR": git_dir, "GIT_WORK_TREE": str(tree.resolve())}
        _git_ok(tree, "add", "-A", "--force", ".", env=env)
        tree_id = _git_ok(tree, "write-tree", env=env)
    return _git_ok(cfg.root, *_CANARY_IDENTITY, "commit-tree", tree_id, "-m", "base")


def score(expected: list[dict], results: dict[str, dict], min_confidence: int) -> dict:
    """Caught and missed per planted defect, what the bar hid, and every other finding."""

    def matches(defect: dict, lens: str, finding: dict) -> bool:
        if finding["file"] != defect["file"] or lens not in defect.get("lenses", lenses.LENSES):
            return False
        first, last = defect["lines"]
        return finding["line"] is None or first <= finding["line"] <= last

    rows = [{"id": d["id"], "what": d["what"], "caught": False, "lenses": [], "confidences": [], "below_bar": []}
            for d in expected]
    extra, dropped = [], 0
    for lens in lenses.LENSES:
        for finding in results[lens]["findings"]:
            kept = finding["confidence"] >= min_confidence
            dropped += 0 if kept else 1
            hit = False
            for defect, row in zip(expected, rows, strict=True):
                if not matches(defect, lens, finding):
                    continue
                hit = True
                if kept:
                    row["caught"] = True
                    row["confidences"].append(finding["confidence"])
                    if lens not in row["lenses"]:
                        row["lenses"].append(lens)
                else:
                    row["below_bar"].append({"lens": lens, "confidence": finding["confidence"]})
            if not hit:
                extra.append({"lens": lens, "file": finding["file"], "line": finding["line"],
                              "confidence": finding["confidence"], "title": finding["title"]})
    return {"min_confidence": min_confidence, "caught": sum(1 for r in rows if r["caught"]), "of": len(rows),
            "defects": rows, "extra": extra, "dropped_low_confidence": dropped}


def _load_case(case_dir: Path) -> dict:
    try:
        case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        case["ac_text"] = (case_dir / "ac.md").read_text(encoding="utf-8")
    except (OSError, json.JSONDecodeError) as exc:
        raise CanaryError(f"{case_dir} is not a case: {exc}") from exc
    has_tree, has_commits = (case_dir / "tree").is_dir(), bool(case.get("head"))
    if has_tree == has_commits:
        raise CanaryError(f"{case_dir}: a case has either a tree/ directory or base/head commits, not both or neither")
    if has_commits and not case.get("base"):
        raise CanaryError(f"{case_dir}: a commit case needs base and head")
    case["lens_rules"] = None
    rules_file = case_dir / "lenses.toml"
    if rules_file.is_file():
        if has_commits:
            raise CanaryError(f"{case_dir}: lenses.toml is for a tree/ case; a commit case is reviewed with the "
                              "project's own [review.lenses]")
        try:
            raw = tomllib.loads(rules_file.read_text(encoding="utf-8"))
            noted = sorted(lens for lens, extra in raw.items() if isinstance(extra, dict) and "notes" in extra)
            if noted:
                raise CanaryError(f"{case_dir}: lenses.toml gives notes for {noted}: a lens reads notes, so they "
                                  "could tell it the answer. Use path or hunk rules only")
            case["lens_rules"] = lenses.parse_lens_rules(raw, f"{case_dir.name}/lenses.toml")
        except (OSError, tomllib.TOMLDecodeError, ValueError) as exc:  # ValueError: a ConfigError
            raise CanaryError(f"{case_dir}: {exc}") from None
    for i, d in enumerate(case.get("expected", [])):
        lines = d.get("lines")
        if not (d.get("id") and d.get("what") and d.get("file") and isinstance(lines, list) and len(lines) == 2):
            raise CanaryError(f"{case_dir}: expected[{i}] needs id, what, file and lines [first, last]")
        if set(d.get("lenses", lenses.LENSES)) - set(lenses.LENSES):
            raise CanaryError(f"{case_dir}: expected[{i}] names an unknown lens")
    return case


def canary(cfg, case_dir: Path) -> tuple[int, dict]:
    """Plant the case's defects, run the review's own six lenses on them, score the result.

    Blind by construction: the reviewed checkout holds no case (refused if it has
    ``.harness/review/canary``), a planted commit reuses the head's own message and author (or
    a neutral message for a tree case), and scoring happens here, outside what a lens reads.
    A ``tree/`` case is reviewed with its own ``lenses.toml`` rules, or with the builder's
    default selectors when it has none: the project's ``[review.lenses]`` rules are written for
    the project's paths, not the case's. A commit case uses the project's rules.
    """
    case_dir = Path(case_dir)
    case = _load_case(case_dir)
    patches = [case_dir / name for name in ("change.patch", "seeded.patch") if (case_dir / name).is_file()]
    tree_case = (case_dir / "tree").is_dir()
    if tree_case:
        base = _tree_commit(cfg, case_dir / "tree")
        head = base
    else:
        base, head = case["base"], case["head"]
    conf = review.settings(cfg)
    started = datetime.datetime.now(datetime.UTC)
    with lenses.checkout(cfg, head) as worktree:
        if (worktree / CANARY_REL).exists():
            raise CanaryError(f"the checkout of {head[:12]} holds {CANARY_REL}: the lenses would not be blind. "
                              "Use a head from before the cases existed")
        if tree_case:
            for patch in patches:
                _git_ok(worktree, "apply", "--index", patch.resolve())
            if patches:
                _git_ok(worktree, *_CANARY_IDENTITY, "commit", "--quiet", "--no-verify", "-m", "change")
        elif (case_dir / "seeded.patch").is_file():
            _git_ok(worktree, "apply", "--index", (case_dir / "seeded.patch").resolve())
            # The head's own message and author: nothing in the history says "planted".
            _git_ok(worktree, "-c", "user.name=harness-canary", "-c", "user.email=canary@localhost.invalid",
                    "commit", "--quiet", "--no-verify", "-C", head)
        reviewed = _git_ok(worktree, "rev-parse", "HEAD")
        if reviewed == base:
            raise CanaryError(f"{case_dir}: the case changes nothing (give change.patch or seeded.patch)")
        diff = _git_ok(worktree, "diff", base, reviewed)
        if tree_case:
            lens_conf = case["lens_rules"] or {"lenses": {}, "sources": [], "layers": {}}
        else:
            lens_conf = review.lens_settings(cfg)
        results = lenses.run_lenses(cfg, conf, lens_conf, worktree, diff, base, reviewed, int(case.get("pr", 0)),
                                    case["ac_text"])
    report = {"case": case.get("name") or case_dir.name, "base": base, "reviewed": reviewed,
              "planted": (case_dir / "seeded.patch").is_file(), "model": conf["model"],
              "lens_rules": ("case" if case["lens_rules"] else "default") if tree_case else "project",
              "seconds": round((datetime.datetime.now(datetime.UTC) - started).total_seconds()),
              **score(case.get("expected", []), results, conf["min_confidence"])}
    return (review.EXIT_OK if report["caught"] == report["of"] else review.EXIT_MISSED), report


def main(cfg, argv: list[str]) -> int:
    """``h review canary <case>``: ``h`` dispatches it here, so ``review`` does not know the canary."""
    parser = argparse.ArgumentParser(prog="h review canary",
                                     description="seeded-defect check of the six lenses (records nothing)")
    parser.add_argument("case", type=Path, help="a case directory, e.g. .harness/review/canary/<case>")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return review.EXIT_USAGE
    try:
        code, report = canary(cfg, args.case)
    except (state_mod.StateError, signals.SignalError, ValueError) as exc:  # ValueError: also a CanaryError
        print(f"h review: {exc}", file=sys.stderr)
        return review.EXIT_USAGE
    except lenses.BlockedError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return review.EXIT_BLOCKED
    except (OSError, json.JSONDecodeError) as exc:
        print(f"h review: {exc}", file=sys.stderr)
        return review.EXIT_USAGE
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return code
