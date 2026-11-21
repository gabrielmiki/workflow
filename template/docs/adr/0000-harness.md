# 0000. The agent harness: an armed scope, mechanical gates, and a human merge

- Status: accepted
- Date: <install date>

## Context
Agents write most of the code in this repository. Left to prose instructions alone, they drift
from the ticket, commit on a red check, call a plausible implementation verified, and widen their
own scope. Each of these failures is cheap to cause and expensive to find late.

## Decision
Every ticket runs through one loop (`AGENTS.md`, "The ticket loop"), backed by machinery under
`.harness/` that does not depend on the agent following instructions:
- **An armed scope.** After the human approves the ACs and `allowed_paths`, a PreToolUse guard
  refuses writes outside them. Widening needs a recorded reason and has a budget.
- **One commit path.** `h commit` runs the configured checks and commits only the listed files;
  a raw `git commit` is refused while a ticket is armed.
- **Mechanical gates, cheapest first.** G0 (every AC has a tagged, passing test), G0-scope (the
  branch diff stays in scope), G0b (other tests of every touched area), G1 (an evaluator drives
  the running app), G2 (review agents and the full gate CI runs).
- **Signals.** Scope changes, gate failures, verdicts and aborts are appended to a store that
  write tools cannot edit; `/harness-retro` learns from them.
- **The human merges**, after one independent cross-family review.

Project facts live only in `.harness/config.toml` and `.harness/checklists/`.

## Consequences
- A ticket needs an explicit scope before code, and generated files must be declared in it.
- Gates cost time on every ticket; caps (3 attempts per AC, 3 evaluator iterations, 3 amendments)
  turn a stuck run into a loud abort instead of an endless one.
- Changes to the harness itself go through their own reviewed PR, never inside a ticket run.

## Alternatives considered
- **Prose rules only**: cheapest, and the failure this ADR exists to stop.
- **CI checks only**: catches problems after the PR, when they cost the most to fix, and sees
  nothing of scope or traceability.
