# ADR-0008: The Codex reviewer under a managed approval policy

Status: proposed, 2026-12-31. Defect #184; carried out by WF-177 and WF-178.

## Context
The cross-family review runs `codex exec -s read-only` sessions with no human attached: six
lenses, the organiser and the arbiter. On a machine whose Codex configuration is managed by an
organization, the policy can force `approval_policy = "on-request"` and refuse `never`. Under
such a policy:

- **Codex 0.165 rejected every command** of a non-interactive session, reads included
  (`approval request failed`). Every lens failed twice and the review blocked at the end of the
  ticket; the arbiter's sessions failed the same way but exited 0, and their blind answers were
  recorded as advice (#184).
- **A workaround existed but was never shipped.** A separate Codex home holding read-only allow
  rules (`prefix_rule(..., decision = "allow")`), passed through `CODEX_HOME`, let reviews
  publish from 2026-12-17. It lived only in one operator's home folder.
- **Codex 0.180 reads without any rules.** Live tests on 2026-12-31 (comments on #184): plain
  reads, `rg`, `git log`, `sed -n`, `git show`, `find`, pipes and chained commands ran in a
  read-only session with no rules and no `CODEX_HOME`; writes were still refused; `h review
  canary` caught 3 of 3 planted defects. Project rules at `.codex/rules/` with `--trust`, a
  temporary Codex home with rules, and `approvals_reviewer = "auto_review"` all read as well; a
  session wrapped in `codex sandbox` could not write its own files. The first fixed version
  between 0.165 and 0.180 is unknown.

Other projects report the same rejection after Codex changed exec approvals in 0.172, 0.174 and
0.176. Most settled on detecting it early rather than working around it.

## Decision
**The harness requires Codex 0.180 or later for the review and ships no Codex rules or Codex
home. It detects an unusable reviewer instead of working around one:**

1. Preflight fails when a review command runs a Codex older than 0.180 (WF-177).
2. Every reviewer answer carries a read receipt: the lenses already echo their packet's nonce,
   and the arbiter does the same; an arbiter answer without it is recorded as `unavailable`,
   never as advice (WF-178).

## Alternatives
- **Ship read-only allow rules in a temporary Codex home per session.** The harness writes the
  rules into a fresh folder, links the user's login file, and points `CODEX_HOME` at it. Proven
  to work, nothing personal copied. Not needed for reads on 0.180; kept as the fallback if a
  later Codex breaks reads again, and the route to take if a session ever needs to write or run
  code beyond the sandbox: each role would get its own rules file.
- **Project rules at `.codex/rules/`.** Load only in a trusted project; `--trust` saves trust
  for good and also lets MCP commands run outside the sandbox. More than a reviewer needs.
- **`approvals_reviewer = "auto_review"`.** A model approves each request. The reviewer reads
  untrusted PR text, so its approvals could be steered; an organization can also forbid it.
- **`--approve-for-me`.** Switches the sandbox to `workspace-write`: a reviewer must not write.
- **Bypassing approvals and sandbox, or an outer sandbox.** The policy refuses the bypass, and
  an outer `codex sandbox` blocks Codex's own files.

## Consequences
- A reviewer on Codex below 0.180 stops at preflight with the version and the minimum, before
  any tokens are spent, not after a whole ticket.
- The minimum is one constant in `preflight.py`; raise it when a newer version is the first to
  work, and record why here.
- A policy or Codex change that breaks reads again is caught by the read receipts (the review
  blocks, the arbiter is `unavailable`), and the fallback above is the first thing to try.
- No operator-specific setup: the separate review Codex home is no longer needed.
