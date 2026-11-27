"""Gate G0-scope: every file the branch changes must be inside the ticket's scope.

The guard checks paths only for write tools. A Bash ``sed -i``, ``>`` or ``cp`` can still write
anywhere, and before this gate only a reviewer who happened to notice would catch it. This
closes that gap after the fact, deterministically: ``git diff --name-only base...HEAD`` must be
a subset of ``allowed_paths`` + amendments + ``paths.always_allow``, and must never touch a
harness or foundation path. It runs before ``/ticket-close`` opens the PR.

Generated files (lockfiles, snapshots) must be declared in scope like any other file.
Each violation emits one ``scope_escape`` signal.
"""

from __future__ import annotations

import argparse
import json

import proc
import scope
import signals
import state as state_mod


def default_base(cfg) -> str:
    branch = (cfg.raw.get("project") or {}).get("default_branch", "main")
    remote = f"origin/{branch}"
    rc, _ = proc.git(cfg.root, "rev-parse", "--verify", "--quiet", remote)
    return remote if rc == 0 else branch


def changed_files(cfg, base: str) -> list[str]:
    rc, out = proc.git(cfg.root, "diff", "--name-only", "--no-renames", f"{base}...HEAD")
    if rc != 0:
        raise ValueError(f"git diff against {base!r} failed: {out.strip()}")
    return sorted({line for line in out.splitlines() if line})


def evaluate(cfg, ticket: str, base: str | None = None) -> dict:
    st = state_mod.read(cfg, ticket)
    if st is None:
        raise ValueError(f"no state for {ticket}")
    base = base or default_base(cfg)
    violations = []
    files = changed_files(cfg, base)
    for path in files:
        placement = scope.classify(cfg, st, path)
        if placement.kind in (scope.FOUNDATION, scope.HARNESS):
            violations.append({"path": path, "reason": "denied", "matched": placement.matched})
        elif placement.kind == scope.EVIDENCE:
            violations.append({"path": path, "reason": "evidence", "matched": placement.matched})
        elif placement.kind == scope.OUT_OF_SCOPE:
            violations.append({"path": path, "reason": "out_of_scope"})
    return {"ok": not violations, "gate": "G0-scope", "ticket": ticket, "base": base,
            "changed": files, "violations": violations}


def main(cfg, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="h scopecheck", description="G0-scope: branch diff ⊆ scope")
    parser.add_argument("ticket", nargs="?")
    parser.add_argument("--base", default=None)
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2
    ticket = args.ticket or state_mod.active_ticket(cfg)
    try:
        if not ticket:
            raise ValueError("no ticket given and no active ticket")
        result = evaluate(cfg, ticket, args.base)
        st = state_mod.read(cfg, ticket)
        for v in result["violations"]:
            signals.emit(cfg, "scope_escape", ticket, phase=st.get("phase"), detail=v)
        state_mod.record_gate(cfg, ticket, "G0-scope", {"ok": result["ok"]})
    except (ValueError, state_mod.StateError, signals.SignalError) as exc:
        print(json.dumps({"ok": False, "gate": "G0-scope", "error": str(exc)}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    if not result["ok"]:
        reasons = {v["reason"] for v in result["violations"]}
        if reasons - {"evidence"}:
            print("\nFix: revert the stray change, or amend the scope with `h state amend` if an AC "
                  "genuinely needs the file (then re-run).")
        if "evidence" in reasons:
            print("\nEvidence files (handoff, ticket, drafts) ship in the post-merge chore PR, never on the "
                  "feature branch, and `h commit` refuses them, so a hand commit put them here. Ask the human "
                  "to take them off the branch (`git rm --cached <file>` and a commit), then re-run.")
    return 0 if result["ok"] else 1
