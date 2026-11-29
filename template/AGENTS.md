# AGENTS.md: <project>

The one instruction file every agent tool reads (Claude Code through `CLAUDE.md`, and Codex,
Cursor or Copilot directly). Keep it under 200 lines and made of pointers: every line here is
loaded in every session. Sections marked *project* are filled in at install; the rest ships with
the harness. Update it with the `agents-md-update` skill, through a reviewed PR (it is a
foundation path).

## WHAT: the repository *(project)*
<!-- Two to five lines: what the product is, the main parts, the languages. -->

## WHY: decisions that shape the code *(project)*
<!-- One line per ADR that changes how code is written: `docs/adr/NNNN-title.md`: the rule. -->

## HOW: commands *(project)*
<!-- Must match `.harness/config.toml` [gates]: the full gate CI runs, how to run one test,
how to start the app. -->
- Full local gate (same as CI): `<command>`
- One test: `<command>`
- Run the app: `<command>`

## The ticket loop
One ticket per session, in dependency order. Every step is a slash command in `.claude/commands/`;
`/ticket-run <ID>` drives them all unattended and stops before the merge.

| Step | Command | Exit check |
|---|---|---|
| Load: ticket, dependencies, branch from a fresh default branch | `/ticket-load <ID>` | dependency manifest; ask-once gate |
| Spec: Gherkin ACs with seams, `allowed_paths`, scope sweep, approval, arm the guard, plan | `/ticket-normalize <ID>` | `h verdict require` (tdd-reviewer, architecture-reviewer) |
| RED: tagged failing tests | `/ac-red <ID> [AC-NN]` | `h trace <ID> --expect red` |
| GREEN: one AC at a time, gated commit, inline review | `/ac-green <ID> <AC-NN>` | `h commit`; cap of 3 attempts per AC |
| Gates, cheapest first | G0 `h trace` · G0-scope `h scopecheck` · G0b `h gate g0b` · G1 runtime-evaluator · G2 `/gate` | each must pass before the next (G2 refuses a red or stale base) |
| Close: handoff, post-mortem, run audit, PR, `in_review` | `/ticket-close <ID>` | `h scopecheck`; merge-base check; `h audit` |
| Cross-family review (six lenses), one correction batch with a proof per finding | `/ticket-pr-review <ID>` | `h review final`; stops for the human |
| Several tickets in parallel: one worker per slot, this session relays | `/fleet <ID> …` | never merges; `h fleet status` |
| Learn from the signals | `/harness-retro` | the human approves each change |

Rules every agent follows while a ticket is armed:
- **Scope.** Write only inside the ticket's `allowed_paths`. A refused write is a scope question:
  the refusal message gives the `h state amend` command; use it only with a real reason.
- **Commits** go through `python3 .harness/bin/h commit` (with `--ac AC-NN` in GREEN: it counts
  the attempts). Name every file; the harness, the foundation paths and the evidence files are
  refused.
- **Quiet output.** Run noisy commands through `h quiet --name <label> -- <cmd>`; never pipe a
  check into `| tail`, which hides its exit code.
- **Questions to the human** are recorded first (`h review arbitrate <ID> --class <c>`, which may
  attach a second opinion as advice) and resolved with the answer (`h signal resolve`). The human
  answers every one.
- **Evidence over assertion.** Report the command, its exit code and the lines that matter.
- **The human merges.** Agents never merge, enable auto-merge or set a ticket `done`.
- **Caps.** 3 attempts per AC, 3 evaluator iterations, 3 scope amendments per run. At a cap the
  run aborts with its reason and the command that resumes it.

The harness itself: `.harness/` (machinery and config; `.harness/README.md`). Its only project
facts are `.harness/config.toml` and `.harness/checklists/`.

## Agent roster
Read-only reviewers in `.claude/agents/`. Each takes its inputs at invocation, answers
`BLOCKED — missing: […]` without them, and returns one JSON verdict with `file:line` evidence.

| Agent | Runs at | Verdicts |
|---|---|---|
| `tdd-reviewer` | plan, RED and final (G2) | READY · NEEDS_REVISION |
| `architecture-reviewer` | structural plans and diffs | APPROVE · REVISE · BLOCK |
| `security-reviewer` | sensitive diffs at G2, with the scanner output | PASS · CHANGES_REQUIRED · BLOCK |
| `runtime-evaluator` | G1, against the running app | PASS · CHANGES_REQUIRED · BLOCKED |
| `harness-analyst` | `/harness-retro` | proposals and retirements |

## Skill roster
| Skill | Use |
|---|---|
| `prd-elicitation` | interview, then a PRD with an FR/NFR register |
| `ticket-generator` | PRD → vertical, traceable tickets (`h ticket validate`) |
| `continuation` | the ticket handoff: Consumer Summary, Agent Outputs, Post-mortem |
| `clear-review` | fast inline review after each AC |
| `agents-md-update` | keep this file true |

## Pointer map *(project)*
<!-- Where things live, one line each. Keep the harness lines. -->
| What | Where |
|---|---|
| Tickets | `work/tickets/` |
| Handoffs (one per ticket) | `work/handoffs/<area>/<ID>-<slug>.md` |
| Retros | `work/retros/` |
| Architecture decisions | `docs/adr/` (when to write one: `docs/adr/README.md`) |
| Glossary (optional) | `GLOSSARY.md` |
| Project invariants for reviewers | `.harness/checklists/review-focus.md` |
| PRDs | `<path>` |
