# ADR-0003: A status change checks its own preconditions

Status: accepted, 2026-11-28

## Context
`h state set-status` checked only the transition graph. The two moves that end a run had real
preconditions, but these lived elsewhere:

- **`in_review`** follows a passing run audit. Only the order of the steps in
  `/ticket-close` enforced that, and `h cycle` counts reaching `in_review` as success.
- **`done`** follows a merged review. Only `h review finalize` checked it, and its own error
  message pointed to the bypass, `set-status --status done`. That contradicts the glossary
  ("Only the human makes a ticket done") and AGENTS.md ("no agent sets a ticket `done`").

## Decision
`state.set_status` checks the target status's preconditions:

- **`in_progress -> in_review`** needs the ticket's latest `run_audit` to pass at the checked-out
  commit. It passes when it is clean, or report-only during the warm-up. A `--report-only` the
  caller asked for does not count. The audit now records `head` and `forced` for this.
  - A commit made after the audit means the audit runs again.
  - Outside a git checkout there is no commit to compare with.
  - `aborted -> in_review`, the resume of a blocked review, is exempt: that ticket passed its
    audit before it entered review.
- **`-> done`** needs a merged review receipt, the one `h review finalize` writes. Otherwise
  `--human-override "<why>"` records the human's own account of a merge made without one. The
  reason is kept in the state (`status_override`) and sent as a `status_override` signal.
  The flag is for `done` only, and a blank reason is refused. With a merged receipt it is refused
  too: there is no bypass to record.
- `finalize`'s message no longer suggests a command.

## Alternatives
- **Check only in the CLI.** Agents act through the CLI, so this would catch most of it. But the
  rule would not hold for the code that calls `set_status`, and the invariant would stay outside
  the transition. Rejected.
- **No override for `done`.** A merge done by hand, without the review, would then have no way to
  close the ticket except editing the state file, which the guard denies. Rejected: the human
  needs a recorded way.
- **A human-only check that cannot be forged** (a prompt, a token). The harness cannot tell a
  human from an agent at a shell. The override is explicit and recorded instead, and AGENTS.md
  forbids agents from using it.

## Consequences
- An agent cannot reach `in_review` without a passing audit at HEAD, nor `done` without a
  merged review, except through a flag that leaves a signal the retro sees.
- Tests that move a ticket along must record an audit first (`RepoCase.pass_audit`) or pass the
  override.
- A `run_audit` signal written before this change has no `head`, so it does not let a ticket
  into `in_review` in a git checkout. Run the audit again.
- Since ADR-0004's move 5, these preconditions live in `status.py` (`status.set_status`, layer 3),
  which reads the audit and the receipt; `state.write_status` only checks the transition and
  writes. Code that moves a status calls `status.set_status`.
